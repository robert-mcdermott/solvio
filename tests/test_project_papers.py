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
                <Abstract><AbstractText>A fictional study. {state.get("registration", "")}</AbstractText></Abstract>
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


@pytest.mark.parametrize(
    "action", ["complete", "wrong", "tamper", "extra", "recovered", "cancel", "unavailable"]
)
def test_portfolio_to_paper_to_registration(client, project, monkeypatch, action):
    from solvio import review
    from solvio.sources import TRIALS

    parent = Turn.objects.get()
    parent.sources = []
    parent.plan = {"portfolio": {"recipient": "Example University", "years": []}}
    parent.searches = [
        {
            "kind": REPORTER,
            "service": REPORTER,
            "kept": 1,
            "portfolio": {"recipient": "Example University", "rows": [{"id": 123, "core": CORE}]},
        }
    ]
    parent.save()
    project["registration"] = "Registered as NCT01234567."
    pub = begin(client, project)
    for _ in range(2):
        assert decide(client, pub).status_code == 200
        step(pub)
    assert pub.status == "complete" and pub.sources[0]["key"] == "PMID 123"
    assert project["calls"] == ["api.reporter.nih.gov", "eutils.ncbi.nlm.nih.gov", "model"]
    calls = []

    async def registry(self, req):
        assert req.url.host == "clinicaltrials.gov"
        assert req.url.params["query.term"] == "NCT01234567"
        calls.append("registry")
        if action == "unavailable":
            return httpx.Response(503)
        ids = ["NCT09999999"]
        if action != "wrong":
            ids.append("NCT01234567")
        return httpx.Response(
            200,
            json={
                "totalCount": len(ids),
                "studies": [
                    {
                        "protocolSection": {
                            "identificationModule": {"nctId": uid, "briefTitle": "Trial"},
                            "descriptionModule": {"briefSummary": "Sample registration."},
                            "outcomesModule": {
                                "primaryOutcomes": [
                                    {"measure": "Quality of life", "timeFrame": "Week 4"}
                                ]
                            },
                        }
                    }
                    for uid in ids
                ],
            },
        )

    async def compare(system, messages, **kw):
        calls.append("answer")
        assert len(messages) == 1
        payload = json.loads(messages[0]["content"])
        assert [r["key"] for r in payload["records"]] == ["PMID 123", "NCT01234567"]
        assert payload["linkedProject"] == CORE and payload["trialTrace"]["registryRecord"] == 2
        yield "The abstract mentions a trial [1]. The registry lists quality of life [2]."

    async def check(*args, **kwargs):
        calls.append("review")
        yield "[]"

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", registry)
    monkeypatch.setattr(agent, "generate", compare)
    monkeypatch.setattr(review, "generate", check)
    source = {"turn": str(pub.pk), "source": 1}
    data = {
        "thread": str(pub.thread_id),
        "mode": "investigation",
        "question": "Check registration",
        "traceTrial": True,
        "paperTrial": source,
        "searchPolicy": pub.plan["policy"],
    }
    for bad in ({"source": 2}, {"id": "NCT00000001"}, {"turn": str(parent.pk)}):
        assert post(client, "chat", data | {"paperTrial": source | bad}).status_code in (400, 409)
    response = post(client, "chat", data)
    assert response.status_code == 202
    turn = Turn.objects.get(pk=response.json()["id"])
    step(turn)
    assert turn.status == "awaiting" and not calls
    assert [q["query"] for q in turn.plan["queries"]] == ["NCT01234567"]
    assert turn.plan["sources"] == [TRIALS]
    if action in ("tamper", "extra"):
        if action == "tamper":
            turn.sources[0]["excerpt"] += " Changed after preview."
        else:
            turn.sources.append(turn.sources[0])
        turn.save(update_fields=["sources"])
        assert decide(client, turn).status_code == 409
    elif action == "cancel":
        assert decide(client, turn, "cancel").status_code == 200
    else:
        assert decide(client, turn).status_code == 200
        step(turn)
        if action == "recovered":
            turn.retrieval[evidence.TRIAL_FOCUS][1][0]["key"] = "NCT09999999"
            turn.save(update_fields=["retrieval"])
            step(turn)
            assert turn.status == "stopped" and calls == ["registry"]
            return
        step(turn)
        if action == "complete":
            step(turn)
            assert calls == ["registry", "answer", "review"]
            assert turn.status == "complete" and turn.searches[0]["citations"] == [2]
            detail = client.get(f"/api/conversations/{turn.thread_id}").json()["turns"][-1]
            assert detail["trialComparison"]["registry"] == 2
        else:
            assert turn.status == ("failed" if action == "unavailable" else "complete")
            assert "No comparison" in turn.answer and calls == ["registry"]
    if action in ("tamper", "extra", "cancel"):
        assert not calls
    pub.refresh_from_db()
    assert pub.status == "complete" and len(pub.sources) == 1
    assert claim() is None


