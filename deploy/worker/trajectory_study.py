"""Coordinator and offline replay for grouped longitudinal investigations."""

import json
import math
import random
from itertools import combinations_with_replacement
from pathlib import Path

if __package__:
    from . import trajectory as base
else:
    import trajectory as base

dot = math.sumprod
STAGES = ("spline", "cv", "impute")
CANDIDATES = ("linear", "quadratic", "spline")
FOLDS = 5
DRAWS = 20
SEED = 78341


def spline(z):
    # Restricted cubic basis, natural beyond the two training boundaries.
    def d(k):
        return (max(0, z - k) ** 3 - max(0, z - 1) ** 3) / (1 - k)

    return [1.0, z, d(-1) - d(1 / 3), d(-1 / 3) - d(1 / 3)]


def design(z, nc, kind):
    if kind != "spline":
        return base.basis(z, nc, kind == "quadratic")
    return [(j, x) for j in range(min(nc, 2)) for x in spline(z)] + [(j, 1.0) for j in range(2, nc)]


def prepare(rows, scale):
    """Project [outcome, spline design] onto the random intercept and time.
    Use the same profiled REML solver as the deployed linear/quadratic worker."""
    nc = rows[0]["nc"]
    dim = len(design(0, nc, "spline")) + 1
    pairs = list(combinations_with_replacement(range(dim), 2))
    total = [0.0] * len(pairs)
    blocks = []
    for row in rows:
        m = row["matrix"]
        z = [(t - scale[0]) / scale[1] for t in row["times"]]
        intercept = [[0.0] * len(m) for _ in range(dim)]
        slope = [[0.0] * len(m) for _ in range(dim)]
        for j, t in enumerate(z):
            layout = [(nc + j, 1.0), *design(t, nc, "spline")]
            for i, (a, x) in enumerate(layout):
                intercept[i][a] += x
                slope[i][a] += x * t
            for p, (i, k) in enumerate(pairs):
                a, x = layout[i]
                b, y = layout[k]
                total[p] += m[a][b] * x * y
        u = [[dot(line, v) for line in m] for v in intercept]
        v = [[dot(line, w) for line in m] for w in slope]
        terms = [
            (
                dot(u[i], intercept[j]),
                dot(u[i], slope[j]) + dot(v[i], intercept[j]),
                dot(v[i], slope[j]),
            )
            for i, j in pairs
        ]
        blocks.append((m[0][0], len(z), math.fsum(z), dot(z, z), terms))
    return total, blocks, pairs, dim


def fit(rows, kind, scale=None):
    times = {t for r in rows for t in r["times"]}
    if len(times) < (4 if kind == "spline" else 3):
        raise ValueError("Insufficient distinct times for " + kind + ".")
    nc = rows[0]["nc"]
    matrices = [r["matrix"] for r in rows if len(r["times"]) >= 3]
    n = sum(m[0][0] for m in matrices)
    treated = sum(m[0][1] for m in matrices) if nc > 1 else n / 2
    if n < 30 or min(treated, n - treated) < 10:
        raise ValueError("Insufficient repeated observations for " + kind + ".")
    center, unit = scale or [(min(times) + max(times)) / 2, (max(times) - min(times)) / 2]
    prepared = (
        prepare(rows, (center, unit))
        if kind == "spline"
        else base.prepare(rows, (center, unit), kind == "quadratic")
    )
    _, _, beta, inv, var, cov = base.optimize(prepared)
    return dict(scale=[center, unit], beta=beta, inv=inv, var=var, cov=cov, kind=kind, nc=nc)


def contrasts(model):
    """Change since the earliest time, or arm difference in that change."""
    center, unit = model["scale"]
    nc, kind = model["nc"], model["kind"]
    start = design(-1, nc, kind)
    curve = []
    for i in range(21):
        z = i / 10 - 1
        x = [
            v - w if j == int(nc > 1) else 0.0
            for (j, v), (_, w) in zip(design(z, nc, kind), start, strict=True)
        ]
        curve.append(
            dict(
                time=center + unit * z,
                **base.interval(model["beta"], model["inv"], model["var"], x),
            )
        )
    return curve


