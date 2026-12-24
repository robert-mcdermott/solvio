"""A reviewer can challenge an interpretation without regenerating the results."""

from types import SimpleNamespace

import pytest

from benchmarks import design_challenge as bench
from solvio import (
    claim_audit,
    conclusion_audit,
    inference_repair,
    investigation_report,
    review,
    verified_findings,
)
from solvio import conclusion_revision as cr
from solvio.study_passages import split_passages

TEXT = "The hazard ratio for death was 0.88 (95% CI, 0.70 to 1.12)."
OTHER = "The hazard ratio for admission was 1.14 (95% CI, 0.80 to 1.50)."
FACT = TEXT[:-1] + " [1]."
SOUND = "A reduction in mortality was not established."
FLAW = "The treatment definitely prevented deaths."


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    [
        "keep",
        "replace",
        "gap",
        "disagree",
        "conflict",
        "new numbers",
        "wrong evidence",
        "veto",
        "withheld",
        "outside",
        "changed claim",
    ],
)
async def test_reconcile_opening(monkeypatch, case):
    keep = case in ("keep", "outside", "conflict")
    start = SOUND if keep else FLAW
    answer = start + "\n\n" + FACT
    paper = bench.publication(
        dict(pmid="123", title="Randomized trial", abstractText=TEXT + " " + OTHER)
    )
    finding = dict(claim=FACT, source=1, quote=TEXT, verdict="support")
    checks = [finding]
    if case == "conflict":
        checks.insert(0, dict(claim=start, source=1, quote=TEXT, verdict="conflict"))
    reading = dict(
        direction="open",
        caution="precision",
        passages=[dict(source=1, result=True, basis=False, text=TEXT)],
    )
    audit = dict(
        status="checked",
        checks=dict.fromkeys(conclusion_audit.FIELDS, "pass"),
        missed=[],
        inferenceVersion=1,
    )
    if not keep:
        audit["checks"]["interpretation"] = "issue"
    if case in ("outside", "disagree", "gap"):
        reading["passages"].append(dict(source=1, result=True, basis=False, text=OTHER))
        audit["missed"] = [dict(source=1, text=OTHER)]
    plan = dict(
        multiStep=True,
        claimVersion=3,
        verifyDiscovery=True,
        queries=[dict(claimChecks=True)],
        conclusionAudit=audit,
        secondReading=cr.conclusion_check.compare(answer, reading, checks),
    )
    audit["issues"] = conclusion_audit.summary(audit, plan, answer, [paper], checks)
    turn = SimpleNamespace(
        answer=answer,
        question="Was mortality reduced?",
        plan=plan,
        sources=[paper],
        review=checks,
        reasoning="default",
        reviewer=dict(reasoning="default"),
        notice="",
    )
    scope = {"1": "covered"}
    if len(reading["passages"]) > 1:
        scope["2"] = "gap" if case == "gap" else "outside"

    async def assess(candidate, route, revision):
        assert candidate.answer == FACT and revision
        if case == "wrong evidence":
            return [dict(finding, quote=OTHER)], ""
        if case == "changed claim":
            return [dict(finding, claim=FACT.replace("0.88", "0.78"))], ""
        return [finding], ""

    async def ask(prompt, data, route, purpose, generate, **kwargs):
        if purpose == "revision":
            replacement = "" if keep else SOUND
            if case == "new numbers":
                replacement = "Mortality was reduced by 90%."
            return dict(action="keep" if keep else "replace", replacement=replacement, scope=scope)
        assert purpose == "revisionCheck"
        assert "scope" not in data and "opening" not in data
        assert data["statisticalInterpretation"] == SOUND
        return dict(
            dict.fromkeys(conclusion_audit.FIELDS, "pass"),
            challenge="The interval crosses one.",
            reasoningCheck="uncertain" if case == "veto" else "pass",
            scope={"1": "covered", "2": "gap"} if case == "disagree" else scope,
            evidence={"1": [[[1, 1]], []]},
            missed=[[1, 2, "Missing result"]] if case == "withheld" else [],
            **({"responses": {"1": ["answered", [1]]}} if "requests" in data else {}),
        )

    monkeypatch.setattr(cr.review, "assess", assess)
    monkeypatch.setattr(cr.orchestrator, "ask", ask)
    monkeypatch.setattr("solvio.catalog.reviewer_route", lambda _: object())
    async for step in cr.revise(turn, None, reading, lambda _: None, ""):
        assert step.answer == answer
    if case not in ("keep", "replace", "outside"):
        assert plan["revision"]["status"] == "withheld"
        assert turn.answer == answer and plan["conclusionAudit"] == audit
        return
    assert plan["revision"]["status"] == "applied"
    assert plan["revision"]["preserved"] == keep
    assert turn.answer == FACT
    plan["conclusionVersion"] = verified_findings.VERSION
    saved = dict(
        status="complete", plan=plan, answer=turn.answer, sources=[paper], review=turn.review
    )
    claim_audit.attach(saved)
    assert saved["checkedConclusion"]["interpretation"]["text"] == SOUND
    snapshot = dict(saved, plan=plan, assessments=[dict(checks=turn.review)])
    report = investigation_report.checked_conclusions([snapshot], [{1: 1}], [dict(flags=set())])
    assert any(SOUND in line for line in report)
    assert all(FLAW not in line for line in report)
    assert not any(
        SOUND in line
        for line in investigation_report.checked_conclusions(
            [snapshot], [{1: 1}], [dict(flags={"publication alert"})]
        )
    )
    if case == "outside":
        assert plan["secondReading"]["passages"][1]["outsideQuestion"]
    proposal = plan["conclusionAudit"]["statisticalInterpretation"]
    assert not cr.statistical_interpretation.matches(
        dict(proposal, text=FLAW), turn.review, {1: {1: TEXT, 2: OTHER}}, reading
    )
    assert not cr.statistical_interpretation.matches(
        dict(proposal, scope={"1": "outside"}), turn.review, {1: {1: TEXT, 2: OTHER}}, reading
    )


