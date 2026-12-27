import csv
import io
import json
import random
import subprocess
import sys
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync
from django.utils import timezone

from solvio import code_checks, code_stress, worker
from solvio.catalog import routes
from solvio.code_contract import Estimate, Result
from solvio.models import CodeRun, Turn
from solvio.providers import ProviderError
from tests.test_code_chat import FENCE, desk, final, png, program, result  # noqa: F401
from tests.test_lab_compute import native_pool, shared  # noqa: F401

pytestmark = pytest.mark.django_db

# A two-group comparison with a normal approximation, using the standard library.
WORK = """
import csv, json, random, statistics as st
rows = list(csv.DictReader(open("in/trial.csv"))) * COPIES
a, b = ([float(r["score"]) for r in rows if r["arm"] == g] for g in "AB")
gap = st.mean(b) - st.mean(a)
se = (st.variance(a) / len(a) + st.variance(b) / len(b)) ** 0.5
p = 2 * (1 - st.NormalDist().cdf(abs(gap) / se))
low, high = gap - 1.96 * se, gap + 1.96 * se
CHANGE
json.dump({"status": "answered", "estimates": [
    {"name": "Mean score, B minus A", "value": gap, "low": low, "high": high, "p": p}
]}, open("out/result.json", "w"))
"""


def trial(rows=80, effect=1.0):
    pick = random.Random(4)
    out = io.StringIO()
    table = csv.writer(out)
    table.writerow(["arm", "score"])
    for i in range(rows):
        table.writerow(["AB"[i % 2], round(pick.gauss(effect * (i % 2), 1), 4)])
    return out.getvalue().encode()


def outcome(**changes):
    first = dict(name="Mean score, B minus A", value=1.0, null=0, p=0.01, shuffle=["score"])
    return Result.model_validate(dict(status="answered", estimates=[{**first, **changes}]))


def repeats(folder, monkeypatch, code, expected=None, data=None):
    """Run the real harness on this machine and read its report."""
    data = data or trial()
    (folder / "in").mkdir()
    (folder / "out").mkdir()
    (folder / "in/trial.csv").write_bytes(data)
    # The original run, so that its numbers can be compared.
    (folder / "program.py").write_text(code)
    subprocess.run([sys.executable, "program.py"], cwd=folder, check=True)
    first = json.loads((folder / "out/result.json").read_text())["estimates"][0]
    expected = expected or outcome(**first)
    text, extra = code_checks.repeat_job(
        SimpleNamespace(program=code, language="python"),
        1.0,
        dict(files=[dict(name="trial.csv", columns=[dict(name="arm"), dict(name="score")])]),
        expected,
        {"trial.csv": data},
    )
    (folder / "in/solvio_checks.json").write_bytes(extra["solvio_checks.json"])
    monkeypatch.setitem(code_stress.COMMANDS, "python", ("program.py", [sys.executable]))
    monkeypatch.setenv("OMP_NUM_THREADS", "4")
    monkeypatch.chdir(folder)
    assert text == code_checks.RUNNER.read_text()
    code_stress.main()
    raw = (folder / "out/checks.json").read_bytes()
    assert not [p for p in folder.iterdir() if p.name.startswith(("same", "half", "shuffle"))]
    return {c["name"]: c for c in code_checks.read_repeats(raw, expected)}


def test_a_sound_program_passes_every_repeat_check(tmp_path, monkeypatch):
    checks = repeats(tmp_path, monkeypatch, WORK.replace("COPIES", "1").replace("CHANGE", ""))
    assert [c["problems"] for c in checks.values()] == [[], [], []]
    assert not any(c.get("skipped") for c in checks.values())
    assert (
        "of 40 shuffled copies showed an effect. Chance gives about 2."
        in checks[code_checks.SHUFFLE]["note"]
    )


