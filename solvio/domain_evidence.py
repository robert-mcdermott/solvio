"""Bounded methods investigations using only validated, saved figure summaries."""

import hashlib
import json
from math import fsum, sqrt

from .chat_figures import FIGURE
from .outcome_review import checked_curve

# The search vocabulary is closed. Labels, participant data, identifiers and
# values from the saved figure cannot become terms or screening instructions.
SEEDS = {
    "adjustment": ("regression analysis", "sensitivity analysis"),
    "survival": ("survival analysis", "sensitivity analysis"),
    "mixed": ("longitudinal studies", "sensitivity analysis"),
    "trajectory": ("longitudinal studies", "model selection"),
    "volcano": ("differential gene expression", "reproducibility"),
    "proteomics": ("quantitative proteomics", "reproducibility"),
}
# Search phrase, evidence cues, and the next discriminating check.
TOPICS = {
    "selection": (
        "model selection", r"model selection|overfitt\w*|external validation|post[- ]selection",
        "Check whether the validation data influenced the choice of analysis, thresholds or subgroups.",
    ),
    "covariates": (
        "covariate adjustment",
        r"adjust(?:ed|ment)|multivariable|covariates?",
        "Check which variables were measured before exposure and whether adjustment changed the estimand.",
    ),
    "reversal": (
        "confounding",
        r"confound\w*|direction (?:changed|reversed)|sign reversal|unadjusted",
        "Check whether the same participants contributed to the two estimates and review the causal assumptions.",
    ),
    "curvature": (
        "nonlinear association",
        r"non[- ]?linear\w*|splines?|quadratic|u[- ]shaped",
        "Compare exposure ranges and units. A quadratic coefficient alone cannot locate a turning point within the observed range.",
    ),
    "modification": (
        "effect modification",
        r"effect modif\w*|interaction\w*",
        "Check the scale of the interaction and fit curvature jointly before attributing a difference to a subgroup.",
    ),
    "horizon": (
        "restricted mean survival time",
        r"restricted mean|RMST|follow[- ]up duration|time horizon",
        "Choose a clinically meaningful horizon before testing another cohort.",
    ),
    "censor": (
        "informative censoring",
        r"censor\w*|lost to follow[- ]up",
        "Check reasons for loss and compare follow-up by group.",
    ),
    "hazard": (
        "proportional hazards",
        r"proportional hazards?|time[- ]varying effects?|nonproportional\w*",
        "Compare interval-specific effects if the proportionality assumption is doubtful.",
    ),
    "competing": (
        "competing risks",
        r"competing (?:risks?|events?)|cumulative incidence|subdistribution",
        "Review event coding and compare absolute incidence at a common time.",
    ),
    "dropout": (
        "informative dropout",
        r"drop[- ]?out|attrition|missing (?:data|outcomes?)|imput\w*",
        "Use documented reasons for absence to set plausible shifts in missing outcomes.",
    ),
    "visits": (
        "visit frequency",
        r"irregular|visit (?:frequency|timing|schedule)|measurement times?|observation times?",
        "Separate missed visits from unscheduled measurements and compare common follow-up windows.",
    ),
    "random": (
        "random effects",
        r"mixed[- ]effects?|random (?:effects?|slopes?|intercepts?)|within[- ]subject",
        "Check whether participants have enough repeated observations to estimate individual slopes.",
    ),
    "validation": (
        "cross validation",
        r"cross[- ]validation|prediction error|external validation|overfitting",
        "Hold out whole participants and repeat model selection inside the training sample.",
    ),
    "multiplicity": (
        "false discovery rate",
        r"false discovery|FDR|multiple (?:testing|comparisons?)|adjusted p",
        "Repeat the analysis on the complete testing family and confirm the adjustment method.",
    ),
    "effect": (
        "fold change",
        r"fold[- ]changes?|effect sizes?|shrinkage",
        "Choose the minimum relevant change on scientific grounds before replication.",
    ),
    "enrichment": (
        "pathway enrichment",
        r"pathways?|gene set|enrichment",
        "Inspect the tested background and shared genes before interpreting pathway specificity.",
    ),
    "coverage": (
        "missing values",
        r"missing(?:ness| values?| data)|imput\w*|detection limit|undetected",
        "Check detection limits and repeat the comparison under plausible assumptions for missing intensities.",
    ),
    "batch": (
        "batch effects",
        r"batch effects?|normali[sz]\w*|technical vari\w*|instrument drift",
        "Check sample processing order and whether groups were confounded with batches.",
    ),
}
CONTEXT = {
    "adjustment": r"regression|confound\w*|adjusted|covariates?|multivariable|nonlinear|effect modification",
    "survival": r"survival|hazards?|censor\w*|competing risk\w*|time.to.event|cumulative incidence",
    "mixed": r"longitudinal|repeated measures?|mixed.effects?|trajector\w*|follow.up visits?",
    "volcano": r"gene expression|differential expression|transcriptom\w*|RNA.seq\w*",
    "proteomics": r"proteom\w*|protein (?:abundance|quantification|expression)|mass spectrometr\w*",
}
CONTEXT["trajectory"] = CONTEXT["mixed"]