def merge(rows):
    """Collapse across folds and gap patterns for equal observed schedules."""
    out = {}
    for row in rows:
        key = tuple(row["times"])
        if key not in out:
            out[key] = dict(
                times=list(key), nc=row["nc"], matrix=[line.copy() for line in row["matrix"]]
            )
        else:
            for dest, src in zip(out[key]["matrix"], row["matrix"], strict=True):
                for j, v in enumerate(src):
                    dest[j] += v
    return list(out.values())


def score(model, rows, by_time=None):
    """Exact visit-weighted errors for previously unseen people, with no BLUPs."""
    center, unit = model["scale"]
    nc = model["nc"]
    early = [0.0, 0.0, 0.0]
    late = [0.0, 0.0, 0.0]
    total = 0
    for row in rows:
        m = row["matrix"]
        for j, time in enumerate(row["times"]):
            total += m[0][0]
            z = (time - center) / unit
            if abs(z) > 1 + 1e-12:
                continue
            residual = [0.0] * len(m)
            residual[nc + j] = 1.0
            for b, (k, x) in zip(model["beta"], design(z, nc, model["kind"]), strict=True):
                residual[k] -= b * x
            error = dot(residual, [dot(residual, line) for line in m])
            if error < 0 or not math.isfinite(error):
                raise ValueError("Insufficient precision for prediction.")
            if by_time is not None:
                bucket = by_time.setdefault(time, [0.0, 0.0])
                bucket[0] += m[0][0]
                bucket[1] += error
            part = early if z <= 0 else late
            part[0] += m[0][0]
            part[1] += dot(residual, m[0])
            part[2] += error
    used = early[0] + late[0]
    if not used:
        raise ValueError("No observed visits overlap the training window.")
    mse = (early[2] + late[2]) / used
    bias = (early[1] + late[1]) / used
    return dict(
        total=total,
        used=used,
        rmse=math.sqrt(mse),
        bias=bias,
        centered=math.sqrt(max(0, mse - bias**2)),
        early=early[1] / early[0] if early[0] else None,
        late=late[1] / late[0] if late[0] else None,
    )


def cross_validate(patterns):
    folds = []
    errors = dict.fromkeys(CANDIDATES, 0.0)
    for i in range(FOLDS):
        train = merge(r for r in patterns if r["fold"] != i)
        test = merge(r for r in patterns if r["fold"] == i)
        if not test:
            raise ValueError("An empty participant fold prevents validation.")
        fold = dict(people=sum(r["matrix"][0][0] for r in test), rmse={})
        for kind in list(errors):
            try:
                v = score(fit(train, kind), test)
                fold["omitted"] = v["total"] - v["used"]
            except (ArithmeticError, ValueError):
                del errors[kind]
                continue
            fold["visits"] = v["used"]
            fold["rmse"][kind] = v["rmse"]
            errors[kind] += v["used"] * v["rmse"] ** 2
        if not errors:
            raise ValueError(
                "Five-fold validation needs stable training fits and overlapping visits in every fold."
            )
        folds.append(fold)
    visits = sum(f["visits"] for f in folds)
    rmse = {k: math.sqrt(v / visits) for k, v in errors.items()}
    return dict(
        folds=folds,
        visits=visits,
        omitted=sum(f["omitted"] for f in folds),
        people=sum(f["people"] for f in folds),
        rmse=rmse,
        selected=min(rmse, key=rmse.get),
        excluded=[k for k in CANDIDATES if k not in errors],
    )


def factors(matrix, limit):
    """Rank rows R with R'R = matrix. Allow singular arm and small schedule blocks."""
    rows = []
    for i, line in enumerate(matrix):
        d = line[i] - math.fsum(r[i] ** 2 for r in rows)
        if d < -1e-10 * abs(line[i]):
            raise ValueError("Unstable grouped covariance.")
        if d <= 1e-12 * abs(line[i]) or len(rows) >= limit:
            continue
        rows.append(
            [0.0] * i
            + [
                (line[j] - math.fsum(r[i] * r[j] for r in rows)) / math.sqrt(d)
                for j in range(i, len(line))
            ]
        )
    for i, line in enumerate(matrix):
        for j, x in enumerate(line):
            if abs(x - math.fsum(r[i] * r[j] for r in rows)) > 1e-9 * math.sqrt(
                abs(line[i] * matrix[j][j])
            ):
                raise ValueError("Insufficient precision in grouped covariance.")
    return rows


