"""Linked continuous trajectories. Compare by ML on identical rows, then refit by REML."""

import math

import numpy as np
from scipy.optimize import minimize, minimize_scalar
from scipy.stats import t


def interval(b, se, critical=1.959963984540054):
    return dict(value=float(b), low=float(b - critical * se), high=float(b + critical * se))


class Blocks:
    """Woodbury reduction for V_i / sigma² = I + [1,t] D [1,t]'."""

    def __init__(self, ids, time, size):
        self.ids = ids
        self.t = time
        self.n = np.bincount(ids, minlength=size)
        self.s = np.bincount(ids, time, minlength=size)
        self.ss = np.bincount(ids, time * time, minlength=size)

    def moments(self, a):
        return np.stack([np.bincount(self.ids, v, minlength=len(self.n)) for v in a.T], axis=1)

    def conditional(self, d):
        # Posterior random-effect covariance in units of residual variance.
        a, b, c = d
        det = a * c - b * b
        denom = (
            1
            + a * self.n
            + 2 * b * self.s
            + c * self.ss
            + det * (self.n * self.ss - self.s * self.s)
        )
        return (
            (a + det * self.ss) / denom,
            (b - det * self.s) / denom,
            (c + det * self.n) / denom,
            np.log(denom).sum(),
        )

    def solve(self, a, d):
        u, v, w, _ = self.conditional(d)
        m = self.moments(a)
        r = self.moments(a * self.t[:, None])
        return (
            a
            - (u[:, None] * m + v[:, None] * r)[self.ids]
            - self.t[:, None] * (v[:, None] * m + w[:, None] * r)[self.ids]
        )


def fit_model(blocks, x, y, slope, reml=False):
    # Cholesky parameterization allows correlated intercepts and time slopes.
    def variance(params):
        a = math.exp(params[0])
        if not slope:
            return a * a, 0.0, 0.0
        return a * a, a * params[1], params[1] ** 2 + math.exp(2 * params[2])

    z = np.column_stack((x, y))
    total = z.T @ z
    m = blocks.moments(z)
    r = blocks.moments(z * blocks.t[:, None])
    df = len(y) - int(reml) * x.shape[1]

    def evaluate(params, final=False):
        d = variance(params)
        u, v, w, logdet = blocks.conditional(d)
        cross = (
            total
            - m.T @ (u[:, None] * m + v[:, None] * r)
            - r.T @ (v[:, None] * m + w[:, None] * r)
        )
        gram = cross[:-1, :-1]
        sign, penalty = np.linalg.slogdet(gram)
        if sign <= 0 or np.linalg.cond(gram) > 1e11:
            raise np.linalg.LinAlgError
        inv = np.linalg.inv(gram)
        beta = inv @ cross[:-1, -1]
        rss = cross[-1, -1] - beta @ cross[:-1, -1]
        if rss <= 1e-12 * total[-1, -1]:
            raise np.linalg.LinAlgError
        objective = df * math.log(rss / df) + logdet + (penalty if reml else 0)
        if final:
            return beta, inv, rss / df, d, objective
        return objective

    if slope:
        opt = minimize(
            evaluate,
            [0.0, 0.0, -0.4],
            method="L-BFGS-B",
            bounds=[(-8, 6), (-100, 100), (-8, 6)],
            options={"maxiter": 80, "ftol": 1e-11},
        )
        params = opt.x
        if (
            not opt.success
            or max(abs(params[0]), abs(params[2])) >= 5.999
            or abs(params[1]) >= 99.99
        ):
            return
        a, b, c = variance(params)
        if b * b > 0.9999 * a * c:
            return
    else:
        opt = minimize_scalar(lambda p: evaluate([p]), bounds=(-12, 6), method="bounded")
        if not opt.success or opt.x > 5.999:
            return
        params = [opt.x]
    return evaluate(params, True)


