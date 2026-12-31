"""Queue generated programs for remote workers. Nothing in this process runs them."""

import base64
import binascii
import gzip
import hashlib
import json
import re
from datetime import timedelta
from typing import Annotated, Literal

from django.db import connection, transaction
from django.db.models import BooleanField, ExpressionWrapper, Q
from django.utils import timezone
from pydantic import Field, model_validator

from . import code_files, large_files, methods
from .access import denied_projects, is_guest, role_for
from .compute_backend import PolicyError
from .db_scope import bind_workspace
from .models import CodeInput, CodeRun, ComputeAgent, Lab, Preference, Turn
from .visit_contract import Contract, Hex, digest

# Keep these in step with deploy/code/sandbox.py and deploy/worker/driver.sh.
MAX_REQUEST = 14_000_000
MAX_REPLY = 17_000_000
MAX_FILES = 20
MAX_BYTES = 12_000_000
MAX_SECONDS = 3600
FINISHED = ("complete", "failed", "cancelled")
ACTIVE = ("queued", "running")
CHAT_SECONDS = 600
SHOWN_WORKERS = 20
# A question waits this long for a free worker.
QUEUE = timedelta(minutes=30)
KEEP_INPUTS = timedelta(hours=24)
Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")]
Log = Annotated[str, Field(max_length=20_000)]


class Output(Contract):
    name: Name
    size: int = Field(ge=0, le=MAX_BYTES)
    sha256: Hex
    data: str

    def content(self):
        try:
            data = base64.b64decode(self.data, validate=True)
        except binascii.Error:
            raise ValueError("Unreadable output") from None
        if len(data) != self.size or hashlib.sha256(data).hexdigest() != self.sha256:
            raise ValueError("Output does not match its description")
        return data


class Rejected(Contract):
    name: str = Field(max_length=80)
    why: Literal["type", "name", "count", "size", "unreadable", "missing"]


class Reply(Contract):
    """The program can forge anything here except the request digest check below."""

    request: Hex
    run: str
    exit: int | None
    reason: Literal["ok", "error", "timeout", "memory", "log_limit"]
    seconds: float = Field(ge=0, le=MAX_SECONDS + 120, allow_inf_nan=False)
    stdout: Log
    stderr: Log
    files: list[Output] = Field(max_length=MAX_FILES)
    rejected: list[Rejected] = Field(max_length=MAX_FILES)

    @model_validator(mode="after")
    def consistent(self):
        names = [f.name for f in self.files]
        if len(set(names)) != len(names) or sum(f.size for f in self.files) > MAX_BYTES:
            raise ValueError("Unexpected outputs")
        if (self.reason == "ok") != (self.exit == 0):
            raise ValueError("Conflicting status")
        return self


def enabled(lab, config):
    return bool(config.programs and config.lab == str(lab.pk))


def workspace_allowed(user, lab, config):
    """Whether this person may ask for generated code in this workspace."""
    if not config.programs:
        return False
    if not user.is_active or is_guest(user):
        return False
    listed = config.code_workspaces
    if lab:
        named = listed is None or f"lab:{lab.pk}" in listed
        return named and role_for(lab, user.pk) in ("owner", "editor")
    return listed is None or "users" in listed or f"user:{user.username}" in listed


def supported():
    """The restricted PostgreSQL profile has no policies for these tables yet."""
    if connection.vendor != "postgresql":
        return True
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regprocedure('public.solvio_claim()') IS NULL")
        return cursor.fetchone()[0]


