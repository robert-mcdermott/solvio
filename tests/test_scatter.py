import json
from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync
from django.test import Client
from fastapi import HTTPException

from deploy.analysis.scatter import validate
from solvio import agent, scatter_pilot, worker
from solvio.models import Turn
from solvio.podman_runner import ScatterRunner
from solvio.scatter_contract import ScatterJob, ScatterResult
from solvio.scatter_repair import propose
from solvio.visit_contract import digest
from solvio.visit_jobs import Queue

PROGRAM = """import numpy as np
n = 500
rng = np.random.default_rng(42)
x = rng.uniform(0, 1, n)
y = 0.5 * x + rng.normal(0, 0.1, n)
z = rng.normal(-1, 2, n)
points = np.column_stack((x, y, z))"""
PROFILE = {"profile": "a" * 64, "mode": "scatter"}


@pytest.mark.parametrize(
    "before,after",
    [
        ("500", "2001"),
        ("500", "1"),
        ("42", "4294967296"),
        ("42", "-1"),
        ("0, 1, n", "1, 1, n"),
        ("0.1", "0"),
        ("0.5 * x", "101 * x"),
        ("0.5 * x", "0.5 * z"),
        ("0.5 * x", "x ** 2"),
        ("500", "2 + 2"),
        ("500", "500 # comment"),
        ("n = 500", "n = 500\nprint(n)"),
        ("import numpy as np", "import os"),
        ("x, y, z", "x, y, z, n"),
        ("0.5", "1e99"),
        ("500", "５００"),
        ("42", "42\r"),
    ],
)
def test_restricted_language(before, after):
    assert validate(PROGRAM) == (500, 42)
    with pytest.raises(ValueError):
        validate(PROGRAM.replace(before, after))


async def test_queue_and_output(monkeypatch, tmp_path):
    runner = ScatterRunner("local", "b" * 64)
    runner.profile = PROFILE
    code = PROGRAM.replace("500", "2")
    job = ScatterJob(key="c" * 32, profile=PROFILE["profile"], sha256=digest(code), code=code)
    output = {"sha256": job.sha256, "seed": 42, "points": [[0, 1, 2], [2, 3, 4]]}
    for invalid in [
        {"seed": 41},
        {"points": [[0, 1, 2]] * 3},
        {"sha256": "b" * 64},
        {"points": [[0, 1, float("inf")]] * 2},
        {"html": "no"},
    ]:
        with pytest.raises(ValueError):
            ScatterResult.model_validate_json(json.dumps(output | invalid)).verify(job)
    with pytest.raises(ValueError):
        job.model_copy(update={"code": PROGRAM}).metadata()

    async def container(data):
        assert json.loads(data) == {"sha256": job.sha256, "code": code}
        return json.dumps(output).encode()

    monkeypatch.setattr(runner, "container", container)
    queue = Queue(runner, tmp_path / "runs.db", ScatterJob)
    try:
        assert queue.submit("one", job)["state"] == "queued"
        assert await queue.process_one()
        saved = queue.submit("one", job)
        assert saved["state"] == "completed" and saved["output"] == output
        assert saved["selection"] == {"seed": 42, "code": code}
        assert not await queue.process_one()
        assert queue.history("two") == []
        assert len(queue.history("one")) == 1
        queue.delete("one", job.key)
        queue.submit("two", job)
        assert queue.cancel("two", job.key)["state"] == "canceled"
        retry = job.model_copy(update={"key": "e" * 32, "retry_of": job.key})
        with pytest.raises(HTTPException) as rejected:
            queue.submit("two", retry)
        assert rejected.value.status_code == 409
        assert not await queue.process_one()
    finally:
        queue.db.close()


async def test_interrupted_legacy_plot_can_be_retried_once(tmp_path, monkeypatch):
    path = tmp_path / "old-queue.sqlite3"
    runner = ScatterRunner("local", "b" * 64)
    runner.profile = PROFILE
    code = PROGRAM.replace("500", "2")
    job = ScatterJob(key="d" * 32, profile=PROFILE["profile"], sha256=digest(code), code=code)

    async def container(payload):
        return json.dumps(
            {"sha256": job.sha256, "seed": 42, "points": [[0, 1, 2], [2, 3, 4]]}
        ).encode()

    monkeypatch.setattr(runner, "container", container)
    old = Queue(runner, path, ScatterJob)
    try:
        old.submit("one", job)
        with old.db:
            old.db.execute("UPDATE jobs SET state='running'")
            for column in ("failure", "retry_of", "retry_key"):
                old.db.execute(f"ALTER TABLE jobs DROP COLUMN {column}")
    finally:
        old.db.close()
    queue = Queue(runner, path, ScatterJob)
    try:
        interrupted = queue.submit("one", job)
        assert interrupted["failure"] == "interrupted" and interrupted["canRetry"]
        assert interrupted["selection"] == {"code": code, "seed": 42}
        retry = job.model_copy(update={"key": "a" * 32, "retry_of": job.key})
        queue.submit("one", retry)
        with pytest.raises(HTTPException) as rejected:
            queue.submit("one", retry.model_copy(update={"key": "f" * 32}))
        assert rejected.value.status_code == 409
        assert await queue.process_one()
        saved = queue.get("one", retry.key)
        assert saved["state"] == "completed" and saved["retryOf"] == job.key
        assert "failure" not in saved and not await queue.process_one()
    finally:
        queue.db.close()


