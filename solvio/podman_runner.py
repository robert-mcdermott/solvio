"""Single-user development runner. No Django, database or model client."""

import argparse
import asyncio
import contextlib
import json
import os
import re
import uuid

import uvicorn
from fastapi import HTTPException

from .analysis_packages import BUNDLE, SEABORN, specification
from .bootstrap_contract import (
    BOOTSTRAP_SOCKET,
    TEMPLATE,
    BootstrapJob,
    BootstrapResult,
    FigureResult,
)
from .docker_runtime import ENTRY, EXTRA_LIMITS, Docker
from .generated_contract import (
    GENERATOR,
    AdjustedResult,
    AdjustedSettings,
    ExploreResult,
    ExploreSettings,
    GeneratedResult,
    GeneratedSettings,
    supports_alternatives,
    supports_r,
)
from .podman_limits import COMMON_LIMITS, LIMITS
from .scatter_contract import SCATTER_SOCKET, ScatterJob, ScatterResult
from .visit_contract import SOCKET, Result, Submission, digest
from .visit_jobs import HISTOGRAM_PIPELINE, service

DOCKER_LIMITS = [*COMMON_LIMITS, *EXTRA_LIMITS]


async def bounded(stream, maximum):
    output = bytearray()
    while chunk := await stream.read(8192):
        output.extend(chunk)
        if len(output) > maximum:
            raise ValueError("Output limit exceeded")
    return bytes(output)


