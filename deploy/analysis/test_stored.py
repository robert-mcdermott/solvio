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
