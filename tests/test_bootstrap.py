import asyncio
import base64
import json
import struct

import pytest
from django.test import Client
from fastapi import HTTPException

from deploy.analysis.bootstrap import analyze
from solvio import bootstrap_pilot as pilot
from solvio.bootstrap_contract import TEMPLATE, BootstrapJob, BootstrapResult, digest, program
from solvio.podman_runner import BootstrapRunner
from solvio.visit_jobs import Queue

BASE = "/api/analysis/bootstrap"
DATA = "[[2,6],[null,null],[5,6],[null,null]]"
SETTINGS = {
    "operation": "paired_change",
    "table": "a" * 64,
    "x": 0,
    "y": 2,
    "seed": 42,
    "missing": "common",
    "unit": "points",
    "included": 2,
    "excluded": 2,
    "script": digest(program("paired_change", 42)),
}
SPEC = {"selection": SETTINGS, "sha256": digest(DATA)}
PROFILE = {"profile": "b" * 64, "mode": "bootstrap", "bootstrap": digest(TEMPLATE.read_text())}
JOB = {**SPEC, "key": "c" * 32, "data": DATA, "profile": PROFILE["profile"]}


@pytest.mark.parametrize(
    "change",
    [
        {"x": 2},
        {"x": 100},
        {"y": None},
        {"excluded": 1},
        {"included": 3},
        {"seed": 0},
        {"seed": -1},
        {"seed": False},
        {"operation": "bootstrap_mean"},
        {"operation": "other"},
        {"script": "d" * 64},
        {"unit": " "},
        {"code": "print(2)"},
    ],
)
def test_changed_settings_rejected(change):
    with pytest.raises(ValueError):
        BootstrapJob(**(JOB | {"selection": SETTINGS | change})).metadata()


@pytest.mark.parametrize(
    "rows",
    [
        "[[2,6],[null,7],[5,6],[1,null]]",
        "[[1,2],[3,4],[null],[null]]",
        "[[1,2],[3,4],[null,null],[1,1]]",
        DATA.replace("6", "true"),
        DATA.replace("6", "NaN"),
        DATA.replace("6", "1e120"),
        DATA.replace("6", '"6"'),
        DATA.replace("2,6", "2,6,7"),
    ],
)
def test_only_numeric_projected_rows(rows):
    with pytest.raises(ValueError):
        BootstrapJob(**(JOB | {"data": rows, "sha256": digest(rows)})).rows()


async def test_offline_runner_and_recovery(tmp_path, monkeypatch):
    runner = BootstrapRunner(None, "a" * 64)
    runner.profile = PROFILE
    job = BootstrapJob(**JOB)
    seen = []

    async def container(payload):
        obj = json.loads(payload)
        seen.append(obj)
        assert obj == {
            "operation": "paired_change",
            "seed": 42,
            "rows": json.loads(DATA),
            "template": PROFILE["bootstrap"],
        }
        return json.dumps(analyze(obj["rows"], obj["operation"], obj["seed"])).encode()

    monkeypatch.setattr(runner, "container", container)
    queue = Queue(runner, tmp_path / "jobs.sqlite3", BootstrapJob)
    try:
        assert queue.submit("user", job)["state"] == "queued"
        assert await queue.process_one()
        saved = queue.submit("user", job)
        assert len(seen) == 1
        assert saved["output"] == {
            "included": 2,
            "excluded": 2,
            "estimate": 2.5,
            "interval95": [1, 4],
        }
        assert queue.db.execute("SELECT payload FROM jobs").fetchone()[0] is None
        assert queue.history("another") == []
        for patch in [
            {"included": 4},
            {"estimate": 1.5},
            {"interval95": [4, 1]},
            {"interval95": [0, 5]},
            {"estimate": float("nan")},
        ]:
            with pytest.raises(ValueError):
                BootstrapResult.model_validate_json(json.dumps(saved["output"] | patch)).verify(
                    job.selection, job.rows()
                )
    finally:
        queue.db.close()


