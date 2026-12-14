"""Project reviewers assess direct publication pairs. No inferred links between pairs."""

import hashlib
import json
from typing import Literal
from uuid import UUID

from django.db.models import F, Window
from django.db.models.functions import RowNumber
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from .study_comparison import overlap_preview
from .study_passages import split_passages


class Assessment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    ids: list[UUID] = Field(min_length=1, max_length=10)
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: Literal["shared", "independent", "uncertain"]
    passages: dict[str, StrictInt] = Field(min_length=2, max_length=2)
    rationale: str = Field(min_length=1, max_length=500)


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def fingerprints(papers):
    return {p["pmid"]: digest([p["pmid"], p["title"], p["excerpt"]]) for p in papers}


def flagged(overlaps, pair):
    return any(pair <= set(group["pmids"]) for group in overlaps)


def preview(project, papers, version):
    overlaps = overlap_preview(papers)
    flagged_ids = {pmid for group in overlaps for pmid in group["pmids"]}
    eligible = [p for p in papers if p["pmid"] in flagged_ids]
    keys = fingerprints(eligible)
    passages = {p["pmid"]: split_passages(p["excerpt"]) for p in eligible}
    reviews = []
    if keys:
        # Bound the displayed history while retaining every revision in the project.
        recent = (
            project.cohort_reviews.filter(left__in=keys.values(), right__in=keys.values())
            .annotate(
                rank=Window(
                    RowNumber(), partition_by=["left", "right"], order_by=F("revision").desc()
                )
            )
            .filter(rank__lte=5)
            .order_by("left", "right", "-revision")
        )
        for row in recent:
            pair = set(row.passages)
            if (
                len(pair) != 2
                or not flagged(overlaps, pair)
                or sorted(keys[p] for p in pair) != [row.left, row.right]
            ):
                raise ValueError
            reviews.append(
                {
                    "decision": row.decision,
                    "passages": row.passages,
                    "revision": row.revision,
                    "created": row.created.isoformat(),
                    "reviewer": row.reviewer,
                    "rationale": row.rationale,
                }
            )
    return {
        "overlaps": overlaps,
        "cohortReviews": reviews,
        "cohortPassages": passages,
        "version": digest([version, reviews]) if reviews else version,
    }


def save(project, papers, snapshot, data, reviewer):
    pair = set(data.passages)
    if not flagged(snapshot["overlaps"], pair) or any(
        not 1 <= n <= len(snapshot["cohortPassages"][pmid]) for pmid, n in data.passages.items()
    ):
        raise ValueError
    keys = fingerprints(papers)
    left, right = sorted(keys[p] for p in pair)
    previous = next((r for r in snapshot["cohortReviews"] if set(r["passages"]) == pair), None)
    return project.cohort_reviews.create(
        left=left,
        right=right,
        revision=previous["revision"] + 1 if previous else 1,
        reviewer=reviewer,
        decision=data.decision,
        passages=data.passages,
        rationale=data.rationale,
    )


def selected(reviews, pmids):
    """Only the latest revision for selected pairs. Keep names and free text in the project."""
    seen = set()
    result = []
    for review in reviews:
        pair = frozenset(review["passages"])
        if pair <= pmids and pair not in seen:
            seen.add(pair)
            result.append({k: review[k] for k in ("decision", "passages", "revision", "created")})
    return result


def model_labels(turn):
    origin = turn.plan.get("screeningReview", {})
    numbers = {uid: i for i, uid in enumerate(origin.get("pmids", []), 1)}
    return {
        tuple(sorted(numbers[p] for p in r["passages"])): r["decision"]
        for r in origin.get("cohortReviews", [])
    }
