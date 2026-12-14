"""Bounded, aggregate-only project records for browser table workflows."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .analysis_records import ColumnId, Digest, Settings, WorkflowPlan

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


Estimate = Annotated[Summary | Scatter | Categories, Field(discriminator="operation")]


class Snapshot(Settings):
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


class Save(Settings):
    kind: Literal["workflow"]
    parent: str | None = Field(default=None, max_length=36)
    title: str | None = Field(default=None, max_length=100)
    snapshot: Snapshot
