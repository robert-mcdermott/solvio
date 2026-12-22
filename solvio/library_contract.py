"""Versioned file summary exchange. No filesystem paths or storage authority."""

import hashlib
import math
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .analysis_packages import BUNDLE
from .anndata_contract import Version
from .visit_contract import Contract, Hex, Value

MAX_SIZE = 256 << 20
Name = Annotated[str, Field(pattern=r"^[\w .()+%:/-]{1,100}$")]
Count = Annotated[int, Field(ge=0, le=64_000_000)]
Method = Literal["groups", "correlation", "regression"]
Format = Literal["xlsx", "hdf5", "parquet", "csv", "tsv", "csv.gz", "tsv.gz"]

ERRORS = {
    "formula": "The selected worksheet has formulas or errors. Upload a values-only export.",
    "workbook": "Use a plain XLSX workbook with visible sheets and no macros, links or embedded objects.",
    "sheet": "Name a visible worksheet. Inspect the workbook to list available sheets.",
    "groups": "Choose a group column with exactly two observed groups.",
    "key": "Use a shared key with unique, nonempty identifiers in both files.",
    "ambiguous": "Each requested measurement must belong to exactly one input. Select fields from both.",
    "align": "No matching identifiers or incompatible vector lengths. Check alignment.",
    "few": "Too few complete rows. Use at least four, two per group and at least two more than the number of predictors.",
    "variation": "The model has insufficient variation or nearly dependent predictors.",
    "perfect": "The fit is effectively perfect. Check for duplicated or derived columns before inferring uncertainty.",
    "limit": "Reader limits exceeded. Choose one numeric field or use a smaller dataset.",
    "label": "Use unique column or dataset names up to 100 characters with simple punctuation.",
    "link": "External, virtual and symbolic HDF5 links are unsupported.",
    "empty": "No datasets or observed values found.",
    "field": "Choose an exact column or absolute dataset path. Ask to inspect the file to see available names.",
    "numeric": "Choose a numeric column, vector or matrix with finite values in the supported range.",
    "invalid": "The reader could not validate the complete file. Check the format and encoding.",
}


class Input(Contract):
    format: Format
    sha256: Hex
    size: int = Field(gt=0, le=MAX_SIZE)
    sheet: Name | None = None

    @model_validator(mode="after")
    def valid_sheet(self):
        if self.format == "xlsx":
            if self.size > 32 << 20:
                raise ValueError("Workbook too large")
        elif self.sheet:
            raise ValueError("Sheet on non-workbook")
        return self


class Plan(Input):
    discover: bool = False
    field: Name | None
    method: Method | None = None
    predictors: list[Name] = Field(default_factory=list, max_length=5)
    key: Name | None = None
    other: Input | None = None

    @property
    def total(self):
        return self.size + (self.other.size if self.other else 0)

    @model_validator(mode="after")
    def compatible(self):
        if self.discover:
            if (
                self.field
                or self.sheet
                or self.method
                or self.predictors
                or self.total > MAX_SIZE
                or self.format == "hdf5"
                or (self.key and not self.other)
                or self.other
                and (self.other.format == "hdf5" or self.other.sheet)
            ):
                raise ValueError
            return self
        if self.method:
            if (
                not self.field
                or not self.predictors
                or self.method != "regression"
                and len(self.predictors) != 1
            ):
                raise ValueError
            names = [self.field, *self.predictors]
            if self.key in names or len(set(names)) != len(names):
                raise ValueError
        elif self.predictors or self.other:
            raise ValueError
        if bool(self.other) != bool(self.key) or self.total > MAX_SIZE:
            raise ValueError
        if self.other and "hdf5" in (self.format, self.other.format):
            raise ValueError
        return self


def script_hash():
    return hashlib.sha256(
        (BUNDLE / "library.py").read_bytes() + b"\0" + (BUNDLE / "stored.py").read_bytes()
    ).hexdigest()


class Environment(Contract):
    script: Hex
    lock: Hex
    h5py: Version
    numpy: Version
    pyarrow: Version

    def verify(self):
        if (
            script_hash() != self.script
            or hashlib.sha256((BUNDLE / "uv.lock").read_bytes()).hexdigest() != self.lock
        ):
            raise ValueError("Image and source differ.")


class Column(Contract):
    name: Name
    shape: list[Annotated[int, Field(ge=0, le=2**53 - 1)]] = Field(max_length=32)
    kind: Literal["numeric", "other", "column", "sheet"]


class Statistics(Contract):
    observed: int = Field(gt=0, le=64_000_000)
    missing: Count
    zeros: Count
    mean: Value
    sd: Annotated[float, Field(ge=0, le=2e100, allow_inf_nan=False)] | None
    edges: list[Value] = Field(min_length=2, max_length=9)
    bins: list[Count] = Field(min_length=1, max_length=8)


class Term(Contract):
    label: str = Field(min_length=1, max_length=100)
    value: Value
    low: Value
    high: Value

    @model_validator(mode="after")
    def bounds(self):
        if not self.low <= self.value <= self.high:
            raise ValueError
        return self


class Group(Contract):
    label: Name
    count: int = Field(ge=2, le=1000000)
    mean: Value


