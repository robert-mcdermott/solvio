"""Regression engines for binary, right-censored and clustered investigations."""

import math

import numpy as np
from scipy.special import expit

if __package__:
    from .stored import estimate, require
else:
    from stored import estimate, require


def standardized(x):
    scale = x.std(axis=0)
    require(np.all(scale > 0), "variation")
    z = (x - x.mean(axis=0)) / scale
    require(np.linalg.cond(z) < 1e7, "variation")
    return z, scale


def maximize(evaluate, size):
    """Damped Newton steps on a concave likelihood, failing closed on separation."""
    beta = np.zeros(size)
    for _ in range(40):
        likelihood, score, info = evaluate(beta)
        require(np.linalg.cond(info) < 1e10, "unstable_model")
        step = np.linalg.solve(info, score)
        if np.max(np.abs(step)) < 1e-8:
            return beta, np.linalg.inv(info)
        for power in range(18):
            candidate = beta + step / (2**power)
            if np.max(np.abs(candidate)) < 40 and evaluate(candidate)[0] >= likelihood - 1e-9:
                beta = candidate
                break
        else:
            break
    require(False, "unstable_model")


def ratio_interval(label, value, se):
    span = 1.959963984540054 * se
    require(se > 0 and abs(value) + span < 220, "unstable_model")
    return dict(
        label=label, value=math.exp(value), low=math.exp(value - span), high=math.exp(value + span)
    )


class Model:
    """Original-unit effects with covariance-aware contrasts for subgroup interactions."""

    ratio = True
    intercept = r2 = None

    def term(self, label, index=0, plus=None):
        contrast = np.zeros(len(self.slopes))
        contrast[index] = 1
        if plus is not None:
            contrast[plus] += 1
        se = math.sqrt(max(0, contrast @ self.cov @ contrast))
        require(se > 0, "unstable_model")
        value = float(contrast @ self.slopes)
        if not self.ratio:
            return estimate(label, value, se, self.df)
        return ratio_interval(label, value, se)

    def alternative(self, label, data):
        # Each row contributes its score times the inverse observed information.
        se = np.linalg.norm(self.influence) / self.exposure_scale
        return ratio_interval(label, self.slopes[0], se)


class Logistic(Model):
    def __init__(self, data):
        y, x = data[:, 0], data[:, 1:]
        events = int(y.sum())
        require(min(events, len(y) - events) >= max(5, x.shape[1] + 1), "few_events")
        z, scale = standardized(x)
        design = np.column_stack([np.ones(len(y)), z])

        def evaluate(beta):
            eta = design @ beta
            p = expit(eta)
            return (
                y @ eta - np.logaddexp(0, eta).sum(),
                design.T @ (y - p),
                design.T @ ((p * (1 - p))[:, None] * design),
            )

        beta, inverse = maximize(evaluate, design.shape[1])
        p = expit(design @ beta)
        self.exposure_scale = scale[0]
        self.slopes = beta[1:] / scale
        self.cov = inverse[1:, 1:] / np.outer(scale, scale)
        self.intercept = float(beta[0] - x.mean(axis=0) @ self.slopes)
        self.influence = (y - p) * (design @ inverse[:, 1])
        self.diagnostics = dict(
            family="logistic", events=events, brier=float(np.mean((y - p) ** 2))
        )


