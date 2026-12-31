"""Opt-in, read-only lab publications. No shared access to the private conversation."""

import json
import re
from hashlib import sha256
from uuid import UUID

from django.db import transaction
from django.db.models import Q, TextField
from django.db.models.functions import Cast
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods
from pydantic import BaseModel, ConfigDict, Field

from .access import body, error, owned, projects, scope, workspace_transaction, writable
from .audit import record
from .labs import PROJECT_READ
from .search_policy import enabled_services
from .sources import PUBMED, REPORTER, TRIALS

LIMIT = 20
LINKS = {
    PUBMED: r"https://pubmed\.ncbi\.nlm\.nih\.gov/[0-9]+/?",
    REPORTER: r"https://reporter\.nih\.gov/project-details/[0-9]+",
    TRIALS: r"https://clinicaltrials\.gov/study/NCT[0-9]{8}",
}
SENSITIVE = re.compile(
    r"\b(?:MRN|medical record number|DOB|date of birth|patient ID|SSN|password|api[_ ]?key)\b"
    r"|\b[0-9]{3}-[0-9]{2}-[0-9]{4}\b|[\w.+-]{1,64}@[\w.-]{1,255}\.\w+",
    re.I,
)


def reply(**data):
    return JsonResponse(data, headers={"Cache-Control": "no-store"})


def entry(turn, project, enabled):
    if (
        turn.project_origin != project.pk
        or turn.status != "complete"
        or not turn.answer.strip()
        or turn.attachment
        or turn.project_context
        or turn.mode == "collection"
        or set(turn.plan).intersection(
            {
                "screening",
                "screenStudies",
                "inventoryReview",
                "combinedReview",
                "studyReview",
                "reviewOf",
                "brief",
                "briefRef",
                "savedAnalysis",
                "cohortEvidence",
                "analysisRef",
                "findingRef",
                "pictures",
                "pdfs",
                "scatter",
                "sharedContext",
            }
        )
    ):
        return None
    sources = []
    for source in turn.sources:
        kind = source.get("kind")
        if (
            kind not in enabled
            or kind not in LINKS
            or not re.fullmatch(LINKS[kind], source.get("url") or "")
        ):
            return None
        public = {key: source.get(key, "") for key in ("kind", "url", "key", "title", "excerpt")}
        public["flagged"] = bool(source.get("alerts"))
        sources.append(public)
    return {
        "question": turn.question,
        "answer": turn.answer,
        "notice": turn.notice,
        "sources": sources,
    }


def preview(thread, project, lab, prior, name):
    # Never skip over a private turn. Later answers may quote it, even without an attachment.
    enabled = enabled_services(lab)
    entries = []
    size = 0
    truncated = False
    turns = thread.turns.defer("retrieval", "review", "usage", "searches").order_by("created", "id")
    for turn in turns[: LIMIT + 1].iterator(chunk_size=1):
        row = entry(turn, project, enabled)
        if not row or len(entries) == LIMIT:
            truncated = True
            break
        text = json.dumps(row, ensure_ascii=False, sort_keys=True)
        size += len(text)
        if size > 120000:
            truncated = True
            break
        row["warning"] = bool(SENSITIVE.search(text))
        entries.append(row)
    data = {
        "version": str(prior.pk) if prior else None,
        "published": len(prior.entries) if prior else 0,
        "name": name,
        "entries": entries,
        "truncated": truncated,
        "title": " ".join(entries[0]["question"].split())[:120] if entries else "",
    }
    digest = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return {**data, "digest": digest}


def metadata(item, lab, user):
    return {
        "id": item.pk,
        "title": item.title,
        "created": item.created,
        "name": item.name,
        "canRemove": item.author == user.pk or lab.role == "owner",
    }


def check_access(item, lab):
    if not set(item.kinds).issubset(enabled_services(lab)):
        raise Http404


