"""Opt-in local execution of the pinned synthetic comparison over a private socket."""

import asyncio
import csv
import fcntl
import json
import os
import re
import secrets
import signal
import tempfile
import time
from contextlib import suppress
from pathlib import Path
from typing import Annotated

from anyio import CancelScope
from fastapi import Header, HTTPException
from fastapi.responses import StreamingResponse

from benchmarks import differentialabundance_full as example
from solvio.pipeline_readiness import ENDPOINT, PROFILE, Ticket, reviewed_configuration
from solvio.visit_contract import Hex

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
            # The independent supervisor closes this generator on explicit cancellation.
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


def write(path, data):
    temp = path.with_name(path.name + ".tmp")
    with temp.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


def read(path, limit):
    if path.is_symlink():
        raise ValueError
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError
    return data


def metadata(run, instance):
    marker = USED / run
    if marker.is_symlink():
        raise ValueError
    info = json.loads(read(marker / "launch.json", 1024))
    if (
        not isinstance(info, dict)
        or info.get("run") != run
        or info.get("instance") != instance
        or info.get("profile") != PROFILE
        or not re.fullmatch(r"synthetic-[0-9a-f]{32}", info.get("directory", ""))
    ):
        raise ValueError
    folder = OUTPUT / info["directory"]
    if folder.is_symlink():
        raise ValueError
    return marker, folder, info


def occupied():
    if not USED.is_dir():
        return False
    with (USED / "active.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


async def spawn(run, java_home, connection):
    # The child has no HTTP pipes and owns Nextflow independently of the socket service.
    return await asyncio.create_subprocess_exec(
        "uv",
        "run",
        "--offline",
        "--no-sync",
        "-m",
        "deploy.nextflow.supervise",
        run,
        str(java_home),
        *([connection] if connection else []),
        cwd=example.da.ROOT,
        start_new_session=True,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )


async def watch(run, instance):
    # Observing an existing job must never start a process, even when a receipt is missing.
    try:
        marker, folder, info = metadata(run, instance)
        while True:
            if (marker / "cancel").exists():
                yield event(cancelled=True)
                return
            state = json.loads(read(marker / "state.json", 1024))
            if state["run"] != run or state["instance"] != instance:
                raise ValueError
            phase = state["phase"]
            if phase == "verified":
                raw = read(folder / "verified.json", 100000)
                if readiness.digest(raw) != state["sha256"]:
                    raise ValueError
                yield event(verifying=True)
                yield event(run=run, record=raw.decode())
                return
            if phase == "failed":
                yield event(failed=True)
                return
            if time.time() - state["time"] > 90 or phase not in ("queued", "running", "verifying"):
                raise ValueError
            if phase == "verifying":
                yield event(verifying=True)
            else:
                yield event(completed=state["completed"])
            await asyncio.sleep(2)
    except (KeyError, ValueError, TypeError, OSError):
        yield event(unavailable=True)


class Launcher:
    def __init__(self, java_home, connection):
        self.java_home = java_home
        self.connection = connection
        self.instance = secrets.token_hex(32)
        self.pending = None
        self.process = None

    def busy(self):
        return (
            self.pending is not None
            or (self.process is not None and self.process.returncode is None)
            or occupied()
        )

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
            or occupied()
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
        marker = USED / ticket.run
        folder = OUTPUT / ("synthetic-" + secrets.token_hex(16))
        try:
            Path(directory.name).rename(folder)
            write(marker / "directory", folder.name.encode())
            write(marker / "expected.json", json.dumps(staged[1], allow_nan=False).encode())
            write(
                marker / "launch.json",
                event(
                    run=ticket.run,
                    instance=self.instance,
                    profile=PROFILE,
                    directory=folder.name,
                    deadline=ticket.deadline,
                ),
            )
            write(
                marker / "state.json",
                event(
                    run=ticket.run,
                    instance=self.instance,
                    phase="queued",
                    completed=0,
                    time=time.time(),
                ),
            )
            self.process = await spawn(ticket.run, self.java_home, self.connection)
        finally:
            directory.cleanup()
        return StreamingResponse(
            watch(ticket.run, self.instance), media_type="application/x-ndjson"
        )

    async def follow(self, run: Hex, x_instance: Annotated[Hex, Header()]):
        try:
            metadata(run, x_instance)
        except (KeyError, ValueError, TypeError, OSError):
            raise HTTPException(404) from None
        return StreamingResponse(watch(run, x_instance), media_type="application/x-ndjson")

    async def cancel(self, run: Hex, x_instance: Annotated[Hex, Header()]):
        try:
            marker, _, _ = metadata(run, x_instance)
            (marker / "cancel").touch()
        except (KeyError, ValueError, TypeError, OSError):
            raise HTTPException(404) from None
        return {"requested": True}
