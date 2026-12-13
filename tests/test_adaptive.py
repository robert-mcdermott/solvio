"""Offline integration fixtures for the bounded follow-up planner."""

import json
from datetime import timedelta

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.utils import timezone

from solvio import adaptive, agent, evidence, worker
from solvio.budget import BudgetDenied
from solvio.meter import Meter
from solvio.models import LabUsage, Turn
from solvio.outbound import before_inference
from solvio.sources import PMC, PUBMED, TRIALS

pytestmark = pytest.mark.django_db(transaction=True)
SEARCH = {
    "action": "search",
    "basis": 1,
    "tool": "search_trials",
    "terms": ["survey", "followup"],
    "gap": "outcomes",
}


def post(client, path, **payload):
    return client.post("/api/" + path, payload, content_type="application/json")


def step(turn):
    job = async_to_sync(worker.claim)()
    assert job and job.pk == turn.pk
    async_to_sync(worker.execute)(job)
    turn.refresh_from_db()


def approve(client, turn, **patch):
    return post(
        client,
        f"runs/{turn.pk}/decision",
        **({"decision": "approve", "reviewId": turn.plan["reviewId"]} | patch),
    )


@pytest.fixture
def start(client, monkeypatch):
    client.force_login(User.objects.create_user("researcher"))
    lab = post(client, "labs", name="Lab").json()["id"]
    client.defaults["HTTP_X_SOLVIO_LAB"] = lab
    state = {"calls": [], "decision": SEARCH}

    async def initial(*args, **kwargs):
        yield '{"terms":["survey","patients","age"]}'

    async def decide(system, messages, **kwargs):
        assert kwargs["stage"] == "followup" and kwargs["planning"]
        state["prompt"] = json.loads(messages[0]["content"])
        state["calls"].append("decision")
        await before_inference(kwargs["stage"])
        Meter(kwargs["route"], kwargs["stage"]).report(10, 7)
        if state.get("timeout"):
            raise TimeoutError
        yield json.dumps(state["decision"])

    async def retrieve(kind, terms):
        state["calls"].append(kind)
        if state.get("error") == kind:
            return [{"kind": kind, "count": None, "error": "Timed out"}], []
        key = "PMID 1" if terms[1] == "patients" else "NCT01234567" if kind == TRIALS else "PMID 2"
        return [{"kind": kind, "count": 1}], [
            {"kind": kind, "key": key, "title": "Example", "excerpt": "A" * 1200 + "tail"}
        ]

    async def answer(system, messages, **kwargs):
        state["calls"].append("answer")
        state["payload"] = json.loads(messages[-1]["content"])
        yield "Summary [1]"

    async def assess(*args):
        return [], ""

    monkeypatch.setattr(evidence, "generate", initial)
    monkeypatch.setattr(adaptive, "generate", decide)
    monkeypatch.setattr(evidence, "retrieve", retrieve)
    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(agent, "assess", assess)

    def begin():
        job = post(client, "chat", mode="investigation", adaptive=True, question="Which outcomes?")
        turn = Turn.objects.get(pk=job.json()["id"])
        step(turn)
        assert turn.status == "awaiting" and not state["calls"]
        state["first"] = turn.plan["reviewId"]
        assert approve(client, turn).status_code == 200
        step(turn)
        step(turn)
        return turn

    return state, begin


@pytest.mark.parametrize("kind", [PUBMED, PMC, TRIALS])
def test_single_scoped_followup_across_worker_restart(start, client, kind):
    state, begin = start
    state["decision"] = SEARCH | {"tool": adaptive.TOOLS[kind].id}
    turn = begin()
    assert turn.status == "awaiting" and turn.retrieval is None
    assert state["calls"] == [PUBMED, "decision"]
    assert set(state["prompt"]) == {"tools", "question", "previous", "records"}
    assert set(state["prompt"]["tools"]) == {"search_pubmed", "search_trials", "search_pmc"}
    assert "tail" not in str(state["prompt"])
    assert turn.plan["basisKey"] == "PMID 1"
    assert turn.plan["queries"][-1]["kind"] == kind
    assert approve(client, turn, reviewId=state["first"]).status_code == 409
    assert approve(client, turn).status_code == 200
    step(turn)
    Turn.objects.filter(pk=turn.pk).update(started=timezone.now() - timedelta(minutes=5))
    async_to_sync(worker.expire)()
    step(turn)
    step(turn)
    assert turn.status == "complete" and len(turn.sources) == 2
    assert turn.searches[-1]["citations"] == [2]
    assert state["payload"]["adaptiveDecision"] == state["decision"]
    assert state["calls"] == [PUBMED, "decision", kind, "answer"]
    assert LabUsage.objects.filter(run_id=turn.pk, stage="followup").count() == 1


