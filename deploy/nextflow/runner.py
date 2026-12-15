"""Private, single-launch Podman service for the synthetic Week 8 workflow."""

import argparse
import asyncio
import json
import uuid

from anyio import CancelScope
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse

from solvio.pipeline_contract import ENDPOINT, Profile, Result, Ticket, fingerprint, manifest
from solvio.podman_limits import SLURM_LIMITS
from solvio.podman_runner import BootstrapRunner, command, serve_private

from . import rehearse, results, spec


async def prepare(connection, image):
    # Preparation happens at operator startup only, never on a chat request.
    runner = BootstrapRunner(connection, image)
    await runner.prepare()
    if "environment" not in runner.profile:
        raise ValueError("Use the Seaborn figure image")
    plan = manifest()
    workflow, files = rehearse.build(runner, download=False)
    scheduler, extra = rehearse.add_scheduler(runner.engine, workflow, download=False)
    if (
        files | extra
        != {
            k.removeprefix("nextflow/"): v
            for k, v in plan["sources"].items()
            if not k.startswith("analysis/")
        }
        or plan != manifest()
    ):
        raise ValueError("The workflow changed during preparation")
    profile = Profile(
        instance=uuid.uuid4().hex,
        digest=fingerprint(plan),
        architecture=runner.profile["architecture"],
        image=scheduler,
        workflow=workflow,
        reference=runner.image,
        limits=SLURM_LIMITS,
    )
    return profile, runner


async def workflow(engine, image):
    name = "solvio-pipeline-" + uuid.uuid4().hex
    try:
        await command([*engine, "network", "create", "--internal", "--disable-dns", name])
        raw = await command(
            [*engine, "run", *SLURM_LIMITS, "--network=" + name, "--name", name, image],
            timeout=135,
            limit=250000,
        )
        return json.loads(raw)
    finally:
        # A worker can close the stream while Podman is still computing.
        with CancelScope(shield=True):
            try:
                await command([*engine, "rm", "--force", "--ignore", name], timeout=20)
            finally:
                await command([*engine, "network", "rm", name], timeout=20)


async def run(profile, runner):
    yield b'{"stage":"checking"}\n'
    await runner.check()
    identity = profile.verify(fingerprint(manifest()))
    if runner.image != profile.reference:
        raise ValueError("Runner changed")
    job = spec.reference_job(runner.profile["profile"])
    yield b'{"stage":"workflow"}\n'
    report = await workflow(runner.engine, profile.image)
    results.verify_tasks(report)
    if report["scheduler"]["version"] != "slurm " + spec.SLURM_VERSION:
        raise ValueError("Slurm version changed")
    yield b'{"stage":"reference"}\n'
    reference = await runner.execute(job)
    png, _ = rehearse.compare(report, reference, job)
    result = Result(
        **reference.model_dump(),
        profile=identity,
        sha256=spec.sha(png),
        session=report["session"],
        jobs=[job["JobId"] for job in report["scheduler"]["jobs"]],
    ).checked(identity)
    yield (result.model_dump_json() + "\n").encode()


def service(profile, runner):
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    used = False

    @app.get("/")
    async def description():
        if used:
            raise HTTPException(409)
        return profile

    @app.post("/")
    async def launch(ticket: Ticket):
        nonlocal used
        # One event loop, no await between checking the ticket and consuming the slot.
        if (
            used
            or ticket.digest != profile.digest
            or ticket.profile != fingerprint(profile.model_dump())
        ):
            raise HTTPException(409)
        used = True
        return StreamingResponse(run(profile, runner), media_type="application/x-ndjson")

    return app


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection")
    parser.add_argument("--image", required=True, help="Immutable local Seaborn figure image ID")
    args = parser.parse_args()
    profile, runner = await prepare(args.connection, args.image)
    print("Ready for one synthetic workflow. Slurm image", profile.image, flush=True)
    await serve_private(ENDPOINT, lambda: service(profile, runner))


if __name__ == "__main__":
    asyncio.run(main())
