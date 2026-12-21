from math import erfc, exp, log, sqrt
from types import SimpleNamespace

import pytest

from solvio import outcome_review
from solvio.chat_figures import FIGURE, chi_probability
from solvio.longitudinal import VisitGrid


def review(raw, question="Interpret these results", **plan):
    turn = SimpleNamespace(
        mode="chat",
        plan=plan,
        sources=[],
        question=question,
        attachment=None,
        _statistic_figure=raw,
    )
    return outcome_review.answer(turn)


def curve():
    width = 1.959963984540054 * sqrt(0.5) / log(2)
    step = dict(
        time=1,
        risk=2,
        events=1,
        censored=0,
        survival=0.5,
        lower=0.5 ** exp(width),
        upper=0.5 ** exp(-width),
    )
    return dict(
        name="A",
        n=2,
        events=1,
        median=1,
        steps=[step, dict(step, time=3, risk=1, events=0, censored=1)],
    )


def km():
    return dict(
        kind="survival", unit="days", origin="Entry", endpoint="Event", initial=1, curves=[curve()]
    )


def test_curve_checks_before_between_and_after():
    f = km()
    assert "100.000%" in review(f, "Survival at 0 days?")
    assert "50.000%" in review(f, "What was survival at 2 days?")
    assert "Median survival 1 days" in review(f)
    assert "Beyond observed follow-up" in review(f, "Survival at 4 days?")
    assert "one time in days" in review(f, "Survival at 1 year?")
    assert "at 2 days" in review(f, "How did survival differ on day 2?")
    assert "one time in days" in review(f, "Survival at -1 days?")
    assert "one time in days" in review(f, "Survival at 1 and 2 days?")
    assert review(f, "Which studies support this?") is None
    assert "at 3 days" in review(f, analysisFocus=2)
    assert review(f, "Search the literature on survival") is None
    assert review(f, reuseFrom="old") is None
    for term in ["survival", "lower", "upper"]:
        altered = km()
        altered["curves"][0]["steps"][0][term] += 0.001
        assert "couldn’t reconcile" in review(altered)
    f["curves"][0]["median"] = None
    assert "couldn’t reconcile" in review(f)


def test_global_rank_tied_risk_sets():
    f = km()
    f["curves"] += [dict(curve(), name=k) for k in ["B", "C", "D"]]
    assert outcome_review.log_rank(FIGURE.validate_python(f).curves) == pytest.approx((0, 3, 1))
    for df, critical in enumerate(
        [3.841459, 5.991465, 7.814728, 9.487729, 11.070498, 12.591587], 1
    ):
        assert chi_probability(critical, df) == pytest.approx(0.05, abs=2e-7)


def test_competing_risk_first_event_and_hazard_checks():
    f = km()
    f["competing"] = "Other"
    inc = dict(target=0.5, other=0.5, competing=1)
    f["curves"] = [
        dict(
            name="A",
            n=2,
            events=1,
            median=None,
            steps=[
                dict(
                    time=1,
                    risk=2,
                    events=1,
                    censored=0,
                    survival=0,
                    lower=0,
                    upper=1,
                    incidence=inc,
                )
            ],
        )
    ]
    term = dict(
        name="x",
        estimate=0.1,
        se=0.1,
        hr=exp(0.1),
        lower=exp(0.1 - 1.959963984540054 * 0.1),
        upper=exp(0.1 + 1.959963984540054 * 0.1),
        p=erfc(1 / sqrt(2)),
    )
    ph = dict(statistic=9, df=1, p=erfc(3 / sqrt(2)))
    f["hazards"] = [
        dict(model="gray", terms=[term]),
        dict(model="target", terms=[term], ph=[ph, None]),
    ]
    answer = review(f)
    for expected in ("Other 50.000%", "event-free 0.000%", "includes 1", "time variation", "sHR"):
        assert expected in answer
    assert "log-rank" not in answer
    for obj, key in [(inc, "other"), (term, "p"), (term, "lower"), (term, "hr"), (ph, "df")]:
        old = obj[key]
        obj[key] += 1
        assert "couldn’t reconcile" in review(f)
        obj[key] = old


def test_visit_pattern_pairs_and_absence_checks():
    f = dict(
        kind="cohort",
        total=6,
        missing="common",
        groups=None,
        balance=[],
        visits=["A", "B", "C"],
        patterns=[
            dict(mask=v, count=n) for v, n in [("111", 2), ("101", 1), ("100", 2), ("011", 1)]
        ],
    )
    answer = review(f)
    assert "2 of 6 complete" in answer and "3 rows have both" in answer
    assert "| C | 4 | 2 | 1 |" in answer
    f["total"] = 7
    assert "couldn’t reconcile" in review(f)


def test_verified_change_uses_the_same_people_despite_visit_gaps():
    days = [0, 7, 14]
    grid = VisitGrid.model_validate(
        dict(
            unit="points",
            confirmed=True,
            outside=0,
            schedule=dict(days=days, target=14, tolerance=1, endpoint="Value"),
            tracks=[
                [dict(day=d, score=v) for d, v in zip(days, row, strict=True)]
                for row in [[1, 2, 4], [2, None, 12], [100, 4, None], [None, 1, 2], [3, 2, 1]]
            ],
        )
    )
    coverage = grid.coverage()
    complete = grid.complete_changes()
    grid.verify_contrasts(coverage, complete)
    assert complete[-1] == 0.5
    with pytest.raises(ValueError):
        grid.verify_contrasts(coverage, [0, 0, 4])
    coverage["visits"][-1]["change"] = (
        coverage["visits"][-1]["mean"] - coverage["visits"][0]["mean"]
    )
    with pytest.raises(ValueError):
        grid.verify_contrasts(coverage, complete)
