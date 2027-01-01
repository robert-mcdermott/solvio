"""Workspace-scoped native files and content-addressed chat inputs."""

import csv
import hashlib
import re
import uuid
import zlib
from collections import Counter
from contextlib import nullcontext
from copy import copy
from datetime import timedelta
from itertools import islice
from urllib.parse import quote

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q, Sum
from django.db.models.fields.json import KT
from django.http import Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import large_files, pdf_files, worker_pool
from . import library_storage as storage
from .access import allowed, body, error, is_guest, projects, scope, writable
from .audit import record
from .db_scope import bind_workspace
from .library_contract import MAX_SIZE
from .library_metadata import column_names
from .models import LibraryFile, LibraryFolder, LibraryUpload, LibraryVersion

MAX_FILES = 1000
MAX_FOLDERS = 200
MAX_VERSIONS = 50
# A folder path has up to this many levels.
MAX_DEPTH = 5
PREVIEW = 128 * 1024
# Unfinished uploads are removed after this many days without a new part.
KEEP_UPLOADS = 7
SPACE = "lab"
PRIVATE = {"Cache-Control": "private, no-store"}
FOLDER_NAME = (
    "Use folder names of up to 60 letters, digits, spaces, dots, underscores, parentheses or "
    f"hyphens, up to {MAX_DEPTH} levels deep."
)
FILE_NAME = (
    "Use a filename with an extension, up to 120 characters. Use letters, digits, spaces, dots, "
    "underscores, parentheses or hyphens."
)
NO_ROOM = "The server is almost out of disk space. Ask your administrator to make room."
NO_SPACE = (
    "There is not enough space left here. Earlier versions, recently deleted files and "
    "unfinished uploads count too."
)
TOO_MANY_FOLDERS = f"A space can have up to {MAX_FOLDERS} folders."


def authorize(request, *, write=False, owner=False):
    if not allowed(request.user) or is_guest(request.user) or not request.user.is_active:
        raise Http404
    lab = writable(request, owner_only=owner) if write else scope(request, lock=True)
    bind_workspace(request.user.pk, lab.pk if lab else None)
    if write and not lab:
        User.objects.select_for_update().get(pk=request.user.pk)
    return lab


def visible(request, lab):
    """Spaces of this workspace. Files outside a project belong to the person or the lab."""
    return Q(project__in=projects(request)) | (Q(lab=lab) if lab else Q(owner=request.user))


def workspace_files(user, lab, project):
    """The same for work without a request: the person's or lab's own files and those of one project."""
    own = Q(lab=lab) if lab else Q(owner=user)
    return LibraryFile.objects.filter(own | Q(project=project) if project else own, deleted=None)


def accessible(request, lab):
    return LibraryFile.objects.filter(visible(request, lab), deleted=None)


def space_of(file):
    """The space as the browser names it. None is the person's own."""
    return file.project_id or (SPACE if file.lab_id else None)


def locate(request, lab, space):
    """The fields that select one space, after checking access. None if none was chosen."""
    if space == SPACE and lab:
        return dict(lab=lab)
    if space:
        try:
            return dict(project=get_object_or_404(projects(request), pk=uuid.UUID(str(space))))
        except ValueError as exc:
            raise Http404 from exc
    return None if lab else dict(owner=request.user)


def valid_folder(path):
    parts = path.split("/") if isinstance(path, str) and len(path) <= 200 else []
    return path == "" or (
        0 < len(parts) <= MAX_DEPTH
        and all(re.fullmatch(r"\w(?:[\w .()-]{0,58}[\w)])?", part) for part in parts)
    )


def keep_folder(place, path):
    """Record a folder and those above it, so that it stays when its last file leaves."""
    parts = path.split("/") if path else []
    paths = ["/".join(parts[: i + 1]) for i in range(len(parts))]
    known = LibraryFolder.objects.filter(**place)
    missing = set(paths) - set(known.filter(path__in=paths).values_list("path", flat=True))
    if missing and known.count() + len(missing) > MAX_FOLDERS:
        return False
    for item in sorted(missing):
        LibraryFolder(path=item, **place).save(force_insert=True)
    return True


def removable(file, user, lab):
    """Owners remove any file. Editors remove those that nobody else added a version to."""
    if not lab or lab.role == "owner":
        return True
    return lab.role == "editor" and all(v.uploader == user.pk for v in file.versions.all())


