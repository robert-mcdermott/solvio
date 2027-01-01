"""Shuffling a table that has a row for each gene and names the groups only in its columns."""

import csv
import io
import json
import random
import subprocess
import sys
from types import SimpleNamespace

import pytest

from solvio import code_checks, code_stress
from solvio.code_contract import Result

NAMES = [*(f"ctrl_{i}" for i in range(1, 7)), *(f"drug_{i}" for i in range(1, 7))]
NAME = "Genes that differ at a 5% false discovery rate"

# Welch's t with a normal approximation and Bonferroni's correction. Standard library only.
WORK = """
import csv, json, statistics as st
rows = list(csv.reader(open("in/genes.csv")))
header, rows = rows[0], rows[1:]
FIND
found = []
for row in rows:
    a, b = [float(row[i]) for i in first], [float(row[i]) for i in second]
    CHANGE
    se = (st.variance(a) / len(a) + st.variance(b) / len(b)) ** 0.5
    found.append(2 * (1 - st.NormalDist().cdf(abs(st.mean(b) - st.mean(a)) / se)))
n = sum(p * len(found) < 0.0005 for p in found)
json.dump({"status": "answered", "estimates": [
    {"name": "Genes that differ at a 5% false discovery rate", "value": n, "null": 0, "p": min(found)}
]}, open("out/result.json", "w"))
"""
BY_NAME = """first = [i for i, c in enumerate(header) if c.startswith("ctrl")]
second = [i for i, c in enumerate(header) if c.startswith("drug")]"""
BY_PLACE = "first, second = range(2, 8), range(8, 14)"


def genes(names=NAMES, rows=200, changed=30, extra=("length",)):
    pick = random.Random(2)
    out = io.StringIO()
    table = csv.writer(out)
    table.writerow(["gene", *extra, *names])
    for g in range(rows):
        half = len(names) // 2
        values = [
            round(pick.gauss(8 + 4 * (g < changed and i >= half), 0.5), 3)
            for i in range(len(names))
        ]
        table.writerow([f"g{g}", *(900 + g for _ in extra), *values])
    return out.getvalue().encode()


def outcome(sizes=(6, 6), where=None, **changes):
    first = dict(name=NAME, value=30, null=0, p=1e-9)
    groups = [dict(label=f"group {i}", where=where or {}, n=n) for i, n in enumerate(sizes)]
    return Result.model_validate(
        dict(status="answered", estimates=[{**first, **changes}], groups=groups)
    )


def places(result, *files):
    return code_checks.swapped(result, {f"{i}.csv": data for i, data in enumerate(files)})[1]


def check(folder, monkeypatch, find, change=""):
    """Run the real harness on this machine and read the check."""
    data, code = genes(), WORK.replace("FIND", find).replace("CHANGE", change)
    for part in ("in", "out"):
        (folder / part).mkdir()
    (folder / "in/genes.csv").write_bytes(data)
    (folder / "program.py").write_text(code)
    subprocess.run([sys.executable, "program.py"], cwd=folder, check=True)
    result = outcome(**json.loads((folder / "out/result.json").read_text())["estimates"][0])
    files = {"genes.csv": data}
    _, extra = code_checks.repeat_job(
        SimpleNamespace(program=code, language="python"),
        1.0,
        dict(files=[dict(name="genes.csv")]),
        result,
        files,
    )
    (folder / "in/solvio_checks.json").write_bytes(extra["solvio_checks.json"])
    monkeypatch.setitem(code_stress.COMMANDS, "python", ("program.py", [sys.executable]))
    monkeypatch.setenv("OMP_NUM_THREADS", "4")
    monkeypatch.chdir(folder)
    code_stress.main()
    *_, found = code_checks.read_repeats((folder / "out/checks.json").read_bytes(), result, files)
    return result.estimates[0].value, found


@pytest.mark.parametrize("find", [BY_NAME, BY_PLACE])
def test_a_sound_comparison_passes(tmp_path, monkeypatch, find):
    value, found = check(tmp_path, monkeypatch, find)
    assert value >= 30 and not found["problems"] and not found.get("skipped")
    assert found["note"] == "The effect faded when samples swapped places between the groups."


def test_a_comparison_that_ignores_the_groups_is_flagged(tmp_path, monkeypatch):
    # Sorted values always differ between the lower and the upper half.
    sort = "a, b = sorted(a + b)[:6], sorted(a + b)[6:]"
    _, found = check(tmp_path, monkeypatch, BY_NAME, sort)
    assert "typically still gave" in found["problems"][0]


