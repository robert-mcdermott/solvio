"""Content-addressed, bounded synthetic plot inputs and outputs."""

from typing import Annotated

from pydantic import Field

from deploy.analysis.scatter import validate

from .visit_contract import SOCKET, Contract, Hex, RunKey, Value, digest

SCATTER_SOCKET = SOCKET.with_name("scatter.sock")


class ScatterJob(Contract):
    key: RunKey
    retry_of: RunKey | None = None
    profile: Hex
    sha256: Hex
    code: str = Field(min_length=1, max_length=1000)

    def metadata(self):
        if digest(self.code) != self.sha256:
            raise ValueError("The reviewed program changed.")
        count, seed = validate(self.code)
        return count, {"code": self.code, "seed": seed}


class ScatterResult(Contract):
    sha256: Hex
    seed: int
    points: Annotated[list[tuple[Value, Value, Value]], Field(min_length=2, max_length=2000)]

    def verify(self, job):
        count, info = job.metadata()
        if self.sha256 != job.sha256 or self.seed != info["seed"] or len(self.points) != count:
            raise ValueError("Output does not match the reviewed program")
        return self
