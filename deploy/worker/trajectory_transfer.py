"""Choose a population calibration in B and test one frozen rule in C."""

import json
import math
from pathlib import Path

if __package__:
    from . import trajectory_study as study
else:
    import trajectory_study as study

MIN_GAIN = 0.05
MIN_PEOPLE = 30
dot = math.sumprod


def residuals(model, row):
    """For each time, observed minus the frozen A prediction as a linear form."""
    center, unit = model["scale"]
    nc = row["nc"]
    for j, time in enumerate(row["times"]):
        z = (time - center) / unit
        if abs(z) > 1 + 1e-12:
            continue
        v = [0.0] * len(row["matrix"])
        v[nc + j] = 1.0
        for b, (i, x) in zip(model["beta"], study.design(z, nc, model["kind"]), strict=True):
            v[i] -= b * x
        yield z, v


def calibrate(model, rows, kind):
    """Least squares on B residuals, with time on the frozen A scale."""
    n = s = q = r = p = 0.0
    for row in rows:
        m = row["matrix"]
        for z, v in residuals(model, row):
            err = dot(m[0], v)
            n += m[0][0]
            s += m[0][0] * z
            q += m[0][0] * z * z
            r += err
            p += z * err
    if n == 0 or (kind == "drift" and q - s * s / n < 1e-8 * n):
        raise ValueError("Not enough shared follow-up.")
    slope = (p - s * r / n) / (q - s * s / n) if kind == "drift" else 0.0
    return [(r - slope * s) / n, slope]


def loss(model, rows, coefficients):
    """Paired MSE reduction, sandwich SE with people as independent clusters.

    For fixed additive change d, old squared error minus new squared error
    equals 2*d*residual - d*d. Summing its linear form per time within each
    schedule gives exact first and second moments of participant totals.
    """
    original = adjusted = visits = people = total = 0.0
    blocks = []
    a, b = coefficients
    for row in rows:
        m = row["matrix"]
        reduction = [0.0] * len(m)
        count = 0
        total += len(row["times"]) * m[0][0]
        for z, v in residuals(model, row):
            d = a + b * z
            original += dot(v, [dot(line, v) for line in m])
            for i, x in enumerate(v):
                reduction[i] += 2 * d * x
            reduction[0] -= d * d
            v[0] -= d
            adjusted += dot(v, [dot(line, v) for line in m])
            count += 1
        if count:
            visits += count * m[0][0]
            people += m[0][0]
            blocks.append((m, count, reduction))
    if people < 2 or original <= 0 or adjusted < 0 or not math.isfinite(original + adjusted):
        raise ValueError("Insufficient overlap or precision for paired prediction errors.")
    mean = (original - adjusted) / visits
    squares = []
    for m, count, v in blocks:
        v[0] -= mean * count
        squares.append(dot(v, [dot(line, v) for line in m]))
    se = math.sqrt(math.fsum(squares) * people / (people - 1)) / visits
    return dict(
        people=people,
        visits=visits,
        total=total,
        original=math.sqrt(original / visits),
        adjusted=math.sqrt(adjusted / visits),
        gain=1 - math.sqrt(adjusted / original),
        reduction=study.base.clinical.interval(mean, se),
    )


