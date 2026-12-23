"""Opt-in local results for an investigation. Never part of public search or inference."""

import re
from bisect import bisect_right
from math import isclose
from sys import float_info
from uuid import UUID

from django.http import Http404
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import stored_evidence
from .access import ChartSummary
from .analysis_records import AnalysisRecord
from .chat_figures import Figure, HeldOut, JointFit, Volcano
from .correlation import verified_coefficients
from .library_contract import Fit, Plan

SCHEMA = "solvio.investigation.v2"
LEGACY_STANDALONE = "solvio.analysis-report.v1"
STANDALONE = "solvio.analysis-report.v2"
LIMIT = 4


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    created: str
    text: str = Field(min_length=1, max_length=4000)
    pathway: str | None = Field(default=None, max_length=3000)
    goal: str | None = Field(default=None, min_length=1, max_length=2000)
    chart: ChartSummary
    figure: Figure | None = None
    run: AnalysisRecord | None = None
    storedFit: Fit | None = None
    storedPlan: Plan | None = None
    round_id: UUID | None = None
    compare: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_stored(self):
        if (self.storedPlan is None) != (self.storedFit is None):
            raise ValueError
        if self.storedPlan:
            if (
                self.figure
                or self.run
                or self.chart.synthetic
                or self.storedPlan.method != "investigation"
            ):
                raise ValueError
            self.storedFit.verify(self.storedPlan)
            if [(t.label, t.value) for t in self.storedFit.terms] != [
                (t.label, t.value) for t in self.chart.rows
            ]:
                raise ValueError
        return self


def selections(params):
    if set(params) - {"analysis", "figure", "replay", "compare"} or params.getlist(
        "replay"
    ) not in (
        [],
        ["1"],
    ):
        raise ValueError
    ids = [UUID(value) for value in params.getlist("analysis")]
    figures = [UUID(value) for value in params.getlist("figure")]
    if (
        len(ids) > LIMIT
        or len(set(ids)) != len(ids)
        or len(set(figures)) != len(figures)
        or not set(figures) <= set(ids)
    ):
        raise ValueError
    comparisons = {}
    for value in params.getlist("compare"):
        key, _, digest = value.partition(".")
        pk = UUID(key)
        if pk not in ids or pk in comparisons or not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError
        comparisons[pk] = digest
    return {pk: (pk in figures, comparisons.get(pk)) for pk in ids}


def collect(runs, selected, rounds):
    """The caller has scoped runs to the visible conversation and project of origin."""
    turns = runs.filter(pk__in=selected, mode="chat", plan__savedAnalysis=True).in_bulk()
    results = []
    for pk, (include_figure, comparison) in selected.items():
        turn = turns.get(pk)
        if (
            not turn
            or not turn.attachment
            or "pipelineResult" in turn.attachment
            or {"pipelineReview", "recoveredRef", "analysisRef"} & turn.plan.keys()
        ):
            raise Http404
        saved = turn.attachment
        stored = include_figure and saved.get("storedPlan") and saved.get("storedFit")
        if not saved.get("chart") or (include_figure and not (saved.get("figure") or stored)):
            raise Http404
        item = Result(
            id=pk,
            created=turn.created.isoformat(),
            text=saved["text"],
            chart=saved["chart"],
            **({"run": saved["run"]} if saved.get("run") else {}),
            **(
                {"storedPlan": saved["storedPlan"], "storedFit": saved["storedFit"]}
                if stored
                else {"figure": saved["figure"]}
                if include_figure
                else {}
            ),
            **({"compare": comparison} if comparison else {}),
        )
        if turn.plan.get("evidencePlan") and any(
            r.get("analysisOrigin", {}).get("turn") == str(pk) for r in rounds
        ):
            item.goal = turn.question
        for research in rounds:
            ref = research.get("analysisOrigin", {})
            if ref.get("turn") == str(pk) and ref.get("pathway"):
                volcano = Volcano.model_validate(saved["figure"])
                entries = [volcano.pathway(i) for i in ref.get("pathwayIndices", [ref["index"]])]
                item.pathway = " · ".join(
                    [f"{entry['label']} · {entry['detail']}" for entry in entries]
                    + [f"Library SHA-256 · {volcano.pathways.library.sha256}"]
                )
                break
        origin = turn.plan.get("investigationRef")
        if origin and any(r["id"] == origin for r in rounds):
            item.round_id = UUID(origin)
        results.append(item.model_dump(mode="json", exclude_unset=True))
    return results


def joint_reading(f):
    result = f.comparison.refinement
    if not result:
        return ""
    if not isinstance(result, JointFit):
        return f" Joint model withheld ({result.reason}). Separate signals remain exploratory."
    if not isinstance(result.validation, HeldOut):
        return f" Held-out comparison withheld ({result.validation.reason}). Predictive value remains unresolved."
    folds = result.validation.folds

    def score(field):
        mse = sum(getattr(row, field) * row.n for row in folds) / f.n
        return mse if f.odds else mse**0.5

    base, joint = score("base"), score("joint")
    wins = sum(row.joint < row.base * (1 - 1e-10) for row in folds)
    metric = "Brier score" if f.odds else "RMSE"
    if f.external:
        return f" Internal five-fold {metric} · additive {base:.5g}, joint {joint:.5g}. Lower joint error in {wins}/5 folds."
    verdict = (
        "Candidate for external validation."
        if joint < base * (1 - 1e-10) and wins >= 4
        else "No consistent advantage. Retain the additive reference."
    )
    return f" Five-fold held-out {metric} · additive {base:.5g}, joint {joint:.5g}. Lower joint error in {wins}/5 folds. {verdict} Independent replication remains open."


