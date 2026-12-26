"""Fixed clinical analyses from grouped counts or participant slope moments.

Shared by offline replay, the coordinator and isolated Solvio agents.
"""

import json
import math

LIMIT = 4096
Z = 1.959963984540054


def interval(value, se):
    return dict(estimate=value, low=value - Z * se, high=value + Z * se)


def stages(kind, width):
    if kind == "binary":
        return ["risk", "odds"] + (["adjusted"] if width > 2 else [])
    if kind == "survival":
        return ["survival0", "survival1", "logrank"] if width == 3 else ["survival0"]
    if kind == "longitudinal":
        return ["trajectory", "endpoints"]
    raise ValueError("Unknown analysis")


def solve(matrix, rhs, target):
    # Small symmetric positive definite information matrix. Also solve for the
    # target diagonal of its inverse, needed for the standard error.
    rows = [r + [rhs[i], float(i == target)] for i, r in enumerate(matrix)]
    for j in range(len(rows)):
        pivot = rows[j][j]
        if pivot < 1e-9:
            raise ValueError("Singular logistic model.")
        rows[j] = [x / pivot for x in rows[j]]
        for k in range(len(rows)):
            if k != j:
                ratio = rows[k][j]
                rows[k] = [x - ratio * y for x, y in zip(rows[k], rows[j], strict=True)]
    return [r[-2] for r in rows], rows[target][-1]


def logistic(rows):
    # Grouped binomial likelihood with an intercept. Standardize adjustments
    # only, preserving the exposed versus reference log odds contrast.
    n = sum(r[-2] for r in rows)
    width = len(rows[0]) - 1
    x = [[1.0, r[0]] for r in rows]
    for col in range(1, width - 1):
        mean = math.fsum(r[col] * r[-2] for r in rows) / n
        sd = math.sqrt(math.fsum((r[col] - mean) ** 2 * r[-2] for r in rows) / n)
        if sd == 0:
            raise ValueError("Constant adjustment.")
        for a, r in zip(x, rows, strict=True):
            a.append((r[col] - mean) / sd)
    beta = [0.0] * width
    for _ in range(40):
        info = [[0.0] * width for _ in beta]
        score = [0.0] * width
        for a, r in zip(x, rows, strict=True):
            eta = math.sumprod(a, beta)
            if abs(eta) > 35:
                raise ValueError("Extreme prediction or separation.")
            p = 1 / (1 + math.exp(-eta))
            for i, u in enumerate(a):
                score[i] += u * (r[-1] - r[-2] * p)
                w = u * r[-2] * p * (1 - p)
                for j, v in enumerate(a):
                    info[i][j] += w * v
        step, var = solve(info, score, 1)
        if max(map(abs, step)) < 1e-9:
            return interval(beta[1], math.sqrt(var))
        beta = [a + b for a, b in zip(beta, step, strict=True)]
    raise ValueError("No logistic convergence.")


def binary(rows, stage):
    counts = [[0, 0], [0, 0]]
    for r in rows:
        n, y = r[-2:]
        if r[0] not in (0, 1) or not 0 <= y <= n:
            raise ValueError("Check outcome and arm codes.")
        counts[int(r[0])][0] += n
        counts[int(r[0])][1] += y
    if min(n for n, _ in counts) < 20:
        raise ValueError("Use at least 20 complete observations per arm.")
    sparse = min(min(y, n - y) for n, y in counts) < 5
    if stage == "risk":
        risks = [y / n for n, y in counts]
        out = dict(counts=counts, risks=risks)
        if not sparse:
            var = sum(p * (1 - p) / r[0] for p, r in zip(risks, counts, strict=True))
            out["effect"] = interval(risks[1] - risks[0], math.sqrt(var))
        return out
    if sparse:
        return dict(warning="Sparse cells. Regression and normal intervals withheld.")
    if stage == "adjusted":
        if sum(y for _, y in counts) < 10 * (len(rows[0]) - 1) or sum(
            n - y for n, y in counts
        ) < 10 * (len(rows[0]) - 1):
            return dict(warning="Too few events or non-events for adjustment.")
        try:
            effect = logistic(rows)
        except (ValueError, ArithmeticError):
            return dict(
                warning="Adjusted odds unavailable. Check separation, collinearity and convergence."
            )
    else:
        (n0, y0), (n1, y1) = counts
        effect = interval(
            math.log((y1 * (n0 - y0)) / (y0 * (n1 - y1))),
            math.sqrt(sum(1 / y + 1 / (n - y) for n, y in counts)),
        )
    return dict(effect={k: math.exp(v) for k, v in effect.items()})