def test_registration_requires_a_retained_paper_in_the_current_scope(client, project):
    from solvio.ncbi import NCBI
    from solvio.search_policy import signature

    parent = Turn.objects.get()
    paper = {
        "kind": PUBMED,
        "service": NCBI,
        "key": "PMID 333",
        "title": "Example",
        "excerpt": "A trial (NCT01234567).",
    }
    parent.mode = "papers"
    parent.tools = []
    parent.sources = [paper]
    parent.searches = [{"kind": PUBMED, "citations": [1]}]
    parent.plan = {"policy": signature()}
    parent.save()
    data = {
        "mode": "investigation",
        "thread": str(parent.thread_id),
        "traceTrial": True,
        "question": "Check the trial",
        "paperTrial": {"turn": str(parent.pk), "source": 1},
        "searchPolicy": signature(),
    }
    other = Conversation.objects.create(owner=parent.thread.owner, title="Other chat")
    assert post(client, "chat", data | {"thread": str(other.pk)}).status_code == 409
    assert post(client, "chat", data | {"searchPolicy": "expired"}).status_code == 409
    for change in (
        {"publicationAlerts": [{"kind": "correction"}]},
        {"excerpt": "NCT01234567 and NCT87654321"},
        {"excerpt": "No trial number."},
        {"service": "Changed route"},
    ):
        parent.sources = [paper | change]
        parent.save()
        assert post(client, "chat", data).status_code == 409
    parent.sources = [paper]
    parent.searches[0]["citations"] = []
    parent.save()
    assert post(client, "chat", data).status_code == 409
    parent.searches[0]["citations"] = [1]
    parent.save()
    result = post(client, "chat", data)
    assert result.status_code == 202
    turn = Turn.objects.get(pk=result.json()["id"])
    step(turn)
    assert turn.status == "awaiting" and "coreProject" not in turn.plan["paperTrial"]
    assert not project["calls"]


