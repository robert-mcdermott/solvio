"""A bounded adaptive pipeline. Only numeric pairs and diagnostics cross language boundaries."""

import hashlib
import json
import math
import subprocess
import tempfile
from pathlib import Path

import numpy as np

if __package__:
    from .library import Unsupported, require
    from .stored import number
else:
    from library import Unsupported, require
    from stored import number

R_PROGRAM = Path(__file__).with_name("trajectory_check.R").resolve()
LIMIT = 500_000
SCREEN = 0.05
GAIN = 0.05


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def program_digest():
    return hashlib.sha256(
        b"\0".join(
            Path(__file__).with_name(name).read_bytes()
            for name in ("library.py", "stored.py", "storage_pipeline.py", "trajectory_check.R")
        )
    ).hexdigest()


def check_fit(folder, pairs, degree):
    n = len(pairs)
    path = folder / "diagnostics.bin"
    path.unlink(missing_ok=True)
    try:
        r = subprocess.run(
            ["Rscript", "--vanilla", str(R_PROGRAM), str(n), str(degree)],
            cwd=folder,
            timeout=25,
            capture_output=True,
            check=True,
            text=True,
        )
    except FileNotFoundError:
        raise Unsupported("pipeline_r") from None
    except (subprocess.SubprocessError, OSError):
        raise Unsupported("verification") from None
    y, x = pairs.T
    design = np.vander(x, degree + 1, increasing=True)
    # Reconstruct diagnostics independently, including the row ordering.
    require(np.linalg.cond(design) < 1e6, "unstable_model")
    inv = np.linalg.inv(design.T @ design)
    b = np.linalg.lstsq(design, y, rcond=None)[0]
    require(path.is_file(), "verification")
    raw = np.fromfile(path, dtype="<f8")
    require(len(raw) == 2 * n + degree + 1 and np.isfinite(raw).all(), "verification")
    coeff = raw[: degree + 1]
    residuals, h = raw[degree + 1 :].reshape(2, n)
    scale = float(np.std(y))
    tol = 1e-8 * scale
    require(
        np.allclose(coeff, b, rtol=1e-8, atol=tol)
        and np.allclose(residuals, y - design @ b, rtol=1e-8, atol=tol)
        and np.allclose(h, np.einsum("ij,ij->i", design @ inv, design), rtol=1e-8, atol=1e-12)
        and math.isclose(h.sum(), degree + 1, rel_tol=1e-8),
        "verification",
    )
    require(h.min() >= 0 and h.max() < 1 - 1e-8, "unstable_model")
    deleted = residuals / (1 - h)
    rmse = float(np.sqrt(np.mean(deleted**2)))
    require(rmse > 1e-10 * scale, "perfect")
    return (
        dict(
            degree=degree,
            coefficients=coeff.tolist(),
            rmse=rmse,
            diagnostics=digest(path),
            r=r.stdout.strip(),
        ),
        residuals,
        deleted,
    )


