"""Versioned file summary exchange. No filesystem paths or storage authority."""

import hashlib
import math
from typing import Annotated, Literal

from pydantic import Field

from .analysis_packages import BUNDLE
from .anndata_contract import Version
from .visit_contract import Contract, Hex, Value

MAX_SIZE = 256 << 20
Name = Annotated[str, Field(pattern=r"^[\w .()+%:/-]{1,100}$")]
Count = Annotated[int, Field(ge=0, le=64_000_000)]
Format = Literal["hdf5", "parquet", "csv", "tsv", "csv.gz", "tsv.gz"]

ERRORS = {
    "limit": "Reader limits exceeded. Choose one numeric field or use a smaller dataset.",
    "label": "Use unique column or dataset names up to 100 characters with simple punctuation.",
    "link": "External, virtual and symbolic HDF5 links are unsupported.",
    "empty": "No datasets or observed values found.",
    "field": "Choose an exact column or absolute dataset path. Ask to inspect the file to see available names.",
    "numeric": "Choose a numeric column, vector or matrix with finite values in the supported range.",
    "invalid": "The reader could not validate the complete file. Check the format and encoding.",
}


class Plan(Contract):
    format: Format
    sha256: Hex
    size: int = Field(gt=0, le=MAX_SIZE)
    field: Name | None


class Environment(Contract):
    script: Hex
    lock: Hex
    h5py: Version
    numpy: Version
    pyarrow: Version

    def verify(self):
        for name, expected in (("library.py", self.script), ("uv.lock", self.lock)):
            if hashlib.sha256((BUNDLE / name).read_bytes()).hexdigest() != expected:
                raise ValueError("Image and source differ.")


class Column(Contract):
    name: Name
    shape: list[Annotated[int, Field(ge=0, le=2**53 - 1)]] = Field(max_length=32)
    kind: Literal["numeric", "other", "column"]


class Statistics(Contract):
    observed: int = Field(gt=0, le=64_000_000)
    missing: Count
    zeros: Count
    mean: Value
    sd: Annotated[float, Field(ge=0, le=2e100, allow_inf_nan=False)] | None
    edges: list[Value] = Field(min_length=2, max_length=9)
    bins: list[Count] = Field(min_length=1, max_length=8)


class Result(Contract):
    plan: Plan
    fields: list[Column] = Field(min_length=1, max_length=64)
    stats: Statistics | None

    def verify(self, plan):
        if plan != self.plan or len({c.name for c in self.fields}) != len(self.fields):
            raise ValueError
        if plan.format != "hdf5" and any(
            len(c.shape) != 1 or c.shape != self.fields[0].shape for c in self.fields
        ):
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