def aliases(request, lab):
    return named_spaces(projects(request).only("title"), lab)


def named_spaces(found, lab):
    """How a mention names each space. Two projects with the same title need more than that."""
    names = {p.pk: slugify(p.title) or "project" for p in found}
    counts = Counter(names.values())
    return {
        pk: f"{name}~{pk.hex}" if counts[name] > 1 or name == ("lab" if lab else "me") else name
        for pk, name in names.items()
    } | {None: "lab" if lab else "me"}


def mention(file, folders):
    path = [*file.folder.split("/"), file.name] if file.folder else [file.name]
    return "/".join([f"@{folders[file.project_id]}", *(quote(part, safe="") for part in path)])


def people(files):
    """Names for the numbers of the people who added these files."""
    keys = {v.uploader for f in files for v in f.versions.all()}
    return dict(User.objects.filter(pk__in=keys).values_list("pk", "username"))


def limit(place):
    if settings.LIBRARY_QUOTA:
        return settings.LIBRARY_QUOTA
    return settings.LIBRARY_PERSONAL_SPACE if "owner" in place else settings.LIBRARY_SHARED_SPACE


def used_by_space(visible_files, visible_uploads):
    """Bytes by project, and None for files outside a project. Uploads count in full."""
    totals = Counter()
    for query, size in ((visible_files, "versions__size"), (visible_uploads, "size")):
        for project, total in query.values_list("project").annotate(Sum(size)):
            totals[project] += total or 0
    return totals


def upload_state(upload):
    last = upload.size - (count_parts(upload) - 1) * upload.part
    received = len(upload.parts) * upload.part
    if str(count_parts(upload)) in upload.parts:
        received += last - upload.part
    return {
        "id": upload.pk,
        "name": upload.name,
        "size": upload.size,
        "modified": upload.modified,
        "project": upload.project_id,
        "folder": upload.folder,
        "previous": upload.previous,
        "release": upload.release,
        "part": upload.part,
        "received": received,
        "until": upload.updated + timedelta(days=KEEP_UPLOADS),
    }


