"""Exercise the real approval, HTTP, storage and recovery boundaries offline."""

import asyncio
import json
from datetime import timedelta

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone

from solvio import agent, evidence, review, worker
from solvio.meter import Meter
from solvio.models import Lab, LabUsage, Turn

pytestmark = pytest.mark.django_db(transaction=True)
claim = async_to_sync(worker.claim)
execute = async_to_sync(worker.execute)
steps = [
    {"focus": "Survival", "terms": ["example", "survival", "adults"]},
    {"focus": "Quality of life", "terms": ["example", "quality of life"]},
    {"focus": "Limitations", "terms": ["example", "bias"]},
]


def post(client, path, **data):
    return client.post("/api/" + path, data, content_type="application/json")


@pytest.fixture
def investigation(client, monkeypatch, europe_pubmed):
    client.force_login(User.objects.create_user("researcher"))
    lab = post(client, "labs", name="Example").json()["id"]
    client.defaults["HTTP_X_SOLVIO_LAB"] = lab
    calls = []
    payloads = []

    async def planner(system, messages, **kwargs):
        calls.append(kwargs["stage"])
        Meter(kwargs["route"], "planning").report(20, 12)
        yield json.dumps({"steps": steps})

    async def respond(self, request):
        assert request.url.host == "www.ebi.ac.uk"
        query = request.url.params["query"]
        calls.append(query)
        if "bias" in query:
            return httpx.Response(503)
        ids = [] if "adults" in query else ["1", "2"] if "quality" in query else ["1"]
        rows = [{"pmid": pk, "title": "Study", "abstractText": "Illustrative result"} for pk in ids]
        return httpx.Response(200, json={"hitCount": len(rows), "resultList": {"result": rows}})

    async def answer(system, messages, **kwargs):
        payloads.append(json.loads(messages[-1]["content"]))
        calls.append("answer")
        Meter(kwargs["route"], "answer").report(100, 20)
        yield "Summary [1] [2]"

    async def check(system, messages, **kwargs):
        calls.append(kwargs["stage"])
        Meter(kwargs["route"], "review").report(50, 10)
        yield "[]"

    monkeypatch.setattr(evidence, "generate", planner)
    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(review, "generate", check)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    job = post(
        client, "chat", mode="investigation", question="Compare outcomes", reviewSearch=False
    )
    execute(claim())
    turn = Turn.objects.get(pk=job.json()["id"])
    assert turn.status == "awaiting" and calls == ["planning"] and claim() is None
    assert turn.plan["steps"] == steps
    assert [q["focus"] for q in turn.plan["queries"]] == [s["focus"] for s in steps]
    return turn, calls, payloads


