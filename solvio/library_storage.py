"""Private immutable objects. User-visible names never become storage paths."""

import hashlib
import io
import os
import shutil
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryFile

from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.db import transaction

from .library_contract import MAX_SIZE
from .models import LibraryRemoval

CHUNK = 512 * 1024
ERRORS = (OSError, BotoCoreError, ClientError)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def root():
    return Path(settings.LIBRARY_ROOT or settings.LOCAL / "library").resolve()


def folder_id():
    return digest(f"local:{root()}".encode())


def store_id():
    """Where new files go. Files in a bucket can't be read after switching away from it."""
    if not settings.LIBRARY_BUCKET:
        return folder_id()
    return digest(f"s3:{settings.LIBRARY_ENDPOINT}/{settings.LIBRARY_BUCKET}".encode())


def stores():
    """Where files can be read. After a change to a bucket, the folder stays readable."""
    return {store_id(), folder_id()}


def remote(item):
    """Whether this item is in the bucket."""
    if item.store not in stores():
        raise OSError("Library location changed.")
    return item.store != folder_id()


def client():
    import boto3

    return boto3.client(
        "s3",
        endpoint_url=settings.LIBRARY_ENDPOINT or None,
        region_name=settings.LIBRARY_REGION or None,
        config=Config(
            connect_timeout=4,
            read_timeout=20,
            retries={"max_attempts": 2},
            s3={"addressing_style": "path" if settings.LIBRARY_ENDPOINT else "auto"},
        ),
    )


def key(version):
    if version.store not in stores():
        raise OSError("Library location changed.")
    return f"solvio/files/{version.pk.hex}{version.suffix}"


def put(version, data):
    name = key(version)
    if remote(version):
        client().put_object(Bucket=settings.LIBRARY_BUCKET, Key=name, Body=data)
        return
    path = root() / name
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        if isinstance(data, bytes):
            out.write(data)
        else:
            shutil.copyfileobj(data, out, length=CHUNK)


def open_at(version, start=0):
    name = key(version)
    if remote(version):
        part = {"Range": f"bytes={start}-"} if start else {}
        return client().get_object(Bucket=settings.LIBRARY_BUCKET, Key=name, **part)["Body"]
    stream = (root() / name).open("rb")
    stream.seek(start)
    return stream


@contextmanager
def open_source(version):
    stream = open_at(version)
    try:
        yield stream
    finally:
        stream.close()


def verified_copy(version):
    if version.size > MAX_SIZE:
        raise OSError("This file is too large to copy for an analysis.")
    with open_source(version) as stream:
        result = TemporaryFile()
        try:
            fingerprint = hashlib.sha256()
            remaining = version.size
            while chunk := stream.read(min(remaining + 1, CHUNK)):
                remaining -= len(chunk)
                if remaining < 0:
                    raise OSError("Stored file exceeds expected size.")
                result.write(chunk)
                fingerprint.update(chunk)
            if remaining or fingerprint.hexdigest() != version.sha256:
                raise OSError("Stored file failed integrity check.")
            result.seek(0)
            return result
        except BaseException:
            result.close()
            raise


def read(version):
    with verified_copy(version) as data:
        return data.read()


class Checked:
    """Read a large file once, in order. A wrong size or checksum fails the last read.

    A lost connection to the bucket continues from the same position.
    """

    def __init__(self, version, *, sha256=None):
        self.version, self.sha256 = version, sha256
        self.at, self.stream, self.fingerprint = 0, None, hashlib.sha256()

    def chunk(self, size):
        for attempt in range(5):
            try:
                if not self.stream:
                    self.stream = open_at(self.version, self.at)
                return self.stream.read(size)
            except ERRORS:
                self.close()
                if attempt == 4 or not remote(self.version):
                    raise
                time.sleep(attempt)

    def read(self, size=CHUNK):
        left = self.version.size - self.at
        data = self.chunk(min(size, left)) if left else b""
        if left and not data:
            raise OSError("Stored file is shorter than expected.")
        self.at += len(data)
        self.fingerprint.update(data)
        if data and self.at == self.version.size:
            if self.chunk(1):
                raise OSError("Stored file exceeds expected size.")
            if self.sha256 and self.fingerprint.hexdigest() != self.sha256:
                raise OSError("Stored file failed integrity check.")
        return data

    def close(self):
        if self.stream:
            self.stream.close()
        self.stream = None


def free_space():
    """Bytes that uploads may still use in the folder. Some of the disk always stays free."""
    place = root()
    while not place.exists():
        place = place.parent
    disk = shutil.disk_usage(place)
    return disk.free - min(disk.total // 10, 10 << 30)


class PartsLost(OSError):
    """The bucket no longer has every part of an upload."""


def reason(exc):
    return exc.response["Error"]["Code"] if isinstance(exc, ClientError) else ""


def begin(upload):
    """Make room for a file that arrives in parts. Its parts go to the final place."""
    name = key(upload)
    if remote(upload):
        started = client().create_multipart_upload(Bucket=settings.LIBRARY_BUCKET, Key=name)
        upload.multipart = started["UploadId"]
        return
    path = root() / name
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))


