"""Reconstruct time-to-event and visit results from authorized aggregate data."""

import re
from math import exp, fsum, isclose, isfinite, log, sqrt
from sys import float_info

from pydantic import ValidationError

from .chat_figures import FIGURE, chi_probability
from .interval_review import label, number
from .trajectory import basis, dot

KINDS = {"trajectory", "mixed", "survival", "followup", "cohort", "coverage"}
UNIT = r"(hours?|days?|weeks?|months?|years?)"
VALUE = r"(-?(?:\d+(?:\.\d+)?|\.\d+))"
TIME = re.compile(rf"(?<![\w.]){VALUE}[ -]*{UNIT}\b|\b{UNIT}\s+{VALUE}\b", re.I)
SURVIVAL = r"\b(?:survival|log[ -]?rank|km|median|at risk|incidence|competing|hazards?|cox|fine[– -]?gray|curves?)\b"
VISITS = r"\b(?:visits?|follow[ -]?up|missing|returned|gaps?|complete pairs?|dropout|coverage)\b"


def checked_curve(curve):
    """Independently rebuild KM and its log-log interval. AJ is checked by Curve."""
    if curve.steps[0].incidence:
        return
    prob, greenwood, median = 1.0, 0.0, None
    for step in curve.steps:
        n, d = step.risk, step.events
        prob *= (n - d) / n
        if prob <= 0.5 + 8 * float_info.epsilon and median is None:
            median = step.time
        if not isclose(prob, step.survival, abs_tol=1e-10):
            raise ValueError("Survival differs from risk sets.")
        if 0 < prob < 1:
            greenwood += d / (n * (n - d))
            width = 1.959963984540054 * sqrt(greenwood) / (-log(prob))
            if step.lower is None or not (
                isclose(step.lower, prob ** exp(width), abs_tol=1e-9)
                and isclose(step.upper, prob ** exp(-width), abs_tol=1e-9)
            ):
                raise ValueError("Survival interval differs from risk sets.")
        elif step.lower is not None:
            raise ValueError("Interval unavailable at boundary.")
    if curve.median != median:
        raise ValueError("Median differs from first crossing.")


def log_rank(curves):
    """Global log-rank, with tied failures counted before censoring."""
    k = len(curves) - 1
    if not k:
        return
    risk = [c.n for c in curves]
    rows = {}
    for i, c in enumerate(curves):
        for s in c.steps:
            rows.setdefault(s.time, []).append((i, s))
    # Augmented covariance system for all but the reference group.
    matrix = [[0.0] * (k + 1) for _ in range(k)]
    for time in sorted(rows):
        steps = rows[time]
        failures = sum(s.events for _, s in steps)
        total = sum(risk)
        if total > 1 and failures:
            factor = failures * (total - failures) / (total**2 * (total - 1))
            for i, row in enumerate(matrix):
                row[-1] -= risk[i] * failures / total
                for j in range(k):
                    row[j] += factor * risk[i] * ((total if i == j else 0) - risk[j])
        for i, s in steps:
            if i < k:
                matrix[i][-1] += s.events
            risk[i] -= s.censored + s.events
    score = [r[-1] for r in matrix]
    for i in range(k):
        pivot = max(range(i, k), key=lambda j: abs(matrix[j][i]))
        matrix[i], matrix[pivot] = matrix[pivot], matrix[i]
        divisor = matrix[i][i]
        if abs(divisor) < 1e-10:
            return
        matrix[i] = [x / divisor for x in matrix[i]]
        for j in range(k):
            if i != j:
                matrix[j] = [
                    x - matrix[j][i] * y for x, y in zip(matrix[j], matrix[i], strict=True)
                ]
    stat = fsum(v * r[-1] for v, r in zip(score, matrix, strict=True))
    if stat >= 0:
        return stat, k, chi_probability(stat, k)