def test_whole_samples_swap_places_and_everything_else_stays():
    data = genes(rows=20)
    new = code_stress.changed(data, ",", "shuffle", 3, [], samples=list(range(2, 14)))
    old, new = (list(csv.reader(io.StringIO(d.decode()))) for d in (data, new))
    assert new[0] == old[0] and [r[:2] for r in new] == [r[:2] for r in old]
    before, after = (list(zip(*(r[2:] for r in rows[1:]), strict=True)) for rows in (old, new))
    assert before != after and sorted(before) == sorted(after)


@pytest.mark.parametrize(
    "names, sizes",
    [
        (NAMES, (6, 6)),
        # Some programs list each group twice, or the number of genes as a group.
        (NAMES, (6, 6, 6, 6, 200)),
        ([f"S{i}" for i in range(1, 13)], (6, 6)),
        ([f"P{i}_{when}" for when in ("before", "after") for i in range(1, 7)], (6, 6)),
        ([f"dose{d}_rep{i}" for d in (0, 10) for i in range(1, 7)], (6, 6)),
        ([*(f"wt{i}" for i in range(1, 5)), *(f"ko{i}" for i in range(1, 9))], (4, 8)),
    ],
)
def test_sample_columns_are_found_by_name_and_group_size(names, sizes):
    assert places(outcome(sizes), genes(names)) == list(range(2, 14))


def test_other_layouts_are_left_alone():
    data = genes()
    assert places(outcome(), data)
    # Another file could hold results of an earlier step, which wouldn't change.
    assert not places(outcome(), data, b"gene,p\ng1,0.01\n")
    # The groups are in a column, or the outcome can be shuffled as usual.
    assert not places(outcome(where={"gene": "g1"}), data)
    assert not places(outcome(shuffle=["length"]), data)
    # Sizes that don't match, groups that are too small, and names without numbers.
    assert not places(outcome((5, 5)), data)
    assert not places(outcome((2, 2)), genes([f"{g}_{i}" for g in "ab" for i in (1, 2)]))
    assert not places(outcome(), genes(list("abcdefghijkl")))
    # A row for each sample and a column for each gene.
    assert not places(outcome(), genes([f"g{i}" for i in range(12)], rows=12, changed=0))
    # Descriptive numbers, and results without a test.
    assert not places(outcome(name="Median library size"), data)
    assert not places(outcome(p=None), data)


def test_a_result_about_one_gene_need_not_change_when_others_are_removed():
    files = {"genes.csv": genes()}
    one = dict(name="g7, log2 fold change, drug minus control", value=1.2, low=0.8, high=1.6)
    many = dict(name="Median fold change", value=0.4, low=0.2, high=0.6)

    def depends(*estimates, moved=()):
        result = Result.model_validate(dict(status="answered", estimates=list(estimates)))
        half = [
            {**e, "value": e["value"] * 1.3} if e["name"] in moved else e
            for e in result.model_dump()["estimates"]
        ]
        half = [{k: e[k] for k in ("name", "value", "low", "high", "p")} for e in half]
        runs = [dict(kind="half", state="ok", estimates=half)] * 3
        raw = json.dumps(dict(runs=runs)).encode()
        return code_checks.read_repeats(raw, result, files)[1]

    check = depends(one)
    assert check["skipped"] and "about one row" in check["note"]
    check = depends(one, many, moved=[many["name"]])
    assert not check["problems"] and "Not tested: g7, log2 fold change" in check["note"]
    # A summary of all genes that never changes is still flagged.
    check = depends(one, many)
    assert len(check["problems"]) == 1 and "Median fold change stayed" in check["problems"][0]
    # A few genes can have a second row or no name.
    rows = [[str(i), f"g{i}"] for i in range(40)] + [["40", "g3"], ["41", ""]]
    study = {"values.csv": (["gene_id", "gene"], rows)}
    for name, found in (("Mean change, g7", {0}), ("Mean change, g3", set()), ("Mean", set())):
        assert code_checks.about_one_row(outcome(name=name), study) == found
    # In a column of groups, a name that stands there once is no row of its own.
    arms = {"a.csv": (["arm"], [["drug"]] * 9 + [["placebo"]])}
    assert not code_checks.about_one_row(outcome(name="Change, drug minus placebo"), arms)
    # A number in a name is not the ID of a row.
    assert not code_checks.about_one_row(
        outcome(name="Change at week 12"), {"a.csv": (["id"], [["12"], ["13"]])}
    )


def test_a_group_column_that_the_program_made_is_no_obstacle():
    assert places(outcome(shuffle=["arm"], where={"arm": "drug"}), genes())
