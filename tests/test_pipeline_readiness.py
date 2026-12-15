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
            assert (await client.get("/status")).json() == {"busy": False, "launch": False}
            assert not start.is_set()
            assert (await client.get("/")).status_code == 422
            assert (await client.post("/")).status_code == 405
            headers = {"X-Readiness": "2" * 64}
            task = asyncio.create_task(client.get("/", headers=headers))
            await asyncio.wait_for(start.wait(), timeout=2)
            assert (await client.get("/status")).json() == {"busy": True, "launch": False}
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


async def test_synthetic_service_opt_in_and_replay(monkeypatch, tmp_path, observation, spec):
    import time

    from deploy.nextflow import execution, supervise
    from solvio import expression_results

    assert spec["fingerprint"] == ready.PROFILE
    assert observation.assess(execution.local_spec())["status"] == "passed"
    monkeypatch.setattr(execution, "OUTPUT", tmp_path / "runs")
    monkeypatch.setattr(execution, "USED", tmp_path / "receipts")

    async def observe(challenge, *args, staging):
        staging()
        return observation.model_copy(update={"challenge": challenge})

    calls = []

    async def workflow(folder, *args):
        calls.append(folder)
        yield execution.event(completed=5)

    monkeypatch.setattr(service, "observe", observe)
    monkeypatch.setattr(service, "stage", lambda root: (observation.assets, {}, {}))

    async def spawn(run, java_home, connection):
        from types import SimpleNamespace

        await supervise.supervise(run, java_home, connection)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(execution, "spawn", spawn)
    monkeypatch.setattr(supervise, "inputs", lambda folder: {})
    monkeypatch.setattr(execution, "workflow", workflow)
    monkeypatch.setattr(
        execution.example,
        "check_run",
        lambda *args: json.loads((expression_results.ROOT / "verified.json").read_text()),
    )

    def connect(enabled):
        app = service.service(tmp_path, None, allow_launch=enabled)
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://runner")

    headers = {"X-Readiness": "a" * 64, "X-Stage": ready.PROFILE}
    async with connect(False) as client:
        assert (await client.get("/", headers=headers)).status_code == 403
        assert (await client.post("/execute", json={})).status_code == 404
    for first in (True, False):
        async with connect(True) as client:
            response = await client.get("/", headers=headers)
            assert response.status_code == 200
            ticket = dict(
                run="3" * 64,
                profile=ready.PROFILE,
                challenge="a" * 64,
                deadline=int(time.time()) + 60,
                instance=response.json()["instance"],
            )
            assert (await client.get("/", headers=headers)).status_code == 409
            assert (
                await client.post("/execute", json=ticket | {"script": "echo"})
            ).status_code == 422
            for changed in [
                {"instance": "b" * 64},
                {"challenge": "c" * 64},
                {"profile": "0" * 64},
                {"deadline": 1},
            ]:
                assert (await client.post("/execute", json=ticket | changed)).status_code == 409
            result = await client.post("/execute", json=ticket)
            assert result.status_code == (200 if first else 409)
            if first:
                lines = [json.loads(line) for line in result.text.splitlines()]
                assert lines[0] == {"verifying": True}
                original = ticket["instance"]
                assert lines[-1]["run"] == ticket["run"]
                assert (calls[0] / "verified.json").read_text() == lines[-1]["record"]
            assert (await client.post("/execute", json=ticket)).status_code == 409
    async with connect(True) as client:
        path = "/runs/" + ticket["run"]
        assert (await client.get(path, headers={"X-Instance": "b" * 64})).status_code == 404
        response = await client.get(path, headers={"X-Instance": original})
        assert response.status_code == 200
        assert [json.loads(line) for line in response.text.splitlines()] == lines
        (calls[0] / "verified.json").write_text("{}")
        resp = await client.get(path, headers={"X-Instance": original})
        assert resp.json() == {"unavailable": True}
    with pytest.raises(FileExistsError):
        await supervise.supervise(ticket["run"], tmp_path, None)
    assert len(calls) == 1


async def test_observer_can_leave_and_rejoin_before_explicit_stop(monkeypatch, tmp_path):
    import time

    from deploy.nextflow import execution

    run, instance = "a" * 64, "b" * 64
    monkeypatch.setattr(execution, "USED", tmp_path)
    monkeypatch.setattr(execution, "OUTPUT", tmp_path)
    marker = tmp_path / run
    marker.mkdir()
    identity = {"run": run, "instance": instance}
    execution.write(
        marker / "launch.json",
        execution.event(**identity, profile=ready.PROFILE, directory="synthetic-" + "c" * 32),
    )
    for count in (2, 8):
        execution.write(
            marker / "state.json",
            execution.event(**identity, phase="running", completed=count, time=time.time()),
        )
        # Each connection is independent of the service that accepted the job.
        listener = execution.Launcher(tmp_path, None)
        response = await listener.follow(run, instance)
        assert json.loads(await anext(response.body_iterator)) == {"completed": count}
        await response.body_iterator.aclose()
        assert not (marker / "cancel").exists()
    assert await listener.cancel(run, instance) == {"requested": True}
    assert [json.loads(line) async for line in execution.watch(run, instance)] == [
        {"cancelled": True}
    ]


async def test_no_reservation_if_staging_fails(tmp_path, monkeypatch, observation):
    from deploy.nextflow import execution

    monkeypatch.setattr(execution, "OUTPUT", tmp_path)

    async def observe(*args, **kwargs):
        observation.host.freeMiB = 1000
        return observation

    monkeypatch.setattr(service, "observe", observe)
    launcher = execution.Launcher(tmp_path, None)
    result = await launcher.prepare("1" * 64, ready.PROFILE)
    assert not launcher.busy() and result.instance is None
    assert not list(tmp_path.iterdir())


def test_progress_from_trace(tmp_path):
    from deploy.nextflow import execution
    from solvio import expression_results

    assert execution.completed(tmp_path) == 0
    folder = tmp_path / "out/pipeline_info"
    folder.mkdir(parents=True)
    trace = (expression_results.ROOT / "task-trace.tsv").read_text().splitlines()
    (folder / "execution_trace_example.txt").write_text("\n".join(trace[:6]) + "\npartial")
    assert execution.completed(tmp_path) == 5


async def test_stream_close_stops_offline_workflow(monkeypatch, tmp_path):
    import signal

    from deploy.nextflow import execution

    stopped = []

    class Process:
        pid = 763
        returncode = None

        async def wait(self):
            assert stopped
            self.returncode = -15
            return self.returncode

    async def spawn(*args, **opts):
        assert args[0] == "./nextflow" and "-offline" in args
        assert opts["start_new_session"] and opts["cwd"] == tmp_path
        assert (
            opts["env"]["NXF_OFFLINE"] == "true" and opts["env"]["CONTAINER_CONNECTION"] == "test"
        )
        return Process()

    monkeypatch.setattr(execution.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(execution.os, "killpg", lambda pid, sig: stopped.append((pid, sig)))
    stream = execution.workflow(tmp_path, tmp_path, "test")
    assert json.loads(await anext(stream)) == {"completed": 0}
    await stream.aclose()
    assert stopped == [(763, signal.SIGTERM)]
