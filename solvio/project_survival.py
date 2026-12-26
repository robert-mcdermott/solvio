"""One-event right-censored project curves. Identifiers never enter a job."""

import json
import math
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import Field, TypeAdapter, model_validator

from deploy.worker import km

from .generated_contract import Number, Numeric
from .visit_contract import Column, Contract, Hex, RunKey, digest

Projection = TypeAdapter(list[list[Numeric]])


class SurvivalSettings(Contract):
    method: Literal["survival"]
    table: Hex
    included: int = Field(ge=6, le=50000)
    excluded: Literal[0] = 0
    verify_r: Literal[True] = True
    script: Hex
    columns: list[Column] = Field(min_length=3, max_length=4)
    transforms: list[str] = Field(default_factory=lambda: ["raw", "category", "category"])

    @staticmethod
    def program():
        return Path(km.__file__).read_text()

    @model_validator(mode="after")
    def check(self):
        if (
            self.script != digest(self.program())
            or len(set(self.columns)) != len(self.columns)
            or self.transforms != ["raw", "category", "category"]
        ):
            raise ValueError
        return self

    def rows(self, data):
        rows = Projection.validate_json(data, strict=True)
        if len({(row[0], row[2]) for row in rows if len(row) == 3}) > 10000:
            raise ValueError("Too many distinct group times")
        if len(rows) != self.included or any(
            len(row) != 3 or None in row or row[0] < 0 or row[1] not in (0, 1) for row in rows
        ):
            raise ValueError
        groups = {row[2] for row in rows}
        if len(groups) > 4 or groups != set(range(len(groups))) or not any(row[0] for row in rows):
            raise ValueError
        return rows


class SurvivalJob(Contract):
    key: RunKey
    profile: Hex
    sha256: Hex
    selection: SurvivalSettings
    data: str = Field(max_length=1800000)

    def rows(self):
        if digest(self.data) != self.sha256:
            raise ValueError
        return self.selection.rows(self.data)


class SurvivalResult(Contract):
    n: int
    series: list[list[Number]] = Field(min_length=1, max_length=10000)
    metrics: list[list[Number]] = Field(min_length=1, max_length=4)
    r_values: list[Number] = Field(min_length=1, max_length=10000)

    def verify(self, plan, rows):
        exits = Counter((group, t) for t, _, group in rows)
        events = Counter((group, t) for t, event, group in rows if event)
        sizes = Counter(group for _, _, group in rows)
        if self.n != len(rows) or len(self.metrics) != len(sizes):
            raise ValueError
        remaining = sizes.copy()
        estimates = [1.0] * len(sizes)
        medians = [-1] * len(sizes)
        totals = [0] * len(sizes)
        for (group, t), step, r in zip(sorted(exits), self.series, self.r_values, strict=True):
            g = int(group)
            count, d = exits[g, t], events[g, t]
            risk = remaining[g]
            estimates[g] *= 1 - d / risk
            if (
                len(step) != 6
                or step[:5] != [g, t, risk, d, count - d]
                or not 0 <= step[5] <= 1
                or not all(
                    math.isclose(v, estimates[g], abs_tol=1e-12, rel_tol=1e-10)
                    for v in (step[5], r)
                )
            ):
                raise ValueError("Risk set or survival estimate changed")
            if medians[g] < 0 and estimates[g] <= 0.5 + 1e-14:
                medians[g] = t
            remaining[g] -= count
            totals[g] += d
        if self.metrics != [[g, sizes[g], totals[g], medians[g]] for g in range(len(sizes))]:
            raise ValueError("Group summary changed")
        return self


def prepare_survival(source, plan, table, number, missing, horizon=None):
    header, rows = table
    c = plan.columns
    columns = [c.id, c.time, c.status] + ([c.group] if c.group >= 0 else [])
    if (
        plan.competing
        or plan.risks
        or plan.comparison
        or max(columns) >= len(header)
        or header[c.time].lower() != plan.unit
        or plan.endpoint != header[c.status]
        or plan.origin != "baseline"
        or (plan.event, plan.censored) != ("1", "0")
        or {r[c.status] for r in rows} != {plan.event, plan.censored}
        or len({r[c.id] for r in rows}) != len(rows)
        or any(r[i].lower() in missing for r in rows for i in columns)
    ):
        raise ValueError
    levels = list(dict.fromkeys(r[c.group] for r in rows)) if c.group >= 0 else ["All participants"]
    if len(levels) > 4 or any(len(v) > 24 or not v.isprintable() for v in levels):
        raise ValueError
    data = json.dumps(
        [
            [
                number(row[c.time]),
                int(row[c.status] == plan.event),
                levels.index(row[c.group]) if c.group >= 0 else 0,
            ]
            for row in rows
        ],
        separators=(",", ":"),
    )
    spec = SurvivalSettings(
        method="survival",
        columns=columns,
        table=source.sha256,
        included=len(rows),
        script=digest(SurvivalSettings.program()),
    )
    numeric = spec.rows(data)
    if horizon is not None and not 0 <= horizon <= max(row[0] for row in numeric):
        raise ValueError
    step = dict(
        horizon=horizon,
        selection=spec.model_dump(),
        levels=levels,
        labels=[header[i] for i in columns[1:]],
        sha256=digest(data),
        survival=plan.model_dump(exclude={"columns"}, exclude_none=True),
    )
    return [step], [data]
