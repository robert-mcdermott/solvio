"""Bounded association investigation. Only aggregate results leave the runner."""

import math
import re
from array import array

import numpy as np

if __package__:
    from .stored import Unsupported, estimate, identifier, missing, number, require
else:
    from stored import Unsupported, estimate, identifier, missing, number, require


class Linear:
    """OLS with a centered design, original-unit contrasts and classical t intervals."""

    def __init__(self, data):
        y, x = data[:, 0], data[:, 1:]
        self.df = len(data) - data.shape[1]
        require(self.df > 0, "few")
        scales = x.std(axis=0)
        require(np.all(scales > 0) and y.std() > 0, "variation")
        centers = x.mean(axis=0)
        z = (x - centers) / scales
        q, r = np.linalg.qr(z, mode="reduced")
        require(np.linalg.cond(r) < 1e7, "variation")
        beta = np.linalg.solve(r, q.T @ (y - y.mean()))
        self.resid = y - y.mean() - z @ beta
        self.leverage = 1 / len(data) + np.sum(q * q, axis=1)
        rss = float(self.resid @ self.resid)
        tss = len(y) * float(y.var())
        require(rss > tss * 1e-24, "perfect")
        self.sigma = math.sqrt(rss / self.df)
        self.inverse = np.linalg.inv(r) / scales[:, None]
        self.projection = q @ self.inverse[0]
        self.slopes = beta / scales
        self.intercept = float(y.mean() - centers @ self.slopes)
        self.r2 = max(0.0, 1 - rss / tss)

    def alternative(self, label, data):
        require(self.leverage.max() < 1 - 1e-10, "variation")
        se = np.linalg.norm(self.projection * self.resid / (1 - self.leverage))
        require(se > 0, "variation")
        return estimate(label, self.slopes[0], se, self.df)

    def term(self, label, index=0, plus=None):
        value, row = self.slopes[index], self.inverse[index]
        if plus is not None:
            value += self.slopes[plus]
            row = row + self.inverse[plus]
        return estimate(label, value, self.sigma * np.linalg.norm(row), self.df)


def event_code(value):
    if missing(value):
        return math.nan
    if isinstance(value, bool):
        return float(value)
    text = str(value).strip().lower()
    if text in ("yes", "true"):
        return 1.0
    if text in ("no", "false"):
        return 0.0
    require(re.fullmatch(r"[01](?:\.0+)?", text), "event_code")
    return float(text)


def matrix(records, columns, categorical, family):
    """Code specified binary columns once, before any complete-case selection."""
    data = array("d")
    ids = {}
    codes = {columns.index(c): {} for c in categorical}
    for n, row in enumerate(records, 1):
        require(n <= 100000, "investigation_limit")
        for i, v in enumerate(row):
            if i == len(columns) - 1 and family == "repeated":
                require(not missing(v), "few_clusters")
                data.append(ids.setdefault(identifier(v), len(ids)))
            elif (family == "cox" and i == len(columns) - 1) or (family == "logistic" and i == 0):
                data.append(event_code(v))
            elif i not in codes or missing(v):
                data.append(number(v))
            else:
                label = str(v)
                require(
                    re.fullmatch(r"[\w .()+%:/-]{1,48}", label) and label == label.strip(), "label"
                )
                code = codes[i].setdefault(label, len(codes[i]))
                require(code < 2, "groups")
                data.append(code)
    values = np.frombuffer(data, dtype=float).reshape(-1, len(columns))
    levels = []
    for i, lookup in codes.items():
        require(len(lookup) == 2, "groups")
        a, b = sorted(lookup)
        if lookup[a]:
            values[:, i] = 1 - values[:, i]
        levels.append(dict(field=columns[i], reference=a, comparison=b))
    return values, levels


def subgroup_check(data, levels, fit, extra, family):
    """One joint interaction model, with the subgroup main effect in both fits."""
    g = data[:, -1 - extra]
    counts = [int(np.sum(g == i)) for i in (0, 1)]
    if family == "repeated":
        if any(len(np.unique(data[g == i, -1])) < 5 for i in (0, 1)):
            return None, "sparse"
    if family in ("cox", "logistic"):
        for i in (0, 1):
            outcomes = data[g == i, -1 if family == "cox" else 0]
            if outcomes.sum() < 5 or (family == "logistic" and (1 - outcomes).sum() < 5):
                return None, "sparse"
    if min(counts) < 5:
        return None, "sparse"
    x = data[:, 1]
    if any(np.ptp(x[g == i]) == 0 for i in (0, 1)):
        return None, "variation"
    try:
        model = fit(np.insert(data, data.shape[1] - extra, (x - x.mean()) * g, axis=1))
        first = model.term(levels["reference"])
        second = model.term(levels["comparison"], plus=-1)
        difference = model.term("Interaction", -1)
    except Unsupported:
        return None, "unstable"
    return dict(
        counts=counts,
        first=first,
        second=second,
        difference=difference,
    ), None


