"""Loopback Data Chat bridge. Only the private runner can launch Podman."""

import hashlib

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .access import error, limited
from .anndata_contract import MAX_BYTES, SOCKET, InspectionError, Report
from .pilot_http import listening
from .visit_pilot import local_access


def available(request):
    return settings.ANNDATA_PILOT and local_access(request) and listening(SOCKET)


@sync_to_async
def read_approved(request):
    if not available(request):
        return error("Local AnnData inspection is unavailable.", 404)
    if limited(request, "anndata-pilot", 12):
        return error("Wait a minute before inspecting another dataset.", 429)
    if request.content_type != "application/octet-stream" or request.headers.get(
        "Content-Encoding"
    ):
        return error("Choose a single unencoded AnnData file.", 415)
    length = request.headers.get("Content-Length", "")
    if not length.isdecimal() or len(length) > 8 or not 0 < int(length) <= MAX_BYTES:
        return error("Choose a nonempty file up to 32 MiB.", 413)
    # Only this route accepts a bounded binary stream. Leave JSON upload limits intact.
    data = request.read(int(length) + 1)
    if len(data) != int(length):
        return error("Incomplete upload. Select the file again.")
    return data


@require_POST
async def inspect(request):
    data = await read_approved(request)
    if isinstance(data, JsonResponse):
        return data
    try:
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(SOCKET)), trust_env=False, timeout=65
        ) as client:
            async with client.stream("POST", "http://runner/", content=data) as response:
                if response.status_code == 429:
                    return error("Another inspection is running. Try again shortly.", 429)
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
        report = Report.model_validate_json(payload).verified(hashlib.sha256(data).hexdigest())
    except (ValueError, InspectionError, httpx.HTTPError):
        return error("Could not verify the inspection. Check the local runner and its image.", 502)
    return JsonResponse(report, headers={"Cache-Control": "no-store"})
