from types import SimpleNamespace

import pytest

from benchmarks.arm_verification import matches
from solvio import claim_audit, review
from solvio import conclusion_revision as revision
from solvio.sources import PUBMED
from solvio.statistical_support import statistical_checks

GROUPS = (
    "The relative risks of recurrence versus placebo were 0.60 in the 5-mg group "
    "(95 percent confidence interval, 0.50 to 0.70) and 0.90 in the 15-mg group "
    "(95 percent confidence interval, 0.77 to 1.10)."
)
HR = (
    "Hazard ratio for 20 mg of sample vs. placebo, 0.85; 95% CI, 0.75 to 0.96; "
    "hazard ratio for 40 mg of sample vs. placebo, 0.81; 95% CI, 0.70 to 0.94."
)
ESTIMATE = "15 mg vs placebo, RR 0.90 (95% CI 0.77 to 1.10)"
BULLET = f"- Recurrence at {ESTIMATE}. No clear difference was detected [1]."


@pytest.mark.parametrize(
    ("source", "claim"),
    [
        (GROUPS, ESTIMATE),
        (GROUPS, "5 mg vs placebo, RR 0.60 (95% CI 0.50 to 0.70)"),
        (HR, "40 mg vs placebo, HR 0.81 (95% CI 0.70 to 0.94)"),
        (
            "Death with 5 mg/kg versus control (HR 0.88, 95% CI 0.78 to 0.99).",
            "Death at 5 mg/kg, HR 0.88 (95% CI 0.78 to 0.99)",
        ),
        ("Hazard ratio for death, 0.76; 96% CI 0.61 to 0.88.", "HR 0.76 (96% CI 0.61 to 0.88)"),
    ],
)
def test_explicit_arm_result(source, claim):
    assert not statistical_checks(claim, [source])


@pytest.mark.parametrize(
    ("source", "claim"),
    [
        (GROUPS, ESTIMATE.replace("15 mg", "5 mg")),
        (GROUPS, ESTIMATE.replace("15 mg", "15 mg/kg")),
        (GROUPS, ESTIMATE.replace("15 mg vs placebo", "placebo vs 15 mg")),
        (GROUPS, ESTIMATE.replace("15 mg vs placebo, ", "")),
        (GROUPS, ESTIMATE.replace("0.77 to 1.10", "0.50 to 0.70")),
        (GROUPS, ESTIMATE.replace("95%", "99%")),
        (HR, "40 mg vs placebo, HR 0.85 (95% CI 0.75 to 0.96)"),
        ("The two arms received 5 mg and 15 mg. The RR was 0.90 (95% CI 0.77 to 1.10).", ESTIMATE),
        ("Outcome rates were 0.90 in the 15-mg group (95% CI 0.77 to 1.10).", ESTIMATE),
    ],
)
def test_misassigned_or_ambiguous_result(source, claim):
    assert statistical_checks(claim, [source])


