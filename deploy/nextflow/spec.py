"""Inputs shared by the fixed synthetic plan review and the command-line rehearsal."""

import hashlib
import io
import json
import uuid
from pathlib import Path

from solvio.bootstrap_contract import BootstrapJob, Settings, digest, program

from .project import project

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
SLURM_VERSION = "26.05.6"
SLURM_SOURCE = (
    f"https://download.schedmd.com/slurm/slurm-{SLURM_VERSION}.tar.bz2",
    "386a0d624fa7c730cf4dfa9171bf6dc66b6816b5683242c5271879999a54a9a7",
    7013759,
)
FILES = ("Containerfile", "main.nf", "nextflow.config", "fatigue.csv", "project.py", "check.py")
TABLE = "9c94c674c820ea376a3b8bf570e55befac7abe38e78fddea94a88fbbbf6c37f2"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def workflow_sources():
    sources = {name: (HERE / name).read_bytes() for name in FILES}
    if sha(sources["fatigue.csv"]) != TABLE:
        raise ValueError("Expected the bundled synthetic table")
    return sources


def scheduler_sources():
    return {name: (HERE.parent / "slurm" / name).read_bytes() for name in SLURM_FILES}


def selection():
    return Settings(
        table=TABLE,
        x=2,
        y=None,
        unit="points",
        operation="bootstrap_mean",
        seed=42,
        missing="common",
        script=digest(program("bootstrap_mean", 42)),
        included=14,
        excluded=2,
    )


def rows(raw):
    if sha(raw) != TABLE:
        raise ValueError("Expected the bundled synthetic table")
    return project(io.StringIO(raw.decode()))


def reference_job(profile):
    data = json.dumps(rows((HERE / "fatigue.csv").read_bytes()), separators=(",", ":"))
    return BootstrapJob(
        data=data,
        sha256=digest(data),
        profile=profile,
        key=uuid.uuid4().hex,
        selection=selection(),
    )
