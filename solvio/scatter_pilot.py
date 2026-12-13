"""Owner-scoped bridge for reviewed, generated XYZ programs. Local pilot only."""

import re
import uuid

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core import signing
from django.utils.crypto import salted_hmac
from django.views.decorators.http import require_http_methods, require_POST

from deploy.analysis.scatter import validate

from .access import body, error, limited, owned, workspace_transaction
from .models import Turn
from .pilot_http import runner_request, runner_response
from .scatter_contract import SCATTER_SOCKET, ScatterJob
from .visit_contract import digest
from .visit_pilot import local_access

SALT = "solvio.synthetic.xyz.v1"


def available(request):
    return settings.SCATTER_PILOT and local_access(request) and SCATTER_SOCKET.is_socket()


@sync_to_async
@workspace_transaction
def authorize(request, turn):
    if (
        not available(request)
        or not Turn.objects.filter(
            pk=turn,
            thread__in=owned(request),
            mode="chat",
            status="complete",
            plan__scatter=True,
            attachment__isnull=True,
        ).exists()
    ):
        return error("This local plot is unavailable.", 404)
    if request.method != "GET" and limited(request, "scatter-pilot", 30):
        return error("Wait a minute before requesting another plot.", 429)
    return salted_hmac(SALT, f"{request.user.pk}:{turn}", algorithm="sha256").hexdigest()


async def send(method, path, payload=None):
    return await runner_request(SCATTER_SOCKET, method, path, payload)


async def dispatch(request, owner, key, review):
    if review:
        data = body(request)
        if set(data) != {"code"} or not isinstance(data["code"], str):
            return error("Provide the Python program to review.")
        code = data["code"]
        try:
            count, seed = validate(code)
        except ValueError as exc:
            return error(str(exc))
        profile = await send("GET", "")
        job = ScatterJob(
            key=uuid.uuid4().hex, profile=profile["profile"], code=code, sha256=digest(code)
        )
        return {
            "approval": signing.dumps(job.model_dump(), salt=SALT + owner),
            "profile": profile,
            "sha256": job.sha256,
            "count": count,
            "seed": seed,
        }
    if key:
        return await send(request.method, owner + "/" + key)
    if request.method == "GET":
        return await send("GET", owner)
    data = body(request)
    token = data.get("approval")
    if set(data) != {"approval"} or not isinstance(token, str) or len(token) > 4096:
        return error("Approve the exact preview before running.")
    try:
        job = ScatterJob.model_validate(signing.loads(token, salt=SALT + owner, max_age=600))
        job.metadata()
    except (signing.BadSignature, ValueError):
        return error("The preview changed or expired. Review the program again.", 409)
    return await send("POST", owner, job.model_dump())


async def forward(request, turn, *, review=False, key=None):
    owner = await authorize(request, turn)
    if not isinstance(owner, str):
        return owner
    return await runner_response(dispatch(request, owner, key, review))


@require_POST
async def preview(request, turn):
    return await forward(request, turn, review=True)


@require_http_methods(["GET", "POST"])
async def jobs(request, turn):
    return await forward(request, turn)


@require_http_methods(["GET", "POST", "DELETE"])
async def detail(request, turn, key):
    if not re.fullmatch("[0-9a-f]{32}", key):
        return error("Invalid run identifier.", 404)
    return await forward(request, turn, key=key)
