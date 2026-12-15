"""Manual smoke test for a fixed synthetic workflow. Never invoked by the web application."""

import argparse
import asyncio
import base64
import hashlib
import json
import re
import subprocess
import tempfile
import uuid
from pathlib import Path

from solvio.bootstrap_contract import BootstrapJob, digest, program
from solvio.podman_runner import LIMITS, BootstrapRunner

from .project import project
from .runtime import JAVA, VERSION, artifacts, retrieve

HERE = Path(__file__).resolve().parent
FILES = ("Containerfile", "main.nf", "nextflow.config", "fatigue.csv", "project.py", "check.py")
TABLE = "9c94c674c820ea376a3b8bf570e55befac7abe38e78fddea94a88fbbbf6c37f2"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build(runner, download):
    sources = {name: (HERE / name).read_bytes() for name in FILES}
    if sha(sources["fatigue.csv"]) != TABLE:
        raise ValueError("Expected the bundled synthetic table")
    pins = artifacts(runner.profile["architecture"])
    with tempfile.TemporaryDirectory(prefix="solvio-nextflow-") as context:
        for name, content in sources.items():
            (Path(context) / name).write_bytes(content)
        for name, pin in pins.items():
            (Path(context) / name).write_bytes(retrieve(*pin, download=download))
        image = (
            subprocess.check_output(
                [
                    *runner.engine,
                    "build",
                    "--quiet",
                    "--network=none",
                    "--pull=never",
                    "--http-proxy=false",
                    "--build-arg",
                    "FIGURES=" + runner.image,
                    context,
                ],
                text=True,
                timeout=180,
            )
            .strip()
            .removeprefix("sha256:")
        )
    if not re.fullmatch("[a-f0-9]{64}", image):
        raise ValueError("Missing immutable Nextflow image ID")
    return image, {k: sha(v) for k, v in sources.items()}


def execute(engine, image):
    limits = [item for item in LIMITS if not item.startswith("--timeout=")]
    command = [
        *engine,
        "run",
        *limits,
        "--timeout=120",
        "--tmpfs=/work:rw,nosuid,nodev,exec,size=96m,mode=1777",
        image,
    ]
    return json.loads(subprocess.check_output(command, timeout=135))


def reference_job(profile):
    with (HERE / "fatigue.csv").open() as source:
        data = json.dumps(project(source), separators=(",", ":"))
    return BootstrapJob(
        data=data,
        sha256=digest(data),
        profile=profile,
        key=uuid.uuid4().hex,
        selection={
            "table": TABLE,
            "x": 2,
            "y": None,
            "unit": "points",
            "operation": "bootstrap_mean",
            "seed": 42,
            "missing": "common",
            "script": digest(program("bootstrap_mean", 42)),
            "included": 14,
            "excluded": 2,
        },
    )


def compare(report, reference, job):
    if report["hashes"]["projection"] != digest(job.data + "\n"):
        raise ValueError("Nextflow and the bootstrap runner selected different inputs")
    if report["summary"] != reference.model_dump(mode="json", exclude={"histogram"}):
        raise ValueError("Nextflow and the bootstrap runner disagree on the summary")
    png = base64.b64decode(report["figure"], validate=True)
    if png != base64.b64decode(reference.histogram, validate=True):
        raise ValueError("Nextflow and the bootstrap runner produced different PNGs")
    # Independent counts for the four equal-width bins of the observed measurements.
    values = [r[0] for r in job.rows() if r[0] is not None]
    low, high = min(values), max(values)
    counts = [0] * 4
    for value in values:
        counts[min(3, int((value - low) * 4 / (high - low)))] += 1
    if counts != [3, 6, 4, 1] or sum(counts) != reference.included:
        raise ValueError("Unexpected histogram coverage")
    return png, counts


async def main(args):
    runner = BootstrapRunner(args.connection, args.image)
    await runner.prepare()
    if "environment" not in runner.profile:
        raise ValueError("Supply the checked Seaborn figure image")
    job = reference_job(runner.profile["profile"])
    image, sources = build(runner, args.download)
    reference = await runner.execute(job)
    report = execute(runner.engine, image)
    png, counts = compare(report, reference, job)
    del report["figure"]
    report["hashes"]["figure.png"] = sha(png)
    report.update(
        format="solvio.nextflow.rehearsal.v1",
        executor="local",
        nextflow=VERSION,
        java=JAVA,
        workflowImage=image,
        runner=runner.profile,
        files=sources,
        runtime={name: data[1] for name, data in artifacts(runner.profile["architecture"]).items()},
        selection=job.selection.model_dump(),
        counts=counts,
        referenceMatched=True,
    )
    root = HERE.parents[1] / "output" / "nextflow"
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="run-", dir=root))
    (folder / "figure.png").write_bytes(png)
    (folder / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified Nextflow resume and exact runner match", folder)
    print(report["summary"], counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Local figure image ID")
    parser.add_argument("--connection")
    parser.add_argument("--download", action="store_true", help="Fetch missing pinned runtimes")
    asyncio.run(main(parser.parse_args()))
