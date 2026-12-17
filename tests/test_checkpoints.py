from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.db import connection, connections
from django.test import Client
from django.utils import timezone

from solvio import worker
from solvio.evidence import preview_search
from solvio.models import Lab, Turn
from solvio.runtime import snapshot
from solvio.search_policy import load_search

pytestmark = pytest.mark.django_db(transaction=True)
claim = async_to_sync(worker.claim)
execute = async_to_sync(worker.execute)


def post(client, path, **data):
    return client.post("/api/" + path, data, content_type="application/json")


def decide(client, turn, choice="approve", **extra):
    return post(client, f"runs/{turn.pk}/decision", decision=choice, **extra)


@pytest.fixture
def paused(client, settings, monkeypatch, europe_pubmed):
    client.force_login(User.objects.create_user("scientist"))
    lab = post(client, "labs", name="Example").json()["id"]
    client.defaults["HTTP_X_SOLVIO_LAB"] = lab
    calls = []
    outputs = iter(['{"terms":["examples","outcomes","review"]}', "Observation [1]"])

    async def respond(self, request):
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "ergo:cloud",
                            "remote_host": "https://ollama.com",
                            "remote_model": "ergo",
                        }
                    ]
                },
            )
        if request.url.path == "/api/chat":
            calls.append("model")
            return httpx.Response(
                200,
                json={
                    "message": {"content": next(outputs)},
                    "done": True,
                    "prompt_eval_count": 100,
                    "eval_count": 20,
                },
            )
        assert request.url.host == "www.ebi.ac.uk"
        calls.append(request.url.params["query"])
        rows = (
            []
            if len(calls) == 2
            else [{"pmid": "1", "title": "Example", "abstractText": "Example findings"}]
        )
        return httpx.Response(200, json={"hitCount": len(rows), "resultList": {"result": rows}})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    job = post(
        client,
        "chat",
        mode="papers",
        question="Find papers about examples and outcomes",
        reviewSearch=True,
    ).json()
    first = claim()
    execute(first)
    assert claim() is None
    turn = Turn.objects.get(pk=job["id"])
    assert turn.status == "awaiting" and not turn.searches and calls == ["model"]
    assert [u["stage"] for u in turn.usage] == ["planning"]
    assert client.get("/api/workspace").json()["threads"][0]["awaiting"]
    key = client.cookies[settings.SESSION_COOKIE_NAME].value
    assert async_to_sync(snapshot)(key, job["id"], True, lab)["plan"] == turn.plan
    return turn, first, calls


def test_resume_same_run_once(client, paused):
    turn, first, calls = paused
    (query,) = turn.plan["queries"]
    assert query["kind"] == "PubMed" and query["service"] == "Europe PMC"
    assert query["destination"] == "www.ebi.ac.uk" and query["requestLimit"] == 2
    assert query["transientRetries"] == 1
    assert "review" in query["query"] and "review" not in query["retry"]
    assert post(client, "chat", thread=str(turn.thread_id), question="Another").status_code == 409
    assert decide(client, turn, terms=["changed"]).status_code == 400
    assert decide(client, turn).status_code == 200
    assert decide(client, turn).status_code == 409
    resumed = claim()
    assert resumed.pk == turn.pk and resumed.started != first.started
    assert not async_to_sync(worker.update_job)(first, answer="Late")
    execute(resumed)
    turn.refresh_from_db()
    assert calls == ["model", query["query"], query["retry"], "model"]
    assert [s["requests"] for s in turn.searches] == [1, 1]
    assert [u["stage"] for u in turn.usage] == ["planning", "answer"]
    assert turn.status == "complete" and turn.answer == "Observation [1]"
    assert not client.get("/api/workspace").json()["threads"][0]["awaiting"]
    lab = Lab.objects.get()
    assert lab.usage_count == 1
    detail = lab.events.get(action="Search plan approved").detail
    assert "outcomes" not in str(detail) and "Private" not in str(detail)


@pytest.mark.parametrize(
    "field",
    [
        "destination",
        "requestLimit",
        "identifiers",
        "limit",
        "timeoutSeconds",
        "toolId",
        "toolVersion",
    ],
)
def test_changed_disclosure_needs_new_plan(client, paused, field):
    turn, _, calls = paused
    del turn.plan["queries"][0][field]
    turn.save(update_fields=["plan"])
    assert decide(client, turn).status_code == 409
    assert claim() is None and calls == ["model"]


def test_private_cancel(client, paused):
    turn, _, calls = paused
    user = client.session["_auth_user_id"]
    client.force_login(User.objects.create_user("other"))
    assert decide(client, turn).status_code == 404
    client.force_login(User.objects.get(pk=user))
    assert decide(client, turn, "cancel").status_code == 200
    assert decide(client, turn).status_code == 409
    assert claim() is None and calls == ["model"]
    assert post(client, "chat", thread=str(turn.thread_id), question="Another").status_code == 202


