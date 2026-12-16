"""Build a portable report from a completed, private study review."""

import hashlib
import json

from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET

from . import project_papers, study_review
from .access import error, workspace_transaction
from .outbound import AccessChanged
from .review import normalize, review_inputs
from .runs import visible_runs


def project_fields(data, keys):
    return {key: data[key] for key in keys if key in data}


def assessment(run, pairs, excerpts):
    """Preserve saved verdicts, never attach them to a different claim or excerpt."""
    rows = run.review
    if rows and [{"claim": row["claim"], "source": row["source"]} for row in rows] != pairs[:8]:
        raise AccessChanged
    for row in rows:
        text = normalize(excerpts.get(row["source"], {}).get("excerpt", ""))
        for key in ("quote", "candidateQuote", "siteContext"):
            if row.get(key) and normalize(row[key]) not in text:
                raise AccessChanged
        if row["verdict"] in ("support", "conflict") and not normalize(row.get("quote", "")):
            raise AccessChanged
    return {
        "id": str(run.pk),
        "created": run.created.isoformat(),
        "model": project_fields(run.reviewer or {}, ("provider", "model", "reasoning", "route")),
        "notice": run.notice,
        "claims": rows,
    }


def report(turn, repeats):
    table = turn.plan["studyTable"]
    if not study_review.checked_records(turn):
        raise AccessChanged
    pairs, _, _, _, excerpts = review_inputs(turn)
    source_fields = ("key", "title", "authors", "detail", "doi", "publicationAlerts")
    search_fields = (
        "kind",
        "service",
        "focus",
        "review",
        "query",
        "time",
        "count",
        "kept",
        "error",
        "citations",
    )
    data = {
        "version": 1,
        "question": turn.question,
        "answer": turn.answer,
        "model": turn.model,
        "provider": turn.provider,
        "route": turn.route,
        "reasoning": turn.reasoning,
        "screened": any(
            k in turn.plan for k in ("screenStudies", "combinedReview", "screeningReview")
        ),
        "sources": [project_fields(source, source_fields) for source in turn.sources],
        "searches": [project_fields(search, search_fields) for search in turn.searches],
        "table": table,
        "citationCount": len(pairs),
        "assessments": [assessment(turn, pairs, excerpts)],
    }
    if scope := turn.plan.get("fundingLinks"):
        if not project_papers.valid_scope(turn.plan):
            raise AccessChanged
        used = {row["source"] for row in table["rows"] if row["quotes"]}
        citations = project_papers.citation_map(scope, turn.sources, used)
        data["fundedProjects"] = [
            {
                **project_fields(
                    p, ("coreProject", "applicationId", "reported", "checked", "linked", "time")
                ),
                **mapping,
            }
            for p, mapping in zip(scope["projects"], citations, strict=True)
        ]
    if "screeningReview" in turn.plan:
        data["screeningReview"] = project_fields(
            turn.plan["screeningReview"],
            (
                "id",
                "finalized",
                "pmids",
                "resolved",
                "total",
                "included",
                "assisted",
                "rounds",
                "flow",
                "cohortReviews",
                "cohortEvidence",
                "records",
                "conflicts",
                "excluded",
            ),
        )
    for retry in repeats:
        data["assessments"].append(assessment(retry, pairs, excerpts))
    # A second GET at download detects edits and reviews completed since preview.
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return {**data, "digest": hashlib.sha256(encoded).hexdigest()}


@require_GET
@workspace_transaction
def synthesis(request, pk):
    runs = visible_runs(request)
    turn = runs.filter(pk=pk, mode="investigation", status="complete").first()
    if not (
        turn
        and turn.plan.get("studyReview")
        and turn.plan.get("studyTable")
        and turn.plan.get("checkpoint") == "approved"
        and turn.answer.strip()
        and (turn.searches or "screeningReview" in turn.plan)
    ):
        raise Http404
    repeats = (
        runs.filter(
            thread_id=turn.thread_id,
            project_origin=turn.project_origin,
            mode="deep",
            status="complete",
            plan__reviewOf=str(turn.pk),
        )
        .only("id", "created", "notice", "review", "reviewer")
        .order_by("created", "pk")
    )
    try:
        data = report(turn, repeats)
    except (AccessChanged, KeyError, TypeError, ValueError, AttributeError):
        return error(
            "The saved study selections or citations could not be verified. Inspect the original review.",
            409,
        )
    return JsonResponse(data, headers={"Cache-Control": "private, no-store"})
