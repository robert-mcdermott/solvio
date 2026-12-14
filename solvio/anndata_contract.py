"""Bounded inventory shared by the local inspector and the web bridge."""

import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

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
        return self.model_dump(by_alias=True)
