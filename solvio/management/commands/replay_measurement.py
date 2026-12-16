"""Replay a saved project measurement with the repository's fixed estimator."""

import json
from pathlib import Path
from typing import Literal

from django.core.management.base import BaseCommand, CommandError
from pydantic import Field

from deploy.analysis.bootstrap import analyze
from solvio.bootstrap_contract import TEMPLATE, Number
from solvio.longitudinal import Schedule
from solvio.measurement_contract import method
from solvio.project_measurements import INPUT, Input, LongitudinalInput
from solvio.tool_registry import unique_object
from solvio.visit_contract import Contract, Hex, digest


class Browser(Contract):
    engine: Literal["pyodide"]
    version: str
    python: str
    bootstrap: Hex
    profile: Hex


class Runner(Contract):
    engine: Literal["nextflow"]
    image: Hex
    session: str
    histogram: Hex


class Pairs(Contract):
    baseline: str
    followup: str
    digest: Hex
    missingBaseline: int
    missingFollowup: int
    missingBoth: int
    schedule: Schedule | None
    outside: int | None
    complete: int | None


class Estimate(Contract):
    estimate: Number
    interval95: list[Number] | None = Field(min_length=2, max_length=2)


class Bootstrap(Contract):
    seed: Literal[42]
    resamples: Literal[2000]
    confidence: Number
    quantiles: Literal["inclusive"]


class Record(Contract):
    format: Literal["solvio.measurement-methods.v1"] = Field(alias="schema")
    title: str
    version: int = Field(ge=1)
    method: Hex
    input: Hex
    column: str
    unit: str
    included: int
    excluded: int
    paired: Pairs | None
    bootstrap: Bootstrap
    runtime: Browser | Runner | None
    result: Estimate | None


def read(path):
    with path.open("rb") as stream:
        raw = stream.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError
    value = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(value, dict):
        raise ValueError
    return value


def checked_input(record, payload):
    # No code, paths, network destinations or estimator settings come from these files.
    browser = isinstance(record.runtime, Browser)
    if (
        record.bootstrap.confidence != 0.95
        or (record.result is None) != (record.runtime is None)
        or (browser and record.runtime.bootstrap != digest(TEMPLATE.read_text()))
        or (not browser and record.method != method())
    ):
        raise CommandError("Estimator or method mismatch. Use the original Solvio checkout.")
    original = payload.get("pairDigest")
    data = INPUT.validate_python({k: v for k, v in payload.items() if k != "pairDigest"})
    projected = data.projection()
    if (
        digest(projected.data()) != record.input
        or record.included != projected.included
        or record.excluded != len(projected.values) - projected.included
        or record.column != data.column
        or record.unit != data.unit
        or (record.paired is None) != isinstance(data, Input)
        or (isinstance(data, Input) and original is not None)
    ):
        raise CommandError("Measurement, units, counts or input checksum mismatch.")
    if record.paired:
        longitudinal = isinstance(data, LongitudinalInput)
        pairs = data.contrast() if longitudinal else data
        expected = Pairs(
            baseline=pairs.baseline,
            followup=pairs.followup,
            digest=digest(json.dumps({"method": record.method, "data": data.model_dump()})),
            missingBaseline=pairs.pairs.count("missingBaseline"),
            missingFollowup=pairs.pairs.count("missingFollowup"),
            missingBoth=pairs.pairs.count("missingBoth"),
            schedule=data.schedule if longitudinal else None,
            outside=data.outside if longitudinal else None,
            complete=data.coverage()["complete"] if longitudinal else None,
        )
        if original != expected.digest or record.paired != expected:
            raise CommandError("Pairing, visit coverage or schedule mismatch.")
    return data


def replay(record, payload):
    projected = checked_input(record, payload).projection()
    result = analyze([[v] for v in projected.values], "bootstrap_mean", 42)
    if record.result and any(result[k] != v for k, v in record.result.model_dump().items()):
        raise CommandError("The estimate or interval differs from the saved result.")
    return {"status": "matched" if record.result else "calculated from plan", **result}


class Command(BaseCommand):
    help = "Recalculate a measurement and compare its numerical results offline."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("methods", type=Path)
        parser.add_argument("measurement", type=Path)

    def handle(self, *args, **options):
        try:
            record = Record.model_validate(read(options["methods"]))
            result = replay(record, read(options["measurement"]))
        except (OSError, ValueError, RecursionError, OverflowError) as exc:
            raise CommandError("Invalid methods record or measurement input.") from exc
        self.stdout.write(json.dumps(result, allow_nan=False))
