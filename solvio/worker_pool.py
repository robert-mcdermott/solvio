"""Durable, lab-scoped pull queue for standalone Solvio agents."""

import gzip
import hashlib
import json
import os
import re
import time
from datetime import timedelta
from pathlib import Path
from typing import Annotated
from uuid import UUID

from django.conf import settings
from django.db import models, transaction
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from pydantic import Field

from deploy.analysis import robust

from . import endpoint_scan, stream_clinical
from .compute_backend import PolicyError
from .compute_checks import selection
from .db_scope import bind_workspace
from .generated_contract import AdjustedSettings, ExploreSettings
from .models import ComputeAgent, Lab, LabComputation
from .project_survival import SurvivalSettings
from .visit_contract import Contract, Hex, digest

PART = 256 * 1024
MAX_REQUEST = 14_000_000
CUDA = digest((Path(__file__).resolve().parents[1] / "deploy/worker/accelerator.py").read_text())
RESOURCES = dict(cpus=1, memory="768 MiB", disk="128 MiB tmpfs", time_limit="120 seconds")


HexImage = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]


class Policy(Contract):
    lab: str
    # Files that built-in analyses may use. Without a list, the person who approves a run
    # confirms that its files are public, as with generated programs.
    public_sources: list[Hex] | None = None
    r_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    images: list[HexImage] = Field(default_factory=list, max_length=32)
    trajectory_images: list[HexImage] = Field(default_factory=list, max_length=32)
    model_images: list[HexImage] = Field(default_factory=list, max_length=32)
    stream_images: list[HexImage] = Field(default_factory=list, max_length=32)
    gpu_min_rows: int | None = Field(default=None, ge=6, le=50000)
    # Images that may run generated programs. Empty means the feature is off.
    code_images: list[HexImage] = Field(default_factory=list, max_length=32)
    # Leave this out to offer generated code in every workspace. A list limits it: "users"
    # is every signed-in person's own workspace, "user:name" is one of them and "lab:id" is
    # a lab. An empty list turns it off in chat.
    code_workspaces: (
        list[
            Annotated[
                str,
                Field(
                    pattern=r"^(users|user:[^\s:]{1,150}|lab:[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12})$"
                ),
            ]
        ]
        | None
    ) = Field(default=None, max_length=500)
    # Images of workers added on the Workers page. They are left out of a run's environment,
    # so that adding or updating a worker doesn't disturb a run that is under way.
    added: list[HexImage] = Field(default_factory=list, exclude=True)
    added_code: list[HexImage] = Field(default_factory=list, exclude=True)

    def permits(self, sha256):
        return self.public_sources is None or sha256 in self.public_sources

    @property
    def approved(self):
        return self.images + self.added

    @property
    def programs(self):
        """Images that may run generated programs."""
        return (self.code_images if self.lab in settings.COMPUTE_LABS else []) + self.added_code


class Config(Policy):
    """The private policy file."""

    public_sources: list[Hex] = Field(min_length=1)
    images: list[HexImage] = Field(min_length=1, max_length=32)


class Usage(Contract):
    seconds: float = Field(ge=0, le=180, allow_inf_nan=False)
    cpu_seconds: float = Field(ge=0, le=360, allow_inf_nan=False)
    max_process_kib: int = Field(ge=0, le=1024**2)


def load(path):
    try:
        with Path(path).open("rb") as f:
            if os.fstat(f.fileno()).st_mode & 0o077:
                raise ValueError
            c = Config.model_validate_json(f.read())
        if (
            str(UUID(c.lab)) != c.lab
            or set(c.stream_images + c.model_images + c.trajectory_images) - set(c.images)
            or set(c.code_images) & set(c.images)
            or c.added
            or c.added_code
        ):
            raise ValueError
        return c
    except (ValueError, OSError):
        raise PolicyError(
            "Check the private Solvio worker configuration and permissions."
        ) from None


