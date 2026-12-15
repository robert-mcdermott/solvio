"""Manual smoke test for a fixed synthetic workflow. Never invoked by the web application."""

import argparse
import asyncio
import base64
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager, nullcontext
from pathlib import Path

from solvio.bootstrap_contract import BootstrapJob, digest, program
from solvio.podman_runner import LIMITS, BootstrapRunner

from .project import project
from .runtime import JAVA, VERSION, artifacts, retrieve

HERE = Path(__file__).resolve().parent
SLURM_FILES = (
    "Containerfile",
    "slurm.conf",
    "cgroup.conf",
    "cluster.py",
    "slurm.config",
    "submission.py",
    "sbatch",
)
SLURM_SOURCE = (
    "https://download.schedmd.com/slurm/slurm-26.05.6.tar.bz2",
    "386a0d624fa7c730cf4dfa9171bf6dc66b6816b5683242c5271879999a54a9a7",
    7013759,
)
FILES = ("Containerfile", "main.nf", "nextflow.config", "fatigue.csv", "project.py", "check.py")
TABLE = "9c94c674c820ea376a3b8bf570e55befac7abe38e78fddea94a88fbbbf6c37f2"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build_image(engine, base, files, *, online=False, timeout=180):
    with tempfile.TemporaryDirectory(prefix="solvio-workflow-") as context:
        for name, content in files.items():
            (Path(context) / name).write_bytes(content)
        image = (
            subprocess.check_output(
                [
                    *engine,
                    "build",
                    "--layers",
                    "--quiet",
                    "--pull=never",
                    "--http-proxy=false",
                    *([] if online else ["--network=none"]),
                    "--build-arg",
                    base,
                    context,
                ],
                text=True,
                timeout=timeout,
            )
            .strip()
            .removeprefix("sha256:")
        )
    if not re.fullmatch("[a-f0-9]{64}", image):
        raise ValueError("Missing immutable test image ID")
    return image


def build(runner, download):
    sources = {name: (HERE / name).read_bytes() for name in FILES}
    if sha(sources["fatigue.csv"]) != TABLE:
        raise ValueError("Expected the bundled synthetic table")
    pins = artifacts(runner.profile["architecture"])
    archives = {name: retrieve(*pin, download=download) for name, pin in pins.items()}
    image = build_image(runner.engine, "FIGURES=" + runner.image, sources | archives)
    return image, {k: sha(v) for k, v in sources.items()}


def add_scheduler(engine, workflow, download):
    sources = {name: (HERE.parent / "slurm" / name).read_bytes() for name in SLURM_FILES}
    archive = retrieve(*SLURM_SOURCE, download=download)
    print("Preparing the Slurm image. The first build can take several minutes.", file=sys.stderr)
    image = build_image(
        engine,
        "WORKFLOW=" + workflow,
        sources | {"slurm.tar.bz2": archive},
        online=download,
        timeout=1200,
    )
    return image, {f"slurm/{k}": sha(v) for k, v in sources.items()}


@contextmanager
def scheduler_network(engine):
    # Slurm needs a configured non-loopback interface. Keep it private to this test.
    name = "solvio-rehearsal-" + uuid.uuid4().hex
    subprocess.run(
        [*engine, "network", "create", "--internal", "--disable-dns", name],
        check=True,
        stdout=subprocess.DEVNULL,
        timeout=30,
    )
    try:
        yield name
    finally:
        subprocess.run(
            [*engine, "network", "rm", name], check=True, stdout=subprocess.DEVNULL, timeout=30
        )


