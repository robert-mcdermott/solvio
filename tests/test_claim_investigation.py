"""A flagged statement starts a distinct, approved research turn in its source chat."""

import json
from uuid import uuid4

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User

from solvio import adaptive, agent, evidence, review, worker
from solvio.catalog import routes
from solvio.models import Conversation, Turn
from solvio.search_policy import signature
from solvio.sources import PUBMED

pytestmark = pytest.mark.django_db(transaction=True)


def post(client, path, data):
    return client.post("/api/" + path, data, content_type="application/json")


def step(turn):
    job = async_to_sync(worker.claim)()
    assert job and job.pk == turn.pk
    async_to_sync(worker.execute)(job)
    turn.refresh_from_db()


@pytest.fixture
def example(client):
    user = User.objects.create_user("investigator")
    client.force_login(user)
    thread = Conversation.objects.create(owner=user, title="Recovery")
    target = routes()["default"]
    text = "Fatigue fell at week 8 [1] [2]."
    other = "Sleep improved [1]."
    prior = Turn.objects.create(
        thread=thread,
        mode="investigation",
        status="complete",
        question="Unrelated private history",
        answer=text + " " + other + " Enrollment increased.",
        route=target.id,
        route_fingerprint=target.fingerprint,
        provider=target.provider,
        model=target.model,
        plan={
            "policy": signature(),
            "adaptive": True,
            "multiStep": True,
            "checkpoint": "approved",
            "synthesisSaved": True,
        },
        sources=[
            {"key": "PMID 1", "kind": PUBMED, "excerpt": "Fatigue fell at week 8. Sleep improved."},
            {"key": "PMID 2", "kind": PUBMED, "excerpt": "Fatigue rose at week 8."},
        ],
        review=[
            dict(claim=text, source=1, verdict="support", quote="Fatigue fell at week 8."),
            dict(claim=text, source=2, verdict="conflict", quote="Fatigue rose at week 8."),
            dict(claim=other, source=1, verdict="support", quote="Sleep improved."),
        ],
    )
    rows = client.get(f"/api/conversations/{thread.pk}").json()["turns"][0]["claimAudit"]["rows"]
    assert [row["status"] for row in rows] == ["mixed", "support", "uncited"]
    assert "selection" not in rows[1]
    payload = {
        "question": "Check fatigue after radiotherapy.",
        "mode": "investigation",
        "thread": str(thread.pk),
        "adaptive": True,
        "multiStep": True,
        "route": target.id,
        "searchPolicy": signature(),
        "claimRef": {
            "turn": str(prior.pk),
            "statement": 1,
            "selection": rows[0]["selection"],
            "latest": str(prior.pk),
            "modelVersion": target.fingerprint,
        },
    }
    return prior, payload, rows


