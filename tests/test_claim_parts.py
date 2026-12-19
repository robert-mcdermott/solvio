"""A favorable overall review cannot override a disputed scientific claim."""

from types import SimpleNamespace

import pytest

from benchmarks import claim_verification as bench
from solvio import (
    agent,
    catalog,
    claim_audit,
    claim_parts,
    conclusion_audit,
    conclusion_revision,
    worker,
)
from solvio.outbound import AccessChanged
from solvio.sources import PUBMED


def test_compound_statement_and_estimate_boundaries():
    parts, data = bench.inputs(bench.CASES["compound"])
    assert data["claims"] == {
        "1": "The program reduced fatigue",
        "2": "improved sleep at six months.",
    }
    rows = claim_parts.bind(parts, {"1": [[[1, 1]], []], "2": [[], [[1, 2]]]}, data["papers"])
    assert rows[0]["statement"] == rows[1]["statement"]
    assert rows[0]["supporting"][0]["text"] == data["papers"][1][1]
    assert rows[1]["opposing"][0]["text"] == data["papers"][1][2]
    assert len(claim_parts.split("A and B differed (HR 0.8; 95% CI 0.7 to 0.9) [1].", 3)) == 1
    assert len(claim_parts.split("Scores rose and attendance declined [1].", 3)) == 2
    assert len(claim_parts.split("Scores and attendance declined [1].", 3)) == 1
    assert not claim_parts.split("Scores fell [1].\n" * (claim_parts.LIMIT + 1), 3)


@pytest.mark.parametrize(
    "refs",
    [
        {},
        {"1": [[], []], "2": [[], []]},
        {"1": [[[1, 1]]]},
        {"1": [[[True, 1]], []]},
        {"1": [[[1, 2]], []]},
        {"1": [[[1, 1]], [[1, 1]]]},
        {"1": [[[1, 1], [1, 1]], []]},
    ],
)
def test_invalid_evidence_is_never_silently_dropped(refs):
    parts, data = bench.inputs(bench.CASES["opposing"])
    with pytest.raises(ValueError):
        claim_parts.bind(parts, refs, data["papers"])


@pytest.mark.parametrize(
    "text", ["The results were lower...", "Scores increased", "We will measure scores."]
)
def test_reject_non_results(text):
    parts, _ = bench.inputs(bench.CASES["opposing"])
    with pytest.raises(ValueError):
        claim_parts.bind(parts, {"1": [[], [[1, 1]]]}, {1: {1: text}})


@pytest.mark.asyncio
async def test_separate_reader_challenges_supported_citation(monkeypatch):
    question, answer, texts, _ = bench.CASES["opposing"]
    reviewer = catalog.make_route(id="peer", provider="ollama", model="glm-5.4:cloud")
    monkeypatch.setattr(catalog, "routes", lambda: {"peer": reviewer})
    turn = SimpleNamespace(
        question=question,
        answer=answer,
        sources=[dict(kind=PUBMED, excerpt=t) for t in texts],
        plan={
            "queries": [{"claimChecks": True, "reviseConclusion": True}],
            "claimVersion": 3,
            "multiStep": True,
            "secondReading": {"status": "inspect", "passages": []},
        },
        review=[dict(claim=answer, source=1, verdict="support", quote=texts[0])],
        reviewer=catalog.reviewer_snapshot(reviewer, "default"),
    )
    raw = dict.fromkeys(conclusion_audit.FIELDS, "pass") | dict(
        missed=[], evidence={"1": [[[1, 1]], [[2, 2]]]}
    )

    async def ask(prompt, data, route, stage, model, **kwargs):
        assert (
            stage == "answerCheck" and route is reviewer and model.keywords["effort"] == "default"
        )
        assert set(data) == {"papers", "claims", "flagged", "publications", "question", "answer"}
        assert "Opposing means" in prompt
        return raw

    monkeypatch.setattr(conclusion_audit.orchestrator, "ask", ask)
    writer = object()
    assert worker.call_route(turn, writer, "answerCheck") is reviewer
    audit = turn.plan["conclusionAudit"] = await conclusion_audit.audit(turn, writer)
    assert "Potentially contradictory evidence" in audit["issues"]
    assert not conclusion_revision.accepted(audit, {}, [1], False)
    saved = dict(status="complete", **vars(turn))
    claim_audit.attach(saved)
    assert saved["claimAudit"]["rows"][0]["status"] == "partial"
    assert "higher risk" not in agent.prior_answer(turn, [])
    reading = {"passages": [dict(result=True, source=1, text=texts[0])]}
    assert conclusion_revision.packet(turn, reading) is None
    turn.review = []
    data = conclusion_revision.packet(turn, reading)
    assert data["contrary"][0]["source"] == 2
    turn.review = saved["review"]
    raw["evidence"]["1"][1] = []
    cleared = await conclusion_audit.audit(turn, writer)
    assert not conclusion_revision.accepted(cleared, audit, [1], False)
    raw.pop("evidence")
    incomplete = await conclusion_audit.audit(turn, writer)
    assert "Claim checks incomplete" in incomplete["issues"]
    assert not conclusion_revision.accepted(incomplete, audit, [1], False)
    turn.reviewer["route"] = "replaced"
    with pytest.raises(AccessChanged):
        await conclusion_audit.audit(turn, writer)
    turn.plan["queries"] = [{}]
    assert worker.call_route(turn, writer, "answerCheck") is writer


