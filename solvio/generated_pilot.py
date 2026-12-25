"""Review compiled code without rows. Submit only the signed numeric projection."""

import uuid

from django.core import signing
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods, require_POST
from pydantic import TypeAdapter

from . import bootstrap_pilot
from .access import FileInspection, body, error
from .bootstrap_contract import BootstrapJob
from .generated_contract import (
    GENERATOR,
    AnalysisPlan,
    ExplorePlan,
    ExploreSettings,
    GeneratedSettings,
    supports_r,
)
from .pilot_http import runner_request, runner_response
from .research_files import runner_source
from .visit_contract import Contract, Hex, RunKey, digest
from .visit_pilot import permitted

SALT = "solvio.generated.v1"


class Review(Contract):
    source: FileInspection | None = None
    profile: Hex
    selection: AnalysisPlan | ExplorePlan
    sha256: Hex


async def dispatch(request, owner, review=False, key=None):
    socket = bootstrap_pilot.BOOTSTRAP_SOCKET
    if key:
        item = await runner_request(socket, request.method, owner + "/" + key)
        if request.method == "GET" and item.get("state") == "completed":
            # Keep code out of the transcript. Regenerate the download only
            # for the owner and only when it is byte-identical after upgrades.
            spec = TypeAdapter(GeneratedSettings | ExploreSettings).validate_python(
                item["selection"]
            )
            item["code"] = spec.program()
        return item
    if request.method == "GET":
        return await runner_request(socket, "GET", owner)
    data = body(request)
    if review:
        try:
            spec = Review.model_validate(data)
        except ValueError:
            return error("Check the numeric columns, transforms and number of complete rows.")
        if isinstance(spec.selection, ExplorePlan) and spec.selection.robust:
            return error("Alternative checks require an approved shared project workflow.", 409)
        profiles = await bootstrap_pilot.installed()
        profile = next((p for p in profiles if p["profile"] == spec.profile), None)
        if (
            not profile
            or profile.get("generator") != digest(GENERATOR.read_text())
            or "environment" in profile
        ):
            return error("This program needs a current standard analysis image.", 409)
        if spec.selection.verify_r and not supports_r(profile):
            return error(
                "This analysis requires a current analysis image with R verification.", 409
            )
        code = spec.selection.program()
        if spec.source:
            if spec.selection.table != spec.source.sha256:
                return error("The table fingerprint changed. Reopen this file.", 409)
            await runner_source(request, spec.source)
        ticket = spec.model_dump(exclude_none=True)
        ticket["key"] = uuid.uuid4().hex
        ticket["selection"]["script"] = digest(code)
        return {**ticket, "code": code, "approval": signing.dumps(ticket, salt=SALT + owner)}
    if (
        set(data) != {"approval", "data"}
        or not isinstance(data["approval"], str)
        or len(data["approval"]) > 4096
    ):
        return error("Review the generated program before submitting.")
    try:
        ticket = signing.loads(data["approval"], salt=SALT + owner, max_age=600)
        source = ticket.pop("source", None)
        if source:
            await runner_source(request, FileInspection.model_validate(source))
        job = BootstrapJob(**ticket, data=data["data"])
        if not isinstance(job.selection, GeneratedSettings | ExploreSettings):
            raise ValueError
        job.rows()
    except (ValueError, signing.BadSignature):
        return error("Review expired or the selected data changed. Review the analysis again.", 409)
    return await runner_request(socket, "POST", owner, job.model_dump(exclude_unset=True))


async def forward(request, **kwargs):
    owner = await permitted(request, enabled=bootstrap_pilot.available, pilot="generated")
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
async def detail(request, key: RunKey):
    return await forward(request, key=key)
