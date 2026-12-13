"""Policy and one-use review for public data imports, independent of model and search access."""

import csv
import hashlib
import secrets
from dataclasses import asdict
from datetime import timedelta

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.http import require_POST

from .access import allowed, body, error, limited, scope
from .audit import record
from .dataset_catalog import CATALOG, CSV_HASHES, fields
from .dataset_fetch import download, verified_csv
from .db_scope import bind_workspace
from .models import DatasetPermit


def catalog(lab=None):
    result = []
    for key, minimum in settings.DATASET_ACCESS.items():
        item = CATALOG[key]
        mode = minimum
        if lab:
            rule = lab.dataset_policy.get(key)
            if (
                not isinstance(rule, dict)
                or rule.get("version") != item.version
                or rule.get("mode") not in ("review", "restricted")
            ):
                continue
            if rule["mode"] == "review":
                mode = "review"
        result.append(
            {
                **asdict(item),
                "version": item.version,
                "mode": mode,
                "fields": fields(item),
                "csvSha256": CSV_HASHES.get(key, item.sha256),
            }
        )
    return result


def planning_sources(lab):
    return [
        {key: item[key] for key in ("id", "version", "title", "fields")} for item in catalog(lab)
    ]


def configure(lab, actor, data):
    selection = data.get("datasets")
    if not isinstance(selection, dict) or selection.keys() - settings.DATASET_ACCESS.keys():
        return error("Choose only registered public datasets.")
    for key, rule in selection.items():
        modes = ("review", settings.DATASET_ACCESS[key])
        if (
            not isinstance(rule, dict)
            or set(rule) != {"mode", "version"}
            or rule["version"] != CATALOG[key].version
            or rule["mode"] not in modes
        ):
            return error("Dataset access changed. Reopen lab settings and check the sources.", 409)
    lab.dataset_policy = selection
    record(lab, actor, "Dataset import policy updated", datasets=selection)
    return None


def fingerprint(request, lab, source, token):
    owner = request.session.setdefault("dataset_owner", secrets.token_hex(24))
    context = (
        owner,
        request.user.pk,
        lab.pk if lab else None,
        lab.revision if lab else None,
        source["version"],
        source["mode"],
        token,
    )
    return salted_hmac("solvio.dataset.import.v1", repr(context), algorithm="sha256").hexdigest()


def current(request, key):
    lab = scope(request, lock=True)
    bind_workspace(request.user.pk, lab.pk if lab else None)
    source = next((item for item in catalog(lab) if item["id"] == key), None)
    return lab, source


def response(data):
    return JsonResponse(data, headers={"Cache-Control": "no-store"})


@sync_to_async
@transaction.atomic
def begin(request, review):
    if not settings.GUESTS and not allowed(request.user):
        return error("Sign in before importing a public dataset.", 401)
    if limited(request, "dataset-import", 30):
        return error("Wait before requesting more public tables.", 429)
    data = body(request)
    key = data.get("id")
    lab, source = current(request, key)
    if not source:
        record(lab, request.user, "Dataset import denied", reason="unavailable")
        return error("This public dataset is unavailable in this workspace.", 403)

    def denied():
        record(lab, request.user, "Dataset import denied", dataset=key, reason="review")
        return error("The request changed or expired. Refresh and review this dataset again.", 409)

    required = source["mode"] == "review"
    fields = {"id", "version"}
    if required and not review:
        fields.add("approval")
    if set(data) != fields or data.get("version") != source["version"]:
        return denied()
    now = timezone.now()
    if review:
        if not required:
            return denied()
        DatasetPermit.objects.filter(expires__lte=now).delete()
        token = secrets.token_hex(32)
        DatasetPermit.objects.create(
            fingerprint=fingerprint(request, lab, source, token),
            expires=now + timedelta(minutes=10),
        )
        return response({"source": source, "approval": token})
    if required:
        token = data.get("approval")
        if not isinstance(token, str) or len(token) != 64:
            return denied()
        removed, _ = DatasetPermit.objects.filter(
            fingerprint=fingerprint(request, lab, source, token), expires__gt=now
        ).delete()
        if not removed:
            return denied()
    record(
        lab,
        request.user,
        "Dataset import started",
        dataset=key,
        mode=source["mode"],
        version=source["version"],
    )
    return source, lab.revision if lab else None


@sync_to_async
@transaction.atomic
def finish(request, source, revision, content):
    lab, latest = current(request, source["id"])
    if (
        latest != source
        or (lab and lab.revision != revision)
        or (
            request.user.pk and not User.objects.filter(pk=request.user.pk, is_active=True).exists()
        )
    ):
        record(
            lab,
            request.user,
            "Dataset import denied",
            dataset=source["id"],
            reason="access changed",
        )
        return error("Access changed during import. Refresh the workspace.", 409)
    checksum = hashlib.sha256(content.encode()).hexdigest() if content is not None else None
    if checksum != source["csvSha256"]:
        record(lab, request.user, "Dataset import failed", dataset=source["id"])
        return error("The source was unavailable or its version changed. No data imported.", 502)
    record(lab, request.user, "Dataset imported", dataset=source["id"], sha256=checksum)
    return response(
        {"source": source, "csv": content, "sha256": checksum, "retrieved": timezone.now()}
    )


@require_POST
async def review(request):
    return await begin(request, True)


@require_POST
async def retrieve(request):
    decision = await begin(request, False)
    if isinstance(decision, JsonResponse):
        return decision
    source, revision = decision
    item = CATALOG[source["id"]]
    try:
        content = verified_csv(item, await download(item))
    except (ValueError, OSError, httpx.HTTPError, csv.Error):
        content = None
    return await finish(request, source, revision, content)
