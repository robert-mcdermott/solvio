"""Reproducible endpoint models. Inputs are exact frequency tables or moment matrices."""

import json
import math
from itertools import combinations_with_replacement, groupby
from pathlib import Path

if __package__:
    from . import clinical
else:
    import clinical

LIMIT = 12000


def stages(spec):
    family = spec["family"]
    if family == "mixed":
        return ["within", "mixed"]
    if family == "cox":
        return ["crudeCox", "cox"] if len(spec["roles"]) > 3 else ["cox"]
    return clinical.stages("binary", len(spec["roles"]))


def cox(rows, adjusted):
    """Breslow partial likelihood. All tied withdrawals remain at risk for events."""
    p = len(rows[0]) - 3 if adjusted else 1
    counts = [sum(r[-1] for r in rows if r[1] == arm) for arm in (0, 1)]
    if min(counts) < 5 or sum(counts) < 10 * p:
        return dict(warning="Too few events to estimate this hazard ratio.")
    n = sum(r[-2] for r in rows)
    centers = [math.fsum(r[j] * r[-2] for r in rows) / n for j in range(1, p + 1)]
    scales = [
        math.sqrt(math.fsum((r[j + 1] - m) ** 2 * r[-2] for r in rows) / n)
        for j, m in enumerate(centers)
    ]
    if min(scales) == 0:
        return dict(warning="Constant predictor in the Cox model.")
    design = [
        (r[0], [(r[j + 1] - m) / scales[j] for j, m in enumerate(centers)], r[-2], r[-1])
        for r in reversed(rows)
    ]
    mean_time = math.fsum(math.log(t) * d for t, _, _, d in design) / sum(counts)
    beta = [0.0] * p
    for _ in range(35):
        risk = trend = variance = 0.0
        first, score, cross = [0.0] * p, [0.0] * p, [0.0] * p
        second = [[0.0] * p for _ in beta]
        info = [[0.0] * p for _ in beta]
        for t, block in groupby(design, key=lambda r: r[0]):
            deaths = 0
            for _, x, size, d in block:
                eta = math.sumprod(x, beta)
                if abs(eta) > 40:
                    raise ValueError("Extreme linear predictor.")
                weight = size * math.exp(eta)
                risk += weight
                deaths += d
                for j, v in enumerate(x):
                    score[j] += d * v
                    first[j] += weight * v
                    for k, u in enumerate(x):
                        second[j][k] += weight * v * u
                trend += d * x[0] * (math.log(t) - mean_time)
            if not deaths:
                continue
            g = math.log(t) - mean_time
            means = [s / risk for s in first]
            trend -= g * deaths * means[0]
            for j, v in enumerate(means):
                score[j] -= deaths * v
                for k, u in enumerate(means):
                    value = deaths * (second[j][k] / risk - v * u)
                    info[j][k] += value
                    if j == 0:
                        cross[k] += g * value
                        if k == 0:
                            variance += g * g * value
        step, var = clinical.solve(info, score, 0)
        if max(map(abs, step)) < 1e-9:
            # Efficient score for the arm by log(time) interaction.
            residual = variance - math.sumprod(cross, clinical.solve(info, cross, 0)[0])
            ph = math.erfc(abs(trend) / math.sqrt(2 * residual)) if residual > 1e-9 else None
            effect = clinical.interval(beta[0] / scales[0], math.sqrt(var) / scales[0])
            if max(map(abs, effect.values())) > 40:
                raise ValueError("Unstable Cox interval.")
            return dict(effect={k: math.exp(v) for k, v in effect.items()}, ph=ph, events=counts)
        beta = [v + d for v, d in zip(beta, step, strict=True)]
    raise ValueError("Cox regression did not converge.")


def crossproducts(rows, ratio):
    # Each record contains the upper triangles for within-person deviations
    # and between-person means for one visit count. Include the intercept.
    width = (math.isqrt(1 + 4 * (len(rows[0]) - 2)) - 1) // 2
    length = width * (width + 1) // 2
    if width not in (3, 5, 6, 7) or any(len(r) != 2 + length * 2 for r in rows):
        raise ValueError("Invalid moment dimensions.")
    tri = [0.0] * length
    logdet = 0.0
    for r in rows:
        n, k = r[:2]
        logdet += k * math.log1p(n * ratio)
        weight = n / (1 + n * ratio)
        for j in range(length):
            tri[j] += r[2 + j] + weight * r[2 + length + j]
    return width, tri, logdet