SHORT = PROGRAM.replace("uniform(0, 1, n)", "random(n)").replace("((x, y, z))", "([x, y, z])")


async def test_model_draft_preserves_original_and_explains_each_change(monkeypatch):
    async def fake(*args, **kwargs):
        yield SHORT

    monkeypatch.setattr(agent, "generate", fake)
    turn = SimpleNamespace(question="random scatter", reasoning="default", plan={})
    await agent.draft_scatter(turn, None)
    assert turn.plan["scatterCode"] == SHORT
    repair = turn.plan["scatterRepair"]
    assert repair["code"] == PROGRAM
    assert repair["original"] == digest(SHORT)
    assert repair["sha256"] == digest(PROGRAM)
    assert [change["line"] for change in repair["changes"]] == [4, 7]


@pytest.mark.parametrize(
    "expr", ["normal(n)", "uniform(n)", "random(501)", "random(n) + 1", "random(n)\t"]
)
def test_no_partial_repair(expr):
    assert propose(SHORT.replace("random(n)", expr)) is None
    assert propose(SHORT + "\nprint(1)") is None


def test_preserve_distribution_and_axis_order():
    draft = (
        SHORT.replace("random(n)", "uniform(size=n)")
        .replace("normal(0, 0.1, n)", "standard_normal(n)")
        .replace("column_stack([x, y, z])", "stack((x,y,z),axis=1)")
    )
    assert propose(draft)["code"] == PROGRAM.replace("normal(0, 0.1, n)", "normal(0, 1, n)")
    assert propose(draft.replace("x,y,z", "x,z,y")) is None


async def test_bad_draft_is_never_executable(monkeypatch):
    async def fake(*args, **kwargs):
        yield PROGRAM + "\nprint(points)"

    monkeypatch.setattr(agent, "generate", fake)
    turn = SimpleNamespace(question="random scatter", reasoning="default", plan={})
    with pytest.raises(agent.ProviderError):
        await agent.draft_scatter(turn, None)
    assert "scatterCode" not in turn.plan


@pytest.mark.django_db(transaction=True)
def test_chat_draft_owned_review_and_expiry(monkeypatch, settings):
    settings.SCATTER_PILOT = True
    monkeypatch.setattr(scatter_pilot, "SCATTER_SOCKET", SimpleNamespace(is_socket=lambda: True))
    calls = []
    client = Client(HTTP_HOST="localhost")
    request = {"mode": "chat", "scatter": True, "question": "Plot 500 random XYZ points in 3D"}

    def post(path, payload):
        return client.post(path, payload, content_type="application/json")

    async def respond(system, messages, **kwargs):
        assert messages == [{"role": "user", "content": request["question"]}]
        yield "```python\n" + PROGRAM + "\n```"

    async def send(method, path, payload=None):
        calls.append((method, path, payload))
        if method == "GET":
            return PROFILE
        return {"key": payload["key"], "state": "queued"}

    monkeypatch.setattr(agent, "generate", respond)
    monkeypatch.setattr(scatter_pilot, "send", send)
    assert post("/api/chat", request | {"mode": "research"}).status_code == 400
    assert (
        post("/api/chat", request | {"attachment": {"name": "file.txt", "text": "no"}}).status_code
        == 400
    )

    def create():
        accepted = post("/api/chat", request)
        item = accepted.json()["id"]
        async_to_sync(worker.execute)(async_to_sync(worker.claim)())
        turn = Turn.objects.get(pk=item)
        assert turn.status == "complete" and turn.plan["scatterCode"] == PROGRAM
        return "/api/analysis/scatter/" + item

    path = create()
    other = create()
    assert client.get(path, REMOTE_ADDR="192.0.2.1").status_code == 404
    assert client.get(path, HTTP_X_SOLVIO_LAB="any").status_code == 404
    assert Client(HTTP_HOST="localhost").get(path).status_code == 404
    assert post(path + "/review", {"code": PROGRAM + "\nprint(1)"}).status_code == 400
    assert post(path, {"code": PROGRAM}).status_code == 400
    assert post(path + "/review", {"code": SHORT}).json() == {"repair": propose(SHORT)}
    assert not calls
    edit = PROGRAM.replace("500", "123")
    receipt = post(path + "/review", {"code": edit}).json()
    assert receipt["count"] == 123 and receipt["seed"] == 42
    assert receipt["sha256"] == digest(edit)
    approval = {"approval": receipt["approval"]}
    assert post(other, approval).status_code == 409
    assert post(path, approval | {"code": PROGRAM}).status_code == 400
    assert post(path, {"approval": receipt["approval"] + "x"}).status_code == 409
    assert calls == [("GET", "", None)]
    assert post(path, approval).json()["state"] == "queued"
    assert calls[-1][2]["code"] == edit
    assert calls[-1][2]["profile"] == PROFILE["profile"]
    with monkeypatch.context() as ctx:
        ctx.setattr(scatter_pilot.signing.TimestampSigner, "timestamp", lambda self: "1")
        old = post(path + "/review", {"code": edit}).json()
    assert post(path, {"approval": old["approval"]}).status_code == 409
    parent = "d" * 32

    async def prior(method, target, payload=None):
        if method == "GET" and target:
            assert target.endswith("/" + parent)
            return {"canRetry": True, "sha256": digest(edit)}
        return await send(method, target, payload)

    monkeypatch.setattr(scatter_pilot, "send", prior)
    assert post(path + "/review", {"code": PROGRAM, "retry_of": parent}).status_code == 409
    retry = post(path + "/review", {"code": edit, "retry_of": parent}).json()
    assert post(path, {"approval": retry["approval"]}).status_code == 200
    assert calls[-1][2]["retry_of"] == parent
    settings.SCATTER_PILOT = False
    assert client.get(path).status_code == 404
    assert post("/api/chat", request).status_code == 400
    settings.SCATTER_PILOT = True
    settings.PRODUCTION = True
    assert client.get(path).status_code == 404


