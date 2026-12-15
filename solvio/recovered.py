"""Project links to verified synthetic workflow results."""

import base64
import hashlib
import uuid
from typing import Literal

from django.core import signing
from django.db import connection
from django.http import HttpResponse, JsonResponse
from pydantic import BaseModel, ConfigDict, Field

from . import project_expression
from .access import error
from .audit import record
from .labs import PROJECT_EXPORT, PROJECT_READ
from .models import ArtifactRevision

OPERATION = "slurm-bootstrap"
TITLE = "Week 8 fatigue · Synthetic cohort"


def signer(item):
    return signing.Signer(salt=f"solvio.recovered.v1:{item.project_id}:{item.pk}")


def build(project, report, png, manifest):
    # Keep only the fields used for review. Never copy logs, file paths or the host checkpoint.
    run = report["scheduler"]["runId"]
    key = uuid.uuid5(project.pk, f"{OPERATION}:{run}")
    item = ArtifactRevision(
        id=key,
        series=key,
        version=1,
        operation=OPERATION,
        title=TITLE,
        project=project,
        rows=16,
        sha256=hashlib.sha256(png).hexdigest(),
    )
    item.report = signer(item).sign_object(
        {
            "summary": report["summary"],
            "counts": report["counts"],
            "manifest": manifest,
            "sha256": item.sha256,
            "histogram": base64.b64encode(png).decode("ascii"),
        }
    )
    item.report_sha256 = hashlib.sha256(item.report.encode()).hexdigest()
    return item


def verify(item):
    try:
        if (
            item.series != item.pk
            or item.version != 1
            or item.rows != 16
            or item.title != TITLE
            or hashlib.sha256(item.report.encode()).hexdigest() != item.report_sha256
        ):
            raise ValueError
        data = signer(item).unsign_object(item.report)
        png = base64.b64decode(data["histogram"], validate=True)
        if hashlib.sha256(png).hexdigest() != item.sha256 or data["sha256"] != item.sha256:
            raise ValueError
    except (signing.BadSignature, ValueError, TypeError, KeyError) as exc:
        raise ValueError("Invalid recovered result") from exc
    return data, png


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    artifact: uuid.UUID
    manifest: str = Field(pattern=r"^[a-f0-9]{64}$")
    kind: Literal["expression"] | None = None


def worker_available(expression=False):
    if connection.vendor != "postgresql":
        return True
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT to_regprocedure('public.solvio_claim(integer)') IS NULL OR (
                   has_column_privilege(to_regrole('solvio_worker'), 'solvio_artifactrevision', 'report', 'SELECT')
                   AND EXISTS (SELECT FROM pg_policy
                     WHERE polrelid = 'public.solvio_artifactrevision'::regclass AND polname = %s))
        """,
            ["expression_job" if expression else "artifact_job"],
        )
        return bool(cursor.fetchone()[0])


def resolve(project_id, link, focus=None):
    ref = Reference.model_validate(link)
    if ref.kind == "expression":
        return project_expression.resolve(project_id, ref, focus)
    if focus is not None:
        raise ValueError("Unexpected selection")
    item = (
        ArtifactRevision.objects.defer("table", "created")
        .filter(project_id=project_id, pk=ref.artifact, operation=OPERATION)
        .order_by("pk")
        .first()
    )
    if not item:
        raise ValueError("Missing recovered result")
    data, _ = verify(item)
    if data["manifest"] != ref.manifest:
        raise ValueError("The linked result changed")
    # Early v1 imports verified the same four counts but did not store them.
    return {
        "measurement": "Week 8 fatigue score (points), synthetic cohort",
        "statistic": "Mean and 95% percentile bootstrap interval, 2000 resamples",
        **data["summary"],
        "histogramCountsLowToHigh": data.get("counts", [3, 6, 4, 1]),
        "limitations": "Synthetic demonstration only. No individual scores or image supplied.",
    }


def serve(request, item, lab, meta):
    headers = {"Cache-Control": "no-store"}
    try:
        data, png = verify(item)
        if request.GET.get("manifest", data["manifest"]) != data["manifest"]:
            raise ValueError
    except ValueError:
        return error("The recovered figure failed its integrity check.", 409)
    export = request.GET.get("download") == "png"
    record(
        lab,
        request.user,
        PROJECT_EXPORT if export else PROJECT_READ,
        role=lab.role if lab else None,
        **meta,
    )
    if export:
        return HttpResponse(
            png,
            content_type="image/png",
            headers={
                **headers,
                "Content-Disposition": 'attachment; filename="synthetic-week-8.png"',
            },
        )
    return JsonResponse(
        {key: data[key] for key in ("summary", "sha256", "manifest", "histogram")}, headers=headers
    )
