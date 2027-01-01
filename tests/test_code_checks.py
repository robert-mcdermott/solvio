import csv
import io
import json
import random
import subprocess
import sys
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync
from django.utils import timezone

from solvio import code_checks, code_scales, code_stress, worker
from solvio.catalog import routes
from solvio.code_contract import Estimate, Group, Result, same_names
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
        # A large shift, so that two draws are never close enough to pass by chance.
        (
            1,
            "s = 1000 * random.random(); gap, low, high = gap + s, low + s, high + s",
            code_checks.REPEAT,
            "without a fixed seed",
        ),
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


def listed_groups(people, paired):
    """A list of samples. The first people have one in both groups, the others only one."""
    rows = [(p, g) for p in range(people) for g in ("drug", "none")[: 2 if p < paired else 1]]
    lines = [f"S{i},{g},P{p}" for i, (p, g) in enumerate(rows)]
    return {code_checks.GROUPS: ("sample,group,person\n" + "\n".join(lines) + "\n").encode()}


@pytest.mark.parametrize(
    ("people", "paired", "how"),
    [(4, 4, ""), (5, 5, "within"), (30, 30, "within"), (9, 1, "all"), (8, 6, ""), (30, 22, "all")],
)
def test_people_keep_their_own_samples_when_groups_are_shuffled(people, paired, how):
    files = listed_groups(people, paired)
    assert code_checks.swaps(files) == how
    result = Result.model_validate(
        dict(status="answered", estimates=[dict(name="Drug minus none", value=2, null=0, p=0.001,
                                                shuffle=["group"])])
    )  # fmt: skip
    run = SimpleNamespace(program="print()", language="python")
    plan = dict(files=[dict(name=code_checks.GROUPS)])
    _, extra = code_checks.repeat_job(run, 1.0, plan, result, files)
    spec = json.loads(extra["solvio_checks.json"])
    assert spec["runs"]["shuffle"] == (40 if how else 0)
    assert spec["files"][0].get("within") == ("person" if how == "within" else None)
    (*_, check) = code_checks.read_repeats(b'{"runs": []}', result, files)
    assert (f"Only {paired} people were measured in more" in check["note"]) == (not how)


def test_a_shuffle_within_people_leaves_everyone_with_the_same_samples():
    data = listed_groups(6, 6)[code_checks.GROUPS]
    seen = set()
    for seed in range(40):
        new = code_stress.changed(data, ",", "shuffle", seed, [["group"]], within="person")
        rows = list(csv.DictReader(io.StringIO(new.decode())))
        assert [r["sample"] for r in rows] == [f"S{i}" for i in range(12)]
        pairs = [(rows[i]["group"], rows[i + 1]["group"]) for i in range(0, 12, 2)]
        assert all(set(p) == {"drug", "none"} for p in pairs)
        seen.add(tuple(pairs))
    assert len(seen) > 20


def split(text):
    header, *rows = [line.split(",") for line in text.split()]
    return header, rows


def halved(tables, seed=0):
    """What is left of each file, by its first column."""
    how = code_checks.linked({n: split(t) for n, t in tables.items()})
    files = [dict(name=n, mark=",", shuffle=[], **how[n]) for n in tables]
    without = code_stress.left_out(files, seed)
    left = {}
    for f in files:
        data = tables[f["name"]].encode()
        if not f.get("whole"):
            data = code_stress.changed(data, ",", "half", seed, [], f.get("key"), without)
        left[f["name"]] = [r.split(",")[0] for r in data.decode().split()[1:]]
    return how, left