def draft(answer=BULLET):
    return SimpleNamespace(
        answer=answer,
        status="running",
        notice="",
        sources=[
            dict(
                kind=PUBMED,
                title="Randomized sample trial",
                detail="Journal · 2018",
                excerpt=GROUPS,
            )
        ],
        plan=dict(
            orchestrated=True,
            multiStep=True,
            namedStudy={"name": "Sample"},
            claimVersion=3,
            queries=[{"reviseConclusion": True}],
        ),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("verdict", ["support", "partial", "conflict", None])
async def test_late_citation_requires_fresh_passage_review(monkeypatch, verdict):
    import json

    turn = draft()
    calls = []

    async def reviewer(prompt, messages, **kwargs):
        data = json.loads(messages[0]["content"])
        calls.append(data["checks"])
        yield json.dumps({"0": {verdict: 1} if verdict else None, "1": {"support": 1}})

    monkeypatch.setattr(review, "generate", reviewer)
    rows, note = await review.assess(turn, None)
    assert len(calls) == 1 and len(calls[0]) == 2
    assert [(r["source"], r["claim"]) for r in rows] == [
        (p["source"], p["claim"]) for p in claim_audit.pairs(turn.answer)
    ]
    if verdict == "support":
        assert turn.answer == BULLET.replace(". No", " [1]. No")
        assert "added a citation" in turn.notice
    else:
        assert turn.answer == BULLET and len(rows) == 1 and "citation" in note


def test_paragraph_can_use_adjacent_citation_but_tables_and_links_cannot():
    paragraph = BULLET.removeprefix("- ")
    assert review.adjacent_citation(draft(paragraph))
    for prefix in ("Heading | ", "See [link](https://example.org) ", "> ", "    "):
        assert review.adjacent_citation(draft(prefix + paragraph)) is None


def test_do_not_expand_review_or_transfer_between_papers():
    for answer in (
        BULLET.replace("15 mg", "5 mg"),
        BULLET.replace("0.90", "0.91"),
        BULLET.replace("[1]", "[2]"),
        BULLET.replace("[1]", "[1][2]"),
        BULLET.replace(". No", " [2]. No"),
        BULLET.replace(". No", ".\nNo"),
        "~~~\n" + BULLET + "\n~~~",
        BULLET + "\n" + BULLET,
        BULLET + "\n" + "Another statement [1].\n" * 7,
    ):
        assert review.adjacent_citation(draft(answer)) is None
    for field in ("publicationAlerts", "duplicate", "missingAcronym"):
        turn = draft()
        if field == "duplicate":
            turn.sources.append(turn.sources[0])
        elif field == "publicationAlerts":
            turn.sources[0][field] = [dict(kind="correction")]
        else:
            turn.plan["studyMap"] = {field: [1]}
        assert review.adjacent_citation(turn) is None


def test_selective_revision_cannot_discard_corroborated_or_disputed_evidence():
    data = dict(
        supported=[{"claim": "Preserve this [1]."}],
        unsupported=[{"claim": "Unverified."}],
        limit=7,
        missed=[],
        held=[],
        additionalDetails=[],
    )
    assert revision.candidate({"statements": []}, data) == "Preserve this [1]."
    for change in (
        {"missed": [{}]},
        {"contrary": [{}]},
        {"unsupported": [{"verdict": "conflict"}]},
        {"held": [2]},
        {"supported": []},
        {"unsupported": []},
    ):
        with pytest.raises(ValueError):
            revision.candidate({"statements": []}, data | change)


def test_score_requires_exact_arm_and_level():
    key = {"effect": "RR 0.90 (95% CI 0.77 to 1.10)", "dose": "15 mg"}
    assert matches(ESTIMATE, key)
    for wrong in ("5 mg", "15 mg/kg", ""):
        assert not matches(ESTIMATE.replace("15 mg", wrong), key)
    assert not matches(ESTIMATE.replace("95%", "96%"), key)


@pytest.mark.parametrize("control", ["placebo", "otherdrug"])
def test_do_not_exchange_named_comparators(control):
    passage = "Survival with 2 mg/kg versus control (HR 0.76, 95% CI 0.63 to 0.94)."
    assert statistical_checks(f"2 mg/kg vs {control}, HR 0.76 (95% CI 0.63 to 0.94)", [passage])


def test_year_validation_requires_drug_and_year_in_same_publication():
    statement = "Prior treatment (2018 sample trial), survival at 2019."
    source = draft().sources[0]
    assert (
        review.checkable_statement(statement, source)
        == "Prior treatment (sample trial), survival at 2019."
    )
    for change in ({"detail": "Journal · 2017"}, {"title": "A different trial"}, {"kind": "other"}):
        assert review.checkable_statement(statement, source | change) == statement


def test_follow_up_does_not_reuse_failed_citation():
    from solvio.agent import prior_answer

    turn = draft("Confirmed result [2]. Unsupported estimate [1].")
    turn.review = [dict(verdict="unclear", claim="Unsupported estimate [1].")]
    assert (
        prior_answer(turn, [])
        == "Confirmed result . Earlier statement withheld pending citation review."
    )
    assert "Unsupported estimate" in turn.answer


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("citation", "issues", "applied"),
    [("support", [], True), ("unclear", [], False), ("support", ["Missing evidence"], False)],
)
async def test_pruning_rechecks_citations_and_complete_conclusion(
    monkeypatch, citation, issues, applied
):
    from unittest.mock import AsyncMock

    locked = "Recurrence was lower [1]."
    original = locked + "\n\nAn unrelated claim [1]."
    turn = draft(original)
    turn.reviewer = {"reasoning": "default"}
    turn.reasoning = "default"
    turn.question = "What happened?"
    supported = dict(source=1, claim=locked, verdict="support", quote=GROUPS)
    disputed = dict(source=1, claim="An unrelated claim [1].", verdict="unclear", quote="")
    turn.review = [supported, disputed]
    turn.plan["conclusionAudit"] = {"issues": ["Unclear claim"]}
    data = dict(
        supported=[supported],
        unsupported=[disputed],
        limit=7,
        missed=[],
        held=[],
        additionalDetails=[],
    )
    monkeypatch.setattr(revision, "packet", lambda *_: data)
    monkeypatch.setattr(revision.orchestrator, "ask", AsyncMock(return_value={"statements": []}))
    monkeypatch.setattr(revision.ratio_comparison, "comparison", lambda *_: None)
    monkeypatch.setattr(revision.conclusion_check, "compare", lambda *a, **k: {"status": "agree"})
    check = AsyncMock(return_value=([supported | {"verdict": citation}], ""))
    audit = AsyncMock(
        return_value=dict(status="checked", missed=[], issues=issues, checks={"coverage": "ok"})
    )
    monkeypatch.setattr(review, "assess", check)
    monkeypatch.setattr(revision.conclusion_audit, "audit", audit)
    async for _ in revision.revise(turn, None, {"passages": []}, lambda _: None, ""):
        assert turn.answer == original
    assert check.await_args.kwargs["revision"]
    assert audit.await_count == int(citation == "support")
    assert turn.answer == (locked if applied else original)
    assert turn.plan["revision"]["status"] == ("applied" if applied else "withheld")


