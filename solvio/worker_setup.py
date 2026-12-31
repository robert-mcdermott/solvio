"""Add, watch and remove workers from the Workers page, and set them up with one command.

An administrator chooses a name and what the worker runs. Solvio answers with a command that
holds a one-time code. The command fetches deploy/worker/setup.py, which exchanges the code for
the worker's own credential, builds what it needs from the files sent here, and starts the agent.
"""

import gzip
import hashlib
import io
import re
import secrets
import tarfile
from datetime import timedelta
from functools import lru_cache, wraps
from pathlib import Path
from typing import Literal

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from pydantic import Field, ValidationError

from .access import body, error, limited
from .audit import record
from .code_runs import supported
from .labs import new_lab
from .models import CodeRun, ComputeAgent, Lab, LabComputation
from .visit_contract import Contract, digest
from .worker_pool import HexImage, policy

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "deploy/worker/setup.py"
SOURCES = ("deploy/analysis", "deploy/build_images.py", "deploy/code", "deploy/worker")
SOURCES += ("solvio/methods",)
# These check a build. A change to them alone doesn't make a worker out of date.
CHECKS = re.compile(r"(^|/)(test_[^/]*|[^/]*_test\.go|check_[^/]*|build_images\.py|setup\.py)$")
CODE_LIFE = timedelta(hours=24)
# The setup command reports at least every 30 seconds.
SILENT = timedelta(seconds=120)
OFFLINE = timedelta(seconds=60)
NAME = r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}$"
HOST = r"^([A-Za-z0-9_][A-Za-z0-9_.-]*@)?[A-Za-z0-9][A-Za-z0-9.-]*$"
ORIGIN = r"https://[A-Za-z0-9][A-Za-z0-9.-]*(:[0-9]{1,5})?"
LOOPBACK = r"http://(127\.0\.0\.1|localhost)(:[0-9]{1,5})?"


class Limits(Contract):
    """What one generated program may use. The worker's own file enforces it."""

    cpus: int = Field(default=4, ge=1, le=64)
    memoryMB: int = Field(default=8192, ge=512, le=262144)
    seconds: int = Field(default=600, ge=60, le=3600)
    # Disk space for the large files that programs read. Zero refuses them.
    filesGB: int = Field(default=50, ge=0, le=100_000)


def full(limits):
    """The limits with the standard value for one that is newer than the worker."""
    return Limits.model_validate(limits).model_dump()


class Choice(Contract):
    name: str = Field(pattern=NAME)
    code: bool = True
    builtin: bool = False
    limits: Limits = Limits()
    connection: Literal["network", "ssh"]
    server: str = Field(default="", max_length=300)
    host: str = Field(default="", max_length=200)
    lab: str = ""


class Facts(Contract):
    """Reported by the machine, so shown and never trusted."""

    engine: Literal["docker", "podman"]
    arch: str = Field(max_length=32)
    cpus: int = Field(ge=1, le=100_000)
    memoryMB: int = Field(ge=1, le=10**9)


class Ready(Contract):
    image: HexImage | Literal[""] = ""
    code_image: HexImage | Literal[""] = ""
    r_version: str = Field(default="", pattern=r"^(\d+\.\d+\.\d+)?$")
    release: str = Field(pattern=r"^[0-9a-f]{64}$")
    limits: Limits
    facts: Facts


@lru_cache(maxsize=1)
def bundle():
    """What a worker needs to build its programs, and a digest of the parts that end up in them."""
    names = []
    for source in map(ROOT.joinpath, SOURCES):
        for path in [source] if source.is_file() else source.rglob("*"):
            parts = path.relative_to(ROOT).parts
            # Leave out caches and environments. The ignore files keep them out of a build too.
            hidden = [p for p in parts if p.startswith(".") or p == "__pycache__"]
            if path.is_file() and set(hidden) <= {".dockerignore", ".containerignore"}:
                names.append("/".join(parts))
    out, seal = io.BytesIO(), hashlib.sha256()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for name in sorted(names):
            data = (ROOT / name).read_bytes()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            tar.addfile(info, io.BytesIO(data))
            if name.startswith("deploy/") and not CHECKS.search(name):
                seal.update(f"{name}\0{hashlib.sha256(data).hexdigest()}\n".encode())
    return gzip.compress(out.getvalue(), mtime=0), seal.hexdigest()


def may_manage(user):
    return bool(user.is_authenticated and user.is_active and user.is_staff and user.is_superuser)