def pooled_methods(f):
    family = "logistic" if f.odds else "linear"
    support = [
        f"{r.label} ({t.outside} of {t.missing * f.pool.draws} matches)"
        for r, t in zip(f.intervals, f.pool.terms, strict=True)
        if t.outside
    ]
    return (
        f"We fitted additive {family} regression in {f.pool.draws} completed datasets "
        f"({f.n} observed outcomes, {f.pool.complete} complete cases, {f.pool.excluded} missing outcomes excluded). "
        "Sequential predictive mean matching (five donors with Bayesian regression draws) included the observed outcome and preceding predictors "
        "in order of increasing missingness (seed 2417). We combined "
        + ("log odds coefficients before exponentiation" if f.odds else "coefficients")
        + " using Rubin’s rules and Barnard–Rubin degrees of freedom for pointwise 95% t intervals."
        + " This assumes independent rows, compatible models and missingness at random conditional on the included variables."
        + (
            " Some predicted means lay outside the donor score range for "
            + ", ".join(support)
            + ". These matches may be unreliable."
            if support
            else ""
        )
    )


def external_reading(f):
    text = original_reading(f)
    if not f.transport or not (s := f.transport.strategies):
        return text
    if a := s.alternative:
        text += (
            f" The {a.model} alternative selected on calibration scored {a.score:.5g} on complete test rows. "
            f"MSE reduction vs original {a.gain:.5g} (approximate paired 95% interval "
            f"{a.gain - a.margin:.5g} to {a.gain + a.margin:.5g})."
        )
        if f.sites:
            text += (
                " Alternative test scores · "
                + ", ".join(
                    f"Site {i} {g.stats.alternative.score:.5g}" if g.stats else f"Site {i} withheld"
                    for i, g in enumerate(f.sites.groups, 1)
                )
                + "."
            )
    if r := s.ridge:
        text += (
            f" Ridge (λ {r.penalty:g} selected on calibration) scored {r.score:.5g} on complete test rows. "
            f"MSE reduction vs original {r.gain:.5g} (approximate paired 95% interval "
            f"{r.gain - r.margin:.5g} to {r.gain + r.margin:.5g})."
        )
    if s.selection:
        text += " " + s.selection.description()
    text += f" Additional test rows with known outcomes and missing predictors · {s.missing.n}."
    if m := s.missing.scores:
        text += (
            f" On these rows alone, additive predictions with training medians scored {m.median:.5g}, "
            f"means {m.mean:.5g} and constant {m.constant:.5g}. Binary predictors use the mode. "
            f"MSE reduction for median vs mean {m.gain:.5g} (approximate paired 95% interval "
            f"{m.gain - m.margin:.5g} to {m.gain + m.margin:.5g})."
        )
        if mi := m.multiple:
            text += (
                f" Multiple imputation averaged {mi.draws} additive predictions per row and scored {mi.score:.5g}. "
                f"MSE reduction vs mean filling {mi.gain:.5g} (approximate paired 95% interval "
                f"{mi.gain - mi.margin:.5g} to {mi.gain + mi.margin:.5g}, conditional on these draws)."
            )
        elif s.ridge:
            text += " Multiple imputation withheld for insufficient matching training donors."
    if p := s.population:
        c, t = p.calibration, p.test
        w = c.high.n / f.external.n
        mix = (t.high.n / f.transport.test.n - w) * (t.high.mse - t.low.mse)
        within = w * (t.high.mse - c.high.mse) + (1 - w) * (t.low.mse - c.low.mse)
        text += (
            f" Original MSE change from calibration to test by {f.external.shifts[s.predictor].name} "
            f"split at {p.cut:.5g} · mix {mix:.5g}, within groups {within:.5g}."
        )
    return text + " Exploratory comparisons. No multiplicity adjustment or causal inference."