@pytest.mark.parametrize(
    "choice,action",
    [
        ({"action": "finish"}, "finish"),
        ({"action": "clarify", "gap": "population"}, "clarify"),
        ({"action": "finish", "tool": "search_trials"}, "unavailable"),
        (SEARCH | {"tool": "plan_python"}, "unavailable"),
        (SEARCH | {"tool": "search_pubmed", "terms": ["Patients", "SURVEY"]}, "unavailable"),
        (SEARCH | {"terms": ["a", "A"]}, "unavailable"),
        (SEARCH | {"terms": ["A", "AND B"]}, "unavailable"),
        (SEARCH | {"endpoint": "https://example.org"}, "unavailable"),
        (SEARCH | {"basis": True}, "unavailable"),
        (SEARCH | {"basis": 2}, "unavailable"),
        (SEARCH | {"gap": "run code"}, "unavailable"),
        (None, "unavailable"),
    ],
)
def test_no_followup_without_valid_action(start, choice, action):
    state, begin = start
    state["decision"] = choice
    turn = begin()
    assert turn.plan["decision"]["action"] == action
    if action == "clarify":
        assert "population" in turn.plan["decision"]["question"]
    step(turn)
    assert turn.status == "complete" and state["calls"] == [PUBMED, "decision", "answer"]


@pytest.mark.parametrize("reason", ["cancel", "revoked", "changed", "basis"])
def test_denied_followup_preserves_first_evidence(start, client, settings, reason):
    state, begin = start
    turn = begin()
    if reason == "revoked":
        settings.SEARCH_SERVICES = {
            k: v for k, v in settings.SEARCH_SERVICES.items() if k != TRIALS
        }
    if reason == "changed":
        turn.plan["decision"]["terms"] = ["different", "values"]
        turn.save(update_fields=["plan"])
    if reason == "basis":
        turn.sources[0]["key"] = "PMID 2"
        turn.save(update_fields=["sources"])
    canceled = reason == "cancel"
    assert approve(client, turn, decision="cancel" if canceled else "approve").status_code == (
        200 if canceled else 409
    )
    turn.refresh_from_db()
    assert turn.status == "stopped" and len(turn.sources) == 1
    assert state["calls"] == [PUBMED, "decision"]


def test_scoped_prompt_and_rejected_disabled_tool(start, settings):
    settings.SEARCH_SERVICES = {PUBMED: settings.SEARCH_SERVICES[PUBMED]}
    state, begin = start
    turn = begin()
    assert list(state["prompt"]["tools"]) == ["search_pubmed"]
    assert turn.plan["decision"]["action"] == "unavailable"


def test_failed_first_search_does_not_trigger_inference(start):
    state, begin = start
    state["error"] = PUBMED
    turn = begin()
    assert turn.status == "failed" and state["calls"] == [PUBMED]


def test_planning_timeout_preserves_papers(start):
    state, begin = start
    state["timeout"] = True
    turn = begin()
    step(turn)
    assert turn.status == "complete" and "first search only" in turn.notice
    assert state["calls"] == [PUBMED, "decision", "answer"]


def test_budget_denial_leaves_saved_papers(start, monkeypatch):
    state, begin = start

    async def deny(*args):
        raise BudgetDenied("Limit reached")

    monkeypatch.setattr(worker, "reserve_call", deny)
    turn = begin()
    assert turn.status == "failed" and turn.notice == "Limit reached"
    assert len(turn.sources) == 1 and state["calls"] == [PUBMED, "decision"]
    assert not LabUsage.objects.filter(run_id=turn.pk).exists()


def test_adaptive_mode_is_explicit_and_exclusive(client):
    for patch in ({"mode": "chat"}, {"mode": "investigation", "traceTrial": True}):
        assert post(client, "chat", question="Example", adaptive=True, **patch).status_code == 400
