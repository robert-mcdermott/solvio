"""Closed, synthetic-only runner protocol shared without importing Django."""

import base64
import hashlib
import json
import tomllib
from typing import Annotated, Literal

from pydantic import Field

from . import analysis_packages
from .bootstrap_contract import FigureResult
from .podman_limits import SLURM_LIMITS
from .visit_contract import SOCKET, Contract, Hex, RunKey

ENDPOINT = SOCKET.with_name("nextflow.sock")


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def manifest():
    # The site demo and minimal deployments can omit the developer fixtures.
    from deploy.nextflow import runtime, spec

    workflow = spec.workflow_sources()
    scheduler = spec.scheduler_sources()
    bundle = analysis_packages.BUNDLE
    analysis = {
        name: (bundle / name).read_bytes()
        for name in (
            "Containerfile",
            "pyproject.toml",
            "uv.lock",
            "entry.py",
            "bootstrap.py",
            "histogram.py",
        )
    }
    packages = {
        p["name"]: p["version"] for p in tomllib.loads(analysis["uv.lock"].decode())["package"]
    }
    sources = {
        f"{group}/{name}": spec.sha(raw)
        for group, files in (("nextflow", workflow), ("slurm", scheduler), ("analysis", analysis))
        for name, raw in files.items()
    }
    # Bind runtime pins on both supported platforms. No host inspection, downloads or builds.
    pins = {
        arch: {name: pin[1] for name, pin in runtime.artifacts(arch).items()}
        for arch in sorted(runtime.JRE)
    }
    selection = spec.selection()
    rows = spec.rows(workflow["fatigue.csv"])
    count = sum(row[0] is not None for row in rows)
    if (count, len(rows) - count) != (selection.included, selection.excluded):
        raise ValueError("Input coverage changed")
    return {
        "format": "solvio.workflow-review.v1",
        "workflow": "week8-fatigue",
        "title": "Week 8 fatigue",
        "synthetic": True,
        "execution": "review-only",
        "input": {
            "file": "fatigue.csv",
            "sha256": spec.TABLE,
            "column": "Week 8 fatigue",
            "included": count,
            "missing": selection.excluded,
        },
        "method": {
            "statistic": "Mean",
            "interval": "95% percentile bootstrap",
            "resamples": 2000,
            "seed": selection.seed,
            "unit": selection.unit,
        },
        "steps": [
            {"name": "Select Week 8 scores", "output": "rows.json"},
            {"name": "Estimate the mean and interval", "output": "estimate.json"},
            {"name": "Plot the observed scores", "output": "figure.png"},
        ],
        "target": "Single-node Slurm test in Podman",
        "outputs": ["manifest.json", "figure.png"],
        "verification": "Interrupt plotting once, reuse the first two steps and compare the summary and PNG with the reference run.",
        "software": {
            "Nextflow": runtime.VERSION,
            "Java": runtime.JAVA,
            "Slurm": spec.SLURM_VERSION,
            "Python": "3.12",
            "Matplotlib": packages["matplotlib"],
            "Seaborn": analysis_packages.SEABORN.version,
        },
        "sources": sources,
        "runtimePins": pins
        | {
            "slurm": spec.SLURM_SOURCE[1],
            "seaborn": analysis_packages.SEABORN.sha256,
            "recipe": spec.sha(analysis_packages.RECIPE.encode()),
        },
    }


class Profile(Contract):
    instance: RunKey
    attempt: int = Field(default=1, ge=1, le=100)
    capacity: int = Field(default=1, ge=1, le=100)
    digest: Hex
    architecture: Literal["aarch64", "x86_64"]
    image: Hex
    workflow: Hex
    reference: Hex
    limits: list[str]

    def verify(self, digest):
        if self.digest != digest or self.limits != SLURM_LIMITS or self.attempt > self.capacity:
            raise ValueError("Plan or limits changed")
        return fingerprint(self.model_dump())


class Ticket(Contract):
    digest: Hex
    profile: Hex


class ContainerUsage(Contract):
    cpu_ms: int = Field(ge=1, le=130000)
    peak_mib: int = Field(ge=1, le=512)


class Result(FigureResult):
    usage: ContainerUsage | None = None
    profile: Hex
    sha256: Hex
    jobs: Annotated[
        list[Annotated[str, Field(pattern=r"^[0-9]{1,10}$")]], Field(min_length=4, max_length=4)
    ]
    session: Annotated[
        str, Field(pattern=r"^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$")
    ]

    def checked(self, profile):
        from deploy.nextflow.check import EXPECTED

        if (
            self.profile != profile
            or len(set(self.jobs)) != 4
            or self.model_dump(mode="json", include=set(EXPECTED)) != EXPECTED
            or hashlib.sha256(base64.b64decode(self.histogram, validate=True)).hexdigest()
            != self.sha256
        ):
            raise ValueError("Unexpected workflow result")
        return self
