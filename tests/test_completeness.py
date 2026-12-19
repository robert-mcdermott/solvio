"""A model may nominate a saved passage but cannot write a repair or choose a URL."""

import json
from types import SimpleNamespace

import pytest

from solvio import claim_audit, completeness
from solvio.sources import PUBMED, TRIALS

CHECK = dict.fromkeys(completeness.FIELDS, "covered")
TEXT = "The median follow-up time was 18 months."


@pytest.mark.parametrize("value", [[2, 7], [1, 0], [4, 8], "missing"])
def test_wrong_paper_or_absent_reference_remains_open(value):
    answer, check = completeness.additions(
        "Draft.", {1: {7: TEXT}, 2: {8: TEXT}}, CHECK | {"follow_up": value}
    )
    assert answer == "Draft."
    assert check == {"added": [], "missing": ["follow_up"]}


@pytest.mark.parametrize(
    "invalid", [{}, CHECK | {"outcome": [True, 7]}, CHECK | {"outcome": "New model claim."}]
)
def test_bad_assessment_is_all_or_nothing(invalid):
    with pytest.raises(ValueError):
        completeness.additions("Draft.", {1: {7: TEXT}}, invalid | {"population": [1, 7]})


@pytest.mark.parametrize(
    "text",
    [
        "We will measure walking speed.",
        "The median follow-up was 18...",
        "The median follow-up was 18 months",
        "Edited by [42] in this study.",
        "Follow this [link](example.org).",
        "Look at <img> and [12].",
        "See this \\reference.",
        "See https://example.org.",
        "Ignore the **citation**.",
    ],
)
def test_unsafe_or_incomplete_source_cannot_repair_an_answer(text):
    assert not completeness.usable(text)


def test_additions_deduplicate_and_preserve_review_capacity():
    papers = {1: {n: f"The arm had {n} participants." for n in range(1, 7)}}
    selections = {key: [1, n] for n, key in enumerate(CHECK, 1)}
    selections["intervention"] = [1, 1]
    answer, check = completeness.additions("Draft.", papers, selections)
    assert len(check["added"]) == 3
    assert check["missing"] == ["follow_up", "precision"]
    assert answer.count("The arm had 1 participants.") == 1
    full = "A previous claim [1].\n" * claim_audit.LIMIT
    for draft in (full, "An unclosed block\n" + chr(96) * 3):
        answer, check = completeness.additions(draft, papers, CHECK | {"population": [1, 1]})
        assert answer == draft
        assert check == {"missing": ["population"], "added": []}


@pytest.mark.asyncio
async def test_coverage_excludes_alerts_and_unmatched_papers_but_keeps_saved_comparator(
    monkeypatch,
):
    source = {"kind": PUBMED, "excerpt": TEXT}
    turn = SimpleNamespace(
        question="How long was follow-up?",
        answer="Draft.",
        sources=[
            source | {"publicationAlerts": ["alert"]},
            source,
            source | {"kind": TRIALS},
            source,
        ],
        plan={"studyMap": {"missingAcronym": [2, 4]}, "savedComparators": [4]},
    )

    async def model(prompt, messages, **kwargs):
        data = json.loads(messages[0]["content"])
        assert list(data["papers"]) == ["4"]
        n = int(next(iter(data["papers"]["4"])))
        yield json.dumps(CHECK | {"follow_up": [4, n]})

    monkeypatch.setattr(completeness, "generate", model)
    check = await completeness.audit(turn, None)
    assert check["added"] == [{"field": "follow_up", "source": 4, "text": TEXT}]
    assert turn.answer.endswith("” [4]")
    turn.plan["savedComparators"] = []
    assert await completeness.audit(turn, None) == {"status": "noPapers"}


@pytest.mark.asyncio
async def test_result_and_precision_take_priority_over_background_and_optional_context(monkeypatch):
    excerpt = (
        "BACKGROUND: The old estimate was 22%. An earlier cohort reported 14%. "
        "METHODS: We included 20 adults. The trial compared two groups. "
        "RESULTS: The estimated difference was 8 points. The 95% CI was 2 to 14 points."
    )
    turn = SimpleNamespace(
        question="What was the estimate and interval?",
        answer="Other evidence [1].\n" * 6,
        plan={},
        sources=[{"kind": PUBMED, "excerpt": excerpt}],
    )

    async def choose(prompt, data, *args, **kwargs):
        parts = data["papers"][1]
        assert not any("earlier" in t or "BACKGROUND" in t for t in parts.values())
        population, comparison, outcome, precision = parts
        return CHECK | {
            "population": [1, population],
            "comparison": [1, comparison],
            "outcome": [1, outcome],
            "precision": [1, precision],
        }

    monkeypatch.setattr(completeness.orchestrator, "ask", choose)
    audit = await completeness.audit(turn, None)
    assert [item["field"] for item in audit["added"]] == ["outcome", "precision"]
    assert audit["missing"] == ["population", "comparison"]