class Cox(Model):
    """Breslow ties. Risk sets include censors at each event time."""

    def __init__(self, data, start=None):
        time, x, status = data[:, 0], data[:, 1:-1], data[:, -1]
        require(status.sum() >= max(5, x.shape[1] + 1), "few_events")
        z, scale = standardized(x)
        order = np.argsort(-time)
        t, z, event = time[order], z[order], status[order]
        starts = np.r_[0, np.flatnonzero(np.diff(t)) + 1]
        ends = np.r_[starts[1:], len(t)] - 1
        deaths = np.add.reduceat(event, starts)
        active = deaths > 0
        d, risk = deaths[active], ends[active]
        observed = np.add.reduceat(z * event[:, None], starts, axis=0)[active]
        if start is not None:
            # For (start, stop] subtract intervals starting at or after each event.
            require(np.all((0 <= start) & (start < time)), "time")
            left = start[order]
            entering = np.argsort(-left)
            cut = np.searchsorted(-left[entering], -t[risk], side="right")

        def risk_sum(a):
            sums = a.cumsum(axis=0)[risk]
            if start is not None:
                entering_sums = a[entering].cumsum(axis=0)
                sums[cut > 0] -= entering_sums[cut[cut > 0] - 1]
            return sums

        log_time = np.log(t[risk])
        log_time -= np.average(log_time, weights=d)

        def evaluate(beta, diagnostics=False):
            eta = z @ beta
            weights = np.exp(eta - eta.max())
            sums = risk_sum(weights)
            require(np.all(sums > 0), "unstable_model")
            means = risk_sum(weights[:, None] * z) / sums[:, None]
            scores = observed - d[:, None] * means
            # Accumulate second moments a column at a time to bound memory.
            info = np.empty((len(beta), len(beta)))
            cross = np.empty(len(beta))
            for j in range(len(beta)):
                moment = risk_sum((weights * z[:, j])[:, None] * z)
                blocks = d[:, None] * (moment / sums[:, None] - means[:, j, None] * means)
                info[j] = blocks.sum(axis=0)
                if diagnostics and j == 0:
                    cross = log_time @ blocks
                    variance = (log_time**2) @ blocks[:, 0]
            if diagnostics:
                # Efficient score for an exposure x log(time) interaction.
                adjusted = variance - cross @ np.linalg.solve(info, cross)
                p = None
                if adjusted > 1e-10:
                    p = math.erfc(abs(log_time @ scores[:, 0]) / math.sqrt(2 * adjusted))
                # Individual score residuals (observed minus risk-weighted expected).
                idx = np.searchsorted(risk, np.arange(len(t)))
                scale_risk = d / sums
                hazard = np.r_[scale_risk[::-1].cumsum()[::-1], 0]
                expected = np.vstack(
                    [
                        np.cumsum((scale_risk[:, None] * means)[::-1], axis=0)[::-1],
                        np.zeros(len(beta)),
                    ]
                )
                at_event = np.vstack([means, np.zeros(len(beta))])
                residual = event[:, None] * (z - at_event[idx]) - weights[:, None] * (
                    z * hazard[idx, None] - expected[idx]
                )
                return p, residual
            return event @ eta - d @ (np.log(sums) + eta.max()), scores.sum(axis=0), info

        beta, inverse = maximize(evaluate, z.shape[1])
        if start is not None:
            self.slopes = beta / scale
            self.cov = inverse / np.outer(scale, scale)
            return
        ph, residual = evaluate(beta, True)
        self.exposure_scale = scale[0]
        self.slopes = beta / scale
        self.cov = inverse / np.outer(scale, scale)
        self.influence = np.empty(len(time))
        self.influence[order] = residual @ inverse[:, 0]
        self.diagnostics = dict(family="cox", events=int(status.sum()), ph=ph)


class Repeated(Model):
    """Marginal linear fit with participant-clustered CR1 sandwich covariance."""

    ratio = False

    def __init__(self, data, *, balance=False):
        y, x, ids = data[:, 0], data[:, 1:-1], data[:, -1]
        groups, index, n = np.unique(ids, return_inverse=True, return_counts=True)
        k, p = len(groups), x.shape[1] + 1
        require(k >= 12 and (n >= 2).sum() >= 5, "few_clusters")
        z, scale = standardized(x)
        design = np.column_stack([np.ones(len(y)), z])
        weights = 1 / n[index] if balance else np.ones(len(y))
        root = np.sqrt(weights)
        weighted = design * root[:, None]
        if balance:
            require(np.linalg.cond(weighted) < 1e7, "variation")
        beta = np.linalg.lstsq(weighted, y * root, rcond=None)[0]
        self.slopes = beta[1:] / scale
        self.intercept = float(beta[0] - x.mean(axis=0) @ self.slopes)
        residual = y - design @ beta
        require(y.var() > 0 and residual.var() > 1e-24 * y.var(), "perfect")
        self.r2 = max(0.0, 1 - float(residual.var() / y.var()))
        scores = np.zeros((k, p))
        np.add.at(scores, index, design * (weights * residual)[:, None])
        effects = scores @ np.linalg.inv(weighted.T @ weighted)
        adjusted = effects[:, 1:] / scale
        self.df = k - 1
        self.cov = (adjusted.T @ adjusted) * (k / self.df) * ((len(y) - 1) / (len(y) - p))
        self.influence = effects[index, 1]
        self.diagnostics = dict(
            family="repeated", participants=k, singletons=int((n == 1).sum()), largest=int(n.max())
        )

    def alternative(self, label, data):
        return Repeated(data, balance=True).term(label)
