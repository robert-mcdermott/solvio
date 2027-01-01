import json
from datetime import date

import httpx
import pytest
from asgiref.sync import async_to_sync

from solvio import agent, evidence, funding, reporter, worker
from solvio.models import Turn
from solvio.sources import REPORTER

NAME = "Sample Research Center"
ACTIVE = f"What are the active grants that the {NAME} currently has?"
HISTORY = f"Graph all the grants the {NAME} has had for the past five years."
SPEC = {"recipient": NAME, "years": [2024, 2025]}
ROW = {
    "appl_id": 110,
    "core_project_num": "R01XX012345",
    "activity_code": "R01",
    "project_num": "5R01XX012345-02",
    "organization": {"org_name": NAME.upper(), "phone": "private"},
    "subproject_id": None,
    "project_title": "A public title",
    "fiscal_year": 2025,
    "award_amount": 50000,
}


def test_distinct_scopes_and_date_boundaries():
    active = funding.scope(ACTIVE, [], [NAME, "cancer research"])
    assert funding.request(active, 0)["criteria"] == {
        "org_names_exact_match": [NAME],
        "exclude_subprojects": True,
        "include_active_projects": True,
    }
    assert funding.scope("Surely there are more than 5 grants?", [ACTIVE], [NAME]) == active
    for day, end in [(date(2026, 9, 30), 2025), (date(2026, 10, 1), 2026)]:
        spec = funding.scope(HISTORY, [], [NAME], day)
        assert funding.request(spec, 0)["criteria"] == {
            "org_names_exact_match": [NAME],
            "exclude_subprojects": True,
            "fiscal_years": list(range(end - 4, end + 1)),
        }
        assert funding.scope("Graph the last five years", [ACTIVE], [NAME], day) == spec
    assert not funding.scope(ACTIVE, [], ["Invented University"])
    assert not funding.scope(
        f"Which active grants at {NAME} study melanoma?", [], [NAME, "melanoma"]
    )
    assert not funding.scope("Compare studies of vaccines at Sample Research Center", [], [NAME])
    assert not funding.scope(HISTORY.replace("five", "ten"), [], [NAME])
    assert not funding.scope(HISTORY.replace("five", "five calendar"), [], [NAME])


def test_ignore_no_scope_or_inactive_response():
    with pytest.raises(funding.Incomplete):
        funding.summarize({"recipient": NAME, "years": []}, [{**ROW, "is_active": False}])


def test_fiscal_totals_and_missingness():
    result = funding.summarize(
        SPEC,
        [
            ROW,
            {**ROW, "appl_id": 111, "project_num": "3R01XX012345-02S1", "award_amount": 4500},
            {**ROW, "appl_id": 112, "activity_code": "N01"},
            {**ROW, "appl_id": 113, "activity_code": "OT2"},
            {**ROW, "appl_id": 114, "fiscal_year": 2024, "award_amount": None},
        ],
    )
    assert result["projects"] == 1 and result["excluded"] == 2
    assert result["years"] == [
        {"year": 2024, "applications": 1, "projects": 1, "missing": 1, "amount": None},
        {"year": 2025, "applications": 2, "projects": 1, "missing": 0, "amount": 54500},
    ]
    assert "private" not in json.dumps(result)
    empty, zero = funding.summarize(SPEC, [{**ROW, "award_amount": 0}])["years"]
    assert empty["amount"] is None and zero["amount"] == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"organization": {"org_name": "External Partner"}},
        {"subproject_id": "001"},
        {"fiscal_year": 2023},
        {"appl_id": True},
        {"core_project_num": None},
        {"award_amount": "10"},
    ],
)
def test_reject_invalid_records(bad):
    with pytest.raises(ValueError):
        funding.summarize(SPEC, [{**ROW, **bad}])