def test_thresholds_are_not_interchangeable():
    passage = (
        "In patients with high-risk symptoms, the sensitivity at cut-off values of 3 and 12 μg/g "
        "was 91.7 (95 per cent c.i. 80.0 to 98.5) and 81.2 (75.5 to 87.4) per cent respectively, "
        "compared with 80 and 76 per cent in patients with low-risk symptoms."
    )
    assert split_passages(passage, comparisons=True) == [passage]
    claim = "At 12 μg/g, sensitivity in the high-risk group was 81.2% [1]."
    assert not review.check_quantities(claim, [passage])
    for wrong in ("3 μg/g", "low-risk", "specificity", "91.7%"):
        original = {
            "3 μg/g": "12 μg/g",
            "low-risk": "high-risk",
            "specificity": "sensitivity",
            "91.7%": "81.2%",
        }[wrong]
        assert review.check_quantities(claim.replace(original, wrong), [passage])
    assert review.check_quantities(claim, [passage.replace("3 and", "3, 7, and")])


def test_transition_interval_requires_matching_endpoint():
    text = (
        "Hazard ratios were 1.22 (95% confidence interval 1.1 to 1.3) for the transition from "
        "admission to surgery and 1.17 (1.1 to 1.4) from admission to discharge."
    )
    claim = "For the transition from admission to surgery, the hazard ratio was 1.22 (95% CI, 1.1 to 1.3)."
    assert not review.statistical_checks(claim, [text])
    assert review.statistical_checks(claim.replace("surgery", "discharge"), [text])
    assert review.statistical_checks(claim.replace("1.3", "1.4"), [text])


def test_protect_grounded_clause_and_refuse_edits_just_for_style():
    fact = "The estimated risk was 12%"
    request = dict(
        opening=fact + ", proving the treatment works.",
        protectedClauses=[fact],
        findings=[fact + " [1]."],
        reviewPassages=["1"],
    )
    audit = dict(checks=dict(interpretation="issue"))
    turn = SimpleNamespace(plan=dict(conclusionAudit=audit), review=[], answer=request["opening"])
    raw = dict(
        scope={"1": "covered"},
        action="replace",
        replacement=fact + ", but efficacy remains uncertain.",
    )
    assert inference_repair.decision(raw, request, turn) == raw["replacement"]
    for replacement in (
        "Efficacy is uncertain.",
        fact + " and mortality was 12%.",
        fact + " and " + fact,
    ):
        assert not inference_repair.decision(dict(raw, replacement=replacement), request, turn)
    audit["checks"]["interpretation"] = "pass"
    assert not inference_repair.decision(raw, request, turn)
