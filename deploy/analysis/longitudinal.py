"""Aggregate longitudinal checks for linked continuous outcomes on an elapsed-time axis."""

import math

import numpy as np
from scipy.optimize import minimize_scalar

if __package__:
    from .curves import trajectories
    from .library import Unsupported, require
    from .stored import extreme_values
else:
    from curves import trajectories
    from library import Unsupported, require
    from stored import extreme_values


def mixed(y, x, ids):
    """Profile REML for residual variance times (I + r 11') within each person.

    Split the sufficient statistics into within-person scatter and weighted
    person means. Only the small between-person cross product varies with r.
    """
    _, group, counts = np.unique(ids, return_inverse=True, return_counts=True)
    n, p = len(y), x.shape[1] + 1
    if len(counts) < 12 or np.sum(counts > 1) < 5 or n <= p:
        return
    scale = x.std(axis=0)
    if not np.all(scale > 0) or not y.std() > 0:
        return
    z = np.column_stack([np.ones(n), (x - x.mean(axis=0)) / scale, y - y.mean()])
    means = np.zeros((len(counts), p + 1))
    np.add.at(means, group, z)
    means /= counts[:, None]
    centered = z - means[group]
    within = centered.T @ centered
    df = n - p

    def evaluate(log1pr, estimates=False):
        r = math.expm1(log1pr)
        denom = 1 + counts * r
        cross = within + means.T @ (means * (counts / denom)[:, None])
        design = cross[:p, :p]
        sign, logdet = np.linalg.slogdet(design)
        if sign <= 0 or np.linalg.cond(design) > 1e12:
            raise np.linalg.LinAlgError
        beta = np.linalg.solve(design, cross[:p, p])
        rss = cross[p, p] - beta @ cross[:p, p]
        if rss <= 1e-13 * cross[p, p]:
            raise np.linalg.LinAlgError
        if not estimates:
            return df * math.log(rss / df) + logdet + np.log(denom).sum()
        sigma = math.sqrt(rss / df)
        slopes = beta[1:] / scale
        se = sigma * np.sqrt(np.diag(np.linalg.inv(design))[1:]) / scale
        if not np.all(np.isfinite(se)) or np.any(se <= 0):
            return
        effects = [
            dict(
                value=float(b),
                low=float(b - 1.959963984540054 * s),
                high=float(b + 1.959963984540054 * s),
            )
            for b, s in zip(slopes, se, strict=True)
        ]
        return dict(effects=effects, residual=sigma, icc=r / (1 + r))

    try:
        # Include the exact zero-variance boundary. Reject an unresolved upper boundary.
        best = minimize_scalar(evaluate, bounds=(0, 20), method="bounded", options={"xatol": 1e-8})
        if not best.success or best.x > 19.999:
            return
        return evaluate(0 if evaluate(0) <= best.fun else best.x, True)
    except np.linalg.LinAlgError:
        return


def sensitivity(y, x, ids, mask):
    used = int(mask.sum())
    participants = len(np.unique(ids[mask]))
    fit = mixed(y[mask], x[mask], ids[mask]) if used >= 12 else None
    result = dict(used=used, participants=participants)
    if fit:
        result["effect"] = fit["effects"][0]
    return result


def quality_checks(y, x, ids, valid, columns, plan, schedule):
    """Preserve every primary record. Evaluate fixed alternatives on the same scale."""
    concentration = {
        b["field"] for b in plan.get("bindings") or [] if "/" in (b.get("target") or "")
    }
    flagged = np.zeros(len(y), dtype=bool)
    fields = []
    for j, field in enumerate(columns):
        if field == plan["visit"] or field in plan["categorical"]:
            continue
        v = y if j == 0 else x[:, j - 1]
        negative = v < 0 if field in concentration else np.zeros(len(y), dtype=bool)
        extreme = extreme_values(v)
        flagged |= negative | extreme
        fields.append(dict(field=field, extreme=int(extreme.sum()), negative=int(negative.sum())))
    audit = dict(fields=fields, flagged=int(flagged.sum()))
    if (flagged & valid).any():
        audit["screened"] = sensitivity(y, x, ids, valid & ~flagged)
    if not plan.get("window"):
        return audit

    days = plan["window"]["days"]
    windows = []
    audit["lab"] = dict(
        noPrior=schedule["no_prior"],
        stale=schedule["stale"],
        missing=int(np.isnan(x[:, 0]).sum()),
        windows=windows,
    )
    if days > 1:
        eligible = np.asarray(schedule["short"], dtype=bool)
        windows.append(
            dict(
                days=days // 2,
                matched=int(eligible.sum()),
                **sensitivity(y, x, ids, valid & eligible),
            )
        )
    if days == 365:
        return audit
    wide = dict(days=min(365, days * 2), matched=len(y))
    windows.append(wide)
    if "wide_rows" not in schedule:
        wide.update(sensitivity(y, x, ids, valid))
        return audit

    # The wider population includes all primary records. Recoding the same two
    # sorted labels preserves the contrast. A third label invalidates this fit.
    if __package__:
        from .investigate import matrix
    else:
        from investigate import matrix
    try:
        expanded, _ = matrix(
            schedule.pop("wide_rows"), [*columns, plan["key"]], plan["categorical"], "repeated"
        )
    except Unsupported:
        wide.update(invalid=True, matched=schedule["wide_count"])
        return audit
    predictors = expanded[:, 1:-1]
    if plan["visit"] not in columns:
        predictors = np.column_stack([predictors, schedule["wide_times"]])
    wide.update(
        matched=len(expanded),
        **sensitivity(expanded[:, 0], predictors, expanded[:, -1], ~np.isnan(expanded).any(axis=1)),
    )
    return audit