def withdraw(item, lab, user):
    record(lab, user, "Chat unshared", project=str(item.project_id), version=str(item.pk))
    item.delete()


@require_http_methods(["GET", "POST", "DELETE"])
@workspace_transaction
@transaction.atomic
def chats(request, pk, key=None):
    lab = writable(request) if request.method == "POST" else scope(request, lock=True)
    if not lab:
        raise Http404
    project = get_object_or_404(projects(request), pk=pk)
    user = request.user
    if key:
        item = get_object_or_404(project.shared_chats, pk=key)
        info = metadata(item, lab, user)
        if request.method == "DELETE" and info["canRemove"]:
            withdraw(item, lab, user)
            return reply(ok=True)
        if request.method != "GET":
            raise Http404
        check_access(item, lab)
        record(
            lab,
            user,
            PROJECT_READ,
            project=str(pk),
            role=lab.role,
            sharedChat=str(item.pk),
            turns=len(item.entries),
        )
        return reply(**info, entries=item.entries)
    if request.method == "GET":
        items = project.shared_chats.defer("entries")
        query = request.GET.get("q", "").strip()[:120]
        if query:
            items = items.annotate(content=Cast("entries", TextField())).filter(
                Q(title__icontains=query) | Q(name__icontains=query) | Q(content__icontains=query)
            )
        enabled = enabled_services(lab)
        matches = [metadata(item, lab, user) for item in items if set(item.kinds).issubset(enabled)]
        record(lab, user, PROJECT_READ, project=str(pk), role=lab.role, sharedChats=len(matches))
        return reply(items=matches)
    if request.method != "POST":
        raise Http404
    data = body(request)
    try:
        thread_id = UUID(data["thread"])
    except (TypeError, AttributeError, ValueError, KeyError):
        return error("Choose a private chat in this lab project.")
    thread = get_object_or_404(owned(request), pk=thread_id, project=project)
    prior = project.shared_chats.filter(thread=thread).first()
    draft = preview(thread, project, lab, prior, user.username)
    if set(data) == {"thread"}:
        return reply(**draft)
    count = data.get("count")
    if (
        set(data) != {"thread", "count", "digest"}
        or type(count) is not int
        or not 1 <= count <= len(draft["entries"])
    ):
        return error("Choose a completed turn from the preview.")
    if data["digest"] != draft["digest"]:
        return error("The chat or publication changed. Reopen the preview.", 409)
    if prior:
        withdraw(prior, lab, user)
    elif project.shared_chats.count() >= 100:
        return error("This project already has 100 shared chats.")
    entries = draft["entries"][:count]
    item = project.shared_chats.create(
        thread=thread,
        author=user.pk,
        name=user.username,
        title=draft["title"],
        entries=entries,
        kinds=sorted({s["kind"] for row in entries for s in row["sources"]}),
    )
    record(lab, user, "Chat shared", project=str(pk), version=str(item.pk), turns=count)
    return reply(**metadata(item, lab, user))


class SharedRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    entry: int = Field(ge=0, lt=LIMIT, strict=True)
    source: int | None = Field(default=None, ge=0, strict=True)
    version: str = Field(max_length=64)


def follow_up(project, lab, ref):
    item = get_object_or_404(project.shared_chats, pk=ref.id)
    check_access(item, lab)
    try:
        row = item.entries[ref.entry]
        if ref.source is None:
            text = "\n\n".join(filter(None, [row["question"], row["answer"], row["notice"]]))
        else:
            source = row["sources"][ref.source]
            text = "\n\n".join(
                filter(
                    None,
                    [
                        source["key"],
                        source["title"],
                        source["excerpt"],
                        "Publication alert. Check the source record." if source["flagged"] else "",
                    ],
                )
            )
    except IndexError as exc:
        raise Http404 from exc
    return text, {
        "id": str(item.pk),
        "project": str(project.pk),
        "name": item.name,
        "created": item.created.isoformat(),
        "entry": ref.entry,
        "source": ref.source,
    }
