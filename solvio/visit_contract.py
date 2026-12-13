"""The only exchange supported by the single-user repeated visits pilot."""

import hashlib
import math
from collections import defaultdict
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

SOCKET = Path(__file__).resolve().parents[1] / ".solvio" / "visits.sock"
RunKey = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Hex = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Value = Annotated[float, Field(allow_inf_nan=False, ge=-1e100, le=1e100)]
Index = Annotated[int, Field(ge=1, le=2000)]
Coefficient = Annotated[float, Field(allow_inf_nan=False, ge=-1, le=1)] | None
Rows = TypeAdapter(
    Annotated[list[tuple[Index, Value, Value]], Field(min_length=3, max_length=2000)]
)


def digest(value: str):
    return hashlib.sha256(value.encode()).hexdigest()


class Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Job(Contract):
    profile: Hex
    sha256: Hex
    data: str = Field(max_length=160000)

    def rows(self):
        if self.sha256 != digest(self.data):
            raise ValueError
        rows = Rows.validate_json(self.data, strict=True)
        ids = {row[0] for row in rows}
        if not 2 <= len(ids) < len(rows) or ids != set(range(1, len(ids) + 1)):
            raise ValueError
        return rows


Column = Annotated[int, Field(ge=0, lt=100)]


class Selection(Contract):
    table: Hex
    x: Column
    y: Column
    participant: Column
    missing: Literal["blank", "common"]
    unit: str = Field(max_length=40)
    yUnit: str = Field(max_length=40)


class Submission(Job):
    key: str = Field(pattern=r"^[0-9a-f]{32}$")
    selection: Selection

    def metadata(self):
        return len(self.rows()), self.selection.model_dump()

    def rows(self):
        s = self.selection
        if len({s.x, s.y, s.participant}) != 3:
            raise ValueError
        return super().rows()


class Result(Contract):
    means: list[tuple[Index, Index, Value, Value]] = Field(min_length=2, max_length=1999)
    pooled: tuple[Coefficient, Coefficient]
    participants: tuple[Coefficient, Coefficient]

    def verify(self, rows):
        groups = defaultdict(list)
        for who, x, y in rows:
            groups[who].append((x, y))
        if len(groups) != len(self.means):
            raise ValueError
        for index, (who, count, x, y) in enumerate(self.means, start=1):
            pairs = groups[index]
            if index != who or len(pairs) != count:
                raise ValueError
            if any(
                math.fsum(axis) / count != mean
                for axis, mean in zip(zip(*pairs, strict=True), (x, y), strict=True)
            ):
                raise ValueError
        return self
