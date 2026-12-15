"""Validated, inert chart data. Only the explicitly selected estimate enters chat."""

from bisect import bisect_left
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

Number = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-1e100, le=1e100)]
Probability = Annotated[Number, Field(ge=0, le=1)]
Label = Annotated[str, Field(min_length=1, max_length=180, pattern=r"\S")]
Count = Annotated[int, Field(strict=True, ge=0, le=10000)]


class Data(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Gene(Data):
    name: Label
    effect: Number
    p: Probability
    adjusted: Probability


class Volcano(Data):
    kind: Literal["volcano"]
    contrast: Label
    baseline: Label
    correction: Literal["BH", "Bonferroni"]
    alpha: Annotated[Probability, Field(gt=0)]
    minimum: Annotated[Number, Field(ge=0)]
    genes: list[Gene] = Field(min_length=1, max_length=2000)
    initial: Count

    @model_validator(mode="after")
    def validate_genes(self):
        if (
            self.initial >= len(self.genes)
            or len(set(g.name for g in self.genes)) != len(self.genes)
            or any(
                g.adjusted > h.adjusted for g, h in zip(self.genes, self.genes[1:], strict=False)
            )
        ):
            raise ValueError("Invalid gene selection or order.")
        return self

    def select(self, index):
        g = self.genes[index]
        return (
            g.name,
            f"{self.contrast} vs {self.baseline} · log2 fold change {g.effect}, raw p {g.p}, {self.correction} adjusted p {g.adjusted}",
        )


class Study(Data):
    study: Label
    size: int | None = Field(strict=True, gt=0, le=2**53 - 1)
    values: tuple[Number, Number, Number]


class Forest(Data):
    kind: Literal["forest"]
    outcome: Label
    comparison: Label
    measure: Literal["RR", "OR", "HR", "MD", "SMD"]
    units: str = Field(max_length=80)
    level: Literal["90", "95", "99"]
    total: int = Field(strict=True, le=100, gt=0)
    studies: list[Study] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_intervals(self):
        if len(self.studies) > self.total:
            raise ValueError
        for study in self.studies:
            point, lo, hi = study.values
            if (
                not lo <= point <= hi
                or lo == hi
                or (self.measure in {"RR", "OR", "HR"} and lo <= 0)
            ):
                raise ValueError("Invalid study interval.")
        return self

    def select(self, index):
        study = self.studies[index]
        point, lo, hi = study.values
        n = f", n={study.size}" if study.size else ""
        units = f" {self.units}" if self.units else ""
        return study.study, f"{self.measure} {point}{units}, {self.level}% CI {lo} to {hi}{n}"


class Step(Data):
    time: Annotated[Number, Field(ge=0)]
    risk: Count
    events: Count
    censored: Count
    survival: Probability
    lower: Probability | None
    upper: Probability | None


class Curve(Data):
    name: Label
    n: Count
    events: Count
    median: Number | None
    steps: list[Step] = Field(min_length=1, max_length=1200)

    @model_validator(mode="after")
    def validate_steps(self):
        risk, time, survival = self.n, -1, 1
        for step in self.steps:
            if (
                step.time <= time
                or step.risk != risk
                or not 0 < step.events + step.censored <= risk
                or step.survival > survival
            ):
                raise ValueError("Invalid risk set.")
            if (step.lower is None) != (step.upper is None) or (
                step.lower is not None and not step.lower <= step.upper
            ):
                raise ValueError("Invalid survival interval.")
            time, survival = step.time, step.survival
            risk -= step.events + step.censored
        if risk or sum(step.events for step in self.steps) != self.events:
            raise ValueError("Invalid event totals.")
        return self

    def describe(self, time):
        i = bisect_left(self.steps, time, key=lambda step: step.time)
        if i == len(self.steps):
            return f"{self.name} beyond follow-up"
        row = self.steps[i]
        exact = row.time == time
        step = row if exact else self.steps[i - 1] if i else None
        prob = step.survival if step else 1
        interval = (
            f"{step.lower} to {step.upper}" if step and step.lower is not None else "unavailable"
        )
        return f"{self.name} at risk {row.risk}, events {row.events if exact else 0}, censored {row.censored if exact else 0}, survival {prob} (95% CI {interval})"


class Survival(Data):
    kind: Literal["survival"]
    endpoint: Label
    origin: Label
    unit: Literal["hours", "days", "weeks", "months", "years"]
    initial: Annotated[Number, Field(ge=0)]
    curves: list[Curve] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def validate_followup(self):
        end = max(c.steps[-1].time for c in self.curves)
        if end <= 0 or self.initial > end or sum(len(c.steps) for c in self.curves) > 1200:
            raise ValueError("Invalid follow-up.")
        return self

    def select(self, index):
        times = {s.time for c in self.curves for s in c.steps}
        time = sorted(times | {0.0, self.initial})[index]
        return f"{int(time) if time.is_integer() else time} {self.unit}", " · ".join(
            c.describe(time) for c in self.curves
        )


class BoxStats(Data):
    min: Number
    q1: Number
    median: Number
    q3: Number
    max: Number


class FollowupGroup(Data):
    count: Count
    observed: Count
    statistics: BoxStats | None


class FollowupFigure(Data):
    kind: Literal["followup"]
    baseline: Label
    followup: Label
    missingRule: Literal["blank", "common"]
    groups: list[FollowupGroup] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def validate_groups(self):
        if sum(g.count for g in self.groups) > 10000 or not any(g.observed for g in self.groups):
            raise ValueError("Invalid follow-up totals.")
        for group in self.groups:
            stats = group.statistics
            if (
                not group.count
                or group.observed > group.count
                or bool(group.observed) != (stats is not None)
            ):
                raise ValueError("Inconsistent baseline counts.")
            if stats and not stats.min <= stats.q1 <= stats.median <= stats.q3 <= stats.max:
                raise ValueError("Invalid box plot statistics.")
        return self

    def select(self, index):
        group = self.groups[index]
        stats = group.statistics
        label = ("Follow-up recorded", "Follow-up missing")[index]
        detail = f"{self.baseline} · {group.observed} of {group.count} baseline values available"
        if stats:
            detail += f" · median {stats.median} · Q1–Q3 {stats.q1} to {stats.q3} · range {stats.min} to {stats.max}"
        else:
            detail += " · no baseline estimate"
        return label, detail


class Scatter(Data):
    kind: Literal["scatter"]
    x: Label
    y: Label
    pairs: list[tuple[Number, Number]] = Field(min_length=2, max_length=3000)

    def select(self, index):
        x, y = self.pairs[index]
        return f"Point {index + 1}", f"{self.x} = {x}, {self.y} = {y}"


AggregateCount = Annotated[int, Field(strict=True, ge=0, le=100_000)]


class GroupEstimate(Data):
    label: Label
    used: AggregateCount
    total: AggregateCount
    quartiles: tuple[Number, Number, Number] | None


class AnnDataFigure(Data):
    """Keep only the displayed aggregates, excluding row identifiers and runner metadata."""

    kind: Literal["anndata"]
    metric: Literal["Donors", "Observations", "Donor medians", "Paired change"]
    axis: Label
    visits: Label | None
    rows: list[GroupEstimate] = Field(min_length=1, max_length=81)

    @model_validator(mode="after")
    def validate_groups(self):
        paired = self.metric == "Paired change"
        distribution = paired or self.metric == "Donor medians"
        if paired != bool(self.visits) or (paired and len(self.rows) > 8):
            raise ValueError("Invalid paired visit contrast.")
        if len({r.label for r in self.rows}) != len(self.rows):
            raise ValueError("Duplicate group label.")
        for row in self.rows:
            if row.used > row.total or (self.metric == "Observations" and row.used != row.total):
                raise ValueError("Inconsistent counts.")
            if (distribution and row.used >= 2) != (row.quartiles is not None):
                raise ValueError("Quartiles require at least two contributing donors.")
            if row.quartiles:
                q1, median, q3 = row.quartiles
                if not q1 <= median <= q3:
                    raise ValueError("Invalid quartiles.")
        return self

    def select(self, index):
        r = self.rows[index]
        if self.metric == "Observations":
            detail = f"{r.used} observations"
        elif self.metric == "Donors":
            detail = f"{r.used} distinct donor IDs across {r.total} observations"
        else:
            unit = "paired donors" if self.visits else "donors"
            detail = f"{self.metric} · {self.axis}"
            if self.visits:
                detail += f" · {self.visits}"
            detail += f" · {r.used} of {r.total} {unit} used"
            if r.quartiles:
                q1, median, q3 = r.quartiles
                detail += f" · median {median}, Q1 {q1}, Q3 {q3}"
            else:
                detail += " · estimate withheld" if r.used else " · no usable donors"
        return r.label, detail


Figure = Annotated[
    Volcano | Forest | Survival | Scatter | AnnDataFigure | FollowupFigure,
    Field(discriminator="kind"),
]


FIGURE = TypeAdapter(Figure)


def question_attachment(saved, index):
    """Project a stored snapshot into model context, never copying full plotting arrays."""
    result = {k: saved[k] for k in ("name", "text", "chart")}
    if index is not None:
        if index < 0:
            raise ValueError
        if "figure" in saved:
            figure = FIGURE.validate_python(saved["figure"])
            label, detail = figure.select(index)
        else:
            row = saved["chart"]["rows"][index]
            label, detail = row["label"], f"{saved['chart']['axis']} = {row['value']}"
        result["selection"] = {"index": index, "label": label, "detail": detail}
    return result
