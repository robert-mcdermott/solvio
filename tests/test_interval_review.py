import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from solvio import interval_review
from solvio.chat_figures import FIGURE, RegressionFigure, WelchCheck
from solvio.report_analysis import pooled_methods


def pooled():
    return dict(
        kind="regression",
        n=153,
        outcome="Temp",
        exposure="Ozone",
        intervals=[
            dict(
                label="Ozone",
                estimate=0.1757831466131968,
                lower=0.12795508229893296,
                upper=0.22361121092746064,
            ),
            dict(
                label="Wind",
                estimate=-0.3242063214838752,
                lower=-0.7288257793479933,
                upper=0.08041313638024294,
            ),
        ],
        pool=dict(
            draws=20,
            excluded=0,
            complete=116,
            terms=[
                dict(
                    missing=37,
                    outside=1,
                    reference=0.17614946474998353,
                    within=0.0004780810433289696,
                    between=0.00009833952440600296,
                    df=101.27241316430147,
                ),
                dict(
                    missing=0,
                    outside=0,
                    reference=-0.37828912076011595,
                    within=0.039298908101735884,
                    between=0.0024385122716110283,
                    df=135.2815195666784,
                ),
            ],
        ),
    )


def test_reject_invalid_pool():
    f = pooled()
    for key in ("within", "between", "df", "missing", "outside"):
        bad = pooled()
        bad["pool"]["terms"][0][key] = 1000
        with pytest.raises(ValidationError):
            RegressionFigure.model_validate(bad)
    good = RegressionFigure.model_validate(f)
    assert "Rubin" in pooled_methods(good)
    f["intervals"][1]["upper"] += 0.05
    with pytest.raises(ValidationError):
        RegressionFigure.model_validate(f)


def test_forest_checks_ratio_null_and_focus_without_showing_draft():
    raw = dict(
        kind="forest",
        outcome="Score",
        comparison="A vs B",
        measure="RR",
        units="",
        level="90",
        total=3,
        studies=[
            dict(study="A", size=20, values=[0.7, 0.6, 0.9]),
            dict(study="B", size=30, values=[1.2, 1, 1.4]),
        ],
    )
    turn = SimpleNamespace(
        mode="chat",
        plan={},
        question="Which studies exclude the null?",
        attachment={"figure": raw},
        sources=[],
    )
    f = interval_review.requested(turn)
    payload = interval_review.payload(turn.question, f)
    assert payload["estimates"][0]["null"] == 1 and "study" not in str(payload["estimates"])
    draft = json.dumps(dict(claims={"1": "below", "2": "above"}, comment="fabricated"))
    text = interval_review.publish(f, draft, 1)
    assert "For B, the direction remains uncertain" in text
    assert "90% CI" in text and "below 1" in text and "2 of 3" in text
    assert "fabricated" not in text and "inconsistent" in text
    raw["measure"] = "MD"
    f = interval_review.requested(turn)
    assert all(r.verdict() == "above" for r in interval_review.estimates(f))
    turn.sources = [{}]
    assert interval_review.requested(turn) is None


def test_family_correction_and_missing_bootstrap_bounds():
    figure = FIGURE.validate_python(
        dict(
            kind="exploration",
            method="groups",
            n=30,
            labels=["rate", "group"],
            levels=["A", "B", "C"],
            series=[[10, m, m - 1, m + 1, 1] for m in [5, 4, 3]],
            metrics=[
                [1, 0.060439100518698, 1.939560899481302, 0.038249614516114],
                [2, 1.0604391005187, 2.9395608994813, 0.0002945641553666],
                [1, 0.060439100518698, 1.939560899481302, 0.038249614516114],
            ],
        )
    )
    rows = list(interval_review.estimates(figure))
    assert interval_review.consistent_contrasts(figure)
    assert rows[0].adjusted == pytest.approx(0.076499229)
    for i in [1, 2, 3]:
        altered = figure.model_copy(deep=True)
        altered.metrics[0][i] *= 0.5
        assert not interval_review.consistent_contrasts(altered)
    assert [r.verdict() for r in rows] == ["uncertain", "above", "uncertain"]
    assert "Holm" in interval_review.publish(figure, "")
    bootstrap = FIGURE.validate_python(
        dict(
            kind="bootstrap",
            statistic="Mean paired change",
            measure="score",
            unit="points",
            engine="pyodide",
            seed=77,
            missing="common",
            included=33,
            excluded=0,
            estimate=0.1,
            interval95=None,
        )
    )
    assert "uncertain" in interval_review.publish(bootstrap, "{}")
    assert "descriptive" in interval_review.publish(
        bootstrap.model_copy(update={"statistic": "Mean"}), "{}"
    )


def test_welch_rejects_reversed_subtraction():
    groups = [SimpleNamespace(observed=10, statistics=SimpleNamespace(min=0, max=5))] * 2
    check = WelchCheck(means=(1, 3), sd=(1, 1), lower=-2.9395609, upper=-1.0604391)
    with pytest.raises(ValueError):
        check.check(groups)


def test_rounding_does_not_move_an_interval_bound_onto_the_null():
    assert interval_review.number(1.00000001, 1) == "1.00000001"
    assert interval_review.number(0.050000001, 0.05) == "0.050000001"


@pytest.mark.parametrize(
    ("t", "df", "expected"), [(1, 1, 0.5), (2.2360679775, 18, 0.0382496145161), (10, 10000, 0.0)]
)
def test_student_tail(t, df, expected):
    assert interval_review.two_sided(t, df) == pytest.approx(expected, abs=1e-7)