def available(user, lab):
    """What the chat needs to offer generated code here, or None.

    It is on wherever a worker can run it. Each person can switch it off for themselves.
    """
    from .worker_pool import policy

    if not user.is_authenticated:
        return None
    try:
        config = policy()
    except PolicyError:
        return None
    if not config or not workspace_allowed(user, lab, config) or not supported():
        return None
    # A worker that hasn't connected for a day no longer counts as available.
    now = timezone.now()
    agents = list(
        ComputeAgent.objects.filter(
            lab_id=config.lab,
            enabled=True,
            code_image__in=config.programs,
            seen__gt=now - timedelta(days=1),
        )
        .defer("output")
        .order_by("-seen")[:SHOWN_WORKERS]
    )
    if not agents:
        return None
    workers = [
        dict(
            name=agent.alias,
            state="offline"
            if agent.seen <= now - timedelta(seconds=60)
            else "paused"
            if agent.paused
            else "busy"
            if agent.run_id or agent.code_run_id
            else "ready",
        )
        for agent in agents
    ]
    return dict(
        online=any(w["state"] in ("ready", "busy") for w in workers),
        workers=sorted(workers, key=lambda w: w["name"]),
        seconds=CHAT_SECONDS,
        # The most that one question can read from files that stay on a worker.
        space=max(agent.file_space for agent in agents),
        # The same for single-cell files, which older workers can't open.
        cells=max(agent.file_space if agent.cells else 0 for agent in agents),
        enabled=not Preference.objects.filter(user=user, generated_code=False).exists(),
    )


def ready(user, lab):
    """Whether this person can start a question with generated code here."""
    found = available(user, lab)
    return bool(found and found["enabled"])


def chat_allowed(run, config):
    """Check the question again each time its program could move."""
    turn = Turn.objects.select_related("thread__owner", "thread__lab").filter(pk=run.turn_id)
    turn = turn.first()
    if not turn or turn.status != "running":
        return False
    thread = turn.thread
    if thread.lab and thread.lab.owner_id != thread.owner_id:
        hidden = denied_projects(thread.lab, thread.owner_id)
        if hidden.filter(project_id__in=[thread.project_id, turn.project_origin]).exists():
            return False
    return thread.owner_id == run.author_id and workspace_allowed(thread.owner, thread.lab, config)


def allowed(run, lab, config):
    if "preview" in run.plan:
        # Solvio's own reader describes a stored file, and the program came from nobody.
        home = run.plan["preview"]["lab"]
        found = Lab.objects.filter(pk=home).first() if home else None
        gone = bool(home) and not found
        return enabled(lab, config) and not gone and workspace_allowed(run.author, found, config)
    if "chat" in run.plan:
        # The person confirmed that these files are public when they approved the run.
        return enabled(lab, config) and chat_allowed(run, config)
    return (
        enabled(lab, config)
        and run.author.is_active
        and not is_guest(run.author)
        and role_for(lab, run.author_id) in ("owner", "editor")
        and all(config.permits(f["sha256"]) for f in run.plan["files"])
    )


def submit(
    user,
    lab,
    language,
    program,
    files,
    *,
    seconds=600,
    turn=None,
    purpose="",
    mounts=(),
    count=0,
    preview=None,
):
    """Queue one program with named input files. The caller has the researcher's approval.

    mounts are stored files that the worker fetches. With count, the rows of each group in them are
    counted after the program, within this many seconds from its start.
    """
    from .worker_pool import current

    config = current()
    if language not in ("python", "r") or not 10 <= seconds <= MAX_SECONDS:
        raise PolicyError("Choose Python or R and a limit from 10 seconds to one hour.")
    if not program.strip() or len(program) > 200_000:
        raise PolicyError("Provide a program of up to 200,000 characters.")
    if len(files) + len(mounts) > MAX_FILES or any(
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", name)
        for name in [*files, *(m["name"] for m in mounts)]
    ):
        raise PolicyError("Use up to 20 inputs with simple file names.")
    listed = [
        dict(name=name, size=len(data), sha256=hashlib.sha256(data).hexdigest())
        for name, data in files.items()
    ]
    run = CodeRun(
        lab=lab,
        author=user,
        language=language,
        program=program,
        turn=turn,
        plan=dict(
            files=listed,
            seconds=seconds,
            **({"chat": str(turn.pk)} if turn else {}),
            **({"purpose": purpose} if purpose else {}),
            **({"mounts": mounts} if mounts else {}),
            **({"preview": preview} if preview else {}),
        ),
    )
    if not allowed(run, lab, config):
        raise PolicyError(
            "This lab, account or file is not approved for generated code on remote workers."
        )
    # The program that describes a file gets its place and not a name for it.
    links = (
        {m["name"]: large_files.path(m) for m in mounts} if purpose != large_files.PURPOSE else {}
    )
    reader = large_files.READER.read_text() if count else ""
    language, program, files = code_files.job(language, program, files, links, reader, count)
    request = json.dumps(
        dict(
            key=run.pk.hex,
            language=language,
            program=program,
            seconds=seconds,
            files=[
                dict(name=name, data=base64.b64encode(data).decode())
                for name, data in files.items()
            ],
        ),
        separators=(",", ":"),
    )
    if len(request) > MAX_REQUEST:
        raise PolicyError(code_files.TOO_DENSE)
    packed = gzip.compress(request.encode(), compresslevel=6, mtime=0)
    if len(packed) > MAX_REQUEST:
        raise PolicyError(code_files.TOO_DENSE)
    run.transfer = packed
    run.plan.update(
        remote_run=run.pk.hex,
        worker=dict(
            checksum=digest(request),
            packed=hashlib.sha256(packed).hexdigest(),
            total=len(packed),
            delivered=0,
            gpu=False,
        ),
    )
    run.save()
    return run