def test_numbered_trial_prefix_requires_a_registration_in_the_same_record():
    line = "- TRIAL-A 27, 15 mg vs placebo, RR 0.90 (95% CI 0.77 to 1.10) [1]."
    registration = "TRIAL-A 27 ClinicalTrials.gov number, NCT01234567."
    source = dict(kind=PUBMED, excerpt=GROUPS + " " + registration)

    def checks(text, record):
        return review.check_quantities(review.checkable_statement(text, record), [GROUPS])

    assert not checks(line, source)
    assert checks(line.replace("15 mg", "27 mg"), source)
    assert checks(line.replace("27,", "28,"), source)
    assert checks(line.replace("27,", "27 mg,"), source)
    assert checks(line.replace("TRIAL-A 27", "Week 27"), source | {"title": "Outcome (Week 27)"})
    assert checks(line, source | {"kind": "other"})
    for invalid in ("TRIAL-A 27", "OTHER-" + registration, registration[:-2]):
        assert checks(line, source | {"excerpt": GROUPS + " " + invalid})


def test_numbered_trial_in_parentheses_requires_exact_title_or_registry_label():
    source = dict(kind=PUBMED, title="A randomized study (DEMO-010)", excerpt=GROUPS)
    label = "- **Sample 15 mg (DEMO-010), outcome vs placebo:** RR 0.90 (95% CI 0.77 to 1.10) [1]."
    assert "010" not in review.checkable_statement(label, source)
    assert "15 mg" in review.checkable_statement(label, source)
    assert "011" in review.checkable_statement(label.replace("010", "011"), source)
    label = label.replace("DEMO-010", "Smith, DemoTrial 057")
    assert "057" in review.checkable_statement(label, source)
    source["excerpt"] += " DemoTrial 057 ClinicalTrials.gov number, NCT01234567."
    assert "057" not in review.checkable_statement(label, source)