def compare_models(values, columns, plan, fit, extra):
    """Reconstruct the prior fit from the same pinned inputs and isolate sample changes."""
    previous = plan["previous"]

    def design(predictors):
        indices = [0, *(columns.index(name) for name in predictors)]
        if extra:
            indices.append(-1)
        return values[:, indices]

    old, new = design(previous["predictors"]), design(plan["predictors"])
    valid = ~np.isnan(old).any(axis=1)
    common = valid & ~np.isnan(new).any(axis=1)
    exposure = plan["predictors"][0]
    require(valid.sum() >= 12, "investigation_rows")
    estimate = fit(old[valid]).term(exposure)
    before = after = None
    if common.sum() >= 12:
        try:
            before, after = (fit(x[common]).term(exposure) for x in (old, new))
        except Unsupported:
            before = after = None
    return new, dict(
        previous=previous,
        used=int(valid.sum()),
        estimate=estimate,
        shared=int(common.sum()),
        before=before,
        after=after,
    )


def refinement(data, columns, plan, full, fit, extra):
    """Fixed alternatives on the primary rows. Never select a winning model by significance."""
    label = columns[1]
    family = plan.get("family")
    kind = {None: "hc3", "cox": "score", "logistic": "score", "repeated": "balanced"}[family]
    failed = (Unsupported, np.linalg.LinAlgError, FloatingPointError, OverflowError)
    try:
        alternative = full.alternative(label, data)
    except failed:
        alternative = None

    def expanded(terms):
        offset = data.shape[1] - extra
        return fit(np.column_stack([data[:, :offset], *terms, data[:, offset:]]))

    # Add all eligible adjustment squares together, keeping the exposure linear.
    squared = []
    controls = []
    for i, name in enumerate(columns[2:], 2):
        v = data[:, i]
        if name not in plan["categorical"] and len(np.unique(v)) >= 5:
            squared.append(((v - v.mean()) / v.std()) ** 2)
            controls.append(name)
    adjusted = None
    if squared:
        try:
            adjusted = expanded(squared).term(label)
        except failed:
            pass

    # This quadratic basis gives the Q1-to-median secant as the first
    # coefficient. The last coefficient is the change to the median-to-Q3 secant.
    shape = None
    exposure = data[:, 1]
    if label in plan["categorical"]:
        reason = "binary"
    else:
        reason = "support"
        a, b, c = np.quantile(exposure, [0.25, 0.5, 0.75])
        if (
            a < b < c
            and len(np.unique(exposure)) >= 5
            and min(np.count_nonzero(exposure < b), np.count_nonzero(exposure > b)) >= 5
        ):
            try:
                curve = expanded([((exposure - a) / (c - a)) * (exposure - b)])
                shape = dict(
                    quartiles=[float(a), float(b), float(c)],
                    lower=curve.term("Q1 to median"),
                    upper=curve.term("Median to Q3", plus=-1),
                    difference=curve.term("Change in slope", -1),
                )
                reason = None
            except failed:
                reason = "unstable"
    return dict(
        kind=kind,
        alternative=alternative,
        controls=controls,
        adjusted=adjusted,
        shape=shape,
        skipped=reason,
    )


def split_sites(records, codes):
    """Strip the final grouping field before building any design matrix."""
    lookup = {}
    for row in records:
        try:
            key = identifier(row[-1])
        except Unsupported:
            raise Unsupported("site_id") from None
        codes.append(lookup.setdefault(key, len(lookup)))
        require(len(lookup) <= 20, "site_count")
        yield row[:-1]
    require(len(lookup) >= 2, "site_count")


