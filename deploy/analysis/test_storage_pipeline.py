"""Numerical and transfer checks for the adaptive storage pipeline."""

import gzip
import io
import shutil
from types import SimpleNamespace

import numpy as np
import pytest

from deploy.analysis import storage_pipeline as pipeline
from deploy.analysis.library import Unsupported
from deploy.analysis.stored import analyze

requires_r = pytest.mark.skipif(not shutil.which("Rscript"), reason="requires base R")
PLAN = {"method": "pipeline", "field": "y", "predictors": ["x"], "sha256": "a" * 64}


def observations(curve):
    # Symmetric residuals orthogonal to the linear and quadratic terms.
    return [(2 * x + curve * x * x + e, x) for x in range(-5, 6) for e in (-1, 1) for _ in range(4)]


@requires_r
@pytest.mark.parametrize("curve,steps,selected", [(0, 1, 1), (0.02, 2, 1), (0.3, 2, 2)])
def test_adaptive_choices_and_direct_refits(curve, steps, selected):
    records = observations(curve)
    result = pipeline.investigate(records + [(None, 1), (1, "NA")], PLAN)
    assert result["used"] == len(records) and result["missing"] == 2
    assert len(result["fits"]) == steps and result["selected"] == selected
    assert all(row[1] >= 5 for row in result["points"])
    y, x = np.array(records).T
    for fit in result["fits"]:
        design = np.vander(x, fit["degree"] + 1, increasing=True)
        # Direct leave-one-out fits on the original predictor scale.
        errors = []
        contrasts = []
        q1, q3 = np.quantile(x, [0.25, 0.75])
        contrast = np.diff(np.vander([q1, q3], design.shape[1], increasing=True), axis=0)[0]
        for i in range(len(x)):
            keep = np.arange(len(x)) != i
            coefficients = np.linalg.lstsq(design[keep], y[keep], rcond=None)[0]
            errors.append(y[i] - design[i] @ coefficients)
            contrasts.append(contrast @ coefficients)
        assert fit["rmse"] == pytest.approx(np.sqrt(np.mean(np.square(errors))))
        if fit["degree"] == selected:
            assert result["change"] == pytest.approx(2 * (q3 - q1))
            assert result["se"] == pytest.approx(
                np.linalg.norm(np.asarray(contrasts) - result["change"])
            )
    pipeline.compare_replay(result, result)
    with pytest.raises(AssertionError):
        pipeline.compare_replay(result, dict(result, se=99))


@requires_r
@pytest.mark.parametrize("fmt", ["csv.gz", "parquet", "hdf5"])
def test_storage_projection(fmt):
    data = io.BytesIO()
    records = observations(0.3)[::2]
    y, x = np.array(records).T
    if fmt == "parquet":
        pa = pytest.importorskip("pyarrow")
        pq = pytest.importorskip("pyarrow.parquet")
        pq.write_table(pa.table({"x": x, "other": ["unused"] * len(x), "y": y}), data)
    elif fmt == "hdf5":
        h5py = pytest.importorskip("h5py")
        with h5py.File(data, "w") as root:
            root["x"] = x
            root["y"] = y
    else:
        data.write(gzip.compress(("y,x\n" + "".join(f"{a},{b}\n" for a, b in records)).encode()))
    data.seek(0)
    result = analyze(dict(PLAN, format=fmt), [data])
    assert data.closed
    assert result["pipeline"]["selected"] == 2 and "unused" not in str(result)
    assert sum(p[1] for p in result["pipeline"]["points"]) == len(x)
    assert min(p[1] for p in result["pipeline"]["points"]) >= 5


@pytest.mark.parametrize("corrupt", ["rows", "residual", "leverage", "coefficient"])
def test_reject_bad_intermediate(monkeypatch, corrupt):
    def broken(cmd, cwd, **kwargs):
        y, x = np.fromfile(cwd / "pairs.bin", dtype="<f8").reshape(-1, 2).T
        coeff = np.array([0, 2 * x.std() * np.sqrt(10)])
        residual = y - x * coeff[1]
        h = (1 + x * x) / len(x)
        values = np.concatenate((coeff, residual, h))
        if corrupt == "rows":
            values = values[:-1]
        else:
            values[{"leverage": -1, "coefficient": 1, "residual": 2}[corrupt]] += 0.1
        values.astype("<f8").tofile(cwd / "diagnostics.bin")
        return SimpleNamespace(stdout="4.3.0")

    monkeypatch.setattr(pipeline.subprocess, "run", broken)
    with pytest.raises(Unsupported, match="verification"):
        pipeline.investigate(observations(0), PLAN)


def test_limits_and_missing_runner(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(pipeline.subprocess, "run", missing)
    for records, error in [
        (observations(0)[:29], "pipeline_rows"),
        ([(1, i) for i in range(32)], "pipeline_rows"),
        (observations(0), "pipeline_r"),
        ([("invalid", 2)], "numeric"),
    ]:
        with pytest.raises(Unsupported, match=error):
            pipeline.investigate(records, PLAN)
    monkeypatch.setattr(pipeline, "LIMIT", 40)
    with pytest.raises(Unsupported, match="pipeline_limit"):
        pipeline.investigate(observations(0), PLAN)
