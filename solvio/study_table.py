"""Extractive project evidence. The model can select passages, never write cell text."""

import hashlib
import unicodedata
from typing import Literal
from uuid import UUID

from asgiref.sync import sync_to_async
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST
from pydantic import Field, field_validator

from . import study_review
from .access import body, error, is_guest, limited, projects, scope, workspace_transaction, writable
from .accounting import record_calls
from .audit import record
from .budget import settle
from .catalog import routes
from .labs import PROJECT_EXPORT, PROJECT_READ, permits, reserve_request
from .library import fingerprint
from .meter import collect_calls
from .models import Paper
from .outbound import AccessChanged
from .providers import ProviderError, generate
from .runs import visible_runs
from .sources import ALEX, PMC, PUBMED, SEMANTIC
from .study_passages import FIELDS as FIELDS
from .study_passages import STAGE, fields_for, select_passages, split_passages
from .tool_registry import Contract

PUBLICATIONS = {PUBMED, PMC, ALEX, SEMANTIC, "Zotero"}


class Selection(Contract):
    id: str = Field(pattern=r"^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$")
    version: int = Field(ge=0)


class Batch(Contract):
    papers: list[Selection] = Field(min_length=1, max_length=5)


MAX_CUSTOM = 8
RESERVED = {
    "study design",
    "population",
    "sample size",
    "methods",
    "outcomes",
    "limitations",
    "instrument",
    "assessment window",
    "enrolled",
    "analyzed",
    "missing data",
    "planned endpoint",
    "observed result",
}


class Definition(Contract):
    label: str = Field(min_length=1, max_length=60)
    question: str = Field(min_length=1, max_length=240)

    @field_validator("label", "question")
    @classmethod
    def clean(cls, value):
        if any(unicodedata.category(c) in {"Cc", "Cf", "Cs"} for c in value):
            raise ValueError
        value = " ".join(unicodedata.normalize("NFC", value).split())
        if not value:
            raise ValueError
        return value

    @property
    def key(self):
        # Align identical definitions across papers, never just matching labels.
        data = (self.label + "\n" + self.question).encode()
        return "custom_" + hashlib.sha256(data).hexdigest()[:24]


class AddFields(Batch):
    fields: list[Definition] = Field(min_length=1, max_length=MAX_CUSTOM)


class Extraction(Batch):
    fields: list[Definition] | None = Field(default=None, min_length=1, max_length=MAX_CUSTOM)
    route: str
    provider: str
    model: str
    reasoning: str


class Review(Selection):
    stage: Literal["single", "first", "second", "resolve"] = "single"
    field: str
    passage: int | None = Field(ge=1)
    status: Literal["verified", "missing", "conflict"]
    note: str = Field(max_length=500)


def snapshot(paper):
    return {
        "id": str(paper.pk),
        "version": paper.evidence_version,
        "passages": split_passages(paper.source.get("excerpt", "")),
        "original": {},
        "reviews": {},
        "origin": None,
        **paper.extraction,
    }


def has_base(paper):
    row = paper.extraction
    return bool(
        paper.evidence_version
        and (
            not row.get("customFields")
            or row.get("origin")
            or any(
                not key.startswith("custom_")
                for group in ("original", "reviews", "pairs")
                for key in row.get(group, {})
            )
        )
    )


def visible_snapshot(paper, reviewer_id):
    row = snapshot(paper)
    row["baseStarted"] = has_base(paper)
    if reviewer_id is not None:
        row["collaborative"] = True
    if pairs := row.get("pairs"):
        row["original"] = dict(row["original"])
        row["pairs"] = {}
        for field, pair in pairs.items():
            if pair["state"] == "pending":
                # Keep the first judgment off the wire, including exports. Suppress
                # the model's suggestion in this field during the independent read.
                row["original"].pop(field, None)
                row["pairs"][field] = {
                    "state": "pending",
                    "canSecond": reviewer_id is not None and reviewer_id != pair["author"],
                }
            else:
                row["pairs"][field] = {k: v for k, v in pair.items() if k != "author"}
    return row


def response(papers, reviewer_id, calls=None):
    return JsonResponse(
        {"rows": [visible_snapshot(p, reviewer_id) for p in papers], "usage": calls or []},
        headers={"Cache-Control": "no-store"},
    )