def administrator(view):
    @wraps(view)
    def checked(request, *args, **kwargs):
        if not may_manage(request.user):
            return error("Only a Solvio administrator can manage workers.", 403)
        if not supported():
            return error("Workers aren't available with the restricted database profile.", 409)
        return view(request, *args, **kwargs)

    return checked


def command(request, agent, code=""):
    """The one line to paste. It sets up a new worker, or updates one that has its credential."""
    setup = agent.setup
    if setup["connection"] == "ssh":
        action = f"--code {code}" if code else "--update"
        # The launcher can use another port than the one that connect_worker expects.
        action += "" if request.get_port() in ("8430", "80") else f" --port {request.get_port()}"
        return f"uv run manage.py connect_worker {setup['host']} {action}"
    server = setup["server"]
    given = f"SOLVIO_CODE={code} " if code else ""
    return f"curl -fsS {server}/api/worker/setup | {given}python3 - {server}"


def state(agent, now):
    # The setup steps apply only to workers added on the page.
    if agent.managed and not agent.ready:
        if agent.code_hash:
            return "waiting" if agent.code_expires > now else "expired"
        if agent.failed:
            return "failed"
        return "setup" if agent.step_at and agent.step_at > now - SILENT else "stopped"
    if not agent.seen or agent.seen <= now - OFFLINE:
        return "offline"
    if agent.paused:
        return "paused"
    return "busy" if agent.run_id or agent.code_run_id else "ready"


def describe(request, agent, now):
    facts, setup = agent.facts, agent.setup
    item = dict(
        id=agent.pk,
        name=agent.alias,
        state=state(agent, now),
        managed=agent.managed,
        busy=bool(agent.run_id or agent.code_run_id),
        code=setup.get("code", bool(agent.code_image)),
        builtin=setup.get("builtin", bool(agent.image)),
        seen=agent.seen,
        lastJob=agent.last_assigned,
    )
    if not agent.managed:
        return item
    settings_differ = agent.ready and (
        any(facts.get(k) != setup[k] for k in ("code", "builtin"))
        or full(facts.get("limits") or {}) != full(setup["limits"])
    )
    newer = "Solvio has a newer version of this worker's programs."
    if setup["code"] and "filesGB" not in (facts.get("limits") or {}):
        newer += " Until you update, it can't read files over 50 MB."
    updating = agent.ready and agent.step and agent.step_at > now - SILENT
    return item | dict(
        step=agent.step if updating or not agent.ready else "",
        failed=agent.failed,
        expires=agent.code_expires if agent.code_hash else None,
        connection=setup["connection"],
        host=setup["host"],
        limits=full(setup["limits"]),
        machine=facts.get("machine"),
        update=newer
        if agent.ready and facts.get("release") != bundle()[1]
        else "The new settings apply after an update."
        if settings_differ
        else "",
        command="" if agent.code_hash else command(request, agent),
    )


def overview(request, **extra):
    now = timezone.now()
    agents = ComputeAgent.objects.filter(enabled=True).defer("output").order_by("alias")
    lab = home()
    return JsonResponse(
        dict(
            workers=[describe(request, a, now) for a in agents],
            lab=str(lab.pk) if lab else None,
            fixed=bool(settings.WORKER_CONFIG),
            # A shared server has an address of its own, so its workers don't need SSH.
            ssh=not settings.PRODUCTION,
            labs=[
                dict(id=str(pk), name=name)
                for pk, name in Lab.objects.filter(owner=request.user)
                .order_by("name")
                .values_list("pk", "name")
            ],
            **extra,
        ),
        headers={"Cache-Control": "no-store"},
    )


def home():
    """The lab that the workers belong to. All workers share one."""
    config = policy()
    if config:
        return Lab.objects.filter(pk=config.lab).first()
    agent = ComputeAgent.objects.filter(managed=True, enabled=True).select_related("lab").first()
    return agent.lab if agent else None


def choose_lab(request, wanted):
    """Keep every worker in one lab. Only the built-in analyses depend on which one."""
    lab = home()
    if wanted and (not lab or str(lab.pk) != wanted):
        chosen = Lab.objects.filter(owner=request.user, pk=wanted).first()
        if not chosen:
            raise ValueError("Choose a lab that you own.")
        if settings.WORKER_CONFIG:
            raise ValueError("The worker policy file on the server sets the lab.")
        if lab:
            workers = ComputeAgent.objects.filter(lab=lab, managed=True, enabled=True)
            if (
                workers.exclude(run=None, code_run=None).exists()
                or CodeRun.objects.filter(lab=lab, state__in=("queued", "running")).exists()
                or LabComputation.objects.filter(
                    source__file__project__lab=lab, state__in=("queued", "running", "waiting")
                ).exists()
            ):
                raise ValueError("Wait for the running analyses to finish before changing the lab.")
            workers.update(lab=chosen)
        return chosen
    owned = Lab.objects.filter(owner=request.user).order_by("name", "pk")
    return lab or owned.first() or new_lab(request.user, "Workers")


