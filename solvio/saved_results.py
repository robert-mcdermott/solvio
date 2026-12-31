"""Save the results of a chat as files, with a record of what made them.

The record is a copy. It still holds the question, the program and the versions it read after the chat
is deleted, and it moves with the file.
"""

import hashlib
import io
from pathlib import PurePath
from uuid import UUID

from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_POST
from pydantic import BaseModel, Field, ValidationError

from . import code_chat, research_tasks
from . import library_storage as storage
from .access import body, error, limited, owned
from .models import LibraryVersion, Turn
from .research_files import (
    FILE_NAME,
    PRIVATE,
    accessible,
    aliases,
    authorize,
    mention,
    publish_file,
    valid_name,
)

# The most programs in one record. A result can rest on tables that earlier steps made.
MOST = 12


class Save(BaseModel):
    model_config = {"extra": "forbid"}
    # The question that has the result, or the one that started a research task with a report.
    turn: UUID
    file: str = Field(max_length=200)
    project: str | None = Field(default=None, max_length=64)
    folder: str = Field(default="", max_length=200)
    name: str = Field(max_length=120)
    # The current version of a file that gets a new one.
    previous: str | None = Field(default=None, max_length=64)
    # The reader's time zone, for the date in a report.
    tz: str = Field(default="UTC", max_length=64)


def one_line(text, most=2000):
    return " ".join(str(text).split())[:most]


def inputs_of(plan):
    """The files that a program read, with the version of each that was saved in Files."""
    ids = [f["version"] for f in plan["files"] if f.get("version")]
    known = {str(v.pk): v for v in LibraryVersion.objects.filter(pk__in=ids)}
    found = []
    for f in plan["files"]:
        version = known.get(f.get("version"))
        found.append(
            dict(
                name=f.get("original") or f["name"],
                # What the program calls it, if that is another name.
                **({"read_as": f["name"]} if f.get("original") not in (None, f["name"]) else {}),
                sha256=(f.get("converted") or f)["sha256"],
                **({"version": f["version"]} if f.get("version") else {}),
                **({"number": version.number} if version else {}),
                **(
                    {"made": dict(turn=f["made"]["turn"], file=f["made"]["file"])}
                    if f.get("made")
                    else {}
                ),
            )
        )
    return found


def program_of(turn):
    """The final program of a question and what stands behind it, or None if it has none."""
    plan = turn.plan.get("generated") or {}
    run = turn.code_runs.filter(pk=plan["run"]).first() if plan.get("run") else None
    if not run or not plan.get("files"):
        return None
    checks = plan.get("checks") or []
    warnings = [p for c in checks for p in c["problems"]]
    warnings += [c["warning"] for c in checks if c.get("warning")]
    method = plan.get("method")
    return dict(
        turn=str(turn.pk),
        asked=one_line(turn.question),
        model=code_chat.writer(turn),
        label=plan.get("label", ""),
        warnings=[one_line(w, 600) for w in warnings[:6]],
        ran=run.finished.isoformat() if run.finished else "",
        language=run.language,
        program=run.program,
        inputs=inputs_of(plan),
        **({"method": {k: method[k] for k in ("name", "version")}} if method else {}),
        **({"tested": plan["tested"]} if plan.get("tested") else {}),
    )


def behind(turns):
    """The programs of these questions, then those that made the tables they read."""
    found, waiting = {}, list(turns)
    while waiting and len(found) < MOST:
        turn = waiting.pop(0)
        if str(turn.pk) in found or not (program := program_of(turn)):
            continue
        found[program["turn"]] = program
        made = [i["made"]["turn"] for i in program["inputs"] if i.get("made")]
        waiting += turn.thread.turns.filter(pk__in=made)
    return list(found.values())


