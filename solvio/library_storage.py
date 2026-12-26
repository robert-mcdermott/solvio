"""Private immutable objects. User-visible names never become storage paths."""

import hashlib
import os
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryFile

from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.db import transaction

from .models import LibraryRemoval

CHUNK = 512 * 1024
ERRORS = (OSError, BotoCoreError, ClientError)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def root():
    return Path(settings.LIBRARY_ROOT or settings.LOCAL / "library").resolve()


def store_id():
    # Fail closed on configuration changes, including switching away from S3.
    location = (
        f"s3:{settings.LIBRARY_ENDPOINT}/{settings.LIBRARY_BUCKET}"
        if settings.LIBRARY_BUCKET
        else f"local:{root()}"
    )
    return digest(location.encode())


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
    if version.store != store_id():
        raise OSError("Library location changed.")
    return f"solvio/files/{version.pk.hex}{version.suffix}"


def put(version, data):
    name = key(version)
    if settings.LIBRARY_BUCKET:
        client().put_object(Bucket=settings.LIBRARY_BUCKET, Key=name, Body=data)
        return
    path = root() / name
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        if isinstance(data, bytes):
            out.write(data)
        else:
            shutil.copyfileobj(data, out, length=CHUNK)


@contextmanager
def open_source(version):
    name = key(version)
    if settings.LIBRARY_BUCKET:
        stream = client().get_object(Bucket=settings.LIBRARY_BUCKET, Key=name)["Body"]
    else:
        stream = (root() / name).open("rb")
    try:
        yield stream
    finally:
        stream.close()


def verified_copy(version):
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


def remove(ticket):
    try:
        name = key(ticket)
        if settings.LIBRARY_BUCKET:
            client().delete_object(Bucket=settings.LIBRARY_BUCKET, Key=name)
        else:
            (root() / name).unlink(missing_ok=True)
    except ERRORS:
        return False
    ticket.delete()
    return True


def schedule_removal(version):
    ticket = LibraryRemoval.objects.create(
        pk=version.pk, store=version.store, suffix=version.suffix
    )
    transaction.on_commit(lambda: remove(ticket), robust=True)
