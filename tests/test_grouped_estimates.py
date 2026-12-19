import json
from types import SimpleNamespace

import pytest

from benchmarks import grouped_review
from solvio import claim_audit, review
from solvio.sources import PUBMED
from solvio.statistical_support import statistical_checks

QUARTILES = (
    "The quartile hazard ratios for mortality were 1.00 (reference), "
    "0.85 (95% CI, 0.74-0.93), 0.81 (95% CI, 0.71-0.89), "
    "and 0.68 (95% CI, 0.61-0.78), respectively."
)
INTAKE = (
    "Using non-drinkers as the reference group, HRs for drinking less than 1, 1, "
    "and 2 to 3 servings per day were 0.98 (95% CI, 0.90-1.05), "
    "0.92 (95% CI, 0.87-0.97), and 0.92 (95% CI, 0.88-0.98), respectively."
)


@pytest.mark.parametrize("group", ["Q2 vs Q1", "second versus lowest quartile", "second quartile"])
def test_complete_quartile_order(group):
    claim = f"{group}, HR 0.85 (95% CI 0.74 to 0.93)."
    assert not statistical_checks(claim, [QUARTILES])
    assert statistical_checks(claim, [QUARTILES.replace("95%", "90%", 1)])
    assert statistical_checks(claim, [QUARTILES.replace("reference", "highest")])
    assert statistical_checks(claim, [QUARTILES.replace(", respectively", "")])
    assert statistical_checks(claim, [QUARTILES.replace("0.81 (95% CI, 0.71-0.89), ", "")])


def test_ordinal_measure_in_prose_checks_direction_and_bounds():
    claim = "The adjusted HR for the second versus lowest quartile was 0.85 (95% CI, 0.74-0.93)."
    assert not statistical_checks(claim, [QUARTILES])
    assert statistical_checks(claim.replace("second", "third"), [QUARTILES])
    assert statistical_checks(claim.replace("0.74", "0.71"), [QUARTILES])
    assert statistical_checks(
        claim.replace("second versus lowest", "first versus second"), [QUARTILES]
    )


def test_quarter_levels_must_be_printed_and_ordered():
    text = (
        "Hazards ratios were 1.00 (referent) in the first quarter, "
        "0.71 (95% confidence interval 0.60 to 0.84) in the second quarter, "
        "0.64 (0.52 to 0.73) in the third quarter, and 0.52 (0.45 to 0.61) in the fourth quarter."
    )
    claim = "Second vs. first (least active) quarter, HR 0.71 (95% CI 0.60 to 0.84)."
    assert not statistical_checks(claim, [text])
    assert statistical_checks(claim, [text.replace("third quarter", "fourth quarter")])
    assert statistical_checks("Third quarter HR 0.64 (95% CI 0.52 to 0.73).", [text])


def test_repeated_points_keep_their_exposure_category_and_interval():
    claim = "For 1 serving/day vs none, HR 0.92 (95% CI 0.87 to 0.97)."
    assert not statistical_checks(claim, [INTAKE])
    assert statistical_checks(claim.replace("1 serving", "less than 1 serving"), [INTAKE])
    assert statistical_checks(claim.replace("1 serving", "2–3 servings"), [INTAKE])
    assert statistical_checks(claim.replace("1 serving", "1 cup"), [INTAKE])
    assert statistical_checks(claim, [INTAKE.replace("less than 1, ", "")])
    assert statistical_checks(claim, [INTAKE.replace(", respectively", "")])
    assert statistical_checks(claim, [INTAKE.replace("less than 1", "1")])
    assert statistical_checks(claim, [INTAKE, INTAKE.replace("0.87", "0.86")])
    assert statistical_checks(claim, [INTAKE.replace("0.97", "0.80")])


def test_shared_passage_does_not_establish_range_attribution():
    text = (
        "At 1 to 2 times the minimum (HR, 0.82 [95% CI, 0.70-0.91]) "
        "and at 2 to 3 times the minimum (HR, 0.71 [95% CI, 0.61-0.83])."
    )
    claim = "At 1–2 times the recommended minimum HR 0.82 (95% CI 0.70 to 0.91)."
    assert not statistical_checks(claim, [text])
    assert statistical_checks(claim.replace("1–2", "2–3"), [text])


