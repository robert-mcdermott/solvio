from types import SimpleNamespace

import pytest

from solvio import conclusion_audit, orchestrator
from solvio import conclusion_revision as revision

RESULT = "Mortality was higher with treatment (hazard ratio, 1.22; 95% CI, 1.01 to 1.46)."
ORIGINAL = "The primary outcome was similar [1]."


def evidence():
    return dict(
        draft=ORIGINAL,
        supported=[dict(source=1, claim=ORIGINAL)],
        papers={2: {4: RESULT}},
        missed=[dict(source=2, text=RESULT)],
        limit=1,
        held=[3],
        additionalDetails=[],
    )


def test_exact_interval_requires_an_intact_supported_answer():
    data = evidence()
    assert revision.exact_repair(data) == f"{ORIGINAL}\n\n“{RESULT}” [2]\n\n{revision.HOLD}"
    data["draft"] += " More claims."
    assert revision.exact_repair(data) is None


@pytest.mark.parametrize(
    "row",
    [
        [3, RESULT],
        [True, RESULT],
        [2, RESULT + " Another result."],
        [2, "See this source [1]."],
        [2, "Visit https://example.org."],
        [2, "Evidence.\nMore evidence."],
    ],
)
def test_candidate_is_a_single_statement_bound_to_eligible_evidence(row):
    with pytest.raises(ValueError):
        revision.candidate({"statements": [row]}, evidence())


def test_previous_support_must_survive_on_same_source():
    before = [dict(claim=ORIGINAL, source=1, verdict="support")]
    assert revision.retained(before, before)
    assert not revision.retained(before, [dict(before[0], source=2)])
    assert not revision.retained(before, [dict(before[0], verdict="unclear")])


@pytest.mark.parametrize("status", ["running", "stopped", "failed"])
def test_hidden_checkpoint_cannot_expose_private_draft(status):
    row = dict(
        status=status,
        answer=ORIGINAL,
        review=[{"claim": ORIGINAL}],
        plan=dict(
            queries=[dict(reviseConclusion=True)],
            synthesisSaved=True,
            secondReading={},
            revision={},
            coverage={},
            conclusionAudit={},
        ),
    )
    conclusion_audit.withhold_draft(row)
    assert not row["answer"] and not row["review"]
    assert set(row["plan"]) == {"queries", "synthesisSaved"}


def test_approval_binds_reviewer_without_discovery():
    turn = SimpleNamespace(
        pk=1,
        question="Compare two studies",
        reviewer={"route": "default"},
        plan=dict(queries=[dict(reviseConclusion=True)], policy="fixed"),
    )
    initial = orchestrator.approval_id(turn)
    turn.reviewer["route"] = "other"
    assert orchestrator.approval_id(turn) != initial
