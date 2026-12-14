"""Bounded inventory shared by the local inspector and the web bridge."""

import hashlib
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .visit_contract import Contract, Hex

SOCKET = Path(__file__).resolve().parents[1] / ".solvio" / "anndata.sock"
MAX_BYTES = 32 * 1024**2
Label = Annotated[str, Field(pattern=r"^[\w .()+%:-]{1,80}$")]
Version = Annotated[str, Field(pattern=r"^[0-9.]{1,32}$")]
ROLES = {
    "donor": {"donor", "subject", "patient", "participant", "individual"},
    "sample": {"sample", "specimen", "biosample"},
    "condition": {"condition", "group", "cohort", "treatment", "disease", "status"},
    "visit": {"visit", "time", "timepoint", "day", "week"},
}
ERRORS = {
    "measurement": "Choose a numeric measurement within the supported range.",
    "mapping": "Check that mapped fields exist, are distinct and contain values.",
    "groups": "Choose at most eight conditions and eight visits.",
    "invalid": "Invalid, unsupported or incomplete AnnData file.",
    "limit": "The dataset exceeds the inspection limits.",
    "label": "Unsupported field, layer or unit label.",
    "encoding": "Unsupported AnnData encoding.",
    "shape": "The matrix dimensions disagree with the annotation tables.",
}


class InspectionError(Exception):
    pass


class Environment(Contract):
    script: Hex
    lock: Hex
    python: Version
    h5py: Version
    numpy: Version


class Matrix(Contract):
    storage: Literal["dense", "csr", "csc"]
    units: Label | None


class FieldCounts(Contract):
    numeric: bool = False
    missing: int = Field(ge=0)
    distinct: int = Field(ge=0)
    units: Label | None


class Inventory(Contract):
    sha256: Hex
    observations: int = Field(gt=0, le=100_000)
    variables: int = Field(gt=0, le=100_000)
    X: Matrix | None
    layers: dict[Label, Matrix] = Field(max_length=16)
    fields: dict[Label, FieldCounts] = Field(max_length=64)

    def check(self, expected):
        if self.sha256 != expected or self.observations * len(self.fields) > 2_000_000:
            raise InspectionError("Unexpected input fingerprint or annotation dimensions.")
        for field in self.fields.values():
            present = self.observations - field.missing
            if not (0 <= field.distinct <= present) or bool(present) != bool(field.distinct):
                raise InspectionError("Inconsistent annotation counts.")


class Failure(Contract):
    error: str


def candidates(fields):
    # Keep every plausible mapping. A column name cannot establish a study design.
    result = {role: [] for role in ROLES}
    for name in fields:
        stem = re.sub(r"[ _.\-]", "", name.casefold()).removesuffix("id")
        for role, aliases in ROLES.items():
            if stem in aliases:
                result[role].append(name)
    return result


class Report(Contract):
    schema_id: Literal["solvio.anndata.inventory.v1"] = Field(alias="schema")
    image: Hex
    environment: Environment
    inventory: Inventory
    candidates: dict[str, list[Label]]

    def verified(self, expected):
        self.inventory.check(expected)
        if self.candidates != candidates(self.inventory.fields):
            raise InspectionError("Unexpected field suggestions.")
        return self.model_dump(by_alias=True, exclude_unset=True)


# A single bounded JSON line precedes the binary input only on the coverage route.
PLAN_BYTES = 4096


class Mapping(Contract):
    donor: Label
    sample: Label | Literal[""]
    condition: Label | Literal[""]
    visit: Label | Literal[""]


class SummaryMapping(Mapping):
    measurement: Label


class VisitPair(Contract):
    baseline: Label
    followup: Label


class CoveragePlan(Contract):
    operation: Literal[
        "anndata.coverage.v1", "anndata.donor_summary.v1", "anndata.paired_change.v1"
    ]
    pair: VisitPair | None = Field(default=None, exclude_if=lambda value: value is None)
    sha256: Hex
    image: Hex
    mapping: Mapping | SummaryMapping

    @model_validator(mode="after")
    def check_operation(self):
        if isinstance(self.mapping, SummaryMapping) != (self.operation != "anndata.coverage.v1"):
            raise ValueError
        if bool(self.pair) != (self.operation == "anndata.paired_change.v1"):
            raise ValueError
        if self.pair:
            check_labels([self.pair.baseline, self.pair.followup], self.mapping.visit)
        return self

    @classmethod
    def unpack(cls, request):
        end = request.find(b"\n", 0, PLAN_BYTES)
        if end < 1 or not 0 < len(request) - end - 1 <= MAX_BYTES:
            raise ValueError
        plan = cls.model_validate_json(request[:end])
        data = request[end + 1 :]
        selected = [name for name in plan.mapping.model_dump().values() if name]
        if (
            not (plan.mapping.condition or plan.mapping.visit)
            or len(set(selected)) != len(selected)
            or plan.sha256 != hashlib.sha256(data).hexdigest()
        ):
            raise ValueError
        return plan, data


Count = Annotated[int, Field(ge=0, le=100_000)]


class Counts(Contract):
    missing: Count
    distinct: Count