def check(kind, status, note, priority=1):
    return dict(kind=kind, status=status, note=note, priority=priority)


def curve_window(curve, end):
    # Integrate the right-continuous step function without extrapolating.
    last, area, value, censored = 0, 0, 1, 0
    for s in curve.steps:
        if s.time > end:
            break
        area += (s.time - last) * value
        last = s.time
        value = s.survival
        censored += s.censored
    return area + (end - last) * value, censored


def survival(f):
    for c in f.curves:
        checked_curve(c)
    horizon = min(max((s.time for s in c.steps if s.risk >= 10), default=0) for c in f.curves)
    detail = f"{sum(c.n for c in f.curves)} participants and {sum(c.events for c in f.curves)} target events across {len(f.curves)} curves."
    rows = []
    if horizon <= 0:
        rows.append(
            check(
                "censor",
                "Insufficient support",
                "No common positive horizon with at least ten at risk per curve. Withhold time contrasts.",
                0,
            )
        )
    else:
        windows = [curve_window(c, horizon) for c in f.curves]
        fractions = [n / c.n for c, (_, n) in zip(f.curves, windows, strict=True)]
        spread = max(fractions) - min(fractions)
        rows.append(
            check(
                "censor",
                "Review follow-up" if any(fractions) else "No censoring through horizon",
                f"By {horizon:g} {f.unit}, censored as a share of each starting group, in plot order · "
                + ", ".join(f"{v:.1%}" for v in fractions)
                + ". These fractions do not test independent censoring.",
                0 if spread >= 0.1 else 2,
            )
        )
    if f.competing:
        note = "Target cumulative incidence accounts for competing events. A cause-specific hazard and a subdistribution hazard describe different quantities."
        if horizon > 0:
            rates = []
            for c in f.curves:
                v = next((s.incidence for s in reversed(c.steps) if s.time <= horizon), None)
                rates.append(f"{v.target:.1%} / {v.other:.1%}" if v else "0% / 0%")
            note += (
                f" Target / competing incidence at {horizon:g} {f.unit} in plot order · "
                + ", ".join(rates)
                + "."
            )
        rows.append(check("competing", "Separate endpoints", note, 0))
    elif horizon > 0:
        early = [curve_window(c, horizon / 2)[0] for c in f.curves]
        late = [v for v, _ in windows]
        note = (
            f"Restricted mean survival at {horizon / 2:g} and {horizon:g} {f.unit} in plot order · "
            + ", ".join(f"{x:.5g} → {y:.5g}" for x, y in zip(early, late, strict=True))
            + "."
        )
        reversal = False
        if len(late) == 2:
            a, b = early[1] - early[0], late[1] - late[0]
            reversal = a * b < 0 and min(abs(a), abs(b)) > 1e-12 * horizon
            if reversal:
                detail += " The ordering of the groups reverses between the two time horizons."
            elif min(abs(a), abs(b)) > 1e-12 * horizon:
                detail += " The ordering of the groups is the same at both time horizons."
            note += f" Second minus first · {a:.5g} → {b:.5g} {f.unit}."
        rows.append(
            check(
                "horizon",
                "Ordering reversed" if reversal else "Descriptive comparison",
                note,
                0 if reversal else 1,
            )
        )
    scores = [x for h in f.hazards or [] for x in h.ph or []]
    reported = [v.p for v in scores if v]
    flagged = sum(p < 0.05 for p in reported)
    note = f"{flagged} of {len(reported)} available Cox score checks below 0.05. {len(scores) - len(reported)} unavailable. These include correlated tests and cannot establish proportionality."
    if not scores:
        note = "No Cox proportionality diagnostic was saved. The curves alone cannot establish a constant hazard ratio."
    rows.append(
        check(
            "hazard",
            "Review time dependence" if flagged else "Assumption unresolved",
            note,
            0 if flagged else 2,
        )
    )
    return (
        detail,
        rows,
        "Risk sets checked against saved steps. Common horizon uses the earliest group limit with at least ten at risk just before a step. Curve summaries are unadjusted and exploratory, without uncertainty for between-group differences.",
    )