def original_reading(f):
    v = f.external
    metric = "Brier score" if f.odds else "RMSE"
    if sites := f.sites:
        if t := f.transport:

            def loss(x):
                return x if f.odds else x * x

            rows = []
            for i, g in enumerate(sites.groups, 1):
                label = f"Site {i} ({g.n}/{g.total})"
                if not g.stats:
                    rows.append(f"{label} withheld")
                    continue
                a = g.stats
                c = a.correction
                gain = loss(a.score) - loss(c.score)
                bias = (a.predicted - a.observed) ** 2 - (c.predicted - a.observed) ** 2
                rows.append(
                    f"{label} {a.score:.5g} to {c.score:.5g}, constant {a.constant:.5g}, "
                    f"MSE reduction {gain:.5g} (three-SE bounds {gain - 3 * c.se:.5g} to {gain + 3 * c.se:.5g}), "
                    f"from squared bias {bias:.5g} and residual variance {gain - bias:.5g}"
                )
            return (
                f"Test {metric} {t.test.score:.5g} to {t.score:.5g} using the frozen {t.correction.method} correction from {v.n} calibration rows. "
                f"Pooled MSE reduction {t.gain:.5g} (approximate paired 95% interval {t.gain - t.margin:.5g} to {t.gain + t.margin:.5g}). "
                + ". ".join(rows)
                + ". Positive reductions favor correction. Exploratory comparisons cannot establish causes or transfer to new sites."
            )
        scores = []
        for i, g in enumerate(sites.groups, 1):
            label = f"Site {i} ({g.n}/{g.total})"
            if a := g.stats:
                scores.append(
                    f"{label} {a.score:.5g} vs site baseline {a.constant:.5g}, bias {a.predicted - a.observed:.5g}, outside {a.outside}, MSE gap {a.gap:.5g} ± {a.margin:.5g}"
                )
            else:
                scores.append(f"{label} withheld")
        return (
            f"Frozen model · pooled {metric} {v.score:.5g}, training mean baseline {v.constant:.5g}. "
            + ". ".join(scores)
            + ". Gaps compare each site with all other eligible rows using three standard errors. "
            "Positive means higher error. Exploratory comparisons cannot establish causes or transfer to new sites."
        )
    if t := f.transport:
        c = t.correction
        result = (
            "Lower error"
            if t.gain > t.margin
            else "Higher error"
            if t.gain < -t.margin
            else "Inconclusive change"
        )
        return (
            f"Correction learned on {v.n} calibration rows (intercept {c.intercept:.5g}, slope {c.slope:.5g}). "
            f"Third-cohort {metric} on {t.test.n}/{t.test.total} complete rows · original {t.test.score:.5g}, recalibrated {t.score:.5g}. "
            f"{result}. Mean squared error reduction {t.gain:.5g} (approximate paired 95% interval {t.gain - t.margin:.5g} to {t.gain + t.margin:.5g}). "
            f"{t.test.outside} of {t.test.n} test rows outside training ranges. "
            "Validation is specific to these populations and cannot confirm an effect."
        )
    joint = f", joint {v.score:.5g}" if v.omitted else ""
    return (
        f"External {metric} on {v.n}/{v.total} complete rows · training mean {v.constant:.5g}, additive {v.additive:.5g}{joint}. "
        f"Mean observed {v.observed:.5g}, predicted {v.predicted:.5g}. "
        f"{v.outside} rows outside training ranges. Lower error is better. "
        "Models were frozen on the training cohort. Prediction alone cannot confirm an effect."
    )


def calculations(item):
    """Use retained figure data only. Do not infer observations from rounded summaries."""
    f = item.figure
    if f is None:
        return []
    if f.kind == "trajectory":
        return [" · ".join(f.select(i)) for i in range(11 * len(f.groups))]
    if f.kind == "mixed":
        return [" · ".join(f.select(i)) for i in range(len(f.arms) * len(f.times))]
    if f.kind == "coverage":
        rule = "Blanks only" if f.missing == "blank" else "Blanks, NA, N/A and NULL"
        return [rule + " treated as missing."] + [
            " · ".join(f.select(i)) for i in range(2 * len(f.series[0].steps))
        ]
    if f.kind == "bootstrap":
        return [" · ".join(f.select(i)) for i in range(3 if f.pairMissing else 2)]
    if f.kind == "regression":
        lines = [" · ".join(f.select(i)) for i in range(len(f.intervals))]
        if f.external:
            lines = [external_reading(f), "Training cohort estimates", *lines]
        if f.comparison and f.comparison.checks:
            scale = "log odds" if f.odds else "outcome units"
            lines.append(
                f"Exploratory one-term extensions in {scale}, pointwise 95% intervals. Holm adjustment includes withheld checks."
            )
            for check in f.comparison.checks:
                name = (
                    "Interaction with " + f.comparison.candidates[check.target - 1].name
                    if check.target
                    else "Quadratic term"
                )
                if hasattr(check, "reason"):
                    lines.append(f"{name} withheld ({check.reason}).")
                else:
                    t = check.test
                    lines.append(
                        f"{name} {t.estimate:.4g} ({t.lower:.4g} to {t.upper:.4g}), p {t.p:.4g}, Holm p {t.holm:.4g}."
                    )
            if isinstance(f.comparison.refinement, JointFit):
                for t in f.comparison.refinement.terms:
                    name = (
                        "Interaction with " + f.comparison.candidates[t.target - 1].name
                        if t.target
                        else "Quadratic term"
                    )
                    lines.append(
                        f"Joint fit · {name} {t.estimate:.4g} ({t.lower:.4g} to {t.upper:.4g}), Holm p {t.holm:.4g}."
                    )
            if f.comparison.refinement:
                lines.append(joint_reading(f).strip())
        return lines
    if f.kind == "scatter":
        pearson, spearman = verified_coefficients(f.pairs, (row.value for row in item.chart.rows))
        return [
            f"Recalculated from {len(f.pairs)} complete pairs · {f.x} vs {f.y} · Pearson r {pearson:.6g} · Spearman ρ {spearman:.6g} (average ranks for ties).",
            "Only complete pairs are stored. Missing counts come from the saved summary.",
        ]
    if f.kind == "survival":
        if f.competing:
            return [
                f"Aalen–Johansen cumulative incidence of {f.endpoint} at {f.initial:g} {f.unit} from {f.origin}. Competing event · {f.competing}.",
                *[curve.describe(f.initial) for curve in f.curves],
                "Pointwise intervals use a bounded normal approximation. The estimates stop at last follow-up.",
            ]
        rows = []
        for curve in f.curves:
            survival, median = 1.0, None
            for step in curve.steps:
                survival *= 1 - step.events / step.risk
                if not isclose(step.survival, survival, abs_tol=1e-9):
                    raise ValueError("Survival differs from the risk sets.")
                if median is None and survival <= 0.5 + 8 * float_info.epsilon:
                    median = step.time
            if median != curve.median:
                raise ValueError("Median differs from the risk sets.")
            estimate = "not reached" if median is None else f"{median:g} {f.unit}"
            rows.append(
                f"{curve.name} · {curve.events} events among {curve.n} participants · Kaplan–Meier median {estimate}."
            )
        return ["Recalculated from saved risk sets and event counts.", *rows]
    if f.kind == "association":
        if f.regional:
            return [
                f"{f.build} · Regional extract · {len(f.variants)} displayed of {f.tested} observed tests. Ranks apply only to this extract. No genome-wide inference.",
                " · ".join(f.select(f.initial)),
            ]
        return [
            f"{f.build} · {len(f.variants)} plotted variants from {f.tested} observed tests. Bonferroni cutoff {0.05 / f.total:.6g} across all {f.total} input rows. Association alone cannot establish causality.",
            " · ".join(f.select(f.initial)),
        ]
    if f.kind == "proteomics":
        return [
            f"Saved {len(f.proteins)} of {f.tested} tests across {len(f.qc)} samples. {f.total - f.tested} proteins were excluded. Raw intensities are unavailable for recomputation.",
            " · ".join(f.select(f.initial)),
        ]
    if f.kind == "volcano":
        selected = [
            g.effect for g in f.genes if g.adjusted <= f.alpha and abs(g.effect) >= f.minimum
        ]
        up, down = sum(x > 0 for x in selected), sum(x < 0 for x in selected)
        pathway_lines = []
        if f.pathways:
            data = f.pathways
            pathway_lines = [
                f"{data.library.source} · {data.background} of {data.tested} tested symbols and {data.hits} of {data.totalHits} hits matched exactly. Both directions pooled.",
                f"Upper-tail hypergeometric test against matched genes. BH adjustment over all {data.library.count} pathways. Leading overlaps by raw p. Gene correlation and shared membership limit interpretation. No inference of activation.",
                f"Library SHA-256 · {data.library.sha256}",
                *[
                    f"{r.name} · {r.overlap}/{r.size} matched members passed both cutoffs · p {r.p:.6g} · BH adjusted p {r.q:.6g}"
                    for r in data.rows
                ],
            ]
        if f.overview:
            up += sum(cell[3] for cell in f.overview.bins)
            down += sum(cell[2] for cell in f.overview.bins)
            return [
                f"{f.overview.tested} tests · {up} higher and {down} lower at {f.correction} adjusted p ≤ {f.alpha:g} and |log₂ fold change| ≥ {f.minimum:g}. These are display filters.",
                f"{len(f.genes)} exact points. Remaining tests are grouped into bins by position and direction. Counts include saved bin totals. Replay with the original input to verify individual estimates.",
                *pathway_lines,
            ]
        return [
            f"Recounted across {len(f.genes)} displayed genes · {up} higher and {down} lower at {f.correction} adjusted p ≤ {f.alpha:g} and |log₂ fold change| ≥ {f.minimum:g}. These are display filters.",
            *pathway_lines,
        ]
    if f.kind == "cohort":
        return [" · ".join(f.select(i)) for i in range(len(f.visits) + len(f.balance))]
    if f.kind == "forest":
        return [" · ".join(f.select(i)) for i in range(len(f.studies))]
    if f.kind == "anndata":
        return [" · ".join(f.select(i)) for i in range(len(f.rows))]
    if f.kind in {"followup", "grouped"}:
        return [" · ".join(f.select(i)) for i in range(len(f.groups))]
    raise ValueError