class Totals(Contract):
    observations: Count
    donor: Counts
    sample: Counts | None

    def check(self, mapping, parts=()):
        if bool(mapping.sample) != (self.sample is not None):
            raise ValueError
        if parts and self.observations != sum(p.observations for p in parts):
            raise ValueError
        for role in ("donor", "sample"):
            field = getattr(self, role)
            if field is None:
                continue
            present = self.observations - field.missing
            if not 0 <= field.distinct <= present or bool(present) != bool(field.distinct):
                raise ValueError
            if parts:
                rows = [getattr(p, role) for p in parts]
                sizes = [row.distinct for row in rows]
                if sum(row.missing for row in rows) != field.missing or not max(
                    sizes
                ) <= field.distinct <= sum(sizes):
                    raise ValueError


Finite = Annotated[float, Field(allow_inf_nan=False)]


class DonorStatistics(Contract):
    mean: Finite
    sd: Finite = Field(ge=0)
    q1: Finite
    median: Finite
    q3: Finite


class DonorSummary(Contract):
    donors: Count
    used: Count
    missing: Count
    statistics: DonorStatistics | None

    def check(self, counts):
        known = counts.observations - counts.donor.missing
        stats = self.statistics
        if (
            self.used > known
            or not known - self.used <= self.missing <= counts.observations - self.used
            or self.donors > min(self.used, counts.donor.distinct)
            or counts.donor.distinct - self.donors > known - self.used
            or bool(self.used) != bool(self.donors)
            or (self.donors >= 2) != bool(stats)
            or (stats and not stats.q1 <= stats.median <= stats.q3)
        ):
            raise ValueError


class Visit(Contract):
    visit: Label | None
    counts: Totals
    summary: DonorSummary | None = None


class PairedChange(Contract):
    both_visits: Count
    donors: Count
    statistics: DonorStatistics | None

    def check(self, group, pair):
        visits = {v.visit: v for v in group.visits}
        if pair.baseline not in visits or pair.followup not in visits:
            raise ValueError
        before, after = visits[pair.baseline], visits[pair.followup]
        a, b = before.counts.donor.distinct, after.counts.donor.distinct
        usable_a, usable_b = before.summary.donors, after.summary.donors
        stats = self.statistics
        if (
            not max(group.at_all_visits or 0, a + b - group.counts.donor.distinct)
            <= self.both_visits
            <= min(a, b)
            or (
                sum(v.visit is not None for v in group.visits) == 2
                and self.both_visits != group.at_all_visits
            )
            or not self.both_visits - (a - usable_a) - (b - usable_b)
            <= self.donors
            <= min(self.both_visits, usable_a, usable_b)
            or (self.donors >= 2) != bool(stats)
            or (stats and not stats.q1 <= stats.median <= stats.q3)
        ):
            raise ValueError


class Group(Contract):
    change: PairedChange | None = None
    condition: Label | None
    counts: Totals
    visits: list[Visit] = Field(min_length=1, max_length=9)
    at_all_visits: Count | None


def check_labels(labels, mapped):
    recorded = [value for value in labels if value is not None]
    if (
        bool(recorded) != bool(mapped)
        or len(recorded) > 8
        or len(set(labels)) != len(labels)
        or any(len(value) > 40 or value != value.strip() for value in recorded)
    ):
        raise ValueError


class Coverage(Contract):
    plan: CoveragePlan
    counts: Totals
    groups: list[Group] = Field(min_length=1, max_length=9)
    shared_donors: Count
    conflicting_samples: Count

    def verified(self, plan):
        if self.plan != plan or not self.counts.observations or not self.counts.donor.distinct:
            raise ValueError
        mapping = plan.mapping
        check_labels([g.condition for g in self.groups], mapping.condition)
        visits = [v.visit for v in self.groups[0].visits]
        check_labels(visits, mapping.visit)
        for group in self.groups:
            if not group.counts.observations or [v.visit for v in group.visits] != visits:
                raise ValueError
            for visit in group.visits:
                visit.counts.check(mapping)
                if isinstance(mapping, SummaryMapping) != (visit.summary is not None):
                    raise ValueError
                if visit.summary:
                    visit.summary.check(visit.counts)
            eligible = plan.pair is not None and (
                not mapping.condition or group.condition is not None
            )
            if eligible != (group.change is not None):
                raise ValueError
            if group.change:
                group.change.check(group, plan.pair)
            group.counts.check(mapping, [v.counts for v in group.visits])
            sizes = [v.counts.donor.distinct for v in group.visits if v.visit is not None]
            common = group.at_all_visits
            if len(sizes) < 2:
                if common is not None:
                    raise ValueError
            elif common is None or not sum(sizes) - (
                len(sizes) - 1
            ) * group.counts.donor.distinct <= common <= min(sizes):
                raise ValueError
        self.counts.check(mapping, [g.counts for g in self.groups])
        if (
            self.shared_donors > self.counts.donor.distinct
            or self.shared_donors * 2
            > sum(g.counts.donor.distinct for g in self.groups if g.condition is not None)
            or self.conflicting_samples > (self.counts.sample.distinct if self.counts.sample else 0)
        ):
            raise ValueError
        return self.model_dump(exclude_unset=True)
