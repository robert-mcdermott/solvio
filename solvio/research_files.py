"""Workspace-scoped native files and content-addressed chat inputs."""

import hashlib
import re
import uuid
from collections import Counter
from urllib.parse import quote

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q, Sum
from django.http import Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils.http import content_disposition_header
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods

from . import library_storage as storage
from . import worker_pool
from .access import allowed, body, error, is_guest, projects, scope, writable
from .audit import record
from .db_scope import bind_workspace
from .library_contract import MAX_SIZE
from .library_metadata import column_names
from .models import LibraryFile, LibraryVersion

MAX_FILES = 200
MAX_VERSIONS = 50
PRIVATE = {"Cache-Control": "private, no-store"}


def authorize(request, *, write=False, owner=False):
    if not allowed(request.user) or is_guest(request.user) or not request.user.is_active:
        raise Http404
    lab = writable(request, owner_only=owner) if write else scope(request, lock=True)
    bind_workspace(request.user.pk, lab.pk if lab else None)
    if write and not lab:
        User.objects.select_for_update().get(pk=request.user.pk)
    return lab


def accessible(request, lab):
    visible = Q(project__in=projects(request))
    if not lab:
        visible |= Q(owner=request.user)
    return LibraryFile.objects.filter(visible)


def aliases(request, lab):
    entries = list(projects(request).values_list("pk", "title"))
    names = {pk: slugify(title) or "project" for pk, title in entries}
    counts = Counter(names.values())
    return {
        pk: f"{name}~{pk.hex}" if counts[name] > 1 or name == "me" else name
        for pk, name in names.items()
    } | ({} if lab else {None: "me"})


def mention(file, folders):
    return f"@{folders[file.project_id]}/{quote(file.name, safe='')}"


def listing(request, lab, *, prepared=None):
    folders = aliases(request, lab)
    items = []
    versions_query = LibraryVersion.objects.defer("preparation").annotate(
        prepared_copy=Q(preparation__isnull=False)
    )
    for file in (
        accessible(request, lab)
        .order_by("name")
        .prefetch_related(Prefetch("versions", queryset=versions_query))
    ):
        versions = file.versions.all()
        items.append(
            {
                "id": file.pk,
                "name": file.name,
                "project": file.project_id,
                "mention": mention(file, folders),
                "description": file.description,
                "columns": versions[0].columns if versions else None,
                "versions": [
                    {
                        "id": v.pk,
                        "number": v.number,
                        "size": v.size,
                        "sha256": v.sha256,
                        "created": v.created,
                        **({"release": v.release} if v.release else {}),
                        **({"prepared": True} if v.prepared_copy else {}),
                    }
                    for v in versions
                ],
            }
        )
    return JsonResponse(
        {
            "files": items,
            "quota": settings.LIBRARY_QUOTA,
            "maxSize": MAX_SIZE,
            **({"prepared": prepared} if prepared else {}),
            "write": not lab or lab.role != "reader",
            "delete": not lab or lab.role == "owner",
        },
        headers=PRIVATE,
    )


def valid_name(name):
    return (
        isinstance(name, str)
        and re.fullmatch(r"[\w-][\w .()-]{0,118}\.[a-zA-Z0-9]{1,16}", name)
        and len(name) <= 120
    )


def check_inspection(request, lab, project, pin, *, exact_scope=False):
    scope = Q(project=project)
    if not exact_scope:
        scope |= Q(owner=request.user)
    return accessible(request, lab).filter(
        scope,
        name=pin.name,
        versions__pk=pin.id,
        versions__number=pin.number,
        versions__sha256=pin.sha256,
        versions__store=storage.store_id(),
    ).exists() and not is_guest(request.user)


def can_investigate(lab):
    return bool(
        lab
        and lab.role in {"owner", "editor"}
        and str(lab.pk) in worker_pool.labs()
        and str(lab.pk) in settings.LIBRARY_COMPUTE_LABS
    )


@sync_to_async
@transaction.atomic
def runner_source(request, pin, *, investigation=False):
    """Only the library investigation route may request opt-in project access."""
    lab = authorize(request)
    if lab and not (investigation and can_investigate(lab)):
        raise Http404
    return get_object_or_404(
        LibraryVersion.objects.select_related("file"),
        pk=pin.id,
        number=pin.number,
        sha256=pin.sha256,
        file__in=accessible(request, lab),
        file__name=pin.name,
        store=storage.store_id(),
    )