def profile(rows, ratio, nobs):
    width, tri, logdet = crossproducts(rows, ratio)
    # Column order is y, intercept, time, optional arm, time × arm, covariates.
    a = [[0.0] * width for _ in range(width)]
    values = iter(tri)
    for j in range(width):
        for k in range(j, width):
            a[j][k] = a[k][j] = next(values)
    p = width - 1
    target = 1 if width == 3 else 3
    scale = [math.sqrt(a[j][j]) for j in range(1, width)]
    if min(scale) <= 0:
        raise ValueError("No variation.")
    x = [[a[j + 1][k + 1] / s / u for k, u in enumerate(scale)] for j, s in enumerate(scale)]
    rhs = [a[j + 1][0] / s for j, s in enumerate(scale)]
    beta, var = clinical.solve(x, rhs, target)
    rss = a[0][0] - math.sumprod(beta, rhs)
    if rss <= 1e-12 * a[0][0]:
        raise ValueError("Negligible residual variance.")
    residual = rss / (nobs - p)
    # Derivative of the profiled restricted deviance with respect to the
    # variance ratio. Only the between-person weight depends on this ratio.
    # Its derivative is -weight². Solve for a stationary point instead of
    # comparing nearly equal log likelihoods near the maximum.
    deriv = [0.0] * len(tri)
    score = 0.0
    for r in rows:
        weight = r[0] / (1 + r[0] * ratio)
        score += r[1] * weight
        for i in range(len(tri)):
            deriv[i] -= weight**2 * r[2 + len(tri) + i]
    dg = [[0.0] * p for _ in range(p)]
    contrast = [1.0] + [-b / s for b, s in zip(beta, scale, strict=True)]
    drss = []
    for v, (j, k) in zip(deriv, combinations_with_replacement(range(width), 2), strict=True):
        drss.append(v * contrast[j] * contrast[k] * (1 if j == k else 2))
        if j:
            dg[j - 1][k - 1] = dg[k - 1][j - 1] = v / scale[j - 1] / scale[k - 1]
    score += math.fsum(drss) / residual
    # Derivative of log|X'V^-1 X| is trace(G^-1 dG).
    score += math.fsum(clinical.solve(x, row, j)[0][j] for j, row in enumerate(dg))
    for j in range(p):
        pivot = x[j][j]
        if pivot < 1e-9:
            raise ValueError("Collinear mixed model.")
        logdet += math.log(pivot) + 2 * math.log(scale[j])
        for k in range(j + 1, p):
            mult = x[k][j] / pivot
            for i in range(j + 1, p):
                x[k][i] -= mult * x[j][i]
    value = beta[target] / scale[target]
    return (
        (nobs - p) * math.log(residual) + logdet,
        score,
        dict(
            effect=clinical.interval(value, math.sqrt(var * residual) / scale[target]),
            residual=residual,
            interceptVariance=ratio * residual,
            icc=ratio / (1 + ratio),
            slope=beta[1] / scale[1],
        ),
    )


def mixed(rows):
    nobs = sum(r[0] * r[1] for r in rows)

    grid = [0.0] + [float(2**k - 1) for k in range(1, 25)]
    fits = [profile(rows, r, nobs) for r in grid]
    if fits[-1][1] <= 0 and fits[-1][0] <= min(f[0] for f in fits):
        raise ValueError("Variance ratio at upper limit.")
    candidates = [fits[0]]
    for i in range(1, len(grid)):
        if fits[i - 1][1] >= 0 or fits[i][1] < 0:
            continue
        lo, hi = grid[i - 1 : i + 1]
        for _ in range(54):
            mid = (lo + hi) / 2
            if profile(rows, mid, nobs)[1] < 0:
                lo = mid
            else:
                hi = mid
        candidates.append(profile(rows, (lo + hi) / 2, nobs))
    best = min(candidates, key=lambda fit: fit[0])
    return best[2]


def periods(rows):
    """Exploratory landmark at the lower median event time, retaining all ties."""
    half = (sum(r[-1] for r in rows) + 1) // 2
    for row in rows:
        half -= row[-1]
        if half <= 0:
            cut = row[0]
            break
    else:
        raise ValueError("No events.")

    def fit(window):
        try:
            if window:
                return cox(window, True)
        except (ArithmeticError, ValueError):
            pass
        return dict(warning="Insufficient overlap or unstable estimate for this period.")

    # Administrative censoring at the landmark, then a conditional model
    # among those still under observation and event-free after the landmark.
    early = [r if r[0] <= cut else [cut, *r[1:-1], 0] for r in rows]
    late = [r for r in rows if r[0] > cut]
    return dict(cut=cut, early=fit(early), late=fit(late))


def execute(stage, rows):
    if not rows:
        return dict(warning="Insufficient complete observations.")
    if len(rows) > LIMIT or any(
        len(r) > 58 or any(type(v) not in (float, int) or not math.isfinite(v) for v in r)
        for r in rows
    ):
        raise ValueError("Invalid grouped measurements.")
    try:
        if stage in ("cox", "crudeCox"):
            result = cox(rows, stage == "cox")
            if stage == "cox" and result.get("ph") is not None and result["ph"] < 0.05:
                result["periods"] = periods(rows)
            return result
        if stage == "mixed":
            return mixed(rows)
        if stage == "within":
            # Demeaning each participant removes all time-invariant terms.
            width, _, _ = crossproducts(rows, 0)

            def element(i, j):
                return math.fsum(r[2 + i * width - i * (i - 1) // 2 + j - i] for r in rows)

            xy, xx = element(0, 2), element(2, 2)
            if width == 3:
                return dict(estimate=xy / xx)
            xy1, xx1 = element(0, 4), element(4, 4)
            return dict(estimate=xy1 / xx1 - (xy - xy1) / (xx - xx1))
        return clinical.execute(stage, rows)
    except (ArithmeticError, ValueError):
        return dict(
            warning="Fit withheld. Check variation, group sizes, collinearity and model convergence."
        )


def report(groups, specs, saved=False):
    cohorts = []
    for g, plans in zip(groups, specs, strict=True):
        endpoints = []
        for data, spec in zip(g["endpoints"], plans, strict=True):
            result = {k: v for k, v in data.items() if k not in ("rows", "outputs")}
            for stage in stages(spec):
                result[stage] = data["outputs"][stage] if saved else execute(stage, data["rows"])
            endpoints.append(result)
        cohorts.append(dict(total=g["total"], complete=g["complete"], endpoints=endpoints))
    return dict(cohorts=cohorts)


if __name__ == "__main__":
    saved = json.loads(Path("moments.json").read_text())
    actual = report(saved["groups"], saved["endpoints"])
    if not clinical.matches(saved["report"], actual):
        raise ValueError("Replay differs")
    print(json.dumps(actual, allow_nan=False))
    print("All estimates reproduced from batch statistics.")
