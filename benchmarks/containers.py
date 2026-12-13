"""Check a standard analysis image with synthetic inputs, without starting a queue."""

import argparse
import asyncio
import json
import math

from solvio.bootstrap_contract import BootstrapJob, program
from solvio.podman_runner import BootstrapRunner, Runner, ScatterRunner
from solvio.scatter_contract import ScatterJob
from solvio.visit_contract import Job, digest

PROGRAM = """import numpy as np
n = 500
rng = np.random.default_rng(42)
x = rng.uniform(0, 1, n)
y = rng.normal(0, 1, n)
z = rng.uniform(0, 1, n)
points = np.column_stack((x, y, z))"""


async def verify(runner):
    await runner.prepare()
    profile = runner.profile["profile"]
    if runner.mode == "scatter":
        job = ScatterJob(key="a" * 32, profile=profile, code=PROGRAM, sha256=digest(PROGRAM))
        result = await runner.execute(job)
        if not math.isclose(result.points[0][0], 0.7739560485559633, abs_tol=1e-12, rel_tol=0):
            raise RuntimeError("Unexpected seeded coordinate")
    elif runner.mode == "bootstrap":
        values = "[[1],[2],[3],[null]]"
        job = BootstrapJob(
            key="b" * 32,
            profile=profile,
            data=values,
            sha256=digest(values),
            selection=dict(
                table=digest("synthetic"),
                x=0,
                y=None,
                operation="bootstrap_mean",
                missing="blank",
                unit="points",
                seed=42,
                script=digest(program("bootstrap_mean", 42)),
                included=3,
                excluded=1,
            ),
        )
        result = await runner.execute(job)
        if result.estimate != 2 or result.interval95 != (1, 3):
            raise RuntimeError("Unexpected bootstrap estimate or interval")
    else:
        rows = "[[1,1,3],[1,3,5],[2,2,7],[3,11,9]]"
        result = await runner.execute(Job(profile=profile, data=rows, sha256=digest(rows)))
        if not math.isclose(result.pooled[1], 0.8):
            raise RuntimeError("Unexpected pooled rank correlation")
    return {
        "engine": runner.profile["engine"],
        "mode": runner.mode,
        "profile": profile,
        "verified": True,
    }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    runtime = parser.add_mutually_exclusive_group()
    runtime.add_argument("--connection")
    runtime.add_argument("--docker-socket")
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    for cls in (Runner, ScatterRunner, BootstrapRunner):
        runner = cls(args.connection, args.image, docker_socket=args.docker_socket)
        print(json.dumps(await verify(runner)))


if __name__ == "__main__":
    asyncio.run(main())