def policy():
    """The policy file, if there is one, together with workers added on the Workers page."""
    from .code_runs import supported

    config = load(settings.WORKER_CONFIG) if settings.WORKER_CONFIG else None
    agents = []
    if supported():
        agents = list(
            ComputeAgent.objects.filter(managed=True, enabled=True, ready__isnull=False)
            .order_by("-ready")
            .values("lab_id", "image", "code_image", "facts")
        )
    if not agents:
        return config
    lab = config.lab if config else str(agents[0]["lab_id"])
    agents = [a for a in agents if str(a["lab_id"]) == lab]
    builtin = [a for a in agents if a["image"]]
    if not config:
        # Results have to come from one version of R, so the latest worker decides.
        version = builtin[0]["facts"]["r_version"] if builtin else "0.0.0"
        config = Policy(lab=lab, r_version=version)
    config.added = sorted(
        {a["image"] for a in builtin if a["facts"]["r_version"] == config.r_version}
    )
    config.added_code = sorted({a["code_image"] for a in agents if a["code_image"]})
    return config


def current():
    config = policy()
    if not config:
        raise PolicyError("No Solvio worker is set up.")
    return config


def labs():
    """Labs whose projects can run the built-in analyses."""
    try:
        config = policy()
    except PolicyError:
        config = None
    return settings.COMPUTE_LABS | ({config.lab} if config and config.added else set())


