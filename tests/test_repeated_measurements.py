"""Outcomes measured several times in one row, such as pain 1, 2 and 24 hours after surgery."""

import csv
import io
import json
import random
import subprocess
import sys
from types import SimpleNamespace

import pytest

from solvio import code_checks, code_stress
from solvio.code_contract import few, one_measurement, over_time, read_result

HOURS = [1, 2, 3, 4, 5, 6, 24, 48]
PAIN = [f"nrs_{h}h" for h in HOURS]

# Slope of the outcome over the visits, with one value for each person. Standard library only.
SLOPE = """
import csv, json, statistics as st
rows = list(csv.DictReader(open("in/trial.csv")))
names = [c for c in rows[0] if c.startswith("nrs_")]
x = [i - (len(names) - 1) / 2 for i in range(len(names))]
slopes = [sum(a * float(r[c]) for a, c in zip(x, names)) / sum(a * a for a in x) for r in rows]
"""
TREND = """
slopes = [s for s, r in zip(slopes, rows) if r["arm"] == "B"]
gap, se = st.mean(slopes), st.stdev(slopes) / len(slopes) ** 0.5
name = "Change in pain for each visit in group B"
"""
GROUPS = """
MORE
a, b = ([s for s, r in zip(slopes, rows) if r["arm"] == arm] for arm in "AB")
gap = st.mean(b) - st.mean(a)
se = (st.variance(a) / len(a) + st.variance(b) / len(b)) ** 0.5
name = "Difference in the change in pain, B minus A"
"""
END = """
p = 2 * (1 - st.NormalDist().cdf(abs(gap) / se))
json.dump({"status": "answered", "estimates": [
    {"name": name, "value": gap, "null": 0, "p": p, "shuffle": names}]}, open("out/result.json", "w"))
"""


def trial(people=60):
    pick = random.Random(3)
    out = io.StringIO()
    table = csv.writer(out)
    table.writerow(["id", "arm", *PAIN])
    for i in range(people):
        level, fall = pick.gauss(6, 1), 0.3 + 0.3 * (i % 2)
        table.writerow(
            [i, "AB"[i % 2], *(round(level - fall * v + pick.gauss(0, 0.6), 2) for v in range(8))]
        )
    return out.getvalue().encode()


def answer(shuffle, where=None):
    groups = [dict(label="g", n=10, where=where)] if where else []
    estimates = [dict(name="Difference", value=1, null=0, p=0.01, shuffle=shuffle)]
    return json.dumps(dict(status="answered", estimates=estimates, groups=groups)).encode()


def shuffle_check(folder, monkeypatch, code):
    """Run the real harness on this machine and read the shuffle check."""
    data = trial()
    for part in ("in", "out"):
        (folder / part).mkdir()
    (folder / "in/trial.csv").write_bytes(data)
    (folder / "program.py").write_text(code)
    subprocess.run([sys.executable, "program.py"], cwd=folder, check=True)
    files = {"trial.csv": data}
    result, problems = read_result((folder / "out/result.json").read_bytes(), files)
    assert not problems and result.estimates[0].p < 0.001
    run = SimpleNamespace(program=code, language="python")
    _, extra = code_checks.repeat_job(run, 1.0, dict(files=[dict(name="trial.csv")]), result, files)
    (folder / "in/solvio_checks.json").write_bytes(extra["solvio_checks.json"])
    monkeypatch.setitem(code_stress.COMMANDS, "python", ("program.py", [sys.executable]))
    monkeypatch.setenv("OMP_NUM_THREADS", "4")
    monkeypatch.chdir(folder)
    code_stress.main()
    return code_checks.read_repeats((folder / "out/checks.json").read_bytes(), result, files)[-1]


@pytest.mark.parametrize("last", [TREND, GROUPS.replace("MORE", "")])
def test_a_sound_program_passes(tmp_path, monkeypatch, last):
    found = shuffle_check(tmp_path, monkeypatch, SLOPE + last + END)
    assert not found["problems"] and not found.get("skipped")
    assert "shuffled copies" in found["note"]


def test_swapping_people_alone_leaves_the_fall_over_time(tmp_path, monkeypatch):
    """What a sound program would face without the change of places within each row."""
    monkeypatch.setattr(code_checks, "visits", lambda sets: [])
    found = shuffle_check(tmp_path, monkeypatch, SLOPE + TREND + END)
    assert "40 of 40 copies with a shuffled outcome" in found["problems"][0]


def test_a_program_that_counts_people_again_is_still_flagged(tmp_path, monkeypatch):
    more = "slopes, rows = slopes * 8, rows * 8"
    found = shuffle_check(tmp_path, monkeypatch, SLOPE + GROUPS.replace("MORE", more) + END)
    assert "copies with a shuffled outcome still showed an effect" in found["problems"][0]