def compare_pathways(items, escape):
    """Align retained estimates only. Missing ranks are not null results."""
    figures = [
        (f"A{i}", item)
        for i, item in enumerate(items, 1)
        if isinstance(item.figure, Volcano) and item.figure.pathways
    ]
    if len(figures) < 2:
        return []
    lines = ["### Pathways across saved contrasts"]

    def design(item):
        f = item.figure
        return (
            f.pathways.library,
            f.baseline,
            f.contrast,
            f.alpha,
            f.minimum,
            f.correction,
            item.chart.synthetic,
            item.run.settings.plan.method
            if item.run and item.run.settings.kind == "expression"
            else None,
        )

    if any(design(item) != design(figures[0][1]) for _, item in figures[1:]):
        return lines + [
            "Comparison withheld. Match the pathway reference, contrast labels and direction, analysis method, correction, cutoffs and example status."
        ]
    if any(not item.run or item.run.settings.kind != "expression" for _, item in figures) or len(
        {item.run.input for _, item in figures}
    ) != len(figures):
        return lines + [
            "Comparison withheld. Include saved settings and distinct input files for every contrast."
        ]
    rows = [{r.name: r for r in item.figure.pathways.rows} for _, item in figures]
    lines += [
        "Descriptive comparison of saved leading overlaps. Each cell gives hits / mapped members and the within-analysis BH adjusted p-value. An omitted row has unknown significance. Confirm sample independence, gene backgrounds and study designs separately. For imported statistics, check the original modeling methods.",
        "| Human pathway | "
        + " | ".join(f"{name} · {item.run.input[:8]}" for name, item in figures)
        + " |",
        "| --- |" + " --- |" * len(figures),
    ]
    for key in dict.fromkeys(name for group in rows for name in group):
        cells = [
            f"{r.overlap}/{r.size} · {r.q:.4g}" if (r := group.get(key)) else "Outside saved rows"
            for group in rows
        ]
        lines.append("| " + escape(key) + " | " + " | ".join(cells) + " |")
    shared = set.intersection(
        *[{name for name, r in group.items() if r.q <= 0.05} for group in rows]
    )
    return [
        *lines[:2],
        "\n".join(lines[2:]),
        "Saved overlaps at BH ≤ 0.05 in every contrast · "
        + (", ".join(map(escape, sorted(shared))) or "None observed among retained rows")
        + ". Differences in significance do not test for between-study differences.",
    ]