class Pool:
    name = "solvio"

    def __init__(self, config):
        self.config = config
        self.profile = digest(
            json.dumps(
                [
                    config.model_dump(
                        exclude={
                            k
                            for k in ("stream_images", "model_images", "trajectory_images")
                            if not getattr(config, k)
                        }
                        # Generated programs never share an environment with built-in ones.
                        | {"code_images", "code_workspaces"}
                    ),
                    RESOURCES,
                    CUDA,
                    "worker-v1",
                ],
                sort_keys=True,
            )
        )

    def environment(self):
        return dict(
            backend=self.name,
            profile=self.profile,
            r_version=self.config.r_version,
            resources=RESOURCES,
            robust=digest(Path(robust.__file__).read_text()),
            gpu_min_rows=self.config.gpu_min_rows,
            images=self.config.images,
        )

    def projection(self, spec, data):
        if not self.config.permits(spec.table) or not spec.verify_r:
            raise PolicyError("Only approved file versions can run on this worker pool.")
        rows = spec.rows(data)
        if len(rows) < 6:
            raise PolicyError("Project workers require at least six rows.")
        body = dict(
            method=spec.method,
            transforms=spec.transforms,
            script=spec.script,
            robust=isinstance(spec, ExploreSettings) and spec.robust,
            rows=rows,
        )
        if isinstance(spec, AdjustedSettings):
            body.update(seed=spec.seed, terms=spec.terms)
        return body

    def review(self, steps, inputs):
        for step, data in zip(steps, inputs, strict=True):
            spec = selection(step)
            if isinstance(spec, SurvivalSettings) and len(data) > 1_800_000:
                raise PolicyError("Reduce the survival inputs to fit the 1.8 MB numeric limit.")
            body = self.projection(spec, data)
            limit = MAX_REQUEST if isinstance(spec, AdjustedSettings) else 2_000_000
            if len(json.dumps(body, separators=(",", ":"))) > limit - 500:
                raise PolicyError("Reduce the numeric projection to fit the worker request limit.")

    def request(self, job, target):
        if isinstance(job, stream_clinical.Stage):
            if (
                job.profile != self.profile
                or target["gpu"]
                or target["image"] not in job.images(self.config)
                or not self.config.permits(job.table)
            ):
                raise PolicyError(
                    "Clinical stage needs a reviewed public source and compatible agent."
                )
            request = json.dumps(
                dict(
                    key=job.key,
                    method="trajectory"
                    if job.trajectory
                    else "clinical_models"
                    if job.model
                    else "clinical",
                    stage=job.stage,
                    rows=job.rows,
                    script=endpoint_scan.TRAJECTORY_RULE
                    if job.trajectory
                    else endpoint_scan.RULE
                    if job.model
                    else stream_clinical.RULE,
                ),
                allow_nan=False,
                separators=(",", ":"),
            )
            if len(request) > 2_000_000:
                raise ValueError
            return (
                digest(request),
                gzip.compress(request.encode(), compresslevel=2, mtime=0),
                len(request),
            )
        if (
            job.profile != self.profile
            or digest(job.data) != job.sha256
            or target["image"] not in self.config.approved
        ):
            raise ValueError
        body = self.projection(job.selection, job.data)
        body["key"] = job.key
        if target["gpu"]:
            if (
                not isinstance(job.selection, SurvivalSettings)
                or not self.config.gpu_min_rows
                or job.selection.included < self.config.gpu_min_rows
            ):
                raise ValueError
            body["cuda"] = CUDA
        request = json.dumps(body, allow_nan=False, separators=(",", ":"))
        if len(request) > (
            MAX_REQUEST if isinstance(job.selection, AdjustedSettings) else 2_000_000
        ):
            raise ValueError
        return (
            digest(request),
            gzip.compress(request.encode(), compresslevel=2, mtime=0),
            len(request),
        )

    def available(self):
        return ComputeAgent.objects.filter(
            lab_id=self.config.lab,
            image__in=self.config.approved,
            enabled=True,
            paused=False,
            draining=False,
            run=None,
            code_run=None,
            seen__gte=timezone.now() - timedelta(seconds=20),
        ).order_by(models.F("last_assigned").asc(nulls_first=True), "pk")

    @staticmethod
    def requires_parts(job):
        return isinstance(job.selection, AdjustedSettings) and (
            job.selection.included > 50000 or len(job.data) > 1_800_000
        )

    def reserve(self, run, job):
        now = timezone.now()
        agents = self.available().select_for_update()
        clinical = isinstance(job, stream_clinical.Stage)
        if clinical:
            agents = agents.filter(image__in=job.images(self.config))
        large = not clinical and self.requires_parts(job)
        if large:
            agents = agents.filter(multipart=True)
        threshold = self.config.gpu_min_rows
        prefer = (
            threshold
            and not clinical
            and isinstance(job.selection, SurvivalSettings)
            and job.selection.included >= threshold
        )
        agent = agents.filter(gpu=True, gpu_free=True).first() if prefer else None
        gpu = agent is not None
        if not agent:
            agent = agents.first()
        if not agent:
            return False
        target = dict(alias=agent.alias, image=agent.image, gpu=gpu)
        checksum, packed, size = self.request(job, target)
        if size > 2_000_000 and not agent.multipart:
            return False
        target["checksum"] = checksum
        if not clinical and agent.multipart and (large or len(packed) > PART):
            # One immutable compressed snapshot per active assignment. History,
            # chat polling and the next worker never receive this blob.
            run.transfer = packed
            target.update(packed=hashlib.sha256(packed).hexdigest(), total=len(packed), delivered=0)
            run.save(update_fields=["transfer"])
        run.plan["worker"] = target
        run.plan["remote_run"] = job.key
        run.dispatched = now
        run.save(update_fields=["plan", "dispatched"])
        agent.run = run
        agent.key = job.key
        agent.phase = "pending"
        agent.output = b""
        agent.last_assigned = now
        agent.save()
        return True

    def collect(self, run, job):
        agent = ComputeAgent.objects.select_for_update().filter(run=run, key=job.key).first()
        target = run.plan["worker"]
        if (
            not agent
            or agent.alias != target["alias"]
            or agent.image != target["image"]
            or str(agent.lab_id) != self.config.lab
            or run.plan["remote_run"] != job.key
        ):
            raise PolicyError("Worker assignment missing or changed. No replacement was submitted.")
        online = (
            agent.enabled and agent.seen and agent.seen >= timezone.now() - timedelta(seconds=20)
        )
        if agent.phase == "pending" and not online and not run.plan.get("cancel_requested"):
            # No offer was committed. Both poll and reserve take the lab lock,
            # so a reconnect cannot read this payload after we release it.
            agent.run = None
            agent.phase = agent.key = ""
            agent.save(update_fields=["run", "phase", "key"])
            run.transfer = b""
            run.save(update_fields=["transfer"])
            run.plan.pop("worker")
            run.plan.pop("remote_run")
            run.dispatched = None
            run.save(update_fields=["plan", "dispatched"])
            return dict(state="unassigned")
        if agent.phase not in TERMINAL:
            if not agent.enabled and agent.phase != "pending":
                # Revocation cannot acknowledge a cancellation or stop an
                # already launched computation. Never assign a second copy.
                agent.phase = "missing"
            elif run.plan.get("cancel_requested"):
                if agent.phase == "pending":
                    agent.phase = "cancelled"
                else:
                    agent.phase = "stopping"
                    agent.save(update_fields=["phase"])
            if agent.phase not in TERMINAL:
                if not online:
                    return dict(state="offline")
                return dict(state="running")
        if "packed" in target:
            run.transfer = b""
            run.save(update_fields=["transfer"])
        raw = bytes(agent.output)
        agent.run = None
        agent.key = ""
        agent.output = b""
        agent.save(update_fields=["run", "key", "output", "phase"])
        if agent.phase != "complete":
            return dict(state=agent.phase)
        checksum, packed, size = self.request(job, target)
        result = json.loads(raw)
        if (
            result["request"] != checksum
            or result["run"] != job.key
            or result["r_version"] != self.config.r_version
            or result["cuda"] != (CUDA if target["gpu"] else None)
        ):
            raise ValueError
        usage = Usage.model_validate(result["usage"]).model_dump()
        usage.update(target, bytes=size, compressed=len(packed), request=checksum)
        if isinstance(job, stream_clinical.Stage):
            return dict(state="completed", output=result["output"], usage=usage)
        if target["gpu"]:
            usage["kernel"] = CUDA
        return dict(
            key=job.key,
            table=job.selection.table,
            state="completed",
            profile=self.environment(),
            selection=job.selection.model_dump(),
            sha256=job.sha256,
            output=result["output"],
            finished=int(time.time()),
            usage=usage,
        )


