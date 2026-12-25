from math import comb
from types import SimpleNamespace

import pytest

from solvio.generated_contract import ExplorePlan, ExploreSettings
from solvio.robust_checks import expected, median_index, midranks, verify
from solvio.visit_contract import digest


def test_median_order_statistic_covers_both_tails_including_odd_sizes():
    for n in range(2, 160):
        for groups in range(2, 9):
            k = median_index(n, groups)
            tail = sum(comb(n, i) for i in range(k))
            assert 40 * groups * tail <= 2**n < 40 * groups * (tail + comb(n, k))


def test_robust_compiler_is_bound_to_approved_method_and_independent_r():
    options = dict(
        table="a" * 64,
        columns=[1, 0],
        transforms=["raw", "category"],
        included=10,
        excluded=0,
        method="groups",
    )
    with pytest.raises(ValueError):
        ExplorePlan(**options, robust=True)
    legacy = ExplorePlan(**options, verify_r=True)
    assert "robust" not in legacy.model_dump()
    plan = ExplorePlan(**options, verify_r=True, robust=True)
    assert "trim_mean" in plan.program() and "qbinom" in plan.program()
    with pytest.raises(ValueError):
        ExploreSettings(**plan.model_dump(), script=digest(legacy.program()))

    rows = [[i, 0] for i in [2, 3, 5, 7, 999]] + [[i, 1] for i in [1, 2, 3, 4, 5]]
    checks = [5, 0, 0, 0, 5, 3, 0, 0, 0, 3]
    output = SimpleNamespace(
        series=[[5], [5]], metrics=[[200.2]], checks=checks, independent=checks.copy()
    )
    verify(plan, rows, output)
    with pytest.raises(ValueError):
        verify(legacy, rows, output)
    output.metrics[0][0] *= -1
    with pytest.raises(ValueError, match="Primary contrast"):
        verify(plan, rows, output)
    output.metrics[0][0] *= -1
    output.independent[0] += 1
    with pytest.raises(ValueError):
        verify(plan, rows, output)
    # Both implementations agreeing on the wrong answer must still fail.
    output.checks[0] += 1
    with pytest.raises(ValueError):
        verify(plan, rows, output)


def test_curvature_selects_ranges_and_uses_midranks_without_splitting_ties():
    assert midranks([3, 5, 3, 1]) == [2.5, 4, 2.5, 1]
    rows = [[i**2, i] for i in range(-6, 7)]
    output = SimpleNamespace(metrics=[[0] * 6 + [10, 9]])
    actual = expected("curve", rows, output)
    assert actual == pytest.approx([13, 1, 0, 0, 7, 1, -1, 6, 1, 1])
    rows[-1] = [0, 0]
    assert expected("curve", rows, output)[4:] == pytest.approx([8, 1, -1, 5, 0, 0])
    output.metrics[0][-1] = 9.5
    assert len(expected("curve", rows, output)) == 3
    output.metrics[0][-2:] = [1e-15, 0]
    assert len(expected("curve", rows, output)) == 3