def normals(rng, n):
    return [rng.gauss(0, 1) for _ in range(n)]


def residual_rows(rng, df, n):
    # The orthogonal complement contributes only a Wishart residual cross-product.
    # Bartlett factorization keeps work independent of participant count.
    if df < n:
        for _ in range(df):
            yield normals(rng, n)
    else:
        for i in range(n):
            yield (
                [0.0] * i + [math.sqrt(rng.gammavariate((df - i) / 2, 2))] + normals(rng, n - i - 1)
            )


def conditional(row, model):
    nc = row["nc"]
    center, unit = model["scale"]
    g, h, k = model["cov"]
    times = row["times"] + row["gaps"]
    z = [(t - center) / unit for t in times]
    if len(times) > 24 or max(map(abs, z)) > 1 + 1e-12:
        raise ValueError("Recorded gaps exceed 24 total visits or fall outside observed follow-up.")
    n = len(row["times"])
    v = [
        [model["var"] * (g + h * (a + b) + k * a * b + (i == j)) for j, b in enumerate(z)]
        for i, a in enumerate(z)
    ]
    inv, _ = base.inverse_and_logdet([line[:n] for line in v[:n]])
    weights = [[dot(line[:n], col) for col in inv] for line in v[n:]]
    cov = [
        [x - dot(w, v[j][:n]) for j, x in enumerate(line[n:], n)]
        for w, line in zip(weights, v[n:], strict=True)
    ]
    errors = factors(cov, len(weights))
    if len(errors) != len(weights):
        raise ValueError("Singular imputation covariance.")
    size = int(row["matrix"][0][0])
    observed = factors(row["matrix"], size)
    order = list(range(nc)) + [nc + j for j in sorted(range(len(z)), key=times.__getitem__)]
    layout = [design(t, nc, model["kind"]) for t in z]

    def draw(rng, beta):
        # Conditional mean at missing visits: Xm beta + Vmo Voo^-1 (Yo-Xo beta).
        fixed = []
        for columns in layout:
            coef = [0.0] * nc
            for b, (j, x) in zip(beta, columns, strict=True):
                coef[j] += b * x
            fixed.append(coef)
        mapping = [
            [a - dot(w, col) for a, col in zip(f, zip(*fixed[:n], strict=True), strict=True)] + w
            for f, w in zip(fixed[n:], weights, strict=True)
        ]
        samples = []

        def add(r, noise):
            filled = r + [
                dot(r, mu) + dot(noise, col)
                for mu, col in zip(mapping, zip(*errors, strict=True), strict=True)
            ]
            samples.append([filled[j] for j in order])

        for r in observed:
            add(r, normals(rng, len(errors)))
        for noise in residual_rows(rng, size - len(observed), len(errors)):
            add([0.0] * (nc + n), noise)
        columns = list(zip(*samples, strict=True))
        return dict(
            nc=nc, times=sorted(times), matrix=[[dot(a, b) for a in columns] for b in columns]
        )

    return draw


def pool(points):
    n = len(points)
    estimate = math.fsum(p["estimate"] for p in points) / n
    within = math.fsum(((p["high"] - p["low"]) / (2 * base.clinical.Z)) ** 2 for p in points) / n
    between = math.fsum((p["estimate"] - estimate) ** 2 for p in points) / (n - 1)
    return dict(
        time=points[0]["time"],
        within=within,
        between=between,
        **base.clinical.interval(estimate, math.sqrt(within + (1 + 1 / n) * between)),
    )