@pytest.mark.django_db(transaction=True)
def test_approvals_and_workspace_boundaries(settings, monkeypatch):
    settings.BOOTSTRAP_PILOT = True
    monkeypatch.setattr(pilot, "listening", lambda endpoint: True)
    calls = []

    async def send(endpoint, method, path, payload=None):
        calls.append((method, path, payload))
        if not path:
            return PROFILE
        return {"key": payload["key"], "state": "queued"}

    monkeypatch.setattr(pilot, "runner_request", send)
    client = Client(HTTP_HOST="localhost")

    def post(payload, suffix="", browser=client, **headers):
        return browser.post(BASE + suffix, payload, content_type="application/json", **headers)

    assert post(SPEC, "/review", REMOTE_ADDR="192.0.2.1").status_code == 404
    assert post(SPEC, "/review", HTTP_X_SOLVIO_LAB="lab").status_code == 404
    assert (
        post(SPEC, "/review", Client(HTTP_HOST="localhost", enforce_csrf_checks=True)).status_code
        == 403
    )
    assert post(SPEC | {"data": DATA}, "/review").status_code == 400
    assert post(JOB).status_code == 400
    assert not calls
    receipt = post(SPEC, "/review").json()
    assert calls == [("GET", "", None)]
    body = {"approval": receipt["approval"], "data": DATA}
    assert post(body, browser=Client(HTTP_HOST="localhost")).status_code == 409
    assert post(body | {"data": DATA.replace("5", "6")}).status_code == 409
    assert post(body | {"code": "x"}).status_code == 400
    with monkeypatch.context() as ctx:
        ctx.setattr(pilot.signing.TimestampSigner, "timestamp", lambda self: "1")
        old = post(SPEC, "/review").json()
    assert post(body | {"approval": old["approval"]}).status_code == 409
    assert not any(method == "POST" for method, *_ in calls)
    assert post(body).json()["key"] == receipt["key"]
    assert calls[-1][2] == JOB | {"key": receipt["key"]}

    async def prior(endpoint, method, path, payload=None):
        if method == "GET" and path:
            assert path.endswith("/" + receipt["key"])
            return SPEC | {"canRetry": True}
        return await send(endpoint, method, path, payload)

    monkeypatch.setattr(pilot, "runner_request", prior)
    repeat = SPEC | {"retry_of": receipt["key"]}
    assert post(repeat | {"selection": SETTINGS | {"unit": "other"}}, "/review").status_code == 409
    retry = post(repeat, "/review").json()
    assert retry["key"] != receipt["key"]
    assert post({"approval": retry["approval"], "data": DATA}).json()["key"] == retry["key"]
    assert calls[-1][2]["retry_of"] == receipt["key"]
    settings.BOOTSTRAP_PILOT = False
    assert post(body).status_code == 404
    settings.BOOTSTRAP_PILOT = True
    settings.PRODUCTION = True
    assert post(body).status_code == 404


@pytest.mark.django_db(transaction=True)
def test_review_binds_only_an_installed_environment(settings, monkeypatch):
    settings.BOOTSTRAP_PILOT = True
    monkeypatch.setattr(pilot, "listening", lambda endpoint: True)
    standard = PROFILE | {"image": "d" * 64}
    figure = standard | {
        "engine": "docker",
        "profile": "e" * 64,
        "image": "f" * 64,
        "environment": {"private": "omitted"},
    }
    profiles = [standard, figure]
    sent = []

    async def send(endpoint, method, path, payload=None):
        if method == "GET":
            assert path == "profiles"
            return profiles
        sent.append(payload)
        return {"key": payload["key"]}

    monkeypatch.setattr(pilot, "runner_request", send)
    browser = Client(HTTP_HOST="localhost")
    url = BASE + "/environments"
    assert browser.get(url, HTTP_X_SOLVIO_LAB="lab").status_code == 404
    assert browser.get(url, REMOTE_ADDR="192.0.2.1").status_code == 404
    result = browser.get(url)
    assert result["Cache-Control"] == "no-store"
    assert [p["figure"] for p in result.json()["options"]] == ["none", "histogram"]
    assert [p["engine"] for p in result.json()["options"]] == ["podman", "docker"]
    assert b"private" not in result.content
    assert result.json()["request"] == pilot.package_request()

    def review(**extra):
        return browser.post(BASE + "/review", SPEC | extra, content_type="application/json")

    assert review(profile="a" * 64).status_code == 409
    assert review(image=figure["image"]).status_code == 400
    ticket = review(profile=figure["profile"]).json()
    assert ticket["profile"] == figure
    body = {"approval": ticket["approval"], "data": DATA}
    assert (
        browser.post(
            BASE, body | {"profile": standard["profile"]}, content_type="application/json"
        ).status_code
        == 400
    )
    assert not sent
    assert browser.post(BASE, body, content_type="application/json").status_code == 200
    assert sent[0]["profile"] == figure["profile"]
    profiles.pop()
    assert review(profile=figure["profile"]).status_code == 409
    assert review(profile=standard["profile"]).status_code == 200