def endpoint_reading(item):
    """Use saved estimates at the reviewed time. Never infer a joint effect."""
    f = item.figure
    if not f:
        return None
    if f.kind == "regression":
        term = f.intervals[0]
        null = 1 if f.odds else 0
        measure = "odds ratio" if f.odds else "coefficient"
        if term.lower <= null <= term.upper:
            direction = f"the interval includes {null}, leaving the direction uncertain"
        else:
            direction = f"the interval lies {'above' if term.lower > null else 'below'} {null}"
        reading = f"{f.outcome} · {f.exposure} {measure} {term.estimate:.4g}. For this model, {direction}."
        if f.pool:
            reading = (
                "After multiple imputation, "
                + reading
                + f" The complete-case estimate was {f.pool.terms[0].reference:.4g}."
            )
        if f.comparison and (checks := f.comparison.checks):
            tests = [c for c in checks if hasattr(c, "test")]
            hits = [c for c in tests if c.test.holm <= 0.05]
            stable = sum(
                bool(
                    c.deletion
                    and c.deletion.holm <= 0.05
                    and c.test.estimate * c.deletion.estimate > 0
                )
                for c in hits
            )
            reading += (
                f" Exploratory extensions flagged after Holm adjustment: {len(hits)} of {len(checks)} planned, {len(checks) - len(tests)} withheld. "
                f"{stable} retained direction and cleared correction after influence deletion. "
                "These checks cannot establish uniform effects or confirm a subgroup finding."
            )
            reading += joint_reading(f)
        if f.external:
            reading = external_reading(f) + " Training cohort · " + reading
        return reading
    if f.kind != "survival":
        return None
    label = "cumulative incidence" if f.competing else "event-free probability"
    horizon = f"{f.initial:g} {f.unit} from {f.origin}"
    points = [curve.point(f.initial) for curve in f.curves]
    prefix = f"{f.endpoint} · {label} at {horizon}."
    if not all(points):
        return prefix + " At least one cohort lacks follow-up to this time. No comparison shown."
    caution = ""
    if any(point[0].risk < 10 for point in points):
        caution = " Fewer than ten participants remain at risk in at least one cohort."
    if len(points) == 1:
        return prefix + f" Observed estimate {points[0][2]:.2%}." + caution
    names = [c.name for c in f.curves]
    reference = 0
    if item.run and item.run.settings.kind == "survival":
        p = item.run.settings.plan
        model = p.risks or p.comparison
        if model and model.reference in names:
            reference = names.index(model.reference)
    contrasts = []
    for i, name in enumerate(names):
        if i == reference:
            continue
        raw = 100 * (points[i][2] - points[reference][2])
        text = f"{name} minus {names[reference]} {raw:+.2f} percentage points observed"
        if f.adjusted:
            standardized = 100 * (f.adjusted.at(i, f.initial) - f.adjusted.at(reference, f.initial))
            text += f", {standardized:+.2f} after standardization"
            if (checks := f.adjusted.checks) and checks.reduced:
                j = bisect_right(f.adjusted.times, f.initial)
                reduced = (
                    100 * (checks.reduced[i][j - 1] - checks.reduced[reference][j - 1]) if j else 0
                )
                text += f", {reduced:+.2f} with cohort alone"
                if standardized * reduced < 0:
                    text += " (adjustment reverses the fitted contrast, check overlap and predictor specification)"
            if raw * standardized < 0:
                text += " (direction changes, review covariate balance and model assumptions)"
        contrasts.append(text)
    return (
        prefix
        + " "
        + ". ".join(contrasts)
        + ". Differences are descriptive point estimates."
        + caution
    )


