"""Known contrasts in controlled source passages. No scientific claims."""

import pytest

from solvio import estimate_evidence as evidence
from solvio import study_comparability as studies
from solvio.sources import PUBMED

TERMS = ["glucose", "score"]
QUESTION = (
    "How comparable are our findings to published studies on glucose and score? "
    "Our cohort included adults. We measured glucose in mg/dL. We measured score in points."
)
RESULT = "Glucose was associated with score (beta -3, 95% CI -5 to -1)."


def model(question=QUESTION, x="glucose", y="score"):
    fig = dict(
        kind="regression",
        exposure=x,
        outcome=y,
        n=100,
        intervals=[
            dict(label=label, estimate=2, lower=1, upper=3)
            for label in (
                "Adjusted",
                "Unadjusted",
                "Adjusted · HC3",
                "Omit age",
                "Omit BMI",
                "Omit highest Cook’s D",
            )
        ],
    )
    return dict(evidence.resolve(dict(figure=fig), 0, question=question), publicTerms=TERMS)


def paper(text, n=1):
    return dict(title="Prospective cohort", excerpt=text, key=f"PMID {n}", kind=PUBMED)


def classify(text, ref=None):
    rows = evidence.compare(ref or model(), TERMS, [paper(text)], [])
    assert len(rows) == 1
    return rows[0]


def test_unit_match_preserves_quote_and_controlled_comparison():
    v = classify(
        "We enrolled adults. Glucose was measured in mg/dL. After adjusting for BMI and age, glucose was associated with score (points) (beta -3, 95% CI -5 to -1)."
    )
    assert v["relation"] == evidence.OPPOSITE
    assert v["checks"]["gaps"] == ["exposure definition"]
    assert v["checks"]["quotes"] == ["We enrolled adults.", "Glucose was measured in mg/dL."]
    assert "score (points)" in v["passage"]
    assert "named adjustment variables match" in str(v["checks"])
    assert "Cook" not in str(model()["quantitative"]["studyProfile"])


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("We enrolled children. " + RESULT, "population"),
        ("We defined glucose as fasting plasma glucose. " + RESULT, "exposure definition"),
        ("Baseline " + RESULT.lower(), "exposure definition"),
        ("Change in " + RESULT.lower(), "exposure definition"),
        (
            "Glucose (mmol/L) was associated with score (beta -3, 95% CI -5 to -1).",
            "exposure units",
        ),
        ("We measured score in grams. " + RESULT, "outcome units"),
        (RESULT[:-1] + " per 10 mg/dL.", "increment"),
        ("After adjusting for age and sex, " + RESULT.lower(), "adjustment"),
        ("In a crude analysis, " + RESULT.lower(), "adjustment"),
        (
            RESULT[:-1] + " after adjusting for age, and this disappeared after adjusting for BMI.",
            "multiple models",
        ),
    ],
)
def test_known_differences_cannot_be_promoted_to_a_challenge(text, reason):
    v = classify(text)
    assert v["relation"] == evidence.DIFFERENT
    assert reason in str(v["checks"]["holds"])
    report = evidence.render(model(), [paper(text)], {}, [], str, str)
    assert "Challenges the direction" not in report
    assert "Held for comparability review" in report
    assert evidence.choose(model(), TERMS, [paper(text)], [], set())[2] is None


def test_adjustment_difference_drives_followup_without_leaking_variables():
    text = "After adjusting for age and sex, " + RESULT.lower()
    row = classify(text)
    assert "Local factors absent from this list · bmi" in row["checks"]["facts"]
    assert "Additional published factors · sex" in row["checks"]["facts"]
    assert evidence.choose(model(), TERMS, [paper(text)], [], set()) == (
        "confounding",
        "methods",
        None,
    )
    assert (
        evidence.choose(model(), TERMS, [paper(text)], [], {"confounding"})[0]
        == "sensitivity analysis"
    )


def test_context_is_not_transferred_across_studies_or_models():
    records = [
        paper(
            "We enrolled children. Glucose was measured in mmol/L. Models were adjusted for age and sex."
        ),
        paper(
            "Other studies included children. We enrolled 500 participants (62% women). We measured cholesterol in mmol/L. "
            + RESULT,
            2,
        ),
    ]
    report = evidence.render(model(), records, {}, [], str, str)
    assert "Challenges the direction provisionally** · 2" in report
    assert "mmol" not in report and "sex" not in report and "women" not in report
    assert "Unverified · population" in report and "adjustment variables" in report
    assert "Outcome units" not in report


def test_local_details_require_positive_declarations_and_unit_binding():
    ref = model("Look for evidence in children and adults. Was glucose measured in mg/dL?")
    p = ref["quantitative"]["studyProfile"]
    assert p["population"] == [] and p["units"] == [[], []]
    ref = model("", x="glucose (mg/dL)", y="score_points")
    assert ref["quantitative"]["studyProfile"]["units"] == [["mg/dl"], ["points"]]
    assert (
        classify("We measured glucose in mmol/L. " + RESULT, ref)["relation"] == evidence.DIFFERENT
    )
    assert classify("We measured glucose in mg/dL. " + RESULT, ref)["relation"] == evidence.OPPOSITE
    assert studies.unit_key("grams") == studies.unit_key("g")
    assert studies.unit_key("mg/dL") != studies.unit_key("mmol/L")


