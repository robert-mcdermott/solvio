"""The whole-answer check cannot overrule source and citation checks."""

from types import SimpleNamespace

import pytest

from benchmarks import conclusion_readers
from solvio import conclusion_audit as audit
from solvio.outbound import AccessChanged
from solvio.sources import PUBMED

RESULT = "Walking distance increased by 15 m."
SOURCE = dict(kind=PUBMED, key="PMID 32", title="Mobility", excerpt=RESULT)
REVIEW = dict.fromkeys(audit.FIELDS, "pass") | {"missed": [[1, 1]]}
ITEM = {"source": 1, "text": RESULT}


@pytest.mark.parametrize("missed", [[[True, 1]], [[1, 2]], [[1, 1], [1, 1]], [[1]], [[2, 1]]])
def test_unknown_duplicate_or_incomplete_passages_fail(missed):
    with pytest.raises(ValueError):
        audit.validate(dict(REVIEW, missed=missed), {1: {1: RESULT}})
    with pytest.raises(ValueError):
        audit.validate(REVIEW, {1: {1: RESULT[:-1]}})
    with pytest.raises(ValueError):
        audit.validate(dict(REVIEW, estimates="yes"), {1: {1: RESULT}})


def test_recovery_requires_exact_independent_selection_and_no_conflict():
    result = audit.validate(REVIEW, {1: {1: RESULT}})
    plan = {"studyFindings": {"papers": [{"source": 1, "results": [RESULT]}]}}
    assert audit.corroborated(result, {}, [SOURCE], "", []) == []
    assert audit.corroborated(result, plan, [SOURCE], "", []) == [ITEM]
    assert audit.corroborated(result, plan, [SOURCE], RESULT, []) == []
    for verdict in ("support", "conflict"):
        assert not audit.corroborated(
            result, plan, [SOURCE], "", [dict(source=1, quote=RESULT, verdict=verdict)]
        )
    for paper in [
        dict(SOURCE, excerpt="Changed."),
        dict(SOURCE, publicationAlerts=[{"kind": "correction"}]),
        dict(SOURCE, kind="other"),
    ]:
        with pytest.raises(ValueError):
            audit.corroborated(result, plan, [paper], "", [])


@pytest.mark.asyncio
async def test_fresh_review_checks_answer_but_cannot_override_missing_citations(monkeypatch):
    turn = SimpleNamespace(
        question="Did mobility improve?",
        answer="Outcomes were mixed.",
        sources=[
            SOURCE,
            dict(SOURCE, publicationAlerts=[{"kind": "correction"}], excerpt="Flagged text."),
        ],
        plan={
            "secondReading": {"status": "inspect", "passages": [dict(ITEM, result=True)]},
            "corrections": [{"source": 2}],
        },
        review=[],
    )

    async def model(prompt, data, route, stage, *args, **kwargs):
        assert stage == "answerCheck" and data["answer"] == turn.answer and data["flagged"] == [2]
        assert data["papers"] == {1: {1: RESULT}}
        assert set(data) == {"papers", "question", "answer", "flagged", "publications"}
        return REVIEW

    monkeypatch.setattr(audit.orchestrator, "ask", model)
    result = await audit.audit(turn, None)
    assert result["status"] == "checked"
    assert result["recovered"] == [ITEM]
    assert result["issues"] == [
        audit.FIELDS["coverage"],
        "Incomplete citation support",
        "Unresolved publication corrections",
    ]

    async def invalid(*args, **kwargs):
        return {"coverage": "pass"}

    monkeypatch.setattr(audit.orchestrator, "ask", invalid)
    assert await audit.audit(turn, None) == {"status": "unavailable"}

    async def stop(*args, **kwargs):
        raise AccessChanged

    monkeypatch.setattr(audit.orchestrator, "ask", stop)
    with pytest.raises(AccessChanged):
        await audit.audit(turn, None)


@pytest.mark.asyncio
async def test_blind_reader_retry_only_for_invalid_judgments(monkeypatch):
    calls = []
    valid = dict.fromkeys(conclusion_readers.AXES, "fail")

    async def model(prompt, *args, **kwargs):
        calls.append(prompt)
        return valid if len(calls) > 1 else {}

    monkeypatch.setattr(conclusion_readers.orchestrator, "ask", model)
    retries = []
    for _ in range(2):
        assert (
            await conclusion_readers.judge({}, SimpleNamespace(model="reader"), retries=retries)
            == valid
        )
    assert retries == ["reader"] and len(calls) == 3


def test_interval_failures_distinguish_alerts_from_other_gaps():
    uid, estimate = next(iter(conclusion_readers.ALL_INTERVALS.items()))
    record = dict(SOURCE, key="PMID " + uid)
    check = conclusion_readers.interval_status
    assert check([], uid, False) == "paper_missing"
    assert check([record], uid, False) == "no_matching_interval_in_excerpt"
    record["excerpt"] = estimate
    assert check([record], uid, False) == "no_matching_cited_statement"
    assert check([record], uid, True) == "matched"
    record["publicationAlerts"] = [{"kind": "correction"}]
    assert check([record], uid, False) == "publication_alert"


def test_comparator_between_ratio_and_number_checked_separately_from_frozen_score():
    from solvio import statistical_support as stats

    original = "Hazard ratio with intensive control, 0.82 (95% CI 0.71 to 0.93)."
    answer = "Hazard ratio with intensive versus standard control **0.82 (95% CI 0.71 to 0.93)**."
    assert not stats.statistical_checks(answer, [original])
    assert stats.statistical_checks(answer.replace("0.82", "0.81"), [original])
    assert stats.statistical_checks(answer.replace("0.71", "0.73"), [original])
    assert not list(stats.effects(stats.normalize(answer), qualified=True))
    assert not list(
        stats.comparison_effects(stats.normalize(answer.replace("control", "control at week 6")))
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "question,needs_ranges",
    [("What did these hazard ratios show?", True), ("Did mobility improve?", False)],
)
async def test_ratio_review_is_scoped_and_blind_to_writing_guidance(
    monkeypatch, question, needs_ranges
):
    turn = SimpleNamespace(
        question=question,
        answer="Outcomes were mixed.",
        sources=[SOURCE],
        plan={"studyFindings": {"papers": []}},
        review=[],
    )

    async def model(prompt, data, *args, **kwargs):
        assert (audit.RATIO_PROMPT in prompt) == needs_ranges
        assert "ratioRanges" not in data and "studyFindings" not in data
        return dict(REVIEW, missed=[])

    monkeypatch.setattr(audit.orchestrator, "ask", model)
    assert (await audit.audit(turn, None))["status"] == "checked"


@pytest.mark.asyncio
async def test_direct_reader_constrains_each_grade_and_rejects_unknown_values(monkeypatch):
    route = SimpleNamespace(
        provider="anthropic", base_url="https://api.anthropic.com/v1", model="claude-haiku-5-5"
    )

    async def ask(prompt, payload, reader, stage, model, **options):
        schema = model.keywords["response_schema"]
        assert set(schema["required"]) == set(conclusion_readers.AXES)
        assert not schema["additionalProperties"]
        return dict.fromkeys(conclusion_readers.AXES, "pass") | {"coverage": "missing"}

    monkeypatch.setattr(conclusion_readers.orchestrator, "ask", ask)
    assert set((await conclusion_readers.judge({}, route)).values()) == {"unavailable"}
