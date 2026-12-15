"""A new host process may only release the original disposable test job."""

import json
import subprocess
from types import SimpleNamespace

import pytest

from deploy.nextflow import handoff, rehearse

CONTAINER = "c" * 64
NETWORK = "solvio-rehearsal-" + "d" * 32
IMAGE = "a" * 64
WORKFLOW = "b" * 64
ENGINE = ["podman", "--connection", "test"]
RECEIPT = '{"runId":"run","task":{"job":"2","directory":"/work/task"}}'


@pytest.fixture
def runner(monkeypatch, tmp_path):
    monkeypatch.setattr(handoff, "ROOT", tmp_path / "checkpoints")
    return SimpleNamespace(engine=ENGINE, profile={"profile": "digest", "architecture": "aarch64"})


@pytest.fixture
def token(runner):
    sources = {name: rehearse.sha(raw) for name, raw in rehearse.workflow_sources().items()}
    sources.update(
        {f"slurm/{name}": rehearse.sha(raw) for name, raw in rehearse.scheduler_sources().items()}
    )
    return handoff.save(
        container=CONTAINER,
        network=NETWORK,
        environment=rehearse.environment(runner, IMAGE, WORKFLOW, sources),
        receipt=RECEIPT,
    )


def test_host_file_is_private_integrity_checked_and_single_use(token):
    path = handoff.ROOT / token
    assert path.stat().st_mode & 0o077 == 0
    assert handoff.load(token)["receipt"] == RECEIPT
    with pytest.raises(ValueError, match="checkpoint ID"):
        handoff.load("../" + token)
    data = path.read_bytes()
    path.write_bytes(data.replace(b"/work/task", b"/work/other"))
    with pytest.raises(ValueError, match="changed"):
        handoff.load(token)
    path.write_bytes(data)
    handoff.claim(token)
    with pytest.raises(ValueError, match="already claimed"):
        handoff.claim(token)
    with pytest.raises(ValueError, match="already claimed"):
        handoff.load(token)


@pytest.mark.parametrize("key", ["profile", "engine", "sources", "runtime"])
def test_host_rejects_drift_before_claim(runner, token, key):
    record = handoff.load(token)
    assert rehearse.restore_environment(runner, record)[:2] == (IMAGE, WORKFLOW)
    record["environment"][key] = "different"
    with pytest.raises(ValueError, match="original runner"):
        rehearse.restore_environment(runner, record)
    assert handoff.load(token)["container"] == CONTAINER


@pytest.fixture
def container():
    return {
        "Id": CONTAINER,
        "Image": IMAGE,
        "Config": {"Labels": {handoff.LABEL: NETWORK}},
        "NetworkSettings": {"Networks": {NETWORK: {}}},
        "State": {"Running": True},
    }


@pytest.mark.parametrize(
    "change",
    [
        {"Id": "f" * 64},
        {"Image": WORKFLOW},
        {"Config": {"Labels": {}}},
        {"NetworkSettings": {"Networks": {NETWORK: {}, "second": {}}}},
        {"State": {"Running": False}},
    ],
)
def test_mismatched_container_cannot_be_released_or_removed(token, container, change, monkeypatch):
    def exists(args, **kwargs):
        assert args == [*ENGINE, "container", "exists", CONTAINER]
        return subprocess.CompletedProcess(args, 0)

    def inspect(args, **kwargs):
        assert args == [*ENGINE, "container", "inspect", CONTAINER]
        return json.dumps([container | change])

    monkeypatch.setattr(subprocess, "run", exists)
    monkeypatch.setattr(subprocess, "check_output", inspect)
    with pytest.raises(ValueError, match="original running"):
        rehearse.resume(ENGINE, token, handoff.load(token))
    assert handoff.load(token)["container"] == CONTAINER


@pytest.mark.parametrize("state", ["expired", "foreign", "error"])
def test_only_matching_expired_network_is_removed(token, monkeypatch, state):
    removed = []

    def run(args, **kwargs):
        if args == [*ENGINE, "container", "exists", CONTAINER]:
            return subprocess.CompletedProcess(args, 125 if state == "error" else 1)
        removed.append(args)

    def inspect(args, **kwargs):
        assert args == [*ENGINE, "network", "inspect", NETWORK]
        labels = {handoff.LABEL: NETWORK} if state == "expired" else {}
        return json.dumps([{"name": NETWORK, "labels": labels}])

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "check_output", inspect)
    error = subprocess.CalledProcessError if state == "error" else ValueError
    with pytest.raises(error):
        rehearse.resume(ENGINE, token, handoff.load(token))
    assert removed == ([[*ENGINE, "network", "rm", NETWORK]] if state == "expired" else [])
    assert (handoff.ROOT / token).exists() == (state != "expired")


def test_pause_then_fresh_host_resume_never_starts_a_second_cluster(runner, container, monkeypatch):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        if "observe" in args:
            kwargs["stdout"].write(RECEIPT.encode())
            return subprocess.CompletedProcess(args, 75)
        return subprocess.CompletedProcess(args, 0)

    def output(args, **kwargs):
        calls.append(args)
        if args[-1] == "supervise":
            assert f"--label={handoff.LABEL}={NETWORK}" in args
            return CONTAINER
        if "inspect" in args:
            return json.dumps([container])
        assert args[-1] == "reconnect" and kwargs["input"] == RECEIPT.encode()
        return json.dumps(
            {
                "scheduler": {"runId": "run", "receipts": [json.loads(RECEIPT)["task"]]},
                "first": {"PROJECT": {"native_id": "2", "workdir": "/work/task"}},
            }
        )

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "check_output", output)
    monkeypatch.setattr(rehearse.uuid, "uuid4", lambda: SimpleNamespace(hex="d" * 32))
    token = rehearse.execute(ENGINE, IMAGE, slurm=True, pause={"image": IMAGE})
    assert all("rm" not in args for args in calls)
    assert f"--label={handoff.LABEL}={NETWORK}" in calls[0]
    saved = handoff.load(token)
    report = rehearse.resume(ENGINE, token, saved)
    assert report["scheduler"]["reconnect"]["hostCheckpoint"] == token
    assert calls[-2:] == [
        [*ENGINE, "rm", "--force", "--ignore", CONTAINER],
        [*ENGINE, "network", "rm", NETWORK],
    ]
    assert sum(args[len(ENGINE)] == "run" for args in calls) == 1
    with pytest.raises(ValueError, match="already claimed"):
        rehearse.resume(ENGINE, token, saved)
    assert sum(args[-1] == "reconnect" for args in calls) == 1
