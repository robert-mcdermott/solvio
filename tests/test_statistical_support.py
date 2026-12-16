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
