"""Offline numerical checks for saved descriptive comparisons."""

import json
from collections import defaultdict
from pathlib import Path
from typing import Literal

from django.core.management.base import BaseCommand, CommandError
from pydantic import Field, TypeAdapter

from solvio.bootstrap_contract import Number
from solvio.project_measurements import Input, LongitudinalInput
from solvio.visit_contract import Contract, Hex, digest

from .replay_measurement import Record, Runner, checked_input, read, replay


class Visit(Contract):
    day: int
    paired: int
    baseline: int
    completeCount: int
    available: Number | None
    complete: Number | None
    shift: Number | None
    reversal: bool
    absent: int
    missingScore: int
    availableDifference: Number | None
    completeDifference: Number | None
    retentionDifferencePoints: Number


class Cohort(Contract):
    label: str = Field(min_length=1, max_length=50)
    methods: Record


class Verified(Cohort):
    meanDifference: Number
    missingDifferencePoints: Number


class Series(Cohort):
    visits: list[Visit] = Field(min_length=3, max_length=10)


class Report(Contract):
    format: Literal["solvio.comparison-methods.v1"] = Field(alias="schema")
    snapshot: Hex
    reference: str


class Means(Report):
    kind: Literal["verified"]
    cohorts: list[Verified] = Field(min_length=2, max_length=8)


class Visits(Report):
    kind: Literal["visits"]
    day: int
    cohorts: list[Series] = Field(min_length=1, max_length=8)


REPORT = TypeAdapter(Means | Visits)


def missing(m):
    return 100 * m.excluded / (m.included + m.excluded)


def difference(a, b):
    return None if a is None or b is None else a - b


def visit_series(data):
    coverage = data.coverage()
    changes = data.complete_changes()
    baseline = coverage["visits"][0]["observed"]
    return [
        {
            "day": v["day"],
            "paired": v["retained"],
            "baseline": baseline,
            "completeCount": coverage["complete"],
            "available": v["change"] if v["retained"] >= 2 else None,
            "complete": changes[i],
            "absent": v["absent"],
            "missingScore": v["missingScore"],
        }
        for i, v in enumerate(coverage["visits"])
    ]


def check_visits(cohort, series, reference):
    for saved, row, base in zip(cohort.visits, series, reference, strict=True):
        a, b = row["available"], row["complete"]
        expected = Visit(
            **row,
            shift=difference(b, a),
            reversal=a is not None and b is not None and a * b < 0,
            availableDifference=difference(a, base["available"]),
            completeDifference=difference(b, base["complete"]),
            retentionDifferencePoints=100
            * (row["paired"] / row["baseline"] - base["paired"] / base["baseline"]),
        )
        if saved != expected:
            raise CommandError("Visit counts, changes or reference differences do not match.")


def endpoint(m):
    p = m.paired
    return (m.column, m.unit, m.method, (p.baseline, p.followup, p.schedule) if p else None)


def match_files(rows, paths):
    # Paired inputs can have identical differences but different underlying scores.
    # Use the full pairing key for lookup, then recompute it in checked_input.
    files = defaultdict(list)
    for path in paths:
        payload = read(path)
        key = payload.get("pairDigest")
        if key is None:
            key = digest(Input.model_validate(payload).data())
        if not isinstance(key, str):
            raise ValueError
        files[key].append(payload)
    for index, row in enumerate(rows, start=1):
        m = row.methods
        key = m.paired.digest if m.paired else m.input
        if not files[key]:
            raise CommandError(
                f"No matching input for cohort {index}. Check the version and checksum."
            )
        yield files[key].pop()


def compare(report, paths):
    rows = report.cohorts
    labels = [r.label for r in rows]
    if (
        len(paths) != len(rows)
        or report.reference not in labels
        or len({label.casefold() for label in labels}) != len(rows)
        or any(label.strip() != label or not label.isprintable() for label in labels)
    ):
        raise CommandError("Check the reference, distinct labels and number of input files.")
    ref = labels.index(report.reference)
    base = rows[ref].methods
    if any(endpoint(r.methods) != endpoint(base) for r in rows):
        raise CommandError("Incompatible endpoints, units, methods or schedules.")
    inputs = match_files(rows, paths)
    if isinstance(report, Means):
        if any(
            not isinstance(r.methods.runtime, Runner) or not r.methods.result for r in rows
        ) or len({r.methods.runtime.session for r in rows}) != len(rows):
            raise CommandError("Expected distinct Nextflow results.")
        for r, payload in zip(rows, inputs, strict=True):
            m = r.methods
            result = replay(m, payload)
            if r.meanDifference != result[
                "estimate"
            ] - base.result.estimate or r.missingDifferencePoints != missing(m) - missing(base):
                raise CommandError("Mean or missing rate differences do not match.")
    else:
        series = []
        for r, payload in zip(rows, inputs, strict=True):
            data = checked_input(r.methods, payload)
            if (
                r.methods.runtime
                or not isinstance(data, LongitudinalInput)
                or report.day not in data.schedule.days[1:]
            ):
                raise CommandError("Expected a scheduled follow-up on reviewed visit grids.")
            series.append(visit_series(data))
        for r, values in zip(rows, series, strict=True):
            check_visits(r, values, series[ref])
    return {
        "status": "matched",
        "kind": report.kind,
        "cohorts": len(rows),
        "reference": report.reference,
        **({"day": report.day} if isinstance(report, Visits) else {}),
    }


class Command(BaseCommand):
    help = "Replay a comparison with the saved measurement inputs in any order."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("report", type=Path)
        parser.add_argument("inputs", nargs="+", type=Path)

    def handle(self, *args, **options):
        try:
            report = REPORT.validate_python(read(options["report"]))
            result = compare(report, options["inputs"])
        except (OSError, ValueError, RecursionError, OverflowError) as exc:
            raise CommandError("Invalid comparison record or measurement input.") from exc
        self.stdout.write(json.dumps(result, allow_nan=False))