def hazards(f):
    names = {
        "gray": "Fine–Gray subdistribution",
        "target": "Target cause-specific",
        "other": "Competing cause-specific",
        "cox": "Cox",
    }
    for h in f.hazards or []:
        metric = "sHR" if h.model == "gray" else "HR"
        yield f"**{names[h.model]} model**"
        yield ""
        yield f"| Term | {metric} | 95% CI | Interval relative to 1 |"
        yield "|---|---:|---:|---|"
        for t in h.terms:
            direction = (
                "above"
                if t.lower > 1
                else "below"
                if t.upper < 1
                else "includes 1, direction uncertain"
            )
            yield f"| {label(t.name)} | {number(t.hr, 1)} | {number(t.lower, 1)} to {number(t.upper, 1)} | {direction} |"
        yield ""
        events = (
            sum(c.events for c in f.curves)
            if h.model != "other"
            else sum(s.incidence.competing for c in f.curves for s in c.steps)
        )
        if events < 10 * len(h.terms):
            yield "Few events per coefficient. Estimates may be unstable."
        if h.ph:
            flagged = any(t and t.p < 0.05 for t in h.ph)
            if flagged:
                yield "A proportional hazards check flagged time variation at p < 0.05. A single hazard ratio may hide changes over time."
            elif None in h.ph:
                yield "Some proportional hazards checks were unavailable."
            else:
                yield "No time trend flagged at p < 0.05. This does not establish proportional hazards."
        yield ""
    if f.hazards:
        yield "Hazard ratios describe rates on their respective scales. They cannot be read as risk ratios or causal effects. I checked the interval arithmetic and test probabilities from saved model summaries. Refitting needs the original table."
        yield ""


def survival(f, q, focus):
    for c in f.curves:
        checked_curve(c)
    unit = f.unit
    time = f.initial
    if focus is not None:
        times = sorted({0.0, f.initial} | {s.time for c in f.curves for s in c.steps})
        time = times[focus]
    requested = TIME.findall(q)
    if requested:
        before, suffix, prefix, after = requested[0]
        time = float(before or after)
        if (
            len(requested) != 1
            or not isfinite(time)
            or time < 0
            or (suffix or prefix).lower().rstrip("s") != unit.rstrip("s")
            or re.search(r"\d\s*(?:,|and|or|to|[-–])\s*\d", q)
        ):
            return f"Choose one time in {unit}, the unit recorded for this endpoint. Use a nonnegative value."
    method = "Aalen–Johansen cumulative incidence" if f.competing else "Kaplan–Meier survival"
    lines = [f"**{method} · {label(f.endpoint)} at {time:g} {unit} from {label(f.origin)}**", ""]
    for i, c in enumerate(f.curves):
        name = label(c.name)
        point = c.point(time)
        if point is None:
            lines.append(f"- {name} · Beyond observed follow-up. No estimate.")
            continue
        row, step, prob = point
        ci = (
            f"95% CI {step.lower:.3%} to {step.upper:.3%}"
            if step and step.lower is not None
            else "interval unavailable"
        )
        note = f"- {name} · {prob:.3%} ({ci}), {row.risk} at risk just before this time, {c.n} initially."
        if f.competing:
            other = step.incidence.other if step else 0
            free = step.survival if step else 1
            note += f" {label(f.competing)} {other:.3%}, event-free {free:.3%}."
            if f.adjusted:
                note += (
                    f" Standardized target incidence {f.adjusted.at(i, time):.3%}"
                    + f.adjusted.uncertainty(i, time)
                    + "."
                )
        else:
            median = f"{c.median:g} {unit}" if c.median is not None else "not reached"
            note += f" Median survival {median}."
        if row.risk < 10:
            note += " Fewer than ten remain at risk. Interpret this estimate cautiously."
        lines.append(note)
    lines.append("")
    if f.competing:
        lines.append(
            "The competing event precludes the target as a first event. Group differences are descriptive. Separate bands do not test a difference."
        )
        if f.adjusted:
            lines.append(
                "Standardized probabilities come from the saved Fine–Gray fit. The risk sets alone cannot reproduce that fit."
            )
    elif len(f.curves) > 1:
        test = log_rank(f.curves)
        if test:
            stat, df, p = test
            lines.append(
                f"Unadjusted global log-rank χ² {stat:.5g} on {df} df, p {number(p, 0.05)}. This compares entire curves. It cannot establish equivalence or identify a particular time of separation."
            )
        else:
            lines.append("The risk sets do not support a global log-rank comparison.")
    lines += ["", *hazards(f)]
    if not f.hazards and re.search(r"hazard|cox|fine[ –-]?gray", q, re.I):
        lines.append(
            "No structured model coefficients were saved. Refit the requested model to check the ratios."
        )
    lines.append(
        "_Curve estimates and pointwise intervals checked against saved event and censor counts._"
    )
    return "\n".join(lines)


