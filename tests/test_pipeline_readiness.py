import asyncio
import json

import httpx
import pytest
from asgiref.sync import async_to_sync

from deploy.nextflow import readiness as service
from deploy.nextflow.runtime import artifacts
from solvio import nfcore, pipeline_policy, pipeline_proposals
from solvio import pipeline_readiness as ready


@pytest.fixture
def spec(settings, tmp_path):
    settings.LOCAL = tmp_path
    settings.EXPRESSION_EXAMPLE = ""
    item = pipeline_policy.candidate(nfcore.current_snapshot())
    config = item["configuration"]
    return dict(
        configuration=config,
        fingerprint=item["pin"]["fingerprint"],
        execution="review-only",
        resources=pipeline_proposals.estimates(config),
    )


@pytest.fixture
def observation(spec):
    config = spec["configuration"]
    assert ready.NEXTFLOW == artifacts("x86_64")["nextflow"][1]
    return ready.Observation(
        challenge="1" * 64,
        java21=True,
        assets=ready.Assets(
            archive=service.example.ARCHIVE[1],
            workflow=config["workflowSHA256"],
            config=config["configSHA256"],
            inputs=config["inputs"],
            nextflow=service.example.VERSION,
            runtime=ready.NEXTFLOW,
            plugin=service.example.PLUGIN[1],
        ),
        host=ready.Host(
            isolated=True,
            architecture="amd64",
            cpus=1,
            totalMiB=4096,
            freeMiB=2048,
            images=sorted(
                {ref.split("@sha256:")[1] for ref in service.example.TASK_IMAGES.values()}
            ),
        ),
    )


@pytest.mark.parametrize(
    ("field", "value", "status"),
    [
        ("host.freeMiB", 2048, "passed"),
        ("host.freeMiB", 2047, "review"),
        ("host.architecture", "arm64", "review"),
        ("host.isolated", False, "blocked"),
        ("host.images", ["0" * 64] * 7, "blocked"),
        ("java21", False, "blocked"),
        ("assets.runtime", "2" * 64, "blocked"),
        ("assets.plugin", "2" * 64, "blocked"),
        ("assets.workflow", "2" * 64, "blocked"),
        ("assets.archive", "2" * 64, "blocked"),
        ("assets.config", "2" * 64, "blocked"),
        ("assets.inputs", {}, "blocked"),
        ("host", None, "blocked"),
        ("assets", None, "blocked"),
    ],
)
def test_assess(spec, observation, field, value, status):
    owner, _, key = field.rpartition(".")
    setattr(getattr(observation, owner) if owner else observation, key, value)
    result = observation.assess(spec)
    assert result["status"] == status
    assert "images" not in (result["host"] or {})
    assert result["requiredImages"] == 7 and result["requiredMiB"] == 2048


def test_limits_and_integrity(spec, observation):
    observation.host.totalMiB = 1024
    with pytest.raises(ValueError):
        observation.assess(spec)
    observation.host.freeMiB = 1024
    assert observation.assess(spec)["status"] == "blocked"
    observation.host.totalMiB = 8192
    spec["resources"]["parallelTasks"] = 2
    assert observation.assess(spec)["status"] == "blocked"
    spec["configuration"]["nextflow"] = "unknown"
    with pytest.raises(ValueError):
        observation.assess(spec)


@pytest.mark.parametrize(
    ("case", "status"),
    [
        ("good", "passed"),
        ("replay", "invalid"),
        ("oversized", "invalid"),
        ("extra", "invalid"),
        ("busy", "busy"),
        ("down", "unavailable"),
    ],
)
def test_private_exchange(spec, observation, case, status, monkeypatch):
    def handle(request):
        assert (
            str(request.url) == "http://runner/" and request.method == "GET" and not request.content
        )
        if case == "busy":
            return httpx.Response(409)
        if case == "down":
            raise httpx.ConnectError("local path")
        if case != "replay":
            observation.challenge = request.headers["X-Readiness"]
        data = observation.model_dump()
        if case == "extra":
            data["private"] = "local path"
        return httpx.Response(
            200, content=json.dumps(data) + (" " * 8193 if case == "oversized" else "")
        )

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", lambda uds: httpx.MockTransport(handle))
    result = async_to_sync(ready.inspect)(spec)
    assert result["status"] == status and "checked" in result
    assert "local path" not in str(result) and "challenge" not in result


def test_probe_serializes_requests(observation, tmp_path, monkeypatch):
    async def exercise():
        start, finish = asyncio.Event(), asyncio.Event()

        async def observe(nonce, home, connection):
            assert home == tmp_path and connection == "test"
            start.set()
            await finish.wait()
            return observation.model_copy(update={"challenge": nonce})

        monkeypatch.setattr(service, "observe", observe)
        transport = httpx.ASGITransport(app=service.service(tmp_path, "test"))
        async with httpx.AsyncClient(transport=transport, base_url="http://runner") as client:
            assert (await client.get("/")).status_code == 422
            assert (await client.post("/")).status_code == 405
            headers = {"X-Readiness": "2" * 64}
            task = asyncio.create_task(client.get("/", headers=headers))
            await asyncio.wait_for(start.wait(), timeout=2)
            assert (await client.get("/", headers=headers)).status_code == 409
            finish.set()
            assert (await task).json()["challenge"] == "2" * 64

    async_to_sync(exercise)()


@pytest.mark.parametrize("rootless", [True, False])
def test_read_only_podman_probe(rootless, monkeypatch):
    seen = []

    async def command(args, timeout):
        assert args[:3] == ["podman", "--connection", "test"]
        if args[3] == "info":
            flags = json.dumps(dict(rootless=rootless, seccompEnabled=True))
            return ("amd64 4 3221225472 4294967296 v2 " + flags).encode()
        assert rootless and args[3:5] == ["image", "inspect"]
        ref = args[-1]
        assert ref in service.example.TASK_IMAGES.values()
        seen.append(ref)
        arch = "arm64" if len(seen) == 1 else "amd64"
        return f"linux {arch} {ref.split('@')[1]} {json.dumps([ref])}".encode()

    monkeypatch.setattr(service, "command", command)
    host = async_to_sync(service.inspect_host)("test")
    assert host.isolated is rootless
    assert host.freeMiB == 3072 and host.totalMiB == 4096
    assert len(seen) == (7 if rootless else 0)
    assert len(host.images) == (6 if rootless else 0)
