"""Private Nextflow runner for approved project measurements."""

import argparse
import asyncio
import base64
import json
import uuid

from anyio import CancelScope

from solvio.measurement_contract import (
    CONTAINER_LIMITS,
    ENDPOINT,
    Offer,
    Result,
    Submission,
    method,
    sources,
)
from solvio.podman_runner import BootstrapRunner, command, serve_private

from . import rehearse, spec
from .runner import serial_service


async def prepare(connection, image):
    runner = BootstrapRunner(connection, image)
    await runner.prepare()
    if "environment" not in runner.profile:
        raise ValueError("Use a Seaborn figure image")
    digest = method()
    base, _ = rehearse.build(runner, download=False)
    built = rehearse.build_image(runner.engine, "BASE=" + base, sources())
    if method() != digest:
        raise ValueError("Workflow changed during build")
    return Offer(
        digest=digest, instance=uuid.uuid4().hex, image=built, reference=runner.profile["profile"]
    ), runner


async def run(offer, runner, ticket):
    if offer.verify(method()) != ticket.profile:
        raise ValueError
    job = ticket.reference(offer)
    job.rows()
    await runner.check()
    name = "solvio-measure-" + uuid.uuid4().hex
    yield b'{"stage":"workflow"}\n'
    try:
        raw = await command(
            [*runner.engine, "run", *CONTAINER_LIMITS, "--name", name, offer.image],
            job.data.encode(),
            timeout=130,
            limit=200000,
        )
    finally:
        with CancelScope(shield=True):
            await command([*runner.engine, "rm", "--ignore", "--force", name], timeout=20)
    report = json.loads(raw)
    yield b'{"stage":"reference"}\n'
    reference = await runner.execute(job)
    if (
        report["summary"] != reference.model_dump(mode="json", exclude={"histogram"})
        or report["histogram"] != reference.histogram
    ):
        raise ValueError("Nextflow and reference outputs disagree")
    result = Result(
        **reference.model_dump(),
        profile=ticket.profile,
        input=ticket.input,
        tasks=2,
        sha256=spec.sha(base64.b64decode(reference.histogram)),
        session=report["session"],
    )
    yield (result.checked(ticket, offer).model_dump_json() + "\n").encode()


def service(offer, runner, max_runs):
    return serial_service(
        offer, max_runs, Submission, lambda accepted, ticket: run(accepted, runner, ticket)
    )


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection")
    parser.add_argument("--image", required=True)
    parser.add_argument("--max-runs", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.max_runs <= 100:
        parser.error("Choose 1–100 attempts")
    offer, runner = await prepare(args.connection, args.image)
    print("Project measurements ready", offer.image, flush=True)
    await serve_private(ENDPOINT, lambda: service(offer, runner, args.max_runs))


if __name__ == "__main__":
    asyncio.run(main())
