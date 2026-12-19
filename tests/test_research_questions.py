"""Question coverage must survive independent citation review, correction and replay."""

from types import SimpleNamespace

import pytest

from solvio import catalog, conclusion_audit, conclusion_revision, research_questions
from solvio.sources import PUBMED

QUESTION = "Did mobility improve? What happened to sleep?"
RESULT = "Walking distance increased after rehabilitation."
SLEEP = "Sleep quality was unchanged after rehabilitation."
SOURCE = dict(kind=PUBMED, title="Rehabilitation", key="PMID 123", excerpt=f"{RESULT} {SLEEP}")


@pytest.mark.parametrize(
    ("statement", "quote", "expected"),
    [
        ("7,000 vs 2,000 steps.", "2000 compared with 7000 steps.", "answered"),
        ("7,000 vs 2,000 steps.", "7000 steps per day.", "partial"),
        ("7000 vs 3000 steps.", "2000 compared with 7000 steps.", "partial"),
        ("A 7000-step cutoff.", "A 7000-step cutoff.", "partial"),
    ],
)
def test_exact_pooled_contrast_needs_both_numbers_in_checked_passage(statement, quote, expected):
    question = "What do pooled analyses find for 7,000 versus 2,000 daily steps? Did sleep improve?"
    claim = citation(statement)
    claim["quote"] = quote
    row = dict(
        statement=claim["claim"],
        citations=[1],
        supporting=[
            dict(source=1, text=quote),
            dict(source=1, text="An unrelated 7000 vs 2000 comparison."),
        ],
        opposing=[],
    )
    audit = dict(claims=[row], contrastCheck=True)
    args = (research_questions.parts(question), {"1": ["answered", [1]]}, audit, [claim], [SOURCE])
    audit["requests"] = research_questions.bind(*args)
    assert [q["status"] for q in audit["requests"]] == [expected, "open"]
    research_questions.verify(question, audit, [claim], [SOURCE], None)
    del audit["contrastCheck"]
    assert research_questions.bind(*args)[0]["status"] == "answered"


def test_question_boundaries_preserve_qualifiers_and_overflow():
    assert len(research_questions.parts("1. Compare groups. 2. Report intervals.")) == 2
    assert not research_questions.parts("Compare treatment vs. placebo at 2.5 years.")
    q = "Give the HR and CI for Lee et al. at 2.5 years. Did it replicate and what were the harms?"
    assert list(research_questions.parts(q).values()) == [
        "Give the HR and CI for Lee et al. at 2.5 years.",
        "Did it replicate",
        "and what were the harms?",
    ]
    long = " ".join(f"What about outcome {i}?" for i in range(12))
    parts = research_questions.parts(long)
    assert len(parts) == 8 and " ".join(parts.values()) == long


def citation(text):
    return dict(source=1, claim=text.rstrip(".") + " [1].", quote=text, verdict="support")


@pytest.mark.parametrize("ids", [[True], [-1], [0], [2], [1, 1], [], "1", None])
def test_missing_or_unbound_answer_is_open(ids):
    row = dict(
        statement=citation(RESULT)["claim"],
        citations=[1],
        supporting=[dict(source=1, text=RESULT)],
        opposing=[],
    )
    audit = dict(claims=[row])
    raw = {"1": ["answered", ids]}
    result = research_questions.bind(
        research_questions.parts(QUESTION), raw, audit, [citation(RESULT)], [SOURCE]
    )
    assert [r["status"] for r in result] == ["open", "open"]


@pytest.mark.parametrize(
    "reason", ["alert", "contradicted", "different paper", "different passage", "unclear"]
)
def test_coverage_requires_support_from_the_cited_paper(reason):
    row = dict(
        statement=citation(RESULT)["claim"],
        citations=[1],
        supporting=[dict(source=1, text=RESULT)],
        opposing=[],
    )
    source = SOURCE.copy()
    check = citation(RESULT)
    if reason == "alert":
        source["publicationAlerts"] = [{"kind": "correction"}]
    elif reason == "contradicted":
        row["opposing"] = [dict(source=2)]
    elif reason == "different passage":
        check["quote"] = SLEEP
    elif reason == "different paper":
        row["supporting"] = [dict(source=2)]
    else:
        check["verdict"] = "unclear"
    assert not research_questions.supported(row, [check], [source])


