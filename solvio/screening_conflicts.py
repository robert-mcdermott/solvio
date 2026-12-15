"""Review held-out publications without granting eligibility or changing a vote."""

from typing import Literal

from django.db.models import F, Window
from django.db.models.functions import RowNumber
from pydantic import ConfigDict, Field, StrictInt

from .cohort_reviews import digest
from .screening_synthesis import RoundSet


class Review(RoundSet):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    pmid: str = Field(pattern=r"^[1-9][0-9]{0,10}$")
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    revision: StrictInt = Field(ge=0)
    action: Literal["separate", "rescreen", "verify", "open"]
    rationale: str = Field(min_length=1, max_length=500)


def serialize(row):
    return {
        "revision": row.revision,
        "action": row.action,
        "reviewer": row.reviewer,
        "created": row.created.isoformat(),
        "rationale": row.rationale,
    }


def annotate(project, pool):
    """Match only the screenings containing this PMID, independent of preview order."""
    by_key = {}
    for conflict in pool["conflicts"]:
        copies = {}
        for copy in conflict["copies"]:
            info = pool["rounds"][copy["round"] - 1]
            copies[info["id"]] = [
                info["question"],
                info["sharedCriteria"],
                copy["choice"],
                copy["title"],
                copy["excerpt"],
            ]
        key = digest([conflict["pmid"], copies])
        conflict.update(fingerprint=key, reviews=[])
        by_key[key] = conflict
    if by_key:
        recent = (
            project.conflict_reviews.filter(fingerprint__in=by_key)
            .annotate(
                rank=Window(
                    RowNumber(), partition_by=["fingerprint"], order_by=F("revision").desc()
                )
            )
            .filter(rank__lte=5)
            .order_by("fingerprint", "-revision")
        )
        for row in recent:
            by_key[row.fingerprint]["reviews"].append(serialize(row))
    return by_key