@pytest.mark.parametrize(
    "copies, change, name, words",
    [
        # Counting each row four times makes chance look like an effect.
        (4, "", code_checks.SHUFFLE, "may count rows more than once"),
        (1, "gap, low, high, p = 1.2, 0.8, 1.6, 0.001", code_checks.DEPENDS, "typed in"),
        (1, "low -= random.random() * 0.3", code_checks.REPEAT, "without a fixed seed"),
    ],
)
def test_broken_programs_are_flagged(tmp_path, monkeypatch, copies, change, name, words):
    code = WORK.replace("COPIES", str(copies)).replace("CHANGE", change)
    checks = repeats(tmp_path, monkeypatch, code)
    assert words in checks[name]["problems"][0]


def test_a_finished_run_survives_a_failed_clean_up(tmp_path, monkeypatch):
    def refuse(*_):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(code_stress.os, "killpg", refuse)
    checks = repeats(tmp_path, monkeypatch, WORK.replace("COPIES", "1").replace("CHANGE", "pass"))
    assert not checks[code_checks.REPEAT].get("skipped")


def test_a_paired_change_is_not_called_an_error(tmp_path, monkeypatch):
    code = """
import csv, json, statistics as st
v = [float(r["score"]) for r in csv.DictReader(open("in/trial.csv"))]
gap, se = st.mean(v), st.stdev(v) / len(v) ** 0.5
json.dump({"status": "answered", "estimates": [{"name": "Mean change", "value": gap, "p": 0.001}]},
          open("out/result.json", "w"))
"""
    checks = repeats(tmp_path, monkeypatch, code)
    assert checks[code_checks.SHUFFLE]["skipped"] and not checks[code_checks.DEPENDS]["problems"]


def test_shuffling_keeps_linked_columns_and_the_file_format():
    data = '\ufeffid;months;died;site\r\n1;5;1;Zürich\r\n2;6,5;0;"A;B"\r\n\r\n3;7;1\r\n'.encode()
    new = code_stress.changed(data, ";", "shuffle", 1, [["months", "died"]])
    assert new.startswith(b"\xef\xbb\xbfid;months;died;site\n")
    rows = list(csv.DictReader(io.StringIO(new.decode("utf-8-sig")), delimiter=";"))
    assert [r["id"] for r in rows] == ["1", "2", "3"]
    assert [r["site"] for r in rows] == ["Zürich", "A;B", ""]
    pairs = [(r["months"], r["died"]) for r in rows]
    assert sorted(pairs) == [("5", "1"), ("6,5", "0"), ("7", "1")]
    orders = {code_stress.changed(data, ";", "shuffle", s, [["months"]]) for s in range(20)}
    assert len(orders) > 3
    half = code_stress.changed("é,x\n1,2\n3,4\n5,6\n".encode("latin-1"), ",", "half", 0, [])
    assert half.startswith("é,x\n".encode("latin-1")) and half.count(b"\n") == 3


def test_outcomes_are_shuffled_as_the_question_needs():
    def sets(*estimates, groups=()):
        found = Result.model_validate(
            dict(
                status="answered",
                estimates=[dict(name="e", value=1, p=0.5, shuffle=s) for s in estimates],
                groups=[dict(label="g", n=1, where={c: "x"}) for c in groups],
            )
        )
        return code_checks.together(found, ["arm", "months", "died", "score", "age"])

    assert sets(["score"], ["age"]) == [["score"], ["age"]]
    assert sets(["months", "died"], ["died"]) == [["died", "months"]]
    # Moving the outcome together with its groups would leave the effect in place.
    assert sets(["score", "arm"], groups=["arm"]) == []
    assert sets(["sex"]) == [] and sets([]) == []


