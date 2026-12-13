import asyncio
import json

import httpx
import pytest
from fastapi import HTTPException

from solvio.visit_contract import Result, Submission, digest
from solvio.visit_jobs import KEEP, Queue, service

DATA = "[[1,1,1],[1,3,3],[2,5,5]]"
KEY = "c" * 32
OWNER = "a" * 64
OTHER = "b" * 64
PROFILE = "d" * 64


def job(key=KEY):
    return Submission(
        key=key,
        profile=PROFILE,
        sha256=digest(DATA),
        data=DATA,
        selection={
            "participant": 0,
            "x": 1,
            "y": 2,
            "missing": "common",
            "table": "e" * 64,
            "unit": "",
            "yUnit": "",
        },
    )


class Runner:
    def __init__(self):
        self.profile = {"profile": PROFILE, "code": "example"}
        self.calls = 0
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def execute(self, task):
        self.calls += 1
        if self.profile["profile"] != task.profile:
            raise HTTPException(409)
        self.started.set()
        await self.release.wait()
        return Result.model_validate_json(
            json.dumps(
                {"means": [[1, 2, 2, 2], [2, 1, 5, 5]], "pooled": [1, 1], "participants": [1, 1]}
            )
        ).verify(task.rows())


@pytest.fixture
def queue(tmp_path):
    q = Queue(Runner(), tmp_path / "runs")
    yield q
    q.db.close()


async def test_deduplicate_and_scope(queue):
    first = queue.submit(OWNER, job())
    assert queue.submit(OWNER, job()) == first
    with pytest.raises(HTTPException, match="409"):
        queue.submit(OWNER, job().model_copy(update={"profile": "e" * 64}))
    assert queue.history(OTHER) == []
    for fn in (queue.get, queue.cancel, queue.delete):
        with pytest.raises(HTTPException, match="404"):
            fn(OTHER, KEY)
    with pytest.raises(HTTPException, match="409"):
        queue.delete(OWNER, KEY)
    queue.runner.release.set()
    assert await queue.process_one()
    saved = queue.get(OWNER, KEY)
    assert saved["state"] == "completed" and saved["output"]["means"][0] == [1, 2, 2, 2]
    assert "payload" not in saved and "output" not in queue.history(OWNER)[0]
    assert queue.db.execute("SELECT payload FROM jobs").fetchone()[0] is None
    assert queue.submit(OWNER, job()) == saved
    assert not await queue.process_one() and queue.runner.calls == 1
    queue.delete(OWNER, KEY)
    assert queue.history(OWNER) == []


async def test_cancel_rejects_late_results(queue):
    queue.submit(OWNER, job())
    running = asyncio.create_task(queue.process_one())
    await queue.runner.started.wait()
    assert queue.get(OWNER, KEY)["state"] == "running"
    queue.cancel(OWNER, KEY)
    await running
    queue.finish((OWNER, KEY), "completed", "{}")
    assert queue.get(OWNER, KEY)["state"] == "canceled"
    assert tuple(queue.db.execute("SELECT payload,result FROM jobs").fetchone()) == (None, None)
    queue.submit(OTHER, job())
    assert queue.cancel(OTHER, KEY)["state"] == "canceled"
    assert not await queue.process_one()


async def test_restart_resumes_queued_only(tmp_path):
    path = tmp_path / "jobs"
    engine = Runner()
    before = Queue(engine, path)
    before.submit(OWNER, job())
    before.submit(OTHER, job())
    with before.db:
        before.db.execute("UPDATE jobs SET state='running' WHERE owner=?", (OWNER,))
    before.db.close()
    after = Queue(engine, path)
    assert after.get(OWNER, KEY)["state"] == "interrupted"
    assert (
        after.db.execute("SELECT payload FROM jobs WHERE owner=?", (OWNER,)).fetchone()[0] is None
    )
    engine.release.set()
    await after.process_one()
    assert after.get(OTHER, KEY)["state"] == "completed" and engine.calls == 1
    after.db.close()
    final = Queue(engine, path)
    assert final.get(OTHER, KEY)["output"]["participants"] == [1, 1]
    assert not await final.process_one()
    final.db.close()


async def test_expiry_and_changed_runner(queue):
    queue.submit(OWNER, job())
    with queue.db:
        queue.db.execute("UPDATE jobs SET created=created-301")
    assert not await queue.process_one()
    assert queue.get(OWNER, KEY)["state"] == "expired"
    with queue.db:
        queue.db.execute("UPDATE jobs SET created=created-?", (KEEP,))
    assert queue.history(OWNER) == []
    queue.submit(OWNER, job())
    queue.runner.profile = {"profile": "f" * 64}
    assert await queue.process_one()
    assert queue.get(OWNER, KEY)["state"] == "changed"


async def test_private_socket_api_contract(tmp_path):
    app = service(Runner(), tmp_path / "test")
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://runner"
        ) as client,
    ):
        path = "/" + OWNER
        details = path + "/" + KEY
        assert (await client.post(path, json=job().model_dump())).status_code == 202
        assert (await client.get(path)).json()["jobs"][0]["key"] == KEY
        assert (await client.get("/" + OTHER + "/" + KEY)).status_code == 404
        assert (await client.post(details)).json()["state"] == "canceled"
        assert (await client.delete(details)).json()["deleted"]
        assert (await client.get(details)).status_code == 404


async def test_secondary_image_is_bound_to_job_across_queue_restarts(tmp_path):
    primary, secondary = Runner(), Runner()
    secondary.profile = {"profile": "f" * 64, "image": "figure"}
    secondary.release.set()
    path = tmp_path / "jobs"
    q = Queue(primary, path, alternative=secondary)
    task = job().model_copy(update={"profile": secondary.profile["profile"]})
    try:
        q.submit(OWNER, task)
        assert await q.process_one()
        assert q.get(OWNER, KEY)["profile"] == secondary.profile
        assert primary.calls == 0 and secondary.calls == 1
        q.submit(OTHER, task)
    finally:
        q.db.close()
    q = Queue(primary, path)
    try:
        assert await q.process_one()
        assert q.get(OTHER, KEY)["state"] == "changed"
        assert q.get(OWNER, KEY)["state"] == "completed"
        assert primary.calls == 0
    finally:
        q.db.close()