@pytest.mark.parametrize(
    "names, one, timed",
    [
        (PAIN, 1, 1),
        (["hba1c_baseline", "hba1c_week4", "hba1c_week12"], 1, 1),
        (["Baseline weight", "Day 7 weight", "Day 14 weight"], 1, 1),
        (["bp_v1", "bp_v2", "bp_v3"], 1, 1),
        (["day0", "day7", "day14"], 1, 1),
        (["pain_month_3", "pain_month_6"], 1, 1),
        # Numbers alone can be markers, samples or visits.
        (["pain_1", "pain_2", "pain_3"], 1, 0),
        (["LX301", "LX302", "LX303"], 1, 0),
        (["T001", "T002", "T003"], 1, 0),
        (["TP53", "KRAS", "EGFR"], 0, 0),
        (["mood", "energy", "pain"], 0, 0),
        (["nrs_1h", "rescue_24h"], 0, 0),
        (["ctrl_1", "ctrl_2", "drug_1", "drug_2"], 0, 0),
        (["score"], 0, 0),
        (["pain_1h", "Pain_1h"], 0, 0),
        ([], 0, 0),
    ],
)
def test_one_measurement_is_told_from_its_names(names, one, timed):
    assert (one_measurement(names), over_time(names)) == (bool(one), bool(timed))


def test_all_times_of_one_measurement_can_be_named():
    read, problems = read_result(answer(PAIN), {"trial.csv": trial()})
    assert not problems and read.estimates[0].shuffle == PAIN
    assert few([f"glucose_day{i}" for i in range(60)])


@pytest.mark.parametrize(
    "names",
    [
        ["TP53", "KRAS", "EGFR", "MYC", "BRAF", "PTEN", "RB1"],
        ["mood", "energy", "stress", "focus", "appetite", "pain", "sleep"],
        [*PAIN, "rescue_dose"],
        [f"glucose_day{i}" for i in range(61)],
    ],
)
def test_many_features_are_still_refused(names):
    read, problems = read_result(answer(names))
    assert read is None and f"names {len(names)} columns. If many features" in problems[0]


def test_numbered_columns_need_a_person_in_each_row():
    names = [f"S{i}" for i in range(1, 13)]
    line = ",".join(["1"] * 12)
    genes = f"gene,{','.join(names)}\nTP53,{line}\n".encode()
    sheet = b"sample,arm\nS1,A\nS2,B\n"
    # The groups stand in the sample sheet, so a row of the other file is a gene.
    read, problems = read_result(answer(names, {"arm": "A"}), {"g.csv": genes, "s.csv": sheet})
    assert read is None and "names 12 numbered columns. If they are samples" in problems[0]
    people = f"arm,{','.join(names)}\nA,{line}\n".encode()
    assert read_result(answer(names, {"arm": "A"}), {"p.csv": people})[0]
    # A stored result is read again after its file has gone.
    assert read_result(answer(names))[0]


def test_only_named_times_change_places_within_a_row():
    markers = [f"LX{i}" for i in range(4)]
    assert code_checks.visits([[*PAIN, "rescue"]]) == [PAIN]
    assert code_checks.visits([markers, ["pain_1h", "pain_2h"], ["score"]]) == []


def test_values_stay_with_their_person_and_change_places_in_time():
    data = trial(12)
    new = code_stress.changed(data, ",", "shuffle", 5, [PAIN], visits=[PAIN])
    old, new = (list(csv.reader(io.StringIO(d.decode()))) for d in (data, new))
    assert new[0] == old[0] and [r[:2] for r in new] == [r[:2] for r in old]
    before, after = ([r[2:] for r in rows[1:]] for rows in (old, new))
    assert before != after and sorted(map(sorted, before)) == sorted(map(sorted, after))
    assert not any(r in before for r in after)
    half = code_stress.changed(data, ",", "half", 5, [PAIN], visits=[PAIN]).decode().split()
    assert len(half) == 7 and set(half) <= set(data.decode().split())


def test_a_person_who_left_early_has_no_later_values():
    data = b"id,d1,d2,d3,d4\n1,5,4,3,NA\n2,9,8,,\n3,1,2,3,4\n4,,6,7,5\n"
    names = ["d1", "d2", "d3", "d4"]
    for seed in range(10):
        new = code_stress.changed(data, ",", "shuffle", seed, [], visits=[names]).decode()
        a, b, c, d = (line.split(",")[1:] for line in new.split()[1:])
        assert sorted(a[:3]) == ["3", "4", "5"] and a[3] == "NA"
        assert sorted(b[:2]) == ["8", "9"] and b[2:] == ["", ""]
        assert sorted(c) == ["1", "2", "3", "4"] and d[0] == "" and sorted(d[1:]) == ["5", "6", "7"]