@pytest.mark.django_db(transaction=True)
def test_chat_revision_uses_selected_program_and_never_replays_answer_text(monkeypatch, settings):
    settings.SCATTER_PILOT = True
    monkeypatch.setattr(scatter_pilot, "SCATTER_SOCKET", SimpleNamespace(is_socket=lambda: True))
    client = Client(HTTP_HOST="localhost")
    initial = {"mode": "chat", "scatter": True, "question": "Plot 500 random XYZ points"}
    selected = PROGRAM.replace("500", "2000").replace("42", "73")
    changed = selected.replace("rng.uniform(0, 1, n)", "rng.normal(0, 1, n)")
    calls = []

    async def generate(system, messages, **kwargs):
        calls.append((system, messages))
        yield changed if selected in system else PROGRAM

    monkeypatch.setattr(agent, "generate", generate)

    def post(data):
        return client.post("/api/chat", data, content_type="application/json")

    def complete(data):
        response = post(data)
        assert response.status_code < 300, response.content
        async_to_sync(worker.execute)(async_to_sync(worker.claim)())
        turn = Turn.objects.get(pk=response.json()["id"])
        assert turn.status == "complete"
        return turn

    parent = complete(initial)
    other = complete(initial)
    edit = "make the data points Guassian distributed rather than purely random."
    revision = {"turn": str(parent.pk), "action": "edit", "code": selected}
    request = initial | {
        "thread": str(parent.thread_id),
        "question": edit,
        "scatterRevision": revision,
    }
    for patch in [
        {"scatter": False},
        {"thread": None},
        {"thread": str(other.thread_id)},
        {"scatterRevision": revision | {"code": selected + "\nprint(1)"}},
        {"scatterRevision": revision | {"change": str(other.pk)}},
        {"scatterRevision": revision | {"instruction": "arbitrary text"}},
    ]:
        assert post(request | patch).status_code in {400, 409}
    revised = complete(request)
    assert revised.plan["scatterCode"] == changed
    assert calls[-1][1] == [{"role": "user", "content": edit}]
    assert selected in calls[-1][0] and PROGRAM not in calls[-1][0]
    assert len(calls) == 3
    rerun = complete(
        request
        | {
            "question": "run it",
            "scatterRevision": {"turn": str(revised.pk), "action": "rerun", "code": changed},
        }
    )
    assert rerun.plan["scatterCode"] == changed and len(calls) == 3
    missed = complete(
        initial | {"thread": str(parent.thread_id), "scatter": False, "question": edit}
    )
    missed.answer = "NEVER SEND THIS RESPONSE"
    missed.save(update_fields=["answer"])
    recovered = complete(
        request
        | {
            "question": "run the code so I can see the plot",
            "scatterRevision": revision | {"change": str(missed.pk)},
        }
    )
    assert recovered.plan["scatterCode"] == changed
    assert calls[-1][1] == [{"role": "user", "content": edit}]
    assert "NEVER SEND" not in str(calls[-1])
