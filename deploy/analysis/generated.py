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
    source = generate(job["transforms"])
    if hashlib.sha256(source.encode()).hexdigest() != job["script"]:
        raise ValueError("Script changed")
    scope = {"__name__": "analysis"}
    exec(compile(source, "analysis.py", "exec"), scope)
    return scope["analyze"](job["rows"])