@pytest.mark.parametrize(
    "exception,reason",
    [(TimeoutError, "timeout"), (RuntimeError, "runner"), (ValueError, "validation")],
)
async def test_one_reviewed_retry_per_failed_job(tmp_path, monkeypatch, exception, reason):
    runner = BootstrapRunner(None, "a" * 64)
    runner.profile = PROFILE

    async def fail(payload):
        raise exception("PRIVATE")

    monkeypatch.setattr(runner, "container", fail)
    db = tmp_path / "retry.sqlite3"
    queue = Queue(runner, db, BootstrapJob)
    parent = JOB["key"]
    retry = JOB | {"key": "e" * 32, "retry_of": parent}

    def reject(owner, values):
        with pytest.raises(HTTPException) as exc:
            queue.submit(owner, BootstrapJob(**values))
        assert exc.value.status_code == 409

    try:
        queue.submit("user", BootstrapJob(**JOB))
        reject("user", retry)
        assert await queue.process_one()
        record = queue.get("user", parent)
        assert record["failure"] == reason and record["canRetry"]
        assert "PRIVATE" not in json.dumps(record) and DATA not in json.dumps(record)
        assert queue.db.execute("SELECT payload FROM jobs").fetchone()[0] is None
        reject("other", retry)
        reject("user", retry | {"selection": SETTINGS | {"unit": "other"}})
        rows = DATA.replace("5", "4")
        reject("user", retry | {"data": rows, "sha256": digest(rows)})
        runner.profile = PROFILE | {"profile": "f" * 64}
        retry["profile"] = runner.profile["profile"]
        child = BootstrapJob(**retry)
        assert queue.submit("user", child)["retryOf"] == parent
        assert queue.submit("user", child)["state"] == "queued"
        assert await queue.process_one()
        queue.db.close()
        queue = Queue(runner, db, BootstrapJob)
        assert not queue.get("user", child.key)["canRetry"]
        reject("user", retry | {"key": "a" * 32, "retry_of": child.key})
        queue.delete("user", child.key)
        assert not queue.get("user", parent)["canRetry"]
        reject("user", retry | {"key": "a" * 32})
    finally:
        queue.db.close()


@pytest.fixture
def figure_queue(tmp_path):
    runner = BootstrapRunner(None, "a" * 64)
    runner.profile = PROFILE | {"environment": {}, "pipeline": "bootstrap.histogram.v1"}
    queue = Queue(runner, tmp_path / "jobs.sqlite3", BootstrapJob)
    try:
        yield queue
    finally:
        queue.db.close()


