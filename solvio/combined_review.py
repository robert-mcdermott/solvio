"""Build a new citation namespace from previously screened, saved PubMed excerpts."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from . import study_review
from .inventory_review import Selection
from .ncbi import NCBI
from .publications import PMID
from .sources import PUBMED


class PaperRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review: UUID
    pmid: str = Field(pattern=f"^{PMID.pattern}$")


class CombinedReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    turn: UUID
    papers: list[PaperRef] = Field(min_length=2, max_length=15)


def assemble(thread, project, request, template):
    """Only the most recent submitted decision for a PMID can qualify it."""
    wanted = {p.pmid: p.review for p in request.papers}
    if len(wanted) != len(request.papers) or len(set(wanted.values())) < 2:
        raise ValueError
    runs = thread.turns.filter(project_origin=project)
    parent = runs.filter(pk=request.turn, status="complete").first()
    if not parent or not ("bibliography" in parent.plan or parent.plan.get("topicScreen") is True):
        raise ValueError
    reviewed = runs.filter(
        plan__inventoryReview__turn=str(request.turn), plan__screening__has_key="choices"
    ).order_by("-created", "-pk")
    latest = {}
    for pk, batch, choices in reviewed.values_list(
        "pk", "plan__inventoryReview", "plan__screening__choices"
    ):
        for i, uid in enumerate(batch["pmids"], 1):
            if uid in wanted and str(i) in choices:
                latest.setdefault(uid, pk)
        if len(latest) == len(wanted):
            break
    if latest != wanted:
        raise ValueError

    sources, selections, traces = [], [], []
    batches = runs.filter(status="complete", mode="investigation", pk__in=wanted.values()).in_bulk()
    for index, pk in enumerate(dict.fromkeys(wanted.values()), 1):
        batch = batches[pk]
        if batch.plan.get("studyTemplate", "general") != template or not batch.plan.get(
            "screenStudies"
        ):
            raise ValueError
        selection = Selection.model_validate(batch.plan["inventoryReview"])
        if not selection.from_inventory(parent) or not batch.plan.get("synthesisSaved"):
            raise ValueError
        study_review.checked_records(batch)
        rows = {row["source"]: row for row in batch.plan["studyTable"]["rows"] if row["quotes"]}
        numbers = {}
        for uid, review_id in wanted.items():
            if review_id != pk:
                continue
            n = batch.plan["inventoryReview"]["pmids"].index(uid) + 1
            source = batch.sources[n - 1]
            if source["key"] != "PMID " + uid or n not in rows:
                raise ValueError
            sources.append(source)
            selections.append(rows[n]["fields"])
            numbers[n] = len(sources)
        for search in batch.searches:
            citations = [numbers[i] for i in search.get("citations", []) if i in numbers]
            if not citations:
                continue
            traces.append(
                {
                    **search,
                    "focus": f"Saved review {index} · {search['focus']}",
                    "kept": len(citations),
                    "citations": citations,
                    "review": str(pk),
                }
            )
    if sorted(n for t in traces for n in t["citations"]) != list(range(1, len(sources) + 1)):
        raise ValueError
    eligible, blocked = study_review.eligibility(sources)
    if blocked:
        raise ValueError
    table = study_review.snapshot(eligible, [], selections, template=template, sources=sources)
    return sources, traces, table


def matches(turn, available):
    plan = turn.plan
    request = CombinedReview.model_validate(plan["combinedReview"])
    expected = {p.pmid: str(p.review) for p in request.papers}
    actual = {}
    for trace in turn.searches:
        if trace["kind"] != PUBMED or trace["service"] != NCBI:
            return False
        for n in trace["citations"]:
            key = turn.sources[n - 1]["key"]
            if not 1 <= n <= len(turn.sources) or not key.startswith("PMID ") or key[5:] in actual:
                return False
            actual[key[5:]] = trace["review"]
    return (
        turn.mode == "investigation"
        and not turn.attachment
        and not turn.tools
        and available.get(PUBMED) == NCBI
        and plan.get("policy")
        and plan.get("studyReview")
        and not plan.get("screenStudies")
        and plan["sources"] == [PUBMED]
        and plan["checkpoint"] == "approved"
        and len(turn.sources) == len(expected) == len(request.papers)
        and len(set(expected.values())) >= 2
        and actual == expected
    )