def longitudinal(f):
    if f.kind == "followup":
        recorded, absent = f.groups
        total = recorded.count + absent.count
        return (
            f"**{label(f.followup)} · follow-up availability**\n\n"
            f"{recorded.count} of {total} have follow-up. {recorded.observed} have both measurements. "
            f"{recorded.count - recorded.observed} lack baseline only, {absent.observed} lack follow-up only and {absent.count - absent.observed} lack both. "
            "Availability does not establish the size of a within-person change."
        )
    if f.kind == "coverage":
        return "\n\n".join(
            [
                f"**{s.version}** · "
                + ", ".join(
                    f"{label(step.measure)} {step.observed}/{s.total} recorded" for step in s.steps
                )
                for s in f.series
            ]
            + [
                "Marginal counts cannot identify complete pairs or who returned after a missed visit."
            ]
        )
    complete = sum(p.count for p in f.patterns if "0" not in p.mask)
    intermittent = sum(p.count for p in f.patterns if "01" in p.mask)
    lines = [
        f"**Visit coverage · {complete} of {f.total} complete across all visits**",
        "",
        "| Visit | Recorded | Missing | Recorded after a gap |",
        "|---|---:|---:|---:|",
    ]
    for i, v in enumerate(f.visits):
        seen = sum(p.count for p in f.patterns if p.mask[i] == "1")
        resumed = sum(p.count for p in f.patterns if i and p.mask[i - 1 : i + 1] == "01")
        lines.append(f"| {label(v)} | {seen} | {f.total - seen} | {resumed if i else '—'} |")
    lines.append("")
    if len(f.visits) > 1:
        pairs = sum(p.count for p in f.patterns if p.mask[0] == p.mask[-1] == "1")
        lines.append(
            f"{pairs} rows have both first and last measurements. {intermittent} had a recorded visit after a gap. Counts use the saved visit order."
        )
    lines.append(
        "These counts cannot distinguish dropout from missed measurement or determine whether missingness is random."
    )
    return "\n".join(lines)


def mixed(f, focus):
    title, effect, variance = f.contrast()
    half = 1.959963984540054 * sqrt(variance)
    lines = [
        f"**{label(f.outcome)} · {label(title)} change over follow-up**",
        f"{effect:.5g} (approximate 95% CI {effect - half:.5g} to {effect + half:.5g}). "
        + ("The interval includes zero." if abs(effect) <= half else "The interval excludes zero."),
    ]
    if focus is not None:
        lines.append(" · ".join(label(s) for s in f.select(focus)))
    weight = 0
    for g in f.arms:
        lost = g.visits[-1].terminal
        weight += lost / g.n
        slope = g.change / (f.times[-1] - f.times[0])
        lines.append(
            f"{label(g.name)} · slope {slope:.5g} per unit of {label(f.time)}. {lost} of {g.n} missing at the last visit. {g.gap} returned after an earlier gap."
            + (
                f" Baseline mean difference by final absence (missing minus retained) {g.baselineGap:.5g}."
                if g.baselineGap is not None
                else ""
            )
        )
    if weight:
        shift = weight * f.delta
        pattern = " in opposite directions across groups" if len(f.arms) > 1 else ""
        lines.append(
            f"Shifting missing final outcomes by up to ±{f.delta:.5g} from model expectations{pattern} gives {effect - shift:.5g} to {effect + shift:.5g}. "
            + (
                "The scenario range reaches zero."
                if abs(effect) <= shift
                else "The scenario range stays on one side of zero."
            )
            + f" A shift of {abs(effect) / weight:.5g} would reach zero. This range describes assumptions, without sampling uncertainty."
        )
    else:
        lines.append("All participants have a final measurement. No terminal shift applies.")
    lines.append(
        "I checked the random-intercept model against saved aggregate moments. The fit assumes missing at random given modeled data. Final absence alone cannot establish informative dropout. Review visit timing and recorded reasons for loss to follow-up."
    )
    return "\n\n".join(lines)


