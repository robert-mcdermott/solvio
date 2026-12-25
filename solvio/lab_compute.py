"""Create signed analysis plans from an existing chat and project library version."""

import csv
import io
import json
import re
from uuid import UUID

import httpx
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_http_methods

from . import compute_service as service
from . import library_storage
from .access import body, error, projects, visible_threads
from .analysis_records import AnalysisRecord, Workflow, WorkflowComparison
from .audit import record
from .compute_checks import POLICY, replay_sources
from .generated_contract import ExplorePlan, ExploreSettings
from .models import LabComputation, LibraryVersion, Turn
from .research_files import PRIVATE, authorize
from .visit_contract import digest

SALT = "solvio.lab-compute.v1"
MISSING = {"", "na", "n/a", "null"}


def number(text):
    if len(text) > 64 or not re.fullmatch(
        r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text
    ):
        raise ValueError
    value = float(text)
    digits = re.split("[eE]", text)[0].lstrip("+-").replace(".", "").strip("0")
    if len(digits) > 15 or (digits and not 1e-12 <= abs(value) <= 1e12):
        raise ValueError
    return value


def prepare(version, workflow):
    if version.size > 1024**2 or version.suffix not in (".csv", ".tsv"):
        raise ValueError
    with library_storage.verified_copy(version) as data:
        text = data.read().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    reader = csv.reader(
        io.StringIO(text), delimiter="," if version.suffix == ".csv" else "\t", strict=True
    )
    header = [x.strip() for x in next(reader, [])]
    if (
        not 2 <= len(header) <= 100
        or len(set(header)) != len(header)
        or any(not x or len(x) > 120 for x in header)
    ):
        raise ValueError
    rows = []
    for row in reader:
        if len(row) != len(header) or len(rows) >= 10000 or (len(rows) + 1) * len(header) > 100000:
            raise ValueError
        rows.append([x.strip() for x in row])
    steps = workflow.plan.steps
    if (
        steps[0].operation != "summary"
        or steps[0].missing != "common"
        or workflow.checks
        or not workflow.sharedRows
    ):
        raise ValueError
    target = steps[0].x
    stages = []
    inputs = []
    for step in steps[1:]:
        if step.operation in ("summary", "counts"):
            continue
        grouped = step.operation == "groups"
        if not (
            grouped
            and step.x == target
            or step.operation == "scatter"
            and target in (step.x, step.y)
        ):
            raise ValueError
        other = step.y if step.x == target else step.x
        y, x = int(target[1:]) - 1, int(other[1:]) - 1
        pairs = [
            (row[y], row[x])
            for row in rows
            if row[y].lower() not in MISSING and row[x].lower() not in MISSING
        ]
        levels = (
            sorted({b for _, b in pairs}, key=lambda v: v.encode("utf-16-be")) if grouped else []
        )
        if grouped and set(levels) != {row[x] for row in rows if row[x].lower() not in MISSING}:
            raise ValueError("A whole group has missing outcomes.")
        if len(levels) > 8 or any(len(v) > 70 or not v.isprintable() for v in levels):
            raise ValueError
        matrix = [[number(a), levels.index(b) if grouped else number(b)] for a, b in pairs]
        payload = json.dumps(matrix, separators=(",", ":"), allow_nan=False)
        if len(payload) > 240000:
            raise ValueError
        plan = ExplorePlan(
            method="groups" if grouped else "curve",
            verify_r=True,
            table=version.sha256,
            columns=[y, x],
            transforms=["raw", "category" if grouped else "raw"],
            included=len(matrix),
            excluded=len(rows) - len(matrix),
        )
        spec = ExploreSettings(**plan.model_dump(), script=digest(plan.program()))
        spec.rows(payload)
        if any(s["selection"] == spec.model_dump() for s in stages):
            raise ValueError
        stages.append(
            dict(
                selection=spec.model_dump(),
                sha256=digest(payload),
                levels=levels,
                labels=[header[y], header[x]],
            )
        )
        inputs.append(payload)
    if not stages:
        raise ValueError
    return stages, inputs


def workspace(request, project, write=False):
    lab = authorize(request, write=write)
    if not lab or not projects(request).filter(pk=project).exists():
        raise Http404
    return lab


def history(project):
    return (
        LabComputation.objects.filter(source__file__project_id=project)
        .select_related("source__file", "author")
        .defer("inputs")
    )