def investigate(records, plan):
    pairs = np.empty((LIMIT, 2), dtype="<f8")
    used = total = 0
    for total, (a, b) in enumerate(records, 1):
        require(total <= LIMIT, "pipeline_limit")
        y, x = number(a), number(b)
        if math.isnan(y) or math.isnan(x):
            continue
        pairs[used] = y, x
        used += 1
    require(used >= 30, "pipeline_rows")
    pairs = pairs[:used]
    y, x = pairs.T
    require(len(np.unique(y)) >= 5 and len(np.unique(x)) >= 5, "pipeline_rows")
    center, scale = float(x.mean()), float(x.std())
    require(
        scale > 1e-10 * np.max(np.abs(x)) and np.std(y) > 1e-10 * np.max(np.abs(y)), "variation"
    )
    low, high = float(x.min()), float(x.max())
    # Display moments are computed before standardization and never used for fits.
    bins = np.minimum(31, (32 * ((x - low) / (high - low))).astype(int))
    counts = np.bincount(bins)
    xx, yy = np.bincount(bins, weights=x), np.bincount(bins, weights=y)
    # Merge adjacent sparse bins so a displayed mean never encodes a lone pair.
    groups = []
    count = 0
    sx = sy = 0.0
    for i in np.flatnonzero(counts):
        count += int(counts[i])
        sx += xx[i]
        sy += yy[i]
        if count >= 5:
            groups.append((count, sx, sy))
            count = 0
            sx = sy = 0.0
    if count:
        size, u, v = groups.pop()
        groups.append((size + count, u + sx, v + sy))
    points = []
    for i, (size, u, v) in enumerate(groups):
        points.append([i, size, float(u / size), float(v / size)])
    x -= center
    x /= scale
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        pairs.tofile(folder / "pairs.bin")
        fingerprint = digest(folder / "pairs.bin")
        line, residuals, deleted = check_fit(folder, pairs, 1)
        fits = [line]
        # Measure the fraction of residual variation aligned with curvature after
        # removing both the constant and the linear component from the square.
        square = x**2
        square -= square.mean()
        square -= x * ((square @ x) / (x @ x))
        require(np.std(square) > 1e-8, "variation")
        signal = min(
            1.0,
            float(abs(square @ residuals) / (np.linalg.norm(square) * np.linalg.norm(residuals))),
        )
        selected = 1
        if signal >= SCREEN:
            candidate, _, alt = check_fit(folder, pairs, 2)
            require(candidate["r"] == line["r"], "verification")
            fits.append(candidate)
            if candidate["rmse"] <= (1 - GAIN) * line["rmse"]:
                selected, deleted = 2, alt
        require(fingerprint == digest(folder / "pairs.bin"), "verification")
    # Contrast predicted outcomes at the observed quartiles, with HC3 uncertainty.
    q1, q3 = np.quantile(x, [0.25, 0.75])
    require(q3 > q1, "variation")
    design = np.vander(x, selected + 1, increasing=True)
    contrast = np.array([q3**k - q1**k for k in range(selected + 1)])
    weights = design @ np.linalg.solve(design.T @ design, contrast)
    se = float(np.linalg.norm(weights * deleted))
    change = float(contrast @ fits[selected - 1]["coefficients"])
    return dict(
        source=plan["sha256"],
        program=program_digest(),
        pairs=fingerprint,
        outcome=plan["field"],
        predictor=plan["predictors"][0],
        used=used,
        missing=total - used,
        center=center,
        scale=scale,
        minimum=low,
        maximum=high,
        points=points,
        signal=signal,
        fits=fits,
        selected=selected,
        lower_x=float(q1 * scale + center),
        upper_x=float(q3 * scale + center),
        change=change,
        se=se,
    )


def compare_replay(actual, expected):
    # Exact program, source and branch. BLAS, R and parser versions can cause
    # small differences in floating-point results, including diagnostic digests.
    for key in ("source", "program", "outcome", "predictor", "used", "missing", "selected"):
        if actual[key] != expected[key]:
            raise ValueError(f"Replay mismatch in {key}")
    for key in (
        "points",
        "signal",
        "lower_x",
        "upper_x",
        "center",
        "scale",
        "minimum",
        "maximum",
        "change",
        "se",
    ):
        np.testing.assert_allclose(actual[key], expected[key], rtol=1e-7, atol=1e-9, err_msg=key)
    for fit, prior in zip(actual["fits"], expected["fits"], strict=True):
        for key in ("degree", "coefficients", "rmse"):
            np.testing.assert_allclose(fit[key], prior[key], rtol=1e-7, atol=1e-9, err_msg=key)


if __name__ == "__main__":
    import sys

    from stored import table

    spec = json.loads(Path("plan.json").read_text())
    source = Path(sys.argv[1])
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != spec["sha256"]:
            raise SystemExit("Source fingerprint mismatch")
        stream.seek(0)
        names = [spec["field"], *spec["predictors"]]
        with table(stream, spec, names) as (_, read):
            result = investigate(read(names), spec)
    compare_replay(result, json.loads(Path("expected.json").read_text()))
    print(json.dumps(result, allow_nan=False, indent=2))