def write_part(upload, number, data):
    name = key(upload)
    if remote(upload):
        try:
            return client().upload_part(
                Bucket=settings.LIBRARY_BUCKET,
                Key=name,
                UploadId=upload.multipart,
                PartNumber=number,
                Body=data,
            )["ETag"]
        except ClientError as exc:
            if reason(exc) == "NoSuchUpload":
                raise PartsLost from exc
            raise
    # Never create the file here: a canceled upload has removed it.
    with os.fdopen(os.open(root() / name, os.O_WRONLY), "wb") as out:
        out.seek((number - 1) * upload.part)
        out.write(data)
    return ""


def assemble(upload):
    """Turn the parts into one file. Doing it twice is harmless."""
    name = key(upload)
    if not remote(upload):
        with (root() / name).open("rb") as done:
            os.fsync(done.fileno())
        # A part that arrives late can't change the file after its checksum was taken.
        (root() / name).chmod(0o400)
        return
    place = dict(Bucket=settings.LIBRARY_BUCKET, Key=name)
    parts = [
        {"PartNumber": int(number), "ETag": etag}
        for number, etag in sorted(upload.parts.items(), key=lambda item: int(item[0]))
    ]
    try:
        client().complete_multipart_upload(
            **place, UploadId=upload.multipart, MultipartUpload={"Parts": parts}
        )
    except ClientError as exc:
        if reason(exc) == "InvalidPart":
            raise PartsLost from exc
        if reason(exc) != "NoSuchUpload":
            raise
        # An earlier try may have finished it without telling us.
        try:
            client().head_object(**place)
        except ClientError as missing:
            raise PartsLost from missing


def duplicate(source, version):
    """Copy a stored file without sending it through this server where possible."""
    if remote(version):
        from boto3.s3.transfer import TransferConfig

        if not remote(source):
            return send(source, version)
        # One request can copy up to 5 GB.
        client().copy(
            dict(Bucket=settings.LIBRARY_BUCKET, Key=key(source)),
            settings.LIBRARY_BUCKET,
            key(version),
            Config=TransferConfig(multipart_threshold=1 << 30, multipart_chunksize=256 << 20),
        )
        return
    old, new = root() / key(source), root() / key(version)
    new.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        # Stored files never change, so two names can share the same contents.
        os.link(old, new)
    except OSError:
        shutil.copyfile(old, new)
        new.chmod(0o600)


def store_file(path, version, stop=None):
    """Keep a finished file of this server as the contents of a version.

    stop is an event that ends a long transfer to the bucket."""
    if remote(version):
        send_file(path, version, stop)
        return
    new = root() / key(version)
    new.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.link(path, new)
    except OSError:
        shutil.copyfile(path, new)
        new.chmod(0o600)


def send(source, version):
    """Copy a file from the folder to the bucket."""
    send_file(root() / key(source), version)


class Stoppable(io.BufferedReader):
    """A file that can't be read any more after an event. Its transfer then ends with an error."""

    def __init__(self, path, stop):
        super().__init__(io.FileIO(path))
        self.stop = stop

    def read(self, size=-1, /):
        if self.stop and self.stop.is_set():
            raise OSError("The transfer was stopped")
        return super().read(size)


def send_file(path, version, stop=None):
    from boto3.exceptions import Boto3Error
    from boto3.s3.transfer import TransferConfig

    with Stoppable(path, stop) as stream:
        try:
            client().upload_fileobj(
                stream,
                settings.LIBRARY_BUCKET,
                key(version),
                Config=TransferConfig(
                    multipart_threshold=64 << 20, multipart_chunksize=32 << 20, max_concurrency=4
                ),
            )
        except Boto3Error as exc:
            raise OSError(str(exc)) from exc


def erase(item):
    """Remove the contents everywhere. During a move, a file can be in both places."""
    name = key(item)
    if settings.LIBRARY_BUCKET:
        bucket, place = client(), dict(Bucket=settings.LIBRARY_BUCKET, Key=name)
        if item.multipart:
            try:
                bucket.abort_multipart_upload(**place, UploadId=item.multipart)
            except ClientError as exc:
                if reason(exc) != "NoSuchUpload":
                    raise
        bucket.delete_object(**place)
    if (root() / name).exists():
        (root() / name).unlink()


def remove(ticket):
    try:
        erase(ticket)
    except ERRORS:
        return False
    ticket.delete()
    return True


def schedule_removal(version):
    ticket, _ = LibraryRemoval.objects.get_or_create(
        pk=version.pk,
        defaults=dict(
            store=version.store,
            suffix=version.suffix,
            multipart=getattr(version, "multipart", ""),
        ),
    )
    transaction.on_commit(lambda: remove(ticket), robust=True)