@pytest.mark.parametrize(
    "name, columns, tested",
    [
        (
            "Partial correlation of marker_a and marker_b, controlling for bmi",
            "marker_a marker_b",
            0,
        ),
        ("Correlation of the two markers", "marker_a marker_b", 0),
        ("Correlation of marker_a and marker_b", "marker_a", 1),
        ("Mean change, after minus before", "before after", 0),
        ("RMST difference to 24 months, B minus A", "months died", 1),
        ("AIC difference, Hill minus Michaelis-Menten", "velocity", 0),
        ("Share of total signal sum of squares residual", "signal", 0),
        ("Cross-validated calibration slope", "disease", 0),
        ("Share of signal variance due to dose", "signal", 1),
        ("Hazard ratio, B vs A adjusted for age", "months died", 1),
    ],
)
def test_only_effects_that_shuffling_removes_are_tested(name, columns, tested):
    # Columns move together, so an effect between them would stay in place. A model's fit is no effect.
    found = outcome(name=name, value=0.3, p=0.01, shuffle=columns.split())
    assert bool(code_checks.shuffled(found.estimates[0], found)) == bool(tested)


def test_the_limit_on_chance_effects():
    assert code_checks.most_by_chance(40, 0.05) == 8
    assert code_checks.most_by_chance(10, 0.05) == 5
    assert code_checks.most_by_chance(40, 0.2) == 17
    # Among many estimates, one reaches a given count by luck more often.
    assert code_checks.most_by_chance(40, 0.05, 23) == 10
    assert code_checks.most_by_chance(40, 0.05, 3) == 9


def estimate(value, low=None, high=None, p=None, null=0, name="Mean score, B minus A"):
    return Estimate(name=name, value=value, low=low, high=high, p=p, null=null)


@pytest.mark.parametrize(
    "mine, theirs, answer",
    [
        ((1.15, 0.5, 1.8), (1.21, 0.52, 1.9), ""),
        ((1.15, 0.5, 1.8), (-1.15, -1.8, -0.5), "opposite signs"),
        ((1.15, 0.5, 1.8), (1.9, 1.2, 2.6), "different values"),
        # Both are zero, give or take rounding.
        ((1.1e-16,), (3.2e-24,), ""),
        # Neither model finds extra variation. A large count still has to match.
        ((1.5e11, None, None, None, 0, "Dispersion theta"), (5.8e7,), ""),
        ((1.5e11, None, None, None, 0, "Total cells"), (5.8e7,), "different values"),
        # Two cross-validations with different random splits.
        ((0.654, 0.507, 0.79), (0.612, 0.469, 0.754), ""),
        # A standard deviation in place of a standard error.
        ((1.15, 0.5, 1.8), (1.15, -4.0, 6.3), "very different intervals"),
        ((1.15, None, None, 0.2), (1.16, None, None, 0.14), ""),
        ((1.15, None, None, 0.012), (1.16, None, None, 0.21), "different p-values"),
        ((0.42,), (42.0,), ""),
        ((3.75,), (3.8,), ""),
        ((3.75,), (4.4,), "different values"),
    ],
)
def test_two_programs_are_compared_by_their_uncertainty(mine, theirs, answer):
    assert code_checks.clash(estimate(*mine), estimate(*theirs)) == answer


@pytest.mark.parametrize(
    "mine, theirs, answer",
    [
        (0.0003, 0.00035, ""),
        (0.9997, 0.9996, ""),
        (0.0003, 0.3, "different probabilities"),
        (0.999, 0.6, "different probabilities"),
        (0.45, 0.48, ""),
    ],
)
def test_small_probabilities_are_not_compared_by_ratio(mine, theirs, answer):
    a, b = (estimate(v, name="Posterior probability of a rise", null=0.5) for v in (mine, theirs))
    assert code_checks.clash(a, b) == answer


def test_a_rank_statistic_counted_from_the_other_group_is_not_a_conflict():
    for p in (0.04, None):
        a, b = (estimate(v, p=p, name="Mann-Whitney U") for v in (285, 555))
        assert code_checks.clash(a, b) == ""


