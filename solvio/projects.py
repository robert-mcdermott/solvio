from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from pydantic import ValidationError

from .access import (
    Attachment,
    body,
    bookmarks,
    ensure_user,
    error,
    limited,
    projects,
    scope,
    writable,
)
from .audit import record
from .db_scope import bind_workspace
from .labs import PROJECT_EXPORT, PROJECT_READ
from .library import document, fingerprint, zotero
from .models import Paper, Project


def summary(project):
    return {"id": project.pk, "title": project.title, "revision": project.revision}


def valid_title(title):
    return isinstance(title, str) and 1 <= len(title.strip()) <= 100


@require_POST
@transaction.atomic
def create_project(request):
    lab = writable(request)
    if limited(request, "projects", 20):
        return error("Please wait a minute before creating another project.", 429)
    data = body(request)
    restricted = data.get("restricted", False)
    if not isinstance(restricted, bool):
        return error("Choose a valid project visibility.")
    if restricted and (not lab or lab.role != "owner"):
        return error("Only a lab owner can restrict a project.", 403)
    title = data.get("title")
    if not valid_title(title):
        return error("Give the project a name of up to 100 characters.")
    if not ensure_user(request, True):
        return error("Please sign in to continue.", 401)
    bind_workspace(request.user.pk, lab.pk if lab else None)
    project = Project.objects.create(
        owner=lab.owner if lab else request.user, lab=lab, title=title.strip()
    )
    if restricted:
        lab.restrictions.create(project_id=project.pk)
        lab.revision += 1
        lab.save(update_fields=["revision"])
    record(lab, request.user, "Project created", project=str(project.pk), restricted=restricted)
    return JsonResponse({**summary(project), "restricted": restricted}, status=201)


@require_http_methods(["GET", "PATCH", "DELETE"])
@transaction.atomic
def project_detail(request, pk):
    lab = (
        scope(request)
        if request.method == "GET"
        else writable(request, owner_only=request.method == "DELETE")
    )
    bind_workspace(request.user.pk, lab.pk if lab else None)
    project = get_object_or_404(projects(request), pk=pk)
    if request.method == "GET":
        library = request.GET.get("library") != "0"
        papers = list(project.papers.values("id", "source", "evidence_version")) if library else []
        if lab:
            record(
                lab,
                request.user,
                PROJECT_READ,
                project=str(pk),
                role=lab.role,
                revision=project.revision,
                records=len(papers) if library else None,
            )
        return JsonResponse(
            {
                **summary(project),
                "instructions": project.instructions,
                "notes": project.notes,
                "papers": papers,
                "watchUnread": sum(project.watches.values_list("unread", flat=True))
                if library
                else 0,
            },
            headers={"Cache-Control": "no-store"},
        )
    if request.method == "DELETE":
        project.delete()
        record(lab, request.user, "Project deleted", project=str(pk))
        return JsonResponse({"ok": True})
    data = body(request)
    if not data or set(data) - {"title", "revision", "notes", "instructions"}:
        return error("Check the project fields and use plain text.")
    title = data.get("title", project.title)
    notes = data.get("notes", project.notes)
    instructions = data.get("instructions", project.instructions)
    if not valid_title(title):
        return error("Give the project a name of up to 100 characters.")
    if not isinstance(notes, str) or len(notes) > 20000:
        return error("Use up to 20,000 characters for notes.")
    if not isinstance(instructions, str) or len(instructions) > 2000:
        return error("Use up to 2,000 characters for instructions.")
    if data.get("revision") != project.revision:
        return conflict()
    changed = (
        projects(request)
        .filter(pk=pk, revision=project.revision)
        .update(
            title=title.strip(),
            notes=notes,
            instructions=instructions,
            updated=timezone.now(),
            revision=project.revision + 1,
        )
    )
    if not changed:
        return conflict()
    record(lab, request.user, "Project updated", project=str(pk))
    return JsonResponse({"id": pk, "title": title.strip(), "revision": project.revision + 1})