def close(run, state, note, *, output=b""):
    run.state, run.note, run.output, run.transfer = state, note, output, b""
    run.finished = timezone.now()
    run.save()
    if "preview" in run.plan:
        large_files.previewed(run)
    if run.turn_id:
        # Hand the question back to the research worker to read the outcome.
        Turn.objects.filter(pk=run.turn_id, status="running").update(
            started=None,
            stage="Checking the answer"
            if run.plan.get("purpose") in ("repeat", "second")
            else "Checking the result",
        )


def submit_chat(turn, language, program, purpose="", extra=None):
    """Queue the next program for a question the researcher approved."""
    from .worker_pool import current

    config = current()
    pinned = turn.plan["generated"]["files"]
    lab = Lab.objects.get(pk=config.lab)
    mounts = large_files.mounts(pinned)
    if purpose == large_files.PURPOSE:
        # Read the new files, and nothing else.
        pinned, mounts = [], large_files.mounts(large_files.unread(turn.plan["generated"]))
    pinned = [f for f in pinned if not f.get("mounted")]
    inputs = CodeInput.objects.in_bulk([f["input"] for f in pinned])
    files = {}
    for f in pinned:
        saved = next((i for k, i in inputs.items() if str(k) == f["input"]), None)
        if not saved or saved.sha256 != f["sha256"]:
            raise PolicyError("The uploaded files were removed. Attach them and ask again.")
        files[f["name"]] = code_files.contents(saved)
    count = 0
    if mounts and purpose in ("", "second"):
        # Leave time to end before the worker's own limit.
        count = min(CHAT_SECONDS, large_files.limits(mounts)["seconds"]) - 15
    files.update(extra or {})
    if language == "python":
        files.update(methods.attached(program))
    return submit(
        turn.thread.owner,
        lab,
        language,
        program,
        files,
        seconds=CHAT_SECONDS,
        turn=turn,
        purpose=purpose,
        mounts=mounts,
        count=count,
    )


def cancel_chat(turn_id):
    for run in CodeRun.objects.filter(turn_id=turn_id, state__in=ACTIVE).only("pk", "lab_id"):
        cancel(run)


def cancel(run):
    """Withdraw a queued run at once. Ask the worker to stop one it already has."""
    with transaction.atomic():
        Lab.objects.select_for_update().get(pk=run.lab_id)
        run = CodeRun.objects.select_for_update().filter(pk=run.pk).first()
        if run and run.state == "queued":
            close(run, "cancelled", "Stopped before it started.")
        elif run and run.state == "running":
            run.plan["cancel_requested"] = True
            run.save(update_fields=["plan", "updated"])
        return run


# Shown while a check of a finished answer runs.
READING = "Reading the file on a worker"
CHECKING = {
    large_files.PURPOSE: READING,
    "repeat": "Checking the answer · running it again",
    "second": "Checking the answer · running a second program",
    "example": "Running the example",
    "trial": "Running the method on the example",
}
REASONS = {
    "ok": "Finished.",
    "error": "The program stopped with an error.",
    "timeout": "The program reached its time limit.",
    "memory": "The program ran out of memory.",
    "log_limit": "The program printed too much.",
}


