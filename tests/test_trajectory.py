"""Analytical two-visit example with unequal time ranges."""

from math import log, pi, sqrt
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from solvio.outcome_review import answer
from solvio.trajectory import Trajectory


def two_visits():
    # Four participants at -1,+1 and four at -.5,+.5. V=I+11'.
    # Half-differences x + e (balanced ±1/sqrt(2) within time range),
    # intercepts ±sqrt(3/2). ML noise and random variance are both 1.
    return dict(
        kind="trajectory",
        time="Day",
        outcome="Level",
        center=10,
        omitted=0,
        groups=[
            dict(
                name="Overall",
                n=8,
                observations=16,
                repeated=8,
                triples=0,
                distinct=4,
                first=-1,
                last=1,
            )
        ],
        fits=[
            dict(
                id="linear",
                noise=1,
                random=dict(a=1, b=0, c=0),
                moment=dict(a=16 / 3, b=0, c=0),
                logdet=8 * log(3),
                aic=16 * (1 + log(2 * pi)) + 8 * log(3) + 8,
                blocks=[
                    dict(
                        gram=[[16 / 3, 0, 0], [0, 10, 10], [0, 10, 26]],
                        beta=[0, 1],
                        cov=[[3 / 16, 0], [0, 0.1]],
                    )
                ],
            )
        ],
        skipped=[
            dict(id=name, reason="support")
            for name in ["quadratic", "linearSlope", "quadraticSlope"]
        ],
        selected="linear",
        effect=2,
        half=1.959963984540054 * sqrt(0.4),
    )


def test_single_supported_model_and_aggregate_review():
    raw = two_visits()
    f = Trajectory.model_validate(raw)
    assert f.select(5)[1].startswith("Fitted Level 10 (")
    t = SimpleNamespace(
        question="Which model fit best?", mode="chat", plan={}, sources=[], _statistic_figure=raw
    )
    assert "no ranking" in answer(t)
    t.question = "Search papers about random slopes"
    assert answer(t) is None
    t.question = "What does this mean?"
    raw["fits"][0]["blocks"][0]["cov"][0][0] = 1
    assert "reconcile" in answer(t)


@pytest.mark.parametrize(
    "field",
    ["moment", "aic", "gram", "selection", "support", "extra", "outcome", "interval", "slope"],
)
def test_reject_inconsistent_trajectory(field):
    raw = two_visits()
    fit = raw["fits"][0]
    if field == "moment":
        fit["moment"]["a"] = 1
    elif field == "aic":
        fit["aic"] += 1
    elif field == "gram":
        fit["blocks"][0]["gram"][2][2] = 24
    elif field == "selection":
        raw["selected"] = "quadratic"
    elif field == "support":
        raw["skipped"][0]["reason"] = "unstable"
    elif field == "extra":
        raw["individuals"] = []
    elif field == "outcome":
        raw["effect"] = -2
    elif field == "interval":
        raw["half"] = 3
    else:
        fit["random"]["c"] = 1
    with pytest.raises(ValidationError):
        Trajectory.model_validate(raw)


def test_trajectory_investigation_preserves_missing_diagnostics():
    from solvio.domain_evidence import resolve

    ref = resolve(two_visits())
    rows = {h["kind"]: h for h in ref["replication"]["hypotheses"]}
    assert "Overall change" in ref["observation"]["detail"]
    assert "Selected linear" in rows["random"]["note"]
    assert rows["validation"]["status"] == "Unresolved"
    assert "No eligible" in rows["dropout"]["note"]
