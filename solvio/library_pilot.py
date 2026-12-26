"""Authenticated library -> private local runner bridge. Never expose a storage key."""

import json
from contextlib import ExitStack
from io import BytesIO

import httpx
from asgiref.sync import sync_to_async
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from pydantic import Field

from . import anndata_pilot, library_storage
from .access import FileInspection, body, error, limited, scope
from .library_contract import (
    ERRORS,
    Family,
    FieldBinding,
    Input,
    LabWindow,
    Method,
    Name,
    Plan,
    PriorModel,
    Report,
    Unit,
)
from .research_files import AsyncChunks, can_investigate, runner_source
from .visit_contract import Contract


class Selection(Contract):
    bindings: list[FieldBinding] = Field(default_factory=list, max_length=20)
    window: LabWindow | None = None
    unit: Unit | None = None
    visit: Name | None = None
    additional: list[FileInspection] = Field(default_factory=list, max_length=2)
    previous: PriorModel | None = None
    discover: bool = False
    otherSheet: Name | None = None
    source: FileInspection
    field: Name | None
    other: FileInspection | None = None
    sheet: Name | None = None
    method: Method | None = None
    family: Family | None = None
    event: Name | None = None
    participant: Name | None = None
    site: Name | None = None
    subgroup: Name | None = None
    categorical: list[Name] | None = None
    predictors: list[Name] | None = None
    key: Name | None = None


async def chunks(copies):
    for copy in copies:
        async for chunk in AsyncChunks(copy):
            yield chunk


def describe(pin, version, sheet):
    fmt = file_format(pin.name)
    return Input(
        format=fmt, sha256=version.sha256, size=version.size, sheet=sheet if fmt == "xlsx" else None
    )


def file_format(name):
    name = name.lower()
    if name.endswith((".h5", ".hdf", ".hdf5")):
        return "hdf5"
    if name.endswith(".xlsx"):
        return "xlsx"
    if name.endswith(".parquet"):
        return "parquet"
    for ext in ("csv", "tsv", "csv.gz", "tsv.gz"):
        if name.endswith("." + ext):
            return ext
    raise ValueError


def shared_available(lab):
    return can_investigate(lab) and anndata_pilot.listening(anndata_pilot.SOCKET)


@require_POST
async def summary(request, pk):
    lab = await sync_to_async(scope)(request)
    if lab:
        if not await sync_to_async(shared_available)(lab):
            return error("Project library investigations are unavailable.", 404)
    elif not await sync_to_async(anndata_pilot.available)(request):
        return error(
            "Enable the personal Podman file inspection runner to analyze stored data.", 404
        )
    if await sync_to_async(limited)(request, "library-summary", 12):
        return error("Wait a minute before running another file analysis.", 429)
    try:
        selection = Selection.model_validate(body(request))
        source = selection.source
        if str(pk) != source.id:
            raise ValueError
        if selection.additional and not selection.other:
            raise ValueError
        pins = [source, selection.other, *selection.additional] if selection.other else [source]
        if lab and not (selection.discover or selection.method in ("investigation", "pipeline")):
            return error("This lab runner only accepts investigations and column discovery.", 400)
        versions = [await runner_source(request, pin, investigation=True) for pin in pins]
        if (
            len({v.file_id for v in versions}) != len(pins)
            or len(
                {
                    v.file.project_id
                    for v in versions
                    if v.file.project_id
                    or selection.additional
                    or selection.unit
                    or selection.bindings
                }
            )
            > 1
        ):
            return error("Select different files from a single project.")
        if selection.sheet and not any(pin.name.lower().endswith(".xlsx") for pin in pins):
            raise ValueError
        inputs = [describe(pin, v, selection.sheet) for pin, v in zip(pins, versions, strict=True)]
        if selection.otherSheet:
            if not selection.other or inputs[1].format != "xlsx":
                raise ValueError
            inputs[1] = describe(selection.other, versions[1], selection.otherSheet)
        plan = Plan(
            discover=selection.discover,
            bindings=selection.bindings,
            unit=selection.unit,
            window=selection.window,
            visit=selection.visit,
            additional=inputs[2:],
            **inputs[0].model_dump(),
            field=selection.field,
            method=selection.method,
            previous=selection.previous,
            family=selection.family,
            event=selection.event,
            participant=selection.participant,
            subgroup=selection.subgroup,
            site=selection.site,
            categorical=selection.categorical or [],
            predictors=selection.predictors or [],
            key=selection.key,
            other=inputs[1] if selection.other else None,
        )
    except ValueError:
        return error(
            "Check the fields, key and formats. Use up to 32 MiB per workbook and 256 MiB total."
        )

    async def recheck():
        for pin in pins:
            await runner_source(request, pin, investigation=True)

    report = await execute(plan, versions, recheck)
    if isinstance(report, JsonResponse):
        return report
    await recheck()
    return JsonResponse(report.model_dump(), headers={"Cache-Control": "no-store"})


async def execute(plan, versions, recheck, *, subset=None):
    try:
        with ExitStack() as stack:
            copies = []
            if subset is not None:
                # Only internal, server-derived subsets. The runner verifies every digest.
                if len(subset) != len(plan.inputs):
                    raise ValueError
                copies = [stack.enter_context(BytesIO(data)) for data in subset]
            else:
                for version in versions:
                    handle = await sync_to_async(
                        library_storage.verified_copy, thread_sensitive=False
                    )(version)
                    copies.append(stack.enter_context(handle))
            await recheck()
            headers = {
                "Content-Length": str(plan.total),
                "X-Solvio-Plan": json.dumps(plan.model_dump()),
            }
            async with (
                httpx.AsyncClient(
                    transport=httpx.AsyncHTTPTransport(uds=str(anndata_pilot.SOCKET)),
                    trust_env=False,
                    timeout=110,
                ) as client,
                client.stream(
                    "POST", "http://runner/library", headers=headers, content=chunks(copies)
                ) as reply,
            ):
                data = bytearray()
                async for chunk in reply.aiter_bytes():
                    if len(data) + len(chunk) > 65536:
                        raise ValueError
                    data.extend(chunk)
                if reply.status_code == 429:
                    return error("Another file is running. Try again shortly.", 429)
                if reply.status_code in (404, 409):
                    return error(
                        "Rebuild the standard image and restart the local file inspection runner.",
                        409,
                    )
                if reply.status_code == 422:
                    detail = json.loads(data)
                    reason = detail.get("detail") if isinstance(detail, dict) else None
                    if isinstance(reason, str) and reason in ERRORS:
                        return error(ERRORS[reason], 422)
                reply.raise_for_status()
                report = Report.model_validate_json(data)
                report.verify(plan)
    except library_storage.ERRORS:
        return error("Could not verify the stored file or access the runner.", 503)
    except (ValueError, httpx.HTTPError):
        return error(
            "Could not verify a complete result. Check the reader limits and local runner.", 502
        )
    return report
