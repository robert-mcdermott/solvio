"""Validate the anonymous visit grid and summarize coverage before any runner request."""

from decimal import Decimal
from math import isclose
from statistics import fmean
from typing import Annotated

from pydantic import Field, model_validator

from .visit_contract import Contract

Score = Annotated[float, Field(ge=-1e12, le=1e12, allow_inf_nan=False)]
Day = Annotated[int, Field(ge=0, le=36500)]


class Assessment(Contract):
    day: int
    score: Score | None


class Schedule(Contract):
    endpoint: str = Field(min_length=1, max_length=120)
    days: list[Day] = Field(min_length=3, max_length=10)
    tolerance: Day
    target: Day


class VisitGrid(Contract):
    schedule: Schedule
    unit: str = Field(min_length=1, max_length=40)
    confirmed: bool
    outside: int = Field(ge=0, le=10000)
    tracks: list[list[Assessment | None]] = Field(min_length=2, max_length=2000)

    @model_validator(mode="after")
    def check_grid(self):
        s = self.schedule
        if (
            not self.confirmed
            or not s.endpoint.isprintable()
            or s.endpoint.strip() != s.endpoint
            or s.days[0] != 0
            or s.target not in s.days[1:]
            or any(b - a <= 2 * s.tolerance for a, b in zip(s.days, s.days[1:], strict=False))
        ):
            raise ValueError("Check schedule and non-overlapping visit windows.")
        recorded = 0
        empty = 0
        for row in self.tracks:
            empty += not any(row)
            for visit, day in zip(row, s.days, strict=True):
                if visit is None:
                    continue
                recorded += 1
                if abs(visit.day - day) > s.tolerance or (
                    visit.score is not None and 0 < abs(visit.score) < 1e-12
                ):
                    raise ValueError("Check visit timing and scores.")
        if recorded + self.outside > 10000 or empty > self.outside:
            raise ValueError("Inconsistent visit counts.")
        return self

    def scores(self):
        return [[cell.score if cell else None for cell in row] for row in self.tracks]

    def coverage(self):
        rows = self.scores()
        visits = []
        for i, day in enumerate(self.schedule.days):
            observed = [r[i] for r in rows if r[i] is not None]
            changes = [r[i] - r[0] for r in rows if r[i] is not None and r[0] is not None]
            absent = sum(r[i] is None for r in self.tracks)
            visits.append(
                {
                    "day": day,
                    "observed": len(observed),
                    "absent": absent,
                    "missingScore": len(rows) - len(observed) - absent,
                    "retained": len(changes),
                    "mean": fmean(observed) if observed else None,
                    "change": fmean(changes) if changes else None,
                }
            )
        masks = ["".join("0" if v is None else "1" for v in row) for row in rows]
        return {
            "schedule": self.schedule.model_dump(),
            "visits": visits,
            "outside": self.outside,
            "participants": len(rows),
            "complete": sum("0" not in m for m in masks),
            "intermittent": sum("0" in m.strip("0") for m in masks),
            "trailing": sum("1" in m and m.endswith("0") for m in masks),
            "unobserved": sum("1" not in m for m in masks),
        }

    def complete_changes(self):
        """Keep the same participants at every visit. Suppress single-person estimates."""
        complete = [row for row in self.scores() if None not in row]
        return [
            fmean(row[i] - row[0] for row in complete) if len(complete) >= 2 else None
            for i in range(len(self.schedule.days))
        ]

    def verify_contrasts(self, coverage, complete_changes):
        """Cross-check displayed changes using separate marginal sums on identical IDs."""
        days = self.schedule.days
        rows = len(self.tracks)
        by_day = [
            {
                i: Decimal.from_float(cell.score)
                for i, row in enumerate(self.tracks)
                if (cell := row[j]) is not None and cell.score is not None
            }
            for j in range(len(days))
        ]
        complete = set.intersection(*(set(v) for v in by_day))
        if (
            coverage["participants"] != rows
            or len(complete) != coverage["complete"]
            or coverage["schedule"] != self.schedule.model_dump()
        ):
            raise ValueError("Inconsistent longitudinal denominators.")

        def check(value, ids, current, prior=None):
            if not ids:
                if value is not None:
                    raise ValueError("Unreportable visit estimate.")
                return
            total = sum(current[i] for i in ids)
            if prior is not None:
                total -= sum(prior[i] for i in ids)
            if value is None or not isclose(
                value, float(total / len(ids)), abs_tol=1e-10, rel_tol=1e-10
            ):
                raise ValueError("Visit estimate differs from matched records.")

        for j, (day, values, visit, change) in enumerate(
            zip(days, by_day, coverage["visits"], complete_changes, strict=True)
        ):
            ids = by_day[0].keys() & values.keys()
            if (
                visit["day"] != day
                or visit["observed"] != len(values)
                or visit["retained"] != len(ids)
                or visit["absent"] != sum(row[j] is None for row in self.tracks)
                or visit["missingScore"] != rows - len(values) - visit["absent"]
            ):
                raise ValueError("Visit coverage differs from recorded assessments.")
            check(visit["mean"], values.keys(), values)
            check(visit["change"], ids, values, by_day[0])
            check(change, complete if len(complete) >= 2 else set(), values, by_day[0])
