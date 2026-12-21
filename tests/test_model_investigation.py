"""Only aggregate, internally consistent model comparisons can be attached to chat."""

import pytest
from pydantic import ValidationError

from solvio.access import Attachment


def result():
    effect = dict(estimate=2, lower=1, upper=3)
    labels = ["Adjusted", "Unadjusted", "All pairs · n=60", "Omit highest Cook’s D"]
    return dict(
        name="analysis.txt",
        text="Multivariable investigation",
        chart=dict(
            title="Multivariable investigation",
            axis="Primary odds ratio",
            synthetic=False,
            rows=[dict(label=label, value=2) for label in labels],
        ),
        run=dict(
            version="solvio.chat-run.v1",
            input="a" * 64,
            output="b" * 64,
            settings=dict(
                kind="regression",
                plan=dict(investigation=True, outcome="c1", exposure="c2", adjust=["c3"], event=1),
            ),
        ),
        figure=dict(
            kind="regression",
            n=50,
            outcome="event",
            exposure="arm",
            odds=dict(events=19, eventIndex=1),
            intervals=[dict(label=label, **effect) for label in labels],
            comparison=dict(
                available=60,
                deltaAic=[0, 4],
                candidates=[dict(name="age", exposureR=0.2, outcomeR=-0.1, omitted=effect)],
            ),
        ),
    )


def test_focus_keeps_primary_contrast_and_sample():
    saved = Attachment.model_validate(result())
    assert [saved.figure.sample_size(i) for i in range(4)] == [50, 50, 60, 49]
    assert "arm for event · n=60 · odds ratio 2" in saved.figure.select(2)[1]
    assert "n=49" in saved.figure.select(3)[1]
    Attachment.model_validate({**result(), "run": None})


@pytest.mark.parametrize(
    "fault",
    [
        "sample",
        "count",
        "wrong-plan",
        "hidden-data",
        "negative",
        "delta",
        "reference",
        "correlation",
        "omitted",
        "event",
        "empty",
        "job",
        "missing",
    ],
)
def test_reject_inconsistent_comparison(fault):
    obj = result()
    plan = obj["run"]["settings"]["plan"]
    f = obj["figure"]
    c = f["comparison"]
    a = c["candidates"][0]
    if fault == "sample":
        c["available"] = 61
    elif fault == "count":
        plan["adjust"].append("c4")
    elif fault == "wrong-plan":
        del plan["investigation"]
    elif fault == "hidden-data":
        a["residuals"] = [1, 2, 3]
    elif fault == "negative":
        f["intervals"][0]["lower"] = 0
    elif fault == "delta":
        c["deltaAic"].append(2)
    elif fault == "reference":
        c["deltaAic"][0] = 1
    elif fault == "correlation":
        a["outcomeR"] = 1.1
    elif fault == "omitted":
        a["omitted"]["estimate"] = 1.5
    elif fault == "event":
        f["odds"]["events"] = 49
    elif fault == "empty":
        plan["adjust"] = []
    elif fault == "job":
        f["pythonJob"] = "c" * 32
    elif fault == "missing":
        del f["comparison"]
    with pytest.raises(ValidationError):
        Attachment.model_validate(obj)


def pattern_result():
    obj = result()
    obj["run"]["settings"]["plan"]["patterns"] = "both"
    test = dict(estimate=0.6, lower=0.1, upper=1.1, p=0.02, holm=0.04)
    obj["figure"]["comparison"]["checks"] = [
        dict(target=0, reason="binary"),
        dict(
            target=1,
            test=test,
            deletion=test.copy(),
            points=[
                dict(at=0, level="A", count=24, estimate=0.1, lower=-0.1, upper=0.3),
                dict(at=1, level="B", count=26, estimate=0.7, lower=0.4, upper=1),
            ],
        ),
    ]
    return obj


def test_exploratory_checks_refine_endpoint_reading():
    from solvio.report_analysis import endpoint_reading

    obj = pattern_result()
    assert "1 retained direction" in endpoint_reading(Attachment.model_validate(obj))
    del obj["figure"]["comparison"]["checks"][1]["deletion"]
    assert "0 retained direction" in endpoint_reading(Attachment.model_validate(obj))


