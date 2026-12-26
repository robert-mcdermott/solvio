"""Exercise model decisions independently of the runner, including replay failures."""

import json

import pytest

from solvio import storage_trials as trials


def test_registered_refits_and_offline_replay():
    matrix = [[i * i + (i % 7) + (i % 5), i, i % 7] for i in range(400)]
    first = dict(
        cohort="A",
        labels=["y", "x", "z"],
        coding=[[], [], []],
        selection=dict(
            included=len(matrix),
            excluded=0,
            columns=[0, 1, 2],
            transforms=["raw"] * 3,
            reference=[trials.primary(matrix, False)],
            script="test",
        ),
    )
    policy = dict(candidates=trials.menu(first))
    steps, inputs, results = [first], [json.dumps(matrix)], []
    for _ in range(10):
        results.append(dict(output=dict(series=steps[-1]["selection"]["reference"])))
        child, skipped = trials.following(first, inputs[0], steps, results)
        if not child:
            break
        steps.append(child[0])
        inputs.append(child[1])
    policy["skipped"] = skipped
    assert [s.get("test") for s in steps] == [
        None,
        "crude",
        "curve",
        "interaction",
        "central",
        "joint",
    ]
    assert steps[4]["range"] == [4, 395]
    assert json.loads(inputs[4]) == matrix[4:-4]
    assert steps[4]["selection"]["excluded"] == 8
    trials.verify(policy, steps, inputs, results, complete=True)
    with pytest.raises(ValueError, match="stopping"):
        trials.verify(policy, steps[:-1], inputs[:-1], results[:-1], complete=True)
    inputs[4] = inputs[0]
    with pytest.raises(ValueError, match="projection"):
        trials.verify(policy, steps, inputs, results, complete=True)


def test_decisions_respect_odds_scale_and_skip_unsupported_refits():
    # A small movement on the log-odds scale with intervals spanning unity.
    first = dict(
        labels=["y", "x", "z", "w"], selection=dict(transforms=["category", "raw", "raw", "raw"])
    )
    main = [0, 200, 1.8, 1.4, 2.2]
    fits = dict(
        adjusted=[main],
        crude=[[0, 200, 1.9, 1.5, 2.3]],
        curve=[main, [1, 200, 1.1, 0.9, 1.3]],
        interaction=[main, [2, 200, 1, 0.7, 1.3]],
    )
    assert list(trials.order(first, fits)) == ["crude", "available", "curve", "interaction"]
    fits["crude"][0][2] = 1.5
    checks = list(trials.order(first, fits))
    assert "central" in checks and "omit2" in checks and "omit3" in checks
    assert "joint" not in checks
    fits["interaction"][1][3:] = [0.7, 0.95]
    assert list(trials.order(first, fits))[-1] == "joint"


def test_central_range_keeps_ties_and_skips_unchanged_population():
    first = dict(
        cohort="A",
        labels=["y", "x", "z"],
        coding=[[], [], []],
        selection=dict(included=200, excluded=0, columns=[0, 1, 2], transforms=["raw"] * 3),
    )
    matrix = [[i + (i % 4), i // 5, i % 7] for i in range(200)]
    with pytest.raises(ValueError):
        trials.build(first, json.dumps(matrix), "central", 1, {})
    matrix[-1][1] = 99
    child, payload = trials.build(first, json.dumps(matrix), "central", 1, {})
    assert child["range"] == [0, 39] and json.loads(payload) == matrix[:-1]
