"""Opt-in local results for an investigation. Never part of public search or inference."""

import re
from math import fsum, isclose, sqrt
from statistics import mean
from sys import float_info
from uuid import UUID

from django.http import Http404
from pydantic import BaseModel, ConfigDict, Field

from .access import ChartSummary
from .analysis_records import AnalysisRecord
from .chat_figures import Figure

SCHEMA = "solvio.investigation.v2"
LIMIT = 4


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    created: str
    text: str = Field(min_length=1, max_length=4000)
    goal: str | None = Field(default=None, min_length=1, max_length=2000)
    chart: ChartSummary
    figure: Figure | None = None
    run: AnalysisRecord | None = None
    round_id: UUID | None = None
    compare: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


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
        if not saved.get("chart") or (include_figure and not saved.get("figure")):
            raise Http404
        item = Result(
            id=pk,
            created=turn.created.isoformat(),
            text=saved["text"],
            chart=saved["chart"],
            **({"run": saved["run"]} if saved.get("run") else {}),
            **({"figure": saved["figure"]} if include_figure else {}),
            **({"compare": comparison} if comparison else {}),
        )
        if turn.plan.get("evidencePlan") and any(
            r.get("analysisOrigin", {}).get("turn") == str(pk) for r in rounds
        ):
            item.goal = turn.question
        origin = turn.plan.get("investigationRef")
        if origin and any(r["id"] == origin for r in rounds):
            item.round_id = UUID(origin)
        results.append(item.model_dump(mode="json", exclude_unset=True))
    return results


def ranks(values):
    """One-based average ranks for ties."""
    order = sorted(range(len(values)), key=values.__getitem__)
    result = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and values[order[start]] == values[order[end]]:
            end += 1
        for i in order[start:end]:
            result[i] = (start + end + 1) / 2
        start = end
    return result


def correlation(x, y):
    def normalized(values):
        span = max(values) - min(values)
        if not span:
            raise ValueError("Constant axis")
        scaled = [(v - values[0]) / span for v in values]
        center = mean(scaled)
        norm = sqrt(fsum((v - center) ** 2 for v in scaled))
        return [(v - center) / norm for v in scaled]

    dot = fsum(a * b for a, b in zip(normalized(x), normalized(y), strict=True))
    return max(-1.0, min(1.0, dot))


def calculations(item):
    """Use retained figure data only. Do not infer observations from rounded summaries."""
    f = item.figure
    if f is None:
        return []
    if f.kind == "scatter":
        x, y = zip(*f.pairs, strict=True)
        pearson, spearman = correlation(x, y), correlation(ranks(x), ranks(y))
        values = [row.value for row in item.chart.rows]
        if len(values) != 2 or not all(
            isclose(a, b, abs_tol=1e-9, rel_tol=1e-9)
            for a, b in zip(values, (pearson, spearman), strict=True)
        ):
            raise ValueError("Correlations disagree with the saved summary.")
        return [
            f"Recalculated from {len(x)} complete pairs · {f.x} vs {f.y} · Pearson r {pearson:.6g} · Spearman ρ {spearman:.6g} (average ranks for ties).",
            "Only complete pairs are stored. Missing counts come from the saved summary.",
        ]
    if f.kind == "survival":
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
        return [
            f"Recounted across {len(f.genes)} displayed genes · {up} higher and {down} lower at {f.correction} adjusted p ≤ {f.alpha:g} and |log₂ fold change| ≥ {f.minimum:g}. These are display filters."
        ]
    if f.kind == "cohort":
        return [" · ".join(f.select(i)) for i in range(len(f.visits) + len(f.balance))]
    if f.kind == "forest":
        return [" · ".join(f.select(i)) for i in range(len(f.studies))]
    if f.kind == "anndata":
        return [" · ".join(f.select(i)) for i in range(len(f.rows))]
    if f.kind == "followup":
        return [" · ".join(f.select(i)) for i in range(len(f.groups))]
    raise ValueError


def section(raw, escape, comparisons, rounds):
    items = [Result.model_validate(r) for r in raw]
    if not 1 <= len(items) <= LIMIT or len({item.id for item in items}) != len(items):
        raise ValueError
    lines = [
        "## Analyses from this chat",
        "Researcher-selected browser results. Review populations, endpoints, units and timing before comparing with publications. These analyses do not establish independent corroboration.",
    ]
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
        if item.figure:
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
        else:
            lines.append("Original calculation settings unavailable.")
    lines.append(
        "Report replay uses the saved results. Recheck the original input separately in chat. The report does not contain the original table."
    )
    return lines
