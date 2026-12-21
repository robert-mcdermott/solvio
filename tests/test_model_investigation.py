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
