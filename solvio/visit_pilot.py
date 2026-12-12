"""Loopback-only bridge to the opt-in single-user development runner."""

from urllib.parse import urlsplit

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .access import allowed, body, error, limited
from .visit_contract import SOCKET, Job, Result


def available(request):
    return (
        settings.VISIT_PILOT
        and not settings.PRODUCTION
        and "X-Solvio-Lab" not in request.headers
        and request.META.get("REMOTE_ADDR") in ("127.0.0.1", "::1")
        and urlsplit("//" + request.get_host()).hostname in ("localhost", "127.0.0.1", "::1")
        and (settings.GUESTS or allowed(request.user))
        and SOCKET.is_socket()
    )


@sync_to_async
def permitted(request):
    if not available(request):
        return error("The local analysis pilot is unavailable.", 404)
    if limited(request, "visit-pilot", 30):
        return error("Wait a minute before requesting another analysis.", 429)


@require_http_methods(["GET", "POST"])
async def visits(request):
    if denied := await permitted(request):
        return denied
    job = None
    if request.method == "POST":
        try:
            job = Job.model_validate(body(request))
            rows = job.rows()
        except ValueError:
            return error("Check the approved numeric pairs and participant numbers.")
    try:
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(SOCKET)), timeout=40, trust_env=False
        ) as client:
            response = await client.request(
                request.method, "http://runner/", json=job.model_dump() if job else None
            )
            if response.status_code == 409:
                return error("The runner changed. Close and review the new script.", 409)
            if response.status_code == 429:
                return error("The runner is busy. Try again after the current analysis.", 429)
            response.raise_for_status()
            result = (
                Result.model_validate_json(response.content).verify(rows).model_dump()
                if job
                else response.json()
            )
    except (ValueError, httpx.HTTPError):
        return error("The pilot could not verify this run. Check the local runner.", 502)
    return JsonResponse(result, headers={"Cache-Control": "no-store"})
