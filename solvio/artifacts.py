"""Explicit project saves for bounded browser analyses. No prompts or executable content."""

import csv
import hashlib
import io
import json
import uuid
from typing import Annotated, Literal

from django.conf import settings
from django.core.signing import BadSignature
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from . import anndata_history as history
from . import project_expression, project_measurements, recovered, workflow_history
from .access import body, error, is_guest, limited, projects, scope, valid_text, writable
from .audit import record
from .db_scope import bind_workspace
from .labs import PROJECT_READ
from .models import ArtifactRevision
from .projects import valid_title
from .visit_pilot import local_access

FIELDS = ("id", "series", "version", "title", "operation", "rows", "created")
MAX_BYTES = 1024 * 1024
MAX_VERSIONS = 50
HEADERS = {"Cache-Control": "no-store"}


def authorized(request, pk):
    if not request.user.is_authenticated or is_guest(request.user):
        raise Http404
    if request.method == "GET":
        lab = scope(request, lock=True)
    else:
        lab = writable(request, owner_only=request.method == "DELETE")
    bind_workspace(request.user.pk, lab.pk if lab else None)
    query = projects(request)
    if request.method != "GET":
        query = query.select_for_update()
    return lab, get_object_or_404(query, pk=pk)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Input(Record):
    sha256: str
    delimiter: Literal[",", "\t"]
    rows: int
    columns: int


class Column(Record):
    name: str = Field(min_length=1, max_length=120)
    position: int = Field(ge=1, le=100)


class Measure(Column):
    unit: str = Field(max_length=40)


class Figure(Record):
    width: Literal[85, 175]
    palette: Literal["mono", "teal"]


class Statistics(Record):
    mean: float
    sampleSD: float | None
    min: float
    q1: float
    median: float
    q3: float
    max: float


class Counts(Record):
    observed: int = Field(ge=0)
    missing: int = Field(ge=0)


class Analysis(Counts):
    input: Input
    column: Measure
    missingRule: Literal["blank", "common"]


class Interval(Record):
    kind: Literal["interval"]
    count: int
    lower: float
    upper: float
    inclusive: bool


class Category(Record):
    kind: Literal["category"]
    value: str
    count: int


class Missing(Record):
    kind: Literal["missing"]
    count: int


class Descriptive(Analysis):
    version: Literal["solvio-descriptive-1"]
    method: Literal["numeric", "categorical"]
    distribution: list[Interval | Category | Missing] = Field(min_length=1, max_length=31)
    statistics: Statistics | None


class Group(Counts):
    count: int
    value: str | None
    statistics: Statistics | None


class Comparison(Analysis):
    version: Literal["solvio-grouped-1", "solvio-followup-1"]
    groupBy: Column
    groups: list[Group] = Field(min_length=2, max_length=13)
    figure: Figure


class Correlation(Analysis):
    version: Literal["solvio-correlation-1"]
    yColumn: Measure
    missingXOnly: int
    missingYOnly: int
    missingBoth: int
    pearson: float | None
    spearman: float | None
    reason: str | None
    figure: Figure


REPORT = TypeAdapter(
    Annotated[Descriptive | Comparison | Correlation, Field(discriminator="version")]
)


def validate(data, report):
    """Bind the replay settings to this exact file. Only the browser recomputes results."""
    spec = report.input
    if spec.sha256 != digest(data):
        raise ValueError
    text = data.decode("utf-8-sig")
    if "\0" in text:
        raise ValueError
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=spec.delimiter, strict=True)
    columns = [v.strip() for v in next(reader)]
    if (
        not 1 <= len(columns) <= 100
        or len(set(columns)) != len(columns)
        or any(not name or len(name) > 120 for name in columns)
    ):
        raise ValueError
    rows = 0
    for rows, row in enumerate(reader, 1):
        if not row and len(columns) == 1:
            row = [""]
        if (
            len(row) != len(columns)
            or rows > 10000
            or rows * len(columns) > 100000
            or any(len(v) > 10000 for v in row)
        ):
            raise ValueError
    if (
        not rows
        or spec.rows != rows
        or spec.columns != len(columns)
        or report.observed + report.missing != rows
    ):
        raise ValueError
    other = None
    if isinstance(report, Descriptive):
        operation = "summary" if report.method == "numeric" else "counts"
        if operation == "counts" and report.column.unit:
            raise ValueError
    elif isinstance(report, Comparison):
        operation, other = "groups", report.groupBy
        if report.version == "solvio-followup-1":
            operation = "followup"
            if (
                [g.value for g in report.groups] != ["Follow-up recorded", "Follow-up missing"]
                or not report.observed
                or sum(g.count for g in report.groups) != rows
                or sum(g.observed for g in report.groups) != report.observed
                or any(
                    g.count < 1
                    or g.observed + g.missing != g.count
                    or (g.statistics is not None) != bool(g.observed)
                    for g in report.groups
                )
            ):
                raise ValueError
    else:
        operation, other = "scatter", report.yColumn
    if other and report.column.position == other.position:
        raise ValueError
    for item in (report.column, other):
        if item and (item.position > len(columns) or item.name != columns[item.position - 1]):
            raise ValueError
    return operation, rows