def test_people_are_left_out_if_the_gene_values_were_not_used():
    ids = [f"P{i}" for i in range(12)]
    tables = {
        "people.csv": "sample,died\n" + "\n".join(f"{p},{n % 2}" for n, p in enumerate(ids)),
        "groups.csv": "sample,group\n" + "\n".join(f"{p},g{n // 6}" for n, p in enumerate(ids)),
        "values.csv": "gene," + ",".join(ids) + "\nEGFR" + ",7" * 12 + "\nKRAS" + ",8" * 12,
    }
    split_up = {n: split(t) for n, t in tables.items()}

    def reported(*names):
        rows = [dict(file=f"in/{n}", read=12, used=12) for n in names]
        return Result.model_validate(dict(status="answered", estimates=[], rows=rows))

    used, both = reported("people.csv"), reported("people.csv", "values.csv")
    unused = code_checks.idle(used, ["people.csv", "values.csv"])
    assert unused == {"values.csv"} and not code_checks.idle(both, ["people.csv", "values.csv"])
    # Nothing can be said of a program that reports no rows.
    assert not code_checks.idle(reported(), tables)
    how = code_checks.linked(split_up, unused)
    assert how["values.csv"] == {"whole": True}
    assert how["people.csv"] == how["groups.csv"] == {"key": "sample"}
    # A question about the genes still keeps the sheet of their samples whole.
    how = code_checks.linked(split_up)
    assert how["people.csv"] == how["groups.csv"] == {"whole": True} and not how["values.csv"]


@pytest.mark.parametrize(("used", "skipped"), [(["people.csv"], False), ([], True)])
def test_a_check_that_left_nobody_out_has_not_passed(used, skipped):
    ids = [f"P{i}" for i in range(12)]
    files = {
        "people.csv": "sample,died\n" + "\n".join(f"{p},{n % 2}" for n, p in enumerate(ids)),
        "values.csv": "gene," + ",".join(ids) + "\nBAP1" + ",7" * 12 + "\nTP53" + ",8" * 12,
    }
    ratios = [dict(name=n, value=2.0, low=1.3, high=3.1) for n in ("BAP1-only tumors", "BAP1")]
    rows = [dict(file=n, read=12, used=12) for n in used]
    result = Result.model_validate(dict(status="answered", estimates=ratios, rows=rows))
    runs = [dict(kind="half", state="ok", estimates=[{**r, "p": None} for r in ratios])] * 3
    raw, files = json.dumps(dict(runs=runs)).encode(), {n: t.encode() for n, t in files.items()}
    check = code_checks.read_repeats(raw, result, files)[1]
    assert bool(check.get("skipped")) == skipped
    # Left out half of the people, and a number stayed the same: it may be typed in.
    assert bool(check["problems"]) != skipped


def test_files_that_belong_together_still_match_when_halved(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "in").mkdir()
    ids = [f"P{i}" for i in range(12)]
    genes = "gene," + ",".join(ids) + "\n" + "\n".join(f"g{g}" + ",7" * 12 for g in range(30))
    # Another order, as sample sheets often have.
    sheet = "sample,arm\n" + "\n".join(f"{p},{'AB'[i % 2]}" for i, p in enumerate(ids[::-1]))
    visits = "row,Sample\n" + "\n".join(f"{i},{p}" for i, p in enumerate(ids * 2))
    other = "site,rain\n" + "\n".join(f"s{i},{i}" for i in range(10))
    for name, text in dict(genes=genes, sheet=sheet, visits=visits, other=other).items():
        (tmp_path / "in" / name).write_text(text)

    files = {"genes.csv": genes, "sheet.csv": sheet, "visits.csv": visits}
    files = {name: text.encode() for name, text in files.items()}
    assert code_checks.by_feature(files) == {"genes.csv"}
    del files["sheet.csv"], files["visits.csv"]
    assert code_checks.by_feature(files) == code_checks.by_feature(None) == set()

    # The columns of the count table are the samples of the sheet, so only genes are left out.
    how, left = halved(dict(genes=genes, sheet=sheet))
    assert how == {"genes": {}, "sheet": {"whole": True}}
    assert len(left["genes"]) == 15 and left["sheet"] == ids[::-1]

    # Both files name the patients, so the same patients leave both.
    how, left = halved(dict(sheet=sheet, visits=visits, other=other))
    assert how == {"sheet": {"key": "sample"}, "visits": {"key": "Sample"}, "other": {}}
    kept = {ids[int(i) % 12] for i in left["visits"]}
    assert kept == set(left["sheet"]) and len(kept) == 6 and len(left["visits"]) == 12
    assert len(left["other"]) == 5
    assert (
        len({tuple(halved(dict(sheet=sheet, visits=visits), s)[1]["sheet"]) for s in range(5)}) > 2
    )


