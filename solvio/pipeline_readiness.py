"""Compare a fresh, private runner observation with one confirmed synthetic proposal."""

import asyncio
import secrets
from datetime import UTC, datetime
from typing import Literal

import httpx
from pydantic import Field

from .pipeline_contract import fingerprint
from .visit_contract import SOCKET, Contract, Hex

ENDPOINT = SOCKET.with_name("pipeline-check.sock")
# Only this self-contained Nextflow distribution has been reviewed for the profile.
NEXTFLOW = "12c725c78cc4b2c30a7b9c8694af18f0bb3bb969cc54d4cf5c24b7130bc4462c"


class Assets(Contract):
    archive: Hex
    workflow: Hex
    config: Hex
    inputs: dict[str, Hex]
    plugin: Hex
    runtime: Hex
    nextflow: str = Field(pattern=r"^[0-9.]{1,24}$")


class Host(Contract):
    isolated: bool
    architecture: Literal["amd64", "arm64", "other"]
    cpus: int = Field(ge=1, le=65536)
    freeMiB: int = Field(ge=0, le=2**36)
    totalMiB: int = Field(ge=1, le=2**36)
    # Only successfully inspected linux/amd64 images, by immutable digest.
    images: list[Hex] = Field(max_length=30)


class Observation(Contract):
    challenge: Hex
    java21: bool
    assets: Assets | None
    host: Host | None

    def assess(self, spec):
        config, limits = spec["configuration"], spec["resources"]
        if fingerprint(config) != spec["fingerprint"] or spec["execution"] != "review-only":
            raise ValueError
        host, assets = self.host, self.assets
        if host and host.freeMiB > host.totalMiB:
            raise ValueError
        expected = {ref.split("@sha256:")[1] for ref in config["images"].values()}
        matched = len(expected.intersection(host.images)) if host else 0
        cpus = limits["cpusPerTask"] * limits["parallelTasks"]
        memory = limits["memoryGiBPerTask"] * 1024 * limits["parallelTasks"]
        checks = {
            "java": self.java21,
            "nextflow": bool(
                assets and assets.runtime == NEXTFLOW and assets.nextflow == config["nextflow"]
            ),
            "plugin": bool(assets and assets.plugin == config["nfSchemaSHA256"]),
            "workflow": bool(
                assets
                and assets.archive == config["sourceSHA256"]
                and assets.workflow == config["workflowSHA256"]
            ),
            "configuration": bool(
                assets
                and assets.config == config["configSHA256"]
                and assets.inputs == config["inputs"]
            ),
            "isolation": bool(host and host.isolated),
            "images": matched == len(expected) > 0,
            "cpu": bool(host and host.cpus >= cpus),
            "memory": bool(host and host.freeMiB >= memory),
        }
        # Free RAM excludes reclaimable cache. An unverified margin is different
        # from an undersized machine. ARM hosts may also need amd64 emulation.
        if (
            not host
            or host.totalMiB < memory
            or not all(ok for k, ok in checks.items() if k != "memory")
        ):
            status = "blocked"
        elif not checks["memory"] or host.architecture != "amd64":
            status = "review"
        else:
            status = "passed"
        return {
            "status": status,
            "checks": checks,
            "profile": spec["fingerprint"],
            "nextflow": config["nextflow"],
            "schema": config["nfSchema"],
            "matched": matched,
            "requiredImages": len(expected),
            "requiredCpus": cpus,
            "requiredMiB": memory,
            "host": host.model_dump(exclude={"images"}) if host else None,
        }


async def inspect(spec):
    # Only a nonce crosses the socket. Do not upload the plan or relay service messages.
    challenge = secrets.token_hex(32)
    try:
        async with (
            asyncio.timeout(35),
            httpx.AsyncClient(
                transport=httpx.AsyncHTTPTransport(uds=str(ENDPOINT)), trust_env=False, timeout=32
            ) as client,
            client.stream(
                "GET",
                "http://runner/",
                headers={"X-Readiness": challenge, "Accept-Encoding": "identity"},
            ) as response,
        ):
            if response.status_code == 409:
                return receipt("busy")
            if response.status_code != 200:
                return receipt("unavailable")
            if response.headers.get("content-encoding", "identity") != "identity":
                return receipt("invalid")
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > 8192:
                    return receipt("invalid")
                data.extend(chunk)
            observation = Observation.model_validate_json(data)
            if observation.challenge != challenge:
                return receipt("invalid")
            return receipt(**observation.assess(spec))
    except (httpx.HTTPError, OSError, TimeoutError):
        return receipt("unavailable")
    except ValueError:
        return receipt("invalid")


def receipt(status, **fields):
    return {"status": status, "checked": datetime.now(UTC).isoformat(), **fields}
