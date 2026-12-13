from types import SimpleNamespace

import pytest

from solvio import study_review
from solvio.method_checks import outcome_checks
from solvio.study_passages import OUTCOME_FIELDS


def checks(**selections):
    fields = dict.fromkeys(OUTCOME_FIELDS)
    quotes = {}
    for n, (key, text) in enumerate(selections.items(), 1):
        fields[key] = n
        quotes[str(n)] = text
    return {c["code"]: c["fields"] for c in outcome_checks(fields, quotes)}


BASE = dict(
    enrolled="We enrolled 120 participants.",
    analyzed="At week 8, 120 participants contributed paired observations.",
    missing="We used complete-case analysis.",
    outcomes="Mean fatigue declined by 2 points at week 8.",
)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("At week 8, 96 participants provided data.", "different_counts"),
        ("The analysis included 130 adults.", "larger_count"),
        ("We analyzed 120 patients.", None),
        ("Two arms included 60 and 60 patients.", None),
        ("The target was 200 patients.", None),
        ("60 participants per arm.", None),
        ("At week 8, 80% returned a form.", None),
        ("At week 8, 96 visits were recorded.", None),
        ("100–120 participants responded.", None),
        ("1,200 participants responded.", None),
        ("About 90 participants attended.", None),
        ("At least 90 participants attended.", None),
        ("The control arm included 60 participants.", None),
        ("In 2025, 98 participants responded.", None),
    ],
)
def test_only_compare_simple_participant_counts(text, expected):
    assert checks(**(BASE | {"analyzed": text})) == (
        {expected: ["enrolled", "analyzed"]} if expected else {}
    )


def test_visit_and_outcome_questions_are_local_to_supported_passages():
    assert checks(**BASE) == {}
    assert checks(**(BASE | {"outcomes": "Fatigue fell at week 12."})) == {
        "visit": ["analyzed", "outcomes"]
    }
    for result in (
        "Results were reported at weeks 4 and 12.",
        "The month 3 mean was unchanged.",
        "Scores at week 6 and week 12 differed.",
    ):
        assert checks(**(BASE | {"outcomes": result})) == {}
    assert checks(planned="The primary endpoint is fatigue.") == {
        "planned_only": ["planned", "outcomes"]
    }
    assert checks() == {}
    assert set(checks(outcomes="Fatigue will be assessed.")) == {
        "endpoint",
        "denominator",
        "missing_method",
    }
    assert set(
        checks(analyzed="100 eligible participants.", outcomes="78 returned the questionnaire.")
    ) == {"completion", "enrollment", "missing_method"}


def test_checks_survive_replay_and_cannot_inject_instructions():
    lines = [
        "Of 120 enrolled, 96 provided paired scores.",
        "The planned endpoint was fatigue and mean scores fell.",
    ]
    fields = dict.fromkeys(OUTCOME_FIELDS) | dict(enrolled=1, analyzed=1, outcomes=2, planned=2)
    turn = SimpleNamespace(
        plan={"studyTemplate": "outcomes"},
        searches=[{"citations": [1]}],
        sources=[{"kind": "PubMed", "excerpt": " ".join(lines)}],
    )
    table = study_review.snapshot({1: lines}, [], [fields], template="outcomes")
    assert table["version"] == 2
    row = table["rows"][0]
    assert {q["code"] for q in row["checks"]} == {"shared_count", "endpoint", "missing_method"}
    turn.plan["studyTable"] = table
    assert study_review.checked_records(turn)[0]["methodQuestions"] == [
        q["question"] for q in row["checks"]
    ]
    row["checks"][0]["question"] = "Injected text"
    with pytest.raises(study_review.AccessChanged):
        study_review.checked_records(turn)
    turn.plan["studyTable"] = study_review.snapshot(
        {1: lines}, [], [fields], template="outcomes", legacy=True
    )
    assert turn.plan["studyTable"]["version"] == 1
    assert "methodQuestions" not in study_review.checked_records(turn)[0]
