import pytest

from solvio import review
from solvio.conclusion_revision import missing_interval
from solvio.sources import PUBMED

ELIGIBLE = "Patients with MK-1 expression on at least 5% of tumor cells were randomly assigned to treatment or control."
RESULT = "Survival improved with 2 mg/kg versus control (HR 0.74, 96% CI 0.63 to 0.89)."
CLAIM = "Survival in patients with MK-1 expression on ≥5% of tumour cells, 2 mg/kg vs control, HR 0.74 (96% CI 0.63 to 0.89)"
REGISTRATION = "STUDY-A 55 ClinicalTrials.gov number, NCT01234567."


def evaluate(text, *passages, extra=""):
    source = dict(kind=PUBMED, key="PMID 12345678", excerpt=" ".join([*passages, extra]))
    (row,) = review.validate_review(
        [{"claim": text + " [1].", "source": 1}],
        [source],
        "",
        selections=[dict(index=0, verdict="support", parts=list(passages))],
    )
    return row


def test_methods_support_eligibility_but_result_must_support_full_interval():
    row = evaluate(CLAIM, ELIGIBLE, RESULT)
    assert row["verdict"] == "support"
    assert row["passages"] == [ELIGIBLE, RESULT]
    assert evaluate(CLAIM, RESULT, extra=ELIGIBLE)["verdict"] == "unclear"


@pytest.mark.parametrize(
    "change",
    [
        ("MK-1", "MK-2"),
        ("≥5%", "≤5%"),
        ("≥5%", ">5%"),
        ("≥5%", "≥6%"),
        ("tumour", "immune"),
        ("2 mg/kg", "2 mg"),
        ("control", "placebo"),
        ("96%", "95%"),
        ("patients", "a subgroup"),
        ("0.89", "0.87"),
    ],
)
def test_incompatible_eligibility_groups_and_estimates(change):
    assert evaluate(CLAIM.replace(*change), ELIGIBLE, RESULT)["verdict"] == "unclear"


@pytest.mark.parametrize(
    "context",
    [
        ELIGIBLE.replace("were randomly assigned", "were not randomly assigned"),
        ELIGIBLE.replace("were randomly assigned", "were excluded from assignment"),
        ELIGIBLE.replace("were randomly assigned", "responded"),
    ],
)
def test_do_not_borrow_subgroup_or_response_percentages(context):
    assert evaluate(CLAIM, context, RESULT)["verdict"] == "unclear"


def test_age_is_context_but_visits_remain_bound_to_result():
    method = "We enrolled patients aged at least 65 years."
    claim = "Patients aged ≥65 years, 2 mg/kg vs control, HR 0.74 (96% CI 0.63 to 0.89)"
    assert evaluate(claim, method, RESULT)["verdict"] == "support"
    assert (
        evaluate(claim + " at week 8", method, RESULT, "Symptoms were assessed at week 8.")[
            "verdict"
        ]
        == "unclear"
    )
    assert (
        evaluate(claim, method, RESULT.replace("Survival", "Subgroup survival"))["verdict"]
        == "unclear"
    )
    assert (
        evaluate(claim, method, RESULT.split(",")[0], "The 96% CI was 0.63 to 0.89.")["verdict"]
        == "unclear"
    )


def test_labels_need_record_evidence_and_cannot_supply_measurements():
    text = "Survival in STUDY-A 55 (PMID: 12345678, NCT01234567), 2 mg/kg vs control, HR 0.74 (96% CI 0.63 to 0.89)"
    assert evaluate(text, RESULT, extra=REGISTRATION)["verdict"] == "support"
    for value in ("55", "12345678", "01234567"):
        assert (
            evaluate(text.replace(value, "9" + value[1:]), RESULT, extra=REGISTRATION)["verdict"]
            == "unclear"
        )
    assert evaluate("There were 55 participants.", REGISTRATION, RESULT)["verdict"] == "unclear"


def test_recovery_needs_the_requested_arm_and_confidence_level_on_the_same_paper():
    passage = (
        "Hazard ratio for 10 mg vs placebo, 0.81, 96% CI 0.72 to 0.89; "
        "hazard ratio for 20 mg vs placebo, 0.79, 96% CI 0.70 to 0.87."
    )
    question = "Give the hazard ratio and CI for 10 mg vs placebo."
    row = dict(
        source=1,
        quote=passage,
        verdict="support",
        claim="10 mg vs placebo, HR 0.81 (96% CI 0.72 to 0.89)",
    )
    assert not missing_interval(question, [row], 1, passage)
    for change in (
        dict(source=2),
        dict(verdict="unclear"),
        dict(quote=RESULT),
        dict(claim="10 mg vs placebo, HR 0.81"),
        dict(claim=row["claim"].replace("96%", "95%")),
        dict(claim="20 mg vs placebo, HR 0.79 (96% CI 0.70 to 0.87)"),
        dict(claim=row["claim"].replace("10 mg", "20 mg")),
    ):
        assert missing_interval(question, [row | change], 1, passage)
    assert not missing_interval("What is the endpoint?", [], 1, passage)


def test_result_cannot_borrow_matching_number_from_different_measurement():
    method = ELIGIBLE.replace("to treatment", "to 2 mg/kg treatment")
    unrelated = "There were 2 deaths in the sample (HR 0.74, 96% CI 0.63 to 0.89)."
    assert evaluate(CLAIM, method, unrelated)["verdict"] == "unclear"


def test_enrollment_threshold_cannot_share_a_result_with_another_threshold():
    subgroup = "Among patients with MK-1 expression on at least 50% of tumor cells, " + RESULT
    assert evaluate(CLAIM, ELIGIBLE, subgroup)["verdict"] == "unclear"
    other = ELIGIBLE.replace("5%", "20%")
    assert evaluate(CLAIM, ELIGIBLE, other, RESULT)["verdict"] == "unclear"


def test_first_author_year_is_separate_from_an_outcome_number():
    source = dict(kind=PUBMED, authors="Doe AJ, Smith B", detail="Journal · 2021")
    label = "Mortality (Doe 2021, study A), measured in 2021."
    assert (
        review.checkable_statement(label, source) == "Mortality (Doe, study A), measured in 2021."
    )
    for changed in (label.replace("Doe", "Smith"), label.replace("2021", "2020")):
        assert review.checkable_statement(changed, source) == changed


@pytest.mark.parametrize("dose", ["2 mg per kilogram", "2 mg per kg", "2 mg / kg"])
def test_weight_based_doses_are_not_fixed_doses(dose):
    result = RESULT.replace("2 mg/kg", dose)
    assert evaluate(CLAIM, ELIGIBLE, result)["verdict"] == "support"
    assert evaluate(CLAIM.replace("2 mg/kg", "2 mg"), ELIGIBLE, result)["verdict"] == "unclear"