@pytest.mark.parametrize("case", ["report", "failed_project", "failed_batch", "cancel"])
def test_linked_inventory_and_report(client, project, monkeypatch, case):
    from solvio.search_policy import signature

    parent = Turn.objects.get()
    other = "R01XX000002"
    parent.sources = []
    parent.plan = {"portfolio": {"recipient": "Example University", "years": []}}
    parent.searches = [
        {
            "kind": REPORTER,
            "service": REPORTER,
            "kept": 3,
            "portfolio": {
                "recipient": "Example University",
                "rows": [
                    {"id": 123, "core": CORE},
                    {"id": 234, "core": other},
                    {"id": 345, "core": CORE},
                ],
            },
        }
    ]
    parent.save()
    calls = []

    async def respond(self, request):
        if request.url.host == "api.reporter.nih.gov":
            body = json.loads(request.content)
            (core,) = body["criteria"]["core_project_nums"]
            calls.append(core)
            assert body["limit"] == 500 and body["offset"] == 0
            if case == "failed_project" and core == other:
                return httpx.Response(503)
            start = 1 if core == CORE else 6
            rows = [{"coreproject": core, "pmid": i} for i in range(start, start + 7)]
            rows.reverse()
            rows.extend([rows[-1], {"coreproject": "R01XX987654", "pmid": 50}])
            return httpx.Response(
                200, json={"meta": {"total": len(rows), "offset": 0}, "results": rows}
            )
        assert request.url.host == "eutils.ncbi.nlm.nih.gov"
        ids = request.url.params["id"].split(",")
        calls.append(ids)
        if case == "failed_batch" and "8" in ids:
            return httpx.Response(429)
        articles = ""
        for uid in ids:
            kind = "Retracted Publication" if uid == "10" else "Article"
            articles += f"""<PubmedArticle><MedlineCitation><PMID>{uid}</PMID><Article>
                <ArticleTitle>Study {uid}</ArticleTitle><Abstract><AbstractText>Trial NCT01234567.</AbstractText></Abstract>
                <PublicationTypeList><PublicationType>{kind}</PublicationType></PublicationTypeList>
                </Article></MedlineCitation></PubmedArticle>"""
        return httpx.Response(200, content=f"<PubmedArticleSet>{articles}</PubmedArticleSet>")

    async def answer(system, messages, **kwargs):
        calls.append("model")
        assert len(messages) == 1 and "Count a shared paper once" in system
        payload = json.loads(messages[0]["content"])
        assert [r["key"] for r in payload["records"]] == [f"PMID {i}" for i in range(1, 10)]
        assert payload["linkedProjects"] == [
            {"coreProject": CORE, "linkedIds": 7, "citations": [1, 2, 3, 4, 5, 6, 7]},
            {"coreProject": other, "linkedIds": 7, "citations": [6, 7, 8, 9]},
        ]
        assert "applicationId" not in messages[0]["content"]
        yield "A shared paper [6]."

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr(agent, "generate", answer)

    def queue(source, **params):
        return post(
            client,
            "chat",
            project["data"]
            | {"searchPolicy": signature(), "projectPapers": {"turn": str(source.pk), **params}},
        )

    for ids in ([123, 123], [123, 345], [123, 222], [True], [], [123] * 6):
        assert queue(parent, applicationIds=ids).status_code in (400, 409)
    response = queue(parent, applicationIds=[123, 234])
    assert response.status_code == 202, response.content
    inventory = Turn.objects.get(pk=response.json()["id"])
    step(inventory)
    assert inventory.status == "awaiting" and not calls
    assert [q["query"] for q in inventory.plan["queries"]] == [CORE, other]
    assert decide(client, inventory).status_code == 200
    step(inventory)
    assert calls == [CORE, other]
    if case == "failed_project":
        assert inventory.status == "failed" and not inventory.answer
        assert queue(inventory, pmids=["1"]).status_code == 409
        return
    assert inventory.status == "complete" and not inventory.sources
    assert (
        "12 distinct" in inventory.answer
        and "2 IDs" in inventory.answer
        and "unmatched" in inventory.answer
    )
    assert [s["kept"] for s in inventory.searches] == [7, 7]
    for ids in (["1", "1"], ["50"], ["2", "999"], [], [str(i) for i in range(1, 12)]):
        assert queue(inventory, pmids=ids).status_code in (400, 409)
    selected = [str(i) for i in range(1, 11)]
    response = queue(inventory, pmids=selected)
    assert response.status_code == 202, response.content
    report = Turn.objects.get(pk=response.json()["id"])
    step(report)
    assert report.status == "awaiting" and calls == [CORE, other]
    assert [q["query"] for q in report.plan["queries"]] == ["1,2,3,4,5", "6,7,8,9,10"]
    assert decide(client, report, review=inventory.plan["reviewId"]).status_code == 409
    if case == "cancel":
        assert decide(client, report, "cancel").status_code == 200
        assert claim() is None and calls == [CORE, other]
        return
    assert decide(client, report).status_code == 200
    step(report)
    assert calls[:4] == [CORE, other, selected[:5], selected[5:]]
    if case == "failed_batch":
        assert report.status == "failed" and not report.sources and "model" not in calls
        return
    assert report.status == "complete" and calls[-1] == "model"
    assert report.searches[1]["citations"] == [6, 7, 8, 9]
    assert report.searches[1]["excludedPmids"] == ["10"]
    origin, _ = evidence.saved_trial(report, 6, signature(), evidence.services())
    assert [p["coreProject"] for p in origin["projects"]] == [CORE, other]


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["pages", "offset", "total", "order", "overlap", "short", "cap"])
async def test_project_publication_pages(monkeypatch, case):
    offsets = []

    async def no_wait():
        pass

    async def respond(self, request):
        body = json.loads(request.content)
        assert body["sort_field"] == "pmid" and body["sort_order"] == "desc"
        start = body["offset"]
        offsets.append(start)
        total = 2001 if case == "cap" else 632
        rows = [
            {"pmid": 3000 - i, "coreproject": CORE} for i in range(start, min(start + 500, total))
        ]
        if start:
            if case == "total":
                total += 1
            if case == "offset":
                start = 0
            if case == "order":
                rows.reverse()
            if case == "overlap":
                rows[0]["pmid"] = 2501
            if case == "short":
                rows.pop()
        return httpx.Response(
            200, json={"meta": {"total": total, "offset": start}, "results": rows}
        )

    monkeypatch.setattr(reporter, "pace", no_wait)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    trace, rows = await evidence.retrieve_link(REPORTER, [CORE], project_inventory=True)
    assert not rows
    if case == "cap":
        assert offsets == [0, 500, 1000, 1500] and trace["checked"] == 2000
        from solvio.project_papers import coverage

        assert "partial" in coverage([trace])
    else:
        assert offsets == [0, 500]
        if case == "pages":
            assert trace["count"] == trace["checked"] == trace["kept"] == 632
            assert trace["linkedPmids"][-1] == "2369"
        else:
            assert trace["failure"] == "invalid_response" and "linkedPmids" not in trace
