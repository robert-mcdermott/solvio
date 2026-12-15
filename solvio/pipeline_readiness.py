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


# The only profile supported by the local project runner.
PROFILE = "c43f6a7d99ececb44e78fcfe53255a5e243168b60e9c8b9e6644421eedbbf552"


class Ticket(Contract):
    run: Hex
    instance: Hex
    challenge: Hex
    profile: Hex
    deadline: int


class Observation(Contract):
    instance: Hex | None = None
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


async def inspect(spec, *, stage=False):
    # Send a nonce and, when staging, the fixed profile hash. Never send the plan.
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
                headers={
                    "X-Readiness": challenge,
                    "Accept-Encoding": "identity",
                    **({"X-Stage": PROFILE} if stage else {}),
                },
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
            result = receipt(**observation.assess(spec))
            if (
                observation.instance
                and result["status"] == "passed"
                and result["profile"] == PROFILE
            ):
                result["instance"] = observation.instance
                if stage:
                    result["challenge"] = challenge
            return result
    except (httpx.HTTPError, OSError, TimeoutError):
        return receipt("unavailable")
    except ValueError:
        return receipt("invalid")


def receipt(status, **fields):
    return {"status": status, "checked": datetime.now(UTC).isoformat(), **fields}


def reviewed_configuration(report, digest):
    # Exclude timestamped run outputs. The reviewed record pins the original checks,
    # including the results against which equivalent development runs are verified.
    return {
        "format": "solvio.pipeline-configuration.v1",
        "reviewSHA256": digest,
        **{
            key: report[key]
            for key in (
                "pipeline",
                "version",
                "revision",
                "profile",
                "sourceSHA256",
                "workflowSHA256",
                "configSHA256",
                "adaptations",
                "images",
                "nextflow",
                "nfSchema",
                "nfSchemaSHA256",
                "synthetic",
                "features",
                "samples",
                "thresholds",
                "inputs",
            )
        },
    }
