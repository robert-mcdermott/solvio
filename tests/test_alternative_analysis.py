from math import fsum
from types import SimpleNamespace

import pytest
from pydantic import TypeAdapter

from solvio.alternative_analysis import Review, answer, conclusion, jackknife


def test_competing_time_with_ties_matches_direct_participant_deletion():
    # 0 = censoring, 1 = target, 2 = competing event. Ties share one risk set.
    subjects = [(1, 1), (1, 2), (1, 0), (2, 1), (2, 0), (3, 2)] + [(4, 0)] * 11

    def lost(rows):
        risk = len(rows)
        s = 1
        total = 0
        for t in [1, 2, 3]:
            codes = [v for time, v in rows if time == t]
            total += (4 - t) * s * codes.count(1) / risk
            s *= 1 - (codes.count(1) + codes.count(2)) / risk
            risk -= len(codes)
        return total

    n = len(subjects)
    values = [lost(subjects[:i] + subjects[i + 1 :]) for i in range(n)]
    mean = fsum(values) / n
    curve = SimpleNamespace(
        n=n,
        steps=[
            SimpleNamespace(
                time=t, risk=r, events=d, censored=c, incidence=SimpleNamespace(competing=k)
            )
            for t, r, d, c, k in [
                (1, 17, 1, 1, 1),
                (2, 14, 1, 1, 0),
                (3, 12, 0, 0, 1),
                (4, 11, 0, 11, 0),
            ]
        ],
    )
    expected = (n - 1) / n * fsum((v - mean) ** 2 for v in values)
    assert jackknife(curve, 4, True) == pytest.approx((lost(subjects), expected))


def test_conclusions_preserve_uncertainty():
    assert "sensitive" in conclusion([(1, 0.5), (1, 1.5)])
    assert "reverse" in conclusion([(-2, 0.1), (2, 0.1)])
    assert "uncertain" in conclusion([(1, 2), (-0.0, 2)])
    assert "Withhold" in conclusion([(1, 0), (1, 0.1)])


def test_refit_does_not_accept_cross_file_or_incoherent_overlap():
    saved = dict(
        chart={"synthetic": False},
        run=dict(
            input="a" * 64,
            settings=dict(kind="expression", plan={"method": "import", "correction": "BH"}),
        ),
        figure=dict(
            kind="volcano",
            contrast="X",
            baseline="Y",
            correction="BH",
            minimum=1,
            alpha=0.05,
            initial=0,
            genes=[dict(name="Gene", effect=1.2, p=0.01, adjusted=0.01)],
        ),
    )
    original = dict(
        kind="volcano",
        input="a" * 64,
        counts=dict(tested=1, original=1, alternative=1, same=1, reversed=0),
    )
    parse = TypeAdapter(Review).validate_python
    assert "persist" in answer(saved, parse(original))
    for item in [
        dict(original, input="b" * 64),
        dict(original, kind="proteomics"),
        dict(original, counts=dict(original["counts"], same=0)),
        dict(original, counts=dict(original["counts"], tested=2)),
        dict(original, counts=dict(original["counts"], original=0)),
        dict(original, rows=[1]),
    ]:
        with pytest.raises(ValueError):
            answer(saved, parse(item))
    saved["chart"]["synthetic"] = True
    with pytest.raises(ValueError):
        answer(saved, parse(original))
