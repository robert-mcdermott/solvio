"""Contract for the numerical projection used by a compiled sensitivity analysis."""

import math
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, model_validator

from deploy.analysis import generated, r_check, robust

from . import robust_checks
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


def supports_alternatives(profile):
    return supports_r(profile) and profile.get("robust") == digest(
        Path(robust.__file__).read_text()
    )


def supports_r(profile):
    return (
        "environment" not in profile
        and profile.get("generator") == digest(GENERATOR.read_text())
        and profile.get("r_check") == digest(Path(r_check.__file__).read_text())
        and bool(profile.get("r_version"))
    )


class AnalysisPlan(Contract):
    verify_r: bool = Field(default=False, exclude_if=lambda enabled: not enabled)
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

    def program(self):
        base = generated.generate(self.transforms)
        return r_check.program(base, self.transforms) if self.verify_r else base


class GeneratedSettings(AnalysisPlan):
    script: Hex

    @model_validator(mode="after")
    def verify_script(self):
        if self.script != digest(self.program()):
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
    r_values: list[Number] | None = Field(
        default=None, min_length=8, max_length=27, exclude_if=lambda value: value is None
    )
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
        if bool(plan.verify_r) != (self.r_values is not None):
            raise ValueError("Missing or unexpected R check")
        if self.r_values is not None:
            expected = [self.n, *self.slopes, *(x for interval in self.intervals for x in interval)]
            if (
                self.r_values[0] != self.n
                or len(expected) != len(self.r_values)
                or any(
                    not math.isclose(x, y, rel_tol=1e-8, abs_tol=1e-12)
                    for x, y in zip(expected, self.r_values, strict=True)
                )
            ):
                raise ValueError("Independent R estimates disagree")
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


class ExplorePlan(Contract):
    robust: bool = Field(default=False, exclude_if=lambda enabled: not enabled)
    verify_r: bool = Field(default=False, exclude_if=lambda enabled: not enabled)
    method: Literal["profile", "groups", "curve"]
    table: Hex
    columns: list[Column] = Field(min_length=1, max_length=30)
    transforms: list[Literal["raw", "category"]] = Field(min_length=1, max_length=30)
    included: int = Field(ge=1, le=50000)
    excluded: int = Field(ge=0, le=49999)

    @model_validator(mode="after")
    def aligned(self):
        if (
            len(set(self.columns)) != len(self.columns)
            or len(self.transforms) != len(self.columns)
            or self.included + self.excluded > (50000 if self.verify_r else 10000)
            or (self.robust and not self.verify_r)
            or (self.verify_r and self.method == "profile")
            or (self.method == "profile" and self.excluded)
            or (self.method == "groups" and self.included < 4)
            or (self.method == "curve" and self.included < 12)
        ):
            raise ValueError("Check the analysis dimensions")
        self.program()
        return self

    def program(self):
        base = generated.exploration(self.method, self.transforms)
        if not self.verify_r:
            return base
        primary = (
            r_check.group_program(base) if self.method == "groups" else r_check.curve_program(base)
        )
        return robust.program(primary, self.method) if self.robust else primary


Projection = TypeAdapter(
    Annotated[
        list[Annotated[list[Numeric | None], Field(min_length=1, max_length=30)]],
        Field(min_length=1, max_length=10000),
    ]
)


# Larger jobs must be verified two-column projections, never arbitrary wide matrices.
LargePairs = TypeAdapter(
    Annotated[
        list[Annotated[list[Numeric], Field(min_length=2, max_length=2)]],
        Field(min_length=1, max_length=50000),
    ]
)


class ExploreSettings(ExplorePlan):
    script: Hex

    @model_validator(mode="after")
    def verify_script(self):
        if self.script != digest(self.program()):
            raise ValueError("Program changed")
        return self

    def rows(self, data):
        projection = LargePairs if self.verify_r and self.included > 10000 else Projection
        rows = projection.validate_json(data, strict=True)
        if len(rows) != self.included or any(len(row) != len(self.columns) for row in rows):
            raise ValueError("Wrong dimensions")
        for col, op in zip(zip(*rows, strict=True), self.transforms, strict=True):
            seen = set(col) - {None}
            if self.method != "profile" and None in col:
                raise ValueError("Incomplete projection")
            if op == "category" and seen != set(range(len(seen))):
                raise ValueError("Expected contiguous category codes")
        if self.method == "groups":
            groups = {}
            for y, c in rows:
                groups.setdefault(c, set()).add(y)
            if not 2 <= len(groups) <= 8 or any(len(v) < 2 for v in groups.values()):
                raise ValueError("Insufficient groups or within-group variation")
        if self.method == "curve" and len({r[1] for r in rows}) < 5:
            raise ValueError("Insufficient exposure values")
        if self.method != "profile" and len({r[0] for r in rows}) < 3:
            raise ValueError("Use a continuous outcome")
        return rows