@pytest.mark.parametrize("crash", [False, True])
def test_overlap_fallback_and_partial_outage(client, investigation, monkeypatch, crash):
    turn, calls, payloads = investigation
    first, second, third = turn.plan["queries"]
    assert post(client, f"runs/{turn.pk}/decision", decision="approve").status_code == 200
    previous = claim()
    execute(previous)
    turn.refresh_from_db()
    assert turn.started is None and turn.plan["resumeAt"] == "search"
    assert not async_to_sync(worker.update_job)(previous, answer="Late")
    if crash:
        save = worker.update_job

        async def interrupt(job, **fields):
            ok = await save(job, **fields)
            if fields.get("retrieval"):
                raise asyncio.CancelledError
            return ok

        with monkeypatch.context() as patch:
            patch.setattr(worker, "update_job", interrupt)
            with pytest.raises(asyncio.CancelledError):
                execute(claim())
        turn.refresh_from_db()
        assert turn.plan["finished"] == ["Survival"]
        assert not turn.sources and not turn.searches
        Turn.objects.filter(pk=turn.pk).update(started=timezone.now() - timedelta(minutes=5))
        async_to_sync(worker.expire)()
    for stage in ["search", "synthesis", "review", None]:
        job = claim()
        assert job.pk == turn.pk and job.started != previous.started
        execute(job)
        turn.refresh_from_db()
        assert turn.plan.get("resumeAt") == stage
        if stage:
            assert turn.status == "running" and turn.started is None
            assert not async_to_sync(worker.active_jobs)({job.pk: job})
            assert not async_to_sync(worker.update_job)(job, answer="Late")
        if stage == "review":
            assert turn.answer == "Summary [1] [2]" and turn.retrieval is None
            assert [entry["stage"] for entry in turn.usage] == ["planning", "answer"]
    assert turn.status == "complete" and turn.retrieval is None
    assert LabUsage.objects.filter(run_id=turn.pk).count() == 3
    assert claim() is None
    if crash:
        assert turn.plan["retained"] == ["Survival"]
    assert calls == [
        "planning",
        first["query"],
        first["retry"],
        second["query"],
        third["query"],
        third["query"],
        "answer",
        "review",
    ]
    assert [u["stage"] for u in turn.usage] == ["planning", "answer", "review"]
    assert Lab.objects.get().usage_count == 1
    assert [r["key"] for r in turn.sources] == ["PMID 1", "PMID 2"]
    assert turn.searches[2]["duplicates"] == turn.searches[2]["kept"] == 1
    assert "“Limitations” was unavailable" in turn.notice
    assert payloads[0]["searches"] == [
        {"focus": "Survival", "citations": [1]},
        {"focus": "Quality of life", "citations": [1, 2]},
        {"focus": "Limitations", "citations": [], "error": "Service unavailable"},
    ]
    # Numbered follow-ups in this mode must still get a new proposal.
    post(client, "chat", thread=str(turn.thread_id), mode="investigation", question="Study 1?")
    execute(claim())
    assert Turn.objects.filter(status="awaiting").exists() and calls[-1] == "planning"


def test_revoked_between_steps(client, investigation, monkeypatch):
    turn, calls, _ = investigation
    assert post(client, f"runs/{turn.pk}/decision", decision="approve").status_code == 200
    save = worker.update_job

    async def revoke(job, **fields):
        ok = await save(job, **fields)
        if fields.get("retrieval"):
            await Lab.objects.aupdate(search_policy={})
        return ok

    monkeypatch.setattr(worker, "update_job", revoke)
    execute(claim())
    execute(claim())
    turn.refresh_from_db()
    first = turn.plan["queries"][0]
    assert calls == ["planning", first["query"], first["retry"]]
    assert turn.status == "failed" and "Search settings changed" in turn.notice
    assert turn.retrieval is None and not turn.sources


def test_changed_step_blocks_approval(client, investigation):
    turn, calls, _ = investigation
    turn.plan["steps"][1]["terms"] = ["different", "terms"]
    turn.save(update_fields=["plan"])
    assert post(client, f"runs/{turn.pk}/decision", decision="approve").status_code == 409
    assert claim() is None and calls == ["planning"]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "query",
        steps[:1],
        steps * 2,
        [steps[0], None],
        [steps[0], {**steps[1], "focus": "SURVIVAL"}],
        [steps[0], {**steps[1], "terms": ["Adults", "Survival", "EXAMPLE"]}],
        [steps[0], {**steps[1], "terms": ["example", "AND age"]}],
        [steps[0], {**steps[1], "terms": ["contact", "example@example.com"]}],
    ],
)
def test_reject_whole_invalid_proposal(bad):
    assert evidence.investigation_steps({"steps": bad}) == []


def test_no_lookup_without_approval(client, investigation):
    turn, calls, _ = investigation
    turn.plan.pop("checkpoint")
    Turn.objects.filter(pk=turn.pk).update(status="running", started=None, plan=turn.plan)
    execute(claim())
    turn.refresh_from_db()
    assert turn.status == "stopped" and calls == ["planning"]