def longitudinal(f):
    rows = []
    interval_change = False
    if f.kind == "mixed":
        _, change, var = f.contrast()
        half = 1.959963984540054 * sqrt(var)
        weights = [a.visits[-1].terminal / a.n for a in f.arms]
        width = f.delta * fsum(weights)
        gaps = sum(a.gap for a in f.arms)
        intraclass = f.random / (f.random + f.noise)
        rows.append(
            check(
                "random",
                "Participant variation",
                f"Estimated intraclass correlation {intraclass:.4g} under the random-intercept fit. This assumes a common correlation within participants.",
            )
        )
        rows.append(
            check(
                "visits",
                "Coverage",
                f"{gaps} participants returned after an earlier gap. Missing at the final visit by group · "
                + ", ".join(f"{p:.1%}" for p in weights)
                + ".",
                0 if gaps else 2,
            )
        )
        scenario = f"Shifting absent final measurements by ±{f.delta:.5g} in adverse and favorable directions"
        if fsum(weights):
            scenario += f" gives {change - width:.5g} to {change + width:.5g}. Reaching zero requires a shift of {abs(change) / fsum(weights):.5g}."
        else:
            scenario = "All final measurements were observed. Earlier missingness may still matter."
        groups = len(f.arms)
    else:
        groups = len(f.groups)
        change, half = f.effect, f.half
        fit = next(m for m in f.fits if m.id == f.selected)
        close = sum(m.aic <= min(t.aic for t in f.fits) + 2 for m in f.fits)
        rows.append(
            check(
                "random",
                "Model uncertainty" if close > 1 else "Model selection",
                f"Selected {fit.id}. {close} of {len(f.fits)} eligible models were within two AIC units of the minimum. Selection adds uncertainty.",
                0 if close > 1 else 1,
            )
        )
        folds = f.check.folds if f.check else []
        if folds and all(v.selected for v in folds):
            n = sum(v.n for v in folds)
            rmse = sqrt(fsum(s.loss for v in folds for s in v.scores if s.id == v.selected) / n)
            wins = sum(v.selected == fit.id for v in folds)
            rows.append(
                check(
                    "validation",
                    "Selection varied" if wins < len(folds) else "Consistent selection",
                    f"Participant-level validation selected the full-data model in {wins}/{len(folds)} folds. Held-out RMSE {rmse:.5g} across {n} participants.",
                    0 if wins < len(folds) else 2,
                )
            )
        else:
            rows.append(
                check(
                    "validation",
                    "Unresolved",
                    "Participant-level prediction error could not be checked.",
                    0,
                )
            )
        width = None
        scenario = "No eligible missing-visit scenario was saved."
        if f.check:
            blocks = f.check.missing.blocks
            if any(b.gaps or b.terminal for b in blocks):
                width = sqrt(fit.noise) * fsum(
                    abs(b.gapWeight) + abs(b.terminalWeight) for b in blocks
                )
                scenario = f"Shifting eligible gaps and terminal absences by up to one residual SD gives {change - width:.5g} to {change + width:.5g}."
        if f.pooled:
            scenarios = f.pooled.pooled
            scenario += (
                " Pooled estimates and 95% intervals for baseline, lower and higher shifts · "
                + ", ".join(f"{v.estimate:.4g} [{v.lower:.4g}, {v.upper:.4g}]" for v in scenarios)
                + "."
            )
            if len({(v.lower > 0, v.upper < 0) for v in scenarios}) > 1:
                interval_change = True
                scenario += " The pooled interval conclusion changes across scenarios."
    sensitive = width is not None and width > 0 and width >= abs(change)
    rows.append(
        check(
            "dropout",
            "Direction sensitive"
            if sensitive
            else "Interval sensitive"
            if interval_change
            else "Missingness review",
            scenario,
            0 if sensitive or interval_change else 1,
        )
    )
    label = "Second minus first group change" if groups == 2 else "Overall change"
    detail = f"{label} over the fitted interval · {change:.5g} (approximate 95% interval {change - half:.5g} to {change + half:.5g})."
    if width:
        if sensitive:
            detail += " The assumed shifts can erase the estimated direction."
        else:
            detail += " The estimated direction persists throughout the tested shifts."
    if interval_change:
        detail += (
            " Whether the pooled interval excludes zero depends on the missing-outcome scenario."
        )
    return (
        detail,
        rows,
        "Model summaries rechecked against saved aggregate statistics. Shift ranges hold model parameters fixed and describe assumptions. They cannot determine the missingness mechanism.",
    )