def outcome_overview(items, escape):
    """Summarize selected outcomes without treating different effect scales as commensurate."""
    if len(items) < 2 or not any(
        item.run and item.run.settings.kind in {"survival", "regression"} for item in items
    ):
        return []

    def cell(value):
        return escape(" ".join(str(value).split()))

    rows = [
        "| Result | Outcome or measure | Method | Observations | Estimates |",
        "|---|---|---|---|---|",
    ]
    populations = set()
    sources = set()
    for i, item in enumerate(items, 1):
        f = item.figure
        method = item.chart.title
        outcome = item.chart.axis
        n = None
        estimates = ", ".join(f"{r.label} {r.value:.5g}" for r in item.chart.rows[:4])
        if len(item.chart.rows) > 4:
            estimates += " (first four)"
        if item.run:
            sources.add(item.run.input)
            s = item.run.settings
            if s.kind == "survival":
                outcome = f"{s.plan.endpoint} from {s.plan.origin} ({s.plan.unit})"
                if s.plan.competing:
                    outcome += f", competing event {s.plan.competing.name}"
                if s.time is not None:
                    outcome += f", at {s.time:g} {s.plan.unit} (%)"
        if f and f.kind == "survival":
            n = sum(c.n for c in f.curves)
            method = "Aalen–Johansen" if f.competing else "Kaplan–Meier"
            if f.adjusted:
                method += " · Fine–Gray"
            if item.run and item.run.settings.kind == "survival":
                spec = item.run.settings.plan.comparison
                if spec and spec.cox:
                    method += " · Cox requested"
            outcome = f"{f.endpoint}, {f.initial:g} {f.unit} from {f.origin}"
            if f.competing:
                outcome += f" (competing event {f.competing})"
            entries = []
            for curve in f.curves:
                point = curve.point(f.initial)
                if not point:
                    entries.append(f"{curve.name} beyond follow-up")
                    continue
                row, step, prob = point
                interval = (
                    f" (95% CI {step.lower:.4%}–{step.upper:.4%})"
                    if step and step.lower is not None
                    else ""
                )
                entry = f"{curve.name} {prob:.4%}{interval}, {row.risk} at risk"
                if f.adjusted:
                    entry += f", standardized {f.adjusted.at(len(entries), f.initial):.4%}"
                entries.append(entry)
            estimates = " · ".join(entries)
        elif f and f.kind == "regression":
            n = f.n
            outcome = f.outcome
            term = f.intervals[0]
            scale = "OR" if f.odds else "coefficient"
            estimates = f"{f.exposure} · {scale} {term.estimate:.5g} (95% CI {term.lower:.5g}–{term.upper:.5g})"
        if n is not None:
            populations.add(n)
        tag = f"A{i}" + (" (synthetic)" if item.chart.synthetic else "")
        rows.append(
            "| "
            + " | ".join(map(cell, [tag, outcome, method, n or "See summary", estimates]))
            + " |"
        )
    cautions = [
        "Review each endpoint on its own scale. Odds, hazards, cumulative probabilities and mean differences cannot be pooled. No multiplicity adjustment across outcomes was applied."
    ]
    if len(sources) > 1:
        cautions.append(
            "These analyses use different input files. Check participant overlap and eligibility before drawing joint conclusions."
        )
    elif len(sources) == 1 and all(item.run for item in items):
        cautions.append(
            "The input fingerprints match. Missing values and endpoint definitions can still change who contributes."
        )
    if len(populations) > 1:
        cautions.append("Observed sample sizes differ across analyses.")
    sections = ["## Outcomes at a glance", "\n".join(rows), " ".join(cautions)]
    readings = [
        f"- A{i} · {cell(note)}"
        for i, item in enumerate(items, 1)
        if (note := endpoint_reading(item))
    ]
    if readings:
        sections.extend(["### Interpreting the endpoints", "\n".join(readings)])
        if (
            len(
                {
                    (f.origin, f.initial, f.unit)
                    for item in items
                    if (f := item.figure) and f.kind == "survival"
                }
            )
            > 1
        ):
            sections.append(
                "Follow-up times, units or origins differ. Align them before comparing absolute probabilities across endpoints."
            )
    return sections


def section(raw, escape, comparisons, rounds):
    items = [Result.model_validate(r) for r in raw]
    if not 1 <= len(items) <= LIMIT or len({item.id for item in items}) != len(items):
        raise ValueError
    lines = [
        "## Analyses from this chat",
        "Researcher-selected browser results. Review populations, endpoints, units and timing before comparing with publications. These analyses do not establish independent corroboration.",
    ]
    lines.extend(outcome_overview(items, escape))
    for i, item in enumerate(items, 1):
        label = "Synthetic example" if item.chart.synthetic else "Saved analysis"
        lines.extend(
            [
                f"### A{i}",
                f"**{label} · {escape(item.chart.title)}** · {escape(item.created)}",
                *(
                    [f"Started from investigation round {rounds.index(str(item.round_id)) + 1}."]
                    if item.round_id
                    else []
                ),
                *([f"**Research goal** · {escape(item.goal)}"] if item.goal else []),
                "**Saved summary**",
                "\n".join(
                    "> " + escape(line) + "  " for line in item.text.splitlines() if line.strip()
                ).rstrip(),
            ]
        )
        if item.pathway:
            lines.extend(["**Pathway selected for literature comparison**", escape(item.pathway)])
        if item.storedFit:
            fit, plan = item.storedFit, item.storedPlan
            lines.append("**Stored investigation · exposure estimates and 95% intervals**")
            lines.extend(
                escape(f"{t.label} · {t.value:.6g} ({t.low:.6g} to {t.high:.6g})")
                for t in fit.terms
            )
            lines.append(f"Input SHA-256 · {plan.sha256}")
            if plan.other:
                lines.append(f"Second input SHA-256 · {plan.other.sha256}")
            for i, spec in enumerate(plan.additional, 3):
                lines.append(f"Input {i} SHA-256 · {spec.sha256}")
        elif item.figure:
            lines.append("**From the saved figure**")
            lines.extend(escape(line) for line in calculations(item))
        else:
            lines.append("Summary only. No full figure data included.")
        if item.compare:
            if item.compare not in comparisons:
                raise ValueError("The selected finding is no longer supported.")
            key, title = comparisons[item.compare]
            lines.extend(
                [
                    "**Published finding selected for comparison**",
                    title + f" · [Passages](#{key.lower()})",
                    "The link records a researcher's selection. It does not establish agreement or comparable study designs.",
                ]
            )
        lines.append(f"Chat result · {item.id}")
        if item.run:
            lines.extend(
                [
                    f"Saved settings · {item.run.settings.kind} · {item.run.version}",
                    f"Input SHA-256 · {item.run.input}",
                    f"Calculation SHA-256 · {item.run.output}",
                ]
            )
        elif not item.storedFit:
            lines.append("Original calculation settings unavailable.")
    lines.extend(compare_pathways(items, escape))
    lines.append(
        "Report replay uses the saved results. Recheck the original input separately in chat. The report does not contain the original table."
    )
    return lines