def test_programs_that_share_a_folder_run_one_at_a_time():
    def alone(text):
        run = SimpleNamespace(program=text, language="python")
        plan = dict(files=[dict(name="trial.csv")])
        _, extra = code_checks.repeat_job(run, 1.0, plan, outcome(), {"trial.csv": trial()})
        return json.loads(extra["solvio_checks.json"])["alone"]

    assert alone("open('/tmp/genes.txt', 'w')") and not alone("open('genes.txt', 'w')")


def test_fold_enrichment_may_move_with_the_gene_list():
    def fold(value):
        return Estimate(name="Up, fold enrichment, response to virus", value=value, p=1e-40, null=1)

    assert code_checks.clash(fold(24.6), fold(19.0)) == ""
    assert code_checks.clash(fold(24.6), fold(6.0)) == "different values"


def test_tiny_shares_match_and_nothing_seen_may_stay_nothing():
    def linked_to(value, p):
        return Estimate(name="Share of PC1 linked to condition", value=value, p=p, unit="%")

    assert code_checks.clash(linked_to(0.0003, 0.979), linked_to(0.00008, 0.988)) == ""
    assert code_checks.clash(linked_to(99.2, 0.001), linked_to(61.0, 0.001)) == "different values"

    none = Estimate(name="Observed over expected, Hypoxia", value=0, p=1, null=1)
    name = "Observed over expected, Lipid uptake"
    result = SimpleNamespace(estimates=[none, Estimate(name=name, value=9, p=0.001, null=1)])
    half = [none, Estimate(name=name, value=7, p=0.02, null=1)]
    assert not code_checks.depends([half] * 3, result)["problems"]
    # A value that was seen and never moves is still a fault.
    problems = code_checks.depends([result.estimates] * 3, result)["problems"]
    assert len(problems) == 1 and "Lipid uptake stayed at 9" in problems[0]


@pytest.mark.parametrize(
    "name, value, stays",
    [
        ("Interaction arm x sex, Holm-adjusted p (6 tests)", 1, True),
        ("BH-adjusted p-value, arm by region", 1, True),
        ("Interaction arm x sex, Holm-adjusted p (6 tests)", 0.36, False),
        ("Odds ratio, coaching vs leaflet", 1, False),
        ("p53 level, treated over control", 1, False),
    ],
)
def test_a_corrected_p_value_may_stay_at_one(name, value, stays):
    """Correcting for many tests stops at 1, also when half of the rows are gone."""
    known = Estimate(name=name, value=value, p=value)
    moves = [Estimate(name="Difference", value=v, low=v - 1, high=v + 1) for v in (2, 2.6)]
    result = SimpleNamespace(estimates=[known, moves[0]])
    problems = code_checks.depends([[known, moves[1]]] * 3, result)["problems"]
    assert (not problems) == stays


def test_a_number_from_the_sample_sheet_alone_may_stay():
    def seen(fisher, share):
        return [
            Estimate(name="Treatment against batch", value=fisher, p=fisher),
            Estimate(name="Variance of PC1", value=share, p=share / 100),
        ]

    result = Result(status="answered", estimates=seen(0.0079, 23.8))
    halves = [seen(0.0079, 25.1), seen(0.0079, 22.4)]
    # Only genes were removed. The sheet with treatment and batch kept its rows.
    found = code_checks.depends(halves, result, ["samples.csv"])
    assert not found["problems"] and "nothing but samples.csv was used" in found["note"]
    assert "Not tested: Treatment against batch stayed the same" in found["note"]
    # Without a sheet that stayed whole, or when nothing moves, it is still a fault.
    assert code_checks.depends(halves, result)["problems"]
    assert (
        len(code_checks.depends([result.estimates] * 2, result, ["samples.csv"])["problems"]) == 2
    )

    ids = [f"P{i}" for i in range(12)]
    genes = "gene," + ",".join(ids) + "\n" + "\n".join(f"g{g}" + ",7" * 12 for g in range(30))
    sheet = "sample,arm\n" + "\n".join(f"{p},{'AB'[i % 2]}" for i, p in enumerate(ids))
    files = {"genes.csv": genes.encode(), "samples.csv": sheet.encode()}
    runs = [
        dict(
            kind=kind,
            state="ok",
            estimates=[e.model_dump(include={"name", "value", "p"}) for e in s],
        )
        for kind, s in [("half", h) for h in halves]
    ]
    raw = json.dumps(dict(runs=runs)).encode()
    named = {c["name"]: c for c in code_checks.read_repeats(raw, result, files)}
    assert not named[code_checks.DEPENDS]["problems"]
    named = {c["name"]: c for c in code_checks.read_repeats(raw, result)}
    assert named[code_checks.DEPENDS]["problems"]