class Fit(Contract):
    used: int = Field(ge=4, le=1000000)
    missing: Count
    left_only: Count
    right_only: Count
    terms: list[Term] = Field(min_length=1, max_length=5)
    groups: list[Group] = Field(max_length=2)
    r2: float | None = Field(ge=0, le=1)
    intercept: Value | None = None

    def verify(self, plan):
        if not plan.other and (self.left_only or self.right_only):
            raise ValueError
        if plan.other and self.used + self.missing + max(self.left_only, self.right_only) > 100000:
            raise ValueError
        if len(self.terms) != len(plan.predictors):
            raise ValueError
        term = self.terms[0]
        if plan.method == "regression":
            if (
                self.r2 is None
                or self.intercept is None
                or self.groups
                or self.used <= len(self.terms) + 1
                or [t.label for t in self.terms] != plan.predictors
            ):
                raise ValueError
        elif self.intercept is not None or self.r2 is not None:
            raise ValueError
        elif plan.method == "groups":
            a, b = self.groups
            if (
                a.count + b.count != self.used
                or a.label >= b.label
                or term.label != f"{b.label} − {a.label}"
                or not math.isclose(b.mean - a.mean, term.value)
            ):
                raise ValueError
        elif self.groups or term.label != "Pearson r" or term.low < -1 or term.high > 1:
            raise ValueError


class ProfileColumn(Contract):
    name: Name
    missing: Count
    kind: Literal[
        "numeric", "binary", "binary_numeric", "identifier", "blocked_id", "constant", "other"
    ]


class TableProfile(Contract):
    source: Literal[0, 1]
    sheet: Name | None
    rows: int = Field(ge=0, le=1000000)
    columns: list[ProfileColumn] = Field(max_length=128)
    skipped: Literal["label", "formula"] | None = None


class Relationship(Contract):
    left: int = Field(ge=0)
    right: int = Field(ge=0)
    key: Name
    matched: int = Field(gt=0, le=100000)


class Discovery(Contract):
    tables: list[TableProfile] = Field(min_length=1, max_length=16)
    links: list[Relationship] = Field(max_length=128)

    def verify(self, plan):
        inputs = [plan, plan.other] if plan.other else [plan]
        if {t.source for t in self.tables} != set(range(len(inputs))) or sum(
            len(t.columns) for t in self.tables
        ) > 128:
            raise ValueError
        for i, spec in enumerate(inputs):
            group = [t for t in self.tables if t.source == i]
            if len(group) > 8 or len({t.sheet for t in group}) != len(group):
                raise ValueError
            for t in group:
                if (
                    bool(t.sheet) != (spec.format == "xlsx")
                    or bool(t.skipped) == bool(t.columns)
                    or t.skipped
                    and (t.rows or not t.sheet)
                    or plan.other
                    and t.rows > 100000
                    or len({c.name for c in t.columns}) != len(t.columns)
                    or any(c.missing > t.rows for c in t.columns)
                ):
                    raise ValueError
        seen = set()
        for link in self.links:
            pair = (link.left, link.right, link.key)
            if pair in seen or max(link.left, link.right) >= len(self.tables):
                raise ValueError
            seen.add(pair)
            for source, index in enumerate((link.left, link.right)):
                t = self.tables[index]
                if (
                    t.source != source
                    or t.rows < link.matched
                    or not any(
                        c.name == link.key and c.kind == "identifier" and not c.missing
                        for c in t.columns
                    )
                ):
                    raise ValueError


class Result(Contract):
    plan: Plan
    discovery: Discovery | None = None
    fields: list[Column] = Field(max_length=64)
    stats: Statistics | None
    fit: Fit | None = None

    def verify(self, plan):
        if plan != self.plan or len({c.name for c in self.fields}) != len(self.fields):
            raise ValueError
        if plan.discover:
            if not self.discovery or self.fields or self.stats or self.fit:
                raise ValueError
            self.discovery.verify(plan)
            return
        if self.discovery or not self.fields:
            raise ValueError
        if (
            plan.format == "xlsx"
            and not plan.field
            and not plan.sheet
            and all(c.kind == "sheet" and not c.shape for c in self.fields)
            and not self.stats
            and not self.fit
        ):
            return
        if plan.format != "hdf5" and any(
            len(c.shape) != 1 or c.shape != self.fields[0].shape for c in self.fields
        ):
            raise ValueError
        if plan.method:
            if (
                not self.fit
                or self.stats
                or [c.name for c in self.fields] != [plan.field, *plan.predictors]
                or any(c.shape != [self.fit.used + self.fit.missing] for c in self.fields)
            ):
                raise ValueError
            self.fit.verify(plan)
            return
        if self.fit:
            raise ValueError
        s = self.stats
        if plan.field is None:
            if s is not None:
                raise ValueError
            return
        col = self.fields[0]
        if (
            len(self.fields) != 1
            or col.name != plan.field
            or col.kind != "numeric"
            or len(col.shape) not in (1, 2)
            or s is None
        ):
            raise ValueError
        n = s.observed
        low, high = s.edges[0], s.edges[-1]
        if (
            n + s.missing != math.prod(col.shape)
            or n + s.missing > 64_000_000
            or sum(s.bins) != n
            or s.zeros > n
            or (n == 1) != (s.sd is None)
            or not low <= s.mean <= high
            or (s.zeros and not low <= 0 <= high)
            or not s.bins[0]
            or not s.bins[-1]
            or len(s.edges) != len(s.bins) + 1
        ):
            raise ValueError
        if low == high:
            if len(s.bins) != 1 or s.sd not in (None, 0) or s.zeros != (n if low == 0 else 0):
                raise ValueError
        elif (
            len(s.bins) != 8
            or any(a >= b for a, b in zip(s.edges[:-1], s.edges[1:], strict=True))
            or any(
                not math.isclose(x, low + (high - low) * (i / 8), abs_tol=(high - low) * 1e-12)
                for i, x in enumerate(s.edges)
            )
        ):
            raise ValueError


class Report(Contract):
    result: Result
    image: Hex
    environment: Environment

    def verify(self, plan):
        self.environment.verify()
        self.result.verify(plan)