class ExploreResult(Contract):
    checks: list[Number] | None = Field(
        default=None, min_length=3, max_length=40, exclude_if=lambda v: v is None
    )
    independent: list[Number] | None = Field(
        default=None, min_length=3, max_length=40, exclude_if=lambda v: v is None
    )
    r_values: list[Number] | None = Field(
        default=None, min_length=16, max_length=181, exclude_if=lambda value: value is None
    )
    n: int = Field(ge=1, le=50000)
    attempts: Literal[1, 2] = 1
    series: list[Annotated[list[Number], Field(min_length=2, max_length=8)]] = Field(
        min_length=1, max_length=30
    )
    metrics: list[Annotated[list[Number], Field(min_length=4, max_length=10)]] = Field(
        max_length=28
    )

    def verify(self, plan, rows):
        if self.n != len(rows):
            raise ValueError("Wrong row count")
        if plan.verify_r != (self.r_values is not None):
            raise ValueError("Missing or unexpected R check")
        if plan.method == "profile":
            if self.metrics or len(self.series) != len(plan.columns):
                raise ValueError("Unexpected profile")
            for stats, op, col in zip(
                self.series, plan.transforms, zip(*rows, strict=True), strict=True
            ):
                values = [x for x in col if x is not None]
                if stats[:2] != [len(values), len(set(values))] or len(stats) != (
                    8 if values and op == "raw" else 2
                ):
                    raise ValueError("Invalid data coverage")
                if len(stats) == 8 and (stats[2] != min(values) or stats[6] != max(values)):
                    raise ValueError("Invalid range")
        elif plan.method == "groups":
            size = len({r[1] for r in rows})
            if len(self.series) != size or len(self.metrics) != size * (size - 1) // 2:
                raise ValueError("Wrong number of contrasts")
            for i, stats in enumerate(self.series):
                v = [row[0] for row in rows if row[1] == i]
                if (
                    len(stats) != 5
                    or stats[0] != len(v)
                    or not math.isclose(stats[1], math.fsum(v) / len(v), abs_tol=1e-10)
                ):
                    raise ValueError("Group estimate changed")
            if self.r_values is not None:
                self._verify_groups()
        else:
            if (
                len(self.metrics) != 1
                or len(self.metrics[0]) != 10
                or len(self.series) != min(10, self.n // 3)
            ):
                raise ValueError("Invalid curve")
            if any(len(s) != 5 for s in self.series) or sum(s[0] for s in self.series) != self.n:
                raise ValueError("Invalid diagnostic bins")
            for j in (0, 1):
                if not math.isclose(
                    self.metrics[0][j], math.fsum(r[1 - j] for r in rows) / self.n, abs_tol=1e-10
                ):
                    raise ValueError("Invalid center")
            if self.r_values is not None:
                self._verify_curve(rows)
        robust_checks.verify(plan, rows, self)
        return self

    def _verify_curve(self, rows):
        metrics = self.metrics[0]
        ordered = sorted(rows, key=lambda r: r[1])
        if min(metrics[6:8]) < 0 or metrics[8:] != [ordered[0][1], ordered[-1][1]]:
            raise ValueError("Invalid prediction error or range")
        size, extra = divmod(self.n, len(self.series))
        start = 0
        for i, stats in enumerate(self.series):
            count = size + int(i < extra)
            subset = ordered[start : start + count]
            if stats[0] != count or any(
                not math.isclose(
                    stats[j + 1], math.fsum(r[1 - j] for r in subset) / count, abs_tol=1e-10
                )
                for j in (0, 1)
            ):
                raise ValueError("Diagnostic bin changed")
            start += count
        expected = [self.n, *(v for row in self.series for v in row), *metrics]
        if len(self.r_values) != len(expected) or any(
            not math.isclose(a, b, rel_tol=1e-8, abs_tol=1e-12)
            for a, b in zip(self.r_values, expected, strict=True)
        ):
            raise ValueError("Independent R curve checks disagree")

    def _verify_groups(self):
        """Check R's group summaries, ordered contrasts and Holm family."""
        count = len(self.metrics)
        if any(len(row) != 4 or not 0 <= row[3] <= 1 for row in self.metrics):
            raise ValueError("Invalid Welch contrast")
        adjusted = [0.0] * count
        last = 0.0
        for rank, i in enumerate(sorted(range(count), key=lambda i: self.metrics[i][3])):
            last = min(1.0, max(last, (count - rank) * self.metrics[i][3]))
            adjusted[i] = last

        expected = [self.n, *(v for row in self.series for v in row)]
        tolerances = [1e-12] * len(expected)
        for row in self.metrics:
            expected.extend(row)
            tolerances.extend([1e-12, 1e-12, 1e-12, 1e-298])
        expected.extend(adjusted)
        tolerances.extend([1e-298] * count)
        if len(self.r_values) != len(expected) or any(
            not math.isclose(a, b, rel_tol=1e-8, abs_tol=tol)
            for a, b, tol in zip(self.r_values, expected, tolerances, strict=True)
        ):
            raise ValueError("Independent R group checks disagree")


# Only single-table project investigations can opt into larger inputs.
MODEL_ROWS = 200_000
MODEL_BYTES = 12_000_000

AdjustedRows = TypeAdapter(
    Annotated[
        list[Annotated[list[Numeric | None], Field(min_length=2, max_length=6)]],
        Field(min_length=6, max_length=MODEL_ROWS),
    ]
)


class AdjustedSettings(Contract):
    """Two independent implementations. The container receives no browser estimates."""

    method: Literal["adjusted"]
    verify_r: Literal[True]
    table: Hex
    # Two columns are the crude sensitivity fit on the registered cohort.
    columns: list[Column] = Field(min_length=2, max_length=6)
    transforms: list[Literal["category", "raw"]] = Field(min_length=2, max_length=6)
    included: int = Field(ge=6, le=MODEL_ROWS)
    excluded: int = Field(ge=0, le=MODEL_ROWS - 6)
    reference: list[Annotated[list[Number], Field(min_length=5, max_length=5)]] = Field(
        min_length=1, max_length=7
    )
    seed: Literal[2417, 9767]
    script: Hex

    @property
    def terms(self):
        return [int(row[0]) for row in self.reference]

    def program(self):
        return r_check.adjusted_program(self.transforms[0] == "category", self.terms, self.seed)

    @model_validator(mode="after")
    def verified(self):
        if (
            len(self.columns) != len(set(self.columns))
            or len(self.transforms) != len(self.columns)
            or self.included + self.excluded > MODEL_ROWS
            or (len(self.columns) == 2 and self.terms != [0])
            or self.terms[0] != 0
            or self.terms != sorted(set(self.terms))
            or any(
                r[0] not in (*range(len(self.columns)), 6) or not r[3] <= r[2] <= r[4]
                for r in self.reference
            )
            or digest(self.program()) != self.script
        ):
            raise ValueError("Invalid adjusted verification settings")
        return self

    def rows(self, data):
        rows = AdjustedRows.validate_json(data, strict=True)
        if len(rows) != self.included or any(
            len(r) != len(self.columns) or None in r[:2] for r in rows
        ):
            raise ValueError("Expected observed outcome and exposure")
        complete = sum(None not in r for r in rows)
        if any(n != (len(rows) if term == 6 else complete) for term, n, *_ in self.reference):
            raise ValueError("Wrong denominators")
        for kind, col in zip(self.transforms, zip(*rows, strict=True), strict=True):
            if kind == "category" and set(col) - {None} != {0, 1}:
                raise ValueError("Invalid indicator")
        return rows


class AdjustedResult(Contract):
    n: int
    attempts: Literal[1, 2] = 1
    series: list[Annotated[list[Number], Field(min_length=5, max_length=5)]] = Field(
        min_length=1, max_length=7
    )
    metrics: list[Number] = Field(max_length=0)
    r_values: list[Number] = Field(min_length=5, max_length=35)

    def verify(self, plan, rows):
        if (
            self.n != len(rows)
            or self.r_values != [x for r in self.series for x in r]
            or len(self.series) != len(plan.reference)
            or any(
                r[:2] != ref[:2]
                or not r[3] <= r[2] <= r[4]
                or any(
                    not math.isclose(x, y, rel_tol=1e-6, abs_tol=1e-10)
                    for x, y in zip(r, ref, strict=True)
                )
                for r, ref in zip(self.series, plan.reference, strict=True)
            )
        ):
            raise ValueError("R and browser estimates disagree")
        return self
