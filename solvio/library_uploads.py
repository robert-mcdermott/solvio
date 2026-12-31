"""Large files that arrive in parts, so that a dropped connection costs only one part.

The parts go straight to the folder or bucket. When all are there, a background thread reads the
file once for its checksum. The browser keeps asking until that is done. The thread never uses
the database, so each step is still authorized by the request of the person who uploads.
"""

import logging
import math
import threading
import uuid
from datetime import timedelta
from io import BytesIO

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from . import library_storage as storage
from . import research_files as files
from .access import body, error
from .library_metadata import LIMIT, column_names
from .models import LibraryUpload, LibraryVersion

log = logging.getLogger(__name__)

PART = 16 << 20
# A bucket accepts up to 10,000 parts.
MAX_PARTS = 10_000
MAX_OPEN = 20
# Seconds until a check that nobody asked about may start again in another web process.
LEASE = 60
WAIT = 8
PROCESS = uuid.uuid4().hex
UNAVAILABLE = "Storage unavailable. Nothing is lost. Continue in a moment."


class Check(threading.Thread):
    """Reads one complete upload for its checksum and column names."""

    slots = threading.BoundedSemaphore(2)

    def __init__(self, upload):
        super().__init__(daemon=True, name=f"check-{upload.pk}")
        self.upload, self.source = upload, None
        self.sha256 = self.columns = self.problem = None
        self.finished = threading.Event()

    def run(self):
        try:
            with self.slots:
                storage.assemble(self.upload)
                self.source = storage.Checked(self.upload)
                beginning = b""
                while chunk := self.source.read():
                    if len(beginning) <= LIMIT:
                        beginning += chunk[: LIMIT + 1 - len(beginning)]
                self.columns = column_names(self.upload.name, BytesIO(beginning))
                self.sha256 = self.source.fingerprint.hexdigest()
        except Exception as exc:
            self.problem = exc
        finally:
            if self.source:
                self.source.close()
            self.finished.set()

    @property
    def done(self):
        return self.source.at if self.source else 0


checks = {}
checks_lock = threading.Lock()


def find_check(upload):
    """The check in this process, or None while another process is busy with it."""
    with checks_lock:
        if upload.pk not in checks:
            fresh = upload.checked_at and upload.checked_at > timezone.now() - timedelta(
                seconds=LEASE
            )
            if fresh and upload.checker != PROCESS:
                return None
            checks[upload.pk] = Check(upload)
            checks[upload.pk].start()
        return checks[upload.pk]


def forget(pk):
    with checks_lock:
        checks.pop(pk, None)


def own(request, lab, pk, *, lock=False):
    query = LibraryUpload.objects.select_for_update() if lock else LibraryUpload.objects
    return get_object_or_404(
        query.filter(files.visible(request, lab)), pk=pk, uploader=request.user.pk
    )


def part_size(size):
    """Whole MiB, and large enough for a bucket's limit on the number of parts."""
    needed = math.ceil(size / MAX_PARTS / 1024**2) * 1024**2
    return max(PART, needed)


def missing(upload):
    return [n for n in range(1, files.count_parts(upload) + 1) if str(n) not in upload.parts]


def state(upload, **more):
    return JsonResponse(
        {**files.upload_state(upload), "missing": missing(upload), **more}, headers=files.PRIVATE
    )


def text(value, longest):
    return value if isinstance(value, str) and len(value) <= longest else ""


@require_POST
def start(request):
    """Reserve space for a file, or find the same person's unfinished upload of it."""
    data = body(request)
    name, size = data.get("name"), data.get("size")
    modified, space = data.get("modified"), data.get("project")
    folder, previous = data.get("folder") or "", text(data.get("previous"), 36)
    release = data.get("release")
    if type(size) is not int or not 0 < size <= settings.LIBRARY_MAX_FILE:
        most = settings.LIBRARY_MAX_FILE / 1024**3
        return error(f"Choose a file of up to {most:g} GiB that isn't empty.", 413)
    if type(modified) is not int or not 0 <= modified < 1 << 53:
        modified = 0
    if not files.valid_name(name):
        return error(files.FILE_NAME)
    if (release is not None and not isinstance(release, str)) or not files.valid_release(
        release, previous
    ):
        return error(files.RELEASE)
    upload = LibraryUpload(
        folder=folder,
        name=name,
        previous=previous,
        release=release,
        uploader=request.user.pk or 0,
        size=size,
        modified=modified,
        part=part_size(size),
        store=storage.store_id(),
        suffix="." + name.rsplit(".", 1)[1].lower(),
    )
    version = LibraryVersion(size=size, release=release)

    def reserve():
        lab = files.authorize(request, write=True)
        place = files.locate(request, lab, space)
        if place is None:
            return error("Choose lab files or a shared project.")
        mine = LibraryUpload.objects.filter(
            **place, uploader=request.user.pk, store__in=storage.stores()
        )
        same = mine.filter(
            folder=folder,
            name=name,
            size=size,
            modified=modified,
            previous=previous,
            release=release,
        ).first()
        if same:
            return state(same)
        if mine.count() >= MAX_OPEN:
            return error("Finish or cancel your earlier uploads first.", 409)
        ready = files.allocate(request, space, folder, name, previous or None, version)
        if isinstance(ready, JsonResponse):
            return ready
        for field, value in place.items():
            setattr(upload, field, value)

    with transaction.atomic():
        if answer := reserve():
            return answer
    if files.full_disk(upload, size):
        return error(files.NO_ROOM, 507)
    kept = False
    try:
        storage.begin(upload)
        with transaction.atomic():
            if answer := reserve():
                return answer
            upload.save(force_insert=True)
            kept = True
        return state(upload)
    except storage.ERRORS:
        return error("Storage unavailable. Check the library configuration and retry.", 503)
    finally:
        if not kept:
            storage.schedule_removal(upload)


