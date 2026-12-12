import json
from datetime import timedelta

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.conf import settings
from django.test import Client
from django.utils import timezone

from solvio import agent, evidence, worker
from solvio.asgi import application
from solvio.models import Turn

pytestmark = pytest.mark.django_db(transaction=True)
credentials = {"username": "researcher", "password": "random-long-pass-2437"}


def submit(client, question="Question?", **kwargs):
    return client.post(
        "/api/chat", {"question": question, **kwargs}, content_type="application/json"
    )


def test_csrf():
    client = Client(enforce_csrf_checks=True)
    assert submit(client).status_code == 403
    client.get("/api/workspace")
    token = client.cookies[settings.CSRF_COOKIE_NAME].value
    assert (
        client.post(
            "/api/chat",
            {"question": "hello"},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        ).status_code
        == 202
    )


def test_upgrade_and_login(client):
    data = submit(client).json()
    assert (
        client.post(
            "/api/account/register", credentials, content_type="application/json"
        ).status_code
        == 200
    )
    assert client.get("/api/workspace").json()["threads"][0]["id"] == data["thread"]
    client.post("/api/account/logout")
    assert client.get("/api/workspace").json()["threads"] == []
    assert (
        client.post("/api/account/login", credentials, content_type="application/json").status_code
        == 200
    )
    assert client.get("/api/workspace").json()["name"] == "researcher"
    assert client.get("/api/workspace").json()["threads"][0]["id"] == data["thread"]


def test_access_policy(client, settings):
    settings.GUESTS = settings.SIGNUPS = False
    assert submit(client).status_code == 401
    assert (
        client.post(
            "/api/account/register", credentials, content_type="application/json"
        ).status_code
        == 403
    )
    assert not Turn.objects.exists()


@pytest.mark.parametrize(
    "data",
    [
        {"question": " "},
        {"question": "x" * 6001},
        {"mode": "custom"},
        {"attachment": {"name": "file.txt", "text": "binary\0file"}},
        {"attachment": {"name": "file.exe", "text": "demo"}},
    ],
)
def test_reject_bad_request(client, data):
    assert submit(client, **data).status_code == 400
    assert not Turn.objects.exists()


def test_ownership_and_bookmarks(client):
    first = submit(client).json()
    other = Client()
    submit(other)
    key = "PMID 123"
    Turn.objects.filter(pk=first["id"]).update(
        status="complete", sources=[{"key": key, "title": "original"}]
    )
    path = "/api/conversations/" + first["thread"]
    assert other.get(path).status_code == 404
    assert other.patch(path, {"title": "other"}, content_type="application/json").status_code == 404
    assert other.delete(path).status_code == 404
    assert submit(other, thread=first["thread"]).status_code == 404
    assert other.post("/api/runs/" + first["id"] + "/stop").status_code == 404
    payload = {"turn": first["id"], "key": key, "title": "forged"}
    assert other.post("/api/bookmarks", payload, content_type="application/json").status_code == 404
    for _ in range(2):
        assert (
            client.post("/api/bookmarks", payload, content_type="application/json").status_code
            == 200
        )
    assert other.get("/api/workspace").json()["bookmarks"] == []
    assert (
        client.patch(path, {"title": "Renamed"}, content_type="application/json").json()["title"]
        == "Renamed"
    )
    client.delete(path)
    assert client.get("/api/workspace").json()["bookmarks"] == [{"key": key, "title": "original"}]
    client.post("/api/bookmarks", {"key": key, "remove": True}, content_type="application/json")
    assert not client.get("/api/workspace").json()["bookmarks"]


def test_one_active_and_cancellation(client):
    first = submit(client).json()
    assert submit(client, thread=first["thread"]).status_code == 409
    job = async_to_sync(worker.claim)()
    assert async_to_sync(worker.claim)() is None
    assert client.post("/api/runs/" + first["id"] + "/stop").status_code == 200
    async_to_sync(worker.execute)(job)
    assert Turn.objects.get(pk=job.pk).status == "stopped"
    assert submit(client, thread=first["thread"]).status_code == 202


def test_expire_interrupted_only(client):
    data = submit(client).json()
    submit(client)
    Turn.objects.filter(pk=data["id"]).update(started=timezone.now() - timedelta(minutes=5))
    async_to_sync(worker.expire)()
    assert Turn.objects.get(pk=data["id"]).status == "failed"
    assert Turn.objects.filter(status="running").count() == 1


async def read_events(cookie, run_id):
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://127.0.0.1",
        cookies={settings.SESSION_COOKIE_NAME: cookie},
    ) as http:
        return await http.get(f"/api/runs/{run_id}/events")


def test_worker_replay_and_isolation(client, monkeypatch):
    async def records(*args):
        return [{"kind": "PubMed", "count": 1}], [{"key": "PMID 42"}]

    async def fake(system, messages, **kwargs):
        assert "PMID 42" in messages[-1]["content"]
        yield "Observation"
        yield " [1]"

    async def prepare(*args):
        return {"terms": ["test"], "sources": ["PubMed"]}

    monkeypatch.setattr(agent, "prepare", prepare)
    monkeypatch.setattr(evidence, "retrieve", records)
    monkeypatch.setattr(agent, "generate", fake)
    data = submit(client).json()
    job = async_to_sync(worker.claim)()
    async_to_sync(worker.execute)(job)
    session = client.cookies[settings.SESSION_COOKIE_NAME].value
    for _ in range(2):
        result = async_to_sync(read_events)(session, job.pk)
        assert result.status_code == 200 and "text/event-stream" in result.headers["content-type"]
        snapshot = json.loads(result.text.removeprefix("data: "))
        assert snapshot["answer"] == "Observation [1]" and snapshot["status"] == "complete"
    other = Client()
    submit(other)
    assert (
        async_to_sync(read_events)(
            other.cookies[settings.SESSION_COOKIE_NAME].value, data["id"]
        ).status_code
        == 404
    )
    client.post("/api/account/logout")
    assert async_to_sync(read_events)(session, data["id"]).status_code == 404
    assert not Turn.objects.filter(pk=job.pk).exists()


def test_no_records_never_synthesized(client, monkeypatch):
    async def unavailable(*args):
        return [{"kind": "PubMed", "count": 0}], []

    async def prepare(*args):
        return {"terms": ["test"], "sources": ["PubMed"]}

    monkeypatch.setattr(agent, "prepare", prepare)
    monkeypatch.setattr(evidence, "retrieve", unavailable)
    submit(client)
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    job = Turn.objects.get()
    assert job.status == "failed" and job.notice == "No usable PubMed records found."


def test_followup_keeps_citation_numbers(client, monkeypatch):
    data = submit(client).json()
    record = {"kind": "PubMed", "key": "PMID 23"}
    Turn.objects.update(status="complete", answer="See [1]", sources=[record])
    submit(client, "What limits study 1?", thread=data["thread"])

    async def fake(system, messages, **kwargs):
        assert json.loads(messages[-1]["content"])["records"] == [{"number": 1, **record}]
        yield "Limitations [1]"

    monkeypatch.setattr(agent, "generate", fake)
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    last = Turn.objects.last()
    assert last.status == "complete" and last.sources == [record]
    assert "previous evidence" in last.notice
