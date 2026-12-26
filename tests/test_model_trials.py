import json
import math

import pytest

from solvio import model_trials as rule


def primary(cohort, binary=False):
    return dict(
        cohort=cohort,
        labels=["Y", "X", "Z", "W"],
        coding=[[]] * 4,
        selection=dict(
            columns=[0, 1, 2, 3],
            transforms=["category" if binary else "raw"] + ["raw"] * 3,
            included=3,
            excluded=1,
        ),
    )


def result(value, *terms):
    return dict(output=dict(series=[[0, 2, value, value - 0.2, value + 0.2], *terms]))


def test_derived_models_isolate_the_row_set():
    data = json.dumps([[1, 1, 2, 5], [2, 3, 3, 4], [3, 7, None, 8]])

    def project(test):
        step, raw = rule.projection(primary("A"), data, test, {}, 1)
        return step, json.loads(raw)

    crude, rows = project("crude")
    assert rows == [[1, 1], [2, 3]] and crude["selection"]["excluded"] == 2
    assert project("available")[1] == rows + [[3, 7]]
    assert project("impute")[1] == json.loads(data)
    omitted, subset = project("omit2")
    assert omitted["labels"] == ["Y", "X", "W"] and subset == [[1, 1, 5], [2, 3, 4]]
    assert project("joint")[1] == [[1, 1, 2, 5, 1], [2, 3, 3, 4, 1]]


def test_log_scale_and_conditional_decisions():
    steps = [primary("A", True), primary("B", True)]
    values = [result(1.2), result(0.9)]
    options = ["omit3", "curve", "interaction", "omit2", "crude", "impute", "available", "joint"]

    def take(key, *res):
        assert rule.next_test(options, steps, values) == key
        for k, r in enumerate(res):
            steps.append(dict(test=key, cohort="AB"[k]))
            values.append(r)

    take("crude", result(1.10), result(0.9))
    take("available", result(1.13))
    take("impute", result(1.2, [6, 3, 1.13, 0.8, 1.5]))
    take("omit2", result(1.1), result(0.92))
    take("omit3", result(1.11), result(0.96))
    take("interaction", result(1.2, [2, 2, 1.2, 0.8, 1.3]), result(0.9, [2, 2, 1.1, 1, 1.4]))
    take("curve", result(1.2, [1, 2, 1.02, 0.8, 1.3]), result(0.9, [1, 2, 0.9, 0.8, 1.2]))
    assert rule.next_test(options, steps, values) is None
    values[-1]["output"]["series"][1][4] = 0.95
    assert rule.next_test(options, steps, values) == "joint"
    assert not rule.shift([0, 10, math.exp(0.4)], [0, 10, math.exp(0.38)], True)


def test_replay_rejects_fabricated_skipped_or_premature_decisions():
    steps = [primary("A"), primary("B")]
    results = [result(1), result(1)]
    inputs = [json.dumps([[1, 1, 2, 5], [2, 3, 3, 4], [3, 7, None, 8]])] * 2
    options = {k: [{"reference": []}, {"reference": []}] for k in ["crude", "omit2", "curve"]}
    for key in ["crude", "curve"]:
        jobs = rule.jobs(options, steps, inputs, results)
        assert [s["test"] for s, _ in jobs] == [key, key]
        for step, data in jobs:
            steps.append(step)
            inputs.append(data)
            results.append(result(0.95))
    rule.verify(options, steps, inputs, results, complete=True)
    with pytest.raises(ValueError, match="Missing"):
        rule.verify(options, steps[:-2], inputs[:-2], results[:-2], complete=True)
    with pytest.raises(ValueError, match="Incomplete"):
        rule.verify(options, steps, inputs, results[:3], complete=False)
    with pytest.raises(ValueError, match="Different"):
        rule.verify(options, steps, inputs[:-1] + ["[]"], results, complete=True)
    results[2] = result(0.1)
    with pytest.raises(ValueError, match="Different"):
        rule.verify(options, steps, inputs, results, complete=True)
