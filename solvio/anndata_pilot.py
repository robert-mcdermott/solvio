"""Loopback Data Chat bridge. Only the private runner can launch Podman."""

import hashlib

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from . import anndata_history as history
from .access import error, is_guest, limited
from .anndata_contract import (
    MAX_BYTES,
    PLAN_BYTES,
    SOCKET,
    Coverage,
    CoveragePlan,
    InspectionError,
    Report,
)
from .pilot_http import listening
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


@require_POST
async def inspect(request, grouped=False):
    data = await read_approved(request, grouped)
    if isinstance(data, JsonResponse):
        return data
    data, owner = data
    if grouped:
        try:
            plan = CoveragePlan.unpack(data)[0]
        except ValueError:
            return error("Check the original file and the confirmed field mapping.")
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
            report = Coverage.model_validate_json(payload).verified(plan)
        else:
            report = Report.model_validate_json(payload).verified(hashlib.sha256(data).hexdigest())
    except (ValueError, InspectionError, httpx.HTTPError):
        return error("Could not verify the inspection. Check the local runner and its image.", 502)
    headers = {"Cache-Control": "no-store"}
    if owner:
        headers[history.RECEIPT] = history.signer(owner).sign(history.fingerprint(report))
    return JsonResponse(report, headers=headers)
