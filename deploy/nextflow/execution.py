"""Opt-in local execution of the pinned synthetic comparison over a private socket."""

import asyncio
import csv
import json
import os
import secrets
import signal
import tempfile
import time
from contextlib import aclosing, suppress
from pathlib import Path

from anyio import CancelScope
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from benchmarks import differentialabundance_full as example
from solvio.pipeline_readiness import ENDPOINT, PROFILE, Ticket, reviewed_configuration

from . import readiness

OUTPUT = example.da.ROOT / "output" / "differentialabundance"
USED = ENDPOINT.parent / "pipeline-launches"


def local_spec():
    # Rebuild the profile from our trusted checkout, never from chat arguments.
    source = example.da.ROOT / "solvio/examples/differentialabundance/verified.json"
    data = source.read_bytes()
    config = reviewed_configuration(json.loads(data), readiness.digest(data))
    if config["images"] != example.TASK_IMAGES:
        raise ValueError
    return dict(
        configuration=config,
        fingerprint=PROFILE,
        execution="review-only",
        resources={"cpusPerTask": 1, "parallelTasks": 1, "memoryGiBPerTask": 2},
    )


def completed(folder):
    paths = list((folder / "out/pipeline_info").glob("execution_trace_*.txt"))
    if not paths:
        return 0
    with paths[0].open() as stream:
        return sum(
            1
            for row in csv.DictReader(stream, delimiter="\t")
            if row.get("status") == "COMPLETED"
            and row.get("exit") == "0"
            and row.get("container") in example.TASK_IMAGES.values()
        )


def event(**data):
    return (json.dumps(data, allow_nan=False) + "\n").encode()


async def workflow(folder, java_home, connection):
    # Run only the staged Nextflow distribution. Keep its logs local.
    with (folder / "console.log").open("xb") as log:
        process = await asyncio.create_subprocess_exec(
            *example.workflow_command(),
            cwd=folder,
            env=example.workflow_environment(folder, java_home, connection),
            stdout=log,
            stderr=asyncio.subprocess.STDOUT,
            stdin=asyncio.subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            while process.returncode is None:
                yield event(completed=completed(folder))
                with suppress(TimeoutError):
                    await asyncio.wait_for(process.wait(), 5)
            if process.returncode:
                raise ValueError("Workflow failed")
        finally:
            # Closing the worker stream also stops the local process group.
            with CancelScope(shield=True):
                if process.returncode is None:
                    with suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGTERM)
                    try:
                        await asyncio.wait_for(process.wait(), 10)
                    except TimeoutError:
                        with suppress(ProcessLookupError):
                            os.killpg(process.pid, signal.SIGKILL)
                        await process.wait()


class Launcher:
    def __init__(self, java_home, connection):
        self.java_home = java_home
        self.connection = connection
        self.instance = secrets.token_hex(32)
        self.pending = None
        self.running = False

    def busy(self):
        return self.running or self.pending is not None

    def discard(self, challenge):
        if self.pending and self.pending[0] == challenge:
            _, _, directory, _ = self.pending
            self.pending = None
            directory.cleanup()

    async def prepare(self, challenge, profile):
        if profile != PROFILE or self.busy():
            raise HTTPException(409)
        OUTPUT.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory = tempfile.TemporaryDirectory(prefix="staging-", dir=OUTPUT)
        folder = Path(directory.name)
        staged = []

        def prepare_inputs():
            assets, inputs, expected = readiness.stage(folder)
            staged.extend([inputs, expected])
            return assets

        try:
            observation = await readiness.observe(
                challenge, self.java_home, self.connection, staging=prepare_inputs
            )
            if observation.assess(local_spec())["status"] == "passed":
                observation.instance = self.instance
                self.pending = (challenge, time.monotonic() + 15, directory, staged)
                asyncio.get_running_loop().call_later(15, self.discard, challenge)
            return observation
        finally:
            if not self.pending:
                directory.cleanup()

    async def submit(self, ticket: Ticket):
        if (
            not self.pending
            or self.running
            or ticket.instance != self.instance
            or ticket.profile != PROFILE
            or not time.time() < ticket.deadline <= time.time() + 120
        ):
            raise HTTPException(409)
        challenge, expires, directory, staged = self.pending
        if challenge != ticket.challenge or time.monotonic() >= expires:
            raise HTTPException(409)
        # No await between checking the reservation and consuming it. The marker
        # survives crashes, lost responses and restarts of the private service.
        USED.mkdir(mode=0o700, exist_ok=True)
        try:
            (USED / ticket.run).mkdir(mode=0o700)
        except FileExistsError:
            self.discard(challenge)
            raise HTTPException(409) from None
        self.pending = None
        self.running = True
        return StreamingResponse(
            self.stream(ticket, directory, staged), media_type="application/x-ndjson"
        )

    async def stream(self, ticket, directory, staged):
        try:
            folder = OUTPUT / ("synthetic-" + secrets.token_hex(16))
            Path(directory.name).rename(folder)
            (USED / ticket.run / "directory").write_text(folder.name)
            if time.time() >= ticket.deadline:
                raise ValueError
            async with asyncio.timeout(5400):
                async with aclosing(workflow(folder, self.java_home, self.connection)) as lines:
                    async for line in lines:
                        yield line
                yield event(verifying=True)
                report = await asyncio.to_thread(
                    example.check_run, folder, *staged, self.connection
                )
                raw = json.dumps(report, indent=2, allow_nan=False) + "\n"
                (folder / "verified.json").write_text(raw)
                yield event(run=ticket.run, record=raw)
        except Exception:
            yield event(failed=True)
        finally:
            self.running = False
            directory.cleanup()