def impute(x, y, good, missing, ids, time, fit, scale):
    """Posterior predictive draws conditional on the estimated covariance ratios.

    Draw scale and fixed effects, then one shared random effect per person and
    independent visit errors. Refit GLS on each completion before Rubin pooling.
    """
    beta, inv, sigma2, d, _ = fit
    size = int(ids.max()) + 1
    observed = Blocks(ids[good], time[good], size)
    eligible = good | missing
    full = Blocks(ids[eligible], time[eligible], size)
    design = x[eligible]
    weighted = full.solve(design, d)
    inverse = np.linalg.inv(design.T @ weighted)
    u, v, w, _ = observed.conditional(d)
    root = np.sqrt(u)
    off = v / root
    second = np.sqrt(np.maximum(w - off**2, 0))
    fixed = np.linalg.cholesky(inv)
    rng = np.random.default_rng(312)
    df = int(good.sum()) - x.shape[1]
    completed = y[eligible].copy()
    group = ids[missing]
    estimates, variances = [], []
    for _ in range(20):
        sd = math.sqrt(df * sigma2 / rng.chisquare(df))
        coefficients = beta + sd * (fixed @ rng.normal(size=len(beta)))
        residual = y[good] - x[good] @ coefficients
        m = np.bincount(ids[good], residual, minlength=size)
        r = np.bincount(ids[good], time[good] * residual, minlength=size)
        first, other = rng.normal(size=(2, size))
        intercept = u * m + v * r + sd * root * first
        slope = v * m + w * r + sd * (off * first + second * other)
        completed[missing[eligible]] = (
            x[missing] @ coefficients
            + intercept[group]
            + time[missing] * slope[group]
            + sd * rng.normal(size=len(group))
        )
        b = inverse @ (weighted.T @ completed)
        e = completed - design @ b
        var = e @ full.solve(e[:, None], d)[:, 0] / (len(e) - len(b))
        estimates.append(b[1] / scale)
        variances.append(var * inverse[1, 1] / scale**2)
    within = float(np.mean(variances))
    between = float(np.var(estimates, ddof=1))
    total = within + 1.05 * between
    if not total > 0:
        return
    fraction = 1.05 * between / total
    degrees = 19 / fraction**2 if fraction else np.inf
    return dict(
        draws=20,
        seed=312,
        within=within,
        between=between,
        effect=interval(np.mean(estimates), math.sqrt(total), t.ppf(0.975, degrees)),
    )


def trajectories(y, x, ids, times, time_index, valid, gaps):
    start, end = float(times[valid].min()), float(times[valid].max())
    half = (end - start) / 2
    if half <= 0:
        return
    time = (times - start) / half - 1
    center = x[valid].mean(axis=0)
    scales = x[valid].std(axis=0)
    if np.any(scales <= 0):
        return
    # Center at mid-follow-up so the linear coefficient for quadratic time
    # equals the average rate of change over the observed range.
    center[time_index] = start + half
    scales[time_index] = half
    design = np.column_stack((np.ones(len(y)), (x - center) / scales))
    ids = ids.astype(int)
    blocks = Blocks(ids[valid], time[valid], int(ids.max()) + 1)
    mean = float(y[valid].mean())
    response = y - mean
    slope_ok = np.sum(blocks.n >= 3) >= 12
    curved_ok = len(np.unique(time[valid])) >= 4
    candidates = []
    for curved, slope in [(False, False), (True, False), (False, True), (True, True)]:
        if (curved and not curved_ok) or (slope and not slope_ok):
            continue
        a = np.column_stack([design, time * time]) if curved else design
        try:
            result = fit_model(blocks, a[valid], response[valid], slope)
        except np.linalg.LinAlgError:
            continue
        if result:
            aic = (
                result[-1]
                + len(response[valid]) * (1 + math.log(2 * math.pi))
                + 2 * (a.shape[1] + 2 + 2 * int(slope))
            )
            candidates.append(dict(curved=curved, slope=slope, aic=float(aic)))
    if not candidates:
        return
    best = min(c["aic"] for c in candidates)
    for rank, c in sorted(
        enumerate(candidates),
        key=lambda item: (
            item[1]["aic"] > best + 2,
            item[0] if item[1]["aic"] <= best + 2 else item[1]["aic"],
        ),
    ):
        a = np.column_stack([design, time * time]) if c["curved"] else design
        try:
            fit = fit_model(blocks, a[valid], response[valid], c["slope"], True)
        except np.linalg.LinAlgError:
            continue
        if not fit:
            continue
        beta, inv, sigma2, d, _ = fit
        curve = []
        for t0 in np.linspace(-1, 1, 21):
            row = np.zeros(len(beta))
            row[0] = 1
            row[time_index + 1] = t0
            if c["curved"]:
                row[-1] = t0 * t0
            curve.append(interval(mean + row @ beta, math.sqrt(sigma2 * (row @ inv @ row))))
        out = dict(
            candidates=candidates,
            selected=rank,
            start=start,
            end=end,
            effect=interval(beta[1] / scales[0], math.sqrt(sigma2 * inv[1, 1]) / scales[0]),
            slopeSD=math.sqrt(sigma2 * d[2]) / half,
            curve=curve,
        )
        if gaps.any():
            out["pooled"] = impute(a, response, valid, gaps, ids, time, fit, scales[0])
        return out
