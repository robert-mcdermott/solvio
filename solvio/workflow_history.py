"""Bounded, aggregate-only project records for browser table workflows."""

from typing import Annotated, ClassVar, Literal

from pydantic import Field, TypeAdapter, field_serializer, model_validator

from .analysis_records import (
    ColumnId,
    Digest,
    ExpressionPlan,
    Filters,
    Settings,
    SurvivalPlan,
    WorkflowPlan,
)

Name = Annotated[str, Field(min_length=1, max_length=120)]
Count = Annotated[int, Field(ge=0, le=10000)]
Coefficient = Annotated[float, Field(ge=-1, le=1)]


class Summary(Settings):
    operation: Literal["summary"]
    n: Count
    mean: float
    median: float


class Scatter(Settings):
    operation: Literal["scatter"]
    n: Count
    pearson: Coefficient | None
    spearman: Coefficient | None


class Category(Settings):
    label: Name | None
    n: Count
    mean: float | None


class Categories(Settings):
    operation: Literal["groups", "counts"]
    n: Count
    categories: list[Category] = Field(min_length=1, max_length=30)


class FollowupGroup(Category):
    total: int = Field(ge=1, le=10000)


class Followup(Settings):
    operation: Literal["followup"]
    n: Count
    categories: list[FollowupGroup] = Field(min_length=2, max_length=2)


Estimate = Annotated[Summary | Scatter | Categories | Followup, Field(discriminator="operation")]


class Snapshot(Settings):
    operation: ClassVar[str] = "workflow"
    schemaVersion: Literal["solvio.table-workflow.v1"]
    plan: WorkflowPlan
    labels: dict[ColumnId, Name] = Field(min_length=1, max_length=8)
    rows: int = Field(ge=1, le=10000)
    synthetic: bool
    input: Digest
    output: Digest
    estimates: list[Estimate] = Field(min_length=2, max_length=4)

    @model_validator(mode="after")
    def check(self):
        used = {c for step in self.plan.steps for c in (step.x, step.y) if c}
        if used != self.labels.keys() or len(set(self.labels.values())) != len(used):
            raise ValueError("Include only the fields used in the plan.")
        for step, result in zip(self.plan.steps, self.estimates, strict=True):
            if step.operation != result.operation or result.n > self.rows:
                raise ValueError("Unexpected estimate or denominator.")
            if step.operation != "scatter" and (step.yUnit or not result.n):
                raise ValueError("Check units and observed counts.")
            if isinstance(result, Scatter):
                if (result.pearson is None) != (result.spearman is None) or (
                    result.n < 2 and result.pearson is not None
                ):
                    raise ValueError("Invalid correlation pair.")
            elif isinstance(result, Followup):
                groups = result.categories
                if (
                    [g.label for g in groups] != ["Follow-up recorded", "Follow-up missing"]
                    or sum(g.total for g in groups) != self.rows
                    or sum(g.n for g in groups) != result.n
                    or any(g.n > g.total or (g.mean is not None) != bool(g.n) for g in groups)
                ):
                    raise ValueError("Check baseline and follow-up counts.")
            elif isinstance(result, Categories):
                counts = result.operation == "counts"
                cats = result.categories
                if (
                    len(set(c.label for c in cats)) != len(cats)
                    or sum(c.n for c in cats) != result.n
                ):
                    raise ValueError("Check category totals.")
                if counts and (
                    step.unit or any(not c.label or not c.n or c.mean is not None for c in cats)
                ):
                    raise ValueError("Counts require observed categories.")
                if not counts and (
                    not 2 <= sum(c.label is not None for c in cats) <= 12
                    or sum(max(1, c.n) for c in cats) > self.rows
                    or any((c.mean is not None) != bool(c.n) for c in cats)
                ):
                    raise ValueError("Group estimates require observations.")
        return self

    def compatible(self, previous):
        """Require one consistent, one-to-one rename across every step in the series."""
        mapping = {}
        if len(self.plan.steps) != len(previous.plan.steps):
            return False
        for a, b in zip(previous.plan.steps, self.plan.steps, strict=True):
            if (a.operation, a.unit, a.yUnit, a.missing) != (
                b.operation,
                b.unit,
                b.yUnit,
                b.missing,
            ):
                return False
            for old, new in ((a.x, b.x), (a.y, b.y)):
                if old and mapping.setdefault(old, new) != new:
                    return False
        if len(set(mapping.values())) != len(mapping):
            return False
        if self.input == previous.input:
            return (
                self.labels == previous.labels
                and self.rows == previous.rows
                and self.synthetic == previous.synthetic
                and all(k == v for k, v in mapping.items())
                and self.output == previous.output
                and self.estimates == previous.estimates
            )
        return True


class SkillSnapshot(Settings):
    input: Digest
    output: Digest
    synthetic: bool
    labels: dict[ColumnId, Name] = Field(min_length=1, max_length=10)

    def check_fields(self, fields):
        if (
            -1 in fields
            or len(set(fields)) != len(fields)
            or set(self.labels) != {f"c{i + 1}" for i in fields}
            or len(set(self.labels.values())) != len(fields)
        ):
            raise ValueError("Only include distinct required fields.")


GeneCount = Annotated[int, Field(ge=0, le=50000)]


