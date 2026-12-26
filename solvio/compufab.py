"""Opt-in external execution for small, explicitly allowlisted public datasets."""

import json
import os
import re
import ssl
from datetime import datetime
from pathlib import Path
from uuid import UUID

import httpx
from pydantic import Field, SecretStr

from deploy.analysis import robust

from .compute_backend import PolicyError
from .compute_checks import selection
from .generated_contract import AdjustedSettings, ExploreSettings
from .project_survival import SurvivalSettings
from .visit_contract import Contract, Hex, digest

LIMIT = 240000
CHUNK = 48000
RESOURCES = dict(cpus=1, memory="512MiB", disk="128MiB", time_limit="2m", on_node_loss="wait")
IDENTIFIER = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$"


class Config(Contract):
    lab: str
    public_sources: list[Hex] = Field(min_length=1)
    server: str = Field(pattern=r"^https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?$")
    project: str = Field(pattern=IDENTIFIER)
    user: str = Field(pattern=IDENTIFIER)
    token: SecretStr
    ca: str
    image: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    r_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")


def load(path):
    try:
        file = Path(path)
        with file.open("rb") as stream:
            if os.fstat(stream.fileno()).st_mode & 0o077:
                raise ValueError
            config = Config.model_validate_json(stream.read())
        if (
            str(UUID(config.lab)) != config.lab
            or not re.fullmatch(r"[!-~]+", config.token.get_secret_value())
            or not httpx.URL(config.server).host
            or not Path(config.ca).is_absolute()
        ):
            raise ValueError
        return config
    except (OSError, ValueError, httpx.InvalidURL):
        raise PolicyError(
            "Check the private CompuFab configuration and file permissions."
        ) from None


def read(client, path, **kwargs):
    with client.stream("POST" if kwargs else "GET", path, **kwargs) as response:
        response.raise_for_status()
        data = bytearray()
        if response.headers.get("content-encoding", "identity") != "identity":
            raise ValueError
        for chunk in response.iter_bytes(chunk_size=65536):
            data.extend(chunk)
            if len(data) > 2 * 1024 * 1024:
                raise ValueError
        value = json.loads(data)
        if not isinstance(value, dict):
            raise ValueError
        return value


class CompuFab:
    name = "compufab"
    replay_seconds = 300

    def __init__(self, config):
        self.config = config
        try:
            pem = Path(config.ca).read_text()
            self.tls = ssl.create_default_context(cadata=pem)
        except (OSError, ValueError):
            raise PolicyError("Check the CompuFab server CA certificate.") from None
        # Bind routing, trust, image and data policy to approval. Permit token rotation.
        policy = config.model_dump(exclude={"token", "ca"})
        policy.update(
            certificate=digest(pem), resources=RESOURCES, contract="numeric-projections-v2"
        )
        self.profile = digest(json.dumps(policy, sort_keys=True))

    def environment(self):
        c = self.config
        return dict(
            backend=self.name,
            server=c.server,
            project=c.project,
            image=c.image,
            profile=self.profile,
            resources=RESOURCES,
            r_version=c.r_version,
            robust=digest(Path(robust.__file__).read_text()),
        )

    def review(self, steps, inputs):
        for step, data in zip(steps, inputs, strict=True):
            self.projection(selection(step), data)

    def projection(self, selection, data):
        if (
            not isinstance(selection, ExploreSettings | AdjustedSettings | SurvivalSettings)
            or not selection.verify_r
            or selection.table not in self.config.public_sources
        ):
            raise PolicyError(
                "This CompuFab pool accepts only approved public files for numerical checks."
            )
        if len(data) > LIMIT:
            raise PolicyError("The CompuFab pilot accepts numeric projections up to 240,000 bytes.")
        rows = selection.rows(data)
        body = dict(
            method=selection.method,
            transforms=selection.transforms,
            script=selection.script,
            robust=isinstance(selection, ExploreSettings) and selection.robust,
            rows=rows,
        )
        if isinstance(selection, AdjustedSettings):
            body.update(terms=selection.terms, seed=selection.seed)
        if len(rows) < 6 or len(json.dumps(body, separators=(",", ":"))) + 256 > 256000:
            raise PolicyError(
                "The CompuFab pilot needs at least six rows and a request under 256 KB."
            )
        return body

    def spec(self, job):
        if job.profile != self.profile or digest(job.data) != job.sha256:
            raise ValueError
        body = self.projection(job.selection, job.data)
        body.update(key=job.key, profile=job.profile, sha256=job.sha256)
        request = json.dumps(body, separators=(",", ":"), allow_nan=False)
        return dict(
            name="solvio-" + job.key,
            image=self.config.image,
            outputs="/tmp/solvio-results",
            env={
                "SOLVIO_REQUEST": request[:CHUNK],
                **{
                    f"SOLVIO_PART_{i // CHUNK}": request[i : i + CHUNK]
                    for i in range(CHUNK, len(request), CHUNK)
                },
            },
            **RESOURCES,
        )

    def client(self):
        return httpx.Client(
            base_url=self.config.server + "/api/v1/",
            verify=self.tls,
            timeout=3,
            trust_env=False,
            headers={
                "Authorization": "Bearer " + self.config.token.get_secret_value(),
                "Accept-Encoding": "identity",
            },
        )

    def check(self, job, run, spec):
        if (
            not re.fullmatch(IDENTIFIER, run["id"])
            or run["user"] != self.config.user
            or run["project"] != self.config.project
            or run["spec"] != spec
        ):
            raise ValueError
        return dict(key=job.key, table=job.selection.table, handle=run["id"], state="running")

    def submit(self, job):
        spec = self.spec(job)
        with self.client() as client:
            account = read(client, "whoami")
            if (
                account["name"] != self.config.user
                or account["role"] != "member"
                or account["projects"] != [self.config.project]
            ):
                raise PolicyError("Configure a dedicated CompuFab member for this project.")
            run = read(
                client,
                f"projects/{self.config.project}/runs",
                json=spec,
                headers={"Idempotency-Key": spec["name"]},
            )
            # Persist the acknowledgement before attempting an artifact download.
            return self.check(job, run, spec)

    def lookup(self, job, handle):
        if handle is None:
            return None
        if not re.fullmatch(IDENTIFIER, handle):
            raise ValueError
        spec = self.spec(job)
        with self.client() as client:
            try:
                run = read(client, "runs/" + handle)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    return None
                raise
            item = self.check(job, run, spec)
            if run["id"] != handle:
                raise ValueError
            if run["state"] in (
                "queued",
                "assigned",
                "preparing",
                "running",
                "unreachable",
                "stopping",
            ):
                return item
            if run["state"] in ("failed", "cancelled"):
                return dict(item, state="failed")
            if run["state"] != "succeeded" or run["exit_code"] != 0 or run["attempt"] != 1:
                raise ValueError
            try:
                envelope = read(client, f"runs/{handle}/outputs/result.json")
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 409:
                    return item
                raise
        if (
            envelope["run"] != handle
            or envelope["r_version"] != self.config.r_version
            or envelope["request"] != digest("".join(spec["env"].values()))
        ):
            raise ValueError
        return dict(
            item,
            state="completed",
            profile=self.environment(),
            sha256=job.sha256,
            selection=job.selection.model_dump(),
            output=envelope["output"],
            finished=int(datetime.fromisoformat(run["finished_at"]).timestamp()),
        )