@pytest.mark.parametrize(
    "name, value, state",
    [
        ("Mean score, B minus A", 1.16, "agrees"),
        ("Mean score, A minus B", -1.16, "agrees"),
        ("Mean score, A minus B", 1.16, "conflict"),
        ("Mean score, B minus A", -1.16, "conflict"),
        ("Ratio of geometric means", 1.9, "unrelated"),
    ],
)
def test_a_built_in_result_catches_a_reversed_direction(name, value, state):
    reference = dict(
        method="Welch two-sample t-test of score by arm",
        name="B minus A",
        missing=["Bayesian"],
        value=1.15,
        low=0.5,
        high=1.8,
    )
    found = Result.model_validate(
        dict(status="answered", estimates=[dict(name=name, value=value, null=0)])
    )
    check = code_checks.compare_built_in(reference, found)
    assert bool(check["problems"]) == (state == "conflict")
    assert bool(check.get("skipped")) == (state == "unrelated")
    assert "leaves out “Bayesian” · B minus A 1.15 (0.5 to 1.8)." in check["note"]


def test_programs_that_keep_different_rows_disagree():
    def program(value, used):
        rows = [SimpleNamespace(file="in/a.csv", used=used)]
        return SimpleNamespace(estimates=[estimate(value, value - 3, value + 3)], rows=rows)

    # Two blank cells were counted as zero. The values are close, but the rows are not the same.
    check, _ = code_checks.compare(program(-3.2, 60), program(-2.9, 58))
    assert "used 60 rows of a.csv and a second program 58." in check["problems"][0]
    # Counting rows another way doesn't matter when the result is the same.
    check, _ = code_checks.compare(program(-3.2, 60), program(-3.2, 58))
    assert not check["problems"] and "a second program 58." in check["note"]
    assert not code_checks.compare(program(-3.2, 60), program(-2.9, 60))[0]["problems"]


def rerun(result, shuffled, same=None):
    """A report in which every shuffled copy gives these estimates."""
    first = [e.model_dump() for e in result.estimates]
    runs = [dict(kind="same", state="ok", estimates=same or first)] * 2
    runs += [
        dict(kind="half", state="ok", estimates=[{**e, "value": e["value"] * k} for e in first])
        for k in (0.9, 1.1, 1.2)
    ]
    runs += [dict(kind="shuffle", state="ok", estimates=shuffled)] * 40
    return json.dumps(dict(runs=runs)).encode()


def test_an_intercept_is_not_an_effect():
    # The model listed the score at age 0 as an effect. Scores run from about 20 to 80.
    data = b"score,age\n" + b"".join(b"%d,%d\n" % (20 + i, 30 + i % 9) for i in range(60))
    for null in (0, None):
        found = outcome(name="Score at age 0", value=41.3, low=35.8, high=52.3, null=null)
        copies = [dict(name="Score at age 0", value=44.0, low=38.0, high=51.0, p=1e-9)]
        *_, check = code_checks.read_repeats(rerun(found, copies), found, {"a.csv": data})
        assert check["skipped"] and not check["problems"]
    # The same numbers with no file to compare still count as an effect.
    *_, check = code_checks.read_repeats(rerun(found, copies), found)
    assert check["problems"]
    # A real difference that survives shuffling is flagged, inside the range of the scores or not.
    found = outcome(value=25.0)
    copies = [dict(name="Mean score, B minus A", value=-24.0, p=1e-9)]
    *_, check = code_checks.read_repeats(rerun(found, copies), found, {"a.csv": data})
    assert check["problems"]


def test_a_quantity_that_cannot_fall_below_its_null_is_judged_by_its_size():
    name = "Youden index J"
    found = outcome(name=name, value=0.39, low=0.28, high=0.55, p=None)
    # The best of many cutoffs is above zero even by chance, with an interval to match.
    sound = [dict(name=name, value=0.14, low=0.05, high=0.3)]
    *_, check = code_checks.read_repeats(rerun(found, sound), found)
    assert not check["problems"] and check["note"] == "The effect faded in shuffled copies."
    leaking = [dict(name=name, value=0.37, low=0.25, high=0.5)]
    *_, check = code_checks.read_repeats(rerun(found, leaking), found)
    assert "may leak into the prediction" in check["problems"][0]