TERMINAL = ("complete", "failed", "cancelled", "missing")


def reply(action, agent=None, payload=b"", checksum="", gpu=False):
    headers = {"Cache-Control": "no-store", "X-Solvio-Action": action}
    if agent:
        headers.update(
            {
                "X-Solvio-Key": agent.key,
                "X-Solvio-Checksum": checksum,
                "X-Solvio-Device": "gpu" if gpu else "cpu",
            }
        )
    return HttpResponse(payload, headers=headers, content_type="application/octet-stream")


def identify(request, lock=False):
    """The worker that sent a request, and its lab. Only a bearer credential counts, never a
    browser session. With a lock, take the lab first, as every edit of it does.
    """
    nobody = None, None
    token = request.headers.get("Authorization", "")
    install = request.headers.get("X-Solvio-Installation", "")
    if (
        not re.fullmatch(r"Bearer [0-9a-f]{64}", token)
        or not re.fullmatch("[0-9a-f]{64}", install)
        or request.COOKIES
        or (settings.PRODUCTION and not request.is_secure())
    ):
        return nobody
    query = ComputeAgent.objects.filter(enabled=True, token_hash=digest(token[7:]))
    lab_id, managed = query.values_list("lab_id", "managed").first() or (None, False)
    listed = settings.WORKER_CONFIG and str(lab_id) in settings.COMPUTE_LABS
    if not lab_id or not (managed or listed):
        return nobody
    if lock:
        lab = Lab.objects.select_for_update().filter(pk=lab_id).first()
        agent = query.select_for_update().filter(lab=lab).first() if lab else None
    else:
        agent = query.select_related("lab").defer("output").first()
        lab = agent.lab if agent else None
    if (
        not agent
        or agent.installation not in ("", install)
        or agent.image != request.headers.get("X-Solvio-Image", "")
        or (managed and not agent.ready)
    ):
        return nobody
    return agent, lab


@csrf_exempt
@require_POST
@transaction.atomic
def poll(request):
    """Serialize with lab edits."""
    agent, lab = identify(request, lock=True)
    if not agent:
        return HttpResponse(status=403)
    managed, install = agent.managed, request.headers["X-Solvio-Installation"]
    agent.multipart = request.headers.get("X-Solvio-Parts") == "1"
    agent.installation = install
    agent.seen = timezone.now()
    agent.gpu_free = request.headers.get("X-Solvio-Free") == "yes" and agent.gpu
    image = request.headers.get("X-Solvio-Code", "")
    known = not managed or image == agent.facts.get("code_image")
    agent.code_image = image if known and re.fullmatch(r"sha256:[0-9a-f]{64}", image) else ""
    space = request.headers.get("X-Solvio-Files", "")
    # A changing number of free bytes says no more than one rounded to 100 MB.
    known = agent.code_image and re.fullmatch(r"[0-9]{1,15}", space)
    agent.file_space = int(space) // 10**8 * 10**8 if known else 0
    agent.cells = bool(agent.code_image) and request.headers.get("X-Solvio-Cells") == "1"
    agent.save(
        update_fields=[
            "installation",
            "seen",
            "gpu_free",
            "multipart",
            "code_image",
            "file_space",
            "cells",
        ]
    )
    response = work(request, agent, lab)
    if agent.recheck and agent.file_space:
        response["X-Solvio-Check"] = "files"
    return response