@require_POST
@transaction.atomic
def export_project(request, pk):
    """Recheck lab grants and the displayed selection before preparing a download."""
    lab = scope(request, lock=True)
    if not lab:
        raise Http404
    bind_workspace(request.user.pk, lab.pk)
    project = get_object_or_404(projects(request), pk=pk)
    data = body(request)
    kind = data.get("format")
    if kind == "markdown" and set(data) == {"format", "revision"}:
        if type(data["revision"]) is not int:
            return error("Choose a valid notes revision.")
        if data["revision"] != project.revision:
            return error("The notes changed. Reload the project before exporting.", 409)
        if not project.notes:
            return error("This project has no notes to export.")
        result = {"markdown": f"# {project.title}\n\n{project.notes}"}
        detail = {"revision": project.revision}
    elif kind == "ris" and set(data) == {"format", "papers"}:
        selected = data["papers"]
        if (
            not isinstance(selected, list)
            or not 1 <= len(selected) <= 200
            or not all(isinstance(p, str) for p in selected)
        ):
            return error("Choose a nonempty project library.")
        # Papers are immutable, but additions and removals do not bump the notes revision.
        current = {str(p.pk): p.source for p in project.papers.all()}
        if len(selected) != len(current) or set(selected) != current.keys():
            return error("The library changed. Reload the project before exporting.", 409)
        fields = ("key", "title", "authors", "url", "detail", "kind", "doi")
        result = {
            "references": [
                {key: current[paper_id].get(key, "") for key in fields} for paper_id in selected
            ]
        }
        detail = {"records": len(current)}
    else:
        return error("Select a notes or library export.")
    record(lab, request.user, PROJECT_EXPORT, project=str(pk), role=lab.role, format=kind, **detail)
    return JsonResponse(result, headers={"Cache-Control": "no-store"})


def conflict():
    return error(
        "Edited in another tab. Copy your changes and reload to see the latest version.", 409
    )


@require_POST
@transaction.atomic
def add_papers(request, pk):
    lab = writable(request)
    bind_workspace(request.user.pk, lab.pk if lab else None)
    project = get_object_or_404(projects(request).select_for_update(), pk=pk)
    data = body(request)
    try:
        if set(data) == {"bookmark"} and isinstance(data["bookmark"], str):
            saved = get_object_or_404(bookmarks(request), key=data["bookmark"])
            sources = [saved.source]
        elif set(data) == {"items"}:
            sources = zotero(data["items"])
        elif set(data) == {"document"}:
            file = Attachment.model_validate(data["document"])
            sources = [document(file.name, file.text)]
        else:
            return error("Select a saved source, document or Zotero CSL JSON file under 200 KB.")
    except ValidationError:
        return error("Use a public document with up to 40,000 characters.")
    except ValueError as exc:
        return error(str(exc))

    existing = set(project.papers.values_list("fingerprint", flat=True))
    additions = []
    for source in sources:
        key = fingerprint(source)
        if key not in existing:
            additions.append(Paper(project=project, source=source, fingerprint=key))
            existing.add(key)
    if len(existing) > 200:
        return error("A project holds up to 200 papers and documents.")
    Paper.objects.bulk_create(additions)
    if additions:
        record(lab, request.user, "Library updated", project=str(pk), added=len(additions))
    return JsonResponse({"added": len(additions), "duplicates": len(sources) - len(additions)})


@require_http_methods(["DELETE"])
@transaction.atomic
def remove_paper(request, pk, paper_id):
    lab = writable(request)
    bind_workspace(request.user.pk, lab.pk if lab else None)
    project = get_object_or_404(projects(request), pk=pk)
    paper = get_object_or_404(project.papers, pk=paper_id)
    paper.delete()
    record(lab, request.user, "Record removed", project=str(pk), paper=str(paper_id))
    return JsonResponse({"ok": True})
