"""Reconcile final project inclusions and freeze selected excerpts for a private investigation."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from . import cohort_reviews, screening_flow
from .cohort_reviews import digest
from .publications import PMID
from .sources import PUBMED

MAX_ROUNDS = 10
MAX_PAPERS = 15


class RoundSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[UUID] = Field(min_length=2, max_length=MAX_ROUNDS)


class CombinedSelection(RoundSet):
    pmids: list[str] = Field(min_length=2, max_length=MAX_PAPERS)
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    model_version: str = Field(alias="modelVersion", pattern=r"^[a-f0-9]{64}$")


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    pmids: list[str] = Field(min_length=1, max_length=5)
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    model_version: str = Field(alias="modelVersion", pattern=r"^[a-f0-9]{64}$")


def disputed(item):
    left, right = item.first["choices"], item.second["choices"]
    return [uid for uid, vote in left.items() if vote == "Defer" or vote != right[uid]]


def final_choices(item):
    if not item.submitted:
        return None
    resolution = getattr(item, "resolution", None)
    changes = resolution.decisions if resolution else {}
    if set(changes) != set(disputed(item)):
        return None
    return {**item.first["choices"], **{uid: d["choice"] for uid, d in changes.items()}}


def version(item, choices):
    return digest([str(item.pk), item.papers, choices])


def single(item, choices, *, include_audit=False):
    papers = [paper for paper in item.papers if choices[paper["pmid"]] == "Include"]
    excluded = {uid: {c} for uid, c in choices.items() if c != "Include"}
    result = {
        "papers": papers,
        "flow": screening_flow.summary([item], excluded.values()),
        **cohort_reviews.preview(item.project, papers, version(item, choices)),
    }
    if include_audit:
        groups = {p["pmid"]: [(1, p, choices[p["pmid"]])] for p in item.papers}
        result["audit"] = screening_flow.audit(
            [item], [round_info(item, choices)], groups, excluded
        )
    return result


def round_info(item, choices):
    resolution = getattr(item, "resolution", None)
    return {
        "id": str(item.pk),
        "finalized": (resolution.created if resolution else item.submitted).isoformat(),
        "total": len(choices),
        "included": list(choices.values()).count("Include"),
        "resolved": len(disputed(item)),
        "assisted": bool(item.first.get("assisted")),
    }


def combine(project, ids, *, include_audit=False):
    """Keep first appearance order. The same PMID may be screened under different criteria."""
    items = project.screenings.select_related("resolution").in_bulk(ids)
    if len(items) != len(ids):
        raise ValueError
    rounds, versions, groups = [], [], {}
    for index, key in enumerate(ids, 1):
        item = items[key]
        choices = final_choices(item)
        if not choices or len(choices) != len(item.papers):
            raise ValueError
        versions.append(version(item, choices))
        rounds.append({**round_info(item, choices), "question": item.question})
        seen = set()
        for paper in item.papers:
            uid = paper["pmid"]
            if not PMID.fullmatch(uid) or uid in seen or uid not in choices:
                raise ValueError
            seen.add(uid)
            groups.setdefault(uid, []).append((index, paper, choices[uid]))

    papers, conflicts, excluded = [], [], {}
    for uid, occurrences in groups.items():
        decisions = {choice for _, _, choice in occurrences}
        if "Include" not in decisions:
            excluded[uid] = decisions
            continue
        texts = {(paper["title"], paper["excerpt"]) for _, paper, _ in occurrences}
        if len(decisions) > 1 or len(texts) > 1:
            conflicts.append(
                {
                    "pmid": uid,
                    "decisions": len(decisions) > 1,
                    "texts": len(texts) > 1,
                    "copies": [
                        {
                            "round": n,
                            "included": choice == "Include",
                            "choice": "Include"
                            if choice == "Include"
                            else screening_flow.exclusion_label({choice}),
                            "title": p["title"],
                            "excerpt": p["excerpt"],
                        }
                        for n, p, choice in occurrences
                    ],
                }
            )
            continue
        papers.append({**occurrences[0][1], "rounds": [n for n, _, _ in occurrences]})
    result = {
        **cohort_reviews.preview(project, papers, digest(versions)),
        "rounds": rounds,
        "papers": papers,
        "conflicts": conflicts,
        "records": sum(r["total"] for r in rounds),
        "unique": len(groups),
        "excluded": len(excluded),
        "excludedPmids": list(excluded),
        "flow": screening_flow.summary(items.values(), excluded.values(), conflicts),
    }
    if include_audit:
        for info, key in zip(rounds, ids, strict=True):
            info["sharedCriteria"] = items[key].shared_criteria
        result["audit"] = screening_flow.audit(
            [items[key] for key in ids], rounds, groups, excluded, conflicts
        )
    return result


def freeze(pool, selection, provenance):
    papers = pool["papers"]
    selected = set(selection.pmids)
    sources = []
    for paper in papers:
        uid = paper["pmid"]
        if uid not in selected:
            continue
        if not PMID.fullmatch(uid):
            raise ValueError
        sources.append(
            {
                "kind": PUBMED,
                "key": "PMID " + uid,
                "pmid": uid,
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{uid}/",
                "title": paper["title"],
                "excerpt": paper["excerpt"],
                "detail": "Saved project screening",
                "authors": "",
                "type": "",
                "doi": "",
            }
        )
    if len(selected) != len(selection.pmids) or [s["pmid"] for s in sources] != selection.pmids:
        raise ValueError
    if reviews := cohort_reviews.selected(pool["cohortReviews"], selected):
        provenance["cohortReviews"] = reviews
        # Share passage text once even when the same paper belongs to several pairs.
        provenance["cohortEvidence"] = {
            f"PMID {pmid} §{number}": pool["cohortPassages"][pmid][number - 1]
            for review in reviews
            for pmid, number in review["passages"].items()
        }
    provenance["flow"] = pool["flow"]
    provenance["pmids"] = selection.pmids
    return sources, {**provenance, "digest": digest([provenance, sources])}


def assemble(project, selection):
    if isinstance(selection, CombinedSelection):
        pool = combine(project, selection.ids)
        if pool["version"] != selection.version:
            raise ValueError
        rounds = []
        for index, info in enumerate(pool["rounds"], 1):
            # Never put another researcher's question or non-selected records in this chat.
            info.pop("question")
            matches = [
                p["pmid"]
                for p in pool["papers"]
                if index in p["rounds"] and p["pmid"] in selection.pmids
            ]
            rounds.append({**info, "pmids": matches})
        if sum(bool(r["pmids"]) for r in rounds) < 2:
            raise ValueError
        return freeze(
            pool,
            selection,
            {
                "rounds": rounds,
                "total": pool["unique"],
                "records": pool["records"],
                "included": len(pool["papers"]),
                "conflicts": len(pool["conflicts"]),
                "excluded": pool["excluded"],
                "resolved": sum(r["resolved"] for r in rounds),
                "assisted": any(r["assisted"] for r in rounds),
            },
        )
    item = project.screenings.select_related("resolution").get(pk=selection.id)
    choices = final_choices(item)
    if not choices:
        raise ValueError
    pool = single(item, choices)
    if selection.version != pool["version"]:
        raise ValueError
    return freeze(pool, selection, round_info(item, choices))


def verified(turn):
    """Recheck the frozen copy without granting the worker access to either ballot."""
    provenance = turn.plan["screeningReview"].copy()
    expected = provenance.pop("digest")
    return (
        expected == digest([provenance, turn.sources])
        and provenance["pmids"] == [s["pmid"] for s in turn.sources]
        and 1 <= len(turn.sources) <= (MAX_PAPERS if "rounds" in provenance else 5)
        and turn.mode == "investigation"
        and turn.project_origin
        and not turn.searches
        and not turn.tools
        and not turn.attachment
        and not turn.project_context
        and turn.plan.get("policy")
        and turn.plan.get("checkpoint") == "approved"
        and turn.plan.get("studyReview")
        and turn.plan.get("sources") == [PUBMED]
        and not set(turn.plan).intersection(
            {
                "screenStudies",
                "screening",
                "combinedReview",
                "inventoryReview",
                "steps",
                "queries",
                "projectLink",
            }
        )
    )