def check_pins(request, lab, project, run):
    expected = [run.input]
    if (
        run.settings.kind
        in (
            "mixed",
            "regression",
            "survivalValidation",
            "factors",
            "workflowComparison",
            "adjustedCohorts",
        )
        and run.settings.plan.external
    ):
        expected.append(run.settings.plan.external)
    if run.settings.kind in ("factors", "adjustedCohorts") and run.settings.plan.transport:
        expected.append(run.settings.plan.transport)
    if len(run.files) != len(expected) or is_guest(request.user):
        return False
    allowed_files = accessible(request, lab).filter(Q(project=project) | Q(owner=request.user))
    template = run.template
    if run.settings.kind in ("workflowComparison", "adjustedCohorts") or template:
        allowed_files = allowed_files.filter(project=project)
    if (
        template
        and not LibraryVersion.objects.filter(
            file__in=allowed_files,
            pk=template.id,
            number=template.number,
            sha256=template.sha256,
            store=storage.store_id(),
            suffix=".json",
            size__lte=16 * 1024,
        ).exists()
    ):
        return False
    seen_files = set()
    for pin, digest in zip(run.files, expected, strict=True):
        version = LibraryVersion.objects.filter(
            file__in=allowed_files,
            pk=pin.id,
            number=pin.number,
            sha256=digest,
            store=storage.store_id(),
            suffix="." + pin.format,
        ).first()
        if not version or version.file_id in seen_files:
            return False
        seen_files.add(version.file_id)
    return True


def log(lab, user, action, file, version):
    record(
        lab,
        user,
        "library." + action,
        project=str(file.project_id),
        file=str(file.pk),
        version=version.number,
    )


def allocate(request, project_id, name, previous, version):
    """Validate under lock both before storing bytes and before publishing metadata."""
    lab = authorize(request, write=True)
    if project_id:
        project = get_object_or_404(projects(request), pk=project_id)
        files = LibraryFile.objects.filter(project=project)
        owner = None
    elif not lab:
        owner, project = request.user, None
        files = LibraryFile.objects.filter(owner=owner)
    else:
        return error("Select a shared project.")
    used = LibraryVersion.objects.filter(file__in=files).aggregate(total=Sum("size"))["total"] or 0
    if used + version.size > settings.LIBRARY_QUOTA:
        return error("This library is full, including previous versions.", 413)
    file = files.filter(name=name).first()
    if file:
        latest = file.versions.first()
        if str(latest.pk) != previous:
            return error(
                "File already exists or changed. Refresh the library and use New version.",
                409,
            )
        if version.release and file.versions.filter(release=version.release).exists():
            return error(
                "This file already has a version in that release. Use a new release label.", 409
            )
        if latest.number >= MAX_VERSIONS:
            return error("Version limit reached. Use another filename.")
        version.number = latest.number + 1
    else:
        if previous:
            return error("Select the same filename for a new version.", 409)
        if files.count() >= MAX_FILES:
            return error("File limit reached for this library.")
        file = LibraryFile(name=name, project=project, owner=owner)
        version.number = 1
    version.file = file
    return lab


@require_http_methods(["GET", "POST"])
def collection(request):
    with transaction.atomic():
        lab = authorize(request, write=request.method == "POST")
        if request.method == "GET":
            return listing(request, lab)

    upload = request.FILES.get("file")
    if not upload or not upload.size or upload.size > MAX_SIZE:
        return error("Choose a nonempty file up to 256 MiB.")
    name = upload.name
    if not valid_name(name):
        return error(
            "Use a filename with an extension, up to 120 characters. Use letters, digits, spaces, dots, underscores, parentheses or hyphens."
        )
    project_id = request.POST.get("project")
    previous = request.POST.get("previous")
    label = request.POST.get("release")
    if label is not None and (
        not previous or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,47}", label)
    ):
        return error("Use a short release label on a new version of an existing file.")
    try:
        project_id = uuid.UUID(project_id) if project_id else None
    except ValueError as exc:
        raise Http404 from exc
    fingerprint = hashlib.sha256()
    for chunk in upload.chunks(storage.CHUNK):
        fingerprint.update(chunk)
    upload.seek(0)
    version = LibraryVersion(
        release=label,
        uploader=request.user.pk,
        size=upload.size,
        sha256=fingerprint.hexdigest(),
        suffix="." + name.rsplit(".", 1)[1].lower(),
        store=storage.store_id(),
    )
    return publish_file(request, project_id, name, previous, version, upload.file)


