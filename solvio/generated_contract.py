"""Contract for the numerical projection used by a compiled sensitivity analysis."""

import math
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, model_validator

from deploy.analysis import generated

from .visit_contract import Column, Contract, Hex, digest

GENERATOR = Path(generated.__file__)
Transform = Literal["raw", "ln", "log2", "log10", "sqrt"]
Numeric = Annotated[float, Field(allow_inf_nan=False, ge=-1e12, le=1e12)]
Inputs = TypeAdapter(
    Annotated[
        list[Annotated[list[Numeric], Field(min_length=2, max_length=6)]],
        Field(min_length=6, max_length=10000),
    ]
)
Number = Annotated[float, Field(allow_inf_nan=False, ge=-1e100, le=1e100)]


class AnalysisPlan(Contract):
    table: Hex
    columns: list[Column] = Field(min_length=2, max_length=6)
    transforms: list[Transform] = Field(min_length=2, max_length=6)
    included: int = Field(ge=6, le=10000)
    excluded: int = Field(ge=0, le=9994)

    @model_validator(mode="after")
    def aligned(self):
        if (
            len(self.columns) != len(set(self.columns))
            or len(self.transforms) != len(self.columns)
            or self.included < len(self.columns) + 4
            or self.included + self.excluded > 10000
        ):
            raise ValueError("Check column roles and sample size")
        return self


class GeneratedSettings(AnalysisPlan):
    script: Hex

    @model_validator(mode="after")
    def verify_script(self):
        if self.script != digest(generated.generate(self.transforms)):
            raise ValueError("The program changed")
        return self

    def rows(self, data):
        rows = Inputs.validate_json(data, strict=True)
        if len(rows) != self.included or any(len(row) != len(self.columns) for row in rows):
            raise ValueError("Projection does not match the reviewed table")
        for col in project(self, rows):
            if len(set(col)) < 2:
                raise ValueError("Constant field")
        if len({row[0] for row in rows}) < 3:
            raise ValueError("Use a continuous outcome")
        return rows


def project(plan, rows):
    functions = {"ln": math.log, "log2": math.log2, "log10": math.log10, "sqrt": math.sqrt}
    for i, transform in enumerate(plan.transforms):
        f = functions.get(transform)
        yield [f(row[i]) if f else row[i] for row in rows]


class GeneratedResult(Contract):
    n: int
    attempts: Literal[1, 2] = 1
    slopes: list[Number] = Field(min_length=1, max_length=5)
    intervals: list[tuple[Number, Number, Number]] = Field(min_length=2, max_length=7)

    def verify(self, plan, rows):
        # Check the fitted slopes against the original projected rows without
        # importing the scientific stack or executing generated code on the host.
        p = len(plan.columns) - 1
        if (
            self.n != len(rows)
            or len(self.slopes) != p
            or len(self.intervals) != (2 if p == 1 else p + 2)
        ):
            raise ValueError("Unexpected result shape")
        if (
            self.intervals[0][0] != self.slopes[0]
            or self.intervals[1 if p == 1 else 2][0] != self.slopes[0]
            or any(not low < value < high for value, low, high in self.intervals)
        ):
            raise ValueError("Invalid coefficient intervals")
        y, *xs = project(plan, rows)
        center = [math.fsum(col) / self.n for col in xs]
        mean = math.fsum(y) / self.n
        residuals = [
            value
            - mean
            - math.fsum(b * (x[i] - m) for b, x, m in zip(self.slopes, xs, center, strict=True))
            for i, value in enumerate(y)
        ]
        tolerance = 1e-7 * (max(y) - min(y)) * self.n
        if abs(math.fsum(residuals)) > tolerance:
            raise ValueError("Residual check failed")
        for x, m in zip(xs, center, strict=True):
            score = math.fsum((v - m) * e for v, e in zip(x, residuals, strict=True))
            if abs(score) > tolerance * (max(x) - min(x)):
                raise ValueError("Slope check failed")
        return self
