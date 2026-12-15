"""Read-only, project-bound snapshots from the synthetic Slurm host restart test."""

import base64
import hashlib
import uuid

from django.core import signing
from django.http import HttpResponse, JsonResponse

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
            "manifest": manifest,
            "sha256": item.sha256,
            "histogram": base64.b64encode(png).decode("ascii"),
        }
    )
    item.report_sha256 = hashlib.sha256(item.report.encode()).hexdigest()
    return item


def serve(request, item, lab, meta):
    headers = {"Cache-Control": "no-store"}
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
    except (signing.BadSignature, ValueError, TypeError, KeyError):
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
    return JsonResponse(data, headers=headers)