def site_checks(values, codes, valid, family, fit, columns, categorical, base):
    """Keep coding and the complete-case mask fixed across all refits."""
    from scipy.stats import chi2

    def refit(rows):
        if len(rows) < 12:
            return "few"
        if family not in ("logistic", "cox") and len(np.unique(rows[:, 0])) < 3:
            return "variation"
        try:
            model = fit(rows)
            term = model.term(exposure)
            se = (
                math.sqrt(model.cov[0, 0])
                if family
                else model.sigma * np.linalg.norm(model.inverse[0])
            )
            require(1e-90 < se < 1e90 and term["low"] < term["value"] < term["high"], "unstable")
            return dict(**term, se=float(se))
        except Unsupported as exc:
            return (
                str(exc) if str(exc) in ("few_events", "few_clusters", "variation") else "unstable"
            )
        except (ArithmeticError, np.linalg.LinAlgError, ValueError):
            return "unstable"

    exposure = columns[1]
    binary = [
        i == 0 and family == "logistic" or name in categorical for i, name in enumerate(columns)
    ]
    data = values[valid]
    groups = np.asarray(codes)
    included = groups[valid]
    require(len(np.unique(included)) >= 2, "site_count")
    sites = []
    profiles = []
    estimates = []
    for i, total in enumerate(np.bincount(groups)):
        mask = included == i
        full = values[groups == i]
        rows = data[mask]
        pairs = full[:, base]
        pairs = pairs[~np.isnan(pairs).any(axis=1)]
        local = refit(rows)
        # Hold the analytic sample constant before isolating the effect of exclusions.
        crude = refit(rows[:, base]) if len(columns) > 2 else local
        inclusive = refit(pairs) if len(pairs) != len(rows) else crude
        summaries = []
        if len(rows) >= 12:
            for j, flag in enumerate(binary):
                v = rows[:, j]
                summaries.append(
                    float(v.mean()) if flag else np.quantile(v, [0.25, 0.5, 0.75]).tolist()
                )
        profiles.append(
            dict(
                missing=np.isnan(full).sum(axis=0).tolist(),
                available=len(pairs),
                crude=crude,
                inclusive=inclusive,
                summaries=summaries,
            )
        )
        if isinstance(local, dict):
            effect = local["value"]
            if family in ("logistic", "cox"):
                effect = math.log(effect)
            estimates.append((effect, local["se"]))
        sites.append(
            dict(
                total=int(total),
                used=int(mask.sum()),
                local=local,
                omitted=refit(data[~mask]) if mask.any() else "empty",
            )
        )
    heterogeneity = None
    if len(estimates) >= 2:
        effects, se = np.asarray(estimates).T
        weights = 1 / se**2
        q = float(weights @ ((effects - np.average(effects, weights=weights)) ** 2))
        df = len(estimates) - 1
        heterogeneity = dict(
            q=q, df=df, p=float(chi2.sf(q, df)), i2=100 * (1 - df / q) if q > df else 0.0
        )
    return dict(rows=sites, heterogeneity=heterogeneity, profiles=profiles)


def updated_cox(values, updates, fit, label):
    """Split each complete baseline history without shifting the risk-set origin."""
    intervals = []
    starts = []
    updated = ignored = missing_updates = 0
    for row, history in zip(values, updates, strict=True):
        if np.isnan(row).any():
            continue
        stop, exposure = row[:2]
        start = 0.0
        for when, raw in history:
            if when >= stop:
                ignored += 1
                continue
            if missing(raw):
                missing_updates += 1
                continue
            require(when > start, "updated")
            intervals.append([when, exposure, *row[2:-1], 0.0])
            starts.append(start)
            exposure = number(raw)
            start = when
        updated += int(start > 0)
        intervals.append([stop, exposure, *row[2:]])
        starts.append(start)
    require(updated > 0, "updated")
    model = fit(np.asarray(intervals), start=np.asarray(starts))
    return dict(
        effect=model.term(label),
        intervals=len(starts),
        updated=updated,
        ignored=ignored,
        missing=missing_updates,
    )