def choose(report, second):
    """Only the first two cohorts enter this function."""
    transfer = report["transfer"]
    if "selected" not in transfer:
        return dict(warning=transfer["warning"])
    selected = transfer["selected"]
    fit = report["cohorts"][0]["endpoints"][0][selected]
    model = dict(kind=selected, scale=fit["scale"], beta=fit["beta"])
    out = dict(
        model=model,
        threshold=MIN_GAIN,
        minimum=MIN_PEOPLE,
        strategies={},
        reference=transfer["reference"],
        selected="unchanged",
        coefficients=[0.0, 0.0],
    )
    baseline = transfer["scores"][selected]
    if baseline["rmse"] <= transfer["reference"]:
        return dict(out, reason="Prediction error did not rise in the second cohort.")
    if not second.get("patterns") or baseline["used"] != baseline["total"]:
        return dict(
            out, reason="Complete overlap and participant folds are required for calibration."
        )
    best = None
    for kind in ("offset", "drift"):
        try:
            squared = visits = people = 0.0
            for i in range(study.FOLDS):
                train = [r for r in second["patterns"] if r["fold"] != i]
                held = [r for r in second["patterns"] if r["fold"] == i]
                fit = calibrate(model, train, kind)
                check = loss(model, held, fit)
                squared += check["visits"] * check["adjusted"] ** 2
                visits += check["visits"]
                people += check["people"]
            if people < MIN_PEOPLE or visits != baseline["total"]:
                continue
            rmse = math.sqrt(squared / visits)
            out["strategies"][kind] = rmse
            if best is None or rmse < best[0]:
                best = (rmse, kind)
        except (ArithmeticError, ValueError):
            continue
    if not best:
        return dict(
            out, reason="Insufficient independent participants or stable folds for calibration."
        )
    if best[0] > (1 - MIN_GAIN) * baseline["rmse"]:
        return dict(
            out, reason="Neither eligible correction met the required reduction in held-out error."
        )
    return dict(out, selected=best[1], coefficients=calibrate(model, second["rows"], best[1]))


def confirm(protocol, third, first):
    if "warning" in protocol:
        return dict(verdict="withheld", reason=protocol["warning"])
    model = protocol["model"]
    try:
        check = loss(model, third["rows"], protocol["coefficients"])
    except (ArithmeticError, ValueError) as exc:
        return dict(verdict="withheld", reason=str(exc))
    result = dict(check=check)
    if check["people"] < protocol["minimum"] or check["visits"] != check["total"]:
        return dict(
            result,
            verdict="withheld",
            reason="The third cohort needs at least 30 evaluable participants and full time coverage.",
        )
    # The independent effect comparison never feeds back into either prediction.
    try:
        refit = study.fit(third["rows"], model["kind"])
        if refit["scale"] == model["scale"]:
            x = first[model["kind"]]["curve"][-1]
            y = study.contrasts(refit)[-1]
            se = math.hypot(x["high"] - x["low"], y["high"] - y["low"]) / (
                2 * study.base.clinical.Z
            )
            result["change"] = dict(
                source=x,
                third=y,
                difference=study.base.clinical.interval(y["estimate"] - x["estimate"], se),
            )
    except (ArithmeticError, ValueError):
        pass
    if protocol["selected"] == "unchanged":
        return dict(result, verdict="unchanged", reason=protocol["reason"])
    if check["gain"] >= protocol["threshold"] and check["reduction"]["low"] > 0:
        return dict(
            result,
            verdict="supported",
            reason="The locked correction improved prediction in the third cohort and cleared both checks. "
            + (
                "Observed error remained above the first cohort’s cross-validation estimate."
                if check["adjusted"] > protocol["reference"]
                else "Observed error was at or below the first cohort’s cross-validation estimate."
            ),
        )
    if check["reduction"]["high"] < 0:
        return dict(
            result,
            verdict="worse",
            reason="The correction increased prediction error in the third cohort. Retain the original model for comparison.",
        )
    return dict(
        result,
        verdict="unconfirmed",
        reason="The third cohort did not establish the required improvement. Keep the original model and treat the correction as exploratory.",
    )


def report(groups, specs, saved=False, locked=None):
    discovery = study.report(groups[:2], specs, saved)
    protocol = choose(discovery, groups[1]["endpoints"][0])
    if len(groups) == 2:
        return dict(discovery, proposal=protocol)
    if locked is not None and protocol != locked:
        raise ValueError("The registered calibration changed.")
    result = confirm(protocol, groups[2]["endpoints"][0], discovery["cohorts"][0]["endpoints"][0])
    return dict(discovery, confirmation=dict(protocol=protocol, **result))


if __name__ == "__main__":
    saved = json.loads(Path("moments.json").read_text())
    actual = report(saved["groups"], saved["endpoints"])
    if not study.base.clinical.matches(saved["report"], actual):
        raise ValueError("Replay differs")
    print(json.dumps(actual, allow_nan=False))
    print("All estimates reproduced from batch statistics.")