@pytest.mark.parametrize(
    "claim,wrong",
    [
        ("FIT sensitivity was 85%.", False),
        ("DNA testing sensitivity was 85%.", True),
        ("FIT specificity was 85%.", True),
        ("DNA testing sensitivity was 91%.", False),
    ],
)
def test_metric_and_test_in_same_result(claim, wrong):
    text = "Sensitivity was 91% with DNA testing and 85% with FIT."
    assert bool(statistical_checks(claim, [text])) == wrong


def test_wrong_study_is_flagged_even_if_publication_year_is_in_the_excerpt():
    record = dict(kind=PUBMED, detail="Journal · 2019", authors="Smith AB, Li C")
    for label in ("Smith 2022", "Jones 2019"):
        assert review.measurement_claim(label + ", sensitivity was 85%.", record)[1]
    assert not review.measurement_claim("Smith 2019, sensitivity was 85%.", record)[1]


@pytest.mark.asyncio
async def test_invalid_selection_cannot_erase_or_borrow_another_papers_support(monkeypatch):
    turn = SimpleNamespace(
        answer="Sensitivity was 85% [1]. Specificity was 90% [2].",
        sources=[
            dict(kind=PUBMED, excerpt="Sensitivity was 85% in adults."),
            dict(kind=PUBMED, excerpt="Specificity was 90% in adults."),
        ],
        plan=dict(multiStep=True, claimVersion=3, orchestrated=True),
    )

    async def propose(*args, **kwargs):
        return '{"0":{"support":[1]},"1":{"support":[1]}}'

    monkeypatch.setattr(review, "review_text", propose)
    checks, warning = await review.assess_citations(turn, None)
    assert [c["verdict"] for c in checks] == ["support", "unclear"]
    assert "invalid" in warning and checks[1]["quote"] == ""


def test_paired_controls_are_scored_against_their_original_claim_only():
    rows = [[1, True, "Mortality was lower."], [2, False, "Mortality was higher."]]
    checks = [
        dict(pair, verdict="support")
        for pair in claim_audit.pairs(grouped_review.control_answer(rows))
    ]
    result = grouped_review.score(rows, checks)
    assert result["supportedCorrect"] == result["falseSupport"] == 1
    with pytest.raises(ValueError):
        grouped_review.score(rows, list(reversed(checks)))
    cases = json.loads(grouped_review.QUESTIONS.read_bytes())
    probes = json.loads(grouped_review.CONTROLS.read_bytes())
    for case in cases:
        rows = probes[case["id"]]
        assert len(rows) <= claim_audit.LIMIT
        assert {valid for _, valid, _ in rows} == {True, False}
        assert all(1 <= n <= len(case["pmids"]) for n, _, _ in rows)


@pytest.mark.parametrize(
    "question,expected",
    [
        ("Compare sensitivity for two screening tests.", True),
        ("What is assay specificity at this cutoff?", True),
        ("How accurate is this assay?", True),
        ("Was the sensitivity analysis robust to missing screening tests?", False),
        ("What was the drug sensitivity in this cohort?", False),
    ],
)
def test_diagnostic_questions_activate_the_same_guidance_for_screening_and_answers(
    question, expected
):
    from solvio import abstract_batches

    assert abstract_batches.diagnostic_question(question) == expected
    assert (abstract_batches.ACCURACY in abstract_batches.prompt_for(question)) == expected


def test_ambiguous_review_indices_still_fail_closed():
    records = review.numbered_sources(
        {1: dict(kind=PUBMED, excerpt="Sensitivity was 85% in adults.")}
    )
    checks = [dict(index=0, source=1), dict(index=1, source=1)]
    for raw in (
        '{"0":null}',
        '{"0":null,"1":null,"1":{"support":[1]}}',
        '{"0":null,"1":{"support":[2]}}',
    ):
        with pytest.raises(ValueError):
            review.resolve_passages(raw, checks, records, invalid=[])


def test_ordered_test_measures_are_not_bound_to_nearest_word():
    passage = "Sensitivity and specificity were 76% and 89%, respectively."
    assert not statistical_checks("Sensitivity was 76%.", [passage])
    assert statistical_checks("Specificity was 76%.", [passage])
    assert not statistical_checks("Specificity was 89%.", [passage])


def test_daily_categories_require_a_consistent_reference():
    claim = "1 serving/day versus none, HR 0.92 (95% CI 0.87 to 0.97)"
    assert statistical_checks(claim.replace("none", "two servings"), [INTAKE])
    assert statistical_checks(claim, [INTAKE.replace("non-drinkers", "heavy drinkers")])
    assert statistical_checks(claim, [INTAKE, INTAKE.replace("0.98 (95%", "0.99 (95%")])
