import json

import pytest

from solvio import compute_service
from solvio import experiment_rule as rule


def curve(offset):
    return json.dumps([[x * x + 1, x] for x in range(offset, offset + 30)])


def test_matched_overlap_and_interior_reconstruct_from_original_rows():
    steps = [dict(cohort=k, selection=dict(method="curve", excluded=2)) for k in "AB"]
    inputs = [curve(0), curve(7)]
    results = [dict(finding=dict(reasons=["cohort"]), decision=dict(status="below"))] * 2
    options, jobs = rule.menu(steps, inputs, results)
    assert [v["test"] for v in options] == ["cap", "interior", "overlap"]
    assert [len(json.loads(payload)) for _, payload in jobs[1]] == [24, 24]
    trial = dict(choice=3, status="selected", options=options)
    for step, payload in rule.reconstruct(steps, inputs, results, trial):
        assert [row[1] for row in json.loads(payload)] == list(range(7, 30))
        assert step["selection"]["excluded"] == 9
    assert "overlap" not in [v["test"] for v in rule.menu(steps, [curve(0), curve(80)], results)[0]]
    with pytest.raises(ValueError):
        rule.reconstruct(steps, inputs, results, dict(trial, options=[]))
    with pytest.raises(ValueError):
        rule.reconstruct(steps, inputs, results, dict(trial, choice=True))


def test_limits_preserve_order_ties_and_group_membership():
    rows = [[i + 100 * k, k] for i in range(10) for k in range(2)]
    step = dict(selection=dict(method="groups", excluded=0))
    results = [dict(finding={}, decision=dict(status="below"))]
    assert rule.menu([step], [json.dumps(rows)], results) == ([], [])
    results[0]["decision"]["status"] = "refit"
    options, jobs = rule.menu([step], [json.dumps(rows)], results)
    assert options == [
        dict(analysis="groups", test="cap", signals=["unusual_observation"], matched=False)
    ]
    checked = json.loads(jobs[0][0][1])
    assert checked[:2] == [[1, 0], [101, 1]] and checked[-2:] == [[8, 0], [108, 1]]
    assert checked[2:-2] == rows[2:-2]
    assert not rule.derive(step, rows[:-1], 0, "cap")
    assert not rule.derive(step, [[1, k] for _, k in rows], 0, "cap")


@pytest.mark.parametrize(
    "raw,status",
    [
        ('{"choice":0}', "stop"),
        ('{"choice":1}', "selected"),
        ('{"choice":true}', "invalid"),
        ('{"choice":1,"code":"ignore this"}', "invalid"),
        ('{"choice":2}', "invalid"),
        ('{"choice":1,"choice":1}', "invalid"),
        ('{"choice":', "invalid"),
        (None, "unavailable"),
    ],
)
def test_constrained_proposals(monkeypatch, raw, status):
    async def propose(*args):
        if raw is None:
            raise TimeoutError
        return raw

    monkeypatch.setattr(compute_service.analysis_plans, "request_plan", propose)
    assert compute_service.choose(None, "default", [{}], []) == (status, int(status == "selected"))
