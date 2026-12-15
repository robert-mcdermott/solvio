"""One-time dispatch for a lab-approved, synthetic project proposal."""

import asyncio
import hashlib
import json
import time
from contextlib import aclosing

import httpx
from django.utils import timezone

from . import expression_results, pipeline_readiness
from .pipeline_contract import fingerprint
from .pipeline_readiness import Ticket


class ExecutionStopped(Exception):
    pass


async def messages(ticket):
    async with (
        httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(pipeline_readiness.ENDPOINT)),
            trust_env=False,
            timeout=65,
        ) as client,
        client.stream(
            "POST",
            "http://runner/execute",
            json=ticket.model_dump(),
            headers={"Accept-Encoding": "identity"},
        ) as response,
    ):
        response.raise_for_status()
        if response.headers.get("content-encoding", "identity") != "identity":
            raise ValueError
        size = 0
        buffer = bytearray()
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if size > 250000:
                raise ValueError
            buffer.extend(chunk)
            while (end := buffer.find(b"\n")) >= 0:
                if end > 100000:
                    raise ValueError
                yield json.loads(buffer[:end])
                del buffer[: end + 1]
        if buffer:
            raise ValueError


def verified(record):
    if not isinstance(record, str) or len(record) > 100000:
        raise ValueError
    digest = hashlib.sha256(record.encode()).hexdigest()
    # Only the exact verified comparison tables can be reconstructed from the
    # bundled bytes. Keep the new run's trace and report hashes in the chart.
    proof = {"record": record, "digest": digest, "comparison": "forward"}
    snapshot, _ = expression_results.archived(proof)
    return snapshot


async def execute(turn, refresh):
    review = turn.plan["pipelineReview"]
    spec = turn._proposal_spec
    await refresh("Rechecking approval and staging synthetic inputs")
    observation = await pipeline_readiness.inspect(spec, stage=True)
    if (
        observation.get("status") != "passed"
        or observation.get("profile") != spec["fingerprint"]
        or observation.get("instance") != review["instance"]
        or not observation.get("challenge")
    ):
        raise ExecutionStopped("Runner or resources changed. Start a new /nfcore proposal.")
    ticket = Ticket(
        run=fingerprint(review["proposal"]),
        profile=spec["fingerprint"],
        instance=review["instance"],
        challenge=observation.pop("challenge"),
        deadline=review["deadline"],
    )
    await refresh("Starting the approved synthetic run")
    if time.time() >= ticket.deadline:
        raise ExecutionStopped("Launch window closed. Start a new /nfcore proposal.")
    turn._dispatched = True
    result = None
    count = 0
    verifying = False
    total = spec["resources"]["tasks"]
    async with asyncio.timeout(5500), aclosing(messages(ticket)) as updates:
        async for event in updates:
            if result or not isinstance(event, dict):
                raise ValueError
            if set(event) == {"completed"} and not verifying:
                value = event["completed"]
                if type(value) is not int or not count <= value <= total:
                    raise ValueError
                count = value
                await refresh(f"Running Nextflow · {count} of {total} tasks completed")
            elif event == {"verifying": True} and not verifying:
                verifying = True
                await refresh("Verifying task trace, comparison tables, figures and report")
            elif verifying and set(event) == {"run", "record"} and event["run"] == ticket.run:
                result = verified(event["record"])
            else:
                raise ValueError
    if not result:
        raise ValueError
    return result, {
        **review,
        "run": ticket.run,
        "observed": observation,
        "tasks": total,
        "verified": timezone.now().isoformat(),
        "recordDigest": result["pipelineResult"]["digest"],
    }
