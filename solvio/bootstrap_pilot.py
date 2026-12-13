"""Review hashes first. Accept projected numeric rows only after approval."""

import uuid

from django.conf import settings
from django.core import signing
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods, require_POST

from .access import body, error
from .bootstrap_contract import BOOTSTRAP_SOCKET, TEMPLATE, BootstrapJob, Review
from .pilot_http import runner_request, runner_response
from .visit_contract import digest
from .visit_pilot import local_access, permitted

SALT = "solvio.bootstrap.v1"


def available(request):
    return settings.BOOTSTRAP_PILOT and local_access(request) and BOOTSTRAP_SOCKET.is_socket()


async def dispatch(request, owner, *, review=False, key=None):
    if review:
        try:
            spec = Review.model_validate(body(request))
        except ValueError:
            return error("Check the template, column selection, counts and unit.")
        profile = await runner_request(BOOTSTRAP_SOCKET, "GET", "")
        if profile.get("mode") != "bootstrap" or profile.get("bootstrap") != digest(
            TEMPLATE.read_text()
        ):
            return error("The local runner needs an updated bootstrap image.", 409)
        ticket = {**spec.model_dump(), "key": uuid.uuid4().hex, "profile": profile["profile"]}
        return {
            "approval": signing.dumps(ticket, salt=SALT + owner),
            "profile": profile,
            "key": ticket["key"],
        }
    if key:
        return await runner_request(BOOTSTRAP_SOCKET, request.method, owner + "/" + key)
    if request.method == "GET":
        return await runner_request(BOOTSTRAP_SOCKET, "GET", owner)
    data = body(request)
    token = data.get("approval")
    if set(data) != {"approval", "data"} or not isinstance(token, str) or len(token) > 4096:
        return error("Review the numeric projection before submitting.")
    try:
        ticket = signing.loads(token, salt=SALT + owner, max_age=600)
        job = BootstrapJob(**ticket, data=data["data"])
        job.rows()
    except (ValueError, signing.BadSignature):
        return error("The input changed or the approval expired. Review the analysis again.", 409)
    return await runner_request(BOOTSTRAP_SOCKET, "POST", owner, job.model_dump())


async def forward(request, **kwargs):
    owner = await permitted(request, enabled=available, pilot="bootstrap")
    if isinstance(owner, JsonResponse):
        return owner
    return await runner_response(dispatch(request, owner, **kwargs))


@require_POST
async def preview(request):
    return await forward(request, review=True)


@require_http_methods(["GET", "POST"])
async def jobs(request):
    return await forward(request)


@require_http_methods(["GET", "POST", "DELETE"])
async def detail(request, key):
    return await forward(request, key=key)