def collect(run, phase, raw, why=""):
    """Check a worker's last word and save the result once."""
    if phase == "cancelled":
        close(run, "cancelled", large_files.DELETED if run.plan.get("deleted") else "Stopped.")
    elif phase == "missing":
        close(run, "failed", "The worker lost this run. It was not started again.")
    elif phase == "failed" and why in large_files.FAILURES:
        close(run, "failed", large_files.FAILURES[why])
    elif phase == "failed":
        close(run, "failed", "The container stopped without returning a result.")
    else:
        try:
            reply = Reply.model_validate_json(raw)
            if reply.request != run.plan["worker"]["checksum"] or reply.run != run.pk.hex:
                raise ValueError
            for item in reply.files:
                item.content()
        except ValueError:
            close(run, "failed", "The worker returned an unreadable result.")
            return
        close(
            run,
            "complete" if reply.reason == "ok" else "failed",
            REASONS[reply.reason],
            output=gzip.compress(reply.model_dump_json().encode(), mtime=0),
        )


def result(run):
    reply = opened(run)
    if reply and run.plan.get("mounts"):
        # Solvio wrote this one. The checks read it, and nobody else needs it.
        reply.files = [f for f in reply.files if f.name != code_files.COUNTS]
    return reply


def opened(run):
    return Reply.model_validate_json(gzip.decompress(bytes(run.output))) if run.output else None


def release(agent):
    agent.code_run = None
    agent.key = agent.phase = ""
    agent.save(update_fields=["code_run", "key", "phase"])


LATER = ExpressionWrapper(Q(plan__has_key="preview"), output_field=BooleanField())


def waiting(lab):
    """The queued runs of a lab, a few at a time. Those that a worker can't take hide none behind them."""
    seen = []
    while True:
        # Questions go before previews of files.
        found = list(
            CodeRun.objects.select_for_update(of=("self",))
            .select_related("author")
            .filter(lab=lab, state="queued")
            .exclude(pk__in=seen)
            .order_by(LATER, "created")[:20]
        )
        yield from found
        if len(found) < 20:
            return
        seen += [run.pk for run in found]


def claim(agent, lab, config, image):
    """Give an idle worker the oldest permitted run it is able to execute."""
    if not enabled(lab, config) or image not in config.programs or not agent.multipart:
        return False
    if agent.paused or agent.draining:
        return False
    for run in waiting(lab):
        if not allowed(run, lab, config):
            close(run, "failed", "Access changed before this run started.")
            continue
        if not large_files.present(run):
            close(run, "failed", large_files.DELETED)
            continue
        if not large_files.suits(agent, run, config.programs):
            continue
        run.plan["worker"].update(alias=agent.alias, image=image)
        run.state, run.note, run.started = "running", "Sent to a worker.", timezone.now()
        run.save()
        agent.code_run, agent.key, agent.phase = run, run.pk.hex, "offered"
        agent.last_assigned = timezone.now()
        agent.save(update_fields=["code_run", "key", "phase", "last_assigned"])
        show(run)
        return True
    return False


def show(run, stage=""):
    """Say what the worker does for a question. Without a stage, it runs the program."""
    if "preview" in run.plan:
        CodeRun.objects.filter(pk=run.pk, state="running").update(note=stage or READING)
        return
    if not run.turn_id:
        return
    if not stage and not (stage := CHECKING.get(run.plan.get("purpose"))):
        stage = f"Running the program · attempt {len(run.turn.plan['generated']['attempts'])}"
    Turn.objects.filter(pk=run.turn_id, status="running").exclude(stage=stage).update(stage=stage)