def test_replay_is_bound_to_inputs_and_partial_coverage():
    for run in bench.read(bench.SCORES):
        score = bench.score(run)
        assert score["attempted"] == len(run["cases"])
        assert score["total"] == 8
        with pytest.raises(ValueError):
            bench.score(dict(run, inputs="different"))
    run = {"inputs": bench.digest(), "cases": {k: v[-1] for k, v in bench.CASES.items()}}
    assert bench.score(run) == dict(
        attempted=10,
        total=10,
        claims=12,
        opposing=5,
        valid=10,
        exact=10,
        correct=12,
        detected=5,
        false_alarms=0,
    )


def test_revised_readers_grade_claims_separately_from_the_whole_draft():
    readers = bench.read(bench.REVISED)
    assert {r["model"] for r in readers} == {"claude-haiku-5.5", "claude-sonnet-5.5"}
    for run in readers:
        scores = bench.answer_score(run)
        assert scores["correct"] == scores["claims"] == 12
        assert scores["detected"] == scores["opposing"] == 5
        assert scores["flagged"] == scores["flawed"] == 8
        assert scores["cleared"] == scores["supported"] == 2
        assert scores["interpretation_issues"] < scores["flawed"]
        assert not run["missed"]["reverse"]
        assert run["checks"]["reverse"]["interpretation"] == "pass"
        with pytest.raises(ValueError):
            bench.answer_score(dict(run, missed=dict(run["missed"], reverse=[[2, 1]])))


def test_reverse_comparison_requires_same_source_even_when_missed_is_empty():
    case = bench.CASES["reverse"]
    question, answer, excerpts, _ = case
    run = bench.read(bench.REVISED)[0]
    rows = bench.replay(case, run["cases"]["reverse"])
    result = dict(source=1, text=excerpts[0])
    plan = dict(
        conclusionAudit=dict(claims=rows, issues=["Potentially contradictory evidence"], missed=[])
    )
    turn = SimpleNamespace(
        plan=plan,
        question=question,
        answer=answer,
        reviewer={"route": "peer"},
        sources=[dict(kind=PUBMED, excerpt=excerpts[0])],
        review=[dict(source=1, claim=answer, verdict="conflict", quote=excerpts[0])],
    )
    reading = {"passages": [dict(result=True, **result)]}
    data = conclusion_revision.packet(turn, reading)
    assert data["missed"] == [result]
    assert "direction" in data["claimReview"][0]["check"]
    # A new conclusion cannot simply drop the contrary finding or mismap it.
    corrected = "Mobility was higher in the program arm at discharge [1]."
    check = dict(source=1, claim=corrected, quote=excerpts[0], verdict="support")
    revised = dict(claims=[dict(statement=corrected, supporting=[result])])
    verify = conclusion_revision.verified_disputed_evidence
    assert verify(plan, reading, [check], revised)
    assert not verify(plan, reading, [check], {"claims": []})
    assert not verify(plan, reading, [dict(check, source=2)], revised)
    assert not verify(plan, reading, [dict(check, claim=answer)], revised)
    assert not verify(plan, reading, [dict(check, verdict="unclear")], revised)
    turn.sources[0]["publicationAlerts"] = [{"kind": "correction"}]
    assert conclusion_revision.packet(turn, reading) is None


def test_keep_independently_selected_correct_part_of_a_disputed_sentence():
    case = bench.CASES["compound"]
    rows = bench.replay(case, bench.read(bench.REVISED)[0]["cases"]["compound"])
    plan = {"conclusionAudit": {"claims": rows}}
    one = rows[0]["supporting"][0]
    two = rows[1]["opposing"][0]
    reading = {"passages": [dict(two, result=True), dict(one, result=False)]}
    assert conclusion_revision.disputed_evidence(plan, reading) == [(1, two["text"])]
    plan["studyFindings"] = {"papers": [dict(source=1, results=[one["text"]])]}
    assert set(conclusion_revision.disputed_evidence(plan, reading)) == {
        (1, two["text"]),
        (1, one["text"]),
    }
    assert not claim_audit.review_focus(rows[0])