@pytest.mark.parametrize(
    "fault",
    [
        "plan",
        "omitted",
        "target",
        "holm",
        "sensitivity",
        "counts",
        "anchor",
        "effect",
        "raw",
        "small",
    ],
)
def test_pattern_integrity(fault):
    obj = pattern_result()
    checks = obj["figure"]["comparison"]["checks"]
    row = checks[1]
    if fault == "plan":
        del obj["run"]["settings"]["plan"]["patterns"]
    elif fault == "omitted":
        checks.pop(0)
    elif fault == "target":
        row["target"] = 0
    elif fault == "holm":
        row["test"]["holm"] = 0.02
    elif fault == "sensitivity":
        row["deletion"]["p"] = 0.2
    elif fault == "counts":
        row["points"][1]["count"] = 27
    elif fault == "anchor":
        del row["points"][1]["level"]
    elif fault == "effect":
        row["points"][0]["estimate"] = 0.2
    elif fault == "raw":
        row["responses"] = [0, 1]
    elif fault == "small":
        obj["figure"]["odds"]["events"] = 12
    with pytest.raises(ValidationError):
        Attachment.model_validate(obj)


def refined_result():
    obj = pattern_result()
    obj["run"]["settings"]["plan"]["refine"] = True
    c = obj["figure"]["comparison"]
    c["refinement"] = dict(
        terms=[dict(target=1, **c["checks"][1]["test"])],
        validation=dict(folds=[dict(n=10, base=0.2, joint=0.15, omitted=[0.2]) for _ in range(5)]),
    )
    return obj


def test_joint_report_revises_when_held_out_error_increases():
    from solvio.report_analysis import calculations, endpoint_reading

    obj = refined_result()
    saved = Attachment.model_validate(obj)
    assert "Candidate for external validation" in endpoint_reading(saved)
    assert "Joint fit" in " ".join(calculations(saved))
    obj["figure"]["comparison"]["refinement"]["validation"]["folds"][1]["joint"] = 0.9
    assert "No consistent advantage" in endpoint_reading(Attachment.model_validate(obj))


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "settings",
        "duplicate",
        "correction",
        "size",
        "range",
        "loss",
        "partial",
        "raw",
        "reference",
    ],
)
def test_refined_model_integrity(fault):
    obj = refined_result()
    comparison = obj["figure"]["comparison"]
    result = comparison["refinement"]
    folds = result["validation"]["folds"]
    if fault == "missing":
        del comparison["refinement"]
    elif fault == "settings":
        del obj["run"]["settings"]["plan"]["refine"]
    elif fault == "duplicate":
        result["terms"] *= 2
    elif fault == "correction":
        result["terms"][0]["holm"] = 0.02
    elif fault == "size":
        folds[1]["n"] = 9
    elif fault == "range":
        folds[2]["joint"] = 1.1
    elif fault == "loss":
        folds[0]["base"] = -1
    elif fault == "partial":
        folds.pop()
    elif fault == "raw":
        folds[0]["predictions"] = [0.1] * 10
    elif fault == "reference":
        folds[1]["omitted"] = [0.3]
    with pytest.raises(ValidationError):
        Attachment.model_validate(obj)


def external_result():
    item = result()
    item["run"]["settings"]["plan"]["external"] = "c" * 64
    item["figure"]["external"] = dict(
        trainingTotal=61,
        n=20,
        total=22,
        idsChecked=True,
        trainMean=0.38,
        observed=0.5,
        predicted=0.4,
        shifts=[
            dict(name="arm", level="B", train=0.5, test=0.6, shift=0.2, beyond=0),
            dict(name="age", train=51, test=65, shift=1.2, beyond=10),
        ],
        outside=10,
        constant=0.2644,
        additive=0.2,
        score=0.2,
        omitted=[],
        gain=0.0644,
        margin=0.04,
        ranges=dict(inside=0.1, outside=0.3),
    )
    return item