def statistical_draft(raw, escape, evidence=None):
    """Keep private results separate from checked claims for their exact investigation."""
    lines = []
    for index, row in enumerate(raw, 1):
        item = Result.model_validate(row)
        f = item.figure
        if not item.storedFit and (
            not f or item.chart.synthetic or f.kind not in ("regression", "survival")
        ):
            continue
        linked = (evidence or {}).get(str(item.id))
        if evidence is not None and not linked:
            continue
        focus = linked["index"] if linked else None
        if item.storedFit:
            plan, fit = item.storedPlan, item.storedFit
            if linked and (
                focus != 0 or linked.get("stored") != stored_evidence.fingerprint(plan, fit)
            ):
                raise ValueError
            desc = stored_evidence.describe(plan, fit)
            methods = [f"{desc['analysis']} of {plan.field} with exposure {plan.predictors[0]}."]
            if plan.predictors[1:]:
                methods.append("Adjusted for " + ", ".join(plan.predictors[1:]) + ".")
            if plan.event:
                methods.append(
                    f"Event indicator {plan.event}. Check that the public endpoint matches this event."
                )
            if plan.participant:
                methods.append(f"Clustered by {plan.participant}.")
            if plan.site:
                methods.append(
                    f"We refit the same model within and excluding each {plan.site} group. Heterogeneity uses only estimable independent site fits with inverse-variance weights"
                    + (" on the log scale." if plan.family in ("logistic", "cox") else ".")
                )
            for code in fit.investigation.coding:
                methods.append(
                    f"{code.field} compares {code.comparison} with reference {code.reference}."
                )
            results = [desc["detail"]]
            limits = "The association is exploratory. Check exposure units, reference coding, outcome timing and selection into the complete sample."
        elif f.kind == "survival":
            if focus is not None:
                times = sorted({0.0, f.initial, *(s.time for c in f.curves for s in c.steps)})
                if type(focus) is not int or not 0 <= focus < len(times):
                    raise ValueError("Invalid selected follow-up time.")
                f = f.model_copy(update={"initial": times[focus]})
                item = item.model_copy(update={"figure": f})
            when = f"{f.initial:g} {f.unit} from {f.origin}"
            methods = [
                f"We analyzed time to {f.endpoint} in {sum(c.n for c in f.curves)} participants using right-censored first-event data."
            ]
            if f.competing:
                methods.append(
                    f"We estimated cumulative incidence with the Aalen–Johansen estimator, treating {f.competing} as a competing event."
                )
            else:
                methods.append("We estimated event-free survival with Kaplan–Meier curves.")
            if f.adjusted:
                methods.append(
                    "We fit a Fine–Gray model using pooled censoring weights and Breslow ties. We averaged predictions over the pooled baseline profiles for each cohort."
                )
                if b := f.adjusted.checks:
                    if b.predictors:
                        methods.append(
                            "Baseline predictors included " + ", ".join(b.predictors) + "."
                        )
                    if b.attempted:
                        methods.append(
                            f"We resampled participants within cohorts, refit the model and standardized over the resampled profiles. Of {b.attempted} draws, {b.valid} were usable (seed {b.seed})."
                        )
                    if b.through is not None:
                        methods.append(
                            f"The 95th percentile of the maximum absolute deviation across cohorts and target event times defined an approximate simultaneous band from {f.adjusted.times[0]:g} through {b.through:g} {f.unit}."
                        )
                    else:
                        methods.append(f"No bootstrap band is available. {b.reason}")
                    if b.sensitivityError:
                        methods.append(b.sensitivityError)
                    if b.reduced:
                        methods.append(
                            "We repeated the fit with cohort alone to examine sensitivity to baseline adjustment."
                        )
            results = [f"At {when}, the cohort estimates were as follows."]
            for i, c in enumerate(f.curves):
                point = c.point(f.initial)
                if not point:
                    results.append(f"{c.name} lacked follow-up at this time.")
                    continue
                risk, step, value = point
                interval = (
                    f" (95% CI {step.lower:.2%} to {step.upper:.2%})"
                    if step and step.lower is not None
                    else ""
                )
                detail = f"{c.name} · {value:.2%}{interval}, {risk.risk} at risk"
                if a := f.adjusted:
                    detail += f", standardized {a.at(i, f.initial):.2%}" + a.uncertainty(
                        i, f.initial
                    )
                results.append(detail + ".")
            results.append(endpoint_reading(item))
            limits = (
                "Check entry criteria, censoring, time origin and follow-up before comparing probabilities. Curve bands do not test between-cohort differences. A shift under adjustment cannot establish confounding."
                if f.adjusted
                else "Check the endpoint definition, censoring and follow-up before comparing study estimates."
            )
        else:
            k = focus if focus is not None else 0
            if type(k) is not int or not 0 <= k < len(f.intervals):
                raise ValueError("Invalid selected model estimate.")
            label, detail = f.select(k)
            methods = [
                f"We examined {f.outcome} in {f.sample_size(k)} complete observations using "
                + ("logistic regression." if f.odds else "ordinary least squares regression.")
            ]
            if f.pool:
                methods = [pooled_methods(f)]
            results = [f"{label} · {detail}."]
            if k == 0:
                results.append(endpoint_reading(item))
            limits = "Check predictor units, reference categories, adjustment and complete-case selection. Associations do not establish causality."
        lines.extend(
            [
                f"## Manuscript draft · A{index}",
                "### Methods",
                escape(" ".join(methods)),
                "### Results",
                escape(" ".join(results)),
                "### Discussion",
            ]
        )
        if linked:
            if item.storedFit:
                lines.append("**Numerical comparison with PubMed**")
                lines.append(
                    escape(
                        "Public concepts · "
                        + " and ".join(linked["round"]["plan"]["steps"][0]["terms"])
                    )
                )
                lines.extend(
                    linked.get("leads")
                    or [
                        "No unambiguous same-measure passage with both search concepts and a 95% interval was identified."
                    ]
                )
                if linked["leads"]:
                    lines.append(linked["interpretation"])
                    lines.append(stored_evidence.LIMITS)
                if linked.get("scope"):
                    lines.append(escape(linked["scope"]))
                    if linked["checks"]:
                        lines.append("**Study design and measurement checks**")
                        lines.append(
                            "These reading prompts use title and abstract wording. Verify each comparison in the cited source."
                        )
                        lines.extend(linked["checks"])
                lines.append("**Citation-checked literature**")
            if linked["claims"]:
                lines.extend(dict.fromkeys(linked["claims"]))
                lines.append(
                    "These findings passed the citation checks for the linked investigation. Differences in design or measurement can prevent direct comparison. Independent replication remains unestablished."
                )
            else:
                lines.append(
                    "No publication finding passed the citation checks for this estimate. A literature comparison remains unresolved."
                )
        lines.append(limits)
    return lines


