"""Own one accepted synthetic workflow outside the lifetime of the socket server."""

import argparse
import asyncio
import fcntl
import json
import os
import re
import time
from contextlib import aclosing
from pathlib import Path

from solvio.pipeline_contract import fingerprint
from solvio.pipeline_readiness import NEXTFLOW, PROFILE

from . import execution as runner


def inputs(folder):
    config = runner.local_spec()["configuration"]
    if fingerprint(config) != PROFILE:
        raise ValueError
    files = {name: (folder / name).read_bytes() for name in config["inputs"]}
    checks = {
        **config["inputs"],
        runner.example.WORKFLOW: config["workflowSHA256"],
        "local.config": config["configSHA256"],
        "nextflow": NEXTFLOW,
    }
    for name, digest in checks.items():
        if runner.readiness.digest((folder / name).read_bytes()) != digest:
            raise ValueError
    return files


async def supervise(run, java_home, connection):
    if not re.fullmatch("[0-9a-f]{64}", run):
        raise ValueError
    directory = runner.USED / run
    instance = json.loads(runner.read(directory / "launch.json", 1024))["instance"]
    marker, folder, info = runner.metadata(run, instance)
    # A second invocation cannot take over an interrupted or finished process.
    (marker / "started").mkdir(mode=0o700)

    def save(phase, **fields):
        runner.write(
            marker / "state.json",
            runner.event(run=run, instance=instance, time=time.time(), phase=phase, **fields),
        )

    def cancelled():
        return (marker / "cancel").exists()

    try:
        with (runner.USED / "active.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            expected = json.loads(runner.read(marker / "expected.json", 1_000_000))
            files = inputs(folder)
            if not time.time() < info["deadline"] <= time.time() + 120 or cancelled():
                raise ValueError
            async with asyncio.timeout(5400):
                async with aclosing(runner.workflow(folder, java_home, connection)) as lines:
                    async for line in lines:
                        if cancelled():
                            raise ValueError
                        save("running", completed=json.loads(line)["completed"])
                if cancelled():
                    raise ValueError
                save("verifying")
                report = await asyncio.to_thread(
                    runner.example.check_run, folder, files, expected, connection
                )
                raw = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode()
                if cancelled():
                    raise ValueError
                runner.write(folder / "verified.json", raw)
                save("verified", sha256=runner.readiness.digest(raw))
    except Exception:
        save("failed")
        raise


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("java_home", type=Path)
    parser.add_argument("connection", nargs="?")
    args = parser.parse_args()
    asyncio.run(supervise(args.run, args.java_home, args.connection))