@pytest.mark.asyncio
@pytest.mark.parametrize("repair", ["complete", "missing", "lost"])
async def test_only_a_complete_fresh_review_can_release_the_revision(monkeypatch, repair):
    route = catalog.make_route(id="reader", provider="anthropic", model="claude-haiku-5-5")
    monkeypatch.setattr(catalog, "routes", lambda: {"reader": route})
    reading = dict(
        direction="open",
        caution="none",
        passages=[dict(source=1, text=RESULT, result=True, basis=False)],
    )
    plan = dict(
        queries=[dict(claimChecks=True, reviseConclusion=True)],
        claimVersion=3,
        secondReading=dict(status="inspect", **reading),
    )
    turn = SimpleNamespace(
        question=QUESTION,
        plan=plan,
        answer=citation(RESULT)["claim"],
        sources=[SOURCE],
        review=[citation(RESULT)],
        reviewer=catalog.reviewer_snapshot(route, "default"),
        reasoning="default",
        notice="",
    )
    calls = []

    async def ask(prompt, data, route, stage, *args, **kwargs):
        calls.append(stage)
        assert data["requests"] == {"1": "Did mobility improve?", "2": "What happened to sleep?"}
        if stage == "revision":
            assert data["openRequests"] == {"2": "What happened to sleep?"}
            return {"statements": [[1, SLEEP]]}
        assert "openRequests" not in data
        raw = dict.fromkeys(conclusion_audit.FIELDS, "pass") | dict(
            missed=[], evidence={"1": [[[1, 1]], []]}, responses={"1": ["answered", [1]]}
        )
        if stage == "revisionCheck":
            raw["evidence"]["2"] = [[[1, 2]], []]
            if repair != "missing":
                raw["responses"]["2"] = ["answered", [2]]
            if repair == "lost":
                raw["responses"].pop("1")
        return raw

    async def assess(trial, *args, **kwargs):
        assert trial.answer == citation(RESULT)["claim"] + "\n\n" + citation(SLEEP)["claim"]
        return [citation(RESULT), citation(SLEEP)], ""

    monkeypatch.setattr(conclusion_audit.orchestrator, "ask", ask)
    monkeypatch.setattr(conclusion_revision.review, "assess", assess)
    original = plan["conclusionAudit"] = await conclusion_audit.audit(turn, route)
    assert original["issues"] == [research_questions.ISSUE]
    async for _ in conclusion_revision.revise(turn, route, reading, lambda _: None, ""):
        assert citation(SLEEP)["claim"] not in turn.answer
    assert calls == ["answerCheck", "revision", "revisionCheck"]
    if repair == "complete":
        assert plan["revision"]["status"] == "applied"
        assert citation(SLEEP)["claim"] in turn.answer
        assert all(item["status"] == "answered" for item in plan["conclusionAudit"]["requests"])
    else:
        assert plan["revision"]["status"] == "withheld"
        assert plan["conclusionAudit"] is original
        assert citation(SLEEP)["claim"] not in turn.answer


def test_inference_requires_both_result_passages_and_a_checked_comparison():
    checks = [citation(RESULT), dict(citation(SLEEP), source=2, claim="Sleep was unchanged [2].")]
    rows = [
        dict(
            statement=c["claim"],
            citations=[c["source"]],
            supporting=[dict(source=c["source"], text=c["quote"])],
            opposing=[],
        )
        for c in checks
    ]
    audit = dict(
        claims=rows, checks=dict.fromkeys(conclusion_audit.FIELDS, "pass"), matches=[[1, 1], [2, 2]]
    )
    comparison = dict(items=[dict(source=1, text=RESULT), dict(source=2, text=SLEEP)])

    def coverage():
        return research_questions.bind(
            {"1": "Can the interventions be ranked?"},
            {"1": ["answered", [0]]},
            audit,
            checks,
            [SOURCE, SOURCE],
            comparison,
        )[0]["status"]

    assert coverage() == "answered"
    audit["checks"]["interpretation"] = "uncertain"
    assert coverage() == "open"
    audit["checks"]["interpretation"] = "pass"
    comparison["items"][1]["text"] = RESULT
    assert coverage() == "open"


