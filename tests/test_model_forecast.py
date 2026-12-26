import json
from types import SimpleNamespace

import pytest

from solvio import lab_compute
from solvio import model_forecast as rule


def result(*rows):
    return dict(output=dict(series=list(rows)))


def prediction(*fits, binary=False):
    evidence = [[cohort, name, rows] for cohort in "AB" for name, rows in fits]
    return dict(binary=binary, evidence=evidence, hypotheses=rule.choose(evidence, binary))


def test_interaction_needs_joint_support_and_yields_to_curvature():
    signal = [2, 80, 0.2, 0.1, 0.3]
    joint = [2, 80, 0.1, -0.1, 0.3]
    fit = ("interaction", [signal])
    assert not prediction(fit)["hypotheses"]
    assert not prediction(fit, ("joint", [joint]))["hypotheses"]
    stable = prediction(fit, ("joint", [signal]))
    assert rule.terms(stable) == [0, 2]
    base = [0, 80, 0.5, 0.1, 0.9]
    observed = result(base, signal)
    assert rule.evaluate(stable, [observed, observed])[0]["status"] == "Recurred"
    assert rule.evaluate(stable, [observed, result(base, joint)])[0]["status"] == "Inconclusive"
    with pytest.raises(ValueError):
        rule.evaluate(stable, [observed])
    quadratic = prediction(fit, ("joint", [signal]), ("curve", [[1, *signal[1:]]]))
    assert rule.terms(quadratic) == [0, 1]
    quadratic["hypotheses"][0]["sign"] = -1
    with pytest.raises(ValueError, match="predictions changed"):
        rule.evaluate(quadratic, [])


def test_logistic_null_and_reversal_need_both_intervals_on_identical_records():
    plus = result([0, 60, 2, 1.1, 3])
    minus = result([0, 60, 0.6, 0.3, 0.9])
    unclear = result([0, 60, 1.2, 1, 2])
    p = prediction(
        ("adjusted", plus["output"]["series"]), ("crude", minus["output"]["series"]), binary=True
    )

    def statuses(a, b):
        return [f["status"] for f in rule.evaluate(p, [a, b])]

    assert statuses(plus, minus) == ["Recurred", "Recurred"]
    assert statuses(unclear, minus) == ["Inconclusive", "Inconclusive"]
    assert statuses(minus, plus) == ["Reversed", "Did not recur"]
    with pytest.raises(ValueError):
        statuses(plus, result([0, 61, 0.6, 0.3, 0.9]))
    with pytest.raises(ValueError):
        rule.evaluate(p, [plus])


def test_no_direction_selected_when_discovery_cohorts_disagree():
    evidence = [["A", "adjusted", [[0, 40, 3, 1, 5]]], ["B", "adjusted", [[0, 40, -2, -3, -1]]]]
    assert rule.choose(evidence, False) == []


def test_rejects_overlapping_ids_and_copied_complete_cases(monkeypatch):
    rows = [[i, i + 1] for i in range(40)]
    original = json.dumps(rows)
    parent = SimpleNamespace(source=1, comparison_source=2, inputs=[original, original])
    monkeypatch.setattr(lab_compute, "load_table", lambda v: (["Subject_ID"], [[str(v)]]))
    fresh = json.dumps([[i, 2 * i] for i in range(40)])
    lab_compute.independent_rows(parent, (["subject id"], [["999"]]), fresh)
    with pytest.raises(ValueError):
        lab_compute.independent_rows(parent, (["subject id"], [["2"]]), fresh)
    with pytest.raises(ValueError):
        lab_compute.independent_rows(parent, (["other"], []), json.dumps(rows[::2][::-1]))