def impute(data):
    if data.get("imputeWarning"):
        return dict(warning=data["imputeWarning"])
    rows = merge(data["patterns"])
    gaps = [r for r in data["patterns"] if r["gaps"]]
    if not gaps:
        return dict(
            warning="No recorded missing outcomes with observed baseline variables and at least one usable visit."
        )
    # Prespecified order, independent of predictive performance and any second cohort.
    for kind in reversed(CANDIDATES):
        try:
            model = fit(rows, kind)
            break
        except (ValueError, ArithmeticError):
            continue
    else:
        raise ValueError("No stable observed model for multiple imputation.")
    rng = random.Random(SEED)
    beta = model["beta"]
    chol = factors(model["inv"], len(beta))
    if len(chol) != len(beta):
        raise ValueError("Singular fixed-effect covariance.")
    complete = merge(r for r in data["patterns"] if not r["gaps"])
    draws = [conditional(r, model) for r in gaps]
    curves = []
    for _ in range(DRAWS):
        noise = normals(rng, len(beta))
        sampled = [
            b + math.sqrt(model["var"]) * dot(col, noise)
            for b, col in zip(beta, zip(*chol, strict=True), strict=True)
        ]
        filled = merge([*complete, *(draw(rng, sampled) for draw in draws)])
        if len(filled) > 96:
            raise ValueError("Too many completed visit schedules.")
        curves.append(contrasts(fit(filled, kind, model["scale"])))
    return dict(
        kind=kind,
        draws=DRAWS,
        seed=SEED,
        observed=contrasts(model)[-1],
        people=sum(r["matrix"][0][0] for r in gaps),
        visits=sum(r["matrix"][0][0] * len(r["gaps"]) for r in gaps),
        curve=[pool(p) for p in zip(*curves, strict=True)],
    )


def execute(stage, data):
    if stage not in STAGES:
        raise ValueError("Unknown trajectory review.")
    try:
        if stage == "spline":
            m = fit(data["rows"], "spline")
            center, unit = m["scale"]
            return dict(
                beta=m["beta"],
                scale=m["scale"],
                knots=[center - unit / 3, center + unit / 3],
                slopeSD=math.sqrt(m["var"] * m["cov"][2]) / unit,
                curve=contrasts(m),
            )
        if data.get("reviewWarning"):
            return dict(warning=data["reviewWarning"])
        if stage == "cv":
            return cross_validate(data["patterns"])
        return impute(data)
    except (ValueError, ArithmeticError) as exc:
        return dict(warning=f"Check withheld. {exc}")


def population(data):
    # Exactly one contribution per evaluable person, regardless of visit count.
    nc = data["rows"][0]["nc"]
    n = data["participants"] - data["empty"]

    def moment(i, j):
        return math.fsum(r["matrix"][i][j] for r in data["rows"]) / n

    return [(moment(0, i), max(0, moment(i, i) - moment(0, i) ** 2)) for i in range(1, nc)]