def test_old_report_stays_on_original_direction_rules():
    ref = model()
    del ref["quantitative"]["studyProfile"]
    report = evidence.render(ref, [paper("We enrolled children. " + RESULT)], {}, [], str, str)
    assert evidence.OPPOSITE in report and "Local comparison" not in report


def test_model_scope_and_conflicting_context_are_kept_separate():
    scope = "Methods: All models were adjusted for age and sex."
    v = classify(scope + " " + RESULT)
    assert "adjustment" in v["checks"]["holds"] and scope in v["checks"]["quotes"]
    crude = classify(scope + " In a crude analysis, " + RESULT.lower())
    assert not crude["checks"]["quotes"]
    assert "Additional published factors" not in str(crude)
    v = classify("We measured glucose in mg/dL. We measured glucose in mmol/L. " + RESULT)
    assert "ambiguous study context" in v["checks"]["holds"]
    assert v["relation"] == evidence.DIFFERENT


def test_direction_uses_ratio_null_and_keeps_confounding_uncertain():
    raw = dict(
        kind="regression",
        exposure="smoking",
        outcome="stroke",
        n=100,
        odds=dict(events=30, eventIndex=1),
        intervals=[
            dict(label=label, estimate=1.8, lower=1.3, upper=2.1)
            for label in ["smoking", "age", "sex (F vs M)"]
        ],
    )
    ref = dict(evidence.resolve(dict(figure=raw), 0), publicTerms=["smoking", "stroke"])
    text = "After adjusting for sex and age, smoking was associated with stroke (aOR 0.6, 95% CI 0.5 to 0.8)."
    report = evidence.render(ref, [paper(text)], {}, [], str, str)
    assert "interval lies below 1 and the saved interval lies above 1" in report
    assert "The named adjustment variables match" in report
    assert "cannot establish control of confounding" in report


def test_qualified_exposure_is_assessed_against_local_definition():
    ref = model(QUESTION + " We defined glucose as fasting glucose.")
    matched = classify("Fasting " + RESULT.lower(), ref)
    assert matched["relation"] == evidence.OPPOSITE
    assert "fasting glucose" in str(matched["checks"]["facts"])
    assert classify("Random " + RESULT.lower(), ref)["relation"] == evidence.DIFFERENT


def test_refit_specifications_come_from_opposing_estimates_only():
    from solvio.estimate_reconciliation import propose

    cohort = "We enrolled participants aged 22 to 55 years."
    result = "After adjusting for age and sex, " + RESULT.lower()
    row = paper(cohort + " " + result)
    [test] = propose(model(), [row], [])
    assert test["changes"] == {"adjust": ["age", "sex"], "age": {"low": 22, "high": 55}}
    assert test["context"] == [cohort] and test["passage"] == result
    assert test["source"] == 1 and test["pmid"] == "1"
    assert not propose(model(), [row], [{"excludedPmids": ["1"]}])
    assert not propose(model(), [dict(row, publicationAlerts=["correction"])], [])
    assert not propose(dict(model(), publicTerms=["different", "score"]), [row], [])
    for changed in [
        result.replace("-1", "1"),
        result.replace("-3", "3").replace("-5 to -1", "1 to 5"),
        result.replace("associated", "positively associated"),
        result.replace("score", "baseline score"),
        result.replace("glucose", "former glucose"),
        result.replace("glucose", "glucose versus placebo"),
    ]:
        assert not propose(model(), [paper(cohort + " " + changed)], [])


def test_no_unit_guess_or_threshold_from_other_study():
    from solvio.estimate_reconciliation import propose, scale

    assert scale(["mg/dl"], ["g/l"])["factor"] == 0.01
    assert scale(["mg/dl"], ["per 10 mg/dl"])["factor"] == 0.1
    assert scale(["grams"], ["kg"])["factor"] == 0.001
    for units in [[], ["mmol/l"], ["cm"], ["10 mg/dl"], ["mg/l", "mg/dl"]]:
        assert scale(["mg/dl"], units) is None
    definition = "Glucose was defined as glucose ≥ 99.5 mg/dL."
    [test] = propose(model(), [paper(definition + " " + RESULT)], [])
    assert test["changes"] == {"threshold": {"value": 99.5, "inclusive": True, "unit": "mg/dl"}}
    assert not propose(model(), [paper(definition), paper(RESULT, 2)], [])
    assert not propose(model(), [paper(definition.replace("mg/dL", "mmol/L") + " " + RESULT)], [])
    assert not propose(
        model(), [paper(definition.replace("Glucose", "Insulin") + " " + RESULT)], []
    )


def test_population_and_adjustment_refits_need_explicit_definitions():
    from solvio.estimate_reconciliation import propose

    [test] = propose(model(), [paper("Among female participants, " + RESULT.lower())], [])
    assert test["changes"] == {"sex": "female"}
    [test] = propose(model(), [paper("In the unadjusted model, " + RESULT.lower())], [])
    assert test["changes"] == {"adjust": []}
    for context in [
        "We enrolled participants (60% female).",
        "We excluded patients aged 10–40 years.",
        "We enrolled children.",
        "Models were adjusted for age and sex.",
        "We enrolled participants aged 10–40 years and aged 60–70 years.",
    ]:
        assert not propose(model(), [paper(context + " " + RESULT)], [])
