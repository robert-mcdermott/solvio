"""Explain saved site estimates from aggregates alone. No file reads or inference."""

import math
import re

from .library_contract import Fit, Plan


def contrasts(sites, ratio):
    """Use identical sites for all three comparisons, including sparse-site exclusions."""
    common = [
        (i, p.inclusive.value, p.crude.value, r.local.value)
        for i, (r, p) in enumerate(zip(sites.rows, sites.profiles, strict=True), 1)
        if all(not isinstance(t, str) for t in (p.inclusive, p.crude, r.local))
    ]
    if len(common) < 2:
        return "Too few sites support all three fits to compare between-site variation."
    scale = math.log if ratio else float
    spans = []
    for column in (1, 2, 3):
        values = [scale(t[column]) for t in common]
        spans.append(max(values) - min(values))
    units = "log ratio" if ratio else "slope"
    first, second, third = spans
    sentence = (
        f"Across the same {len(common)} sites, the {units} range (maximum minus minimum) "
        f"was {first:.4g} before exclusions for adjustment fields, {second:.4g} after those "
        f"exclusions and {third:.4g} after adjustment."
    )
    if f"{second:.4g}" != f"{third:.4g}":
        change = "narrowed" if third < second else "widened"
        sentence += f" Adjustment {change} the spread of point estimates on the same rows."
    for a, b, step in ((1, 2, "Restricting the sample"), (2, 3, "Adjustment")):
        changed = [str(row[0]) for row in common if scale(row[a]) * scale(row[b]) < 0]
        if changed:
            sentence += f" {step} reversed the point estimate at site{'s' if len(changed) > 1 else ''} {', '.join(changed)}."
    return sentence


def profiles(plan, sites):
    fields = [plan.field, *plan.predictors]
    populated = [(i, p) for i, p in enumerate(sites.profiles, 1) if p.summaries]
    if len(populated) < 2:
        return "Too few sites have at least 12 complete rows for distribution comparisons."
    results = []
    for k, field in enumerate(fields):
        values = [(p.summaries[k], i) for i, p in populated]
        if isinstance(values[0][0], list):
            low, i = min((v[2], i) for v, i in values)
            high, j = max((v[0], i) for v, i in values)
            if low < high:
                results.append(
                    f"For “{field}”, the interquartile ranges do not overlap at sites {i} and {j} (upper quartile {low:.4g} vs lower quartile {high:.4g})."
                )
        else:
            low, i = min(values)
            high, j = max(values)
            if high - low >= 0.1 - 1e-12:
                role = "event" if k == 0 else "comparison category"
                results.append(
                    f"The {role} share for “{field}” ranges from {low:.1%} at site {i} to {high:.1%} at site {j}."
                )
    text = (
        " ".join(results)
        or "The interquartile ranges overlap for numeric fields. Any binary shares differ by less than 10 percentage points across eligible sites."
    )
    if plan.participant:
        text += " Each visit contributes one row, so frequent visitors weigh more."
    if plan.event:
        text += " Follow-up duration includes censored observations."
    return (
        text
        + " These descriptive checks cannot distinguish case mix from measurement differences. Check units, coding and timing before pooling."
    )


def answer(saved, question=""):
    plan = Plan.model_validate(saved["storedPlan"])
    fit = Fit.model_validate(saved["storedFit"])
    fit.verify(plan)
    if not plan.site or not fit.investigation or not fit.investigation.sites.profiles:
        raise ValueError
    notes = findings(plan, fit)
    if re.search(r"\bwhich (?:site|hospital|institution|clinic|cent(?:er|re))\b", question, re.I):
        return (
            notes["influence"]
            + " These overlapping fits measure sensitivity to omission. They cannot attribute the association to a particular institution."
        )
    if re.search(r"\bmeasurements?\b", question, re.I):
        return notes["population"]
    paragraphs = {
        "missing": "**Missing data.** " + notes["missing"],
        "model": "**Model comparison.** " + notes["model"],
        "population": "**Population and measurement.** " + notes["population"],
    }
    if re.search(
        r"\b(?:missing(?:ness)?|case mix|adjustment|population differences)\b", question, re.I
    ):
        focus = []
        if "missing" in question.lower():
            focus.append("missing")
        if re.search(r"case mix|population differences", question, re.I):
            focus.append("population")
        focus.append("model")
        return "\n\n".join(paragraphs[key] for key in focus)
    return "\n\n".join([notes["influence"], *paragraphs.values()])


def findings(plan, fit):
    sites = fit.investigation.sites
    h = sites.heterogeneity
    ratio = plan.family in ("logistic", "cox")
    null = int(ratio)
    if not h:
        lead = "Too few sites yielded estimates to test for disagreement."
    else:
        lead = (
            "The site estimates vary more than expected from sampling error alone."
            if h.p < 0.05
            else "The evidence for disagreement is inconclusive. Similar effects across sites remain possible."
        )
        lead += f" Cochran’s Q = {h.q:.4g} across {h.df + 1} of {len(sites.rows)} sites (p = {h.p:.3g}, I² = {h.i2:.1f}%)."
    omissions = [
        (
            abs(
                math.log(t.value) - math.log(fit.terms[0].value)
                if ratio
                else t.value - fit.terms[0].value
            ),
            i,
            t,
        )
        for i, r in enumerate(sites.rows, 1)
        if not isinstance(t := r.omitted, str)
    ]
    if omissions:
        shift, i, t = max(omissions)
        if shift and f"{fit.terms[0].value:.4g}" != f"{t.value:.4g}":
            lead += f" Omitting site {i} gave the largest shift among {len(omissions)} estimable omissions, from {fit.terms[0].value:.4g} to {t.value:.4g} (95% CI {t.low:.4g} to {t.high:.4g})."
        else:
            lead += f" None of the {len(omissions)} estimable omissions changed the estimate at the displayed precision."
        flips = [
            str(i) for _, i, t in omissions if (fit.terms[0].value - null) * (t.value - null) < 0
        ]
        if flips:
            lead += f" Omission reversed direction for site{'s' if len(flips) > 1 else ''} {', '.join(flips)}."
    else:
        lead += " No leave-one-site-out fit was estimable."
    excluded = "All rows had complete model fields."
    if fit.missing:
        rates = [(r.total - r.used) / r.total for r in sites.rows]
        frac = max(rates)
        i = rates.index(frac)
        row, p = sites.rows[i], sites.profiles[i]
        k = p.missing.index(max(p.missing))
        field = [plan.field, *plan.predictors, plan.event or plan.participant][k]
        if min(rates) == frac:
            excluded = f"Every site excluded {frac:.1%} of its rows."
        else:
            excluded = f"Exclusions ranged from {min(rates):.1%} to {frac:.1%}. Site {i + 1} lost {row.total - row.used}/{row.total} rows, including {p.missing[k]} missing “{field}”."
        if len(plan.predictors) > 1:
            excluded += f" Across sites, {fit.investigation.available - fit.used} rows were lost solely to missing adjustment fields."
        excluded += " Selection bias remains possible."
    analysis = "There are no adjustment fields in this model. Case mix remains untested."
    if len(plan.predictors) > 1:
        analysis = (
            contrasts(sites, ratio)
            + " Changes in range are descriptive and cannot identify a cause."
        )
        if ratio:
            analysis += " Conditional and marginal ratios can differ even without confounding."
    return dict(influence=lead, missing=excluded, model=analysis, population=profiles(plan, sites))