@pytest.mark.parametrize("case", ["model", "source", "expired", "sweep", "after_approval", "query"])
def test_no_lookup_when_stale(client, paused, settings, case):
    turn, _, calls = paused
    if case == "model":
        settings.MODEL = "different:cloud"
    elif case in ("expired", "sweep"):
        Turn.objects.update(started=timezone.now() - timedelta(days=2))
    elif case == "source":
        settings.SEARCH_SERVICES = {}
    else:
        assert decide(client, turn).status_code == 200
        if case == "query":
            turn.refresh_from_db()
            turn.plan["terms"] = ["changed"]
            turn.save(update_fields=["plan"])
        else:
            settings.SEARCH_SERVICES = {}
        execute(claim())
    if case == "sweep":
        async_to_sync(worker.expire)()
    assert decide(client, turn).status_code == 409
    turn.refresh_from_db()
    assert turn.status in ("stopped", "failed") and calls == ["model"] and claim() is None


def test_budget_rechecked_without_charging_another_request(client, paused):
    turn, _, calls = paused
    lab = Lab.objects.get()
    response = client.patch(
        "/api/lab",
        {"action": "budget", "revision": lab.revision, "dailyUsd": "1.00", "reserveUsd": "0.25"},
        content_type="application/json",
    )
    assert response.status_code == 200
    assert decide(client, turn).status_code == 429
    turn.refresh_from_db()
    assert turn.status == "awaiting" and calls == ["model"]
    assert decide(client, turn, "cancel").status_code == 200


def test_review_requires_public_search(client):
    assert (
        post(client, "chat", question="Example", mode="chat", reviewSearch=True).status_code == 400
    )
    assert post(client, "chat", question="Example", reviewSearch="true").status_code == 400


def test_two_tabs_approve_once(client, paused):
    if connection.vendor == "sqlite" and "memory" in connection.settings_dict["NAME"]:
        pytest.skip("Shared in-memory SQLite does not wait on concurrent table locks")
    turn, _, calls = paused
    other = Client(**client.defaults)
    other.force_login(turn.thread.owner)
    barrier = Barrier(2)

    def approve(browser):
        try:
            barrier.wait(timeout=5)
            return decide(browser, turn).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(approve, [client, other])) == [200, 409]
    assert claim().pk == turn.pk and claim() is None
    assert Lab.objects.get().events.filter(action="Search plan approved").count() == 1
    assert calls == ["model"]


def test_multi_source_preview_uses_selected_services():
    services = load_search({"SOLVIO_PUBMED_PROVIDER": "ncbi"})
    plan = {
        "terms": ["example", "review", "study"],
        "sources": ["PubMed", "ClinicalTrials.gov", "ChEMBL"],
    }
    pubmed, registry, single = preview_search(plan, services)
    assert pubmed["service"] == services["PubMed"]
    assert pubmed["query"] == "(example AND review AND study) AND hasabstract"
    assert pubmed["retry"] == "(example AND review) AND hasabstract"
    assert registry["query"] == "example AND review AND study"
    assert registry["retry"] == "example AND review"
    assert single["query"] == "example" and "retry" not in single


def test_read_plan_does_not_approve_or_dismiss_next_answer(client, paused):
    turn, _, calls = paused

    def seen(status):
        data = {"items": [{"id": str(turn.id), "status": status}]}
        return client.post("/api/notifications/read", data, content_type="application/json").json()[
            "unread"
        ]

    assert client.get("/api/notifications").json()["items"][0]["status"] == "awaiting"
    assert seen("awaiting") == 0
    assert claim() is None and calls == ["model"]
    assert client.get("/api/runs/open").json()["open"][str(turn.thread_id)] == "awaiting"
    assert decide(client, turn).status_code == 200
    execute(claim())
    assert seen("awaiting") == 1
    assert seen("complete") == 0


def test_retry_preview_frozen_scope(client, paused):
    turn, _, calls = paused
    turn.status = "failed"
    turn.searches = [{"kind": "PubMed", "count": 0}]
    dates = ["2025-01-01", "2025-12-31"]
    turn.plan.update(publicationDates=dates, checkpoint="approved")
    turn.save()
    body = dict(
        question=turn.question,
        mode="papers",
        thread=str(turn.thread_id),
        searchPolicy=turn.plan["policy"],
        retrySearch={"turn": str(turn.pk), "terms": ["new topic", "outcomes", "children"]},
        reviewSearch=True,
    )
    for patch in [
        {"thread": None},
        {"question": "changed"},
        {"mode": "trials"},
        {"reviewSearch": False},
        {"searchPolicy": "old"},
        {"context": ["notes"]},
        {"retrySearch": {"turn": str(turn.pk), "terms": ["term OR other"]}},
        {"retrySearch": {"turn": str(turn.thread_id), "terms": ["term"]}},
    ]:
        assert post(client, "chat", **(body | patch)).status_code in (400, 409)
    for field in ["bibliography", "affiliationSearch", "projectLink", "steps", "cohortEvidence"]:
        Turn.objects.filter(pk=turn.pk).update(plan=turn.plan | {field: {}})
        assert post(client, "chat", **body).status_code == 409
    turn.save()
    accepted = post(client, "chat", **body)
    assert accepted.status_code == 202, accepted.content
    execute(claim())
    retry = Turn.objects.get(pk=accepted.json()["id"])
    assert retry.status == "awaiting" and retry.plan["retryOf"] == str(turn.pk)
    assert retry.plan["publicationDates"] == dates
    assert "new topic" in retry.plan["queries"][0]["query"]
    assert "retry" not in retry.plan["queries"][0]
    assert calls == ["model"] and not retry.usage and not retry.searches
    assert decide(client, retry, "cancel").status_code == 200
    assert claim() is None and calls == ["model"]