def test_reviewed_claim_research_uses_only_selection_and_fresh_numbering(
    client, example, monkeypatch
):
    prior, payload, _ = example
    calls = []

    async def planner(system, messages, **kwargs):
        content = json.loads(messages[0]["content"])
        assert content["previous"] == []
        assert "Fatigue fell at week 8." in content["latest"]
        assert "radiotherapy" in content["latest"]
        assert "private" not in str(messages) and "Sleep" not in str(messages)
        assert "[1]" not in str(messages)
        calls.append("plan")
        yield '{"terms":["radiotherapy","fatigue"]}'

    async def fetch(kind, terms):
        assert kind == PUBMED and terms == ["radiotherapy", "fatigue"]
        calls.append("read")
        return [{"kind": PUBMED, "count": 2}], [
            dict(
                kind=PUBMED,
                key="PMID 3",
                title="Additional study",
                excerpt="Fatigue rose at week 8.",
            ),
            dict(
                kind=PUBMED,
                key="PMID 1",
                title="Original report",
                excerpt="Fatigue fell at week 8.",
            ),
        ]

    async def decide(system, messages, **kwargs):
        content = json.loads(messages[0]["content"])
        assert "previouslyRetrieved" in system
        assert content["previouslyRetrieved"] == [2]
        assert "PMID 2" not in str(messages)
        calls.append("decide")
        yield '{"action":"finish"}'

    async def answer(system, messages, **kwargs):
        assert len(messages) == 1 and "unverified statement" in system
        content = json.loads(messages[0]["content"])
        assert "Sleep" not in str(messages) and "private" not in str(messages)
        assert content["previouslyRetrieved"] == [2]
        assert [r["key"] for r in content["records"]] == ["PMID 3", "PMID 1"]
        calls.append("answer")
        yield "Fatigue rose at week 8 {{source 1}}."

    async def checker(system, messages, **kwargs):
        assert list(json.loads(messages[0]["content"])["sources"]) == ["1"]
        calls.append("review")
        yield '[{"index":0,"verdict":"support","quote":"Fatigue rose at week 8."}]'

    for module, model in [
        (evidence, planner),
        (adaptive, decide),
        (agent, answer),
        (review, checker),
    ]:
        monkeypatch.setattr(module, "generate", model)
    monkeypatch.setattr(evidence, "retrieve", fetch)

    result = post(client, "chat", payload)
    assert result.status_code == 202
    turn = Turn.objects.get(pk=result.json()["id"])
    assert turn.thread == prior.thread and turn.sources == [] and turn.review == []
    assert turn.plan["claimRef"]["turn"] == str(prior.pk)
    step(turn)
    assert turn.status == "awaiting" and calls == ["plan"]
    assert turn.plan["claimRef"]["statement"] == 1
    assert post(client, "chat", payload).status_code == 409
    path = f"runs/{turn.id}/decision"
    assert post(client, path, dict(decision="approve", reviewId="stale")).status_code == 409
    assert calls == ["plan"]
    assert (
        post(client, path, dict(decision="approve", reviewId=turn.plan["reviewId"])).status_code
        == 200
    )
    for _ in range(3):
        step(turn)
    assert turn.status == "complete"
    assert calls == ["plan", "read", "decide", "answer", "review"]
    assert turn.answer == "Fatigue rose at week 8 [1]."
    assert turn.review[0]["verdict"] == "support"
    assert turn.plan["claimRef"]["priorKeys"] == ["PMID 1", "PMID 2"]
    prior.refresh_from_db()
    assert prior.review[1]["verdict"] == "conflict"


@pytest.mark.parametrize(
    "change",
    [
        "thread",
        "peer",
        "selection",
        "position",
        "policy",
        "model",
        "project",
        "latest",
        "forged",
        "attachment",
        "mode",
    ],
)
def test_reject_invalid_or_stale_references(client, example, change):
    prior, payload, _ = example
    ref = payload["claimRef"]
    if change == "thread":
        other = Conversation.objects.create(owner=prior.thread.owner, title="Other")
        last = Turn.objects.create(thread=other, mode="chat", status="complete", question="New")
        payload["thread"] = str(other.pk)
        ref["latest"] = str(last.pk)
    if change == "peer":
        client.force_login(User.objects.create_user("peer"))
    if change == "selection":
        ref["selection"] = "0" * 64
    if change == "position":
        ref["statement"] = 2
    if change == "policy":
        prior.plan["policy"] = "outdated"
        prior.save()
    if change == "project":
        prior.project_origin = uuid4()
        prior.save()
    if change == "model":
        ref["modelVersion"] = "0" * 64
    if change == "latest":
        ref["latest"] = str(uuid4())
    if change == "forged":
        ref["text"] = "Invented claim"
    if change == "attachment":
        payload["attachment"] = {"name": "unrelated.txt", "text": "Other data"}
    if change == "mode":
        payload["multiStep"] = False
    count = Turn.objects.count()
    result = post(client, "chat", payload)
    assert result.status_code in (400, 404, 409)
    assert Turn.objects.count() == count


@pytest.mark.parametrize(
    "response",
    [
        "{}",
        '{"terms":["a","A"]}',
        '{"terms":["study","one OR two"]}',
        '{"terms":["NCT12345678","study"]}',
    ],
)
def test_no_valid_plan_preserves_link_and_stops_before_search(
    client, example, monkeypatch, response
):
    prior, payload, rows = example
    payload["claimRef"].update(statement=3, selection=rows[2]["selection"])

    async def planner(*args, **kwargs):
        yield response

    monkeypatch.setattr(evidence, "generate", planner)
    turn = Turn.objects.get(pk=post(client, "chat", payload).json()["id"])
    assert "Enrollment increased." in turn.question
    step(turn)
    assert turn.status == "failed" and not turn.searches
    assert turn.plan["claimRef"]["turn"] == str(prior.pk)
    assert "No focused PubMed" in turn.notice