def standalone(raw, escape, *, draft=True):
    """Build a data-only report without inventing a literature investigation."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= LIMIT:
        raise ValueError
    items = [Result.model_validate(row) for row in raw]
    if any(item.compare or item.round_id or item.goal for item in items):
        raise ValueError
    figures = sum(item.figure is not None or item.storedFit is not None for item in items)
    examples = sum(item.chart.synthetic for item in items)
    lines = [
        "# " + (escape(items[0].chart.title) if len(items) == 1 else "Research analysis report"),
        "## Scope and methods",
        "This report uses saved chat results. No literature search or model call was made. "
        "The analyses are presented separately. They may involve different populations or overlapping samples.",
    ]
    if examples:
        lines.append(
            f"**Synthetic examples included · {examples}**. Keep these separate from observed data."
        )
    methods = {
        "forest": "Study estimates and intervals are displayed separately. Check the reported effect scale and reference group.",
        "cohort": "Descriptive summaries use the recorded denominators. Check missingness and visit definitions before comparing groups.",
        "coverage": "Coverage is descriptive. Scatter plots count complete pairs. Other steps count observed primary measurements. Files can overlap. Missing counts do not explain why values are absent.",
        "bootstrap": "The saved estimate uses complete observations or pairs. The percentile interval uses 2,000 resamples. The aggregate figure cannot reproduce the resampling distribution. Check independence and missingness.",
        "grouped": "Boxes show the middle 50% of observed values. Whiskers span the minimum to maximum. Check the saved summary for any separate test of means.",
        "followup": "Baseline measurements are grouped by whether follow-up was recorded. This cannot identify the cause of missingness.",
        "anndata": "The report uses saved aggregate values. Check the aggregation unit before treating groups as independent observations.",
        "regression": "Ordinary least squares with a continuous outcome. Each interval concerns the same primary predictor. Review complete-case counts, adjustment choices and influence before interpreting these associations.",
        "scatter": "Pearson correlation and Spearman rank correlation on complete pairs. Associations are unadjusted.",
        "proteomics": "Two-sided Welch tests compare observed normalized log₂ intensities in B versus A. "
        "Benjamini–Hochberg adjustment covers all tested proteins. Missing values were not imputed.",
        "association": "Manhattan and Q–Q plots use reported p-values and original ranks. "
        "The Q–Q reference uses (rank − 0.5) divided by the number of observed tests.",
        "survival": "Kaplan–Meier estimation from saved event counts and risk sets. "
        "Median survival uses the first time estimated survival reaches 50% or less.",
        "volcano": "The volcano plot uses saved effects and adjusted p-values. "
        "The display thresholds do not define the original test family.",
    }
    for i, item in enumerate(items, 1):
        title = item.chart.title
        if item.figure and item.figure.kind == "scatter":
            title = f"{item.figure.x} vs {item.figure.y}"
        line = f"**A{i} · {escape(title)}**"
        if item.figure and item.figure.kind == "survival" and item.figure.competing:
            line += " · Aalen–Johansen cumulative incidence with one competing event and right censoring."
        elif item.figure and item.figure.kind == "regression" and item.figure.pool:
            line += (
                " · "
                + pooled_methods(item.figure)
                + " Check missing-at-random and conditional model assumptions."
            )
        elif item.figure and item.figure.kind == "regression" and item.figure.odds:
            line += (
                f" · Binary logistic regression with {item.figure.odds.events} events in "
                f"{item.figure.n} complete observations. Odds ratios with 95% Wald intervals. "
                "Check event coding, adjustment and sparse categories."
            )
        elif item.figure and item.figure.kind in methods:
            line += " · " + methods[item.figure.kind]
        elif item.storedFit:
            line += (
                " · " + stored_evidence.METHOD[item.storedPlan.family][0] + " with 95% intervals."
            )
        elif item.figure is None:
            line += " · Summary only. Check the original analysis for method details."
        lines.append(line)
    if draft:
        lines.extend(statistical_draft(raw, escape))
    lines.extend(section(raw, escape, {}, []))
    return (
        "\n\n".join(lines) + "\n",
        {
            "analyses": len(items),
            "figures": figures,
            "examples": examples,
            "settings": sum(item.run is not None or item.storedPlan is not None for item in items),
        },
        [],
    )
