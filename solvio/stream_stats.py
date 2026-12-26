"""Streaming continuous-outcome models. Also shipped verbatim for offline replay."""

import json
import math

BATCH = 50_000
LIMIT = 2_000_000


def moments(rows):
    if not rows:
        return None
    columns = list(zip(*rows, strict=True))
    means = [math.fsum(c) / len(rows) for c in columns]
    centered = [[x - m for x in c] for c, m in zip(columns, means, strict=True)]
    return dict(
        n=len(rows), means=means, cross=[[math.sumprod(a, b) for a in centered] for b in centered]
    )


def combine(a, b):
    """Merge centered sums of products without subtracting large raw moments."""
    if not a or not b:
        return a or b
    n = a["n"] + b["n"]
    ratio = b["n"] / n
    delta = [y - x for x, y in zip(a["means"], b["means"], strict=True)]
    cross = [
        [v + b["cross"][i][j] + a["n"] * ratio * delta[i] * delta[j] for j, v in enumerate(row)]
        for i, row in enumerate(a["cross"])
    ]
    return dict(n=n, means=[v + ratio * delta[i] for i, v in enumerate(a["means"])], cross=cross)


def summarize(rows, center):
    observed = [row for row in rows if None not in row[:2]]
    complete = [row for row in observed if None not in row]
    if center is None and complete:
        center = math.fsum(r[1] for r in complete) / len(complete)
    return dict(
        total=len(rows),
        center=center,
        outcome=list(dict.fromkeys(r[0] for r in complete))[:3],
        exposure=list(dict.fromkeys(r[1] for r in complete))[:5],
        pairs=moments([r[:2] for r in observed]),
        full=moments([(*r, (r[1] - center) ** 2) for r in complete]),
    )


def fit(stats, columns, target=0):
    """OLS from centered sufficient statistics, including a fitted intercept."""
    n, s = stats["n"], stats["cross"]
    degrees = n - len(columns) - 1
    if degrees < 20:
        raise ValueError("Too few complete observations.")
    scale = [math.sqrt(s[j][j]) for j in columns]
    if min(scale) <= 0 or s[0][0] <= 0:
        raise ValueError("The selected variables need variation.")
    # Standardize the design before solving both the coefficient and its variance.
    rhs = [s[0][j] / v for j, v in zip(columns, scale, strict=True)]
    a = [
        [s[j][k] / scale[i] / scale[t] for t, k in enumerate(columns)]
        + [rhs[i], float(i == target)]
        for i, j in enumerate(columns)
    ]
    for i in range(len(columns)):
        pivot = a[i][i]
        if pivot < 1e-9:
            raise ValueError("Predictors are too strongly collinear.")
        a[i] = [v / pivot for v in a[i]]
        for j in range(len(a)):
            if j != i:
                c = a[j][i]
                a[j] = [x - c * y for x, y in zip(a[j], a[i], strict=True)]
    rss = s[0][0] - math.fsum(r[-2] * v for r, v in zip(a, rhs, strict=True))
    if rss <= s[0][0] * 1e-12:
        raise ValueError("Residual variation is too small for inference.")
    estimate = a[target][-2] / scale[target]
    se = math.sqrt(a[target][-1] * rss / degrees) / scale[target]
    return bounds(estimate, se, n)


def bounds(estimate, se, n):
    width = 1.959963984540054 * se
    return dict(n=n, estimate=estimate, se=se, low=estimate - width, high=estimate + width)


def shifted(a, b):
    x, y = a["estimate"], b["estimate"]
    return abs(x - y) > 1e-10 and abs(x - y) >= 0.2 * max(abs(x), abs(y))


def aggregate(chunks):
    full = pairs = None
    outcomes, exposures = set(), set()
    for part in chunks:
        pairs = combine(pairs, part["pairs"])
        full = combine(full, part["full"])
        outcomes.update(part["outcome"])
        exposures.update(part["exposure"])
    return dict(
        outcomes=min(3, len(outcomes)),
        exposures=min(5, len(exposures)),
        pairs=pairs,
        full=full,
        total=sum(c["total"] for c in chunks),
    )


def analyze(summary, roles):
    full, pairs = summary["full"], summary["pairs"]
    if summary["outcomes"] < 3 or not full or full["n"] < 100:
        raise ValueError("Use a continuous outcome and at least 100 complete rows per file.")
    predictors = list(range(1, len(roles)))
    primary = fit(full, predictors)
    tests = {"primary": primary}
    missed = pairs["n"] - full["n"]
    if len(predictors) > 1:
        tests["crude"] = fit(full, [1])
        if missed:
            tests["available"] = fit(pairs, [1])
        if shifted(primary, tests["crude"]) and len(predictors) > 2:
            for j in predictors[1:]:
                tests[f"omit{j}"] = fit(full, [k for k in predictors if k != j])
    # Keep a quadratic term distinct from the original slope.
    if summary["exposures"] >= 5:
        try:
            tests["quadratic"] = fit(full, [*predictors, len(roles)], len(predictors))
        except ValueError:
            pass
    s = full["cross"]
    r = s[0][1] / math.sqrt(s[0][0] * s[1][1])
    z = math.atanh(r)
    width = 1.959963984540054 / math.sqrt(full["n"] - 3)
    return dict(
        total=summary["total"],
        pairs=pairs["n"],
        complete=full["n"],
        correlation=r,
        correlationLow=math.tanh(z - width),
        correlationHigh=math.tanh(z + width),
        tests=tests,
        means=full["means"][:-1],
        sd=[math.sqrt(s[i][i] / (full["n"] - 1)) for i in range(len(roles))],
    )


def report(groups, roles):
    cohorts = [analyze(group, roles) for group in groups]
    result = dict(cohorts=cohorts, differences={})
    if len(cohorts) == 2:
        first, second = cohorts
        if len(roles) == 2:
            # Compare independent unadjusted correlations on the Fisher z scale.
            za, zb = (math.atanh(c["correlation"]) for c in cohorts)
            se = math.sqrt(sum(1 / (c["complete"] - 3) for c in cohorts))
            result["fisherZ"] = (zb - za) / se
        # Compare like specifications, even if only one site triggered a check.
        if len(roles) > 3 and (
            any("omit2" in c["tests"] for c in cohorts)
            or first["tests"]["primary"]["estimate"] * second["tests"]["primary"]["estimate"] < 0
        ):
            for group, c in zip(groups, cohorts, strict=True):
                for j in range(2, len(roles)):
                    if f"omit{j}" not in c["tests"]:
                        c["tests"][f"omit{j}"] = fit(
                            group["full"], [k for k in range(1, len(roles)) if k != j]
                        )
        for name, a in first["tests"].items():
            if name not in second["tests"]:
                continue
            b = second["tests"][name]
            result["differences"][name] = bounds(
                b["estimate"] - a["estimate"], math.hypot(a["se"], b["se"]), a["n"] + b["n"]
            )
    json.dumps(result, allow_nan=False)
    return result


if __name__ == "__main__":
    from pathlib import Path

    saved = json.loads(Path("moments.json").read_text())
    actual = report(saved["groups"], saved["roles"])

    def check(a, b):
        if isinstance(a, dict):
            if a.keys() != b.keys():
                raise ValueError("Model choices differ")
            for k in a:
                check(a[k], b[k])
        elif isinstance(a, list):
            for x, y in zip(a, b, strict=True):
                check(x, y)
        elif not math.isclose(a, b, rel_tol=1e-8, abs_tol=1e-10):
            raise ValueError("Estimate differs")

    check(actual, saved["report"])
    print(json.dumps(actual, indent=2))
    print("All estimates reproduced from batch statistics.")
