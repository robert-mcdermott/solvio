"""Shared transport and error mapping for approved local analysis jobs."""

import httpx
from django.http import JsonResponse

from .access import error


async def runner_request(endpoint, method, path, payload=None):
    async with httpx.AsyncClient(
        transport=httpx.AsyncHTTPTransport(uds=str(endpoint)), timeout=5, trust_env=False
    ) as client:
        response = await client.request(method, "http://runner/" + path, json=payload)
        response.raise_for_status()
        return response.json()


async def runner_response(operation):
    try:
        result = await operation
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 429:
            return error("The runner queue or history is full.", 429)
        if status == 409:
            return error("The run or runner changed. Check the program again.", 409)
        if status == 404:
            return error("This run expired or was removed.", 404)
        return error("The runner rejected the request.", 502)
    except (KeyError, ValueError, httpx.HTTPError):
        return error("Could not reach the local analysis runner. Refresh to check saved runs.", 502)
    if isinstance(result, JsonResponse):
        return result
    return JsonResponse(result, headers={"Cache-Control": "no-store"})