def test_shuffling_does_not_test_a_poisson_model():
    found = outcome(name="Rate ratio", value=1.55, null=1)
    found.method = "Poisson regression with a log link"
    copies = [dict(name="Rate ratio", value=1.2, p=0.01)]
    *_, check = code_checks.read_repeats(rerun(found, copies), found)
    assert check["skipped"] and "Poisson" in check["note"]


def test_shuffling_does_not_test_equivalence():
    found = outcome(p=0.004)
    found.method = "Two one-sided tests (TOST) with a margin of 10 units"
    copies = [dict(name="Mean score, B minus A", value=0.4, p=0.006)]
    *_, check = code_checks.read_repeats(rerun(found, copies), found)
    assert check["skipped"] and "equivalence" in check["note"]


def test_the_sign_of_a_test_statistic_is_not_a_conflict():
    name = "F test, noncompetitive model against the full model"
    mine, theirs = (estimate(v, p=3e-17, null=None, name=name) for v in (217.3, -217.3))
    assert code_checks.clash(mine, theirs) == ""
    assert code_checks.clash(mine, estimate(0.4, p=0.53, name=name)) == "different p-values"
    # Without a p-value there is only the statistic to compare.
    assert code_checks.clash(estimate(217.3, name=name), estimate(1.2, name=name))
    # An effect that names its test still has a direction.
    for name in ("Mean difference (Welch t test), B minus A", "Hazard ratio, Wald z test"):
        a, b = (estimate(v, p=0.01, name=name) for v in (3.0, -3.0))
        assert code_checks.clash(a, b) == "opposite signs"


def test_a_list_of_top_results_is_matched_by_label():
    names = ["g78 difference (q=0.627)", "g56 difference (q=0.627)", "g9 difference (q=0.7)"]
    first = [
        dict(name=n, value=v, p=0.02, null=0) for n, v in zip(names, (0.6, -0.5, 1.0), strict=True)
    ]
    found = Result.model_validate(dict(status="answered", estimates=first))
    # Ties came back in another order, and one gene was replaced by another.
    again = [
        dict(name="g56 difference (q=0.627)", value=-0.5, p=0.02),
        dict(name="g78 difference (q=0.63)", value=0.6, p=0.02),
        dict(name="g244 difference (q=0.7)", value=0.4, p=0.02),
    ]
    check, *_ = code_checks.read_repeats(rerun(found, again, same=again), found)
    assert not check["problems"]
    assert "g9 difference (q=0.7) was not reported every time" in check["note"]


def test_a_small_difference_is_shown_without_failing():
    def program(value, low, high):
        found = [estimate(value, low, high, name="Hazard ratio", null=1)]
        return SimpleNamespace(estimates=found, rows=[])

    check, rows = code_checks.compare(program(0.90, 0.65, 1.26), program(0.83, 0.55, 1.25))
    assert not check["problems"] and rows[0]["differs"] == "slightly different"
    assert check["note"] == "1 of 1 estimates compared. 1 differs slightly. See the table below."
    check, rows = code_checks.compare(program(0.90, 0.65, 1.26), program(0.901, 0.65, 1.26))
    assert rows[0]["differs"] == ""


def test_a_p_value_is_compared_with_a_p_value():
    mine = estimate(0.882, p=0.668, name="F-test p-value for the variance ratio")
    for theirs in (estimate(0.6676, p=0.6676, name=mine.name), estimate(0.67, name=mine.name)):
        assert code_checks.clash(mine, theirs) == ""
    assert code_checks.clash(mine, estimate(0.001, name=mine.name)) == "different p-values"


def test_an_unreadable_report_is_not_a_pass():
    for raw in (b"{", b'{"runs": [{"kind": "same"}]}', b"\xff"):
        assert all(c["skipped"] for c in code_checks.read_repeats(raw, outcome()))


# In chat


def checked(**changes):
    base = result(**changes)
    base["estimates"][0]["shuffle"] = ["change"]
    return base


