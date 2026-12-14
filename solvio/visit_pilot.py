"""Loopback-only bridge to the opt-in single-user development runner."""

import secrets
from urllib.parse import urlsplit

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.http import JsonResponse
from django.utils.crypto import salted_hmac
from django.views.decorators.http import require_http_methods

from .access import allowed, body, error, is_guest, limited
from .pilot_http import listening
from .visit_contract import SOCKET, Submission


def local_access(request):
    return (
        not settings.PRODUCTION
        and "X-Solvio-Lab" not in request.headers
        and request.META.get("REMOTE_ADDR") in ("127.0.0.1", "::1")
        and urlsplit("//" + request.get_host()).hostname in ("localhost", "127.0.0.1", "::1")
        and (settings.GUESTS or allowed(request.user))
    )


def available(request):
    return settings.VISIT_PILOT and local_access(request) and listening(SOCKET)


@sync_to_async
def permitted(request, *, enabled=available, pilot="visit"):
    if not enabled(request):
        return error("The local analysis pilot is unavailable.", 404)
    if request.method != "GET" and limited(request, pilot + "-pilot", 30):
        return error("Wait a minute before requesting another analysis.", 429)
    if request.user.is_authenticated and not is_guest(request.user):
        identity = f"user:{request.user.pk}:{request.user.date_joined.isoformat()}"
    else:
        identity = "session:" + request.session.setdefault(pilot + "_owner", secrets.token_hex(32))
    return salted_hmac(pilot + "-owner", identity, algorithm="sha256").hexdigest()


async def forward(request, *, listing=False, key=None):
    owner = await permitted(request)
    if not isinstance(owner, str):
        return owner
    path = owner if listing else ""
    if key is not None:
        path = f"{owner}/{key}"
    payload = None
    if listing and request.method == "POST":
        try:
            job = Submission.model_validate(body(request))
            job.rows()
            payload = job.model_dump()
        except ValueError:
            return error("Check the reviewed columns, numeric pairs and participant numbers.")
    try:
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(SOCKET)), timeout=5, trust_env=False
        ) as client:
            response = await client.request(request.method, "http://runner/" + path, json=payload)
            if response.status_code == 404:
                return error("This run has expired or is unavailable.", 404)
            if response.status_code == 409:
                return error("The run or runner changed. Refresh and review it again.", 409)
            if response.status_code == 429:
                return error("The queue or history is full. Wait or remove old runs.", 429)
            response.raise_for_status()
            result = response.json()
    except (ValueError, httpx.HTTPError):
        return error("Could not reach the pilot. Check Recent runs before submitting again.", 502)
    return JsonResponse(result, status=response.status_code, headers={"Cache-Control": "no-store"})


@require_http_methods(["GET"])
async def visits(request):
    return await forward(request)


@require_http_methods(["GET", "POST"])
async def jobs(request):
    return await forward(request, listing=True)


@require_http_methods(["GET", "POST", "DELETE"])
async def detail(request, key):
    return await forward(request, key=key)