@pytest.mark.parametrize(
    "problem", ["duplicate", "total", "offset", "short", "oversized", "outage"]
)
async def test_no_partial_portfolios(monkeypatch, problem):
    monkeypatch.setattr(funding, "PAGE_SIZE", 1)

    async def fast():
        pass

    monkeypatch.setattr(reporter, "pace", fast)

    def respond(request):
        offset = json.loads(request.content)["offset"]
        if not offset:
            return httpx.Response(
                200,
                json={
                    "meta": {"total": 5000 if problem == "oversized" else 2, "offset": 0},
                    "results": [ROW],
                },
            )
        if problem == "outage":
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={
                "meta": {
                    "total": 3 if problem == "total" else 2,
                    "offset": 0 if problem == "offset" else 1,
                },
                "results": []
                if problem == "short"
                else [{**ROW, "appl_id": 110 if problem == "duplicate" else 111}],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, records = await evidence.search(client, REPORTER, [NAME], portfolio=SPEC)
        assert not records and trace["failure"] and "portfolio" not in trace
        assert trace["requests"] == (1 if problem == "oversized" else 2)


@pytest.mark.django_db(transaction=True)
def test_reviewed_recipient_chat_with_pagination(client, monkeypatch):
    calls = []

    async def plan(*args):
        return [NAME, "cancer research"], None, []

    async def fast():
        pass

    async def respond(self, request):
        data = json.loads(request.content)
        assert request.url.host == "api.reporter.nih.gov"
        assert data["criteria"] == {
            "org_names_exact_match": [NAME],
            "include_active_projects": True,
            "exclude_subprojects": True,
        }
        offset = data["offset"]
        calls.append(offset)
        return httpx.Response(
            200,
            json={
                "meta": {"total": 7, "offset": offset},
                "results": [{**ROW, "appl_id": i + 100} for i in range(offset, min(7, offset + 5))],
            },
        )

    monkeypatch.setattr(funding, "PAGE_SIZE", 5)
    monkeypatch.setattr(evidence, "plan", plan)
    monkeypatch.setattr(reporter, "pace", fast)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr("solvio.agent.generate", lambda *a, **kw: pytest.fail("No model totals"))

    def run():
        async_to_sync(worker.execute)(async_to_sync(worker.claim)())

    job = client.post(
        "/api/chat",
        {"question": ACTIVE, "tools": [REPORTER], "reviewSearch": True},
        content_type="application/json",
    )
    run()
    turn = Turn.objects.get(pk=job.json()["id"])
    assert turn.status == "awaiting" and not calls
    (query,) = turn.plan["queries"]
    assert query["requestLimit"] == funding.MAX_PAGES and "active projects" in query["query"]
    assert (
        client.post(
            f"/api/runs/{turn.pk}/decision",
            {"decision": "approve"},
            content_type="application/json",
        ).status_code
        == 200
    )
    run()
    turn.refresh_from_db()
    assert turn.status == "complete" and calls == [0, 5]
    assert "7 award records" in turn.answer and not turn.sources
    (trace,) = client.get(f"/api/runs/{turn.pk}/evidence").json()["searches"]
    assert (
        trace["portfolio"]["projects"] == 1
        and trace["kept"] == len(trace["portfolio"]["rows"]) == 7
    )


@pytest.mark.parametrize("source", ["PubMed", "ClinicalTrials.gov", REPORTER])
def test_synthesis_knows_search_coverage(source):
    trace = {"kind": source, "count": 680, "kept": 5, "query": "example", "arbitrary": "unused"}
    turn = Turn(question="How many?", mode="research", searches=[trace])
    payload = json.loads(agent.dialogue(turn, [])[-1]["content"])
    assert payload["queryCoverage"] == [
        {"source": source, "query": "example", "matches": 680, "retained": 5}
    ]


def test_direct_recipients_and_period_followups():
    active = {"recipient": NAME, "years": []}
    assert funding.direct_recipient(ACTIVE) == active
    assert funding.direct_recipient(f"Which active NIH grants does {NAME} have?") == active
    history = funding.direct_recipient(HISTORY)
    assert history["recipient"] == NAME and len(history["years"]) == 5
    assert funding.followup("Graph those for the past five years.", active) == history
    assert (
        funding.followup("Plot those for the past two fiscal years", history)["years"]
        == history["years"][-2:]
    )
    for q in (
        f"Which active grants at {NAME} study melanoma?",
        f"Which active grants at {NAME} and Another Institute?",
        f"Graph grants at {NAME} over the past six years",
        f"How many active grants are there at {NAME} for cancer?",
        "Graph those for the past five years excluding supplements",
    ):
        assert funding.direct_recipient(q) is None
        assert funding.followup(q, active) is None


@pytest.mark.django_db(transaction=True)
def test_optional_review_for_portfolio_and_followup(client, monkeypatch):
    from solvio.search_policy import signature

    calls = []

    async def respond(self, request):
        calls.append(json.loads(request.content)["criteria"])
        return httpx.Response(200, json={"meta": {"offset": 0, "total": 1}, "results": [ROW]})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr(evidence, "plan", lambda *args: pytest.fail("No model needed"))
    data = {
        "tools": [REPORTER],
        "inventoryFrom": "chat",
        "reviewSearch": True,
        "question": ACTIVE,
        "searchPolicy": signature(),
    }
    for override in (
        {"tools": []},
        {"searchPolicy": None},
        {"tools": [REPORTER, "PubMed"]},
    ):
        r = client.post("/api/chat", data | override, content_type="application/json")
        assert r.status_code == 400

    def run():
        async_to_sync(worker.execute)(async_to_sync(worker.claim)())

    def ask():
        response = client.post("/api/chat", data, content_type="application/json")
        assert response.status_code == 202
        run()
        turn = Turn.objects.get(pk=response.json()["id"])
        assert turn.status == "awaiting" and turn.plan["inventoryFrom"] == "chat"
        assert turn.plan["portfolio"]["recipient"] == NAME
        return turn

    first = ask()
    assert not calls
    assert (
        client.post(
            f"/api/runs/{first.pk}/decision",
            {"decision": "approve"},
            content_type="application/json",
        ).status_code
        == 200
    )
    run()
    first.refresh_from_db()
    assert first.status == "complete" and len(calls) == 1
    data.update(thread=str(first.thread_id), question="Graph those for the past five years.")
    second = ask()
    assert len(second.plan["portfolio"]["years"]) == 5 and len(calls) == 1
    assert (
        client.post(
            f"/api/runs/{second.pk}/decision",
            {"decision": "cancel"},
            content_type="application/json",
        ).status_code
        == 200
    )
    assert len(calls) == 1


@pytest.mark.django_db(transaction=True)
def test_unresolved_suggestion_never_uses_sample(client, monkeypatch):
    from solvio.search_policy import signature

    async def unsupported(*args):
        return ["melanoma"], None, []

    monkeypatch.setattr(evidence, "plan", unsupported)
    response = client.post(
        "/api/chat",
        {
            "tools": [REPORTER],
            "question": ACTIVE,
            "inventoryFrom": "research",
            "reviewSearch": True,
            "searchPolicy": signature(),
        },
        content_type="application/json",
    )
    # Force extraction to fail as well as the model proposal.
    monkeypatch.setattr(funding, "direct_recipient", lambda _: None)
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    turn = Turn.objects.get(pk=response.json()["id"])
    assert turn.status == "failed" and not turn.searches
    assert "No public search" in turn.notice
    assert "full name" in turn.answer


@pytest.mark.django_db(transaction=True)
def test_grant_count_from_short_name_runs_on_send(client, monkeypatch):
    from solvio.search_policy import signature

    calls = []

    async def respond(self, request):
        calls.append(json.loads(request.content)["criteria"])
        return httpx.Response(200, json={"meta": {"offset": 0, "total": 1}, "results": [ROW]})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr(evidence, "plan", lambda *args: pytest.fail("No model needed"))
    response = client.post(
        "/api/chat",
        {
            "tools": [REPORTER],
            "inventoryFrom": "research",
            "reviewSearch": False,
            "question": "who many research grants does the Sample Research have?",
            "searchPolicy": signature(),
        },
        content_type="application/json",
    )
    assert response.status_code == 202
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    turn = Turn.objects.get(pk=response.json()["id"])
    assert calls == [
        {
            "org_names": ["Sample Research"],
            "exclude_subprojects": True,
            "include_active_projects": True,
        }
    ]
    assert turn.status == "complete" and NAME.upper() in turn.answer
    assert "1 distinct core project" in turn.answer
    response = client.post(
        "/api/chat",
        {
            "thread": str(turn.thread_id),
            "tools": [REPORTER],
            "inventoryFrom": "research",
            "searchPolicy": signature(),
            "reviewSearch": True,
            "question": "Graph those for the past five years.",
        },
        content_type="application/json",
    )
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    followup = Turn.objects.get(pk=response.json()["id"])
    assert followup.status == "awaiting" and len(calls) == 1
    assert followup.plan["portfolio"]["recipient"] == NAME.upper()
    assert not followup.plan["portfolio"].get("resolve")


def test_grant_nickname_never_combines_recipients():
    spec = funding.direct_recipient("How many grants does Sample Research have?")
    assert funding.direct_recipient(f"How many research grants does {NAME} have?") == {
        "recipient": NAME,
        "years": [],
    }
    other = ROW | {"appl_id": 111, "organization": {"org_name": "Sample Research Institute"}}
    with pytest.raises(funding.Incomplete, match="Several recipients"):
        funding.summarize(spec, [ROW, other])
