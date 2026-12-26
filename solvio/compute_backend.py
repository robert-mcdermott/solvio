"""Execution boundary for approved lab jobs. The caller owns the durable state machine."""

from typing import TYPE_CHECKING, Protocol

import httpx
from django.conf import settings

from . import bootstrap_pilot
from .bootstrap_contract import BootstrapJob
from .generated_contract import supports_alternatives, supports_r
from .project_survival import SurvivalJob
from .visit_contract import digest
from .visit_jobs import KEEP

if TYPE_CHECKING:
    from .worker_pool import Pool


class PolicyError(Exception):
    """A safe explanation for the reviewer, with no configuration contents."""


class Backend(Protocol):
    name: str
    replay_seconds: int

    def environment(self) -> dict: ...
    def review(self, steps: list, inputs: list) -> None: ...
    def lookup(self, job: BootstrapJob | SurvivalJob, handle: str | None) -> dict | None: ...
    def submit(self, job: BootstrapJob | SurvivalJob) -> dict: ...


def rpc(path, payload=None):
    transport = httpx.HTTPTransport(uds=str(bootstrap_pilot.BOOTSTRAP_SOCKET))
    with httpx.Client(transport=transport, trust_env=False, timeout=3) as client:
        url = "http://runner/" + path
        response = client.get(url) if payload is None else client.post(url, json=payload)
        return response.raise_for_status().json()


def environment():
    profile = rpc("")
    if profile.get("mode") != "bootstrap" or not supports_r(profile):
        raise ValueError("Start the current standard analysis runner with R and Python.")
    env = {k: profile[k] for k in ("image", "profile", "r_version")}
    if supports_alternatives(profile):
        env["robust"] = profile["robust"]
    return env


class Local:
    name = "local"

    replay_seconds = KEEP - 300

    def __init__(self, lab):
        self.owner = digest("solvio.lab-compute.v1/" + lab)

    def environment(self):
        return environment()

    def review(self, steps, inputs):
        if any(s["selection"]["method"] == "survival" for s in steps):
            raise PolicyError("Project survival verification requires a configured project worker.")

    def lookup(self, job, handle):
        if handle is not None:
            raise ValueError
        try:
            return rpc(self.owner + "/" + job.key)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
            return None

    def submit(self, job):
        return rpc(self.owner, job.model_dump(exclude_none=True))


def backend_for(lab) -> "Backend | Pool":
    if settings.WORKER_CONFIG:
        from .worker_pool import Pool
        from .worker_pool import load as load_pool

        pool = load_pool(settings.WORKER_CONFIG)
        if pool.lab == lab:
            return Pool(pool)
    if settings.COMPUFAB_CONFIG:
        from .compufab import CompuFab, load

        config = load(settings.COMPUFAB_CONFIG)
        if config.lab == lab:
            return CompuFab(config)
    return Local(lab)


def reviewed_backend(lab, reviewed):
    """A heartbeat can influence a proposal, never change an approved destination."""
    configured = backend_for(lab)
    if (
        reviewed.get("backend", "local") == "local"
        and configured.name == "solvio"
        and settings.BOOTSTRAP_PILOT
    ):
        return Local(lab)
    return configured


def choose_backend(lab, sources, *, survival, preference, pinned=None, stored_model=False):
    """Choose one destination for the whole run, including conditional steps."""
    configured = backend_for(lab)
    remote = configured.name == "solvio"
    if preference == "remote" and not remote:
        raise PolicyError("This project has no Solvio remote workers configured. No job started.")
    if preference == "local" and (
        survival or (configured.name != "local" and not (remote and settings.BOOTSTRAP_PILOT))
    ):
        raise PolicyError(
            "The requested local runner cannot run this project check. No data was dispatched."
        )
    if (
        not remote
        or survival
        or preference == "remote"
        or not settings.BOOTSTRAP_PILOT
        or pinned == "solvio"
    ):
        backend = configured
        env = backend.environment()
    else:
        # With both services enabled, prefer a free remote slot for larger approved
        # files. Small and unlisted files stay on the local R/Python service.
        eligible = all(s.sha256 in configured.config.public_sources for s in sources)
        large = sum(s.size for s in sources) > 1024**2
        agents = configured.available()
        if stored_model:
            # A later derived design can exceed the legacy single-request limit.
            agents = agents.filter(multipart=True)
        if not pinned and preference == "auto" and eligible and large and agents.exists():
            backend = configured
            env = backend.environment()
        else:
            backend = Local(lab)
            try:
                env = backend.environment()
            except (httpx.HTTPError, ValueError, OSError):
                if pinned or preference == "local" or not eligible:
                    raise PolicyError(
                        "Local verification is unavailable. No file was sent to another worker."
                    ) from None
                backend = configured
                env = backend.environment()
    if pinned and backend.name != pinned:
        raise PolicyError("The reviewed destination changed. Review the project check again.")
    return backend, env