def test_death_estimate_without_comma_keeps_confidence_level():
    reference = {"effect": "HR 0.70 (96% CI 0.61 to 0.84)"}
    claim = "Hazard ratio for death 0.70 (96% CI 0.61 to 0.84)"
    assert matches(claim, reference)
    assert not matches(claim.replace("96%", "95%"), reference)
    assert not matches(claim.replace("for death", "for death at week"), reference)
    assert statistical_checks(claim, [claim.replace("96%", "95%")])


@pytest.mark.parametrize("surname", ["Lee", "Smith-Jones"])
def test_cohort_author_year_requires_a_matching_publication(surname):
    source = dict(kind=PUBMED, authors=f"{surname} AB, Jones B", detail="Journal · 2021")
    claim = f"- {surname} 2021, 4000 steps compared with 2000 steps in 2017."
    result = review.checkable_statement(claim, source)
    assert "2021" not in result and "4000 steps compared with 2000 steps in 2017" in result
    for change in ({"detail": "Journal · 2017"}, {"authors": "Another AB"}):
        assert review.checkable_statement(claim, source | change) == claim
    for suffix in (" participants.", " steps per day.", " mg."):
        text = f"{surname} 2021" + suffix
        assert review.checkable_statement(text, source) == text


def test_grouped_counts_require_explicit_units_and_equal_values():
    passage = "Compared with 4000 steps, taking 12 000 steps was associated with lower mortality."
    assert not review.check_quantities("12,000 vs 4000 steps", [passage])
    assert review.check_quantities("12,001 vs 4000 steps", [passage])
    assert review.check_quantities("12,000 steps", ["12.000 steps"])
    assert review.check_quantities("12,000 steps", ["12, 000 steps"])
    assert review.check_quantities("12,000 days", ["12 000 days"])


def test_step_exposure_contrast_with_two_grouped_counts():
    assert not review.check_quantities("10,000 vs. 1,000 steps", ["10000 vs 1000 steps"])
    assert review.check_quantities("10,000 vs. 1,000 steps", ["10000 vs 11000 steps"])
    assert review.check_quantities("10,000 vs. 1,000 steps", ["10.000 vs 1000 steps"])


def test_paired_step_counts_must_keep_their_own_adjusted_estimates():
    passage = (
        "The optima were 8,500 (aHR: 0.45; 95% CI: 0.40-0.50) and "
        "7,100 steps/d (aHR: 0.55; 95% CI: 0.50-0.60), respectively."
    )
    claim = "8500 steps/d (aHR 0.45; 95% CI 0.40-0.50)"
    assert not review.check_quantities(claim, [passage])
    assert not statistical_checks(claim, [passage])
    assert statistical_checks(claim.replace("8500", "7100"), [passage])
    same_point = passage.replace("0.55", "0.45").replace("0.50-0.60", "0.30-0.60")
    assert statistical_checks(claim.replace("8500", "7100"), [same_point])
    assert statistical_checks(claim.replace("0.50", "0.60"), [passage])
    assert review.check_quantities(claim, [passage.replace(", respectively", "")])
    assert review.check_quantities(claim, [passage.replace("8,500", "8.500")])


@pytest.mark.asyncio
async def test_coverage_reserves_review_slot_for_a_detached_estimate(monkeypatch):
    from solvio import completeness

    turn = draft(BULLET + "\n" + "Another statement [1].\n" * 6)
    turn.question = "How long was the randomized trial?"
    turn.sources[0]["excerpt"] += " The median follow-up time was 18 months."

    async def nominate(prompt, data, *args, **kwargs):
        return dict.fromkeys(completeness.FIELDS, "covered") | {"follow_up": [1, 2]}

    monkeypatch.setattr(completeness.orchestrator, "ask", nominate)
    assert await completeness.audit(turn, None) == {
        "status": "checked",
        "missing": ["follow_up"],
        "added": [],
    }
    assert review.adjacent_citation(turn)