def describe(run, user):
    return dict(
        id=run.pk,
        created=run.created,
        updated=run.updated,
        author=run.author.username,
        own=run.author_id == user.pk,
        origin=run.origin if run.author_id == user.pk else None,
        name=run.source.file.name,
        version=run.source.number,
        state=run.state,
        note=run.note,
        plan=run.plan,
        events=run.events,
        results=run.results,
    )


def proposal(request, project, lab, origin):
    turn = get_object_or_404(
        Turn,
        pk=origin,
        thread__in=visible_threads(request.user, lab).filter(project_id=project),
        project_origin=project,
        status="complete",
        plan__savedAnalysis=True,
    )
    analysis = AnalysisRecord.model_validate((turn.attachment or {}).get("run"))
    selection = analysis.settings
    digests = [analysis.input]
    if isinstance(selection, WorkflowComparison):
        if selection.plan.investigation not in ("verify", "auto") or selection.aliases:
            raise ValueError
        digests.append(selection.plan.external)
    elif not isinstance(selection, Workflow):
        raise ValueError
    if not analysis.files or len(analysis.files) != len(digests):
        raise ValueError
    sources = [
        get_object_or_404(
            LibraryVersion.objects.select_related("file"),
            pk=pin.id,
            number=pin.number,
            file__project_id=project,
            sha256=sha,
            suffix="." + pin.format,
            store=library_storage.store_id(),
        )
        for pin, sha in zip(analysis.files, digests, strict=True)
    ]
    if len({s.file_id for s in sources}) != len(sources) or len(set(digests)) != len(sources):
        raise ValueError
    return sources, selection


def assemble(sources, workflow, project, lab):
    source = sources[0]
    if isinstance(workflow, WorkflowComparison):
        stages, inputs = [], []
        for cohort, version, steps in zip(
            ("A", "B"), sources, (workflow.plan.first, workflow.plan.second), strict=True
        ):
            selected, data = prepare(
                version, Workflow(kind="workflow", plan=steps, sharedRows=True, rowCoverage=True)
            )
            if len(selected) != 1:
                raise ValueError
            stages.append(dict(selected[0], cohort=cohort))
            inputs.extend(data)
        if any(stages[0][key] != stages[1][key] for key in ("labels", "levels")):
            raise ValueError("Incompatible measurements or group levels.")
    else:
        stages, inputs = prepare(source, workflow)
    plan = dict(
        project=str(project),
        lab=str(lab.pk),
        source=source.sha256,
        version=str(source.pk),
        environment=service.environment(),
        steps=stages,
    )
    if len(sources) == 2:
        other = sources[1]
        plan["comparison"] = dict(
            version=str(other.pk), number=other.number, name=other.file.name, source=other.sha256
        )
    return plan, inputs


@require_http_methods(["GET", "POST"])
def collection(request, project):
    if request.method == "GET":
        with transaction.atomic():
            workspace(request, project)
            runs = history(project).order_by("-created")[:50]
            return JsonResponse(
                {"runs": [describe(r, request.user) for r in runs]}, headers=PRIVATE
            )
    data = body(request)
    if (
        set(data) - {"origin", "approval", "adaptive"}
        or not isinstance(data.get("adaptive", False), bool)
        or not isinstance(data.get("origin"), str)
    ):
        return error("Select a saved workflow in your project.")

    try:
        origin = UUID(data["origin"])
    except ValueError:
        raise Http404 from None
    try:
        with transaction.atomic():
            lab = workspace(request, project, True)
            if str(lab.pk) not in settings.COMPUTE_LABS:
                return error("This lab has no shared analysis runner enabled.", 403)
            prior = history(project).filter(origin=origin, author=request.user).first()
            if prior:
                return JsonResponse({"run": describe(prior, request.user)}, headers=PRIVATE)
            sources, workflow = proposal(request, project, lab, origin)
        # Never hold project or database locks across a storage transfer.
        plan, inputs = assemble(sources, workflow, project, lab)
        if isinstance(workflow, WorkflowComparison) and not data.get("adaptive"):
            raise ValueError
        if data.get("adaptive"):
            plan["adaptive"] = POLICY
        return publish(request, project, origin, sources, workflow, plan, inputs, data)
    except (ValueError, TypeError, csv.Error, IndexError):
        return error(
            "Check the R-enabled image and saved workflow. Start with a numeric outcome, then compare groups or plot a second measurement on complete rows.",
            409,
        )
    except (httpx.HTTPError, *library_storage.ERRORS):
        return error(
            "The runner or original library version is unavailable. No job was started.", 503
        )