def selected(request, pk, ids, *, lock=False):
    if len(ids) != len(set(ids)):
        raise ValueError
    query = projects(request)
    if lock:
        query = query.select_for_update()
    project = get_object_or_404(query, pk=pk)
    records = project.papers.filter(pk__in=ids)
    if lock:
        records = records.select_for_update()
    rows = {str(p.pk): p for p in records}
    if len(rows) != len(ids):
        raise Http404
    papers = [rows[key] for key in ids]
    if any(p.source.get("kind") not in PUBLICATIONS for p in papers):
        raise ValueError
    return papers


def stale(papers, items):
    return any(p.evidence_version != item.version for p, item in zip(papers, items, strict=True))


def conflict():
    return error("The evidence table changed. Reopen it to review the latest cells.", 409)


def save(paper, extraction):
    # The project lock also serializes batch updates against single-cell reviews.
    paper.evidence_version += 1
    paper.extraction = extraction
    paper.save(update_fields=["extraction", "evidence_version"])


def check_fields(papers, fields):
    labels = {f.label.casefold() for f in fields}
    if len(labels) != len(fields) or labels & RESERVED:
        return error("Use distinct names that differ from the built-in fields.")
    for paper in papers:
        previous = paper.extraction.get("customFields", [])
        if len(previous) + len(fields) > MAX_CUSTOM:
            return error("Each paper can have up to eight custom fields.")
        if any(f["label"].casefold() in labels for f in previous):
            return error("A paper already has that field name. Choose a different name.")
        if not snapshot(paper)["passages"]:
            return error("Choose publications with saved excerpts.")


def add_fields(paper, fields, choices=None, origin=None):
    row = paper.extraction or {
        "passages": snapshot(paper)["passages"],
        "original": {},
        "reviews": {},
    }
    for i, field in enumerate(fields, 1):
        row.setdefault("customFields", []).append(
            {"id": field.key, **field.model_dump(), "origin": origin}
        )
        if choices is not None:
            row["original"][field.key] = choices[f"F{i}"]
    save(paper, row)


def save_base(paper, base):
    # Only called before the first built-in selection or review. Retain custom work.
    existing = paper.extraction
    save(
        paper,
        {
            **existing,
            **base,
            "original": {**existing.get("original", {}), **base["original"]},
            "reviews": existing.get("reviews", {}),
        },
    )


def import_review(request, pk, data):
    """Copy only public records and checked selections from the author's saved review."""
    if set(data) != {"run"} or not isinstance(data["run"], str) or is_guest(request.user):
        return error("Sign in and select one study review.")
    lab = writable(request)
    project = get_object_or_404(projects(request).select_for_update(), pk=pk)
    turn = get_object_or_404(
        visible_runs(request),
        pk=UUID(data["run"]),
        mode="investigation",
        status__in=("complete", "failed", "stopped"),
    )
    table = turn.plan.get("studyTable")
    if not turn.plan.get("studyReview") or not table or not 1 <= len(table["rows"]) <= 5:
        return error("Choose a study review with extracted records.")
    try:
        study_review.checked_records(turn)
    except AccessChanged:
        return error("The saved passages no longer match the review.", 409)

    # Validate the entire batch before writing any row, including on a retry.
    candidates = {}
    for row in table["rows"]:
        source = turn.sources[row["source"] - 1]
        key = fingerprint(source)
        if key in candidates:
            return error("Two selected studies have the same project identifier.", 409)
        candidates[key] = (source, row)
    existing = {
        p.fingerprint: p
        for p in project.papers.select_for_update().filter(fingerprint__in=candidates)
    }
    if project.papers.count() + len(candidates) - len(existing) > 200:
        return error("A project holds up to 200 papers and documents.")
    template = table.get("template", "general")
    for key, paper in existing.items():
        source, row = candidates[key]
        if paper.source != source or (
            has_base(paper)
            and (
                {
                    k: v
                    for k, v in paper.extraction.get("original", {}).items()
                    if not k.startswith("custom_")
                }
                != row["fields"]
                or paper.extraction.get("template", "general") != template
            )
        ):
            return error(
                "A paper already has different source data or evidence. Choose another project to preserve both versions.",
                409,
            )
    result = []
    for key, (source, row) in candidates.items():
        paper = existing.get(key)
        if not paper:
            paper = Paper.objects.create(project=project, source=source, fingerprint=key)
        if not has_base(paper):
            save_base(
                paper,
                {
                    "template": template,
                    "original": row["fields"],
                    "reviews": {},
                    "passages": split_passages(source["excerpt"]),
                    "origin": {
                        "model": turn.model,
                        "provider": turn.provider,
                        "route": turn.route,
                        "reasoning": turn.reasoning,
                        "at": turn.created.isoformat(),
                        "version": table["version"],
                        "record": row["source"],
                    },
                },
            )
        result.append(
            {
                "id": str(paper.pk),
                "source": paper.source,
                "evidence_version": paper.evidence_version,
            }
        )
    record(
        lab,
        request.user,
        "Study review saved",
        project=str(pk),
        records=len(result),
        added=len(result) - len(existing),
    )
    return JsonResponse({"papers": result}, headers={"Cache-Control": "no-store"})


