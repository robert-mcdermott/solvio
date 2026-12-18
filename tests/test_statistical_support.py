import pytest

from solvio.review import validate_review
from solvio.statistical_support import statistical_checks


@pytest.mark.parametrize(
    "claim,quote",
    [
        ("p = 0.06", "The unadjusted P value was 0.06."),
        ("p ≤ 4e-08", "The p-value <= 4E-08."),
        ("The RR was 1.1", "The relative risk was 1.1."),
        ("β = −0.5", "The estimated beta was -0.5."),
        (
            "HR 0.65 (95% CI 0.45–0.94)",
            "Hazard ratio, 0.65 (95 percent confidence interval, 0.45 to 0.94).",
        ),
        ("Adjusted p = .02", "The BH-adjusted p-value was .02."),
        ("There were 1 or 2 observations.", "There were 1 or 2 observations."),
    ],
)
def test_supported_statistical_restatements(claim, quote):
    assert not statistical_checks(claim, [quote])


@pytest.mark.parametrize(
    "claim,quote",
    [
        ("The p-value was 0.05.", "P < 0.05"),
        ("BH-adjusted p = 0.03", "Bonferroni-adjusted p = 0.03"),
        ("P > 4e-8", "P < 4e-8"),
        ("HR 0.50 (95% CI 0.33–0.70)", "HR 0.50 (95% CI 0.33–0.75)"),
        ("The OR was 1.50.", "RR 1.50"),
        ("Beta was 0.40", "Beta was -0.40"),
    ],
)
def test_changed_statistical_context(claim, quote):
    assert statistical_checks(claim, [quote])


def test_interval_cannot_be_assembled_from_unrelated_passages():
    parts = [
        "The adjusted hazard ratio was 0.75.",
        "A different estimate had a 95% CI 0.60 to 0.90.",
    ]
    pair = {"source": 1, "claim": "HR 0.75 (95% CI 0.60 to 0.90)."}
    source = {"kind": "PubMed", "excerpt": " ".join(parts)}
    (row,) = validate_review(
        [pair], [source], "", selections=[dict(index=0, verdict="support", parts=parts)]
    )
    assert row["verdict"] == "unclear"
    assert row["passages"] == parts
    assert any("confidence interval" in check for check in row["quantityChecks"])


def test_leading_zero_in_p_values_does_not_hide_operator_or_measurement_mismatch():
    from solvio.review import check_quantities

    claim = "The 28-day rates were 32% versus 35% (*P*=0.31)."
    parts = ["The 28-day rates were 32% versus 35% (P = .31).", "No other endpoints."]
    assert not check_quantities(claim, parts)
    assert not statistical_checks(claim, parts)
    assert statistical_checks(claim.replace("*P*=", "*P*<"), parts)
    assert statistical_checks(claim.replace("0.31", "0.031"), parts)
    assert check_quantities(claim.replace("32%", "33%"), parts)


def test_journal_centred_decimals_match_with_interval_and_measure_intact():
    from solvio.review import check_quantities

    parts = ["Fracture risk overall (HR 0·94 [95% CI 0·84-1·06]), p=0·14."]
    claim = "HR 0.94, 95% CI 0.84–1.06, p=0.14"
    assert not check_quantities(claim, parts)
    assert not statistical_checks(claim, parts)
    assert check_quantities(claim.replace("1.06", "1.08"), parts)
    assert statistical_checks(claim.replace("HR", "RR"), parts)


def test_repeated_abbreviations_do_not_break_effect_or_interval_checks():
    original = ["Relative risk [RR], 0.97; 95% confidence interval [CI], 0.84-1.13."]
    claim = "RR 0.97, 95% CI 0.84–1.13"
    assert not statistical_checks(claim, original)
    assert statistical_checks(claim.replace("1.13", "1.09"), original)
    assert statistical_checks(claim.replace("RR", "HR"), original)


def test_interval_without_level_stays_bound_to_one_estimate_in_one_passage():
    claim = "HR 0.96 (CI 0.81–1.14)"
    quote = "Hazard ratio, 0.96; CI, 0.81 to 1.14."
    assert not statistical_checks(claim, [quote])
    assert not statistical_checks(claim, [quote.replace("CI", "95% CI")])
    assert statistical_checks(claim.replace("CI", "95% CI"), [quote])
    assert statistical_checks(claim, [quote.replace("1.14", "1.15")])
    assert statistical_checks(claim, ["HR 0.96", "CI 0.81–1.14"])
    assert statistical_checks(claim, ["HR 0.96", "RR 0.96 (CI 0.81–1.14)"])