def review_sites(study, question=""):
    reference = study.reference
    lines = [
        "Cross-site check · each correction subtracts the participant-weighted mean error on all other validation sites, in full or by half."
    ]
    selected = {
        int(number)
        for number in re.findall(r"\b(?:site|hospital|institution)\s*#?\s*(\d{1,3})\b", question)
    }
    if len(selected) == 1 and not re.search(
        r"\b(?:compare|versus|vs|other sites|sites|and \d+)\b", question
    ):
        target = selected.pop()
        if not 1 <= target <= len(study.sites):
            return [f"Choose a site number from 1 to {len(study.sites)} in the saved comparison."]
    else:
        target = None
    affected = []
    for i, s in enumerate(study.sites, 1):
        if target and i != target:
            continue
        others = [t for t in study.sites if t is not s]
        offset = fsum(t.signed for t in others) / sum(t.n for t in others)
        mse = s.squared / s.n
        bias = s.signed / s.n
        shifts = []
        if min(s.withGaps, s.n - s.withGaps) >= 8:
            diff = sqrt(s.gapSquared / s.withGaps) - sqrt(
                max(0, s.squared - s.gapSquared) / (s.n - s.withGaps)
            )
            shifts.append(
                f"Observed RMSE difference, participants with gaps minus those without {diff:+.4g}"
            )
        if min(s.secondGroup, s.n - s.secondGroup) >= 8:
            share = reference.secondGroup / reference.n
            adjusted = sqrt(
                share * s.secondSquared / s.secondGroup
                + (1 - share) * max(0, s.squared - s.secondSquared) / (s.n - s.secondGroup)
            )
            shifts.append(f"At the training group mix RMSE was {adjusted:.4g}")
        for name, c in (("Full", offset), ("Half", offset / 2)):
            diff = c * c - 2 * c * bias
            margin = 2 * abs(c) * s.half
            verdict = (
                "lower error"
                if diff + margin < 0
                else "higher error"
                if diff - margin > 0
                else "uncertain"
            )
            if verdict == "higher error":
                affected.append(i)
            shifts.append(f"{name} RMSE {sqrt(max(0, mse + diff)):.4g} ({verdict})")
        if target:
            direction = (
                "overpredicted"
                if bias > 0
                else "underpredicted"
                if bias < 0
                else "had zero mean bias"
            )
            reason = (
                "The other sites had the opposite bias. Applying their offset pushed predictions farther from this site's average."
                if bias * offset < 0
                else "The full offset overshot this site's bias and increased squared error."
                if abs(bias - offset) > abs(bias)
                else "The full offset reduced the observed absolute bias."
                if abs(bias - offset) < abs(bias)
                else "The full offset did not change absolute bias."
            )
            spread = sqrt(max(0, mse - bias * bias))
            lines.insert(
                0,
                f"At Site {i}, the original model {direction} on average. {reason} The other sites' mean error was {offset:+.4g}. An offset leaves the residual spread ({spread:.4g}) unchanged.",
            )
            shifts.append(f"Uncorrected bias interval {bias - s.half:.4g} to {bias + s.half:.4g}")

            def missing(v):
                return v.missing / (v.observations + v.missing + v.outside)

            shifts.append(
                f"Recorded missing outcomes {missing(s):.1%} versus {missing(reference):.1%} in training, whole-number measurements {s.whole / s.observations:.1%} versus {reference.whole / reference.observations:.1%}"
            )
            if s.terminal:
                shifts.append(
                    "Check reasons for missed final visits and whether follow-up schedules differ"
                )
            if abs(s.whole / s.observations - reference.whole / reference.observations) >= 0.2:
                shifts.append(
                    "Check instrument resolution, rounding and unit conversions before recalibration"
                )
        lines.append(
            f"Site {i} · original RMSE {sqrt(mse):.4g}, bias {bias:.4g}. "
            + ". ".join(shifts)
            + f". First observed outcome difference versus training {s.first / s.n - reference.first / reference.n:+.4g}, mean visit time difference {s.time / s.n - reference.time / reference.n:+.4g}. {s.missing} recorded missing, {s.terminal} after last observation. {s.whole / s.observations:.1%} whole numbers."
        )
    if not target:
        lines.insert(
            0,
            "At least one adjustment increased error at "
            + ", ".join(f"Site {i}" for i in sorted(set(affected)))
            + " under the paired interval check. Avoid applying a shared correction automatically."
            if affected
            else "No site showed a clear increase under the paired interval check. This does not demonstrate a benefit.",
        )
    lines.append(
        "Labels use paired 95% intervals for change in mean squared error, conditional on the correction. Compare group mix, timing and measurement precision. These are exploratory associations with shared calibration data. Verify corrections on another independent site."
    )
    return lines