def observe_and_reconnect(engine, container, checkpoint):
    worker = [
        *engine,
        "exec",
        "--interactive",
        container,
        "uv",
        "run",
        "--offline",
        "--no-sync",
        "--project",
        "/analysis",
        "/rehearsal/cluster.py",
    ]
    with checkpoint.open("xb") as stream:
        first = subprocess.run(
            [*worker, "observe"], stdin=subprocess.DEVNULL, stdout=stream, timeout=60
        )
    if first.returncode != 75:
        raise RuntimeError(f"Expected interrupted Slurm observer, got {first.returncode}")
    saved = checkpoint.read_bytes()
    observed = json.loads(saved)
    report = json.loads(subprocess.check_output([*worker, "reconnect"], input=saved, timeout=95))
    scheduler = report["scheduler"]
    receipt = scheduler["receipts"][0]
    if (
        observed != {"runId": scheduler["runId"], "task": receipt}
        or receipt["job"] != report["first"]["PROJECT"]["native_id"]
        or receipt["directory"] != report["first"]["PROJECT"]["workdir"]
    ):
        raise ValueError("Final projection does not match the host checkpoint")
    scheduler["reconnect"] = {
        "job": receipt["job"],
        "observerExit": first.returncode,
        "checkpointSha256": sha(saved),
    }
    return report


def execute(engine, image, *, slurm=False, reconnect=False):
    if reconnect and not slurm:
        raise ValueError("--reconnect requires --slurm")
    limits = [item for item in LIMITS if not item.startswith(("--timeout=", "--network="))]
    if slurm:
        limits = [item for item in limits if not item.startswith("--pids-limit=")]
        limits.extend(["--pids-limit=256", "--hostname=solvio", "--init"])
    if reconnect:
        limits.remove("--interactive")
        limits.append("--detach")
    network = scheduler_network(engine) if slurm else nullcontext("none")
    with network as name:
        command = [
            *engine,
            "run",
            *limits,
            "--network=" + name,
            "--timeout=120",
            "--tmpfs=/work:rw,nosuid,nodev,exec,size=96m,mode=1777",
            image,
        ]
        if not reconnect:
            return json.loads(subprocess.check_output(command, timeout=135))
        container = subprocess.check_output([*command, "supervise"], timeout=20, text=True).strip()
        if not re.fullmatch("[0-9a-f]{64}", container):
            raise ValueError("Missing detached container ID")
        try:
            with tempfile.TemporaryDirectory(prefix="solvio-reconnect-") as folder:
                return observe_and_reconnect(engine, container, Path(folder) / "held.json")
        finally:
            subprocess.run(
                [*engine, "rm", "--force", "--ignore", container],
                check=True,
                timeout=20,
                stdout=subprocess.DEVNULL,
            )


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
    workflow = image
    if args.slurm:
        image, extra = add_scheduler(runner.engine, workflow, args.download)
        sources.update(extra)
    reference = await runner.execute(job)
    report = execute(runner.engine, image, slurm=args.slurm, reconnect=args.reconnect)
    png, counts = compare(report, reference, job)
    del report["figure"]
    report["hashes"]["figure.png"] = sha(png)
    report.update(
        format="solvio.nextflow.rehearsal.v1",
        executor="slurm" if args.slurm else "local",
        nextflow=VERSION,
        java=JAVA,
        workflowImage=workflow,
        runner=runner.profile,
        files=sources,
        runtime={name: data[1] for name, data in artifacts(runner.profile["architecture"]).items()},
        selection=job.selection.model_dump(),
        counts=counts,
        referenceMatched=True,
    )
    if args.slurm:
        report["scheduler"]["image"] = image
        report["runtime"]["slurm.tar.bz2"] = SLURM_SOURCE[1]
    root = HERE.parents[1] / "output" / "nextflow"
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="run-", dir=root))
    (folder / "figure.png").write_bytes(png)
    (folder / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified Nextflow resume and exact runner match", folder)
    print(report["summary"], counts)
    if args.slurm:
        print(
            report["scheduler"]["version"],
            "verified lost receipt recovery, cancellation and four workflow jobs",
        )
        if args.reconnect:
            print("Reconnected to held Slurm job", report["scheduler"]["reconnect"]["job"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Local figure image ID")
    parser.add_argument("--connection")
    parser.add_argument("--slurm", action="store_true", help="Test one disposable Slurm node")
    parser.add_argument(
        "--reconnect", action="store_true", help="Restart the job observer on a live test node"
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Fetch runtime archives and allow Debian packages during Slurm build",
    )
    options = parser.parse_args()
    if options.reconnect and not options.slurm:
        parser.error("--reconnect requires --slurm")
    asyncio.run(main(options))
