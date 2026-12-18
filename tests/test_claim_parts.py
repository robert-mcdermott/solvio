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
