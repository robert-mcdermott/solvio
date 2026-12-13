"""Crash the worker at actual storage boundaries, without any external services."""

import asyncio
import json
from datetime import timedelta

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.utils import timezone

from solvio import agent, evidence, worker
from solvio.meter import Meter
from solvio.models import Lab, LabUsage, Turn
from solvio.runtime import snapshot

pytestmark = pytest.mark.django_db(transaction=True)
claim = async_to_sync(worker.claim)
execute = async_to_sync(worker.execute)
sweep = async_to_sync(worker.expire)


def post(client, path, **data):
    return client.post("/api/" + path, data, content_type="application/json")


def abandon(job, age=timedelta(minutes=5)):
    Turn.objects.filter(pk=job.pk).update(started=timezone.now() - age)
    sweep()


@pytest.fixture
def research(client, monkeypatch):
    client.force_login(User.objects.create_user("researcher"))
    lab = post(client, "labs", name="Team").json()["id"]
    client.defaults["HTTP_X_SOLVIO_LAB"] = lab
    calls = []

    async def plan(question, previous, route):
        calls.append("planning")
        Meter(route, "planning").report(10, 5)
        return ["public", "study"], False

    async def lookup(kind, terms):
        calls.append(kind)
        if kind == "PubMed" and calls.count(kind) == 1:
            try:
                await asyncio.Event().wait()
            finally:
                calls.append("canceled")
        records = [{"kind": kind, "key": kind, "excerpt": "Example", "doi": "10.1234/same"}]
        if kind == "OpenAlex":
            records.append({"kind": kind, "key": "Second", "excerpt": "Saved"})
        return [{"kind": kind, "count": len(records), "time": "original " + kind}], records

    async def answer(system, messages, **kwargs):
        calls.append("answer")
        assert [r["key"] for r in json.loads(messages[-1]["content"])["records"]] == [
            "PubMed",
            "Second",
        ]
        Meter(kwargs["route"], "answer").report(20, 10)
        yield "Summary [1] [2]"

    monkeypatch.setattr(evidence, "plan", plan)
    monkeypatch.setattr(evidence, "retrieve", lookup)
    monkeypatch.setattr(agent, "generate", answer)
    return calls


def interrupt(client, monkeypatch, review=False):
    data = post(
        client, "chat", question="Example", tools=["PubMed", "OpenAlex"], reviewSearch=review
    ).json()
    if review:
        execute(claim())
        assert (
            post(client, "runs/" + data["id"] + "/decision", decision="approve").status_code == 200
        )
    job = claim()
    save = worker.update_job

    async def crash_after_save(turn, **fields):
        written = await save(turn, **fields)
        if fields.get("retrieval"):
            raise asyncio.CancelledError
        return written

    with monkeypatch.context() as patch:
        patch.setattr(worker, "update_job", crash_after_save)
        with pytest.raises(asyncio.CancelledError):
            execute(job)
    return job


@pytest.mark.parametrize("review", [False, True])
def test_resume_unfinished_only(client, monkeypatch, settings, research, review):
    job = interrupt(client, monkeypatch, review)
    assert research == ["planning", "PubMed", "OpenAlex", "canceled"]
    stored = Turn.objects.get()
    assert list(stored.retrieval) == ["OpenAlex"]
    assert stored.plan["finished"] == ["OpenAlex"]
    assert stored.status == "running" and not stored.sources
    view = client.get(f"/api/conversations/{job.thread_id}").json()["turns"][0]
    assert "retrieval" not in view and not view["sources"]
    key = client.cookies[settings.SESSION_COOKIE_NAME].value
    stream = async_to_sync(snapshot)(key, job.pk, True, client.defaults["HTTP_X_SOLVIO_LAB"])
    assert "retrieval" not in stream and stream["plan"]["finished"] == ["OpenAlex"]
    async_to_sync(worker.shutdown_job)(job)
    sweep()
    assert claim() is None
    abandon(job)
    resumed = claim()
    assert resumed.pk == job.pk and resumed.started != job.started
    assert not async_to_sync(worker.update_job)(job, answer="Late")
    assert not async_to_sync(worker.active_jobs)({job.pk: job})
    execute(resumed)
    stored.refresh_from_db()
    assert stored.status == "complete" and stored.answer == "Summary [1] [2]"
    assert stored.plan["recovered"] and stored.plan["retained"] == ["OpenAlex"]
    assert stored.retrieval is None
    assert stored.plan["finished"] == ["PubMed", "OpenAlex"]
    assert [trace["time"] for trace in stored.searches] == ["original PubMed", "original OpenAlex"]
    assert stored.searches[1]["duplicates"] == 1
    assert [s["key"] for s in stored.sources] == ["PubMed", "Second"]
    assert research == ["planning", "PubMed", "OpenAlex", "canceled", "PubMed", "answer"]
    assert Lab.objects.get().usage_count == 1
    assert sorted(LabUsage.objects.values_list("stage", flat=True)) == ["answer", "planning"]


@pytest.mark.parametrize("case", ["old", "second", "stopped", "policy", "route", "approval"])
def test_no_recovery_when_unsafe(client, monkeypatch, settings, research, case):
    job = interrupt(client, monkeypatch, review=True)
    if case == "stopped":
        assert post(client, f"runs/{job.pk}/stop").status_code == 200
    abandon(job, timedelta(days=2) if case == "old" else timedelta(minutes=5))
    if case == "second":
        abandon(claim())
    elif case in ("policy", "route", "approval"):
        if case == "policy":
            settings.SEARCH_SERVICES = {}
        elif case == "route":
            settings.MODEL = "other:cloud"
        else:
            stored = Turn.objects.get()
            stored.plan["terms"] = ["unexpected"]
            stored.save(update_fields=["plan"])
        execute(claim())
    assert claim() is None
    turn = Turn.objects.get()
    assert turn.status in ("failed", "stopped") and turn.retrieval is None
    assert research == ["planning", "PubMed", "OpenAlex", "canceled"]


def test_crash_during_answer_cannot_repeat_inference(client, monkeypatch, research):
    async def crash(*args, **kwargs):
        stored = await Turn.objects.aget()
        assert stored.retrieval is None and stored.sources
        research.append("answer")
        yield "Partial answer"
        raise asyncio.CancelledError

    # Interrupt the first attempt, so the recovery limit cannot mask an unsafe replay.
    post(client, "chat", question="Example", tools=["PubMed", "OpenAlex"])
    research.append("PubMed")  # Both lookups can return immediately.
    resumed = claim()
    monkeypatch.setattr(agent, "generate", crash)
    with pytest.raises(asyncio.CancelledError):
        execute(resumed)
    abandon(resumed)
    assert Turn.objects.get().status == "failed" and claim() is None
    assert research.count("answer") == 1


@pytest.mark.parametrize("missing_approval", [False, True])
def test_recovery_requires_lab_review(client, monkeypatch, research, missing_approval):
    Lab.objects.update(search_policy={"PubMed": {"review": "Europe PMC"}, "OpenAlex": "OpenAlex"})
    job = interrupt(client, monkeypatch, review=True)
    stored = Turn.objects.get()
    assert stored.plan["reviewTools"] == ["PubMed"] and stored.plan["reviewRequested"]
    if missing_approval:
        stored.plan.pop("checkpoint")
        stored.save(update_fields=["plan"])
    abandon(job)
    execute(claim())
    stored.refresh_from_db()
    if missing_approval:
        assert stored.status == "stopped" and research[-1] == "canceled"
    else:
        assert stored.status == "complete" and research[-2:] == ["PubMed", "answer"]