def test_a_ratio_is_not_a_number_of_features():
    def is_count(name, value, **more):
        return code_checks.counted(Estimate(name=name, value=value, **more))

    assert is_count("Genes that differ at a 5% false discovery rate", 154, null=0, p=0.001)
    assert not is_count("Genes higher in treated, fold enrichment, response to virus", 2, null=1)
    assert not is_count("Genes higher in treated, fold enrichment, response to virus", 2)
    assert not is_count("Percentage of genes that differ", 5)
    assert not is_count("Genes that differ, mean number per copy", 2.5)
    # Here the ratio is a cut-off, and the number still counts genes.
    for name in (
        "Proteins with absolute log2 fold change of at least 1 and FDR < 0.05",
        "Genes with FDR < 0.05 and |log2 fold change| >= 1, inhibitor vs DMSO",
        "Genes with FDR < 0.05 at any fold change",
    ):
        assert is_count(name, 17, null=0, p=1e-9)
        first, second = Estimate(name=name, value=17), Estimate(name=name, value=16)
        assert not code_checks.clash(first, second)
    assert not is_count("IL6 gene, log2 fold change, higher in treated", 2, null=0)
    # Half of them agree by chance, so shuffling shouldn't bring this down to none.
    assert not is_count("Genes higher or lower in both batches alike", 120, null=120, p=1.0)


def test_a_number_of_features_is_checked_by_its_size():
    def number(value, **more):
        name = more.pop("name", "Genes up in treated at a 5% false discovery rate")
        return Estimate(name=name, value=value, **more)

    assert code_checks.counted(number(91)) and code_checks.counted(number(0))
    assert code_checks.counted(
        number(48, name="Higher in treated", how="Of the genes that differ.")
    )
    assert not code_checks.counted(number(1.5))
    assert not code_checks.counted(number(3, name="IL6, log2 fold change, treated minus control"))
    # Sound methods draw the line in different places. Separate t-tests miss nearly everything.
    assert code_checks.clash(number(154, p=1e-9), number(173)) == ""
    assert code_checks.clash(number(0, p=0.6), number(1, p=0.04)) == ""
    assert code_checks.clash(number(89), number(4)) == "different values"

    result = Result.model_validate(
        dict(status="answered", estimates=[dict(number(91), shuffle=["arm"])])
    )
    e = result.estimates[0]
    assert code_checks.shuffled(e, result)

    def check(after):
        runs = [[Estimate(name=e.name, value=after(i))] for i in range(40)]
        return code_checks.no_effect(runs, [], 40, result, {})

    assert check(lambda i: 3 * (i == 7))["note"] == "The effect faded in shuffled copies."
    # Five of twelve small copies keep most labels, so a strong effect shows through in some.
    assert not check(lambda i: 60 * (i % 12 < 5))["problems"]
    assert "typically still gave 30" in check(lambda i: 30)["problems"][0]
    # A program that lists nothing when no gene passes has found none.
    few = [[Estimate(name=e.name, value=50)]] * 10 + [[None]] * 30
    assert code_checks.no_effect(few, [], 40, result, {})["note"].startswith("The effect faded")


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