async def command(args, data=b"", timeout=10, limit=192000, *, env=None):
    process = await asyncio.create_subprocess_exec(
        *args,
        env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(timeout):
            if hasattr(data, "__aiter__"):
                async for chunk in data:
                    process.stdin.write(chunk)
                    await process.stdin.drain()
            else:
                process.stdin.write(data)
                await process.stdin.drain()
            process.stdin.close()
            output = await bounded(process.stdout, limit)
            if await process.wait():
                raise RuntimeError("Container command failed")
            return output
    finally:
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.communicate()


class Runner:
    mode = "visits"
    probe_action = "probe"
    limits = LIMITS
    command_timeout = 25

    def __init__(self, connection, image, *, docker_socket=None):
        if not re.fullmatch("[0-9a-f]{64}", image):
            raise ValueError("Supply an immutable local image ID")
        if connection is not None and docker_socket is not None:
            raise ValueError("Choose one container engine")
        self.docker = Docker(docker_socket, image) if docker_socket is not None else None
        self.image = image
        self.connection = connection
        self.engine = ["podman"] + (["--connection", connection] if connection else [])
        self.guard = asyncio.Lock()

    async def check(self):
        if self.docker:
            return await self.docker.check(command)
        info = await command(
            [*self.engine, "info", "--format", "{{json .Host.Security}} {{.Host.CgroupsVersion}}"]
        )
        security, version = info.decode().strip().rsplit(" ", 1)
        host = json.loads(security)
        if not (host["rootless"] and host["seccompEnabled"] and version == "v2"):
            raise RuntimeError("Require rootless Podman with seccomp and cgroups v2")

    async def container(self, data=None):
        await self.check()
        name = f"solvio-{self.mode}-" + uuid.uuid4().hex
        action = (
            [self.probe_action] if data is None else [] if self.mode == "visits" else [self.mode]
        )
        if self.docker:
            return await self.docker.run(command, DOCKER_LIMITS, name, action, data or b"")
        args = [*self.engine, "run", *self.limits, "--name", name, self.image, *action]
        try:
            return await command(args, data or b"", timeout=self.command_timeout)
        except BaseException:
            # The engine timeout also covers host or client failure.
            await command([*self.engine, "rm", "--ignore", "--force", name])
            raise

    async def prepare(self):
        meta = json.loads(await self.container())
        self.script = digest(meta["code"])
        if self.script != digest((BUNDLE / "visits.py").read_text()) or meta["lock"] != digest(
            (BUNDLE / "uv.lock").read_text()
        ):
            raise RuntimeError("Rebuild the runner image for this checkout")
        if "environment" in meta:
            spec = meta["environment"]
            if (
                self.mode != "bootstrap"
                or spec != specification(spec["base"], meta["architecture"], meta["python"])
                or meta.get("histogram") != spec["files"]["histogram.py"]
                or meta["libraries"].get(SEABORN.name) != SEABORN.version
            ):
                raise RuntimeError("Rebuild the figure environment for the bootstrap runner")
        if self.mode == "bootstrap":
            if meta.get("bootstrap") != digest(TEMPLATE.read_text()):
                raise RuntimeError("Rebuild the bootstrap image for this checkout")
            del meta["code"]
        else:
            meta.pop("bootstrap", None)
        if self.mode == "scatter":
            if meta.get("scatter") != digest((BUNDLE / "scatter.py").read_text()):
                raise RuntimeError("Rebuild the scatter runner image for this checkout")
            del meta["code"]
        info = {**meta, "image": self.image, "limits": LIMITS, "mode": self.mode}
        if self.docker:
            info.update(engine="docker", limits=DOCKER_LIMITS, entry=ENTRY)
        else:
            info["engine"] = "podman"
        if self.mode == "visits":
            info["script"] = self.script
            info.pop("mode")
            info.pop("scatter", None)
        if "environment" in info:
            info["pipeline"] = HISTOGRAM_PIPELINE
        self.profile = {**info, "profile": digest(json.dumps(info, sort_keys=True))}

    async def execute(self, job):
        if job.profile != self.profile["profile"]:
            raise HTTPException(409)
        rows = job.rows()
        if self.guard.locked():
            raise HTTPException(429)
        async with self.guard:
            data = json.dumps({"rows": rows, "script": self.script}, allow_nan=False).encode()
            output = await self.container(data)
            return Result.model_validate_json(output).verify(rows)


class ScatterRunner(Runner):
    mode = "scatter"

    async def execute(self, job):
        if job.profile != self.profile["profile"]:
            raise HTTPException(409)
        job.metadata()
        async with self.guard:
            data = job.model_dump_json(include={"code", "sha256"}).encode()
            output = await self.container(data)
            return ScatterResult.model_validate_json(output).verify(job)


class BootstrapRunner(Runner):
    mode = "bootstrap"

    async def execute(self, job, *, checkpoint=None, save=None):
        if job.profile != self.profile["profile"]:
            raise HTTPException(409)
        rows = job.rows()
        s = job.selection
        if isinstance(s, GeneratedSettings | ExploreSettings | AdjustedSettings):
            if (
                self.profile.get("generator") != digest(GENERATOR.read_text())
                or "environment" in self.profile
                or (s.verify_r and not supports_r(self.profile))
                or (
                    isinstance(s, ExploreSettings)
                    and s.robust
                    and not supports_alternatives(self.profile)
                )
            ):
                raise HTTPException(409)
            data = json.dumps(
                {
                    "stage": "regression",
                    **({"robust": True} if isinstance(s, ExploreSettings) and s.robust else {}),
                    "verify_r": s.verify_r,
                    "method": getattr(s, "method", None),
                    **(dict(terms=s.terms, seed=s.seed) if isinstance(s, AdjustedSettings) else {}),
                    "template": self.profile["bootstrap"],
                    "script": s.script,
                    "transforms": s.transforms,
                    "rows": rows,
                },
                allow_nan=False,
            ).encode()
            async with self.guard:
                attempts = 1
                try:
                    output = await self.container(data)
                except OSError:
                    # Only transport failures and timeouts. Same job and input,
                    # no retry on cancellation, policy or verification failure.
                    await asyncio.sleep(0.25)
                    attempts = 2
                    output = await self.container(data)
            validator = (
                AdjustedResult
                if isinstance(s, AdjustedSettings)
                else ExploreResult
                if isinstance(s, ExploreSettings)
                else GeneratedResult
            )
            result = validator.model_validate_json(output).verify(s, rows)
            return result.model_copy(update={"attempts": attempts})
        payload = {
            "template": self.profile["bootstrap"],
            "operation": s.operation,
            "seed": s.seed,
            "rows": rows,
        }
        async with self.guard:
            if checkpoint is None:
                output = await self.container(json.dumps(payload, allow_nan=False).encode())
                estimate = BootstrapResult.model_validate_json(output).verify(s, rows)
                if "environment" not in self.profile:
                    return estimate
                if save is not None:
                    save(estimate.model_dump_json())
                    # Allow a queued cancellation to stop the run between containers.
                    await asyncio.sleep(0)
            else:
                estimate = BootstrapResult.model_validate_json(checkpoint).verify(s, rows)
            figure = {"stage": "histogram", "template": payload["template"], "rows": rows}
            raw = await self.container(json.dumps(figure, allow_nan=False).encode())
            image = json.loads(raw)
            if not isinstance(image, dict) or set(image) != {"histogram"}:
                raise ValueError("Unexpected histogram result")
            return FigureResult(**estimate.model_dump(), **image).verify(s, rows)


async def figure_runner(connection, base, image):
    runner = BootstrapRunner(
        connection, image, docker_socket=base.docker.socket if base.docker else None
    )
    await runner.prepare()
    if (
        "environment" in base.profile
        or runner.profile.get("environment", {}).get("base") != base.image
    ):
        raise ValueError("Use a figure image built from the selected standard bootstrap image")
    return runner


async def main():
    parser = argparse.ArgumentParser()
    runtime = parser.add_mutually_exclusive_group()
    runtime.add_argument("--connection", help="Podman connection name (default engine)")
    runtime.add_argument("--docker-socket", help="Use rootless Docker on this local Unix socket")
    parser.add_argument("--image", required=True)
    parser.add_argument("--figure-image", help="Optional Seaborn image for the bootstrap pilot")
    pilot = parser.add_mutually_exclusive_group()
    pilot.add_argument(
        "--bootstrap", action="store_true", help="Use the separate numeric bootstrap pilot"
    )
    pilot.add_argument(
        "--scatter", action="store_true", help="Use the separate synthetic XYZ pilot"
    )
    args = parser.parse_args()
    if args.figure_image and not args.bootstrap:
        parser.error("--figure-image requires --bootstrap")
    if args.bootstrap:
        endpoint, submission, engine = BOOTSTRAP_SOCKET, BootstrapJob, BootstrapRunner
    elif args.scatter:
        endpoint, submission, engine = SCATTER_SOCKET, ScatterJob, ScatterRunner
    else:
        endpoint, submission, engine = SOCKET, Submission, Runner
    runner = engine(args.connection, args.image, docker_socket=args.docker_socket)
    await runner.prepare()
    alternative = None
    if args.figure_image:
        alternative = await figure_runner(args.connection, runner, args.figure_image)
    await serve_private(
        endpoint, lambda: service(runner, endpoint.with_suffix(".sqlite3"), submission, alternative)
    )


async def serve_private(endpoint, make_app):
    os.umask(0o077)
    endpoint.parent.mkdir(mode=0o700, exist_ok=True)
    if endpoint.parent.stat().st_mode & 0o077 or endpoint.parent.stat().st_uid != os.getuid():
        raise RuntimeError("Runner directory must be private")
    # Serialize startup and recover an abandoned socket after an unclean exit.
    import fcntl
    import socket

    with endpoint.with_suffix(".lock").open("a") as lock, socket.socket(socket.AF_UNIX) as sock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if endpoint.is_socket():
            with socket.socket(socket.AF_UNIX) as probe:
                probe.settimeout(1)
                try:
                    probe.connect(str(endpoint))
                except ConnectionRefusedError:
                    endpoint.unlink()
                else:
                    raise RuntimeError("Another runner is already listening")
        sock.bind(str(endpoint))
        try:
            config = uvicorn.Config(
                make_app(),
                access_log=False,
                proxy_headers=False,
            )
            await uvicorn.Server(config).serve(sockets=[sock])
        finally:
            endpoint.unlink(missing_ok=True)


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
