"""Compile a bounded numerical analysis. No source, names or values from the request."""

import hashlib

TRANSFORMS = {
    "raw": "{}",
    "ln": "np.log({})",
    "log2": "np.log2({})",
    "log10": "np.log10({})",
    "sqrt": "np.sqrt({})",
}

HEADER = '''"""OLS sensitivity analysis. Pipe the approved complete-case JSON matrix to stdin."""
import json
import sys
import numpy as np
from scipy.stats import t

def fit(y, predictors):
    # Center and scale before SVD, then recover slopes in the requested units.
    x = np.column_stack(predictors)
    x = x - x.mean(axis=0)
    scale = np.linalg.norm(x, axis=0)
    design = np.column_stack([np.ones(len(y)), x / scale])
    u, singular, vt = np.linalg.svd(design, full_matrices=False)
    if singular[-1] < 1e-9:
        raise ValueError("Rank deficient design")
    inverse = (vt.T / singular) @ u.T
    slopes = (inverse[1:] @ (y - y.mean())) / scale
    residual = (y - y.mean()) - x @ slopes
    df = len(y) - design.shape[1]
    variance = residual @ residual / df
    leverage = (u ** 2).sum(axis=1)
    if leverage.max() >= 1 - 1e-10 or variance <= 0:
        raise ValueError("Unstable model")
    weights = inverse[1] / scale[0]
    se = np.sqrt(variance) * np.linalg.norm(weights)
    hc3 = np.linalg.norm(weights * residual / (1 - leverage))
    critical = t.ppf(0.975, df)
    def limits(error):
        width = critical * error
        return [slopes[0], slopes[0] - width, slopes[0] + width]
    return slopes.tolist(), limits(se), limits(hc3)

def analyze(rows):
    np.seterr(all="raise")
    a = np.asarray(rows, dtype=float)
'''


def generate(transforms):
    if not isinstance(transforms, list) or not 2 <= len(transforms) <= 6:
        raise ValueError("Expected an outcome and one to five predictors")
    lines = [HEADER.rstrip()]
    for i, transform in enumerate(transforms):
        if type(transform) is not str or transform not in TRANSFORMS:
            raise ValueError("Unknown transformation")
        expr = TRANSFORMS[transform].format(f"a[:, {i}]")
        lines.append(f"    v{i} = {expr}")
    terms = [f"v{i}" for i in range(1, len(transforms))]
    lines.append(f"    slopes, main, robust = fit(v0, [{', '.join(terms)}])")
    if len(terms) == 1:
        lines.append("    intervals = [main, robust]")
    else:
        lines.append("    crude = fit(v0, [v1])[1]")
        lines.append("    intervals = [main, crude, robust]")
        for i in range(1, len(terms)):
            remaining = ", ".join(terms[:i] + terms[i + 1 :])
            lines.append(f"    intervals.append(fit(v0, [{remaining}])[1])")
    lines.extend(
        [
            '    return {"n": len(rows), "slopes": slopes, "intervals": intervals}',
            "",
            'if __name__ == "__main__":',
            "    print(json.dumps(analyze(json.load(sys.stdin)), allow_nan=False))",
            "",
        ]
    )
    return "\n".join(lines)


def execute(job):
    # Only called from entry.py inside the checked container. The downloadable
    # program and executed module are identical. No request-supplied code.
    source = (
        exploration(job["method"], job["transforms"])
        if job.get("method")
        else generate(job["transforms"])
    )
    if hashlib.sha256(source.encode()).hexdigest() != job["script"]:
        raise ValueError("Script changed")
    scope = {"__name__": "analysis"}
    exec(compile(source, "analysis.py", "exec"), scope)
    return scope["analyze"](job["rows"])


# Only the method and per-column raw/category flags select code. Category
# values are integer codes, with the codebook kept in the browser.
_EXPLORE = '''"""Exploratory statistics. Pipe the approved JSON matrix to stdin."""
import json
import sys
import numpy as np
from scipy.stats import t
from itertools import combinations

def analyze(rows):
    a = np.array(rows, dtype=float)
    series, metrics = [], []
'''
_PROFILE = """    for col, numeric in zip(a.T, NUMERIC, strict=True):
        v = col[~np.isnan(col)]
        stats = [len(v), len(np.unique(v))]
        if numeric and len(v):
            lo, q1, median, q3, hi = np.quantile(v, [0, .25, .5, .75, 1])
            fence = 1.5 * (q3 - q1)
            outliers = np.count_nonzero((v < q1-fence) | (v > q3+fence))
            stats.extend([lo, q1, median, q3, hi, int(outliers)])
        series.append(stats)
"""
_GROUPS = """    for code in np.unique(a[:, 1]):
        y = a[a[:, 1] == code, 0]
        n, mean, sd = len(y), np.mean(y), np.std(y, ddof=1)
        width = t.ppf(.975, n-1) * sd / np.sqrt(n)
        series.append([n, mean, mean-width, mean+width, sd])
    for left, right in combinations(series, 2):
        v, w = [s[4]**2 / s[0] for s in (left, right)]
        df = (v+w)**2 / (v*v/(left[0]-1) + w*w/(right[0]-1))
        delta, se = left[1]-right[1], np.sqrt(v+w)
        width = t.ppf(.975, df) * se
        metrics.append([delta, delta-width, delta+width, 2*t.sf(abs(delta)/se, df)])
"""
_CURVE = """    y, x = a.T
    z = x - x.mean()
    square = z*z
    def fit(*terms):
        design = np.column_stack(terms)
        design -= design.mean(axis=0)
        scale = np.linalg.norm(design, axis=0)
        design /= scale
        inverse = np.linalg.pinv(design)
        b = inverse @ (y-y.mean())
        residual = y-y.mean() - design @ b
        h = 1/len(y) + np.sum(design * inverse.T, axis=1)
        if h.max() >= 1-1e-10:
            raise ValueError("Unstable leave-one-out fit")
        error = np.sqrt(np.mean((residual/(1-h))**2))
        return b/scale, residual, error
    linear, el, rl = fit(z)
    quadratic, eq, rq = fit(z, square)
    metrics.append([x.mean(), y.mean(), square.mean(), linear[0], *quadratic,
                    rl, rq, x.min(), x.max()])
    # Equal-count bins in stable exposure order, including every observation.
    order = np.argsort(x, kind="stable")
    for ix in np.array_split(order, min(10, len(x)//3)):
        series.append([len(ix), x[ix].mean(), y[ix].mean(), el[ix].mean(), eq[ix].mean()])
"""


def exploration(method, transforms):
    if method == "profile":
        if not 1 <= len(transforms) <= 30 or any(t not in ("raw", "category") for t in transforms):
            raise ValueError("Invalid profile")
        body = _PROFILE.replace("NUMERIC", repr([t == "raw" for t in transforms]))
    elif method == "groups" and transforms == ["raw", "category"]:
        body = _GROUPS
    elif method == "curve" and transforms == ["raw", "raw"]:
        body = _CURVE
    else:
        raise ValueError("Invalid exploration")
    return (
        _EXPLORE
        + body
        + """    return {"n": len(rows), "series": series, "metrics": metrics}

if __name__ == "__main__":
    print(json.dumps(analyze(json.load(sys.stdin)), allow_nan=False))
"""
    )