def report(value=3.0, p=0.0871, hits=2):
    def run(kind, v, p):
        e = dict(name="Mean change, B minus A", value=v, low=v - 4.2, high=v + 4.2, p=p)
        return dict(kind=kind, seed=1, state="ok", estimates=[e])

    runs = [run("same", value, p)] * 2 + [run("half", 1.0 + i, 0.5) for i in range(3)]
    runs += [run("shuffle", 0.1 * (i + 1), 0.01 if i < hits else 0.6) for i in range(40)]
    return json.dumps(dict(runs=runs)).encode()


def begin(d, second_program="print('second')", **options):
    """Ask, run the program and get to the point where the checks are queued."""
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.script += [program(second_program)] if second_program else []
    turn = Turn.objects.get(pk=d.ask(check=True, **options).json()["id"])
    d.step()
    d.run(checked(), files={"plot.png": png()})
    d.step()
    turn.refresh_from_db()
    return turn


def test_an_answer_is_shown_while_its_checks_run(desk):  # noqa: F811
    d = desk
    turn = begin(d)
    plan = turn.plan["generated"]
    assert (turn.status, turn.stage) == ("running", "Checking the answer · waiting for a worker")
    assert plan["prose"] == "B exceeded A by 3.0." and plan["label"] == "Generated code · checking"
    assert plan["passed"] is None and len(plan["attempts"]) == 1
    runs = {r.plan["purpose"]: r for r in turn.code_runs.all() if "purpose" in r.plan}
    assert set(runs) == {"repeat", "second"} and "second" in runs["second"].program
    # The second program's author sees the question and what to report, but no result.
    asked = d.sent[2][0]
    assert '"must_cover": ["Mann-Whitney"]' in asked and "Mean change, B minus A" in asked
    assert "print('hello')" not in asked and "0.0871" not in asked and "Welch" not in asked
    assert d.step() is None
    job = d.run(files={"checks.json": report()})
    assert [f["name"] for f in job["files"]] == ["trial.csv", "solvio_checks.json"]
    turn.refresh_from_db()
    assert turn.stage == "Checking the answer"
    # One check is back. The other still runs, so nothing is concluded.
    assert d.step()
    turn.refresh_from_db()
    assert turn.status == "running"
    d.run(result(estimates=[dict(name="Mean change, B minus A", value=3.1, low=-1, high=7)]),
          files={"plot.png": png()})  # fmt: skip
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert turn.status == "complete" and plan["passed"] and "checking" not in plan
    assert plan["label"] == "Generated code · checks passed"
    assert plan["second"]["rows"] == [
        dict(name="Mean change, B minus A", first="3 (-1.2 to 7.2)", second="3.1 (-1 to 7)",
             differs="")
    ]  # fmt: skip
    assert "**Also checked** · Gives the same numbers when run again." in turn.answer
    assert [c["stage"] for c in turn.usage] == ["code1", "code2", "codeCheck3"]
    listed = d.client.get(f"/api/code/analyses/{turn.pk}").json()["attempts"]
    assert [a["purpose"] for a in listed] == ["", "repeat", "second"]


def test_a_disagreement_or_a_false_effect_comes_first(desk):  # noqa: F811
    d = desk
    turn = begin(d)
    d.run(files={"checks.json": report(hits=20)})
    d.run(result(estimates=[dict(name="mean change, B minus A", value=-3, low=-7.2, high=1.2)]),
          files={"plot.png": png()})  # fmt: skip
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert turn.status == "complete" and plan["passed"] is False
    assert turn.answer.startswith("**Generated code · checks failed.**")
    assert "20 of 40 copies with a shuffled outcome still showed an effect" in turn.answer
    assert "this program gives 3 (-1.2 to 7.2). A second program gives -3" in turn.answer
    assert plan["second"]["rows"][0]["differs"] == "opposite signs"