def apply_review(updated, edit, reviewer, lab):
    field = edit.field
    pair = updated.get("pairs", {}).get(field)
    reviews = updated["reviews"]
    entry = {
        "passage": edit.passage,
        "status": edit.status,
        "note": edit.note.strip(),
        "at": timezone.now().isoformat(),
        "by": reviewer.username if lab else "Owner",
    }
    if edit.stage == "single":
        if pair:
            return error("A paired review cannot be overwritten.", 409)
        reviews[field] = entry
        return
    if not lab:
        return error("Independent review requires a lab project.")
    if edit.stage == "first":
        if pair or field in reviews:
            return error("Start an independent review on an unreviewed field.", 409)
        updated.setdefault("pairs", {})[field] = {
            "author": reviewer.pk,
            "state": "pending",
            "first": entry,
        }
    elif edit.stage == "second":
        if not pair or pair["state"] != "pending":
            return conflict()
        if pair["author"] == reviewer.pk:
            return error("A different lab editor must review this field.", 403)
        first = pair["first"]
        pair["second"] = entry
        if (
            first["passage"] == edit.passage
            and first["status"] == edit.status
            and edit.status != "conflict"
        ):
            pair["state"] = "agreed"
            reviews[field] = entry
        else:
            pair["state"] = "disputed"
    elif edit.stage == "resolve":
        if not pair or pair["state"] != "disputed":
            return conflict()
        if not entry["note"]:
            return error("Explain how you resolved the different decisions.")
        pair["state"] = "resolved"
        reviews[field] = entry


@require_POST
@transaction.atomic
@workspace_transaction
def table(request, pk):
    data = body(request)
    action = data.pop("action", None)
    try:
        if action == "import":
            return import_review(request, pk, data)
        if action == "fields":
            lab = writable(request)
            batch = AddFields.model_validate(data)
            papers = selected(request, pk, [item.id for item in batch.papers], lock=True)
            if stale(papers, batch.papers):
                return conflict()
            if failure := check_fields(papers, batch.fields):
                return failure
            for paper in papers:
                add_fields(paper, batch.fields)
            record(
                lab,
                request.user,
                "Evidence fields added",
                project=str(pk),
                records=len(papers),
                fields=len(batch.fields),
            )
        elif action == "review":
            lab = writable(request)
            edit = Review.model_validate(data)
            papers = selected(request, pk, [edit.id], lock=True)
            paper = papers[0]
            if paper.evidence_version != edit.version:
                return conflict()
            row = snapshot(paper)
            if (
                not row["passages"]
                or (
                    edit.field not in fields_for(row.get("template", "general"))
                    and not any(f["id"] == edit.field for f in row.get("customFields", []))
                )
                or (edit.passage is None) != (edit.status == "missing")
                or (edit.passage and edit.passage > len(row["passages"]))
                or (edit.status == "conflict" and not edit.note.strip())
            ):
                return error("Check the field, evidence passage and review status.")
            updated = paper.extraction or {
                "passages": row["passages"],
                "original": {},
                "reviews": {},
            }
            if failure := apply_review(updated, edit, request.user, lab):
                return failure
            save(paper, updated)
            record(
                lab,
                request.user,
                "Evidence cell reviewed",
                project=str(pk),
                paper=edit.id,
                field=edit.field,
                status="pending" if edit.stage == "first" else edit.status,
                stage=edit.stage,
                version=paper.evidence_version,
            )
        elif action in ("open", "export"):
            lab = scope(request, lock=True)
            items = Batch.model_validate(data).papers
            papers = selected(request, pk, [item.id for item in items])
            if action == "export" and stale(papers, items):
                return conflict()
            if lab:
                record(
                    lab,
                    request.user,
                    PROJECT_EXPORT if action == "export" else PROJECT_READ,
                    project=str(pk),
                    role=lab.role,
                    format="evidence",
                    records=len(papers),
                )
        else:
            raise ValueError
    except ValueError:
        return error("Choose up to five different publications from this project.")
    return response(papers, request.user.pk if lab and lab.role in ("owner", "editor") else None)