def test_external_validation_report():
    from solvio.report_analysis import calculations, endpoint_reading

    item = Attachment.model_validate(external_result())
    assert "External Brier score" in calculations(item)[0]
    assert "Training cohort" in endpoint_reading(item)


@pytest.mark.parametrize(
    "change",
    [
        {"n": 19},
        {"predicted": 2},
        {"score": 0.3},
        {"outside": 7},
        {"omitted": [0.1]},
        {"gain": -0.1},
        {"ranges": dict(inside=0.1, outside=0.7)},
        {"trainMean": 0.5},
        {"predictions": [0.4, 0.3]},
        {"observed": 0.51},
        {"constant": 0.2},
    ],
)
def test_reject_invalid_external_results(change):
    item = external_result()
    item["figure"]["external"].update(change)
    with pytest.raises(ValidationError):
        Attachment.model_validate(item)


@pytest.mark.parametrize("digest", [None, "a" * 64, "invalid"])
def test_external_file_required(digest):
    item = external_result()
    item["run"]["settings"]["plan"]["external"] = digest
    with pytest.raises(ValidationError):
        Attachment.model_validate(item)


def transport_result():
    from copy import deepcopy

    item = external_result()
    item["run"]["settings"]["plan"]["transport"] = "d" * 64
    item["figure"]["transport"] = dict(
        correction=dict(method="offset", slope=1, intercept=0.2),
        test=deepcopy(item["figure"]["external"]),
        idsChecked=True,
        score=0.18,
        predicted=0.45,
        gain=0.02,
        margin=0.04,
        ranges=dict(inside=0.09, outside=0.27),
    )
    return item


def test_transport_report():
    from solvio.report_analysis import calculations, endpoint_reading

    item = Attachment.model_validate(transport_result())
    assert "Third-cohort Brier score" in calculations(item)[0]
    assert "Inconclusive change" in endpoint_reading(item)


@pytest.mark.parametrize(
    "change",
    [
        {"gain": -0.02},
        {"predicted": 2},
        {"score": 0.2},
        {"ranges": None},
        {"test": {}},
        {"correction": dict(method="scaled", slope=2, intercept=0.2)},
        {"correction": dict(method="offset", slope=1.2, intercept=0.1)},
        {"predictions": [0.4, 0.3]},
    ],
)
def test_reject_inconsistent_transport(change):
    item = transport_result()
    item["figure"]["transport"].update(change)
    with pytest.raises(ValidationError):
        Attachment.model_validate(item)


@pytest.mark.parametrize("digest", [None, "a" * 64, "c" * 64, "invalid"])
def test_distinct_transport_inputs(digest):
    item = transport_result()
    item["run"]["settings"]["plan"]["transport"] = digest
    with pytest.raises(ValidationError):
        Attachment.model_validate(item)


def site_result():
    item = external_result()
    item["run"]["settings"]["plan"]["site"] = "c4"
    item["figure"]["external"].update(n=40, total=44, outside=20)
    item["figure"]["external"]["shifts"][1]["beyond"] = 20
    item["figure"]["sites"] = dict(
        column="c4",
        groups=[
            dict(
                n=20,
                total=22,
                stats=dict(
                    score=score,
                    constant=0.2644,
                    predicted=0.4,
                    observed=0.5,
                    outside=outside,
                    se=0.02,
                    gap=gap,
                    margin=3 * (2 * 0.02**2) ** 0.5,
                ),
            )
            for score, outside, gap in [(0.1, 0, -0.2), (0.3, 20, 0.2)]
        ],
    )
    return item


def test_site_report():
    from solvio.report_analysis import calculations

    text = calculations(Attachment.model_validate(site_result()))[0]
    assert "Site 2 (20/22) 0.3 vs site baseline 0.2644" in text
    assert "MSE gap 0.2" in text