def test_a_second_program_gets_corrected_then_given_up(desk):  # noqa: F811
    d = desk
    turn = begin(d)
    d.run(files={"checks.json": report()})
    for left in (2, 1):
        d.run(reason="error", stderr="KeyError: 'arm'")
        d.script = [program("print('again')")]
        d.step()
        assert f'"runs_left": {left}' in d.sent[-1][2]
    d.run(reason="error", stderr="KeyError: 'arm'")
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    # Its failure says nothing about the answer.
    assert turn.status == "complete" and plan["passed"] and "second" not in plan
    assert "It had no sound result after 3 runs." in turn.answer


@pytest.mark.parametrize("reply", [ProviderError("The model declined."), TimeoutError()])
def test_a_model_that_fails_does_not_cost_the_answer(desk, reply):  # noqa: F811
    d = desk
    d.script = [program(), final("B exceeded A by 3.0."), reply]
    turn = Turn.objects.get(pk=d.ask(check=True).json()["id"])
    d.step()
    d.run(checked(), files={"plot.png": png()})
    d.step()
    d.run(files={"checks.json": report()})
    d.step()
    turn.refresh_from_db()
    checks = {c["name"]: c for c in turn.plan["generated"]["checks"]}
    assert turn.status == "complete" and turn.plan["generated"]["passed"]
    assert checks[code_checks.SECOND]["skipped"]
    assert not checks[code_checks.SHUFFLE].get("skipped")


def test_stopping_the_checks_keeps_the_answer(desk, django_capture_on_commit_callbacks):  # noqa: F811
    d = desk
    turn = begin(d)
    d.run(files={"checks.json": report()})
    with django_capture_on_commit_callbacks(execute=True):
        assert d.client.post(f"/api/runs/{turn.pk}/stop").status_code == 200
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert turn.status == "complete" and plan["prose"] and plan["passed"]
    assert plan["label"] == "Generated code · partly checked"
    # What had finished still counts.
    assert "Finds no effect when the outcome is shuffled" in turn.answer.split("**Not tested**")[0]
    assert "Agrees with a second program: You stopped the checks." in turn.answer
    assert not CodeRun.objects.filter(state__in=("queued", "running")).exists()
    assert d.step() is None


def test_an_interrupted_check_keeps_the_answer(desk):  # noqa: F811
    d = desk
    turn = begin(d)
    CodeRun.objects.exclude(plan__purpose=None).update(state="failed", note="Lost.")
    Turn.objects.filter(pk=turn.pk).update(started=timezone.now() - timedelta(minutes=10))
    async_to_sync(worker.expire)()
    turn.refresh_from_db()
    assert turn.status == "complete" and turn.unread_since
    assert "The worker was interrupted." in turn.answer


def test_another_model_can_write_the_second_program(desk, monkeypatch, settings):  # noqa: F811
    d = desk
    second = replace(routes()["default"], id="other", model="second:cloud")
    settings.EXTRA_MODELS = {"other": second}
    pick = dict(route="other", version=routes()["other"].fingerprint)
    assert d.ask(check=True, second={**pick, "version": "0" * 64}).status_code == 409
    used = []
    before = worker.code_chat.generate

    async def generate(system, messages, **options):
        used.append(options["route"].id)
        async for chunk in before(system, messages, **options):
            yield chunk

    monkeypatch.setattr(worker.code_chat, "generate", generate)
    turn = begin(d, second=pick)
    assert used == ["default", "default", "other"]
    assert turn.reviewer["model"] == "second:cloud"


def test_a_built_in_result_is_kept_for_comparison(desk):  # noqa: F811
    d = desk
    reference = dict(
        method="Welch t-test of change by arm",
        name="A minus B",
        value=3.0,
        missing=["Mann-Whitney"],
    )
    assert d.ask(check=True, reference={**reference, "extra": 1}).status_code == 400
    turn = begin(d, reference=reference)
    d.run(files={"checks.json": report()})
    d.run(result(), files={"plot.png": png()})
    d.step()
    turn.refresh_from_db()
    # The program says B minus A is 3. The built-in method says A minus B is.
    assert turn.plan["generated"]["passed"] is False
    assert "Mean change, B minus A is 3, but A minus B is 3." in turn.answer
