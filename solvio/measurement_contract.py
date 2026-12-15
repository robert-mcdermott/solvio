"""Closed exchange for a project measurement. No arbitrary programs or file paths."""

import base64
import hashlib
import json
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .bootstrap_contract import BootstrapJob, FigureResult, Settings, program
from .pipeline_contract import Ticket, fingerprint
from .podman_limits import LIMITS
from .visit_contract import SOCKET, Contract, Hex, RunKey, digest

ENDPOINT = SOCKET.with_name("measurement.sock")
CONTAINER_LIMITS = [v for v in LIMITS if not v.startswith("--timeout=")] + [
    "--timeout=120",
    "--tmpfs=/work:rw,nosuid,nodev,exec,size=96m,mode=1777",
]


def sources():
    from deploy.nextflow.spec import HERE

    return {
        "Containerfile": b'ARG BASE\nFROM ${BASE}\nCOPY measurement.nf measurement_entry.py /rehearsal/\nENTRYPOINT ["uv","run","--offline","--no-sync","--project","/analysis","/rehearsal/measurement_entry.py"]\n',
        **{name: (HERE / name).read_bytes() for name in ("measurement.nf", "measurement_entry.py")},
    }


def method():
    from deploy.nextflow import runtime, spec

    from .analysis_packages import BUNDLE

    return fingerprint(
        {
            "schema": "solvio.project-mean.v1",
            "sources": {name: spec.sha(content) for name, content in sources().items()},
            "base": {name: spec.sha(content) for name, content in spec.workflow_sources().items()},
            "analysis": {
                name: spec.sha((BUNDLE / name).read_bytes())
                for name in ("bootstrap.py", "histogram.py", "uv.lock", "entry.py")
            },
            "runtime": {
                arch: {name: pin[1] for name, pin in runtime.artifacts(arch).items()}
                for arch in runtime.JRE
            },
            "limits": CONTAINER_LIMITS,
        }
    )


class Measurements(Contract):
    values: list[Annotated[float, Field(ge=-1e12, le=1e12, allow_inf_nan=False)] | None] = Field(
        min_length=2, max_length=2000
    )

    @model_validator(mode="after")
    def check(self):
        if self.included < 2 or any(v is not None and 0 < abs(v) < 1e-12 for v in self.values):
            raise ValueError("Choose at least two measurements in range.")
        return self

    @property
    def included(self):
        return len(self.values) - self.values.count(None)

    def data(self):
        return json.dumps([[v] for v in self.values], allow_nan=False, separators=(",", ":"))

    def reference(self, profile):
        data = self.data()
        selection = Settings(
            table=digest(data),
            x=0,
            y=None,
            operation="bootstrap_mean",
            seed=42,
            missing="common",
            unit="value",
            script=digest(program("bootstrap_mean", 42)),
            included=self.included,
            excluded=len(self.values) - self.included,
        )
        return BootstrapJob(
            data=data,
            sha256=digest(data),
            selection=selection,
            key=profile.instance,
            profile=profile.reference,
        )


class Offer(Contract):
    digest: Hex
    instance: RunKey
    image: Hex
    reference: Hex
    attempt: int = Field(default=1, ge=1, le=100)
    capacity: int = Field(default=1, ge=1, le=100)

    def verify(self, expected):
        if self.attempt > self.capacity or self.digest != expected:
            raise ValueError
        return fingerprint(self.model_dump())


class Submission(Ticket, Measurements):
    input: Hex

    @model_validator(mode="after")
    def bind(self):
        if digest(self.data()) != self.input:
            raise ValueError("Column changed")
        return self


class Result(FigureResult):
    session: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
    input: Hex
    profile: Hex
    sha256: Hex
    tasks: Literal[2]

    def checked(self, ticket, offer):
        job = ticket.reference(offer)
        self.verify(job.selection, job.rows())
        if (
            self.profile != ticket.profile
            or self.input != ticket.input
            or hashlib.sha256(base64.b64decode(self.histogram, validate=True)).hexdigest()
            != self.sha256
        ):
            raise ValueError
        return self