def latest(project, revision):
    return not project.artifacts.filter(
        series=revision.series, version__gt=revision.version
    ).exists()


def table_bytes(project, revision):
    return bytes(
        project.artifacts.values_list("table", flat=True).get(series=revision.series, version=1)
    )


def conflict():
    return error("A newer version exists. Reopen the latest version from the project.", 409)


@require_http_methods(["GET", "POST"])
@transaction.atomic
def collection(request, pk):
    lab, project = authorized(request, pk)
    if request.method == "GET":
        items = list(project.artifacts.values(*FIELDS))
        record(
            lab,
            request.user,
            PROJECT_READ,
            project=str(pk),
            role=lab.role if lab else None,
            artifacts=len(items),
        )
        return JsonResponse({"items": items}, headers=HEADERS)
    if limited(request, "artifacts", 30):
        return error("Wait a minute before saving another analysis.", 429)
    if project.artifacts.count() >= MAX_VERSIONS:
        return error("This project holds up to 50 saved analysis versions.", 409)
    if request.content_type == "application/json":
        payload = body(request)
        if payload.get("kind") == "measurement":
            return project_measurements.save(request, lab, project, payload)
        if payload.get("kind") == "pipelineResult":
            return project_expression.save(request, lab, project, payload)
        if payload.get("kind") == "workflow":
            return save_workflow(request, lab, project, payload)
        if lab or not settings.ANNDATA_PILOT or not local_access(request):
            raise Http404
        return save_anndata(request, project, payload)
    key = uuid.uuid4()
    parent = None
    try:
        form, files = request.POST, request.FILES
        if any(len(obj.getlist(k)) != 1 for obj in (form, files) for k in obj):
            raise ValueError
        if set(form) == {"parent"} and set(files) == {"report"}:
            parent = get_object_or_404(
                project.artifacts.exclude(
                    operation__in=[
                        *history.OPERATIONS,
                        *workflow_history.OPERATIONS,
                        recovered.OPERATION,
                        project_expression.OPERATION,
                        project_measurements.OPERATION,
                    ]
                ).defer("table", "report"),
                pk=uuid.UUID(form["parent"]),
            )
            if not latest(project, parent):
                return conflict()
            data = table_bytes(project, parent)
            title = parent.title
        elif set(form) == {"title"} and set(files) == {"report", "table"}:
            title = form["title"].strip()
            if (
                not valid_title(title)
                or not valid_text(title)
                or not 0 < files["table"].size <= MAX_BYTES
            ):
                raise ValueError
            data = files["table"].read()
        else:
            raise ValueError
        if not 0 < files["report"].size <= 2 * MAX_BYTES:
            raise ValueError
        raw = files["report"].read()
        report = REPORT.validate_json(raw)
        if not valid_text(report.model_dump()):
            raise ValueError
        operation, rows = validate(data, report)
    except (ValueError, StopIteration, csv.Error):
        return error("Check the CSV or TSV (up to 1 MiB) and matching analysis settings.")
    item = ArtifactRevision.objects.create(
        id=key,
        project=project,
        series=parent.series if parent else key,
        version=parent.version + 1 if parent else 1,
        title=title,
        operation=operation,
        rows=rows,
        table=None if parent else data,
        sha256=digest(data),
        report=raw.decode("utf-8"),
        report_sha256=digest(raw),
    )
    record(
        lab,
        request.user,
        "Analysis saved",
        project=str(pk),
        artifact=str(key),
        version=item.version,
    )
    return JsonResponse({k: getattr(item, k) for k in FIELDS}, status=201, headers=HEADERS)


def workflow_snapshot(item):
    snapshot = workflow_history.reader.validate_json(item.report)
    if (
        digest(item.report.encode()) != item.report_sha256
        or snapshot.operation != item.operation
        or snapshot.input != item.sha256
        or snapshot.rows != item.rows
    ):
        raise ValueError
    return snapshot