def trajectory(f, focus):
    def name(model):
        return (
            "Natural cubic spline"
            if model.startswith("spline")
            else "Quadratic"
            if model.startswith("quadratic")
            else "Linear"
        ) + (
            " with participant intercepts and slopes"
            if model.endswith("Slope")
            else " with participant intercepts"
        )

    fit = next(m for m in f.fits if m.id == f.selected)
    best = min(m.aic for m in f.fits)
    lo, hi = f.interval
    summary = [
        f"I checked the longitudinal comparison. **{name(fit.id)}** was selected.",
        "Among models within 2 AIC units of the minimum, Solvio prefers fewer parameters, then lower AIC."
        if len(f.fits) > 1
        else "Only one model qualified. There is no ranking.",
        "| Model | Parameters | AIC | Δ AIC |\n|---|---:|---:|---:|\n"
        + "\n".join(
            f"| {name(m.id)} | {m.parameters} | {m.aic:.3f} | {m.aic - best:.3f} |"
            for m in sorted(f.fits, key=lambda m: m.aic)
        ),
    ]
    reasons = {
        "support": "insufficient repeated measurements or distinct times",
        "boundary": "a variance or correlation near its boundary",
        "unstable": "an unstable fit",
    }
    summary.extend(f"{name(m.id)} was withheld due to {reasons[m.reason]}." for m in f.skipped)
    span = max(g.last for g in f.groups) - min(g.first for g in f.groups)
    for g, b in zip(f.groups, fit.blocks, strict=True):
        rate = 2 * b.beta[1] / span
        if len(b.beta) >= 3:
            start, end = (
                2 * dot(basis(len(b.beta), f.scale(t), True), b.beta) / span for t in (lo, hi)
            )
            summary.append(
                f"For {label(g.name)}, the fitted mean rate of change goes from {start:.5g} to {end:.5g} per time unit over the comparison range."
            )
        else:
            summary.append(
                f"For {label(g.name)}, the fitted mean rate of change is {rate:.5g} per time unit."
            )
    if f.check:
        folds = f.check.folds
        if folds and all(v.selected for v in folds):
            n = sum(v.n for v in folds)
            error = sqrt(fsum(s.loss for v in folds for s in v.scores if s.id == v.selected) / n)
            summary.append(
                f"Five-fold prediction RMSE was {error:.6g} on {n} held-out participants. Model selection repeated in training. Each participant had equal weight. {sum(v.selected == fit.id for v in folds)} of 5 folds selected the full-data model. {sum(v.outside for v in folds)} measurements fell outside the training range for their group."
            )
            scores = {}
            for m in f.fits:
                losses = [s.loss for v in folds for s in v.scores if s.id == m.id]
                if len(losses) == 5:
                    scores[m.id] = sqrt(fsum(losses) / n)
            if fit.id in scores:
                lowest = min(scores, key=scores.get)
                summary.append(
                    f"The full-data choice scored {scores[fit.id]:.6g} RMSE. The lowest complete candidate RMSE was {scores[lowest]:.6g} for {name(lowest)}. Small differences can reflect sampling variation."
                )
            else:
                summary.append("The full-data choice could not be scored in every fold.")
        else:
            summary.append(
                "Prediction error is unavailable because of insufficient repeat visits or an unstable training fold."
            )
        blocks = f.check.missing.blocks
        gaps = sum(v.gaps for v in blocks)
        terminal = sum(v.terminal for v in blocks)
        summary.append(
            (
                "Using the confirmed shared schedule. "
                if f.check.missing.shared
                else "Only explicit missing outcomes counted. "
            )
            + f"{gaps} earlier gaps and {terminal} terminal gaps in {sum(v.early for v in blocks)} participants with terminal gaps. {sum(v.excluded for v in blocks)} missing visits outside group ranges were excluded."
        )
        widths = {}
        if gaps:
            widths["Earlier visits"] = sqrt(fit.noise) * fsum(abs(v.gapWeight) for v in blocks)
        if terminal:
            widths["Possible dropout"] = sqrt(fit.noise) * fsum(
                abs(v.terminalWeight) for v in blocks
            )
        if len(widths) == 2:
            widths["Both patterns"] = fsum(widths.values())
        for pattern, width in widths.items():
            tipping = abs(f.effect) / width if width > 1e-12 else None
            summary.append(
                f"{pattern} · change range {f.effect - width:.6g} to {f.effect + width:.6g} at ±1 residual SD. "
                + (
                    "No material shift."
                    if tipping is None
                    else f"Reaching zero requires a shift of {tipping:.5g} residual SD. "
                    + (
                        "Direction is sensitive at one SD."
                        if tipping <= 1
                        else "Direction can change at two SD."
                        if tipping <= 2
                        else "Direction holds even at two SD."
                    )
                )
            )
        if widths and not f.pooled:
            margin = abs(f.effect) - f.half
            summary.append(
                "The original 95% interval already includes zero."
                if margin <= 0
                else "Revisit the inference. The one SD shift can exceed the original interval’s distance from zero. Refit under plausible missingness assumptions before claiming a difference."
                if max(widths.values()) >= margin
                else "The one SD shift is smaller than the original interval’s distance from zero. This check does not recalculate uncertainty."
            )
        summary.append(
            "These scenarios shift conditional means independently by group and pattern at fixed covariance. They test direction only and cannot establish informative dropout."
            if widths
            else "No eligible missing visits to stress-test. Informative dropout cannot be ruled out."
        )
    if f.pooled:
        directions = set()
        for scenario, v in zip(
            ("Missing at random", "Lower change", "Higher change"), f.pooled.pooled, strict=True
        ):
            summary.append(
                f"{scenario} · pooled change {v.estimate:.5g} (95% CI {v.lower:.5g} to {v.upper:.5g})."
            )
            directions.add(1 if v.lower > 0 else -1 if v.upper < 0 else 0)
        summary.append(
            "The interval conclusion depends on the missing outcomes."
            if len(directions) > 1
            else "All three intervals include zero."
            if 0 in directions
            else "All three intervals exclude zero in the same direction."
        )
        summary.append(
            "Rubin pooling across 20 imputations holds covariance ratios and model selection fixed. The shifted scenarios assess assumptions about missing outcomes."
        )
    if f.external:
        for g, a in zip(f.groups, f.external, strict=True):
            n = a.participants
            bias = a.signed / n
            summary.append(
                f"External cohort · {label(g.name)} · {n} participants, {a.observations} measurements. Frozen predictions with equal participant weight gave RMSE {sqrt(a.squared / n):.5g}, MAE {a.absolute / n:.5g} and bias (predicted minus observed) {bias:.5g} (95% CI {bias - a.half:.5g} to {bias + a.half:.5g}). Excluded {a.missing} missing and {a.outside} out-of-range outcomes."
            )
    if f.transfer:
        summary[1:1] = review_sites(f.transfer)
    if fit.random.c:
        summary.append(
            f"The estimated participant slope SD was {2 * sqrt(fit.random.c * fit.noise) / span:.5g} per time unit."
        )
    if isinstance(focus, int) and 0 <= focus < 11 * len(f.groups):
        summary.append(" · ".join(label(v) for v in f.select(focus)))
    summary.append(
        f"{label(f.label)} change in {label(f.outcome)} from {label(f.time)} {lo:.6g} to {hi:.6g} was {f.effect:.6g} (conditional 95% CI {f.effect - f.half:.6g} to {f.effect + f.half:.6g})."
    )
    summary.append(
        f"All fits used the same {sum(g.observations for g in f.groups)} measurements. {f.omitted} missing outcomes were omitted. Irregular timing alone cannot establish dropout. This assumes ignorable timing and missingness. The interval excludes selection uncertainty and AIC cannot establish external predictive accuracy."
    )
    return "\n\n".join(summary)