def molecular(f):
    rows = []
    if f.kind == "volcano":
        genes = f.genes
        hits = [
            g
            for g in genes
            if g.adjusted <= f.alpha and abs(g.effect) >= f.minimum and g.effect != 0
        ]
        tested = f.overview.tested if f.overview else len(genes)
        hidden = sum(a + b for _, _, a, b in f.overview.bins) if f.overview else 0
        total = len(hits) + hidden
        detail = f"{total} of {tested} genes met the saved {f.correction} adjusted p ≤ {f.alpha:g} and absolute log2 fold change ≥ {f.minimum:g} thresholds with nonzero change."

        def stress(kind, label, retained):
            upper = retained + hidden
            count = f"{retained} to {upper}" if hidden else str(retained)
            rows.append(
                check(
                    kind,
                    "No hits remain" if not upper and total else "Threshold sensitivity",
                    f"{label} retains {count} of {total} hits with the other criterion fixed.",
                    0 if upper < total / 2 else 1,
                )
            )

        stress(
            "multiplicity",
            f"Halving the adjusted p threshold to {f.alpha / 2:g}",
            sum(g.adjusted <= f.alpha / 2 for g in hits),
        )
        limit = 2 * f.minimum or 1
        stress(
            "effect",
            f"Requiring absolute log2 fold change ≥ {limit:g}",
            sum(abs(g.effect) >= limit for g in hits),
        )
        both = sum(g.adjusted <= f.alpha / 2 and abs(g.effect) >= limit for g in hits)
        if total:
            count = f"{both} to {both + hidden}" if hidden else str(both)
            detail += f" Applying both stricter criteria together retains {count} of those hits."
        if p := f.pathways:
            rows.append(
                check(
                    "enrichment",
                    "Background coverage",
                    f"{p.hits}/{p.totalHits} hits and {p.background}/{tested} tested genes mapped to the pathway background. Overlap alone cannot establish pathway activation.",
                    0 if p.hits < p.totalHits else 1,
                )
            )
        methods = "Reapplied filters to saved estimates. No change to the testing family or the adjustment. Threshold sensitivity cannot establish reproducibility."
        if hidden:
            methods += f" {hidden} hits were stored in aggregate bins. Bounds allow none through all of those hits to survive the stricter filter."
    else:
        groups = [[q for q in f.qc if q.group == k] for k in ("A", "B")]
        missing = [1 - sum(q.observed for q in group) / (len(group) * f.total) for group in groups]
        hits = [p for p in f.proteins if p.adjusted <= 0.05]
        complete = sum(p.a + p.b == len(f.qc) for p in hits)
        strict = sum(p.adjusted <= 0.025 for p in hits)
        detail = f"{f.tested} of {f.total} proteins were tested. Among the {len(f.proteins)} retained proteins, {len(hits)} met BH adjusted p ≤ 0.05."
        if hits:
            both = sum(p.a + p.b == len(f.qc) and p.adjusted <= 0.025 for p in hits)
            detail += f" {both} of those hits meet both the stricter threshold and complete sample coverage."
        rows.append(
            check(
                "coverage",
                "Incomplete hits" if complete < len(hits) else "Coverage check",
                f"Missing intensities in A and B · {missing[0]:.1%} and {missing[1]:.1%}. {complete} of {len(hits)} retained hits had observations in every sample.",
                0 if complete < len(hits) else 1,
            )
        )
        rows.append(
            check(
                "multiplicity",
                "Threshold sensitivity",
                f"At BH adjusted p ≤ 0.025, {strict} of {len(hits)} retained hits remain.",
                0 if strict < len(hits) / 2 else 1,
            )
        )
        rows.append(
            check(
                "batch",
                "Unresolved",
                "Sample coverage cannot separate technical variation from biological change. Batch assignments are unavailable in the saved summary.",
                2,
            )
        )
        methods = "Coverage uses the full matrix. Hit checks use only the saved Welch estimates, up to the first 500 ordered by p. Filters do not refit models or impute missing intensities."
    return detail, rows, methods


def resolve(raw):
    f = FIGURE.validate_python(raw)
    if f.kind not in SEEDS:
        raise ValueError
    analyze = {
        "survival": survival,
        "mixed": longitudinal,
        "trajectory": longitudinal,
        "volcano": molecular,
        "proteomics": molecular,
    }[f.kind]
    detail, rows, methods = analyze(f)
    return {
        "kind": "replication",
        "index": 0,
        "observation": {
            "analysis": SEEDS[f.kind][0].capitalize(),
            "label": "Robustness checks",
            "detail": detail,
        },
        "replication": {
            "version": 3,
            "domain": f.kind,
            "methods": methods,
            "hypotheses": rows,
            "digest": hashlib.sha256(
                json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
        },
    }


def local(saved):
    """Render the same checks without a search, model request or new attachment."""
    if not saved or saved["chart"]["synthetic"] is not False or "pipelineResult" in saved:
        raise ValueError
    ref = resolve(saved["figure"])
    info = ref["replication"]
    lines = ["## Robustness checks", ref["observation"]["detail"]]
    for h in sorted(info["hypotheses"], key=lambda row: row["priority"]):
        title, _, action = TOPICS[h["kind"]]
        lines.extend([f"### {title.capitalize()} · {h['status']}", h["note"], action])
    lines.extend(
        [
            "### Methods and limits",
            info["methods"],
            "Calculated from the saved figure. No literature search or model call.",
        ]
    )
    return "\n\n".join(lines)