def save_workflow(request, lab, project, payload):
    parent = None
    try:
        data = workflow_history.Save.model_validate(payload)
        snapshot = data.snapshot
        if data.parent is not None:
            if data.title is not None:
                raise ValueError
            parent = get_object_or_404(
                project.artifacts.filter(operation=snapshot.operation), pk=uuid.UUID(data.parent)
            )
            if not latest(project, parent):
                return conflict()
            if not snapshot.compatible(workflow_snapshot(parent)):
                return error(
                    "The workflow settings or column mapping changed. Save a separate workflow.",
                    409,
                )
            title = parent.title
        elif valid_title(data.title):
            title = data.title.strip()
        else:
            raise ValueError
    except ValueError:
        return error(
            "Check the workflow name, selected columns, group labels and aggregate results."
        )
    raw = snapshot.model_dump_json()
    key = uuid.uuid4()
    item = ArtifactRevision.objects.create(
        id=key,
        project=project,
        series=parent.series if parent else key,
        version=parent.version + 1 if parent else 1,
        title=title,
        operation=snapshot.operation,
        rows=snapshot.rows,
        sha256=snapshot.input,
        report=raw,
        report_sha256=digest(raw.encode()),
    )
    record(
        lab,
        request.user,
        "Analysis saved",
        project=str(project.pk),
        artifact=str(key),
        version=item.version,
    )
    return JsonResponse({k: getattr(item, k) for k in FIELDS}, status=201, headers=HEADERS)


def save_anndata(request, project, payload):
    try:
        submission = history.Save.model_validate(payload)
        if not valid_title(submission.title):
            raise ValueError
        raw = submission.verified(request.user.pk)
    except (ValueError, BadSignature):
        return error("Check the name and run the analysis again if the results changed or expired.")
    result = submission.snapshot
    inventory = result.report.inventory
    key = uuid.uuid4()
    item = ArtifactRevision.objects.create(
        id=key,
        series=key,
        project=project,
        version=1,
        title=submission.title.strip(),
        operation="ad-summary"
        if "donor_summary" in result.proposal.intent.steps
        else "ad-coverage"
        if result.coverage
        else "ad-annotations",
        rows=inventory.observations,
        sha256=inventory.sha256,
        report=raw,
        report_sha256=digest(raw.encode()),
    )
    return JsonResponse({k: getattr(item, k) for k in FIELDS}, status=201, headers=HEADERS)


@require_http_methods(["GET", "DELETE"])
@transaction.atomic
def detail(request, pk, revision):
    lab, project = authorized(request, pk)
    item = get_object_or_404(project.artifacts.defer("table"), pk=revision)
    if lab and item.operation in history.OPERATIONS:
        raise Http404
    meta = dict(project=str(pk), artifact=str(revision), version=item.version)
    if request.method == "DELETE":
        if not latest(project, item):
            return conflict()
        project.artifacts.filter(series=item.series).delete()
        record(lab, request.user, "Analysis deleted", **meta)
        return JsonResponse({"ok": True})
    if item.operation == project_measurements.OPERATION:
        try:
            data = project_measurements.read(item, for_run=False)
        except (KeyError, TypeError, ValueError, OSError):
            return error("Workflow version or input changed. Review a new workflow.", 409)
        record(lab, request.user, PROJECT_READ, role=lab.role if lab else None, **meta)
        payload = data.model_dump()
        if isinstance(
            data, (project_measurements.PairedInput, project_measurements.LongitudinalInput)
        ):
            payload["pairDigest"] = item.report_sha256
        return JsonResponse(payload, headers=HEADERS)
    if item.operation == recovered.OPERATION:
        return recovered.serve(request, item, lab, meta)
    if item.operation == project_expression.OPERATION:
        return project_expression.serve(request, item, lab, meta)
    if item.operation in workflow_history.OPERATIONS:
        try:
            snapshot = workflow_snapshot(item)
        except ValueError:
            return error("The saved workflow failed its integrity check.", 409)
        record(lab, request.user, PROJECT_READ, role=lab.role if lab else None, **meta)
        return JsonResponse(snapshot.model_dump(), headers=HEADERS)
    if digest(item.report.encode()) != item.report_sha256:
        return error("The saved analysis failed its integrity check.", 409)
    if item.operation in history.OPERATIONS:
        snapshot = json.loads(item.report)
        if snapshot["report"]["inventory"]["sha256"] != item.sha256:
            return error("The saved analysis failed its integrity check.", 409)
        return JsonResponse(snapshot, headers=HEADERS)
    data = table_bytes(project, item)
    if digest(data) != item.sha256:
        return error("The saved analysis failed its integrity check.", 409)
    record(lab, request.user, PROJECT_READ, role=lab.role if lab else None, **meta)
    return JsonResponse({"table": data.decode("utf-8"), "report": item.report}, headers=HEADERS)