def issue(agent):
    code = secrets.token_hex(16)
    agent.code_hash, agent.code_expires = digest(code), timezone.now() + CODE_LIFE
    return code


@administrator
@require_http_methods(["GET", "POST"])
@transaction.atomic
def workers(request):
    """Show every worker, or add one and return its setup command once."""
    if request.method == "GET":
        return overview(request)
    try:
        choice = Choice.model_validate(body(request))
    except ValidationError:
        return error("Check the name, the address and the limits.")
    if not (choice.code or choice.builtin):
        return error("Choose what this worker runs.")
    server = choice.server.rstrip("/")
    if choice.connection == "ssh":
        server = ""
        if settings.PRODUCTION:
            return error("Give the address of this Solvio server.")
        if not re.fullmatch(HOST, choice.host):
            return error("Give the worker's SSH login, such as name@server.")
    elif not re.fullmatch(ORIGIN, server) and (
        settings.PRODUCTION or not re.fullmatch(LOOPBACK, server)
    ):
        return error("Give the address of this Solvio server, starting with https://")
    try:
        lab = choose_lab(request, choice.lab if choice.builtin else "")
    except ValueError as exc:
        return error(str(exc), 409)
    lab = Lab.objects.select_for_update().get(pk=lab.pk)
    if ComputeAgent.objects.filter(lab=lab, alias=choice.name, enabled=True).exists():
        return error("Another worker has that name.", 409)
    agent = ComputeAgent(
        lab=lab,
        alias=choice.name,
        managed=True,
        # Nobody holds this credential. The setup command replaces it.
        token_hash=digest(secrets.token_hex(32)),
        setup=dict(
            code=choice.code,
            builtin=choice.builtin,
            limits=choice.limits.model_dump(),
            connection=choice.connection,
            server=server.replace("//localhost", "//127.0.0.1"),
            host=choice.host if choice.connection == "ssh" else "",
        ),
    )
    code = issue(agent)
    agent.save()
    record(lab, request.user, "Worker added", name=agent.alias)
    return overview(request, added=agent.pk, setupCommand=command(request, agent, code))


class Change(Contract):
    action: Literal["pause", "resume", "remove", "code", "settings"]
    limits: Limits | None = None
    code: bool | None = None
    builtin: bool | None = None


@administrator
@require_POST
@transaction.atomic
def worker(request, pk):
    try:
        change = Change.model_validate(body(request))
    except ValidationError:
        return error("Check the settings and try again.")
    found = ComputeAgent.objects.filter(pk=pk, enabled=True)
    lab = Lab.objects.select_for_update().filter(pk__in=found.values("lab")).first()
    agent = found.select_for_update().first()
    if not lab or not agent:
        return error("This worker was removed.", 404)
    extra = {}
    if change.action == "remove":
        # A job that it already has ends as lost. No other worker repeats it.
        agent.enabled, agent.code_hash = False, ""
    elif change.action in ("pause", "resume"):
        agent.paused = change.action == "pause"
    elif not agent.managed:
        return error("This worker was registered by hand. Change it on the worker itself.", 409)
    elif change.action == "code":
        if agent.run_id or agent.code_run_id:
            return error("Wait until this worker has finished its job.", 409)
        extra = dict(added=agent.pk, setupCommand=command(request, agent, issue(agent)))
    else:
        wanted = agent.setup | {
            k: v for k, v in change.model_dump(exclude={"action"}).items() if v is not None
        }
        if not (wanted["code"] or wanted["builtin"]):
            return error("Choose what this worker runs.")
        agent.setup = wanted
    agent.save()
    action = dict(code="new setup command", settings="settings changed", resume="resumed")
    done = dict(pause="paused", remove="removed") | action
    record(lab, request.user, "Worker " + done[change.action], name=agent.alias)
    return overview(request, **extra)