def test_review_of_trials_cannot_fill_a_missing_trial():
    assert (
        research_questions.reported_design({"title": "Systematic review of randomized trials"})
        is research_questions.POOLED
    )
    assert research_questions.reported_design({"title": "Randomised trial protocol"}) is None


def test_quoted_previous_estimate_does_not_count_as_independent_support():
    previous = "Earlier studies found an OR of 0.75 (95% CI 0.55 to 0.99)."
    updated = "Results: The new OR was 0.88 (95% CI 0.61 to 1.11)."
    source = dict(SOURCE, excerpt=f"Background: Some data exist. {previous} {updated}")
    statement = "The updated OR was 0.75 [1]."
    row = dict(
        statement=statement, citations=[1], supporting=[dict(source=1, text=previous)], opposing=[]
    )
    check = dict(source=1, claim=statement, quote=previous, verdict="support")
    audit = dict(claims=[row], directResults=True)
    raw = {"1": ["answered", [1]]}
    requests = research_questions.parts("What did the update find? Does it agree?")
    assert research_questions.bind(requests, raw, audit, [check], [source])[0]["status"] == "open"
    assert research_questions.supported(row, [check], [source])
    row["supporting"].append(dict(source=1, text=updated))
    assert not research_questions.supported(row, [check], [source], direct=True)
    row["statement"] = check["claim"] = updated + " [1]."
    check["quote"] = updated
    assert research_questions.supported(row, [check], [source], direct=True)


@pytest.mark.parametrize(
    ("ids", "status"), [([1], "partial"), ([2], "partial"), ([1, 2], "answered")]
)
def test_explicit_followup_requires_evidence_from_both_rounds(ids, status):
    question = "Compare that result with a randomized trial. What is uncertain?"
    requests = research_questions.parts(question)
    claims = [dict(citation(text), source=i) for i, text in enumerate((RESULT, SLEEP), 1)]
    rows = [
        dict(
            statement=c["claim"],
            citations=[c["source"]],
            opposing=[],
            supporting=[dict(source=c["source"], text=c["quote"])],
        )
        for c in claims
    ]
    audit = dict(claims=rows, earlierPapers=[2])
    answers = research_questions.bind(
        requests, {"1": ["answered", ids]}, audit, claims, [SOURCE, SOURCE]
    )
    assert answers[0]["status"] == status
    research_questions.verify(
        question, audit | dict(requests=answers), claims, [SOURCE, SOURCE], None
    )
    if status == "partial":
        answers[0]["status"] = "answered"
        with pytest.raises(ValueError, match="Unbound"):
            research_questions.verify(
                question, audit | dict(requests=answers), claims, [SOURCE, SOURCE], None
            )


def test_subgroup_only_answer_cannot_claim_overall_coverage_with_uncited_result():
    question = "What is the overall benefit? What about subgroups?"
    result = "In a subgroup the RR was 0.77 (95% CI 0.60 to 0.99)."
    claim = citation(result)
    claim["quote"] = result
    row = dict(
        statement=claim["claim"],
        citations=[1],
        opposing=[],
        supporting=[dict(source=1, text=result), dict(source=2, text="The overall RR was 1.00.")],
    )
    audit = dict(claims=[row], scopeCheck=True)
    sources = [dict(SOURCE, excerpt=result), dict(SOURCE, key="PMID 456")]
    args = (
        research_questions.parts(question),
        {"1": ["answered", [1]], "2": ["answered", [1]]},
        audit,
        [claim],
        sources,
    )
    audit["requests"] = research_questions.bind(*args)
    assert [q["status"] for q in audit["requests"]] == ["partial", "answered"]
    research_questions.verify(question, audit, [claim], sources, None)
    audit["requests"][0]["status"] = "answered"
    with pytest.raises(ValueError, match="Unbound question coverage"):
        research_questions.verify(question, audit, [claim], sources, None)