def answer(turn):
    if turn.mode != "chat" or turn.sources or turn.plan.get("reuseFrom"):
        return
    raw = getattr(turn, "_statistic_figure", None) or (getattr(turn, "attachment", None) or {}).get(
        "figure"
    )
    if (
        not raw
        or raw.get("kind") not in KINDS
        or (raw["kind"] == "cohort" and not raw.get("visits"))
    ):
        return
    q = turn.question.lower()
    if raw["kind"] == "trajectory":
        q = re.sub(r"\bfit (best|better)\b", r"\1", q)
    if re.search(
        r"\b(?:search|papers?|literature|pubmed|publications?|code|plot|rerun|replot|refit|new data|upload|define|explain how|what is (?:a|an)|do not|don't|never|without|fit|make|draw|create)\b",
        q,
    ):
        return
    topic = SURVIVAL if raw["kind"] == "survival" else VISITS
    if raw["kind"] == "trajectory":
        topic += r"|\b(?:sites?|hospitals?|institutions?|measurement differences|corrections?|recalibrat\w*|external|bias|cohorts?|imput\w*|pool\w*|aic|models?|splines?|cross[ -]validat\w*|held[ -]out|predict\w*|generali[sz]\w*|rmse|sensitive|sensitivity|slopes?|trends?|trajector\w*|mixed|changes?|attrition|linear|quadratic|curvature|nonlinear)\b"
    if raw["kind"] == "mixed":
        topic += r"|\b(?:slopes?|trends?|trajector\w*|shift|mixed|change|drop[ -]?out|tipping|attrition|sensitivity|retention)\b"
    if not re.search(topic, q) and not re.fullmatch(
        r"(?:(?:can you|please) )?(?:(?:interpret|summari[sz]e) (?:these|the|my|this) (?:results?|findings?|estimates?|analysis|intervals?)|what (?:does this|do these(?: results| estimates| intervals)?) mean|what can (?:we|i) conclude(?: from (?:these|the) results)?|is (?:it|this) (?:statistically )?significant)[?.! ]*",
        q.strip(),
    ):
        return
    try:
        f = FIGURE.validate_python(raw)
        if f.kind == "trajectory":
            if f.transfer and re.search(
                r"\b(?:sites?|hospitals?|institutions?|corrections?|measurement differences|recalibrat\w*)\b",
                q,
            ):
                return "\n\n".join(review_sites(f.transfer, q))
            return trajectory(f, turn.plan.get("analysisFocus"))
        if f.kind == "mixed":
            return mixed(f, turn.plan.get("analysisFocus"))
        return (
            survival(f, q, turn.plan.get("analysisFocus"))
            if f.kind == "survival"
            else longitudinal(f)
        )
    except (ValueError, IndexError, ValidationError, OverflowError):
        return "I couldn’t reconcile the saved estimates with their counts or model summaries. Recalculate the analysis from the original table before interpreting it."