class ExpressionSnapshot(SkillSnapshot):
    operation: ClassVar[str] = "expression"
    schemaVersion: Literal["solvio.expression-workflow.v1"]
    plan: ExpressionPlan
    filters: Filters
    rows: int = Field(ge=1, le=50000)
    tested: GeneCount
    skipped: GeneCount
    higher: GeneCount
    lower: GeneCount

    @model_validator(mode="after")
    def check(self):
        p = self.plan
        if (
            not self.tested
            or self.tested + self.skipped != self.rows
            or self.higher + self.lower > self.tested
        ):
            raise ValueError("Check the gene counts.")
        if (
            not p.baseline.strip()
            or not p.contrast.strip()
            or p.baseline.strip().lower() == p.contrast.strip().lower()
            or max(len(p.baseline), len(p.contrast)) > 32
        ):
            raise ValueError("Check contrast labels.")
        if p.method == "import":
            self.check_fields([p.gene, p.effect, p.p])
            if p.reference or p.comparison:
                raise ValueError("Imported results cannot include sample assignments.")
        else:
            # Matrix sample headers may identify individuals. Only column positions persist.
            self.check_fields([p.gene])
            columns = [p.gene, *p.reference, *p.comparison]
            if (
                p.effect != -1
                or p.p != -1
                or min(len(p.reference), len(p.comparison)) < 3
                or len(set(columns)) != len(columns)
            ):
                raise ValueError("Check matrix assignments.")
        return self

    def compatible(self, previous):
        if self.input == previous.input:
            return self == previous
        a, b = self.plan, previous.plan
        return self.filters == previous.filters and (
            a.method,
            a.correction,
            a.baseline,
            a.contrast,
        ) == (b.method, b.correction, b.baseline, b.contrast)


class Cohort(Settings):
    name: str = Field(min_length=1, max_length=24)
    n: int = Field(ge=1, le=10000)
    events: Count
    median: Annotated[float, Field(ge=0)] | None


Probability = Annotated[float, Field(ge=0, le=1)]


class HazardRatio(Settings):
    hr: float = Field(gt=0)
    lower: float = Field(gt=0)
    upper: float = Field(gt=0)

    @model_validator(mode="after")
    def check(self):
        if not self.lower <= self.hr <= self.upper or self.lower == self.upper:
            raise ValueError("Invalid hazard ratio interval.")
        return self


class SurvivalSnapshot(SkillSnapshot):
    operation: ClassVar[str] = "survival"
    schemaVersion: Literal["solvio.survival-workflow.v1"]
    plan: SurvivalPlan
    rows: int = Field(ge=1, le=10000)
    cohorts: list[Cohort] = Field(min_length=1, max_length=4)
    logRankP: Probability | None
    coxP: Probability | None
    ratios: list[HazardRatio] = Field(max_length=6)

    @field_serializer("plan")
    def serialize_plan(self, plan: SurvivalPlan):
        # Keep absent optional fields out of v1 workflow fingerprints.
        return plan.model_dump(exclude_unset=True)

    @model_validator(mode="after")
    def check(self):
        p = self.plan
        c = p.columns
        spec = p.comparison
        fields = [c.id, c.time, c.status]
        if c.group != -1:
            fields.append(c.group)
        elif len(self.cohorts) != 1 or self.cohorts[0].name != "All participants":
            raise ValueError("Unexpected group.")
        if self.plan.competing:
            raise ValueError("Competing events require a chat analysis record.")
        self.check_fields(fields + (spec.covariates if spec else []))
        names = {g.name for g in self.cohorts}
        if (
            len(names) != len(self.cohorts)
            or sum(g.n for g in self.cohorts) != self.rows
            or any(g.events > g.n or (not g.events and g.median is not None) for g in self.cohorts)
        ):
            raise ValueError("Invalid cohort counts.")
        events = sum(g.events for g in self.cohorts)
        if (
            not p.origin.strip()
            or not p.endpoint.strip()
            or p.event == p.censored
            or bool(events) != bool(p.event.strip())
            or bool(self.rows - events) != bool(p.censored.strip())
            or len(p.origin) > 48
            or len(p.endpoint) > 64
            or max(len(p.event), len(p.censored)) > 32
        ):
            raise ValueError("Check event coding and endpoint.")
        if (self.logRankP is not None and not (spec and spec.logRank)) or (
            self.coxP is not None and not (spec and spec.cox)
        ):
            raise ValueError("Unexpected test.")
        if self.coxP is None and self.ratios:
            raise ValueError("Unexpected hazard ratios.")
        if spec:
            if not (spec.logRank or spec.cox) or (spec.logRank and len(names) < 2):
                raise ValueError("Invalid comparison.")
            if spec.cox:
                if not 1 <= len(names) - 1 + len(spec.covariates) <= 6 or (
                    spec.reference not in names if len(names) > 1 else spec.reference != ""
                ):
                    raise ValueError("Invalid Cox model.")
                if self.coxP is not None and (
                    len(self.ratios) != len(names) - 1 + len(spec.covariates)
                    or events <= len(self.ratios)
                    or not all(c.events for c in self.cohorts)
                ):
                    raise ValueError("Check the fitted model and intervals.")
            elif spec.reference or spec.covariates:
                raise ValueError("Unexpected Cox settings.")
        return self

    def compatible(self, previous):
        if self.input == previous.input:
            return self == previous

        def design(s):
            p = s.plan
            spec = p.comparison
            return (
                p.origin,
                p.endpoint,
                p.unit,
                p.event,
                p.censored,
                p.columns.group != -1,
                spec
                and (
                    spec.logRank,
                    spec.cox,
                    spec.reference,
                    len(spec.covariates),
                    {g.name for g in s.cohorts},
                ),
            )

        return design(self) == design(previous)


Record = Annotated[
    Snapshot | SurvivalSnapshot | ExpressionSnapshot, Field(discriminator="schemaVersion")
]
reader = TypeAdapter(Record)
OPERATIONS = (Snapshot.operation, SurvivalSnapshot.operation, ExpressionSnapshot.operation)


class Save(Settings):
    kind: Literal["workflow"]
    parent: str | None = Field(default=None, max_length=36)
    title: str | None = Field(default=None, max_length=100)
    snapshot: Record
