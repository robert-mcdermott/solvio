"""The portable planner must select only fully reproducible, supported follow-ups."""

import json
from types import SimpleNamespace

import pytest

from solvio import compute_checks as checks
from solvio.followup_rule import curve_plan, group_plan, plan, verify_rank
from solvio.visit_contract import digest


def groups():
    return dict(series=[[5], [5]], metrics=[[1]], checks=[1, 0, 0, 0, 2, 3, 0, 0, 0, 3])


def test_rank_ties_reversal_bounded_and_rechecked_on_original_scale():
    rows = [[y, 0] for y in [1, 1, 1, 2, 20]] + [[y, 1] for y in [1, 2, 3, 4, 5]]
    reason, jobs = group_plan(rows, groups(), None, None)
    assert reason["reasons"] == ["median", "trimmed"] and reason["pair"] == [0, 1]
    [(key, ranked)] = jobs
    assert key == "ranks" and ranked[0] == ranked[1] == [2.5, 0] and ranked[3] == [5.5, 0]
    # Five wins from the extreme observation, one other win and four ties.
    verify_rank(rows, [0, 1], dict(metrics=[[(8 / 25 - 0.5) * 10]]))
    with pytest.raises(ValueError):
        verify_rank(rows, [0, 1], dict(metrics=[[0.2]]))
    output = groups()
    output["series"][0][0] = 4
    assert group_plan(rows[:-1], output, None, None)[0]["status"] == "sparse"


def test_cohort_disagreement_uses_same_pair_on_both_sides():
    values = [[x, code] for code in range(3) for x in range(5)]
    a = dict(
        series=[[5]] * 3,
        metrics=[[1], [1], [1]],
        checks=[1, 0, 0, 0, 1, 2, 0, 0, 0, 2, 3, 0, 0, 0, 3],
    )
    b = dict(a, metrics=[[1], [-1], [1]])
    for original, other in [(a, b), (b, a)]:
        choice, jobs = group_plan(values, original, None, other)
        assert choice["pair"] == [0, 2] and "cohort" in choice["reasons"]
        assert len(jobs) == 1 and len(jobs[0][1]) == 10


def test_stable_curve_stops_and_changed_direction_after_omission_splits_original():
    rows = [[i * i, i] for i in range(25)]
    output = dict(metrics=[[0, 0, 0, 1]], checks=[25, 1, 0.4])
    assert curve_plan(rows, output, None, None) == ({"status": "stable"}, [])
    refit = dict(metrics=[[0, 0, 0, -1]])
    choice, jobs = curve_plan(rows, output, refit, None)
    assert choice == dict(status="planned", pivot=12, reasons=["omission"])
    assert jobs == [("lower", rows[:13]), ("upper", rows[13:])]
    assert curve_plan(rows[:23], output, refit, None)[0]["status"] == "sparse"
    tied = rows[:13] + [[3, 12]] + rows[13:]
    assert len(curve_plan(tied, output, refit, None)[1][0][1]) == 14


def test_recovery_rebuilds_both_pending_steps_and_rejects_tampered_children(monkeypatch):
    rows = [[i * i, i] for i in range(25)]
    payload = json.dumps(rows)
    spec = dict(robust=True, verify_r=True, method="curve", included=25, excluded=3, table="x")
    step = dict(selection=spec, sha256=digest(payload))
    item = dict(output=dict(metrics=[[0, 0, 0, -1]], checks=[25, 1, 0.5]))
    reasons, jobs = plan([step], [payload], [item])
    item.update(finding=reasons[0], decision=dict(status="below"))
    assert len(jobs) == 2
    run = SimpleNamespace(
        plan=dict(
            steps=[step, *[s for s, _ in jobs]], planner=checks.FOLLOWUP, adaptive=checks.POLICY
        ),
        inputs=[payload, *[v for _, v in jobs]],
        results=[item],
        source=SimpleNamespace(sha256="x"),
    )
    # Isolate reconstruction from the independent primary result validator.
    monkeypatch.setattr(checks, "verified_program", lambda *args: None)
    monkeypatch.setattr(checks, "check_step", lambda *args: (dict(status="below"), None))
    checks.verify_branch(run, 1)
    run.inputs[2] = run.inputs[1]
    with pytest.raises(ValueError, match="jobs changed"):
        checks.verify_branch(run, 1)
    run.inputs[2] = jobs[1][1]
    item["finding"]["pivot"] = 99
    with pytest.raises(ValueError, match="decision changed"):
        checks.verify_branch(run, 1)
    run.plan["planner"] = dict(rule="changed")
    with pytest.raises(ValueError, match="approved planner"):
        checks.verify_branch(run, 1)