def exchange(request, agent, lab):
    """One poll about generated code. Return nothing to continue with other work."""
    from django.http import HttpResponse

    from .worker_pool import TERMINAL, current, reply, transfer_part

    image = agent.code_image
    key = request.headers.get("X-Solvio-Key")
    if agent.run_id or (key and not agent.code_run_id):
        return None
    try:
        config = current()
    except PolicyError:
        return HttpResponse(status=503)
    if not agent.code_run_id and not claim(agent, lab, config, image):
        return None
    run = (
        CodeRun.objects.select_for_update(of=("self",))
        .select_related("author")
        .get(pk=agent.code_run_id)
    )
    target = run.plan["worker"]

    def send(response):
        response["X-Solvio-Kind"] = "code"
        return response

    if key:
        if key != agent.key:
            return reply("ack")
        phase = request.headers.get("X-Solvio-State")
        if phase not in (*TERMINAL, "running"):
            return HttpResponse(status=409)
        if phase in TERMINAL:
            raw = request.read(MAX_REPLY + 1) if phase == "complete" else b""
            if len(raw) > MAX_REPLY:
                return HttpResponse(status=413)
            collect(run, phase, raw, request.headers.get("X-Solvio-Why", ""))
            release(agent)
            return reply("ack")
        agent.phase = "running"
        agent.save(update_fields=["phase"])
    if not run.plan.get("cancel_requested") and not large_files.present(run):
        run.plan.update(cancel_requested=True, deleted=True)
        run.save(update_fields=["plan", "updated"])
    if run.plan.get("cancel_requested"):
        return send(reply("cancel", agent, checksum=target["checksum"]))
    if agent.phase == "running":
        return send(reply("lookup", agent, checksum=target["checksum"]))
    bind_workspace(run.author_id, lab.pk)
    if not allowed(run, lab, config) or image != target["image"] or image not in config.programs:
        # Delivery may already have finished, so ask the worker to stop it.
        run.plan["cancel_requested"] = True
        run.save(update_fields=["plan", "updated"])
        return send(reply("cancel", agent, checksum=target["checksum"]))
    if run.plan.get("mounts"):
        if request.headers.get("X-Solvio-Held") != agent.key:
            # The worker gets the files first. It asks for the program when it has them.
            agent.phase = "offered"
            agent.save(update_fields=["phase"])
            return send(reply("files", agent, large_files.listed(run), target["checksum"]))
        show(run)
    return send(transfer_part(request, run, agent, target))


def in_use():
    """The uploads that running questions read."""
    busy = Turn.objects.filter(status="running", plan__has_key="generated").only("plan")
    return {f["input"] for t in busy for f in t.plan["generated"]["files"]}


def tidy(now):
    """Remove uploads after a day and everything left by a deleted chat."""
    old = CodeInput.objects.filter(created__lt=now - KEEP_INPUTS)
    if old.exists():
        old.exclude(pk__in=in_use()).delete()
    # The chat is gone, so stop its program and keep neither the code nor the result.
    orphans = CodeRun.objects.filter(turn=None, plan__has_key="chat")
    for run in orphans.filter(state__in=ACTIVE).only("pk", "lab_id"):
        cancel(run)
    orphans.filter(state__in=FINISHED).delete()
    # What a preview found is kept with the file.
    previews = CodeRun.objects.filter(plan__has_key="preview")
    previews.filter(state__in=FINISHED, created__lt=now - KEEP_INPUTS).delete()
    late = CodeRun.objects.filter(state="queued", created__lt=now - QUEUE)
    for run in late.filter(~Q(turn=None) | Q(plan__has_key="preview")):
        with transaction.atomic():
            Lab.objects.select_for_update().get(pk=run.lab_id)
            run = CodeRun.objects.select_for_update().filter(pk=run.pk, state="queued").first()
            if run:
                close(run, "failed", "No worker was free within 30 minutes. Try again later.")


def sweep():
    """Close runs whose worker never came back. Containers stop at their own limit."""
    now = timezone.now()
    tidy(now)
    for pk, lab_id in list(
        CodeRun.objects.filter(state="running").values_list("pk", "lab_id")[:50]
    ):
        with transaction.atomic():
            Lab.objects.select_for_update().get(pk=lab_id)
            run = CodeRun.objects.select_for_update().get(pk=pk)
            agent = ComputeAgent.objects.select_for_update().filter(code_run=run).first()
            grace = timedelta(seconds=run.plan["seconds"] + 900)
            if run.state != "running" or (
                agent and agent.enabled and agent.seen and agent.seen > now - grace
            ):
                continue
            close(run, "failed", "The worker did not return. It was not started again.")
            if agent:
                release(agent)