@require_http_methods(["DELETE", "GET", "POST"])
def upload(request, pk):
    if request.method == "POST":
        return finish(request, pk)
    with transaction.atomic():
        lab = files.authorize(request, write=request.method == "DELETE")
        item = own(request, lab, pk)
        if request.method == "GET":
            return state(item)
        item.delete()
        forget(item.pk)
        return files.listing(request, lab)


@require_http_methods(["PUT"])
def part(request, pk, number):
    with transaction.atomic():
        lab = files.authorize(request, write=True)
        item = own(request, lab, pk)
    if not 1 <= number <= files.count_parts(item):
        return error("Unknown part.")
    expected = min(item.part, item.size - (number - 1) * item.part)
    if str(number) in item.parts:
        return state(item)
    data = request.read(expected + 1)
    if len(data) != expected:
        return error("This part is incomplete. Send it again.")
    try:
        if files.full_disk(item):
            return error(files.NO_ROOM, 507)
        tag = storage.write_part(item, number, data)
    except storage.PartsLost:
        return again(request, pk, item.multipart)
    except storage.ERRORS:
        return error(UNAVAILABLE, 503)
    with transaction.atomic():
        lab = files.authorize(request, write=True)
        sent, item = item, own(request, lab, pk, lock=True)
        # Another part may have found that the upload had to start over.
        if sent.multipart != item.multipart:
            return state(item)
        item.parts[str(number)] = tag
        item.updated = timezone.now()
        item.save(update_fields=["parts", "updated"])
    return JsonResponse({"received": files.upload_state(item)["received"]}, headers=files.PRIVATE)


def again(request, pk, lost):
    """The bucket dropped an unfinished upload, for example by a cleanup rule. Start it over once."""
    try:
        with transaction.atomic():
            item = own(request, files.authorize(request, write=True), pk, lock=True)
            if item.multipart == lost:
                storage.begin(item)
                item.parts = {}
                item.save(update_fields=["parts", "multipart"])
        return state(item)
    except storage.ERRORS:
        return error(UNAVAILABLE, 503)


def finish(request, pk):
    """Check a complete upload and turn it into a version of a file."""
    data = body(request)
    previous = data.get("previous")
    with transaction.atomic():
        lab = files.authorize(request, write=True)
        item = own(request, lab, pk)
    if missing(item):
        return state(item)
    check = find_check(item)
    if not (check and check.finished.wait(WAIT)):
        if not check:
            return state(item, checking=item.checked)
        with transaction.atomic():
            LibraryUpload.objects.filter(pk=pk).update(
                checker=PROCESS, checked=check.done, checked_at=timezone.now()
            )
        return state(item, checking=check.done)
    if check.problem:
        forget(item.pk)
        if isinstance(check.problem, storage.PartsLost):
            return again(request, pk, check.upload.multipart)
        if isinstance(check.problem, storage.ERRORS):
            return error(UNAVAILABLE, 503)
        log.error("An upload could not be checked", exc_info=check.problem)
        return error("Solvio could not check this file. The log of the server says why.")
    space = files.space_of(item)
    try:
        with transaction.atomic():
            lab = files.authorize(request, write=True)
            item = own(request, lab, pk, lock=True)
            # Someone can have moved or renamed the file, and this is still its next version.
            follows = item.previous and LibraryVersion.objects.filter(
                pk=item.previous, file__in=files.accessible(request, lab)
            ).select_related("file")
            if follows and (last := follows.first()) and last.suffix == item.suffix:
                if files.space_of(last.file) == space:
                    item.folder, item.name = last.file.folder, last.file.name
            version = LibraryVersion(
                pk=item.pk,
                # The person can drop a label that the file has got meanwhile.
                release=None if data.get("release", "") is None else item.release,
                uploader=item.uploader,
                size=item.size,
                sha256=check.sha256,
                suffix=item.suffix,
                store=item.store,
                columns=check.columns,
            )
            # Someone else can have added a version meanwhile. The person sees that first.
            before = (item.previous if previous is None else text(previous, 36)) or None
            lab = files.allocate(
                request, space, item.folder, item.name, before, version, upload=item
            )
            if isinstance(lab, JsonResponse):
                return lab
            if problem := files.enter(request, lab, space, version):
                return problem
            item.delete()
            answer = files.listing(request, lab)
    except IntegrityError:
        return error("This file changed. Refresh the library.", 409)
    forget(pk)
    return answer