DATED = """
import csv, json, statistics as st
from datetime import date
rows = list(csv.DictReader(open("in/trial.csv")))
time = [(date.fromisoformat(r["last_seen"]) - date.fromisoformat(r["diagnosed"])).days for r in rows]
marker = [float(r["marker"]) for r in rows]
r = st.correlation(marker, time)
half = 1.96 / len(rows) ** 0.5
json.dump(dict(status="answered", estimates=[dict(name="Link of the marker with survival", value=r,
    low=r - half, high=r + half, null=0, shuffle=["last_seen"])]), open("out/result.json", "w"))
"""


def cohort(rows=150):
    """Survival that has nothing to do with a marker, which rose over the years of diagnosis."""
    pick, lines = random.Random(3), ["patient,born,diagnosed,last_seen,marker"]
    for i in range(rows):
        start = date(2010, 1, 1) + timedelta(days=pick.randrange(3000))
        end = start + timedelta(days=pick.randrange(100, 900))
        marker = start.toordinal() / 1000 + pick.gauss(0, 1)
        lines.append(f"{i},{date(1950, 1, 1 + i % 28)},{start},{end},{marker:.2f}")
    return ("\n".join(lines) + "\n").encode()


def test_the_start_of_a_survival_time_moves_with_its_end(tmp_path, monkeypatch):
    for name in "ab":
        (tmp_path / name).mkdir()
    check = repeats(tmp_path / "a", monkeypatch, DATED, data=cohort())[code_checks.SHUFFLE]
    assert "shuffled copies showed an effect" in check["note"] and not check["problems"]
    # Without the start date, a sound program looks faulty.
    monkeypatch.setattr(code_checks, "dated", lambda *_: [])
    check = repeats(tmp_path / "b", monkeypatch, DATED, data=cohort())[code_checks.SHUFFLE]
    assert "still showed an effect" in check["problems"][0]


def test_which_dates_move_with_an_outcome():
    header = ["born", "first scan", "last_seen", "relapse", "unread", "marker", "died"]
    rows = [["1950-02-01", "03/04/2015", "2016-05-06", "", "2015-01-01", "1.5", "1"]] * 40
    program = 'd["born"]; d$first.scan; d.last_seen; d["relapse"]; d["marker"]; d["died"]'
    found = outcome(shuffle=["last_seen", "died"])
    dates = code_checks.dated(found, header, rows, program)
    assert dates == ["first scan", "last_seen"]
    assert code_checks.together(found, header, dates) == [["died", "first scan", "last_seen"]]
    # An outcome without a date moves alone.
    assert code_checks.together(outcome(shuffle=["marker"]), header, dates) == [["marker"]]
    # A date that defines the groups stays in place, or the effect would move with it.
    group = dict(label="g", n=1, where={"first scan": "03/04/2015"})
    split = found.model_copy(update=dict(groups=[Group.model_validate(group)]))
    assert code_checks.dated(split, header, rows, program) == ["last_seen"]


def test_an_effect_of_calendar_time_on_survival_is_not_tested():
    for name in ("Hazard ratio per calendar year", "Hazard ratio per year of diagnosis"):
        found = outcome(name=name, value=0.9, p=0.01, shuffle=["last_seen", "died"])
        assert not code_checks.shuffled(found.estimates[0], found)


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


