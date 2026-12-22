"""Loopback Data Chat bridge. Only the private runner can launch Podman."""

import hashlib

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from . import anndata_history as history
from . import library_storage
from .access import FileInspection, body, error, is_guest, limited
from .anndata_contract import (
    MAX_BYTES,
    PLAN_BYTES,
    SOCKET,
    Coverage,
    CoveragePlan,
    InspectionError,
    Report,
)
from .artifacts import authorized
from .pilot_http import listening
from .research_files import runner_source
from .visit_pilot import local_access


def available(request):
    return settings.ANNDATA_PILOT and local_access(request) and listening(SOCKET)


@sync_to_async
def read_approved(request, grouped):
    if not available(request):
        return error("Local AnnData inspection is unavailable.", 404)
    if limited(request, "anndata-pilot", 12):
        return error("Wait a minute before inspecting another dataset.", 429)
    if request.content_type != "application/octet-stream" or request.headers.get(
        "Content-Encoding"
    ):
        return error("Choose a single unencoded AnnData file.", 415)
    limit = MAX_BYTES + PLAN_BYTES if grouped else MAX_BYTES
    length = request.headers.get("Content-Length", "")
    if not length.isdecimal() or len(length) > 8 or not 0 < int(length) <= limit:
        return error("Choose a nonempty file up to 32 MiB.", 413)
    # Only this route accepts a bounded binary stream. Leave JSON upload limits intact.
    data = request.read(int(length) + 1)
    if len(data) != int(length):
        return error("Incomplete upload. Select the file again.")
    user = request.user
    owner = user.pk if user.is_authenticated and not is_guest(user) else None
    return data, owner


@sync_to_async
@transaction.atomic
def checkpoint(request, pk, revision, plan):
    # Check access again at dispatch. Never hold a database lock during Podman execution.
    lab, project = authorized(request, pk)
    if lab:
        raise Http404
    item = get_object_or_404(project.artifacts.defer("table"), pk=revision, operation="ad-summary")
    try:
        if hashlib.sha256(item.report.encode()).hexdigest() != item.report_sha256:
            raise ValueError
        saved = history.Summary.model_validate_json(item.report)
        saved.check()
        coverage = saved.coverage
        if not coverage or not plan.pair:
            raise ValueError
        coverage.verified(coverage.plan)
        visits = {v.visit for v in coverage.groups[0].visits if v.visit is not None}
        if (
            item.sha256 != plan.sha256
            or saved.report.inventory.observations != item.rows
            or coverage.plan.sha256 != plan.sha256
            or coverage.plan.image != plan.image
            or coverage.plan.mapping != plan.mapping
            or not {plan.pair.baseline, plan.pair.followup} <= visits
        ):
            raise ValueError
    except ValueError:
        return error(
            "The saved review does not match this run. Inspect the original file again.", 409
        )
    return saved


def aggregates(coverage):
    # The paired calculation reads the original measurements and independently
    # reports visit totals and donor summaries. Compare them before issuing receipts.
    return coverage.model_dump(exclude={"plan": True, "groups": {"__all__": {"change"}}})


@require_POST
async def inspect(request, grouped=False, pk=None, revision=None, library_pk=None):
    if library_pk is not None:
        if not await sync_to_async(available)(request):
            return error("Local AnnData inspection is unavailable.", 404)
        if limited(request, "anndata-pilot", 12):
            return error("Wait a minute before inspecting another dataset.", 429)
        try:
            pin = FileInspection.model_validate(body(request))
        except ValueError:
            return error("Choose a saved AnnData version.")
        if pin.id != str(library_pk) or not pin.name.lower().endswith(".h5ad"):
            return error("Choose the original AnnData file.")
        version = await runner_source(request, pin)
        if version.size > MAX_BYTES:
            return error("AnnData inspection supports up to 32 MiB.", 413)
        try:
            data = await sync_to_async(library_storage.read, thread_sensitive=False)(version)
        except library_storage.ERRORS:
            return error("Could not verify the file. No analysis started.", 503)
        await runner_source(request, pin)
        data = (data, request.user.pk)
    else:
        data = await read_approved(request, grouped)
    if isinstance(data, JsonResponse):
        return data
    data, owner = data
    if grouped:
        try:
            plan = CoveragePlan.unpack(data)[0]
        except ValueError:
            return error("Check the original file and the confirmed field mapping.")
    saved = None
    if revision is not None:
        if not grouped or not owner:
            raise Http404
        saved = await checkpoint(request, pk, revision, plan)
        if isinstance(saved, JsonResponse):
            return saved
    url = "http://runner/coverage" if grouped else "http://runner/"
    try:
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(SOCKET)), trust_env=False, timeout=65
        ) as client:
            async with client.stream("POST", url, content=data) as response:
                if response.status_code == 429:
                    return error("Another inspection is running. Try again shortly.", 429)
                if response.status_code == 409:
                    return error(
                        "The runner changed. Inspect the file again before continuing.", 409
                    )
                if response.status_code == 422 and grouped and plan.pair:
                    return error("Check the measurement and both recorded visit labels.", 422)
                if (
                    response.status_code == 422
                    and grouped
                    and plan.operation == "anndata.donor_summary.v1"
                ):
                    return error(
                        "Check group labels and choose a numeric measurement within the supported range.",
                        422,
                    )
                if response.status_code == 422 and grouped:
                    return error(
                        "Check mappings and group labels. Use up to eight levels per field and labels up to 40 characters.",
                        422,
                    )
                if response.status_code == 422:
                    return error(
                        "Unsupported or invalid AnnData. Check the format and inspection limits.",
                        422,
                    )
                response.raise_for_status()
                payload = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(payload) + len(chunk) > 192000:
                        raise ValueError
                    payload.extend(chunk)
        if grouped:
            coverage = Coverage.model_validate_json(payload)
            report = coverage.verified(plan)
            if saved and aggregates(coverage) != aggregates(saved.coverage):
                return error(
                    "Visit results differ from the checkpoint. Inspect the file again.", 409
                )
        else:
            report = Report.model_validate_json(payload).verified(hashlib.sha256(data).hexdigest())
    except (ValueError, InspectionError, httpx.HTTPError):
        return error("Could not verify the inspection. Check the local runner and its image.", 502)
    headers = {"Cache-Control": "no-store"}
    if saved:
        # A removed project or checkpoint cannot provide a new inspection receipt.
        current = await checkpoint(request, pk, revision, plan)
        if current != saved:
            return error("The saved review changed. Reopen the project.", 409)
        inventory = saved.report.model_dump(by_alias=True, exclude_unset=True)
        headers["X-Solvio-Inventory"] = history.signer(owner).sign(history.fingerprint(inventory))
    if library_pk is not None:
        await runner_source(request, pin)
    if owner:
        headers[history.RECEIPT] = history.signer(owner).sign(history.fingerprint(report))
    return JsonResponse(report, headers=headers)