def survival(rows, stage):
    # At a tied time all events occur before removals due to censoring.
    if stage != "logrank":
        j = 1 if stage == "survival0" else 3
        size = risk = sum(r[j] for r in rows)
        if size < 20:
            raise ValueError("Each survival group needs at least 20 observations.")
        events = 0
        median = None
        curve = []
        s = 1.0
        for r in rows:
            n, d = r[j : j + 2]
            if not n:
                continue
            if not 0 <= d <= n <= risk:
                raise ValueError("Inconsistent survival risk set.")
            s *= (risk - d) / risk
            if median is None and s <= 0.5:
                median = r[0]
            events += d
            curve.append([r[0], s, risk, d, n - d])
            risk -= n
        return dict(n=size, events=events, median=median, curve=curve)
    a, b = (sum(r[j] for r in rows) for j in (1, 3))
    oe = var = 0.0
    for _, na, da, nb, db in rows:
        risk, d = a + b, da + db
        oe += db - d * b / risk
        if risk > 1:
            var += a * b * d * (risk - d) / (risk * risk * (risk - 1))
        a -= na
        b -= nb
    if var <= 0 or any(sum(r[j] for r in rows) < 5 for j in [2, 4]):
        return dict(warning="Insufficient events or overlapping risk sets for the log-rank test.")
    chi = oe**2 / var
    return dict(chi=chi, p=math.erfc(math.sqrt(chi / 2)))


def execute(stage, rows):
    if not 1 <= len(rows) <= LIMIT or any(
        not 3 <= len(r) <= 6 or any(type(v) not in (int, float) or not math.isfinite(v) for v in r)
        for r in rows
    ):
        raise ValueError("Invalid grouped measurements.")
    if stage in ("risk", "odds", "adjusted"):
        return binary(rows, stage)
    if stage in ("survival0", "survival1", "logrank"):
        return survival(rows, stage)
    if stage in ("trajectory", "endpoints"):
        n, mean, m2 = rows[0 if stage == "trajectory" else 1]
        if n < 30:
            raise ValueError("Need 30 participants with two or more observed visits.")
        return dict(n=n, effect=interval(mean, math.sqrt(m2 / (n * (n - 1)))))
    raise ValueError("Unknown stage")


def matches(actual, expected):
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and actual.keys() == expected.keys()
            and all(matches(actual[k], v) for k, v in expected.items())
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(matches(a, b) for a, b in zip(actual, expected, strict=True))
        )
    if type(expected) is float:
        return type(actual) in (float, int) and math.isclose(
            actual, expected, rel_tol=1e-9, abs_tol=1e-12
        )
    return type(actual) is type(expected) and actual == expected


def report(groups, roles, kind, outputs=None):
    cohorts = []
    for i, group in enumerate(groups):
        parts = {}
        for stage in stages(kind, len(roles)):
            parts[stage] = execute(stage, group["rows"]) if outputs is None else outputs[i][stage]
        cohorts.append(dict(**{k: v for k, v in group.items() if k != "rows"}, **parts))
    return dict(cohorts=cohorts)


if __name__ == "__main__":
    from pathlib import Path

    saved = json.loads(Path("moments.json").read_text())
    actual = report(saved["groups"], saved["roles"], saved["kind"])
    if not matches(saved["report"], actual):
        raise ValueError("Replay differs")
    print(json.dumps(actual, allow_nan=False))
    print("All estimates reproduced from batch statistics.")