def test_the_table_behind_confirmed_samples_may_be_left_aside():
    def program(value, chosen, table):
        rows = [
            SimpleNamespace(file="in/groups.csv", used=chosen),
            SimpleNamespace(file="in/GSE1_samples.csv", used=table),
        ]
        return SimpleNamespace(estimates=[estimate(value, value - 3, value + 3)], rows=rows)

    both = ("groups.csv", "GSE1_samples.csv")
    first = program(-3.2, 41, 0)
    check, _ = code_checks.compare(first, program(-2.9, 41, 41), confirmed=both)
    assert not check["problems"] and "samples.csv" not in check["note"]
    # Other samples are still found, and so is a program that ignored the confirmed ones.
    for other in (program(-2.9, 40, 40), program(-2.9, 0, 52)):
        check, _ = code_checks.compare(first, other, confirmed=both)
        assert "rows of groups.csv" in check["problems"][0]
    assert code_checks.compare(first, program(-2.9, 41, 41))[0]["problems"]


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
    # Two empty rows that one program drops move a value by far less than its uncertainty.
    check, _ = code_checks.compare(program(1.8, 8000), program(1.77, 7998))
    assert not check["problems"] and "a second program 7,998." in check["note"]
    # Programs leave out different numbers of genes with few counts, but not of patients.
    pair = program(-3.2, 9000), program(-2.9, 8200)
    assert code_checks.compare(*pair)[0]["problems"]
    check, _ = code_checks.compare(*pair, features={"a.csv"})
    assert not check["problems"] and "a second program 8,200." in check["note"]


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


def test_an_estimate_by_a_column_the_program_made_is_not_judged_by_shuffling():
    """Nothing was shuffled for it, so an effect that stays says nothing about the program."""
    data = {"a.csv": b"score,arm\n" + b"".join(b"%d,a\n" % i for i in range(60))}
    found = outcome(value=25.0)
    found.estimates[0].shuffle = ["is_population"]
    copies = [dict(name=found.estimates[0].name, value=24.0, p=1e-9)]
    *_, check = code_checks.read_repeats(rerun(found, copies), found, data)
    assert check["skipped"] and not check["problems"]
    assert "“is_population” is not a column of the file" in check["note"]
    # The file's own column is still judged.
    found.estimates[0].shuffle = ["score"]
    *_, check = code_checks.read_repeats(rerun(found, copies), found, data)
    assert check["problems"]


def test_a_passed_shuffle_check_names_what_it_did_not_cover():
    data = {"a.csv": b"score,arm\n" + b"".join(b"%d,a\n" % i for i in range(60))}
    found = outcome(value=25.0)
    main, side = found.estimates[0], found.estimates[0].model_copy(deep=True)
    main.name, main.shuffle = "Main result", ["Arm"]
    side.name, side.shuffle = "Side result", ["arm"]
    found.estimates.append(side)
    copies = [dict(name=main.name, value=24.0, p=1e-9), dict(name=side.name, value=0.2, p=0.6)]
    *_, check = code_checks.read_repeats(rerun(found, copies), found, data)
    assert not check["problems"] and not check.get("skipped")
    assert "nothing about “Main result”, because the file has no column “Arm”" in check["note"]
    assert "Side result" not in check["note"]


def test_a_number_of_clusters_must_match_exactly():
    def counted(n, **k):
        return outcome(name="Number of clusters supported", value=n, low=None, high=None, **k)

    # A p-value and a null of 1 used to allow any number close to the first.
    checks = code_checks.compare(counted(6, p=1e-9, null=1), counted(7, p=1e-9, null=1))
    assert checks[0]["problems"]
    checks = code_checks.compare(counted(6, p=1e-9), counted(6, p=0.01))
    assert not checks[0]["problems"]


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


def test_two_models_with_the_same_names_are_not_mixed_up():
    def program(*values, name="Features that differ"):
        found = [estimate(v, name=name) for v in values]
        return SimpleNamespace(estimates=found, rows=[])

    # With and without an adjustment, in the same order.
    check, rows = code_checks.compare(program(13, 114), program(13, 114))
    assert not check["problems"] and [r["second"] for r in rows] == ["13", "114"]
    check, _ = code_checks.compare(program(13, 114), program(13, 60))
    assert "gives 114" in check["problems"][0] and len(check["problems"]) == 1
    # It can't be known which of the two a single number belongs to.
    check, rows = code_checks.compare(program(13, 114), program(114))
    assert check["skipped"] and not rows
    check, _ = code_checks.compare(program(13), program(13, 13))
    assert not check["problems"] and not check.get("skipped")
    result = Result.model_validate(
        dict(status="answered", estimates=[dict(name=n, value=v) for n, v in (("A", 1), ("a", 2))])
    )
    assert "“A”: several estimates share a name" in same_names(result)[0]
    result.estimates[1].value = 1
    assert not same_names(result)


