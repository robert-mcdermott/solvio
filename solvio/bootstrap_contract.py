"""Closed input and result formats for approved bootstrap analyses."""

import base64
import struct
from pathlib import Path
from statistics import fmean, median
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, field_validator, model_validator

from .generated_contract import MODEL_BYTES, AdjustedSettings, ExploreSettings, GeneratedSettings
from .visit_contract import SOCKET, Column, Contract, Hex, RunKey, Value, digest

BOOTSTRAP_SOCKET = SOCKET.with_name("bootstrap.sock")
TEMPLATE = Path(__file__).resolve().parents[1] / "deploy" / "analysis" / "bootstrap.py"
Rows = TypeAdapter(
    Annotated[
        list[Annotated[list[Value | None], Field(min_length=1, max_length=2)]],
        Field(min_length=2, max_length=10000),
    ]
)
Number = Annotated[float, Field(allow_inf_nan=False)]


def program(operation, seed):
    return TEMPLATE.read_text().replace('"bootstrap_mean", 42)', f'"{operation}", {seed})')


class Settings(Contract):
    table: Hex
    x: Column
    y: Column | None
    operation: Literal["bootstrap_mean", "bootstrap_median", "paired_change"]
    missing: Literal["common", "blank"]
    seed: int = Field(ge=0, le=4294967295)
    unit: str = Field(min_length=1, max_length=50)
    script: Hex
    included: int = Field(ge=2, le=2000)
    excluded: int = Field(ge=0, le=9998)

    @model_validator(mode="after")
    def check(self):
        if (self.operation == "paired_change") != (self.y is not None) or self.x == self.y:
            raise ValueError("Choose distinct paired columns or one measurement.")
        if (
            not self.unit.strip()
            or not self.unit.isprintable()
            or self.included + self.excluded > 10000
        ):
            raise ValueError("Check the unit and row counts.")
        if digest(program(self.operation, self.seed)) != self.script:
            raise ValueError("The template changed.")
        return self


class Review(Contract):
    sha256: Hex
    selection: Settings


class BootstrapJob(Review):
    selection: Settings | GeneratedSettings | ExploreSettings | AdjustedSettings
    key: RunKey
    retry_of: RunKey | None = None
    profile: Hex
    data: str = Field(max_length=MODEL_BYTES)

    @model_validator(mode="after")
    def check_input_size(self):
        if len(self.data) > 1_800_000 and not isinstance(self.selection, AdjustedSettings):
            raise ValueError("Only adjusted project runs accept larger inputs.")
        if len(self.data) > 240000 and not (
            isinstance(self.selection, ExploreSettings | AdjustedSettings)
            and self.selection.verify_r
        ):
            raise ValueError("Large inputs require a verified analysis.")
        return self

    def rows(self):
        if digest(self.data) != self.sha256:
            raise ValueError("Input changed.")
        if isinstance(self.selection, GeneratedSettings | ExploreSettings | AdjustedSettings):
            return self.selection.rows(self.data)
        rows = Rows.validate_json(self.data, strict=True)
        s = self.selection
        if (
            len(rows) != s.included + s.excluded
            or any(len(row) != (2 if s.y is not None else 1) for row in rows)
            or any(None in row and any(v is not None for v in row) for row in rows)
            or sum(None not in row for row in rows) != s.included
        ):
            raise ValueError("Unexpected row shape or coverage.")
        return rows

    def metadata(self):
        self.rows()
        return self.selection.included, self.selection.model_dump()


class BootstrapResult(Contract):
    included: int
    excluded: int
    estimate: Number
    interval95: tuple[Number, Number] | None

    def verify(self, selection, rows):
        values = [
            row[0] if selection.y is None else row[1] - row[0] for row in rows if None not in row
        ]
        statistic = median if selection.operation == "bootstrap_median" else fmean
        if (
            self.included != len(values)
            or self.excluded != len(rows) - len(values)
            or self.estimate != statistic(values)
        ):
            raise ValueError("Estimate or counts disagree with the selected rows.")
        if self.interval95 is not None:
            low, high = self.interval95
            if not min(values) <= low < high <= max(values):
                raise ValueError("Invalid interval.")
        return self


class FigureResult(BootstrapResult):
    histogram: str = Field(max_length=180000)

    @field_validator("histogram")
    @classmethod
    def validate_png(cls, value):
        png = base64.b64decode(value, validate=True)
        if not png.startswith(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", 1800, 900)
        ) or not png.endswith(b"IEND\xaeB`\x82"):
            raise ValueError("Expected an 1800 by 900 pixel PNG")
        return value
