"""Review hashes first. Accept projected numeric rows only after approval."""

import uuid

from django.conf import settings
from django.core import signing
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods, require_POST

from .access import body, error
from .analysis_packages import package_request
from .bootstrap_contract import BOOTSTRAP_SOCKET, TEMPLATE, BootstrapJob, Review
from .generated_contract import GENERATOR, supports_r
from .pilot_http import listening, runner_request, runner_response
from .visit_contract import Hex, RunKey, digest
from .visit_pilot import local_access, permitted

SALT = "solvio.bootstrap.v1"


class RunReview(Review):
    profile: Hex | None = None
    retry_of: RunKey | None = None


async def installed():
    profiles = await runner_request(BOOTSTRAP_SOCKET, "GET", "profiles")
    template = digest(TEMPLATE.read_text())
    return [p for p in profiles if p.get("mode") == "bootstrap" and p.get("bootstrap") == template]


async def choices():
    return {
        "options": [
            {
                "profile": p["profile"],
                "engine": p.get("engine", "podman"),
                "image": p["image"],
                "figure": "histogram" if "environment" in p else "none",
                **({"r_version": p["r_version"]} if supports_r(p) else {}),
                "generated": "environment" not in p
                and p.get("generator") == digest(GENERATOR.read_text()),
            }
            for p in await installed()
        ],
        "request": package_request(),
    }


def available(request):
    return settings.BOOTSTRAP_PILOT and local_access(request) and listening(BOOTSTRAP_SOCKET)


async def dispatch(request, owner, *, review=False, key=None):
    if review:
        try:
            spec = RunReview.model_validate(body(request))
        except ValueError:
            return error("Check the template, column selection, counts and unit.")
        if spec.retry_of:
            prior = await runner_request(BOOTSTRAP_SOCKET, "GET", owner + "/" + spec.retry_of)
            if (
                not prior.get("canRetry")
                or prior["sha256"] != spec.sha256
                or prior["selection"] != spec.selection.model_dump()
            ):
                return error(
                    "Retry requires the same table, settings, input and unused failed run.", 409
                )
        if spec.profile is None:
            # Older clients review the administrator's primary image.
            profile = await runner_request(BOOTSTRAP_SOCKET, "GET", "")
        else:
            profile = next((p for p in await installed() if p["profile"] == spec.profile), None)
            if profile is None:
                return error("The selected environment changed. Reopen the draft to refresh.", 409)
        if profile.get("mode") != "bootstrap" or profile.get("bootstrap") != digest(
            TEMPLATE.read_text()
        ):
            return error("The local runner needs an updated bootstrap image.", 409)
        ticket = {
            **spec.model_dump(exclude={"profile"}, exclude_unset=True),
            "key": uuid.uuid4().hex,
            "profile": profile["profile"],
        }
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
    return await runner_request(BOOTSTRAP_SOCKET, "POST", owner, job.model_dump(exclude_unset=True))


async def forward(request, **kwargs):
    owner = await permitted(request, enabled=available, pilot="bootstrap")
    if isinstance(owner, JsonResponse):
        return owner
    return await runner_response(dispatch(request, owner, **kwargs))


@require_http_methods(["GET"])
async def environments(request):
    owner = await permitted(request, enabled=available, pilot="bootstrap")
    if isinstance(owner, JsonResponse):
        return owner
    return await runner_response(choices())


@require_POST
async def preview(request):
    return await forward(request, review=True)


@require_http_methods(["GET", "POST"])
async def jobs(request):
    return await forward(request)


@require_http_methods(["GET", "POST", "DELETE"])
async def detail(request, key):
    return await forward(request, key=key)