def numbered(papers):
    return {
        f"R{i}": {f"R{i}.{j}": text for j, text in enumerate(snapshot(p)["passages"], 1)}
        for i, p in enumerate(papers, 1)
    }


@sync_to_async
@transaction.atomic
@workspace_transaction
def authorize(request, pk, data, route, holds):
    lab = writable(request)
    papers = selected(request, pk, [p.id for p in data.papers], lock=True)
    if stale(papers, data.papers) or (not data.fields and any(has_base(p) for p in papers)):
        return conflict()
    if data.fields and (failure := check_fields(papers, data.fields)):
        return failure
    records = numbered(papers)
    if any(not parts or len(parts) > 100 for parts in records.values()):
        return error("Each paper needs 1–100 passages. Review other records manually.")
    if not permits(lab, route, data.reasoning):
        return error("Model disabled for this lab.", 403)
    if limited(request, "study-table", 10):
        return error("Wait a minute before requesting another extraction.", 429)
    if failure := reserve_request(lab, route, holds=holds, stage=STAGE):
        return failure
    record(
        lab,
        request.user,
        "Evidence extraction requested",
        project=str(pk),
        route=route.id,
        reasoning=data.reasoning,
        records=len(papers),
    )
    return records


@sync_to_async
@transaction.atomic
@workspace_transaction
def account(request, route, calls, holds):
    if lab := scope(request, lock=True):
        record_calls(lab.pk, route, calls)
        settle(lab.pk, calls, holds)


@sync_to_async
@transaction.atomic
@workspace_transaction
def finish(request, pk, data, route, records, choices, calls):
    lab = writable(request)
    if not permits(lab, route, data.reasoning):
        return error("Model access changed during extraction.", 403)
    papers = selected(request, pk, [p.id for p in data.papers], lock=True)
    if stale(papers, data.papers) or numbered(papers) != records:
        return conflict()
    origin = {
        "model": route.model,
        "provider": route.provider,
        "route": route.id,
        "reasoning": data.reasoning,
        "at": timezone.now().isoformat(),
        "version": 1,
    }
    for p, original in zip(papers, choices, strict=True):
        if data.fields:
            add_fields(p, data.fields, original, origin)
            continue
        save_base(
            p,
            {
                "passages": snapshot(p)["passages"],
                "origin": origin,
                "original": original,
                "reviews": {},
            },
        )
    record(
        lab,
        request.user,
        "Evidence extracted",
        project=str(pk),
        records=len(papers),
        route=route.id,
    )
    return response(papers, request.user.pk if lab else None, calls)


@require_POST
async def extract(request, pk):
    try:
        data = Extraction.model_validate(body(request))
        route = routes().get(data.route)
        if (
            not route
            or (route.provider, route.model) != (data.provider, data.model)
            or not route.accepts(data.reasoning)
        ):
            return error("Model settings changed. Refresh before extracting.", 409)
        holds = {}
        records = await authorize(request, pk, data, route, holds)
    except ValueError:
        return error("Check the publications and model settings.")
    if not isinstance(records, dict):
        return records
    calls = []
    try:
        with collect_calls(calls):
            custom = {f"F{i}": field.model_dump() for i, field in enumerate(data.fields or [], 1)}
            choices = await select_passages(records, route, data.reasoning, generate, custom=custom)
    except (ProviderError, TimeoutError, ValueError, RecursionError):
        return error(
            "No valid passage selection returned. Nothing saved. Review manually or try fewer papers.",
            502,
        )
    finally:
        if calls:
            await account(request, route, calls, holds)
    return await finish(request, pk, data, route, records, choices, calls)
