import json
from types import SimpleNamespace

import pytest

from solvio.cohort_evidence import payload, render
from solvio.providers import ProviderError


@pytest.mark.parametrize(
    "patch",
    [
        {"record": 2},
        {"record": 3},
        {"passage": 0},
        {"passage": 9},
        {"record": True},
        {"comparison": "Fake reference [7]"},
        {"quote": "invented"},
    ],
)
def test_evidence_rejects_unverified_links(patch):
    source = {"title": "Title", "kind": "PubMed", "excerpt": "One sentence."}
    turn = SimpleNamespace(
        question="Review",
        plan={"cohortEvidence": {"data": {"synthetic": False}}},
        sources=[source, source | {"publicationAlerts": [{"kind": "concern"}]}],
    )
    assert len(payload(turn)["records"]) == 1
    response = {
        "interpretation": "Small groups.",
        "studies": [{"record": 1, "passage": 1, "comparison": "Different measures."} | patch],
    }
    with pytest.raises(ProviderError):
        render(turn, json.dumps(response))
    assert "passages" not in turn.plan["cohortEvidence"]
    response["studies"] = []
    assert "No comparable passage" in render(turn, json.dumps(response))
