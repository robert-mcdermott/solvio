"""Project links remain scoped to a saved award and two distinct approvals."""

import json

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User

from solvio import agent, evidence, reporter, worker
from solvio.models import Conversation, Turn
from solvio.search_policy import load_search
from solvio.sources import PUBMED, REPORTER

pytestmark = pytest.mark.django_db(transaction=True)
claim = async_to_sync(worker.claim)
CORE = "R01XX123456"


def post(client, path, data):
    return client.post("/api/" + path, data, content_type="application/json")


def step(turn):
    job = claim()
    assert job and job.pk == turn.pk
    async_to_sync(worker.execute)(job)
    turn.refresh_from_db()


def decide(client, turn, action="approve", review=None):
    return post(
        client,
        f"runs/{turn.pk}/decision",
        {"decision": action, "reviewId": review or turn.plan["reviewId"]},
    )


@pytest.fixture
def project(client, monkeypatch):
    owner = User.objects.create_user("reader")
    client.force_login(owner)
    thread = Conversation.objects.create(owner=owner, title="Example")
    row = reporter.project(
        {
            "appl_id": 123,
            "core_project_num": CORE,
            "project_num": "5R01XX123456-03",
            "project_title": "Sample project",
            "fiscal_year": 2026,
        }
    )
    parent = Turn.objects.create(
        thread=thread,
        mode="research",
        status="complete",
        tools=[REPORTER],
        sources=[{**row, "service": REPORTER}],
        question="Prior question",
        answer="Prior answer",
    )
    state = {
        "calls": [],
        "rows": [
            {"coreproject": CORE, "pmid": 123, "applid": 456},
            {"coreproject": "R01XX111111", "pmid": 456},
            {"coreproject": CORE, "pmid": True},
            {"coreproject": CORE, "pmid": 123},
            {"coreproject": CORE, "pmid": 555},
        ],
    }

    async def no_wait():
        pass

    async def respond(self, req):
        state["calls"].append(req.url.host)
        if req.url.host == "api.reporter.nih.gov":
            assert req.url.path == "/v2/publications/search"
            assert json.loads(req.content) == {
                "criteria": {"core_project_nums": [CORE]},
                "limit": 5,
                "offset": 0,
            }
            return httpx.Response(
                200, json={"meta": {"total": len(state["rows"])}, "results": state["rows"]}
            )
        assert req.url.host == "eutils.ncbi.nlm.nih.gov" and req.url.path.endswith("/efetch.fcgi")
        assert req.url.params["id"] == "123,555" and "term" not in req.url.params
        if state.get("outage"):
            return httpx.Response(429)

        def article(uid, kind):
            return f"""<PubmedArticle><MedlineCitation><PMID>{uid}</PMID><Article><ArticleTitle>Example</ArticleTitle>
                <Abstract><AbstractText>A fictional study.</AbstractText></Abstract>
                <PublicationTypeList><PublicationType>{kind}</PublicationType></PublicationTypeList>
                </Article></MedlineCitation></PubmedArticle>"""

        raw = (
            article(123, "Article")
            + article(555, "Retracted Publication")
            + article(999, "Article")
        )
        return httpx.Response(200, content=f"<PubmedArticleSet>{raw}</PubmedArticleSet>")

    async def answer(system, messages, **kwargs):
        state["calls"].append("model")
        assert len(messages) == 1 and "Prior" not in messages[0]["content"]
        payload = json.loads(messages[0]["content"])
        assert payload["linkedProject"] == CORE and [r["key"] for r in payload["records"]] == [
            "PMID 123"
        ]
        yield "A fictional study [1]."

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(evidence, "plan", lambda *a: pytest.fail("No planner needed"))
    monkeypatch.setattr(reporter, "pace", no_wait)
    state["data"] = {
        "thread": str(thread.pk),
        "tools": [REPORTER, PUBMED],
        "question": "Summarize the papers.",
        "projectPapers": {"turn": str(parent.pk), "applicationId": 123},
    }
    return state


def begin(client, project):
    result = post(client, "chat", project["data"])
    assert result.status_code == 202
    turn = Turn.objects.get(pk=result.json()["id"])
    step(turn)
    assert turn.status == "awaiting" and not project["calls"]
    (q,) = turn.plan["queries"]
    assert (
        q["query"] == CORE and q["destination"] == "api.reporter.nih.gov" and q["requestLimit"] == 1
    )
    return turn


@pytest.mark.parametrize("action", ["approve", "cancel", "changed", "tampered", "outage"])
def test_distinct_approvals_and_exact_ids(client, project, settings, action):
    turn = begin(client, project)
    first = turn.plan["reviewId"]
    assert decide(client, turn).status_code == 200
    step(turn)
    assert turn.status == "awaiting" and turn.plan["reviewId"] != first
    assert project["calls"] == ["api.reporter.nih.gov"]
    assert turn.searches[0]["linkedPmids"] == ["123", "555"]
    q = turn.plan["queries"][-1]
    assert q["query"] == "123,555" and q["destination"] == "eutils.ncbi.nlm.nih.gov"
    assert q["limit"] == 2 and q["requestLimit"] == 2 and "retry" not in q
    assert decide(client, turn, review=first).status_code == 409
    if action == "changed":
        settings.SEARCH_SERVICES = load_search({"SOLVIO_SEARCH_SERVICES": "ncbi"})
    if action == "tampered":
        turn.plan["projectLink"]["pmids"] = ["789"]
        turn.plan["queries"][-1]["query"] = "789"
        turn.save(update_fields=["plan"])
    decision = decide(client, turn, "cancel" if action == "cancel" else "approve")
    if action in ("changed", "tampered", "cancel"):
        assert decision.status_code == (200 if action == "cancel" else 409)
        assert claim() is None and len(project["calls"]) == 1
        turn.refresh_from_db()
        assert turn.status == "stopped" and turn.searches[0]["linkedPmids"] == ["123", "555"]
        return
    assert decision.status_code == 200
    project["outage"] = action == "outage"
    step(turn)
    assert len(turn.searches) == 2
    if project["outage"]:
        assert (
            turn.status == "failed"
            and "Rate limited" in turn.notice
            and "model" not in project["calls"]
        )
        return
    assert turn.status == "complete" and turn.answer == "A fictional study [1]."
    assert project["calls"] == ["api.reporter.nih.gov", "eutils.ncbi.nlm.nih.gov", "model"]
    assert turn.searches[1]["excludedPmids"] == ["555"]
    assert turn.searches[1]["citations"] == [1]


def test_no_links_or_unapproved_destinations(client, project, settings):
    data = project["data"]
    other = Conversation.objects.create(owner=Conversation.objects.get().owner, title="Other")
    assert post(client, "chat", {**data, "thread": str(other.pk)}).status_code == 409
    for replace in ({"applicationId": 456}, {"coreProject": "R01XX777777"}):
        assert post(
            client, "chat", {**data, "projectPapers": {**data["projectPapers"], **replace}}
        ).status_code in (400, 409)
    settings.SEARCH_SERVICES = load_search({"SOLVIO_PUBMED_PROVIDER": "europe_pmc"})
    assert post(client, "chat", data).status_code == 403
    settings.SEARCH_SERVICES = load_search({})
    turn = begin(client, project)
    project["rows"] = [{"coreproject": CORE + "A", "pmid": 123}]
    assert decide(client, turn).status_code == 200
    step(turn)
    assert turn.status == "complete" and not turn.sources and "No exact" in turn.notice
    assert project["calls"] == ["api.reporter.nih.gov"] and claim() is None
