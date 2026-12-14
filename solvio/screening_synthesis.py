"""Freeze an explicit subset of final inclusions for a new private investigation."""

import hashlib
import json
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .publications import PMID
from .sources import PUBMED


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    pmids: list[str] = Field(min_length=1, max_length=5)
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    model_version: str = Field(alias="modelVersion", pattern=r"^[a-f0-9]{64}$")


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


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


def assemble(item, selection):
    choices = final_choices(item)
    if not choices or selection.version != version(item, choices):
        raise ValueError
    included = {uid for uid, choice in choices.items() if choice == "Include"}
    selected = set(selection.pmids)
    if not selected <= included or len(selected) != len(selection.pmids):
        raise ValueError
    sources = []
    for paper in item.papers:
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
    if [s["pmid"] for s in sources] != selection.pmids:
        raise ValueError
    resolution = getattr(item, "resolution", None)
    provenance = {
        "id": str(item.pk),
        "finalized": (resolution.created if resolution else item.submitted).isoformat(),
        "total": len(choices),
        "included": len(included),
        "resolved": len(disputed(item)),
        "assisted": bool(item.first.get("assisted")),
        "pmids": selection.pmids,
    }
    return sources, {**provenance, "digest": digest([provenance, sources])}


def verified(turn):
    """Recheck the frozen copy without granting the worker access to either ballot."""
    provenance = turn.plan["screeningReview"].copy()
    expected = provenance.pop("digest")
    return (
        expected == digest([provenance, turn.sources])
        and provenance["pmids"] == [s["pmid"] for s in turn.sources]
        and 1 <= len(turn.sources) <= 5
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