def investigate(groups, cohorts, roles):
    a, b = [c["endpoints"][0] for c in cohorts]
    source, target = [g["endpoints"][0] for g in groups]
    if "selected" not in a["cv"]:
        return dict(warning="No source model passed participant validation.")
    chosen = a["cv"]["selected"]
    if "beta" not in a[chosen]:
        return dict(warning="The selected model could not be refit on the full source cohort.")
    scores = {}
    by_time = {}
    for kind in a["cv"]["rmse"]:
        if "beta" in a[kind]:
            scores[kind] = score(
                dict(**a[kind], kind=kind, nc=len(roles) - 2),
                target["rows"],
                by_time if kind == chosen else None,
            )
    v = scores[chosen]
    shifts = []
    for role, (x, vx), (y, vy) in zip(
        roles[3:], population(source), population(target), strict=True
    ):
        sd = math.sqrt((vx + vy) / 2)
        shifts.append(
            dict(role=role, source=x, target=y, standardized=(y - x) / sd if sd else None)
        )
    missing = [1 - g["complete"] / g["total"] for g in groups]
    reference = a["cv"]["rmse"][chosen]
    local = b["cv"].get("rmse", {}).get(chosen) if not b["cv"].get("omitted") else None
    findings = []
    # Separate a change in the visit mix from a change in errors at the same time.
    counts = {}
    for row in source["rows"]:
        for t in row["times"]:
            counts[t] = counts.get(t, 0) + row["matrix"][0][0]
    standardized = None
    if (
        not a["cv"]["omitted"]
        and counts.keys() <= by_time.keys()
        and all(by_time[t][0] >= 10 for t in counts)
    ):
        standardized = math.sqrt(
            math.fsum(n * by_time[t][1] / by_time[t][0] for t, n in counts.items())
            / sum(counts.values())
        )
    contrast = None
    if "curve" in b[chosen] and a[chosen]["scale"] == b[chosen]["scale"]:
        x, y = a[chosen]["curve"][-1], b[chosen]["curve"][-1]
        se = math.hypot(x["high"] - x["low"], y["high"] - y["low"]) / (2 * base.clinical.Z)
        contrast = base.clinical.interval(y["estimate"] - x["estimate"], se)
        if x["estimate"] * y["estimate"] < 0:
            findings.append(
                "The fitted end-of-window changes have opposite signs. Review the uncertainty before inferring a reversal."
            )
        elif contrast["low"] > 0 or contrast["high"] < 0:
            findings.append(
                "The estimated changes have similar directions but the interval for their difference excludes zero."
            )
        else:
            findings.append(
                "The direction of change agrees across cohorts. The interval for the difference includes zero and does not establish equivalence."
            )
    if v["used"] < v["total"]:
        findings.append(
            "Follow-up extends beyond training support. Error comparisons cover only overlapping times in the second file."
        )
    if v["rmse"] > reference:
        if standardized is not None:
            findings.append(
                "Excess error persists after matching visit frequencies."
                if standardized > reference
                else "Excess error disappears when times are weighted as in the training cohort. Review differences in visit schedules."
            )
        if v["centered"] <= reference:
            findings.append(
                "A constant offset could account for the observed excess error. Check measurement calibration and baseline severity."
            )
        else:
            fraction = v["bias"] ** 2 / (v["rmse"] ** 2 - reference**2)
            findings.append(
                f"Subtracting the average prediction error removes {fraction:.1%} of the excess mean squared error in this sample. Check calibration and measurement differences before transferring the model."
            )
        if local is not None and v["used"] == v["total"]:
            if local < v["rmse"]:
                findings.append(
                    "Refitting the same trajectory within the second cohort reduced held-out error. Test any recalibration in fresh data."
                )
            else:
                findings.append(
                    "Local refitting did not reduce held-out error. Re-estimating coefficients alone may be insufficient."
                )
    else:
        findings.append(
            "The frozen model showed no increase in observed prediction error relative to source cross-validation."
        )
    if v["early"] is not None and v["late"] is not None and v["early"] * v["late"] < 0:
        findings.append(
            "Mean residuals change sign across follow-up. Inspect time-dependent miscalibration."
        )
    if any(s["rmse"] < v["rmse"] for s in scores.values()):
        findings.append(
            "The source winner lost its advantage in the second cohort. Its selection remains fixed."
        )
    return dict(
        selected=chosen,
        standardized=standardized,
        contrast=contrast,
        reference=reference,
        scores=scores,
        shifts=shifts,
        missing=missing,
        local=local,
        findings=findings,
    )


def report(groups, specs, saved=False):
    stripped = []
    for group in groups:
        endpoint = group["endpoints"][0]
        clean = {
            k: v
            for k, v in endpoint.items()
            if k not in ("patterns", "reviewWarning", "imputeWarning")
        }
        stripped.append(dict(group, endpoints=[clean]))
    result = base.report(stripped, specs, saved)
    for g, c in zip(groups, result["cohorts"], strict=True):
        data = g["endpoints"][0]
        for stage in STAGES:
            c["endpoints"][0][stage] = data["outputs"][stage] if saved else execute(stage, data)
    if len(groups) == 2:
        try:
            result["transfer"] = investigate(groups, result["cohorts"], specs[0][0]["roles"])
        except (ValueError, ArithmeticError) as exc:
            result["transfer"] = dict(warning=str(exc))
    return result


if __name__ == "__main__":
    saved = json.loads(Path("moments.json").read_text())
    actual = report(saved["groups"], saved["endpoints"])
    if not base.clinical.matches(saved["report"], actual):
        raise ValueError("Replay differs")
    print(json.dumps(actual, allow_nan=False))
    print("All estimates reproduced from batch statistics.")