def result_file(turn, name):
    """One file of a finished answer: its contents, a description and its record."""
    plan = turn.plan["generated"]
    shown = next((o for o in plan.get("outputs") or [] if o["name"] == name), None)
    data = research_tasks.saved_file(turn, name) if shown else b""
    if not data or turn.status == "running":
        raise Http404
    part = turn.plan.get("task") or {}
    root = turn.thread.turns.filter(pk=part["root"]).first() if part.get("root") else None
    return (
        data,
        one_line(shown.get("caption") or "", 400),
        dict(
            kind="result",
            asked=one_line(turn.question),
            # A step of a research task answers one part of a larger question.
            **({"goal": one_line(root.question)} if root else {}),
            programs=behind([turn]),
        ),
    )


def report_file(root, name, zone):
    """The report of a research task, with the programs of its steps."""
    report = research_tasks.report_of(root)
    if not report or name not in research_tasks.FILES:
        raise Http404
    _, data, _ = research_tasks.rendered(root, report, name, zone)
    turns = research_tasks.turns_of(root)
    steps = [turns.get(s.get("turn")) for s in root.plan["task"]["steps"] if s["state"] == "done"]
    title = report.plan["generated"]["report"].get("title") or root.question
    return (
        data,
        one_line(title, 400),
        dict(
            kind="report",
            asked=one_line(root.question),
            planner=root.model,
            model=report.model,
            programs=behind([t for t in steps if t and t.status == "complete"]),
        ),
    )


@require_POST
def save(request):
    """Save one result of the person's own chat to a space where they can add files."""
    if limited(request, "save-result", 60):
        return error("Wait a minute before saving more results.", 429)
    try:
        data = Save.model_validate(body(request))
    except ValidationError:
        return error("Choose a result, a name and a folder.")
    ending = PurePath(data.file).suffix.lower()
    if not valid_name(data.name):
        return error(FILE_NAME)
    if PurePath(data.name).suffix.lower() != ending:
        return error(f"Keep {ending} at the end of the name.")
    with transaction.atomic():
        authorize(request, write=True)
        turn = get_object_or_404(
            Turn.objects.select_related("thread"),
            pk=data.turn,
            thread__in=owned(request),
            plan__has_key="generated",
        )
        if turn.plan["generated"].get("kind") == "task":
            zone = research_tasks.zone_named(data.tz)
            content, about, origin = report_file(turn, data.file, zone)
        else:
            content, about, origin = result_file(turn, data.file)
        origin = dict(origin, thread=str(turn.thread_id), turn=str(turn.pk), file=data.file)
    version = LibraryVersion(
        uploader=request.user.pk,
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        suffix=ending,
        store=storage.store_id(),
        origin=origin,
    )
    saved = publish_file(
        request,
        data.project,
        data.name,
        data.previous,
        version,
        io.BytesIO(content),
        description=about,
        folder=data.folder,
    )
    if saved.status_code != 200:
        return saved
    with transaction.atomic():
        lab = authorize(request)
        place = mention(version.file, aliases(request, lab))
    return JsonResponse(
        dict(file=version.file_id, number=version.number, mention=place), headers=PRIVATE
    )


@require_GET
def origin(request, pk):
    """What made this version. Its chat and its inputs are named only to those who can open them."""
    with transaction.atomic():
        lab = authorize(request)
        version = get_object_or_404(
            LibraryVersion, pk=pk, file__in=accessible(request, lab), origin__isnull=False
        )
        found = dict(version.origin)
        if found.get("kind") == "dataset":
            # A public study has no chat behind it. Its sample numbers stay on the server.
            found.pop("samples", None)
            return JsonResponse(found, headers=PRIVATE)
        thread = found.pop("thread")
        ids = {i["version"] for p in found["programs"] for i in p["inputs"] if i.get("version")}
        folders = aliases(request, lab)
        known = {
            str(v.pk): v.file
            for v in LibraryVersion.objects.select_related("file").filter(
                pk__in=ids, file__in=accessible(request, lab)
            )
        }
        for program in found["programs"]:
            for item in program["inputs"]:
                if file := known.get(item.get("version")):
                    item["file"] = str(file.pk)
                    item["mention"] = mention(file, folders)
                    item["newest"] = file.versions.first().number
        if owned(request).filter(pk=thread).exists():
            found["thread"] = thread
    return JsonResponse(found, headers=PRIVATE)
