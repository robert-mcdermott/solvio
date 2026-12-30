"""Intervals of a Hodges-Lehmann difference that are narrower than they say."""

import json
import math
import random

import pytest

from solvio import code_chat, code_ranks
from solvio.code_contract import INTERVALS, Result
from solvio.models import Turn
from tests.test_code_chat import desk, final, program  # noqa: F401
from tests.test_code_chat import result as chat_result
from tests.test_lab_compute import native_pool, shared  # noqa: F401

NAME = "Hodges-Lehmann difference, B minus A"


def trial(m=30, n=30, whole=False, seed=1):
    pick = random.Random(seed)
    values = [(arm, pick.gauss(3 + (arm == "B"), 2)) for arm in "A" * m + "B" * n]
    return [(arm, round(v) if whole else round(v, 3)) for arm, v in values]


def table(rows, name="score"):
    return (f"arm,{name}\n" + "".join(f"{arm},{v}\n" for arm, v in rows)).encode()


def ends(rows, slip=False, z=1.959964):
    """The estimate and its interval, or what the common slip makes of it."""
    a, b = ([v for arm, v in rows if arm == x and v != ""] for x in "BA")
    d = sorted(x - y for x in a for y in b)
    size, half = len(d), z * math.sqrt(len(a) * len(b) * (len(a) + len(b) + 1) / 12)
    k = math.floor((size - half) / 2 if slip else size / 2 - half)
    middle = (d[(size - 1) // 2] + d[size // 2]) / 2
    return dict(value=middle, low=d[k], high=d[size - k - 1])


def found(rows, estimate, arms="AB", method="", data=None, **more):
    groups = [dict(label=x, n=1, where={"arm": x}) for x in arms]
    first = {**dict(name=NAME, shuffle=["score"]), **estimate, **more}
    made = Result.model_validate(
        dict(status="answered", method=method, estimates=[first], groups=groups)
    )
    return code_ranks.problems(made, {"t.csv": data or table(rows)})


@pytest.mark.parametrize("m, n", [(5, 5), (8, 20), (30, 30), (60, 45)])
@pytest.mark.parametrize("whole", [False, True])
def test_only_the_halved_margin_is_flagged(m, n, whole):
    slipped = 0
    for seed in range(20):
        rows = trial(m, n, whole, seed)
        assert found(rows, ends(rows)) == []
        slipped += bool(found(rows, ends(rows, slip=True)))
    # With whole numbers, both formulas often end on the same value.
    assert slipped == 20 or whole and slipped >= 5


def test_the_message_says_how_much_it_covers_and_how_to_correct_it():
    rows = trial()
    (told,) = found(rows, ends(rows, slip=True))
    assert told.startswith(f"{NAME}: the 95% interval is too narrow") and "about 6" in told
    assert "k = floor(N/2 - z*sqrt(m*n*(m+n+1)/12))" in told


def test_the_direction_and_blanks_do_not_matter():
    rows = [*trial(), ("A", ""), ("B", ""), ("B", "NA")]
    kept = [r for r in rows if isinstance(r[1], float)]
    for slip in (False, True):
        e = ends(kept, slip)
        turned = dict(value=-e["value"], low=-e["high"], high=-e["low"])
        assert bool(found(rows, e)) == bool(found(rows, turned)) == slip


def test_other_levels_are_judged_by_their_own_margin():
    rows = trial()
    for level in (90, 0.9):
        assert found(rows, ends(rows, z=1.645), level=level) == []
    assert found(rows, ends(rows, z=2.576), level=99) == []
    assert "the 99% interval" in found(rows, ends(rows, slip=True, z=2.576), level=99)[0]


def test_what_it_cannot_judge_is_left_alone():
    rows = trial()
    wrong = ends(rows, slip=True)
    assert found(rows, wrong)
    # Another kind of estimate, other rows, no groups, too few values, or an outcome made elsewhere.
    assert not found(rows, wrong, name="Difference in medians")
    assert not found(rows, {**wrong, "value": wrong["value"] + 0.4, "high": 9})
    assert not found(rows, wrong, arms="A")
    assert not found(rows, wrong, shuffle=["logged"])
    assert not found(rows, wrong, shuffle=[])
    assert not found(rows, dict(value=wrong["value"]))
    few = trial(4, 4)
    assert not found(few, ends(few, slip=True))


def test_a_bootstrap_interval_may_fall_a_little_shorter():
    rows = trial()
    short = ends(rows, z=1.4)
    assert found(rows, short) and not found(rows, short, how="Bootstrap with 2,000 resamples")
    assert not found(rows, short, method="Mann-Whitney test, bootstrap intervals")
    assert found(rows, ends(rows, slip=True), how="Bootstrap with 2,000 resamples")


@pytest.mark.django_db
def test_the_program_is_asked_to_correct_it(desk):  # noqa: F811
    d, rows = desk, trial()
    seen = d.upload(data=table(rows, "change")).json()
    turn = Turn.objects.get(pk=d.ask(files=[seen["id"]]).json()["id"])

    def answer(slip):
        base = chat_result(files=[])
        one = dict(name=NAME, null=0, p=0.04, shuffle=["change"], **ends(rows, slip))
        groups = [dict(label=x, file="trial.csv", where={"arm": x}, n=30) for x in "AB"]
        read = [dict(file="trial.csv", read=60, used=60, excluded=[])]
        return {**base, "estimates": [one], "groups": groups, "rows": read}

    right = ends(rows)
    d.script = [
        program("one"),
        program("two"),
        final(f"B exceeded A by {right['value']:.2f} ({right['low']:.2f} to {right['high']:.2f})."),
    ]
    d.step()
    d.run(answer(True))
    d.step()
    assert "the 95% interval is too narrow" in json.dumps(d.sent[1])
    d.run(answer(False))
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert (
        plan["passed"] and not next(c for c in plan["checks"] if c["name"] == INTERVALS)["problems"]
    )


def test_the_model_is_told_the_formula():
    assert "k = floor(N/2 - z*sqrt(m*n*(m+n+1)/12))" in code_chat.PROMPT