def publish_file(
    request, project_id, name, previous, version, stream, validate=None, *, description=""
):
    cleanup = False
    try:
        with transaction.atomic():
            pending = allocate(request, project_id, name, previous, version)
            if isinstance(pending, JsonResponse):
                return pending
        # Never hold the SQLite write lock or a lab lock across an S3 transfer.
        version.columns = column_names(name, stream)
        cleanup = True
        storage.put(version, stream)
        with transaction.atomic():
            lab = allocate(request, project_id, name, previous, version)
            if isinstance(lab, JsonResponse):
                return lab
            if validate:
                validate()
            file = version.file
            if version.number == 1:
                file.description = description
                file.save(force_insert=True)
            version.save(force_insert=True)
            log(lab, request.user, "upload", file, version)
            response = listing(request, lab, prepared=version.pk if description else None)
        cleanup = False
        return response
    except storage.ERRORS:
        return error("Storage unavailable. Check the library configuration and retry.", 503)
    except IntegrityError:
        return error("This file changed. Refresh the library.", 409)
    finally:
        if cleanup:
            storage.schedule_removal(version)


@require_http_methods(["DELETE", "PATCH"])
@transaction.atomic
def manage(request, pk):
    lab = authorize(request, write=True, owner=request.method == "DELETE")
    file = get_object_or_404(accessible(request, lab), pk=pk)
    latest = file.versions.first()
    data = body(request)
    if data.get("previous") != str(latest.pk):
        return error("File changed. Refresh before continuing.", 409)
    if data.get("expectedName", file.name) != file.name:
        return error("File renamed. Refresh before continuing.", 409)
    if request.method == "PATCH" and "description" in data:
        note = data["description"]
        if not isinstance(note, str) or len(note) > 400 or "name" in data:
            return error("Use a file description of up to 400 characters.")
        if data.get("previousDescription") != file.description:
            return error("Description changed. Refresh before continuing.", 409)
        file.description = " ".join(note.split())
        file.save(update_fields=["description"])
        log(lab, request.user, "describe", file, latest)
        return listing(request, lab)
    if request.method == "DELETE":
        log(lab, request.user, "delete", file, latest)
        file.delete()
    else:
        name = data.get("name")
        if not valid_name(name) or not name.lower().endswith(latest.suffix):
            return error("Choose a valid filename and keep the extension.")
        if LibraryFile.objects.filter(owner=file.owner, project=file.project, name=name).exists():
            return error("Choose a different filename.", 409)
        file.name = name
        file.save(update_fields=["name"])
        log(lab, request.user, "rename", file, latest)
    return listing(request, lab)


@require_http_methods(["GET"])
def download(request, pk):
    with transaction.atomic():
        lab = authorize(request)
        version = get_object_or_404(LibraryVersion, pk=pk, file__in=accessible(request, lab))
    try:
        data = storage.verified_copy(version)
    except storage.ERRORS:
        return error("File unavailable or checksum mismatch. No other version was used.", 503)
    try:
        with transaction.atomic():
            lab = authorize(request)
            file = get_object_or_404(accessible(request, lab), versions=pk)
            log(lab, request.user, "download", file, version)
        headers = {
            **PRIVATE,
            "Content-Disposition": content_disposition_header(True, file.name),
            "Content-Length": str(version.size),
            "X-Content-Type-Options": "nosniff",
            "Content-Type": "application/octet-stream",
        }
        if version.size <= storage.CHUNK:
            with data:
                return HttpResponse(data.read(), headers=headers)
        # A sync FileResponse would be materialized in full under ASGI.
        if hasattr(request, "scope"):
            return StreamingHttpResponse(AsyncChunks(data), headers=headers)
        return StreamingHttpResponse(Chunks(data), headers=headers)
    except BaseException:
        data.close()
        raise


class AsyncChunks:
    def __init__(self, data):
        self.data = data

    async def __aiter__(self):
        read = sync_to_async(self.data.read, thread_sensitive=False)
        while chunk := await read(storage.CHUNK):
            yield chunk

    def close(self):
        self.data.close()


class Chunks(AsyncChunks):
    def __iter__(self):
        return iter(lambda: self.data.read(storage.CHUNK), b"")