@pytest.mark.parametrize(
    "change",
    [
        {"column": "c3"},
        {"gap": 0.1},
        {"margin": 0},
        {"predicted": 1.5},
        {"outside": 1},
        {"score": 0.11},
        {"observed": 0.4},
        {"constant": 0.26},
        {"n": 19},
        {"total": 21},
        {"name": "private site"},
        {"predictions": [0.4]},
    ],
)
def test_reject_inconsistent_site_results(change):
    item = site_result()
    sites = item["figure"]["sites"]
    group = sites["groups"][0]
    target = (
        sites if "column" in change else group if {"n", "total"} & change.keys() else group["stats"]
    )
    target.update(change)
    with pytest.raises(ValidationError):
        Attachment.model_validate(item)


def correction_sites():
    item = transport_result()
    item["run"]["settings"]["plan"]["site"] = "c4"
    f = item["figure"]
    f["sites"] = site_result()["figure"]["sites"]
    f["transport"]["test"] = site_result()["figure"]["external"]
    f["transport"]["margin"] = 1.96 * (2 * 19 * 20 * 0.01**2 / (40 * 39)) ** 0.5
    for g in f["sites"]["groups"]:
        a = g["stats"]
        a["correction"] = dict(score=a["score"] - 0.02, predicted=0.45, se=0.01)
    return item


def test_site_correction_report():
    from solvio.report_analysis import calculations

    text = calculations(Attachment.model_validate(correction_sites()))[0]
    assert "Site 2 (20/22) 0.3 to 0.28" in text
    assert "20 calibration rows" in text
    assert "squared bias" in text


@pytest.mark.parametrize(
    "key,value", [("predicted", 0.52), ("score", 0.04), ("se", 0.02), ("rows", [0.2])]
)
def test_reject_mismatched_site_updates(key, value):
    item = correction_sites()
    item["figure"]["sites"]["groups"][0]["stats"]["correction"][key] = value
    with pytest.raises(ValidationError):
        Attachment.model_validate(item)


def test_site_correction_needs_every_eligible_site():
    item = correction_sites()
    del item["figure"]["sites"]["groups"][0]["stats"]["correction"]
    with pytest.raises(ValidationError):
        Attachment.model_validate(item)


def strategy_result():
    item = transport_result()
    item["run"]["settings"]["plan"]["strategies"] = True
    item["figure"]["transport"]["strategies"] = dict(
        predictor=1,
        candidates=[dict(model="primary", score=0.17), dict(model="interaction", score=0.18)],
        unavailable=[],
        alternative=dict(model="primary", score=0.25, gain=-0.05, margin=0.03),
        missing=dict(n=2),
    )
    return item


def test_report_generalization():
    from solvio.report_analysis import external_reading

    item = Attachment.model_validate(strategy_result())
    assert "primary alternative" in external_reading(item.figure)
    assert "missing predictors · 2" in external_reading(item.figure)


@pytest.mark.parametrize(
    "change",
    [
        {"alternative": dict(model="interaction", score=0.25, gain=-0.05, margin=0.03)},
        {"alternative": dict(model="primary", score=0.25, gain=0.05, margin=0.03)},
        {"predictor": 0},
        {"missing": {"n": 3}},
        {"unavailable": ["primary"]},
        {"alternative": None},
        {
            "missing": {
                "n": 1,
                "scores": {"mean": 0.2, "median": 0.2, "constant": 0.4, "gain": 0, "margin": 0},
            }
        },
    ],
)
def test_reject_inconsistent_strategies(change):
    item = strategy_result()
    item["figure"]["transport"]["strategies"].update(change)
    with pytest.raises(ValidationError):
        Attachment.model_validate(item)


def predictive_result():
    item = strategy_result()
    item["run"]["settings"]["plan"]["predictive"] = True
    transport = item["figure"]["transport"]
    transport["test"]["total"] = 40
    transport["strategies"].update(
        ridge=dict(
            penalty=0.1,
            calibration=[0.2, 0.18, 0.16, 0.17, 0.18],
            score=0.19,
            gain=0.01,
            margin=0.02,
        ),
        missing=dict(
            n=20,
            scores=dict(
                mean=0.22,
                median=0.2,
                constant=0.17,
                gain=0.02,
                margin=0.01,
                multiple=dict(draws=20, score=0.23, gain=-0.01, margin=0.03),
            ),
        ),
    )
    return item


