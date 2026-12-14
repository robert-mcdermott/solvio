"""Local, read-only preflight for public AnnData files. No web or model access."""

import argparse
import asyncio
import hashlib
import json
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from .analysis_packages import BUNDLE
from .podman_runner import Runner
from .visit_contract import Contract, Hex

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


class InspectionRunner(Runner):
    mode = "inspect"
    probe_action = "inspect-probe"

    async def inspect(self, data):
        if not 0 < len(data) <= MAX_BYTES:
            raise InspectionError("Choose a nonempty .h5ad file up to 32 MiB.")
        try:
            environment = Environment.model_validate_json(await self.container())
            for filename, expected in (
                ("h5ad.py", environment.script),
                ("uv.lock", environment.lock),
            ):
                if hashlib.sha256((BUNDLE / filename).read_bytes()).hexdigest() != expected:
                    raise InspectionError("Rebuild the analysis image for this checkout.")
            raw = await self.container(data)
            try:
                inventory = Inventory.model_validate_json(raw)
            except ValidationError:
                failure = Failure.model_validate_json(raw)
                raise InspectionError(ERRORS.get(failure.error, ERRORS["invalid"])) from None
        except (ValueError, RecursionError) as exc:
            raise InspectionError("Unexpected inspection response.") from exc
        inventory.check(hashlib.sha256(data).hexdigest())
        return {
            "schema": "solvio.anndata.inventory.v1",
            "image": self.image,
            "environment": environment.model_dump(),
            "inventory": inventory.model_dump(),
            "candidates": candidates(inventory.fields),
        }


def summary(report):
    data = report["inventory"]
    rows = data["observations"]
    lines = [
        f"AnnData   {rows:,} observations × {data['variables']:,} variables",
        f"SHA-256   {data['sha256']}",
    ]
    for name, matrix in [
        ("X", data["X"]),
        *[(f"layers/{k}", v) for k, v in data["layers"].items()],
    ]:
        if matrix is None:
            lines.append("X absent")
        else:
            lines.append(f"{name}   {matrix['storage']}   {matrix['units'] or 'units unknown'}")
    lines.extend(["", "Observation annotations"])
    for name, counts in data["fields"].items():
        present = rows - counts["missing"]
        repeats = present - counts["distinct"]
        unit = f" ({counts['units']})" if counts["units"] else ""
        lines.append(
            f"{name}{unit}   {counts['missing']:,} missing   "
            f"{counts['distinct']:,} distinct   {repeats:,} repeated"
        )
    if not data["fields"]:
        lines.append("No observation annotations recorded.")
    lines.extend(["", "Candidate fields for review"])
    for role, names in report["candidates"].items():
        lines.append(f"{role.title()}   {', '.join(names) or 'no match'}")
    lines.append(
        "Confirm the experimental unit. Observations and repeated IDs do not establish independent samples."
    )
    return "\n".join(lines)


def read_input(path):
    if (
        path.suffix.lower() != ".h5ad"
        or not path.is_file()
        or not 0 < path.stat().st_size <= MAX_BYTES
    ):
        raise InspectionError("Choose a nonempty .h5ad file up to 32 MiB.")
    with path.open("rb") as file:
        return file.read(MAX_BYTES + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="Public or synthetic .h5ad file")
    parser.add_argument("--connection", help="Rootless Podman connection")
    parser.add_argument("--image", required=True, help="Immutable local analysis image ID")
    parser.add_argument("--json", action="store_true", help="Print a versioned JSON inventory")
    args = parser.parse_args()
    try:
        runner = InspectionRunner(args.connection, args.image)
        report = asyncio.run(runner.inspect(read_input(args.file)))
    except InspectionError as exc:
        parser.error(str(exc))
    except (RuntimeError, OSError, ValueError):
        parser.error(
            "Inspection failed. Check the file, rootless Podman, image ID and resource limits."
        )
    print(json.dumps(report, indent=2, allow_nan=False) if args.json else summary(report))


if __name__ == "__main__":
    main()