def full(lab):
    return (
        LabComputation.objects.filter(
            source__file__project__lab=lab, state__in=service.ACTIVE
        ).count()
        >= 4
    )


@transaction.atomic
def publish(request, project, origin, sources, workflow, plan, inputs, data):
    lab = workspace(request, project, True)
    prior = history(project).filter(origin=origin, author=request.user).first()
    if prior:
        return JsonResponse({"run": describe(prior, request.user)}, headers=PRIVATE)
    current, selection = proposal(request, project, lab, origin)
    source = sources[0]
    if (
        [(v.pk, v.file.name) for v in current] != [(v.pk, v.file.name) for v in sources]
        or selection != workflow
        or str(lab.pk) not in settings.COMPUTE_LABS
    ):
        raise Http404
    ticket = [
        request.user.pk,
        str(origin),
        source.file.name,
        digest(json.dumps(plan, sort_keys=True)),
    ]
    if "approval" not in data:
        codes = [ExploreSettings.model_validate(s["selection"]).program() for s in plan["steps"]]
        return JsonResponse(
            dict(
                approval=signing.dumps(ticket, salt=SALT),
                plan=plan,
                codes=codes,
                name=source.file.name,
                version=source.number,
            ),
            headers=PRIVATE,
        )
    try:
        if (
            not isinstance(data["approval"], str)
            or signing.loads(data["approval"], salt=SALT, max_age=600) != ticket
        ):
            raise signing.BadSignature
    except signing.BadSignature:
        return error("Review this workflow again. The approval expired or the inputs changed.", 409)
    if history(project).count() >= 50 or full(lab):
        return error("The project history or lab queue is full. Check the project runs.", 429)
    run = LabComputation(
        origin=origin,
        source=source,
        comparison_source=sources[1] if len(sources) == 2 else None,
        author=request.user,
        plan=plan,
        inputs=inputs,
    )
    service.change(run, "queued", "Approved and queued for the lab worker.")
    record(lab, request.user, "compute.approved", run=str(run.pk), project=str(project))
    return JsonResponse({"run": describe(run, request.user)}, status=202, headers=PRIVATE)


@require_http_methods(["POST", "DELETE"])
@transaction.atomic
def detail(request, project, pk):
    lab = workspace(request, project, True)
    run = get_object_or_404(history(project), pk=pk)
    if request.method == "DELETE":
        if lab.role != "owner" or run.state not in ("complete", "failed", "unknown"):
            return error("Only the lab owner can remove finished runs.", 403)
        run.delete()
        record(lab, request.user, "compute.removed", run=str(pk))
        return JsonResponse({"removed": True}, headers=PRIVATE)
    if run.author_id != request.user.pk and lab.role != "owner":
        raise Http404
    action = body(request).get("action")
    if action == "pause" and run.state in service.ACTIVE:
        service.change(run, "paused", "Paused. An accepted step may finish on the runner.")
    elif action == "resume" and run.state in ("paused", "blocked"):
        if str(lab.pk) not in settings.COMPUTE_LABS or not service.eligible(run, lab):
            return error("Restore access to the original project and runner before resuming.", 409)
        if full(lab):
            return error("The lab queue is full. Try again after a run finishes.", 429)
        service.change(run, "queued", "Resuming from the last verified step.")
    else:
        return error("The run changed. Refresh the history.", 409)
    record(lab, request.user, "compute." + action, run=str(pk))
    return JsonResponse({"run": describe(run, request.user)}, headers=PRIVATE)


@require_GET
@transaction.atomic
def intermediate(request, project, pk, index):
    lab = workspace(request, project)
    run = get_object_or_404(LabComputation, pk=pk, source__file__project_id=project)
    if index >= len(run.plan["steps"]):
        raise Http404
    payload = run.inputs[index]
    if digest(payload) != run.plan["steps"][index]["sha256"]:
        return error("Intermediate input failed verification.", 409)
    record(lab, request.user, "compute.input", run=str(pk), step=index + 1)
    return HttpResponse(
        payload,
        content_type="application/json",
        headers={**PRIVATE, "Content-Disposition": f'attachment; filename="step-{index + 1}.json"'},
    )


@require_GET
@transaction.atomic
def programs(request, project, pk):
    workspace(request, project)
    run = get_object_or_404(LabComputation, pk=pk, source__file__project_id=project)
    try:
        return JsonResponse(replay_sources(run), headers=PRIVATE)
    except (KeyError, IndexError, TypeError, ValueError, OverflowError):
        return error(
            "Cannot reproduce this run with the current programs and saved checkpoints.", 409
        )
