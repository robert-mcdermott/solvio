"""Project copies of verified synthetic pipeline comparisons, separate from source chats."""

import hashlib
import uuid
from typing import Literal

from django.core import signing
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from pydantic import BaseModel, ConfigDict

from . import expression_results
from .access import error, owned
from .audit import record
from .chat_figures import question_attachment
from .labs import PROJECT_EXPORT, PROJECT_READ
from .models import ArtifactRevision, Turn

OPERATION = "nfcore-limma"
HEADERS = {"Cache-Control": "no-store"}


class Save(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["pipelineResult"]
    turn: uuid.UUID


def digest(data):
    return hashlib.sha256(data).hexdigest()


def signer(item):
    return signing.Signer(salt=f"solvio.expression.v1:{item.project_id}:{item.pk}:{item.sha256}")


def verify(item):
    try:
        if (
            item.operation != OPERATION
            or item.series != item.pk
            or item.version != 1
            or digest(item.report.encode()) != item.report_sha256
        ):
            raise ValueError
        snapshot = signer(item).unsign_object(item.report)
        if (
            snapshot["chart"]["title"] != item.title
            or len(snapshot["figure"]["genes"]) != item.rows
        ):
            raise ValueError
        return snapshot
    except (signing.BadSignature, ValueError, TypeError, KeyError) as exc:
        raise ValueError("Invalid project comparison") from exc


def save(request, lab, project, payload):
    try:
        selection = Save.model_validate(payload)
    except ValueError:
        return error("Choose a completed pipeline result in your chat.")
    turn = get_object_or_404(
        Turn.objects.filter(
            thread__in=owned(request), status="complete", mode="chat", plan__savedAnalysis=True
        ),
        pk=selection.turn,
    )
    if turn.thread.project_id != turn.project_origin or turn.project_origin not in (
        None,
        project.pk,
    ):
        return error("Save this comparison in its original project.", 409)
    try:
        snapshot, table = expression_results.archived(turn.attachment["pipelineResult"])
        if turn.attachment != snapshot:
            raise ValueError
    except (ValueError, TypeError, KeyError, OSError):
        return error("Only an intact, verified pipeline result can be shared.", 409)
    sha = digest(table)
    # The caller locks the project. Repeated clicks share one result, but a new
    # share after deletion always gets a fresh ID so old links stay withdrawn.
    for other in project.artifacts.filter(operation=OPERATION, sha256=sha).defer("table"):
        try:
            if verify(other) == snapshot:
                return JsonResponse({"id": other.pk}, headers=HEADERS)
        except ValueError:
            return error("The existing project result failed verification.", 409)
    key = uuid.uuid4()
    item = ArtifactRevision(
        id=key,
        series=key,
        version=1,
        project=project,
        operation=OPERATION,
        title=snapshot["chart"]["title"],
        rows=len(snapshot["figure"]["genes"]),
        sha256=sha,
        table=table,
    )
    item.report = signer(item).sign_object(snapshot, compress=True)
    item.report_sha256 = digest(item.report.encode())
    item.save(force_insert=True)
    record(
        lab,
        request.user,
        "Pipeline result shared",
        project=str(project.pk),
        artifact=str(key),
        role=lab.role if lab else None,
    )
    return JsonResponse({"id": key}, status=201, headers=HEADERS)


def serve(request, item, lab, meta):
    export = request.GET.get("download")
    if export not in (None, "tsv", "json", "svg"):
        return error("Choose a table, verification record or plot.")
    try:
        snapshot = verify(item)
        if request.GET.get("manifest", item.report_sha256) != item.report_sha256:
            raise ValueError
        if export == "tsv" and (not item.table or digest(bytes(item.table)) != item.sha256):
            raise ValueError
    except ValueError:
        return error("The project comparison failed verification.", 409)
    record(
        lab,
        request.user,
        PROJECT_EXPORT if export else PROJECT_READ,
        role=lab.role if lab else None,
        **meta,
    )
    proof = snapshot["pipelineResult"]
    if export in ("tsv", "json"):
        table = export == "tsv"
        name = proof["comparison"] + "_study.limma.results.tsv" if table else "verified.json"
        return HttpResponse(
            bytes(item.table) if table else proof["record"],
            content_type="text/tab-separated-values" if table else "application/json",
            headers={**HEADERS, "Content-Disposition": f'attachment; filename="{name}"'},
        )
    # The browser renders SVG from the freshly authorized data, preserving selection.
    return JsonResponse({"snapshot": snapshot, "manifest": item.report_sha256}, headers=HEADERS)


def resolve(project_id, ref, focus):
    item = (
        ArtifactRevision.objects.defer("table", "created")
        .filter(
            project_id=project_id, pk=ref.artifact, operation=OPERATION, report_sha256=ref.manifest
        )
        .order_by("pk")
        .first()
    )
    if not item:
        raise ValueError("Unavailable project result")
    try:
        return question_attachment(verify(item), focus)
    except IndexError as exc:
        raise ValueError("Unavailable gene") from exc
