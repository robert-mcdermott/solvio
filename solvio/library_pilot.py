"""Authenticated library -> private local runner bridge. Never expose a storage key."""

import json

import httpx
from asgiref.sync import sync_to_async
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from . import anndata_pilot, library_storage
from .access import FileInspection, body, error, limited
from .library_contract import ERRORS, Name, Plan, Report
from .research_files import AsyncChunks, runner_source
from .visit_contract import Contract


class Selection(Contract):
    source: FileInspection
    field: Name | None


def file_format(name):
    name = name.lower()
    if name.endswith((".h5", ".hdf", ".hdf5")):
        return "hdf5"
    if name.endswith(".parquet"):
        return "parquet"
    for ext in ("csv", "tsv", "csv.gz", "tsv.gz"):
        if name.endswith("." + ext):
            return ext
    raise ValueError


@require_POST
async def summary(request, pk):
    if not await sync_to_async(anndata_pilot.available)(request):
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
        fmt = file_format(source.name)
        version = await runner_source(request, source)
        plan = Plan(format=fmt, sha256=version.sha256, size=version.size, field=selection.field)
    except ValueError:
        return error("Check the selected version, file type and field name.")
    try:
        copy = await sync_to_async(library_storage.verified_copy, thread_sensitive=False)(version)
    except library_storage.ERRORS:
        return error("Could not verify the stored file. No analysis started.", 503)
    try:
        with copy:
            await runner_source(request, source)
            headers = {
                "Content-Length": str(version.size),
                "X-Solvio-Plan": json.dumps(plan.model_dump()),
            }
            async with (
                httpx.AsyncClient(
                    transport=httpx.AsyncHTTPTransport(uds=str(anndata_pilot.SOCKET)),
                    trust_env=False,
                    timeout=110,
                ) as client,
                client.stream(
                    "POST", "http://runner/library", headers=headers, content=AsyncChunks(copy)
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
    except (ValueError, OSError, httpx.HTTPError):
        return error(
            "Could not verify a complete result. Check the reader limits and local runner.", 502
        )
    await runner_source(request, source)
    return JsonResponse(report.model_dump(), headers={"Cache-Control": "no-store"})
