"""Local, read-only preflight for public AnnData files. No web or model access."""

import argparse
import asyncio
import contextlib
import hashlib
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from pydantic import ValidationError

from .analysis_packages import BUNDLE
from .anndata_contract import (
    ERRORS,
    MAX_BYTES,
    PLAN_BYTES,
    SOCKET,
    Coverage,
    CoveragePlan,
    Environment,
    Failure,
    InspectionError,
    Inventory,
    candidates,
)
from .library_runner import add_reader
from .podman_runner import Runner, serve_private


class InspectionRunner(Runner):
    mode = "inspect"
    probe_action = "inspect-probe"

    async def prepare(self):
        try:
            environment = Environment.model_validate_json(await self.container())
        except ValueError as exc:
            raise InspectionError("Unexpected inspection environment.") from exc
        for filename, expected in (("h5ad.py", environment.script), ("uv.lock", environment.lock)):
            if hashlib.sha256((BUNDLE / filename).read_bytes()).hexdigest() != expected:
                raise InspectionError("Rebuild the analysis image for this checkout.")
        return environment

    async def inspect(self, data, plan=None):
        if not 0 < len(data) <= MAX_BYTES:
            raise InspectionError("Choose a nonempty .h5ad file up to 32 MiB.")
        try:
            environment = await self.prepare()
            if plan and (
                plan.image != self.image or plan.sha256 != hashlib.sha256(data).hexdigest()
            ):
                raise InspectionError("The file or runner changed.")
            header = plan.model_dump_json() if plan else "null"
            raw = await self.container(header.encode() + b"\n" + data)
            try:
                if plan:
                    return Coverage.model_validate_json(raw).verified(plan)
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
            "inventory": inventory.model_dump(exclude_unset=True),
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


def inspection_service(runner):
    # Files are transient. Do not spool them to the analysis job database.
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    add_reader(app, runner)

    @app.post("/coverage")
    @app.post("/")
    async def inspect(request: Request):
        if runner.guard.locked():
            raise HTTPException(429)
        async with runner.guard:
            grouped = request.url.path == "/coverage"
            limit = MAX_BYTES + PLAN_BYTES if grouped else MAX_BYTES
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or len(length) > 8 or not 0 < int(length) <= limit:
                raise HTTPException(413)
            data = bytearray()
            async with asyncio.timeout(30):
                async for chunk in request.stream():
                    if len(data) + len(chunk) > int(length):
                        raise HTTPException(413)
                    data.extend(chunk)
            if len(data) != int(length):
                raise HTTPException(400)
            try:
                if grouped:
                    plan, file = CoveragePlan.unpack(bytes(data))
                    if plan.image != runner.image:
                        raise HTTPException(409)
                    return await runner.inspect(file, plan)
                return await runner.inspect(bytes(data))
            except InspectionError as exc:
                if str(exc) in ERRORS.values():
                    raise HTTPException(422, detail=str(exc)) from None
                raise HTTPException(502) from None
            except (OSError, RuntimeError, ValueError):
                raise HTTPException(502) from None

    return app


async def serve(runner):
    await runner.prepare()
    await serve_private(SOCKET, lambda: inspection_service(runner))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, nargs="?", help="Public or synthetic .h5ad file")
    parser.add_argument("--connection", help="Rootless Podman connection")
    parser.add_argument("--image", required=True, help="Immutable local analysis image ID")
    parser.add_argument("--json", action="store_true", help="Print a versioned JSON inventory")
    parser.add_argument(
        "--serve", action="store_true", help="Listen on the private Data Chat socket"
    )
    args = parser.parse_args()
    if args.serve == bool(args.file) or (args.serve and args.json):
        parser.error("Choose a file or --serve. Use --json only with a file.")
    try:
        runner = InspectionRunner(args.connection, args.image)
        if args.serve:
            with contextlib.suppress(KeyboardInterrupt):
                asyncio.run(serve(runner))
            return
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