@pytest.mark.parametrize(
    ("case", "phrase"),
    [
        ("mechanism", "association"),
        ("precision", "interval"),
        ("equivalence", "margin"),
        ("opposing", "both ways"),
    ],
)
def test_show_a_specific_review_question_without_altering_saved_evidence(case, phrase):
    record = bench.CASES[case]
    parts = bench.replay(record, bench.read(bench.REVISED)[0]["cases"][case])
    saved = {"claims": parts}
    turn = dict(
        status="complete",
        answer=record[1],
        review=[],
        plan={"multiStep": True, "conclusionAudit": saved},
        sources=[dict(kind=PUBMED, excerpt=t) for t in record[2]],
    )
    claim_audit.attach(turn)
    assert phrase in turn["plan"]["conclusionAudit"]["claims"][-1]["focus"]
    assert "focus" not in saved["claims"][-1]


@pytest.mark.asyncio
@pytest.mark.parametrize("matches", [True, False])
async def test_correction_needs_agreement_on_the_recovered_passage(monkeypatch, matches):
    case = bench.CASES["reverse"]
    question, original, excerpts, _ = case
    run = bench.read(bench.REVISED)[0]
    previous = dict(
        claims=bench.replay(case, run["cases"]["reverse"]),
        missed=[],
        issues=["Potentially contradictory evidence"],
    )
    turn = SimpleNamespace(
        plan=dict(conclusionAudit=previous, multiStep=True, claimVersion=3),
        answer=original,
        question=question,
        sources=[dict(kind=PUBMED, excerpt=excerpts[0])],
        review=[],
        reviewer={"route": "peer"},
        reasoning="medium",
    )
    reading = dict(
        direction="open",
        caution="none",
        passages=[dict(source=1, text=excerpts[0], result=True, basis=False)],
    )
    corrected = "At discharge, the mean mobility score was significantly lower in usual care than in the program arm."

    async def write(prompt, data, *args, **kwargs):
        assert data["missed"] == [dict(source=1, text=excerpts[0])]
        return {"statements": [[1, corrected]]}

    async def check(trial, *args, **kwargs):
        return [dict(source=1, claim=trial.answer, verdict="support", quote=excerpts[0])], ""

    async def verify(trial, *args, **kwargs):
        # Even a favorable overall grade cannot clear a missing passage match.
        rows = bench.replay((question, trial.answer, excerpts, []), [[[1], []]]) if matches else []
        return dict(
            status="checked",
            checks=dict.fromkeys(conclusion_audit.FIELDS, "pass"),
            claims=rows,
            issues=[],
            missed=[],
        )

    monkeypatch.setattr(conclusion_revision.orchestrator, "ask", write)
    monkeypatch.setattr(conclusion_revision.review, "assess", check)
    monkeypatch.setattr(conclusion_audit, "audit", verify)
    async for _ in conclusion_revision.revise(turn, None, reading, lambda _: None, ""):
        pass
    result = turn.plan["revision"]
    if matches:
        assert result["status"] == "applied" and result["targets"] == 1
        assert turn.answer == corrected[:-1] + " [1]."
    else:
        assert result["status"] == "withheld" and result["reason"] == "passages"
        assert turn.answer == original and turn.plan["conclusionAudit"] is previous


@pytest.mark.parametrize(
    "source,agreement,expected", [(1, True, "support"), (2, True, "partial"), (2, False, "support")]
)
def test_discovery_checks_agree_on_passage_before_reuse(source, agreement, expected):
    question, answer, texts, _ = bench.CASES["opposing"]
    parts, data = bench.inputs(bench.CASES["opposing"])
    rows = claim_parts.bind(parts, {"1": [[[source, source]], []]}, data["papers"])
    audit = dict(
        status="checked",
        checks=dict.fromkeys(conclusion_audit.FIELDS, "pass"),
        claims=rows,
        missed=[],
    )
    if agreement:
        audit["passageAgreement"] = True
    turn = SimpleNamespace(
        question=question,
        answer=answer,
        sources=[dict(kind=PUBMED, excerpt=t) for t in texts],
        plan=dict(
            claimVersion=3,
            multiStep=True,
            verifyDiscovery=agreement,
            conclusionAudit=audit,
            secondReading=dict(status="inspect", passages=[]),
        ),
        review=[dict(claim=answer, source=1, verdict="support", quote=texts[0])],
    )
    issues = conclusion_audit.summary(audit, turn.plan, answer, turn.sources, turn.review)
    assert issues == (
        ["Claim and citation checks disagree on the supporting passage"]
        if expected == "partial"
        else []
    )
    saved = dict(status="complete", **vars(turn))
    claim_audit.attach(saved)
    assert saved["claimAudit"]["rows"][0]["status"] == expected
    if expected == "partial":
        assert "higher risk" not in agent.prior_answer(turn, [])