def test_a_small_difference_is_shown_without_failing():
    def program(value, low, high):
        found = [estimate(value, low, high, name="Hazard ratio", null=1)]
        return SimpleNamespace(estimates=found, rows=[])

    check, rows = code_checks.compare(program(0.90, 0.65, 1.26), program(0.83, 0.55, 1.25))
    assert not check["problems"] and rows[0]["differs"] == "slightly different"
    assert check["note"] == "1 of 1 estimates compared. 1 differs slightly. See the table below."
    check, rows = code_checks.compare(program(0.90, 0.65, 1.26), program(0.901, 0.65, 1.26))
    assert rows[0]["differs"] == ""


def test_a_number_about_the_method_is_shown_without_failing():
    def program(columns, ratio=2.13, used=512, name="Deaths per adjustment column"):
        found = [
            estimate(ratio, 1.47, 3.08, name="Hazard ratio, high CEA", null=1),
            estimate(columns, null=None, name=name),
        ]
        return SimpleNamespace(estimates=found, rows=[SimpleNamespace(file="a.csv", used=used)])

    # One program counts each level of a grouping and the other counts the grouping once.
    check, rows = code_checks.compare(program(222 / 9), program(222 / 7))
    assert not check["problems"] and rows[1]["differs"] == "counted differently"
    assert "count this differently: Deaths per adjustment column. It describes" in check["note"]
    check, rows = code_checks.compare(program(24.67), program(24.67))
    assert "differently" not in check["note"] and not rows[1]["differs"]
    # It can't hide a difference in a result, or in the data.
    check, _ = code_checks.compare(program(222 / 9), program(222 / 7, ratio=4))
    assert len(check["problems"]) == 1 and "Hazard ratio" in check["problems"][0]
    name = "Deaths in the adjusted model"
    check, _ = code_checks.compare(program(241, name=name), program(204, name=name))
    assert "gives 241" in check["problems"][0]
    # Different rows are only a problem if a result moved with them.
    check, _ = code_checks.compare(program(222 / 9), program(222 / 7, used=500))
    assert not check["problems"] and "used 512 rows" in check["note"]
    # If nothing else was asked for, it is the answer.
    alone = [SimpleNamespace(estimates=program(v).estimates[1:], rows=[]) for v in (24.7, 31.7)]
    assert code_checks.compare(*alone)[0]["problems"]


@pytest.mark.parametrize(
    "name, value, answer",
    [
        ("Events per parameter, interaction model", 4.67, True),
        ("Day-365 deaths per slope degree of freedom in the largest model", 12.7, True),
        ("EPV, adjusted model", 9.5, True),
        ("Point-correction bootstrap unusable draws", 101, True),
        ("Successful joint optimism bootstrap replicates", 1145, True),
        ("AUC: point optimism usable resamples", 2000, True),
        # These come from the data.
        ("Deaths, NLR per 1 SD of log, adjusted", 239, False),
        ("Deaths in multiple-imputation analysis", 280, False),
        ("Rows lost to blanks in covariates", 133, False),
        ("Cases per 1,000 person-years", 31, False),
        ("Events per patient", 2.4, False),
        ("Deaths per term birth", 0.02, False),
        ("Mean correlation between replicates used", 1, False),
        ("AUC, bootstrap excluded", 0.61, False),
        ("Bootstrap selection frequency, arm x sex", 0.03, False),
    ],
)
def test_which_numbers_are_about_the_method(name, value, answer):
    plain = Estimate(name=name, value=value)
    assert code_checks.about_the_method(plain) == answer
    # With an interval, a p-value or an outcome to shuffle, it is a result.
    for more in (dict(low=0, high=5000), dict(p=0.2), dict(shuffle=["died"])):
        assert not code_checks.about_the_method(Estimate(name=name, value=value, **more))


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
    assert {a["model"] for a in listed} == {turn.model}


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


