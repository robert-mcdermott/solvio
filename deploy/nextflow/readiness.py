"""Inspect the fixed synthetic comparison. Execution requires --allow-launch."""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException

from benchmarks import differentialabundance_full as example
from solvio.pipeline_readiness import ENDPOINT, Assets, Host, Observation
from solvio.podman_runner import command, serve_private


def digest(data):
    return hashlib.sha256(data).hexdigest()


def staged_assets():
    # Recreate the exact offline staging step, including the adapted workflow and
    # deterministic synthetic inputs. prepare verifies cached archives before use.
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        return stage(root)[0]


def stage(root):
    inputs, expected = example.prepare(root, download=False)
    return (
        Assets(
            archive=example.ARCHIVE[1],
            workflow=digest((root / example.WORKFLOW).read_bytes()),
            config=digest((root / "local.config").read_bytes()),
            inputs={name: digest((root / name).read_bytes()) for name in inputs},
            plugin=example.PLUGIN[1],
            runtime=digest((root / "nextflow").read_bytes()),
            nextflow=example.VERSION,
        ),
        inputs,
        expected,
    )


async def inspect_image(engine, ref):
    try:
        raw = await command(
            [
                *engine,
                "image",
                "inspect",
                "--format",
                "{{.Os}} {{.Architecture}} {{.Digest}} {{json .RepoDigests}}",
                ref,
            ],
            timeout=4,
        )
        system, arch, actual, names = raw.decode().strip().split(" ", 3)
        aliases = json.loads(names)
        if (
            (system, arch) == ("linux", "amd64")
            and isinstance(aliases, list)
            and ref in aliases
            and ref.endswith("@" + actual)
        ):
            return actual.removeprefix("sha256:")
    except (ValueError, TypeError, OSError, RuntimeError, TimeoutError):
        pass
    return None


async def inspect_host(connection):
    engine = ["podman"] + (["--connection", connection] if connection else [])
    raw = await command(
        [
            *engine,
            "info",
            "--format",
            "{{.Host.Arch}} {{.Host.CPUs}} {{.Host.MemFree}} {{.Host.MemTotal}} {{.Host.CgroupsVersion}} {{json .Host.Security}}",
        ],
        timeout=5,
    )
    arch, cpus, free, total, version, security = raw.decode().strip().split(" ", 5)
    flags = json.loads(security)
    isolated = flags["rootless"] is True and flags["seccompEnabled"] is True and version == "v2"
    found = []
    if isolated:
        for ref in sorted(set(example.TASK_IMAGES.values())):
            if result := await inspect_image(engine, ref):
                found.append(result)
    return Host(
        isolated=isolated,
        architecture=arch if arch in ("arm64", "amd64") else "other",
        cpus=int(cpus),
        freeMiB=int(free) // 2**20,
        totalMiB=int(total) // 2**20,
        images=found,
    )


async def observe(challenge, java_home, connection, *, staging=staged_assets):
    try:
        version = await command([str(java_home / "bin/java"), "--version"], timeout=4)
        java21 = version.split()[1].split(b".")[0] == b"21"
    except (OSError, IndexError, ValueError, RuntimeError, TimeoutError):
        java21 = False
    try:
        assets = await asyncio.to_thread(staging)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        assets = None
    try:
        async with asyncio.timeout(10):
            host = await inspect_host(connection)
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, TimeoutError):
        host = None
    return Observation(challenge=challenge, java21=java21, assets=assets, host=host)


def service(java_home, connection, *, allow_launch=False):
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    guard = asyncio.Lock()
    launcher = None
    if allow_launch:
        from .execution import Launcher

        launcher = Launcher(java_home, connection)
        app.post("/execute")(launcher.submit)
        app.get("/runs/{run}")(launcher.follow)
        app.post("/runs/{run}/cancel")(launcher.cancel)

    @app.get("/status")
    async def status():
        # No staging, engine commands, secrets or access to run contents.
        return {
            "busy": guard.locked() or bool(launcher and launcher.busy()),
            "launch": allow_launch,
        }

    @app.get("/")
    async def check(
        x_readiness: str = Header(pattern="^[a-f0-9]{64}$"),
        x_stage: str | None = Header(default=None),
    ):
        if guard.locked() or (launcher and launcher.busy()):
            raise HTTPException(409)
        async with guard:
            if x_stage is not None:
                if not launcher:
                    raise HTTPException(403)
                return await launcher.prepare(x_readiness, x_stage)
            observation = await observe(x_readiness, java_home, connection)
            if launcher:
                observation.instance = launcher.instance
            return observation

    return app


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", help="Rootless Podman connection")
    parser.add_argument("--java-home", type=Path, default=os.environ.get("JAVA_HOME"))
    parser.add_argument(
        "--allow-launch", action="store_true", help="Allow one-time synthetic project launches"
    )
    args = parser.parse_args()
    if not args.java_home:
        parser.error("Set JAVA_HOME or supply --java-home for Java 21")
    await serve_private(
        ENDPOINT,
        lambda: service(args.java_home.resolve(), args.connection, allow_launch=args.allow_launch),
    )


if __name__ == "__main__":
    asyncio.run(main())