def render(payload):
    assert payload == {
        "stage": "histogram",
        "rows": json.loads(DATA),
        "template": PROFILE["bootstrap"],
    }
    png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", 1800, 900) + b"IEND\xaeB`\x82"
    return json.dumps({"histogram": base64.b64encode(png).decode()}).encode()


def estimate(payload):
    return json.dumps(analyze(payload["rows"], payload["operation"], payload["seed"])).encode()


RETRY = JOB | {"key": "d" * 32, "retry_of": JOB["key"]}


async def test_worker_loss_and_reviewed_histogram_resume(figure_queue, tmp_path):
    queue = figure_queue
    stages = []
    rendering = asyncio.Event()

    async def container(data):
        payload = json.loads(data)
        stages.append(payload.get("stage", "estimate"))
        if "stage" not in payload:
            return estimate(payload)
        if len(stages) == 2:
            rendering.set()
            await asyncio.Future()
        return render(payload)

    queue.runner.container = container
    job = BootstrapJob(**JOB)
    assert queue.submit("owner", job)["stage"] == "estimate"
    assert queue.submit("owner", job)["state"] == "queued"
    duplicate = job.model_copy(update={"key": "a" * 32})
    with pytest.raises(HTTPException) as conflict:
        queue.submit("owner", duplicate)
    assert conflict.value.detail == "duplicate"
    assert queue.submit("other", duplicate)["state"] == "queued"
    queue.cancel("other", duplicate.key)
    worker = asyncio.create_task(queue.process_one())
    await asyncio.wait_for(rendering.wait(), 2)
    assert queue.history("owner")[0]["stage"] == "histogram"
    worker.cancel()
    with pytest.raises(asyncio.CancelledError):
        await worker
    queue.db.close()

    queue = Queue(queue.runner, tmp_path / "jobs.sqlite3", BootstrapJob)
    try:
        failed = queue.get("owner", job.key)
        assert failed["canRetry"] and failed["state"] == "interrupted"
        assert "checkpoint" not in failed and "output" not in failed
        assert not await queue.process_one()
        retry = BootstrapJob(**RETRY)
        with pytest.raises(HTTPException):
            queue.submit("other", retry)
        changed = DATA.replace("2,6", "3,6")
        with pytest.raises(HTTPException):
            queue.submit(
                "owner", retry.model_copy(update={"data": changed, "sha256": digest(changed)})
            )
        assert queue.submit("owner", retry)["stage"] == "resume_histogram"
        assert not queue.get("owner", job.key)["canRetry"]
        assert await queue.process_one()
        result = queue.get("owner", retry.key)
        assert result["state"] == "completed" and result["retryOf"] == job.key
        assert result["output"]["estimate"] == 2.5 and result["output"]["histogram"]
        assert stages == ["estimate", "histogram", "histogram"]
        assert not queue.db.execute(
            "SELECT 1 FROM jobs WHERE checkpoint IS NOT NULL OR payload IS NOT NULL"
        ).fetchone()
    finally:
        queue.db.close()


@pytest.mark.parametrize(
    "change", ["profile", "checkpoint", "queued_checkpoint", "payload", "cancel"]
)
async def test_histogram_checkpoint_guards(figure_queue, change):
    queue = figure_queue
    stages = []

    async def container(data):
        payload = json.loads(data)
        stages.append(payload.get("stage", "estimate"))
        if "stage" not in payload:
            return estimate(payload)
        if change == "cancel":
            queue.cancel("owner", JOB["key"])
            await asyncio.sleep(0)
        if len(stages) == 2:
            raise TimeoutError
        return render(payload)

    queue.runner.container = container
    job = BootstrapJob(**JOB)
    queue.submit("owner", job)
    if change == "payload":
        queue.db.execute("UPDATE jobs SET payload = payload || ' '")
    await queue.process_one()
    record = queue.get("owner", job.key)
    if change == "cancel":
        assert record["state"] == "canceled" and "output" not in record
        assert tuple(queue.db.execute("SELECT payload, checkpoint FROM jobs").fetchone()) == (
            None,
            None,
        )
        return
    if change == "payload":
        assert record["failure"] == "validation" and stages == []
        return
    assert record["failure"] == "timeout"
    retry = BootstrapJob(**RETRY)
    if change == "checkpoint":
        with queue.db:
            queue.db.execute("UPDATE jobs SET checkpoint = checkpoint || ' '")
        with pytest.raises(HTTPException) as error:
            queue.submit("owner", retry)
        assert error.value.status_code == 409 and queue.get("owner", job.key)["canRetry"]
        return
    if change == "profile":
        queue.runner.profile = queue.runner.profile | {"profile": "e" * 64}
        retry = retry.model_copy(update={"profile": queue.runner.profile["profile"]})
        assert queue.submit("owner", retry)["stage"] == "estimate"
        await queue.process_one()
        assert queue.get("owner", retry.key)["state"] == "completed"
        assert stages == ["estimate", "histogram", "estimate", "histogram"]
    else:
        queue.submit("owner", retry)
        queue.db.execute("UPDATE jobs SET checkpoint = checkpoint || ' ' WHERE state='queued'")
        await queue.process_one()
        assert queue.get("owner", retry.key)["failure"] == "validation"
        assert stages == ["estimate", "histogram"]