@pytest.mark.parametrize("corrected", [True, False])
def test_a_second_program_is_asked_once_about_logging_twice(desk, monkeypatch, corrected):  # noqa: F811
    monkeypatch.setattr(
        code_scales, "advice", lambda text, _: ["Logged already."] * ("log2(" in text)
    )
    d = desk
    turn = begin(d, "fit(np.log2(d))")
    d.run(files={"checks.json": report()})
    tiny = result(estimates=[dict(name="Mean change, B minus A", value=0.2, low=0.1, high=0.3)])
    d.run(tiny, files={"plot.png": png()})
    d.script = [program("fit(d)" if corrected else "fit(np.log2(d + 0))")]
    d.step()
    assert "Logged already." in d.sent[-1][2]
    right = result(estimates=[dict(name="Mean change, B minus A", value=3.1, low=-1, high=7)])
    d.run(right if corrected else tiny, files={"plot.png": png()})
    d.step()
    turn.refresh_from_db()
    # It isn't asked again, and its last program is the one that counts.
    assert turn.status == "complete" and turn.plan["generated"]["passed"] is corrected
    assert not d.script


def test_a_disagreement_says_if_only_the_second_program_removed_duplicates(desk):  # noqa: F811
    d = desk
    turn = begin(d)
    d.run(files={"checks.json": report()})
    other = checked(files=[])
    other["rows"][0]["excluded"] = [dict(reason="duplicate rows", n=1)]
    other["estimates"][0].update(value=30.0, low=25.0, high=35.0, p=0.0001)
    d.run(other)
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    problems = next(c for c in plan["checks"] if c["name"] == code_checks.SECOND)["problems"]
    assert problems[-1].startswith("Only the second program removed 1 row of trial.csv")
    # The warning is about the rows of the answer itself.
    assert not any(c.get("warning") for c in plan["checks"])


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


def test_genes_that_rise_are_part_of_those_that_differ():
    """With few donors, two sound programs draw the line in different places."""

    def program(total, up, down):
        estimates = [
            dict(name="Genes that differ at a 5% false discovery rate", value=total, p=0.003),
            dict(name="Higher in smokers", value=up, how="Of the genes that differ."),
            dict(name="Lower in smokers", value=down, how="Of the genes that differ."),
        ]
        return Result.model_validate(dict(status="answered", estimates=estimates))

    def named(first, second):
        return [
            r["name"]
            for r in code_checks.compare(first, second)[1]
            if r.get("differs") == "different values"
        ]

    assert not named(program(21, 12, 9), program(13, 10, 3))
    assert named(program(21, 12, 9), program(3, 3, 0)) == [
        "Genes that differ at a 5% false discovery rate",
        "Higher in smokers",
        "Lower in smokers",
    ]
    assert named(program(400, 390, 10), program(380, 190, 190)) == [
        "Higher in smokers",
        "Lower in smokers",
    ]


def test_a_number_of_genes_close_to_the_cut_off_is_no_conflict_if_the_genes_agree():
    def program(total, up, change=2.0, p=1e-6):
        estimates = [
            dict(name="Genes that differ at a 5% false discovery rate", value=total, p=p),
            dict(name="Higher in smokers", value=up, how="Of the genes that differ."),
        ]
        estimates += [
            dict(
                name=f"{gene}, log2 fold change", value=change, low=change - 0.5, high=change + 0.5
            )
            for gene in ("ALDH3A1", "AKR1C1", "AKR1C2")
        ]
        return Result.model_validate(dict(status="answered", estimates=estimates))

    check, rows = code_checks.compare(program(19, 14), program(8, 4))
    assert not check["problems"] and "draw the line in different places" in check["note"]
    assert "(19 and 8)" in check["note"] and "(14 and 4)" in check["note"]
    assert [r["differs"] for r in rows[:2]] == ["counted differently"] * 2
    # The genes disagree, one program finds nothing, or the numbers are far apart.
    assert code_checks.compare(program(19, 14), program(8, 4, change=-1))[0]["problems"]
    assert code_checks.compare(program(19, 14), program(7, 4, p=0.4))[0]["problems"]
    assert code_checks.compare(program(89, 50), program(4, 4))[0]["problems"]