def investigate(plan, columns, records, counts, schedule=None):
    if __package__:
        from .outcomes import Cox, Logistic, Repeated
    else:
        from outcomes import Cox, Logistic, Repeated
    family = plan.get("family")
    fit = {"logistic": Logistic, "cox": Cox, "repeated": Repeated, None: Linear}[family]
    extra = int(family in ("cox", "repeated"))
    categorical = list(plan["categorical"])
    previous = plan.get("previous")
    if previous:
        categorical.extend(c for c in previous["categorical"] if c not in categorical)
    sites = array("B")
    if plan.get("site"):
        columns = columns[:-1]
        records = split_sites(records, sites)
    values, coding = matrix(records, columns, categorical, family)
    if sites and family == "repeated":
        membership = {}
        for subject, site in zip(values[:, -1], sites, strict=True):
            require(membership.setdefault(subject, site) == site, "site_participant")
    comparison = None
    if previous:
        values, comparison = compare_models(values, columns, plan, fit, extra)
        coding = coding[: len(plan["categorical"])]
        columns = [columns[0], *plan["predictors"], *([columns[-1]] if extra else [])]
    if extra:
        columns = columns[:-1]
    if family == "cox":
        require(np.all(values[~np.isnan(values[:, 0]), 0] > 0), "time")
    base = [0, 1, -1] if extra else [0, 1]
    na = np.isnan(values)
    pair = values[~na[:, base].any(axis=1)]
    complete = pair[~np.isnan(pair).any(axis=1)]
    n = len(complete)
    require(
        n >= 12 and (family in ("logistic", "cox") or len(np.unique(complete[:, 0])) >= 3),
        "investigation_rows",
    )
    x = columns[1]
    full = fit(complete)
    crude = fit(complete[:, base])
    available = fit(pair[:, base]) if len(pair) != n else crude
    checks = dict(
        comparison=comparison,
        refinement=refinement(complete, columns, plan, full, fit, extra),
        available=len(pair),
        pair=available.term(x),
        common=crude.term(x),
        missing=na.sum(axis=0).tolist(),
        coding=coding,
        omitted=[],
        scenarios=[],
        interaction=None,
        withheld=None,
    )
    if plan.get("unit") == "updated":
        checks["updated"] = updated_cox(values, schedule["updates"], Cox, x)
    elif schedule:
        if __package__:
            from .longitudinal import longitudinal
        else:
            from longitudinal import longitudinal
        checks["longitudinal"] = longitudinal(values, columns, plan, schedule)
    if sites:
        checks["sites"] = site_checks(
            values, sites, ~na.any(axis=1), family, fit, columns, plan["categorical"], base
        )
    for i, name in enumerate(columns[2:], 2):
        reduced = fit(np.delete(complete, i, axis=1))
        checks["omitted"].append(reduced.term(name))

    # A reversal can reflect several correlated adjustments. Add each alone
    # on exactly the same rows, keeping the prespecified model primary.
    null = 1 if family in ("cox", "logistic") else 0
    if (
        plan.get("other")
        and len(columns) >= 4
        and (checks["common"]["value"] - null) * (full.term(x)["value"] - null) < 0
    ):
        checks["individual"] = []
        for i, name in enumerate(columns[2:], 2):
            try:
                model = fit(complete[:, [0, 1, i] + ([-1] if extra else [])])
                term = model.term(name)
            except Unsupported:
                term = None
            checks["individual"].append(term)

    # Conditional sensitivity scenarios, not stochastic imputations or new observations.
    def scenario(kind, rows):
        try:
            slope = fit(rows).term(x)["value"]
        except Unsupported:
            slope = None
        checks["scenarios"].append(dict(kind=kind, rows=len(rows), slope=slope))

    continuous = [i for i, c in enumerate(columns) if i > 1 and c not in plan["categorical"]]
    fixed = [i for i in range(len(columns)) if i not in continuous]
    eligible = pair[~np.isnan(pair[:, fixed]).any(axis=1)]
    if len(eligible) > n:
        for quantile, kind in ((0.25, "low_covariates"), (0.75, "high_covariates")):
            filled = eligible.copy()
            for j in continuous:
                column = filled[:, j]
                if np.isnan(column).any():
                    column[np.isnan(column)] = np.nanquantile(column, quantile)
            scenario(kind, filled)

    unresolved = values[na[:, 0] & ~na[:, 1:].any(axis=1)]
    if family == "logistic" and len(unresolved):
        for outcome, kind in ((0, "low_outcome"), (1, "high_outcome")):
            unresolved[:, 0] = outcome
            scenario(kind, np.vstack([complete, unresolved]))
    elif family != "cox" and len(unresolved):
        predicted = full.intercept + unresolved[:, 1 : len(columns)] @ full.slopes
        for shift, kind in ((-1, "low_outcome"), (1, "high_outcome")):
            unresolved[:, 0] = predicted + shift * (
                np.std(complete[:, 0] - complete[:, 1:-1] @ full.slopes) if extra else full.sigma
            )
            scenario(kind, np.vstack([complete, unresolved]))

    # Check sensitivity to a single influential record without returning its identity.
    if family:
        checks["diagnostics"] = full.diagnostics
        if extra:
            checks["diagnostics"]["field"] = plan.get("event") or plan["participant"]
        influence = np.abs(full.influence)
    else:
        h = full.leverage
        influence = np.abs(full.resid) * np.sqrt(h) / np.maximum(1 - h, 1e-14)
    index = int(np.argmax(influence))
    if family == "repeated":
        scenario("influence", complete[complete[:, -1] != complete[index, -1]])
    else:
        scenario("influence", np.delete(complete, index, axis=0))
    if plan.get("subgroup"):
        group = next(c for c in coding if c["field"] == plan["subgroup"])
        checks["interaction"], checks["withheld"] = subgroup_check(
            complete, group, fit, extra, family
        )
    if __package__:
        from .explanations import investigate_explanations
    else:
        from explanations import investigate_explanations
    checks["challenge"] = investigate_explanations(complete, columns, family, fit, full, checks)
    counts["missing"] = len(values) - n
    return dict(
        **counts,
        used=n,
        groups=[],
        terms=[full.term(c, i) for i, c in enumerate(columns[1:])],
        intercept=full.intercept,
        r2=full.r2,
        investigation=checks,
    )
