"""Aggregate-only follow-up to a frozen mapping comparison."""

from math import isclose
from typing import Annotated, Literal

from pydantic import BaseModel, Field

Value = Annotated[float, Field(ge=-1e101, le=1e101, allow_inf_nan=False)]
Count = Annotated[int, Field(ge=0, le=5000)]


class Summary(BaseModel):
    model_config = {"extra": "forbid", "strict": True}


class Performance(Summary):
    total: Count
    n: Count
    observed: Value
    predicted: Value
    uncorrectedPrediction: Value
    before: Value
    after: Value

    def matches(self, total, n, before, after):
        return self.total == total and self.n == n and self.before == before and self.after == after


class Site(Performance):
    without: Value


class Population(Summary):
    earlierMean: Value
    testMean: Value
    earlierMissing: Count
    testMissing: Count
    split: Value | None = None
    standardized: Value | None = None


class Excluded(Summary):
    n: Count
    observed: Value


class Replication(Summary):
    version: Literal[1]
    earlier: Performance
    test: Performance
    fields: list[Population] = Field(min_length=3, max_length=8)
    sites: list[Site] = Field(max_length=12)
    siteStatus: Literal["available", "absent", "single", "ambiguous", "sparse", "many", "missing"]
    excluded: Excluded | None = None

    def consistent(self, binary, factors):
        b, c = self.earlier, self.test
        if (
            len(self.fields) != 1 + len(factors)
            or (self.siteStatus == "available") != bool(self.sites)
            or len(self.sites) == 1
            or self.fields[0].testMean != c.observed
            or self.fields[0].earlierMean != b.observed
        ):
            return False
        known_excluded = c.total - c.n - self.fields[0].testMissing
        if (
            bool(self.excluded) != (known_excluded >= 10)
            or sum(f.earlierMissing for f in self.fields) < b.total - b.n
            or sum(f.testMissing for f in self.fields) < c.total - c.n
            or (not binary and self.fields[0].standardized is not None)
        ):
            return False
        if self.excluded and (
            self.excluded.n != known_excluded or (binary and not 0 <= self.excluded.observed <= 1)
        ):
            return False
        if any(
            (f.split is None) != (f.standardized is None)
            or f.earlierMissing > b.total - b.n
            or f.testMissing > c.total - c.n
            or (binary and f.standardized is not None and abs(f.standardized) > 1)
            for f in self.fields
        ):
            return False
        for group in (b, c, *self.sites):
            if (
                not 30 <= group.n <= group.total
                or min(group.before, group.after) < 0
                or binary
                and not all(
                    0 <= x <= 1
                    for x in (
                        group.observed,
                        group.predicted,
                        group.uncorrectedPrediction,
                        group.before,
                        group.after,
                    )
                )
            ):
                return False
        if not self.sites:
            return True
        if sum(g.n for g in self.sites) != c.n or sum(g.total for g in self.sites) != c.total:
            return False
        if binary and any(min(g.observed, 1 - g.observed) * g.n < 5 - 1e-8 for g in self.sites):
            return False

        def pooled(key, omit=None):
            power = 2 if not binary and key in ("before", "after") else 1
            total = sum(g.n * getattr(g, key) ** power for g in self.sites if g is not omit)
            value = total / (c.n - (omit.n if omit else 0))
            return value if power == 1 else value**0.5

        for key in ("before", "after", "observed", "predicted", "uncorrectedPrediction"):
            if not isclose(pooled(key), getattr(c, key), abs_tol=1e-9):
                return False
        for g in self.sites:
            before, after = pooled("before", g), pooled("after", g)
            if not isclose(g.without, before - after, abs_tol=1e-9 * max(1, before, after)):
                return False
        return True


class Prediction(Summary):
    kind: Literal["mix", "missing", "calibration", "site"]
    index: Count
    sign: Literal[-1, 1]


def predictions(report):
    """Reconstruct the whole family from B and C before accepting any registration."""
    tests = []

    def add(kind, value, index=0):
        if abs(value) > 1e-9:
            tests.append(Prediction(kind=kind, index=index, sign=1 if value > 0 else -1))

    b, c = report.earlier, report.test
    target, pooled = b.before - b.after, c.before - c.after
    distance = abs(target - pooled)
    mix = None
    for j, field in enumerate(report.fields):
        if field.standardized is None:
            continue
        delta = abs(target - field.standardized)
        if delta < distance - 1e-9:
            mix, distance = j, delta
    if mix is not None:
        add("mix", report.fields[mix].standardized - pooled, mix)
    if report.excluded:
        add("missing", report.excluded.observed - c.observed)
    add("calibration", (c.predicted - c.observed) - (b.predicted - b.observed))
    largest = 0
    site = 0
    for j, group in enumerate(report.sites, 1):
        diff = (group.before - group.after) - group.without
        if abs(diff) > abs(largest) + 1e-9:
            largest, site = diff, j
    if site:
        add("site", largest, site)
    return tests


labels = {
    "mix": "Population mix",
    "missing": "Missing measurements",
    "calibration": "Calibration",
    "site": "Site difference",
}


class Contrast(Summary):
    interval: list[Value] | None = Field(default=None, min_length=3, max_length=3)
    reason: Literal["sites", "groups", "unstable"] | None = None

    def valid(self, h, binary):
        if self.model_fields_set == {"reason"} and self.reason:
            return (
                self.reason == "unstable"
                or self.reason == "sites"
                and h.kind == "site"
                or self.reason == "groups"
                and h.kind in ("mix", "missing", "site")
            )
        if self.model_fields_set != {"interval"} or not self.interval:
            return False
        _, low, high = self.interval
        return high > low and (not binary or max(map(abs, self.interval)) <= 2 + 1e-10)

    def direction(self, sign):
        if self.interval:
            if min(v * sign for v in self.interval) > 0:
                return 1
            if max(v * sign for v in self.interval) < 0:
                return -1
        return 0