def longitudinal(values, columns, plan, schedule):
    times = np.asarray(schedule["times"])
    prior = np.asarray(schedule["prior"], dtype=bool)
    incomplete = np.asarray(schedule["incomplete"], dtype=bool)
    y, x, ids = values[:, 0], values[:, 1:-1], values[:, -1]
    if plan["visit"] not in columns:
        x = np.column_stack([x, times])
    valid = ~np.isnan(values).any(axis=1)
    outcome_gap = np.isnan(y) & ~np.isnan(x).any(axis=1)
    complete_ids = ids[valid]
    _, group, counts = np.unique(complete_ids, return_inverse=True, return_counts=True)
    # Rows are ordered by participant and actual offset by the alignment step.
    gaps = np.diff(times[valid])[np.diff(complete_ids) == 0]
    # Distinct decimal offsets must remain distinct at model precision.
    require(len(gaps) and gaps.min() > 0, "panel")
    last = np.full(int(ids.max()) + 1, -np.inf)
    np.maximum.at(last, complete_ids.astype(int), times[valid])
    after = outcome_gap & (times > last[ids.astype(int)]) & np.isfinite(last[ids.astype(int)])
    intact = valid & ~np.isin(ids, ids[~valid | incomplete])
    out = dict(
        time=plan["visit"],
        minGap=float(gaps.min()),
        maxGap=float(gaps.max()),
        intact=int(intact.sum()),
        sameDay=int((valid & ~prior).sum()),
        gaps=int(outcome_gap.sum()),
        trailing=int(after.sum()),
        changing=0,
    )
    if plan.get("unit") == "visit":
        out["quality"] = quality_checks(y, x, ids, valid, columns, plan, schedule)
    main = mixed(y[valid], x[valid], complete_ids)
    if not main:
        return out
    out.update(effect=main["effects"][0], icc=main["icc"], residual=main["residual"])
    time_index = columns.index(plan["visit"]) - 1 if plan["visit"] in columns else x.shape[1] - 1
    out["trajectory"] = trajectories(y, x, ids, times, time_index, valid, outcome_gap)
    if schedule["varying"]:
        exposure = x[valid, 0]
        center = np.bincount(group, weights=exposure) / counts
        low = np.full(len(counts), np.inf)
        high = -low
        np.minimum.at(low, group, exposure)
        np.maximum.at(high, group, exposure)
        out["changing"] = int(np.sum(high > low))
        if out["changing"] >= 5:
            split = np.column_stack([exposure - center[group], center[group], x[valid, 1:]])
            decomposed = mixed(y[valid], split, complete_ids)
            if decomposed:
                out.update(within=decomposed["effects"][0], between=decomposed["effects"][1])

    for label, subset in (("complete", intact), ("exact", valid & ~prior)):
        if subset.sum() < valid.sum():
            check = mixed(y[subset], x[subset], ids[subset])
            if check:
                out[label] = check["effects"][0]

    if outcome_gap.any():
        # Fixed-effect predictions with shrunken random intercepts for participants
        # with prior or subsequent outcomes. No invented times or lab measurements.
        slopes = np.array([e["value"] for e in main["effects"]])
        residual = y[valid] - x[valid] @ slopes
        ratio = main["icc"] / (1 - main["icc"])
        weights = 1 / (1 + ratio * counts)
        sums = np.bincount(group, weights=residual)
        intercept = (weights @ sums) / (weights @ counts)
        offsets = np.zeros(len(last))
        offsets[np.unique(complete_ids).astype(int)] = ratio * weights * (sums - counts * intercept)
        predicted = intercept + x[outcome_gap] @ slopes + offsets[ids[outcome_gap].astype(int)]
        eligible = valid | outcome_gap
        for name, sign in (("lower", -1), ("higher", 1)):
            scenario = y.copy()
            scenario[outcome_gap] = predicted + sign * main["residual"]
            result = mixed(scenario[eligible], x[eligible], ids[eligible])
            if result:
                out[name] = result["effects"][0]["value"]
    return out
