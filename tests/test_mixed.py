"""Independent closed-form balanced design and inconsistent saved record checks."""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from solvio.access import Attachment
from solvio.mixed import MixedFigure
from solvio.outcome_review import answer


def balanced():
    # Eight participants at x = 0, .5, 1. Participant means are 6 ± 2.
    # Deviations from the line 5 + 2x have within-person residuals ±(1,-2,1).
    # 48 / (16-1) within, 32 / (8-1) between participant means.
    arm = dict(
        name="All participants",
        n=8,
        base=5,
        change=2,
        ss=160,
        gap=0,
        baselineGap=None,
        baselineMeans=None,
        v00=4 / 7 + 0.2,
        v01=-0.4,
        v11=0.8,
        visits=[dict(n=8, mean=y, terminal=0) for y in (5, 6, 7)],
        buckets=[dict(m=3, last=[0, 0, 8], n=8, x=12, y=0, xx=18, xy=0, yy=288)],
    )
    return dict(
        kind="mixed",
        time="Day",
        outcome="Score",
        times=[0, 7, 14],
        center=6,
        delta=2,
        noise=3.2,
        random=32 / 7 - 3.2 / 3,
        arms=[arm],
    )


def test_slope_comparison_uses_participants_and_scheduled_time_units():
    from solvio.estimate_evidence import resolve
    from solvio.estimate_reconciliation import propose
    from solvio.sources import PUBMED

    raw = dict(balanced(), time="Follow-up (days)")
    ref = dict(resolve(dict(figure=raw), 0), publicTerms=["day", "score"])
    q = ref["quantitative"]
    assert q["longitudinal"] and q["estimate"] == pytest.approx(2 / 14)
    assert q["bounds"][0] == pytest.approx((2 - 1.959963984540054 * 0.8**0.5) / 14)
    assert "n = 8" in ref["observation"]["detail"]

    def proposal(passage):
        return propose(
            ref, [dict(key="PMID 1", kind=PUBMED, title="Repeated measures", excerpt=passage)], []
        )

    effect = "change in score per day (beta -0.3, 95% CI -0.5 to -0.1)."
    assert proposal("Among female participants, " + effect)[0]["changes"] == {"sex": "female"}
    assert proposal("Among participants with complete visits, " + effect)[0]["changes"] == {
        "completeVisits": True
    }
    assert not proposal("Among female participants, " + effect.replace("per day", "per year"))
    assert not proposal(
        "Among female participants, day was associated with score (beta -3, 95% CI -4 to -2)."
    )


def test_reconstruct_balanced_reml_and_review():
    raw = balanced()
    f = MixedFigure.model_validate(raw)
    assert f.contrast() == ("Overall", 2, 0.8)
    assert f.select(1)[0] == "All participants · Day 7"
    t = SimpleNamespace(
        question="Could dropout change the result?",
        mode="chat",
        sources=[],
        plan={},
        _statistic_figure=raw,
    )
    assert "No terminal shift" in answer(t)
    t.question = "Search the literature on informative dropout"
    assert answer(t) is None
    t.question = "Interpret these results"
    raw["arms"][0]["change"] = 4
    assert "reconcile" in answer(t)


@pytest.mark.parametrize(
    "field",
    [
        "noise",
        "random",
        "center",
        "v00",
        "v01",
        "v11",
        "base",
        "change",
        "ss",
        "gap",
        "xx",
        "xy",
        "yy",
        "mean",
        "terminal",
    ],
)
def test_reject_inconsistent_mixed_summary(field):
    raw = balanced()
    arm = raw["arms"][0]
    for data in [raw, arm, arm["buckets"][0], arm["visits"][1]]:
        if field in data:
            data[field] += 1
            break
    with pytest.raises(ValidationError):
        MixedFigure.model_validate(raw)


def test_attachment_checks_column_roles_and_estimated_change():
    raw = balanced()
    plan = dict(subject=0, time=1, outcome=2, group=-1, delta=2)
    payload = dict(
        figure=raw,
        name="fit.txt",
        text="Summary",
        chart=dict(
            title="Longitudinal mixed-effects model",
            axis="Score · change over follow-up",
            synthetic=False,
            rows=[dict(label="Overall", value=2)],
        ),
        run=dict(
            version="solvio.chat-run.v1",
            input="1" * 64,
            output="2" * 64,
            settings=dict(kind="mixed", plan=plan),
        ),
    )
    Attachment.model_validate(payload)
    for key, value in [("outcome", 0), ("group", 3), ("delta", 3)]:
        old = plan[key]
        plan[key] = value
        with pytest.raises(ValidationError):
            Attachment.model_validate(payload)
        plan[key] = old
    payload["chart"]["rows"][0]["value"] = 0
    with pytest.raises(ValidationError):
        Attachment.model_validate(payload)


def test_mixed_investigation_uses_fitted_change_and_participant_variance():
    from solvio.domain_evidence import resolve

    ref = resolve(balanced())
    rows = {h["kind"]: h for h in ref["replication"]["hypotheses"]}
    assert "interval · 2 " in ref["observation"]["detail"]
    assert "0.5227" in rows["random"]["note"]
    assert "All final measurements were observed" in rows["dropout"]["note"]
