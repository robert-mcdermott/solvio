"""Conditional checks on the primary analysis rows. Only aggregate estimates leave the reader."""

import math

import numpy as np
from scipy.special import expit, ndtri, stdtrit

if __package__:
    from .stored import Unsupported
else:
    from stored import Unsupported


def reference(data, family, model):
    """Reconstruct the exposure estimate and interval with separate estimating equations.

    For likelihood models check stationarity with a fresh information step. Use
    ascending follow-up times and a reverse risk sum per event, including ties.
    """
    n = len(data)
    y = data[:, 0]
    x = data[:, 1:-1] if family in ("cox", "repeated") else data[:, 1:]
    center = x.mean(axis=0)
    scale = x.std(axis=0)
    z = (x - center) / scale
    if family == "cox":
        order = y.argsort()
        events = data[order, -1] == 1
        design = z[order]
        beta = model.slopes * scale
        eta = design @ beta
        w = np.exp(eta - eta.max())
        starts = np.searchsorted(y[order], y[order][events])

        def risk(v):
            return np.cumsum(v[::-1], axis=0)[::-1][starts]

        total = risk(w)
        means = risk(w[:, None] * design) / total[:, None]
        score = (design[events] - means).sum(axis=0)
        # Each at-risk row contributes to every preceding event, including ties.
        exposure = np.cumsum(np.bincount(starts, weights=1 / total, minlength=n))
        info = design.T @ ((w * exposure)[:, None] * design) - means.T @ means
        bread = np.linalg.inv(info)
        point = beta[0] + bread[0] @ score
        variance = bread[0, 0]
        critical = ndtri(0.975)
    else:
        design = np.column_stack([np.ones(n), z])
        df = n - design.shape[1]
        if family == "logistic":
            p = expit(model.intercept + x @ model.slopes)
            bread = np.linalg.inv(design.T @ ((p * (1 - p))[:, None] * design))
            point = model.slopes[0] * scale[0] + bread[1] @ (design.T @ (y - p))
            variance = bread[1, 1]
            critical = ndtri(0.975)
        else:
            inverse = np.linalg.pinv(design)
            response = y - y.mean()
            beta = inverse @ response
            residual = response - design @ beta
            point = beta[1]
            if family == "repeated":
                _, index = np.unique(data[:, -1], return_inverse=True)
                contributions = np.bincount(index, weights=inverse[1] * residual)
                m = len(contributions)
                variance = contributions @ contributions * m / (m - 1) * (n - 1) / df
                critical = stdtrit(m - 1, 0.975)
            else:
                variance = (inverse[1] @ inverse[1]) * (residual @ residual) / df
                critical = stdtrit(df, 0.975)
    radius = critical * math.sqrt(variance)
    bounds = np.array([point, point - radius, point + radius]) / scale[0]
    return (np.exp(bounds) if family in ("cox", "logistic") else bounds).tolist()


def verify(data, family, model, term):
    values = reference(data, family, model)
    actual = [term[k] for k in ("value", "low", "high")]
    if not np.isfinite(values).all() or not np.allclose(
        values, actual, rtol=2e-6, atol=0 if family in ("logistic", "cox") else 1e-9
    ):
        raise Unsupported("verification")
    return values


def investigate_explanations(data, columns, family, fit, primary, checks):
    """Choose one family-specific challenge without searching for a favorable result."""
    numerical_errors = (ArithmeticError, np.linalg.LinAlgError, ValueError)
    label = columns[1]
    try:
        verified = verify(data, family, primary, primary.term(label))
    except numerical_errors as exc:
        raise Unsupported("verification") from exc

    def check(rows, name, engine=fit, kind=family, eligible=True):
        result = dict(label=name, rows=len(rows), term=None, reference=None)
        if not eligible or len(rows) < 12:
            return result
        try:
            model = engine(rows)
            term = model.term(name)
        except (Unsupported, *numerical_errors):
            return result
        try:
            ref = verify(rows, kind, model, term)
        except numerical_errors as exc:
            raise Unsupported("verification") from exc
        return dict(result, term=term, reference=ref)

    result = dict(primary=verified, estimates=[])
    if family == "cox":
        time, status = data[:, 0], data[:, -1]
        cut = float(np.median(time[status == 1]))
        early = data.copy()
        early[time > cut, 0] = cut
        early[time > cut, -1] = 0
        late = data[time > cut].copy()
        late[:, 0] -= cut
        counts = [int(rows[:, -1].sum()) for rows in (early, late)]
        return dict(
            kind="periods",
            primary=verified,
            pivot=cut,
            events=counts,
            estimates=[
                check(rows, name, eligible=count >= max(10, 2 * (data.shape[1] - 2)))
                for name, rows, count in zip(
                    ("Early hazard", "Later hazard"), (early, late), counts, strict=True
                )
            ],
        )
    if family == "repeated":
        if __package__:
            from .investigate import Linear
        else:
            from investigate import Linear

        ids, index, n = np.unique(data[:, -1], return_inverse=True, return_counts=True)
        values = data[:, :-1]
        means = np.zeros((len(ids), values.shape[1]))
        np.add.at(means, index, values)
        means /= n[:, None]
        # Invariant covariates are absorbed by participant effects. Exclude singletons.
        varies = np.zeros((len(ids), values.shape[1]), dtype=bool)
        _, first = np.unique(index, return_index=True)
        np.logical_or.at(varies, index, values != values[first[index]])
        changes = int(varies[:, 1].sum())
        keep = [0, 1, *(i for i in range(2, len(columns)) if varies[:, i].any())]
        centered = (values - means[index])[:, keep]
        within = np.column_stack([centered, index])[n[index] > 1]
        supported = np.ptp(means, axis=0) > 1e-12 * np.maximum(1, np.abs(means).max(axis=0))
        between = means[:, [0, 1, *(i for i in range(2, len(columns)) if supported[i])]]
        return dict(
            kind="participants",
            primary=verified,
            changing=changes,
            estimates=[
                check(within, "Within participants", eligible=changes >= 12),
                check(between, "Between participants", Linear, None, bool(supported[1])),
            ],
        )

    # Prioritize the continuous adjustment that moved the exposure estimate most
    # when omitted. Add a continuous broken line, retaining the full adjustment set.
    eligible = checks["refinement"]["controls"]
    if not eligible:
        return dict(result, kind="bend")
    link = math.log if family == "logistic" else float
    candidates = [t for t in checks["omitted"] if t["label"] in eligible]
    chosen = max(candidates, key=lambda t: abs(link(t["value"]) - primary.slopes[0]))
    v = data[:, columns.index(chosen["label"])]
    pivot = float(np.median(v))
    supported = min(np.sum(v < pivot), np.sum(v > pivot)) >= 5
    expanded = np.column_stack([data, np.maximum(v - pivot, 0)])
    return dict(
        kind="bend",
        primary=verified,
        field=chosen["label"],
        pivot=pivot,
        estimates=[check(expanded, "Flexible adjustment", eligible=supported)],
    )
