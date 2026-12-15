"""One-time dispatch for a lab-approved, synthetic project proposal."""

import asyncio
import hashlib
import json
import time
from contextlib import aclosing

import httpx
from django.utils import timezone

from . import expression_results, pipeline_readiness, runner_events
from .pipeline_contract import fingerprint
from .pipeline_readiness import Ticket

RECONNECT_DELAYS = (0, 1, 2)


class Interrupted(Exception):
    """No authoritative end state. Only read the original job from here."""


class ExecutionStopped(Exception):
    def __init__(self, message, reason="stopped"):
        super().__init__(message)
        self.reason = reason


def cancel(review):
    # Local job identifiers come from a saved, access-controlled turn.
    try:
        with httpx.Client(
            transport=httpx.HTTPTransport(uds=str(pipeline_readiness.ENDPOINT)),
            trust_env=False,
            timeout=2,
        ) as client:
            client.post(
                f"http://runner/runs/{review['run']}/cancel",
                headers={"X-Instance": review["instance"]},
            )
    except httpx.HTTPError:
        pass


def messages(ticket):
    return stream("POST", "/execute", json=ticket.model_dump())


def follow(review):
    return stream("GET", f"/runs/{review['run']}", instance=review["instance"])


async def stream(method, path, instance=None, **kwargs):
    async with (
        httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(pipeline_readiness.ENDPOINT)),
            trust_env=False,
            # The observer sends a heartbeat every two seconds, including verification.
            timeout=12,
        ) as client,
        client.stream(
            method,
            "http://runner" + path,
            headers={
                "Accept-Encoding": "identity",
                **({"X-Instance": instance} if instance else {}),
            },
            **kwargs,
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
            raise Interrupted


def verified(record):
    if not isinstance(record, str) or len(record) > 100000:
        raise ValueError
    digest = hashlib.sha256(record.encode()).hexdigest()
    # Only the exact verified comparison tables can be reconstructed from the
    # bundled bytes. Keep the new run's trace and report hashes in the chart.
    proof = {"record": record, "digest": digest, "comparison": "forward"}
    snapshot, _ = expression_results.archived(proof)
    return snapshot


async def authorize(turn, refresh):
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
        raise ExecutionStopped(
            "Runner or resources changed. Start a new /nfcore proposal.",
            runner_events.check_reason(observation) or "changed",
        )
    ticket = Ticket(
        run=fingerprint(review["proposal"]),
        profile=spec["fingerprint"],
        instance=review["instance"],
        challenge=observation.pop("challenge"),
        deadline=review["deadline"],
    )
    # Commit the observation before the first byte of the one permitted POST.
    # If we lose the response, this job may only be observed from now on.
    await refresh("Starting the approved synthetic run", checkpoint=observation)
    if time.time() >= ticket.deadline:
        raise ExecutionStopped("Launch window closed. Start a new /nfcore proposal.", "stale")
    turn._dispatched = True
    return ticket


async def consume(updates, review, total, refresh):
    result = None
    count = 0
    verifying = False
    async with aclosing(updates):
        async for event in updates:
            if result or not isinstance(event, dict):
                raise ValueError
            if set(event) == {"completed"} and not verifying:
                value = event["completed"]
                if type(value) is not int or not count <= value <= total:
                    raise ValueError
                count = value
                await refresh(f"Running Nextflow · {count} of {total} tasks completed")
            elif event == {"verifying": True}:
                verifying = True
                await refresh("Verifying task trace, comparison tables, figures and report")
            elif verifying and set(event) == {"run", "record"} and event["run"] == review["run"]:
                result = verified(event["record"])
            elif event == {"unavailable": True}:
                raise Interrupted
            elif event == {"cancelled": True} or event == {"failed": True}:
                raise ExecutionStopped(
                    "The original workflow stopped or failed. No verified result was saved."
                )
            else:
                raise ValueError
    if not result:
        raise Interrupted
    return result


async def execute(turn, refresh):
    review = turn.plan["pipelineReview"]
    total = turn._proposal_spec["resources"]["tasks"]
    ticket = None if "observed" in review else await authorize(turn, refresh)
    review = turn.plan["pipelineReview"]
    async with asyncio.timeout(5500):
        for attempt, delay in enumerate(RECONNECT_DELAYS):
            reconnect = ticket is None or attempt > 0
            if reconnect:
                await refresh("Reconnecting to the existing run · No new submission")
                if delay:
                    await asyncio.sleep(delay)
            try:
                result = await consume(
                    follow(review) if reconnect else messages(ticket), review, total, refresh
                )
            except (Interrupted, httpx.HTTPError, OSError, TimeoutError):
                if attempt + 1 == len(RECONNECT_DELAYS):
                    raise Interrupted from None
                continue
            return result, {
                **review,
                "tasks": total,
                "reconnected": reconnect,
                "verified": timezone.now().isoformat(),
                "recordDigest": result["pipelineResult"]["digest"],
            }