def count_parts(upload):
    return -(-upload.size // upload.part)


def listing(request, lab, *, prepared=None):
    folders = aliases(request, lab)
    items = []
    versions_query = LibraryVersion.objects.defer("preparation", "origin").annotate(
        prepared_copy=Q(preparation__isnull=False),
        origin_turn=KT("origin__turn"),
        origin_file=KT("origin__file"),
        # The number of the public study that this table was saved from.
        origin_study=KT("origin__accession"),
    )
    files = list(
        accessible(request, lab)
        .order_by("name")
        .prefetch_related(Prefetch("versions", queryset=versions_query))
    )
    read = pdf_files.read_versions(files)
    names = people(files)
    uploads = LibraryUpload.objects.filter(visible(request, lab))
    for file in files:
        versions = file.versions.all()
        items.append(
            {
                "id": file.pk,
                "name": file.name,
                "project": file.project_id,
                "folder": file.folder,
                "remove": removable(file, request.user, lab),
                "by": names.get(versions[0].uploader) if versions else None,
                "mention": mention(file, folders),
                "description": file.description,
                "columns": versions[0].columns if versions else None,
                **({"paper": read[versions[0].pk]} if versions and versions[0].pk in read else {}),
                "versions": [
                    {
                        "id": v.pk,
                        "number": v.number,
                        "size": v.size,
                        "sha256": v.sha256,
                        "created": v.created,
                        **({"release": v.release} if v.release else {}),
                        **({"prepared": True} if v.prepared_copy else {}),
                        # A result of a chat, by the question and the name it has there.
                        **(
                            {"made": {"turn": v.origin_turn, "file": v.origin_file}}
                            if v.origin_turn
                            else {"study": v.origin_study}
                            if v.origin_study
                            else {}
                        ),
                    }
                    for v in versions
                ],
            }
        )
    return JsonResponse(
        {
            "files": items,
            "folders": list(
                LibraryFolder.objects.filter(visible(request, lab))
                .order_by("path")
                .values("project", "path")
            ),
            "keepDeleted": settings.LIBRARY_KEEP_DELETED,
            "quota": limit({"lab": lab} if lab else {"owner": request.user}),
            "projectQuota": limit({"project": None}),
            "used": [
                {"project": project, "size": size}
                for project, size in used_by_space(
                    LibraryFile.objects.filter(visible(request, lab)), uploads
                ).items()
            ],
            "uploads": [
                upload_state(u)
                for u in uploads.filter(uploader=request.user.pk).order_by("updated")
            ],
            "maxSize": settings.LIBRARY_MAX_FILE,
            **({"prepared": prepared} if prepared else {}),
            "write": not lab or lab.role != "reader",
            "delete": not lab or lab.role != "reader",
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
        scope |= Q(project=None)
    return accessible(request, lab).filter(
        scope,
        name=pin.name,
        versions__pk=pin.id,
        versions__number=pin.number,
        versions__sha256=pin.sha256,
        versions__store__in=storage.stores(),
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
        store__in=storage.stores(),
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
    allowed_files = accessible(request, lab).filter(Q(project=project) | Q(project=None))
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
            store__in=storage.stores(),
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
            store__in=storage.stores(),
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
        project=str(space_of(file)),
        file=str(file.pk),
        version=version.number,
    )


def in_use(place, upload=None):
    """Bytes of a space that are in use, or promised to other uploads."""
    arriving = LibraryUpload.objects.filter(**place).exclude(pk=upload.pk if upload else None)
    return sum(used_by_space(LibraryFile.objects.filter(**place), arriving).values())


def allocate(request, space, folder, name, previous, version, *, upload=None, beside=()):
    """Validate under lock both before storing bytes and before publishing metadata.

    beside has the other new versions that are added in the same step."""
    lab = authorize(request, write=True)
    place = locate(request, lab, space)
    if place is None:
        return error("Choose lab files or a shared project.")
    if not valid_folder(folder):
        return error(FOLDER_NAME)
    if not lab or lab.role == "owner":
        purge(**place)
    if in_use(place, upload) + version.size + sum(v.size for v in beside) > limit(place):
        return error(NO_SPACE, 413)
    files = LibraryFile.objects.filter(**place, deleted=None)
    file = files.filter(folder=folder, name=name).first()
    if file:
        latest = file.versions.first()
        if str(latest.pk) != previous:
            return error(
                "File already exists or changed. Refresh the library and use New version.",
                409,
            )
        if version.release and file.versions.filter(release=version.release).exists():
            # Its contents have arrived already, so the browser offers to save it without the label.
            taken = "This file already has a version in that release."
            if upload:
                return error(taken, 422)
            return error(taken + " Use a new release label.", 409)
        if latest.number >= MAX_VERSIONS:
            return error("Version limit reached. Use another filename.")
        version.number = latest.number + 1
    else:
        if previous:
            return error("Select the same filename for a new version.", 409)
        if files.count() + sum(v.number == 1 for v in beside) >= MAX_FILES:
            return error(FULL)
        file = LibraryFile(name=name, folder=folder, **place)
        version.number = 1
    version.file = file
    return lab


FULL = f"This space has {MAX_FILES:,} files, which is the limit. Delete some first."
RELEASE = "Use a short release label on a new version of an existing file."


def valid_release(label, previous):
    if label is None:
        return True
    return bool(previous) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,47}", label))


def full_disk(version, extra=0):
    """Whether the folder has no room for this many more bytes. A bucket has no such limit."""
    return not storage.remote(version) and storage.free_space() <= extra


@require_http_methods(["GET", "POST"])
def collection(request):
    with transaction.atomic():
        lab = authorize(request, write=request.method == "POST")
        if request.method == "GET":
            return listing(request, lab)

    upload = request.FILES.get("file")
    if not upload or not upload.size or upload.size > MAX_SIZE:
        return error("Choose a nonempty file up to 256 MiB, or send a larger one in parts.")
    name = upload.name
    if not valid_name(name):
        return error(FILE_NAME)
    space = request.POST.get("project")
    folder = request.POST.get("folder", "")
    previous = request.POST.get("previous")
    label = request.POST.get("release")
    if not valid_release(label, previous):
        return error(RELEASE)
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
    return publish_file(request, space, name, previous, version, upload.file, folder=folder)


def enter(request, lab, space, version, description=""):
    """Add an allocated version, whose contents are stored, to the list of files."""
    file = version.file
    if version.number == 1:
        if not keep_folder(locate(request, lab, space), file.folder):
            return error(TOO_MANY_FOLDERS)
        file.description = description
        file.save(force_insert=True)
    version.save(force_insert=True)
    log(lab, request.user, "upload", file, version)
    large_files.added(request.user, lab, version)
    pdf_files.added(version)


def publish_file(
    request,
    space,
    name,
    previous,
    version,
    stream,
    validate=None,
    *,
    description="",
    folder="",
    source=None,
):
    """Store a new version from a stream, or from a stored version that it copies."""
    cleanup = False
    try:
        with transaction.atomic():
            pending = allocate(request, space, folder, name, previous, version)
            if isinstance(pending, JsonResponse):
                return pending
        # Never hold the SQLite write lock or a lab lock across an S3 transfer.
        if full_disk(version, version.size):
            return error(NO_ROOM, 507)
        version.columns = source.columns if source else column_names(name, stream)
        cleanup = True
        if source:
            storage.duplicate(source, version)
        else:
            storage.put(version, stream)
        with transaction.atomic():
            lab = allocate(request, space, folder, name, previous, version)
            if isinstance(lab, JsonResponse):
                return lab
            if validate:
                validate()
            if problem := enter(request, lab, space, version, description):
                return problem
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
    lab = authorize(request, write=True)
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
        if not removable(file, request.user, lab):
            raise PermissionDenied
        log(lab, request.user, "delete", file, latest)
        file.deleted = timezone.now()
        file.save(update_fields=["deleted"])
        large_files.recheck()
        return listing(request, lab)
    name, folder = data.get("name", file.name), data.get("folder", file.folder)
    if not valid_name(name) or not name.lower().endswith(latest.suffix):
        return error("Choose a valid filename and keep the extension.")
    if not valid_folder(folder):
        return error(FOLDER_NAME)
    place = locate(request, lab, space_of(file))
    if LibraryFile.objects.filter(**place, folder=folder, name=name, deleted=None).exists():
        return error("Choose a different filename.", 409)
    if not keep_folder(place, folder):
        return error(TOO_MANY_FOLDERS)
    moved = folder != file.folder
    file.name, file.folder = name, folder
    file.save(update_fields=["name", "folder"])
    log(lab, request.user, "move" if moved else "rename", file, latest)
    return listing(request, lab)


def cutoff():
    return timezone.now() - timedelta(days=settings.LIBRARY_KEEP_DELETED)


def trashed(request, lab):
    return LibraryFile.objects.filter(visible(request, lab), deleted__gte=cutoff())


@require_GET
@transaction.atomic
def deleted(request):
    """Files that can still be restored."""
    lab = authorize(request)
    files = list(trashed(request, lab).order_by("-deleted").prefetch_related("versions"))
    keep = timedelta(days=settings.LIBRARY_KEEP_DELETED)
    return JsonResponse(
        {
            "files": [
                {
                    "id": f.pk,
                    "name": f.name,
                    "project": f.project_id,
                    "folder": f.folder,
                    "size": sum(v.size for v in f.versions.all()),
                    "until": f.deleted + keep,
                    "remove": removable(f, request.user, lab),
                }
                for f in files
            ]
        },
        headers=PRIVATE,
    )


@require_http_methods(["DELETE", "POST"])
@transaction.atomic
def recover(request, pk):
    """Bring back a deleted file, or remove it and its versions at once."""
    lab = authorize(request, write=True)
    file = get_object_or_404(trashed(request, lab), pk=pk)
    if not removable(file, request.user, lab):
        raise PermissionDenied
    latest = file.versions.first()
    if request.method == "DELETE":
        log(lab, request.user, "erase", file, latest)
        file.delete()
        return JsonResponse({}, headers=PRIVATE)
    place = locate(request, lab, space_of(file))
    if LibraryFile.objects.filter(
        **place, folder=file.folder, name=file.name, deleted=None
    ).exists():
        return error(
            f"There is a newer file named {file.name} in the same folder. Rename or move that one first.",
            409,
        )
    if LibraryFile.objects.filter(**place, deleted=None).count() >= MAX_FILES:
        return error(FULL, 409)
    if not keep_folder(place, file.folder):
        return error(TOO_MANY_FOLDERS)
    file.deleted = None
    file.save(update_fields=["deleted"])
    log(lab, request.user, "restore", file, latest)
    return listing(request, lab)


@transaction.atomic
def purge(**place):
    """Remove deleted files and unfinished uploads whose time is over. Removing a row also schedules its contents."""
    idle = timezone.now() - timedelta(days=KEEP_UPLOADS)
    LibraryUpload.objects.filter(updated__lt=idle, **place).delete()
    over = LibraryFile.objects.filter(deleted__lt=cutoff(), **place)
    return over.delete()[1].get("solvio.LibraryFile", 0)


@require_http_methods(["DELETE", "PATCH", "POST"])
@transaction.atomic
def folders(request):
    lab = authorize(request, write=True)
    data = body(request)
    place = locate(request, lab, data.get("project"))
    path = data.get("path")
    if place is None:
        return error("Choose lab files or a shared project.")
    if not path or not valid_folder(path):
        return error(FOLDER_NAME)
    known = LibraryFolder.objects.filter(**place)
    if request.method == "POST":
        if known.filter(path=path).exists():
            return error("This folder already exists.", 409)
        if not keep_folder(place, path):
            return error(TOO_MANY_FOLDERS)
        return listing(request, lab)
    folder = get_object_or_404(known, path=path)
    # SQLite ignores case in a prefix search, so compare the paths here.
    inside = path + "/"
    files = [
        f
        for f in LibraryFile.objects.filter(**place, deleted=None).prefetch_related("versions")
        if (f.folder + "/").startswith(inside)
    ]
    below = [folder, *(f for f in known if f.path.startswith(inside))]
    if request.method == "DELETE":
        if not all(removable(f, request.user, lab) for f in files):
            return error(
                "This folder has files that other people added. Only the lab owner can delete them.",
                403,
            )
        for file in files:
            log(lab, request.user, "delete", file, file.versions.all()[0])
        LibraryFile.objects.filter(pk__in=[f.pk for f in files]).update(deleted=timezone.now())
        LibraryFolder.objects.filter(pk__in=[f.pk for f in below]).delete()
        large_files.recheck()
        return listing(request, lab)
    to = data.get("to")
    if not to or not valid_folder(to) or (to + "/").startswith(path + "/"):
        return error(FOLDER_NAME)
    if known.filter(path=to).exists():
        return error("This folder already exists.", 409)
    arriving = [
        u for u in LibraryUpload.objects.filter(**place) if (u.folder + "/").startswith(inside)
    ]
    paths = [*(f.path for f in below), *(u.folder for u in arriving)]
    if any(not valid_folder(to + p[len(path) :]) for p in paths):
        return error(FOLDER_NAME)
    parent = to.rpartition("/")[0]
    if not keep_folder(place, parent):
        return error(TOO_MANY_FOLDERS)
    for item in below:
        item.path = to + item.path[len(path) :]
        item.save(update_fields=["path"])
    for file in files:
        file.folder = to + file.folder[len(path) :]
        file.save(update_fields=["folder"])
        log(lab, request.user, "move", file, file.versions.all()[0])
    # Files that are still arriving go to the new folder too.
    for upload in arriving:
        LibraryUpload.objects.filter(pk=upload.pk).update(folder=to + upload.folder[len(path) :])
    return listing(request, lab)


def in_workspace(request, lab):
    """The same person's request, addressed to another of their workspaces."""
    other = copy(request)
    other.META = {k: v for k, v in request.META.items() if k != "HTTP_X_SOLVIO_LAB"}
    if lab:
        other.META["HTTP_X_SOLVIO_LAB"] = str(lab)
    # Both were read from the first workspace.
    other.__dict__.pop("headers", None)
    other.__dict__.pop("workspace_lab", None)
    return other


@require_POST
def copy_version(request, pk):
    """Copy one version to another space, which can be in another workspace."""
    data = body(request)
    with transaction.atomic():
        lab = authorize(request)
        version = get_object_or_404(
            LibraryVersion.objects.select_related("file"),
            pk=pk,
            file__in=accessible(request, lab),
        )
        log(lab, request.user, "copy", version.file, version)
    # A large copy is checked when it is next read, like every stored file.
    large = version.size > MAX_SIZE
    try:
        source = nullcontext() if large else storage.verified_copy(version)
    except storage.ERRORS:
        return error("File unavailable or checksum mismatch.", 503)
    with source as stream:
        saved = publish_file(
            in_workspace(request, data.get("lab")),
            data.get("project"),
            version.file.name,
            None,
            LibraryVersion(
                uploader=request.user.pk,
                size=version.size,
                sha256=version.sha256,
                suffix=version.suffix,
                store=storage.store_id(),
                origin=version.origin,
            ),
            stream,
            description=version.file.description,
            folder=data.get("folder", ""),
            source=version if large else None,
        )
    # The list belongs to the other workspace, so don't show it in this one.
    return JsonResponse({}, headers=PRIVATE) if saved.status_code == 200 else saved


TEXT = (".txt", ".md", ".json", ".jsonl", ".ndjson", ".yaml", ".yml", ".log")
TEXT += (".fasta", ".fa", ".fna", ".faa", ".fastq", ".vcf", ".bed", ".gff", ".gtf", ".r", ".py")


def beginning(version):
    """The first part of a file as text, and whether there is more."""
    with storage.open_source(version) as stream:
        data = stream.read(PREVIEW + 1)
    more = len(data) > PREVIEW
    if version.suffix == ".gz":
        unpack = zlib.decompressobj(16 + zlib.MAX_WBITS)
        data = unpack.decompress(data, PREVIEW + 1)
        more = len(data) > PREVIEW or not unpack.eof
    text = data[:PREVIEW].decode("utf-8-sig", errors="replace")
    # The last line may be cut off.
    return (text[: text.rfind("\n") + 1] or text if more else text), more


@require_http_methods(["GET", "POST"])
def preview(request, pk):
    """The first rows or lines. It is for looking only, so the checksum isn't checked.

    A worker opens single-cell files, and POST asks it to.
    """
    with transaction.atomic():
        lab = authorize(request)
        version = get_object_or_404(
            LibraryVersion.objects.select_related("file"),
            pk=pk,
            file__in=accessible(request, lab),
        )
        name = version.file.name.lower().removesuffix(".gz")
        if name.endswith(large_files.CELLS):
            look = large_files.preview if request.method == "POST" else large_files.seen
            return JsonResponse(look(request.user, lab, version), headers=PRIVATE)
        table = name.endswith((".csv", ".tsv"))
        if not table and not name.endswith(TEXT):
            return JsonResponse({"kind": None}, headers=PRIVATE)
        log(lab, request.user, "preview", version.file, version)
    try:
        text, more = beginning(version)
        if not table:
            lines = text.splitlines()
            shown = "\n".join(line[:400] for line in lines[:60])
            return JsonResponse(
                {"kind": "text", "text": shown, "more": more or len(lines) > 60}, headers=PRIVATE
            )
        reader = csv.reader(text.splitlines(True), delimiter="\t" if name.endswith("tsv") else ",")
        rows = [[cell[:120] for cell in row[:40]] for row in islice(reader, 22)]
    except storage.ERRORS:
        return error("File unavailable. Check the storage configuration.", 503)
    except (zlib.error, csv.Error):
        return JsonResponse({"kind": None}, headers=PRIVATE)
    return JsonResponse(
        {
            "kind": "table",
            "columns": rows[0] if rows else [],
            "rows": rows[1:21],
            "more": more or len(rows) > 21,
        },
        headers=PRIVATE,
    )


@require_http_methods(["GET"])
def download(request, pk):
    # The browser saves a large file from its address, without the workspace header.
    if "lab" in request.GET and "HTTP_X_SOLVIO_LAB" not in request.META:
        request = in_workspace(request, request.GET["lab"])
    with transaction.atomic():
        lab = authorize(request)
        version = get_object_or_404(LibraryVersion, pk=pk, file__in=accessible(request, lab))
    try:
        if version.size > MAX_SIZE:
            # Start at once instead of copying it first. If the check fails at the end, the last
            # part is missing, and the browser reports a failed download.
            data = storage.Checked(version, sha256=version.sha256)
            storage.open_at(version).close()
        else:
            data = storage.verified_copy(version)
    except storage.ERRORS:
        return error("File unavailable or checksum mismatch. No other version was used.", 503)
    try:
        with transaction.atomic():
            lab = authorize(request)
            file = get_object_or_404(accessible(request, lab), versions=pk)
            looks = "view" in request.GET
            log(lab, request.user, "preview" if looks else "download", file, version)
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