def machine(view):
    """Requests from the setup command. They carry a credential and never a browser session."""

    @wraps(view)
    def checked(request):
        if request.COOKIES or (settings.PRODUCTION and not request.is_secure()):
            return HttpResponse(status=403)
        token = request.headers.get("Authorization", "")
        if not supported() or not re.fullmatch(r"Bearer [0-9a-f]{64}", token):
            return HttpResponse(status=403)
        found = ComputeAgent.objects.filter(
            managed=True, enabled=True, token_hash=digest(token[7:])
        )
        with transaction.atomic():
            # The same order of locks as a poll.
            lab = Lab.objects.select_for_update().filter(pk__in=found.values("lab")).first()
            agent = found.select_for_update().first()
            if not lab or not agent:
                return HttpResponse(status=403)
            return view(request, agent)

    return csrf_exempt(checked)


@require_GET
def script(request):
    """The setup program. It holds no secret."""
    return HttpResponse(
        SCRIPT.read_bytes(),
        content_type="text/x-python; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@csrf_exempt
@require_POST
@transaction.atomic
def enroll(request):
    """Exchange a one-time code for this worker's own credential."""
    if request.COOKIES or (settings.PRODUCTION and not request.is_secure()):
        return HttpResponse(status=403)
    if limited(request, "worker-enroll", 30):
        return error("Too many attempts. Try again in a minute.", 429)
    code = body(request).get("code")
    agent = None
    if supported() and isinstance(code, str) and re.fullmatch("[0-9a-f]{32}", code):
        agent = (
            ComputeAgent.objects.select_for_update()
            .filter(
                managed=True,
                enabled=True,
                code_hash=digest(code),
                code_expires__gt=timezone.now(),
            )
            .first()
        )
    if not agent:
        return error("This setup code was used before or has expired. Get a new one.", 403)
    if agent.run_id or agent.code_run_id:
        return error("This worker has a job. Try again when it has finished.", 409)
    token = secrets.token_hex(32)
    agent.token_hash, agent.code_hash, agent.code_expires = digest(token), "", None
    agent.installation = agent.image = agent.code_image = ""
    agent.ready = agent.seen = None
    agent.facts = {}
    report(agent, "Setup started")
    agent.save()
    return JsonResponse(
        dict(token=token, name=agent.alias), status=201, headers={"Cache-Control": "no-store"}
    )


def report(agent, step, failed=False):
    agent.step = "".join(c if c.isprintable() else " " for c in step).strip()[:200]
    agent.step_at, agent.failed = timezone.now(), failed


@machine
@require_GET
def sources(request, agent):
    data, release = bundle()
    return HttpResponse(
        data,
        content_type="application/gzip",
        headers={"Cache-Control": "no-store", "X-Solvio-Release": release},
    )


class Progress(Contract):
    step: str = Field(max_length=1000)
    failed: bool = False


@machine
@require_POST
def progress(request, agent):
    """Show the current step on the Workers page, and tell the command what to set up."""
    try:
        now = Progress.model_validate(body(request))
    except ValidationError:
        return HttpResponse(status=400)
    report(agent, now.step, now.failed)
    if now.failed:
        # A failed update leaves the installed worker as it was.
        agent.draining = False
    agent.save(update_fields=["step", "step_at", "failed", "draining"])
    setup = agent.setup
    return JsonResponse(
        dict(
            name=agent.alias,
            code=setup["code"],
            builtin=setup["builtin"],
            limits=full(setup["limits"]),
            connected=bool(agent.ready and agent.seen and agent.seen > agent.ready),
        ),
        headers={"Cache-Control": "no-store"},
    )


@machine
@require_POST
def ready(request, agent):
    """Accept what the worker built. A worker that is busy finishes its job first."""
    try:
        built = Ready.model_validate(body(request))
    except ValidationError:
        return HttpResponse(status=400)
    if not (built.image or built.code_image) or built.image == built.code_image:
        return HttpResponse(status=400)
    if bool(built.image) != bool(built.r_version):
        return HttpResponse(status=400)
    if agent.run_id or agent.code_run_id:
        agent.draining = True
        report(agent, "Waiting for the current job to finish")
        agent.save(update_fields=["draining", "step", "step_at", "failed"])
        return JsonResponse(dict(wait=True), status=409)
    agent.image, agent.code_image = built.image, built.code_image
    agent.draining = False
    agent.ready = timezone.now()
    agent.facts = dict(
        code_image=built.code_image,
        code=bool(built.code_image),
        builtin=bool(built.image),
        r_version=built.r_version,
        release=built.release,
        limits=built.limits.model_dump(),
        machine=built.facts.model_dump(),
    )
    report(agent, "Starting the worker")
    agent.save()
    return JsonResponse(dict(ok=True))
