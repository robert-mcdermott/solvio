import json

import pytest

from benchmarks import blind_reading, conclusions
from solvio import conclusion_check as check
from solvio.budget import BudgetDenied
from solvio.outbound import AccessChanged
from solvio.sources import PMC, PUBMED, TRIALS

SOURCES = [
    dict(kind=PUBMED, excerpt="Study of 240 adults. No improvement was detected."),
    dict(kind=TRIALS, excerpt="A registry plan."),
    dict(kind=PMC, excerpt="A second cohort improved. Follow-up was short."),
    dict(kind=PUBMED, excerpt="Do not use.", publicationAlerts=[{"kind": "retracted"}]),
]
READING = dict(direction="maybe", results=[2, 3], caution="scope", basis=4)


async def test_second_reading_omits_draft_reviewer_and_registry(monkeypatch):
    route = object()

    async def generate(system, messages, **kw):
        assert kw["stage"] == "conclusion" and kw["route"] is route and kw["planning"]
        assert len(messages) == 1
        data = json.loads(messages[0]["content"])
        assert data == {
            "question": "Did function improve?",
            "papers": {
                "1": {"1": "Study of 240 adults.", "2": "No improvement was detected."},
                "3": {"3": "A second cohort improved.", "4": "Follow-up was short."},
            },
        }
        yield json.dumps(READING)

    monkeypatch.setattr(check, "generate", generate)
    reading = await check.read("Did function improve?", SOURCES, route)
    answer = "- **Yes**, function improved [3]."
    result = check.compare(answer, reading)
    assert result["status"] == "disagree"
    assert result["omitted"] == [1]
    assert result["passages"][0] == dict(
        source=1, text="No improvement was detected.", result=True, basis=False
    )
    assert result["passages"][-1]["basis"] and result["concern"]
    assert "uncited" in result["summary"]
    lead = "Maybe — inconclusive [1] [3]"
    assert check.compare(lead, reading)["status"] == "unresolved"
    reviews = [dict(claim=lead, verdict="support")]
    assert check.compare(lead, reading, reviews)["status"] == "agree"
    assert (
        check.compare(lead, reading, reviews + [dict(claim="Other", verdict="conflict")])["status"]
        == "unresolved"
    )
    assert check.compare("No treatment was assigned [1]", reading)["status"] == "inspect"


@pytest.mark.parametrize(
    "patch",
    [
        {"direction": "yes", "results": []},
        {"results": [2, 2]},
        {"results": [True]},
        {"results": [1, 2, 3, 4]},
        {"results": [5]},
        {"basis": False},
        {"basis": None},
        {"caution": "none"},
        {"direction": "invented"},
        {"caution": []},
        {"extra": "unsafe"},
    ],
)
def test_only_bound_passage_ids_and_known_categories(patch):
    with pytest.raises(ValueError):
        check.validate(READING | patch, check.packet("Question", SOURCES)["papers"])


async def test_unavailable_is_not_a_disagreement_and_policy_stops(monkeypatch):
    async def generate(*args, **kwargs):
        raise BudgetDenied
        yield

    monkeypatch.setattr(check, "generate", generate)
    assert await check.read("Question", [SOURCES[1]], None) is None
    reading = await check.read("Question", SOURCES, None)
    assert reading == {"error": "budget"}
    assert check.compare("Yes.", reading)["status"] == "unavailable"

    async def invalid(*args, **kwargs):
        yield '{"direction":"yes","direction":"no","results":[1],"basis":null,"caution":"none"}'

    monkeypatch.setattr(check, "generate", invalid)
    assert await check.read("Question", SOURCES, None) == {"error": "unavailable"}

    async def refused(*args, **kwargs):
        raise AccessChanged
        yield

    monkeypatch.setattr(check, "generate", refused)
    with pytest.raises(AccessChanged):
        await check.read("Question", SOURCES, None)


def test_inadequate_evidence_and_open_questions_are_not_direction_matches():
    papers = check.packet("What happened?", SOURCES)["papers"]
    no_result = check.validate(
        dict(direction="maybe", results=[], basis=None, caution="none"), papers
    )
    assert check.compare("Maybe.", no_result)["status"] == "insufficient"
    open_question = check.validate(READING | dict(direction="open", basis=2), papers)
    assert len(open_question["passages"]) == 2
    assert check.compare("Yes.", open_question)["status"] == "inspect"


def test_disjoint_question_sets_and_shared_error_accounting():
    data = {
        str(i + 1): dict(QUESTION="Question?", CONTEXTS=["A result."], final_decision=label)
        for i, label in enumerate(conclusions.LABELS * 24)
    }
    seen = set()
    for split in ({}, {"held_out": True}, {"fresh": True}, {"confirmation": True}):
        rows, _ = conclusions.sample(data, **split)
        assert len(rows) == 18 and not seen.intersection(rows)
        seen.update(rows)
    score = blind_reading.tally(
        {"a": "yes", "b": "maybe", "c": "no", "d": "yes"},
        {"a": "maybe", "b": "yes", "c": "failed", "d": "yes"},
        {"a": "yes", "b": "yes", "d": "no"},
    )
    assert score == dict(
        total=4,
        answered=3,
        correct=1,
        checked=3,
        checkCorrect=1,
        disagree=2,
        flaggedErrors=1,
        agreedErrors=1,
    )