def work(request, agent, lab):
    """What this worker does next."""
    from .code_runs import exchange
    from .compute_service import eligible, job_for

    code = exchange(request, agent, lab)
    if code:
        return code
    key = request.headers.get("X-Solvio-Key")
    if key:
        if not agent.run_id or agent.key != key or agent.phase in TERMINAL:
            return reply("ack")
        phase = request.headers.get("X-Solvio-State")
        if phase not in (*TERMINAL, "running") or agent.phase == "pending":
            return HttpResponse(status=409)
        if phase == "complete":
            data = request.read(2_000_001)
            if len(data) > 2_000_000:
                return HttpResponse(status=413)
            agent.output = data
        if phase != "running" or agent.phase != "stopping":
            agent.phase = phase
        agent.save(update_fields=["phase", "output"])
        if phase in TERMINAL:
            return reply("ack")
    if not agent.run_id or agent.phase in TERMINAL:
        return reply("idle")
    run = (
        LabComputation.objects.defer("transfer", "inputs")
        .select_related("author", "source__file")
        .get(pk=agent.run_id)
    )
    target = run.plan["worker"]
    gpu = target["gpu"]
    if agent.phase == "stopping" or run.plan.get("cancel_requested"):
        if agent.phase == "pending":
            agent.phase = "cancelled"
            agent.save(update_fields=["phase"])
            return reply("idle")
        return reply("cancel", agent, checksum=target["checksum"], gpu=gpu)
    if agent.phase == "running":
        return reply("lookup", agent, checksum=target["checksum"], gpu=gpu)
    if run.state not in ("running", "waiting"):
        return reply("idle")
    bind_workspace(run.author_id, lab.pk)
    try:
        pool = Pool(current())
    except PolicyError:
        return HttpResponse(status=503)
    if (
        not eligible(run, lab)
        or pool.config.lab != str(lab.pk)
        or pool.environment() != run.plan["environment"]
        or agent.image != target["image"]
        or target["alias"] != agent.alias
        or (gpu and not agent.gpu)
    ):
        return reply("idle")
    if "packed" in target:
        return transfer_part(request, run, agent, target)
    if "single" in run.plan:
        from .compute_checks import verify_branch

        try:
            verify_branch(run, len(run.results))
        except (ValueError, TypeError, IndexError, KeyError):
            return HttpResponse(status=409)
    if run.plan.get("stream"):
        from .stream_jobs import verify

        try:
            verify(run)
            job = stream_clinical.job(run)
        except (ValueError, TypeError, IndexError, KeyError):
            return HttpResponse(status=409)
    else:
        job = job_for(run, len(run.results))
    checksum, payload, _ = pool.request(job, target)
    if agent.key != job.key or checksum != target["checksum"]:
        return HttpResponse(status=409)
    agent.phase = "offered"
    agent.save(update_fields=["phase"])
    return reply("submit", agent, payload, checksum, gpu)


def transfer_part(request, run, agent, target):
    """Resume only an authenticated prefix of this installation's approved job."""
    if not agent.multipart or agent.key != run.plan["remote_run"]:
        return HttpResponse(status=409)
    payload = bytes(run.transfer)
    if len(payload) != target["total"] or hashlib.sha256(payload).hexdigest() != target["packed"]:
        return HttpResponse(status=409)
    offset = 0
    resume = request.headers.get("X-Solvio-Resume", "")
    if resume:
        fields = resume.split(":")
        if len(fields) != 3 or not re.fullmatch(r"[0-9]{1,8}", fields[1]):
            return HttpResponse(status=400)
        end = int(fields[1])
        # A stale worker directory or a torn local write restarts at byte zero.
        if (
            fields[0] == agent.key
            and end <= len(payload)
            and hashlib.sha256(payload[:end]).hexdigest() == fields[2]
        ):
            offset = end
    chunk = payload[offset : offset + PART]
    agent.phase = "offered"
    agent.save(update_fields=["phase"])
    target["delivered"] = offset + len(chunk)
    run.save(update_fields=["plan"])
    response = reply("part", agent, chunk, target["checksum"], target["gpu"])
    response["X-Solvio-Offset"] = str(offset)
    response["X-Solvio-Total"] = str(len(payload))
    response["X-Solvio-Packed"] = target["packed"]
    response["X-Solvio-Part"] = hashlib.sha256(chunk).hexdigest()
    return response