def test_no_synthesis_without_evidence(client, investigation, monkeypatch):
    turn, calls, _ = investigation

    async def empty(kind, terms):
        return [{"kind": kind, "count": 0}], []

    monkeypatch.setattr(evidence, "retrieve", empty)
    assert post(client, f"runs/{turn.pk}/decision", decision="approve").status_code == 200
    for _ in range(len(steps) + 1):
        execute(claim())
    turn.refresh_from_db()
    assert calls == ["planning"] and turn.status == "failed"
    assert all(s["citations"] == [] for s in turn.searches)
    assert len(turn.searches) == len(steps)


def test_cancel_between_steps(client, investigation):
    turn, calls, _ = investigation
    assert post(client, f"runs/{turn.pk}/decision", decision="approve").status_code == 200
    execute(claim())
    turn.refresh_from_db()
    assert turn.stage == "Queued for search 2 of 3"
    page = client.get("/api/runs?status=queued").json()
    assert page["runs"][0]["id"] == str(turn.pk)
    assert post(client, f"runs/{turn.pk}/stop").status_code == 200
    async_to_sync(worker.expire)()
    turn.refresh_from_db()
    assert turn.status == "stopped" and turn.retrieval is None
    assert claim() is None and len(calls) == 3


def test_lost_review_never_replays_synthesis(client, investigation, monkeypatch):
    turn, calls, _ = investigation
    assert post(client, f"runs/{turn.pk}/decision", decision="approve").status_code == 200
    for _ in range(len(steps) + 1):
        execute(claim())
    job = claim()
    assert job.plan["resumeAt"] == "review"

    async def crash(*args):
        raise asyncio.CancelledError

    monkeypatch.setattr(agent, "assess", crash)
    with pytest.raises(asyncio.CancelledError):
        execute(job)
    Turn.objects.filter(pk=turn.pk).update(started=timezone.now() - timedelta(minutes=5))
    async_to_sync(worker.expire)()
    turn.refresh_from_db()
    assert turn.status == "failed" and turn.answer == "Summary [1] [2]"
    assert calls.count("answer") == 1 and claim() is None
    assert LabUsage.objects.filter(run_id=turn.pk, stage="answer").count() == 1


@pytest.mark.parametrize("change", ["query", "missing", "route"])
def test_invalid_continuation_fails_closed(client, investigation, settings, change):
    turn, calls, _ = investigation
    assert post(client, f"runs/{turn.pk}/decision", decision="approve").status_code == 200
    execute(claim())
    turn.refresh_from_db()
    if change == "query":
        turn.plan["steps"][1]["terms"] = ["unapproved", "terms"]
        turn.save(update_fields=["plan"])
    elif change == "missing":
        Turn.objects.filter(pk=turn.pk).update(retrieval=None)
    else:
        settings.MODEL = "other:cloud"
    execute(claim())
    turn.refresh_from_db()
    assert turn.status in ("stopped", "failed") and claim() is None
    assert len(calls) == 3 and not turn.answer


def test_another_workspace_can_use_released_slot(client, investigation):
    turn, calls, _ = investigation
    assert post(client, f"runs/{turn.pk}/decision", decision="approve").status_code == 200
    other = post(Client(), "chat", mode="chat", question="Other workspace").json()
    execute(claim())
    next_job = claim()
    assert str(next_job.pk) == other["id"]
    assert async_to_sync(worker.update_job)(next_job, status="stopped")
    resumed = claim()
    assert resumed.pk == turn.pk and resumed.plan["resumeAt"] == "search"
    assert len(calls) == 3


def test_saved_answer_cannot_be_replayed(client, investigation):
    turn, calls, _ = investigation
    assert post(client, f"runs/{turn.pk}/decision", decision="approve").status_code == 200
    for _ in range(len(steps) + 1):
        execute(claim())
    turn.refresh_from_db()
    assert turn.plan["synthesisSaved"] and turn.plan.pop("resumeAt") == "review"
    turn.save(update_fields=["plan"])
    execute(claim())
    turn.refresh_from_db()
    assert turn.status == "stopped" and turn.answer == "Summary [1] [2]"
    assert calls.count("answer") == 1 and "review" not in calls
