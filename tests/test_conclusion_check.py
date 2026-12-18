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


@pytest.mark.parametrize(
    "a,b,focus",
    [
        ("no", "maybe", "null test"),
        ("yes", "maybe", "narrower finding"),
        ("yes", "no", "direction of the comparison"),
    ],
)
def test_disagreement_explains_what_to_check_without_overriding_either_reading(a, b, focus):
    papers = check.packet("Did function improve?", SOURCES)["papers"]
    for first, other in ((a, b), (b, a)):
        reading = check.validate(READING | dict(direction=other), papers)
        result = check.compare(f"{first}, function was measured [1] [3].", reading)
        assert result["status"] == "disagree" and result["holdLead"]
        assert result["first"] == first and result["direction"] == other
        assert focus in result["concern"]
        assert check.CAUTIONS["scope"] in result["concern"]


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
        source=1, text="No improvement was detected.", result=True, basis=False, uncovered=True
    )
    assert result["passages"][-1]["basis"] and result["concern"]
    assert "uncited" in result["summary"]
    lead = "Maybe — inconclusive [1] [3]"
    assert check.compare(lead, reading)["status"] == "unresolved"
    reviews = [
        dict(claim=lead, verdict="support", source=1, quote="No improvement was detected."),
        dict(claim=lead, verdict="support", source=3, quote="A second cohort improved."),
    ]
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


def test_matching_direction_requires_covering_each_result_at_the_right_source():
    reading = check.validate(READING, check.packet("Question", SOURCES)["papers"])
    lead = "Maybe, results differ [1]."
    other = "Participants improved [3]."
    answer = lead + "\n" + other
    review = [
        dict(claim=lead, source=1, verdict="support", quote="No improvement was detected."),
        dict(claim=other, source=3, verdict="support", quote="Follow-up was short."),
    ]
    for wrong in [{}, {"source": 1, "quote": "A second cohort improved."}]:
        result = check.compare(answer, reading, [review[0], review[1] | wrong])
        assert result["status"] == "unresolved" and result["holdLead"]
        assert result["passages"][1]["uncovered"] and not result["omitted"]
    review[1]["passages"] = ["A second cohort improved.", "Follow-up was short."]
    result = check.compare(answer, reading, review)
    assert result["status"] == "agree" and not result["holdLead"]
    assert not any(p.get("uncovered") for p in result["passages"])


def test_plans_and_incomplete_passages_cannot_confirm_conclusions():
    for text in ["The trial will measure mobility.", "The primary outcome was…"]:
        with pytest.raises(ValueError):
            check.validate(READING | {"results": [1]}, {1: {1: text, 4: "Small sample."}})
    interrupted = "Yes, scores increased [1].The selected model cannot continue this conversation."
    assert conclusions.verdict(interrupted) == "unparsed"


def test_comparison_abbreviation_binds_rates_to_the_same_source():
    from solvio import claim_audit, review

    claim = "Rates were 5.3% vs. 8.1% at day 14 [1]."
    assert claim_audit.pairs(claim) == [{"claim": claim, "source": 1}]
    assert claim_audit.pairs(claim, version=1)[0]["claim"].startswith("8.1%")
    text = "Rates were 5.3% vs. 8.1% at day 14."
    record = dict(kind=PUBMED, excerpt=text + " More work is needed.")
    numbered = review.numbered_sources({1: record})
    assert numbered[1]["passages"][1] == text
    assert numbered[1]["passages"][2] == "More work is needed."


def test_live_readings_match_complete_comparisons_while_legacy_ids_are_preserved():
    result = "The rates were 12% vs. 15% at 30 days."
    source = {"kind": PUBMED, "excerpt": result}
    assert len(check.packet("Q", [source])["papers"][1]) == 2
    packet = check.packet("Q", [source], comparisons=True)
    assert packet["papers"][1] == {1: result}
    reading = check.validate(
        {"direction": "yes", "results": [1], "basis": None, "caution": "none"}, packet["papers"]
    )
    review = [
        {
            "source": 1,
            "verdict": "support",
            "claim": "Yes, the rates differed [1].",
            "quote": result,
        }
    ]
    assert check.compare("Yes, the rates differed [1].", reading, review)["status"] == "agree"


async def test_reader_interval_index_keeps_global_ids_and_includes_other_outcomes(monkeypatch):
    from types import SimpleNamespace

    ratio = "The primary outcome improved (HR 0.78, 96% CI 0.68 to 0.88)."
    other = "The secondary endpoint was higher (HR 1.18, 95% CI 1.03 to 1.36)."
    sources = [
        dict(SOURCES[0], excerpt="BACKGROUND: The question was open. " + ratio),
        dict(SOURCES[0], excerpt=other),
    ]
    route = SimpleNamespace(
        provider="anthropic", model="claude-haiku-5-5", base_url="https://api.anthropic.com/v1"
    )

    async def generate(system, messages, **kwargs):
        assert kwargs["response_schema"] == check.READING_SCHEMA
        payload = json.loads(messages[0]["content"])
        assert "draft" not in payload and "answer" not in payload
        assert payload["intervalPassages"] == [
            dict(paper=1, passage=2, opening=ratio),
            dict(paper=2, passage=3, opening=other),
        ]
        yield json.dumps(dict(direction="open", results=[1], basis=None, caution="none"))

    monkeypatch.setattr(check, "generate", generate)
    assert await check.read("Compare primary endpoints", sources, route) == {"error": "unavailable"}
    assert not check.interval_index({1: dict.fromkeys(range(25), ratio)})


def test_reading_reused_for_revision_rechecks_old_uncovered_labels():
    papers = check.packet("Did function improve?", SOURCES)["papers"]
    reading = check.validate(READING, papers)
    original = check.compare("No data.", reading)
    assert any(p.get("uncovered") for p in original["passages"])
    reviews = [
        dict(source=p["source"], verdict="support", quote=p["text"], claim="Result.")
        for p in reading["passages"]
    ]
    revised = check.compare("Result [1]. Another [3].", original, reviews)
    assert not any(p.get("uncovered") for p in revised["passages"])
    assert any(p.get("uncovered") for p in original["passages"])
    assert any(p.get("uncovered") for p in check.compare("No results.", revised)["passages"])
