"""Synthetic reader checks and optional independent numerical references from R."""

import io
import shutil
import subprocess

import h5py
import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from deploy.analysis.library import Unsupported
from deploy.analysis.stored import analyze, fit


def xlsx(rows, second=False):
    buf = io.BytesIO()
    book = openpyxl.Workbook()
    book.active.title = "Visit data"
    for row in rows:
        book.active.append(row)
    if second:
        book.create_sheet("Dictionary")
    book.create_sheet("Private").sheet_state = "hidden"
    book.save(buf)
    return buf


def test_sheet_inventory_and_summary():
    buf = xlsx([["age", "arm"], [23, "A"], [None, "B"], [27, "B"]], True)
    plan = dict(format="xlsx", field=None)
    assert [c["name"] for c in analyze(plan, [buf])["fields"]] == ["Visit data", "Dictionary"]
    for sheet in (None, "Private"):
        with pytest.raises(Unsupported, match="sheet"):
            analyze(dict(plan, field="age", sheet=sheet), [buf])
    stats = analyze(dict(plan, field="age", sheet="Visit data"), [buf])["stats"]
    assert stats["mean"] == 25 and stats["missing"] == 1


@pytest.mark.parametrize("value", ["=1+3", "#DIV/0!"])
def test_worksheet_rejects_formulas_and_errors(value):
    with pytest.raises(Unsupported, match="formula"):
        analyze(dict(format="xlsx", field="value"), [xlsx([["value"], [value]])])


def join(other):
    plan = dict(
        format="xlsx",
        field="y",
        method="correlation",
        predictors=["x"],
        key="id",
        other=dict(format="csv"),
    )
    buf = xlsx([["id", "y"], [1, 2], [2, 4], [3, None], [4, 7], [5, 11], [6, 8]])
    return analyze(plan, [buf, io.BytesIO(other)])["fit"]


def test_matched_rows_and_missingness():
    out = join(b"id,x\n5,5\n4,4\n3,3\n2,2\n1,1\n07,7\n")
    assert out["used"] == 4 and out["missing"] == 1
    assert out["left_only"] == out["right_only"] == 1
    assert out["terms"][0]["value"] > 0.95


@pytest.mark.parametrize(
    ("data", "error"),
    [
        (b"id,x\n1,8\n1,9\n", "key"),
        (b"id,x\n,7\n", "key"),
        (b"id,x\n01,1\n02,2\n", "align"),
        (b"id,x,y\n1,2,3\n", "ambiguous"),
    ],
)
def test_join_refuses_unsafe_matches(data, error):
    with pytest.raises(Unsupported, match=error):
        join(data)


def test_hdf5_and_parquet_agree():
    x = [1, 2, 3, 4, 5]
    y = [4, 7, float("nan"), 6, 11]
    buf, parquet = io.BytesIO(), io.BytesIO()
    with h5py.File(buf, "w") as f:
        f["x"] = x
        f["y"] = y
        f["different"] = x[:-1]
    pq.write_table(pa.table({"x": x, "y": y}), parquet)
    plan = dict(method="correlation", field="/y", predictors=["/x"], format="hdf5")
    actual = analyze(plan, [buf])["fit"]
    assert actual["missing"] == 1
    assert (
        actual
        == analyze(dict(plan, field="y", predictors=["x"], format="parquet"), [parquet])["fit"]
    )
    with pytest.raises(Unsupported, match="align"):
        analyze(dict(plan, field="/different"), [buf])


