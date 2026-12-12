"""Single-user development runner. No Django, database or model client."""

import argparse
import asyncio
import contextlib
import json
import os
import re
import uuid
from pathlib import Path

import uvicorn
from fastapi import HTTPException

from .visit_contract import SOCKET, Result, digest
from .visit_jobs import service

LIMITS = [
    "--rm",
    "--interactive",
    "--pull=never",
    "--network=none",
    "--read-only",
    "--read-only-tmpfs=false",
    "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777",
    "--user=65532:65532",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--pids-limit=64",
    "--cpus=1",
    "--memory=512m",
    "--memory-swap=512m",
    "--http-proxy=false",
    "--log-driver=none",
    "--timeout=20",
    "--image-volume=ignore",
    "--ulimit=core=0:0",
    "--ulimit=nofile=256:256",
    "--shm-size=8m",
]
BUNDLE = Path(__file__).resolve().parents[1] / "deploy" / "analysis"


async def bounded(stream, maximum):
    output = bytearray()
    while chunk := await stream.read(8192):
        output.extend(chunk)
        if len(output) > maximum:
            raise ValueError("Output limit exceeded")
    return bytes(output)


async def command(args, data=b"", timeout=10, limit=192000):
    process = await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(timeout):
            process.stdin.write(data)
            await process.stdin.drain()
            process.stdin.close()
            output = await bounded(process.stdout, limit)
            if await process.wait():
                raise RuntimeError("Podman command failed")
            return output
    finally:
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.communicate()


class Runner:
    def __init__(self, connection, image):
        if not re.fullmatch("[0-9a-f]{64}", image):
            raise ValueError("Supply an immutable local image ID")
        self.image = image
        self.engine = ["podman"] + (["--connection", connection] if connection else [])
        self.guard = asyncio.Lock()

    async def check(self):
        info = await command(
            [*self.engine, "info", "--format", "{{json .Host.Security}} {{.Host.CgroupsVersion}}"]
        )
        security, version = info.decode().strip().rsplit(" ", 1)
        host = json.loads(security)
        if not (host["rootless"] and host["seccompEnabled"] and version == "v2"):
            raise RuntimeError("Require rootless Podman with seccomp and cgroups v2")

    async def container(self, data=None):
        await self.check()
        name = "solvio-visits-" + uuid.uuid4().hex
        args = [*self.engine, "run", *LIMITS, "--name", name, self.image]
        if data is None:
            args.append("probe")
        try:
            return await command(args, data or b"", timeout=25)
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
        info = {**meta, "script": self.script, "image": self.image, "limits": LIMITS}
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


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--connection")
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    SOCKET.parent.mkdir(mode=0o700, exist_ok=True)
    if SOCKET.parent.stat().st_mode & 0o077 or SOCKET.parent.stat().st_uid != os.getuid():
        raise RuntimeError("Runner directory must be private")
    runner = Runner(args.connection, args.image)
    await runner.prepare()
    # Serialize startup and recover an abandoned socket after an unclean exit.
    import fcntl
    import socket

    with SOCKET.with_suffix(".lock").open("a") as lock, socket.socket(socket.AF_UNIX) as sock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if SOCKET.is_socket():
            with socket.socket(socket.AF_UNIX) as probe:
                probe.settimeout(1)
                try:
                    probe.connect(str(SOCKET))
                except ConnectionRefusedError:
                    SOCKET.unlink()
                else:
                    raise RuntimeError("Another visit runner is already listening")
        sock.bind(str(SOCKET))
        try:
            config = uvicorn.Config(service(runner), access_log=False, proxy_headers=False)
            await uvicorn.Server(config).serve(sockets=[sock])
        finally:
            SOCKET.unlink(missing_ok=True)


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