@pytest.mark.parametrize("fault", ["grid", "wrong", "score", "extra", "gain", "draws", "plan"])
def test_reject_invalid_prediction_checks(fault):
    obj = predictive_result()
    s = obj["figure"]["transport"]["strategies"]
    if fault == "grid":
        s["ridge"]["calibration"].pop()
    elif fault == "wrong":
        s["ridge"]["penalty"] = 0.01
    elif fault == "score":
        s["ridge"]["calibration"][0] = 1.1
    elif fault == "extra":
        s["ridge"]["predictions"] = [0.1, 0.2]
    elif fault == "gain":
        s["missing"]["scores"]["multiple"]["gain"] = 0.1
    elif fault == "draws":
        s["missing"]["scores"]["multiple"]["draws"] = 1
    else:
        del obj["run"]["settings"]["plan"]["predictive"]
    with pytest.raises(ValidationError):
        Attachment.model_validate(obj)


def test_prediction_check_only_renders_verified_comparisons():
    import json

    from solvio import prediction_review
    from solvio.report_analysis import external_reading

    f = Attachment.model_validate(predictive_result()).figure
    assert "Multiple imputation averaged 20" in external_reading(f)
    assert "Ridge" in external_reading(f)
    claims = dict(
        recalibration="uncertain",
        alternative="higher",
        ridge="uncertain",
        median="lower",
        multiple="uncertain",
    )
    raw = json.dumps(dict(first="ridge", claims=claims, comment="private invented conclusion"))
    text = prediction_review.publish(f, raw)
    assert text.startswith("**Ridge (λ 0.1)** showed no clear error difference")
    assert "private invented" not in text and "directions checked" in text
    assert "none scored lower" in text
    assert "Multiple imputation (20 draws) vs mean fill" in text
    assert "inconsistent" in prediction_review.publish(f, "truncated")


def test_agent_never_streams_an_unchecked_comparison(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from solvio import agent, prediction_review

    turn = SimpleNamespace(
        plan={}, mode="chat", sources=[], attachment=None, answer="", question="Did ridge help?"
    )
    prior = SimpleNamespace(attachment=predictive_result())

    async def draft(turn, route, system, payload):
        assert "test" not in payload and len(payload["comparisons"]) == 5
        return '{"claims":{"ridge":"lower"},"first":"ridge","summary":"invented result"}'

    monkeypatch.setattr(agent, "cohort_call", draft)

    async def stream():
        return [x.answer async for x in agent.synthesize(turn, [prior], None)]

    progress, answer = asyncio.run(stream())
    assert progress == ""
    assert "inconsistent" in answer and "invented result" not in answer
    assert (
        "Ridge (λ 0.1) vs original | 20 | 0.19 vs 0.2 | 0.01 (-0.01 to 0.03) | uncertain" in answer
    )
    turn.question = "What is ridge regression?"
    assert prediction_review.requested(turn, [prior]) is None
    turn.question = "Interpret the results"
    turn.attachment = {"text": "unrelated file"}
    assert prediction_review.requested(turn, [prior]) is None


def test_selection_checked_before_reporting():
    from solvio import prediction_review

    item = predictive_result()
    item["run"]["settings"]["plan"]["selectFill"] = True
    item["figure"]["external"]["total"] = 40
    selected = dict(
        n=20,
        constant=0.23,
        methods=[
            dict(method="mean", score=0.22),
            dict(method="median", score=0.21),
            dict(method="multiple", score=0.18),
        ],
        selected="multiple",
        test=dict(score=0.23, gain=-0.06, margin=0.02),
    )
    item["figure"]["transport"]["strategies"]["selection"] = selected
    f = Attachment.model_validate(item).figure
    text = prediction_review.publish(f, "{}", "Which missing-data strategy was selected?")
    assert "higher error than constant training mean" in text
    for target, key, bad in [
        (selected, "n", 21),
        (selected, "selected", "median"),
        (selected["test"], "score", 0.2),
        (selected["test"], "gain", 0.06),
    ]:
        old = target[key]
        target[key] = bad
        with pytest.raises(ValidationError):
            Attachment.model_validate(item)
        target[key] = old