def test_degenerate_models_stop():
    for method, code, values in [
        ("groups", "groups", [(i, i % 3) for i in range(8)]),
        ("regression", "variation", [(i, i % 3, i % 3) for i in range(8)]),
        ("correlation", "perfect", [(i, i * 2) for i in range(8)]),
    ]:
        with pytest.raises(Unsupported, match=code):
            fit(method, ["y", "x", "z"][: len(values[0])], values, dict(missing=0))


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Optional independent check requires R")
def test_estimates_and_confidence_intervals_against_r():
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
        options(digits=16)
        x <- 1:20
        z <- x %% 3
        y <- 10 + x*1.5 + z*2 + (x %% 5) - 2
        m <- lm(y ~ x + z)
        a <- cor.test(x,y)
        b <- t.test(y[x %% 2 == 1],y[x %% 2 == 0])
        cat(coef(m)[1],summary(m)$r.squared,t(cbind(coef(m),confint(m))[-1,]),
            a$estimate,a$conf.int,b$estimate[1]-b$estimate[2],b$conf.int)
    """,
        ],
        text=True,
    )
    data = [(10 + x * 1.5 + x % 3 * 2 + x % 5 - 2, x, x % 3) for x in range(1, 21)]
    reg = fit("regression", ["y", "x", "z"], data, dict(missing=0))
    corr = fit("correlation", ["y", "x"], [(y, x) for y, x, z in data], dict(missing=0))
    groups = fit(
        "groups", ["y", "arm"], [(y, "B" if x % 2 else "A") for y, x, z in data], dict(missing=0)
    )
    actual = [reg["intercept"], reg["r2"]]
    for out in (reg, corr, groups):
        for term in out["terms"]:
            actual.extend(term[k] for k in ("value", "low", "high"))
    assert actual == pytest.approx([float(x) for x in reference.split()], rel=1e-9, abs=1e-10)


def test_discovery_checks_all_visible_sheets_and_returns_no_identifiers_or_cells():
    from solvio.library_contract import Plan, Result

    first = xlsx(
        [
            ["participant_id", "score"],
            ["secret1", 2],
            ["secret2", None],
            ["secret3", 9],
            ["secret4", 10],
        ],
        True,
    )
    second = io.BytesIO(
        b"participant_id,arm\nsecret3,blue\nsecret1,red\nsecret7,red\nsecret4,blue\n"
    )
    plan = Plan(
        format="xlsx",
        field=None,
        discover=True,
        size=len(first.getvalue()),
        sha256="b" * 64,
        other=dict(format="csv", size=len(second.getvalue()), sha256="a" * 64),
    )
    result = analyze(plan.model_dump(), [first, second])
    Result.model_validate(result).verify(plan)
    data = result["discovery"]
    assert data["links"] == [dict(left=0, right=2, key="participant_id", matched=3)]
    assert "secret" not in str(data) and "blue" not in str(data) and "Private" not in str(data)
    assert data["tables"][0]["columns"][1] == dict(name="score", kind="numeric", missing=1)
    assert data["tables"][1]["skipped"] == "label"
    assert data["tables"][2]["columns"][1]["kind"] == "binary"
    for bad in (dict(matched=5), dict(right=99), dict(key="score"), dict(left=2)):
        link = data["links"][0]
        with pytest.raises(ValueError):
            Result.model_validate(
                dict(result, discovery=dict(data, links=[dict(link, **bad)]))
            ).verify(plan)


@pytest.mark.parametrize("ids", ["a,b,c,c", "a,b,c,", "a,b,c,NA"])
def test_discovery_refuses_ambiguous_joins(ids):
    files = [
        io.BytesIO(
            ("id,age\n" + "".join(f"{v},{i}\n" for i, v in enumerate(items.split(",")))).encode()
        )
        for items in ("a,b,c,d", ids)
    ]
    data = analyze(dict(format="csv", field=None, discover=True, other=dict(format="csv")), files)[
        "discovery"
    ]
    assert data["links"] == []
    assert data["tables"][1]["columns"][0]["kind"] == "blocked_id"


def test_discovery_never_promotes_a_shared_measurement_to_key():
    def run(**kwargs):
        files = [io.BytesIO(b"age,value\n20,1\n21,2\n22,3\n23,4\n") for _ in range(2)]
        return analyze(
            dict(format="csv", field=None, discover=True, other=dict(format="csv"), **kwargs), files
        )["discovery"]

    assert not run()["links"]
    assert run(key="age")["links"][0]["matched"] == 4


def test_exact_panel_intersection_and_no_postbaseline_substitution():
    import json

    def data(followup=5):
        parent = ["participant_id,age,outcome"]
        labs = ["participant_id,week,marker"]
        visits = ["participant_id,week,score"]
        for i in range(35):
            pid = f"private-{i:03d}"
            parent.append(f"{pid},{i + 30},{(i * 7) % 11 + i}")
            if i == 34:
                continue
            for week in (0, 3, 9):
                if (i, week) != (0, 0):
                    value = (i % 8) if not week else followup + (i % 5) + week
                    labs.append(f"{pid},{week},{value}")
                if (i, week) != (1, 3):
                    score = "" if (i, week) == (2, 9) else str(week + 2 * i + (i % 5))
                    visits.append(f"{pid},{week},{score}")
        return [
            io.BytesIO(("\n".join([rows[0], *rows[:0:-1]]) + "\n").encode())
            for rows in [visits, parent, labs]
        ]

    specs = dict(format="csv", other=dict(format="csv"), additional=[dict(format="csv")])
    summary = analyze(dict(**specs, discover=True, field=None), data())["discovery"]
    assert summary["panel"] == dict(
        visit="week",
        key="participant_id",
        many=[0, 2],
        rows=[101, 35, 101],
        people=[34, 35, 34],
        matched=100,
        common=34,
        participants=34,
        baseline=33,
    )
    assert not summary["links"] and "private-" not in json.dumps(summary)
    design = dict(
        **specs,
        key="participant_id",
        visit="week",
        method="investigation",
        predictors=["marker", "age"],
        categorical=[],
    )
    repeated = dict(
        **design, unit="visit", field="score", participant="participant_id", family="repeated"
    )
    fit = analyze(repeated, data())["fit"]
    assert fit["panel"]["origins"] == [0, 2, 1] and fit["used"] == 99 and fit["missing"] == 1
    assert fit["investigation"]["diagnostics"]["participants"] == 34
    assert "private-" not in json.dumps(fit)
    with pytest.raises(Unsupported, match="ambiguous"):
        analyze(dict(design, unit="baseline", field="outcome"), data())
    baseline = dict(design, unit="baseline", field="outcome", predictors=["marker", "score"])
    fit = analyze(baseline, data())["fit"]
    assert fit["used"] == 33 and fit["panel"]["origins"] == [1, 2, 0]
    assert fit == analyze(baseline, data(50000))["fit"]
    for plan in (
        dict(repeated, field="outcome", predictors=["marker", "score"]),
        dict(design, unit="baseline", field="score"),
        dict(baseline, visit="day"),
    ):
        with pytest.raises(Unsupported, match="panel"):
            analyze(plan, data())


@pytest.mark.parametrize("bad", ["01,0,2", "01,0.0,2", "01,,3", ",1,2", "01, 3,2"])
def test_no_ambiguous_visit_or_positional_fallback(bad):
    def tables():
        return [
            io.BytesIO(b"patient_id,age\n01,50\n02,45\n"),
            io.BytesIO(f"patient_id,day,value\n01,0,1\n01,1,2\n{bad}\n".encode()),
        ]

    specs = dict(format="csv", other=dict(format="csv"))
    if bad in ("01,0,2", "01,0.0,2"):
        with pytest.raises(Unsupported, match="duplicate_visit"):
            analyze(dict(**specs, field=None, discover=True), tables())
        return
    profile = analyze(dict(**specs, field=None, discover=True), tables())["discovery"]
    assert not profile.get("panel") and not profile["links"]
    with pytest.raises(Unsupported):
        analyze(
            dict(
                **specs,
                field="value",
                unit="visit",
                visit="day",
                method="investigation",
                family="repeated",
                participant="patient_id",
                key="patient_id",
                predictors=["age"],
                categorical=[],
            ),
            tables(),
        )


def test_numeric_time_offsets_agree_across_workbook_and_text():
    specs = dict(format="xlsx", other=dict(format="csv"), additional=[dict(format="csv")])
    files = [
        xlsx([["patient_id", "week", "score"], ["01", 0, 2], ["01", 1.5, 4], ["02", 0, 3]]),
        io.BytesIO(b"patient_id,age\n01,40\n02,50\n"),
        io.BytesIO(b"patient_id,week,level\n02,0,1\n01,1.50,6\n01,0.0,2\n"),
    ]
    panel = analyze(dict(**specs, field=None, discover=True), files)["discovery"]["panel"]
    assert panel["matched"] == 3 and panel["participants"] == panel["baseline"] == 2


def test_one_record_with_visit_marker_cannot_be_broadcast_as_static():
    profile = analyze(
        dict(format="csv", other=dict(format="csv"), field=None, discover=True),
        [
            io.BytesIO(b"participant_id,day,score\n01,0,3\n01,1,4\n"),
            io.BytesIO(b"participant_id,day,lab\n01,1,88\n"),
        ],
    )["discovery"]
    assert not profile.get("panel") and not profile["links"]


def test_binary_clinical_outcome_counts_people_against_r():
    if not shutil.which("Rscript"):
        pytest.skip("Independent comparison requires R")
    subjects = ["person_id,age,readmission"]
    visits = ["person_id,day,marker"]
    for i in range(1, 121):
        subjects.append(f"{i},{25 + i % 31},{int(i % 7 < 3)}")
        visits.append(f"{i},0,{i % 11}")
        # Highly unbalanced follow-up, deliberately related to the outcome.
        if i % 7 < 3:
            visits.extend(f"{i},{j},{500 + j}" for j in range(1, 8))
    files = [io.BytesIO(("\n".join(rows) + "\n").encode()) for rows in (subjects, visits)]
    plan = dict(
        format="csv",
        other=dict(format="csv"),
        field="readmission",
        predictors=["marker", "age"],
        method="investigation",
        key="person_id",
        unit="baseline",
        visit="day",
        family="logistic",
        categorical=[],
    )
    fit = analyze(plan, files)["fit"]
    assert fit["used"] == 120 and fit["panel"]["matched"] > 400
    expected = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """i=1:120
        d=data.frame(age=25+i%%31,readmission=as.integer(i%%7<3),marker=i%%11)
        m=glm(readmission~marker+age, data=d, family=binomial())
        options(digits=16)
        cat(exp(coef(m)[2]), exp(confint.default(m)[2,]))""",
        ],
        text=True,
    )
    assert [fit["terms"][0][k] for k in ("value", "low", "high")] == pytest.approx(
        [float(v) for v in expected.split()], rel=1e-6
    )


def test_linked_labs_use_only_recent_records_within_person_and_audit_absences():
    import json

    def sources(ignored=999, unit="day"):
        outcomes = [f"participant_id,{unit},score"]
        patients = ["participant_id,age"]
        labs = [f"participant_id,{unit},marker"]
        for i in range(50):
            pid = f"private-{i:03d}"
            patients.append(f"{pid},{30 + (i * 11) % 37}")
            for j, day in enumerate((0, 2, 10, 25, 50)):
                marker = (i % 7) + ((i + 1) * max(1, j)) % 11
                if j != 1:
                    offset = 3 if j == 2 else 0
                    if i == 0 and day == 0:
                        # Both day zero and day two lack a prior record within the window.
                        labs.append(f"{pid},-4,{ignored}")
                        labs.append(f"{pid},3,{ignored}")
                    else:
                        labs.append(f"{pid},{day - offset},{marker}")
                score = "" if i % 5 == 0 and j == 4 else 3 * marker - (i % 7) * 6 + ((i + j) % 4)
                outcomes.append(f"{pid},{day},{score}")
            labs.append(f"{pid},51,{ignored}")
        return [
            io.BytesIO(("\n".join([rows[0], *rows[:0:-1]]) + "\n").encode())
            for rows in [outcomes, patients, labs]
        ]

    specs = dict(
        format="csv",
        other=dict(format="csv"),
        additional=[dict(format="csv")],
        window={"exposure": "marker", "days": 3},
    )
    plan = dict(
        **specs,
        unit="visit",
        field="score",
        method="investigation",
        family="repeated",
        participant="participant_id",
        key="participant_id",
        visit="day",
        predictors=["marker", "age"],
        categorical=[],
    )
    panel = analyze(dict(**specs, discover=True, field=None), sources())["discovery"]["panel"]
    assert panel["matched"] == 248
    assert panel["timing"] == dict(lab=2, anchor=0, days=3, prior=99, distinct=199, oldest=3)
    fit = analyze(plan, sources())["fit"]
    changed = analyze(plan, sources(-99000))["fit"]
    # Only the wider sensitivity can use the otherwise stale pre-baseline draw.
    import copy

    first_check = copy.deepcopy(fit)
    wide, other = [
        item["investigation"]["longitudinal"]["quality"]["lab"]["windows"].pop()
        for item in [first_check, changed]
    ]
    assert first_check == changed
    assert wide["days"] == 6 and wide["matched"] == 250 and wide["used"] == 240
    assert wide["effect"] != other["effect"]
    quality = fit["investigation"]["longitudinal"]["quality"]
    assert quality["lab"]["stale"] == 2 and quality["lab"]["noPrior"] == 0
    short = quality["lab"]["windows"][0]
    assert short["days"] == 1 and short["matched"] == 149 and short["used"] == 139
    assert short["effect"] == fit["investigation"]["longitudinal"]["exact"]
    for window in (short, wide):
        rerun = analyze(dict(plan, window=dict(exposure="marker", days=window["days"])), sources())[
            "fit"
        ]
        assert window["effect"] == rerun["investigation"]["longitudinal"]["effect"]
        assert window["used"] == rerun["used"]
    assert "private-" not in json.dumps(fit)
    m = fit["investigation"]["longitudinal"]
    assert m["minGap"] == 2 and m["maxGap"] == 25
    assert m["intact"] == 200 and m["sameDay"] == 139
    assert m["gaps"] == m["trailing"] == 10
    assert m["complete"] and m["exact"] and m["within"]["value"] > 0 and m["between"]
    assert m["lower"] != m["higher"]
    assert 0 < m["icc"] < 1
    # The lab and outcome tables can also stand alone, in either file order.
    paired = dict(plan, additional=[], predictors=["marker", "day"])
    first = analyze(paired, sources()[::2])["fit"]
    second = analyze(paired, sources()[::-2])["fit"]
    assert first["investigation"] == second["investigation"]
    assert second["panel"]["origins"] == [1, 0, 1]
    assert second["panel"]["timing"]["lab"] == 0
    with pytest.raises(Unsupported, match="window"):
        analyze(dict(plan, visit="week"), sources(unit="week"))
    with pytest.raises(Unsupported, match="window"):
        analyze(dict(plan, field="marker", predictors=["score", "age"]), sources())
    with pytest.raises(Unsupported, match="window"):
        analyze(dict(plan, window=dict(exposure="age", days=3)), sources())


def test_missing_histories_can_reverse_the_exposure_estimate():
    import random

    rng = random.Random(312)
    visits = ["patient_id,day,exposure,score"]
    people = ["patient_id,age"]
    for i in range(80):
        people.append(f"{i},{rng.uniform(20, 70)}")
        intercept = rng.gauss(0, 1)
        for day in (1, 3, 7, 24):
            exposure = rng.gauss(0, 1)
            # Everyone with a positive slope misses the last visit outcome.
            outcome = intercept + (4 if i < 60 else -2) * exposure + rng.gauss(0, 0.2)
            score = "" if day == 24 and i < 60 else outcome
            visits.append(f"{i},{day},{exposure},{score}")
    plan = dict(
        format="csv",
        other=dict(format="csv"),
        method="investigation",
        family="repeated",
        unit="visit",
        key="patient_id",
        participant="patient_id",
        visit="day",
        field="score",
        predictors=["exposure", "age"],
        categorical=[],
    )
    fit = analyze(plan, [io.BytesIO("\n".join(rows).encode()) for rows in [visits, people]])["fit"]
    results = fit["investigation"]["longitudinal"]
    assert results["gaps"] == results["trailing"] == 60
    assert results["intact"] == 80
    assert results["effect"]["low"] > 0 and results["complete"]["high"] < 0


def test_mapped_clock_preserves_identifiers_and_rejects_future_and_stale_labs():
    # 01 and 1 must stay distinct. The 8-day visit can use the result from
    # day 1 but neither a future draw nor an observation over a week old.
    lab = b"who,h,raw,u\n01,24,10,g/L\n01,216,2,g/dL\n1,0,3,g/dL\n1,240,4,g/dL\n"
    visits = b"participant_id,day,y\n1,8,5\n01,8,7\n1,10,6\n01,10,8\n"
    bindings = [
        dict(source=0, column="who", field="participant_id"),
        dict(source=0, column="h", field="day", unit="hours", target="days"),
        dict(source=0, column="raw", field="albumin", unitColumn="u", target="g/dL"),
    ]
    plan = dict(
        format="csv",
        other=dict(format="csv"),
        bindings=bindings,
        discover=True,
        field=None,
        window=dict(days=7, exposure="albumin"),
    )
    report = analyze(plan, [io.BytesIO(lab), io.BytesIO(visits)])
    panel = report["discovery"]["panel"]
    assert panel["matched"] == 3 and panel["participants"] == 2
    assert panel["timing"] == dict(lab=0, anchor=1, days=7, prior=2, oldest=7, distinct=3)
    for bad in (b"mmol/L", b"", b"not-known"):
        with pytest.raises(Unsupported, match="mapping"):
            analyze(plan, [io.BytesIO(lab.replace(b"g/L", bad)), io.BytesIO(visits)])


def test_mapped_lab_conversions_keep_original_rows_and_reject_unsafe_rules():
    from deploy.analysis.stored import mapped_reader, mapped_value

    rows = [["01", "15", "g/L"], ["02", "1.5", "g/dL"], ["03", "NA", ""]]
    spec = dict(column="raw", field="albumin", unitColumn="u", target="g/dL")
    names = ["pid", "raw", "u"]
    view, read = mapped_reader(names, lambda: iter(rows), [spec])
    assert view == ["pid", "albumin", "u"]
    assert list(read(["pid", "albumin"])) == [("01", "1.5"), ("02", "1.5"), ("03", "NA")]
    assert rows[0] == ["01", "15", "g/L"]
    assert mapped_value("1.5", "weeks", "days") == "10.5"
    assert float(mapped_value("1.1", "mmol/L", "µmol/L")) == 1100
    for source, target in [("months", "days"), ("mg/L", "mmol/L"), ("days", "mg/L")]:
        with pytest.raises(Unsupported, match="mapping"):
            mapped_value("1", source, target)
    for bad in [
        dict(spec, field="pid"),
        dict(spec, unitColumn="missing"),
        dict(spec, column="other"),
    ]:
        with pytest.raises(Unsupported, match="mapping"):
            mapped_reader(names, lambda: iter(rows), [bad])


def test_profile_flags_conflicting_codes_and_mixed_fields_without_disclosing_values():
    import json

    data = analyze(
        dict(format="csv", other=dict(format="csv"), discover=True, field=None),
        [
            io.BytesIO(
                b"patient_id,event,arm,level\np-01,0,Active,undetectable\np-02,yes,active,42\n"
            ),
            io.BytesIO(b"patient_id,x\np-01,2\np-02,3\n"),
        ],
    )["discovery"]
    assert [c.get("issue") for c in data["tables"][0]["columns"]] == [
        None,
        "mixed_codes",
        "label_variants",
        "mixed_type",
    ]
    assert all(s not in json.dumps(data) for s in ("undetectable", "p-01", "Active"))


def test_duplicate_static_ids_cannot_multiply_observations():
    with pytest.raises(Unsupported, match="duplicate_person"):
        analyze(
            dict(format="csv", other=dict(format="csv"), discover=True, field=None),
            [
                io.BytesIO(b"patient_id,age\nA,52\nA,53\n"),
                io.BytesIO(b"patient_id,day,y\nA,0,11\nA,1,12\n"),
            ],
        )


def test_negative_concentration_missing_latest_and_unavailable_draws_are_separate():
    labs = ["participant_id,day,x"]
    outcomes = ["participant_id,day,score"]
    for i in range(40):
        for j in range(4):
            day = j * 20
            value = 1 + (i * 7 + j * 11) % 17
            outcomes.append(f"{i},{day},{i % 7 + value + j * (i % 3)}")
            if j == 0 and i == 0:
                continue
            if j == 1 and i == 1:
                labs.append(f"{i},{day - 1},{value}")
                value = ""
            if j == 2 and i == 2:
                value = -1
            labs.append(f"{i},{day - 10 if i == 3 and j == 1 else day},{value}")
    plan = dict(
        format="csv",
        other=dict(format="csv"),
        field="score",
        method="investigation",
        family="repeated",
        participant="participant_id",
        key="participant_id",
        visit="day",
        unit="visit",
        predictors=["marker", "day"],
        categorical=[],
        bindings=[dict(source=0, column="x", field="marker", unit="g/L", target="g/dL")],
        window=dict(exposure="marker", days=7),
    )

    def run(days):
        return analyze(
            dict(plan, window=dict(exposure="marker", days=days)),
            [io.BytesIO("\n".join(t).encode()) for t in [labs, outcomes]],
        )["fit"]

    fit = run(7)
    assert fit["used"] == 157
    q = fit["investigation"]["longitudinal"]["quality"]
    assert q["fields"][1] == dict(field="marker", negative=1, extreme=0)
    assert q["flagged"] == 1 and q["screened"]["used"] == 156
    assert q["lab"]["noPrior"] == q["lab"]["stale"] == q["lab"]["missing"] == 1
    assert q["lab"]["windows"][1]["used"] == 158
    for days, expected in [(1, [2]), (365, [182])]:
        quality = run(days)["investigation"]["longitudinal"]["quality"]
        assert [w["days"] for w in quality["lab"]["windows"]] == expected
