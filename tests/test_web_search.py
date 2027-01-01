import json
from types import SimpleNamespace

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured

from solvio import agent, evidence, review, worker
from solvio.models import Turn
from solvio.search_policy import load_search, public_tools, search_access, signature
from solvio.sources import WEB
from solvio.web_search import DUCK, SERPER, destination, listings

SERPER_ENV = {"SOLVIO_WEB_SEARCH_PROVIDER": "serper", "SERPER_API_KEY": "private"}
DDG_PAGE = """
<div class="result web-result result--ad"><a class="result__a" href="https://ad.example.org/">Ad</a>
<a class="result__snippet">Sponsored</a></div>
<div class="result web-result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fgrants.nih.gov%2Fupdates&amp;rut=aaa">News &amp; events</a>
<a class="result__snippet">Research funding <b>news</b> and events</a></div>
<div class="result web-result"><a class="result__a" href="https://grants.nih.gov/updates#news">Another</a>
<a class="result__snippet">Same URL</a></div>
"""


def test_provider_binding_and_review(settings):
    assert load_search({})[WEB] == DUCK
    assert WEB not in load_search({"SOLVIO_WEB_SEARCH_PROVIDER": "off"})
    assert WEB not in load_search({"SOLVIO_SEARCH_SERVICES": "europe_pmc,serper"})
    assert WEB not in load_search({**SERPER_ENV, "SOLVIO_SEARCH_SERVICES": "duckduckgo"})
    for value in ("serper", "invalid"):
        with pytest.raises(ImproperlyConfigured):
            load_search({"SOLVIO_WEB_SEARCH_PROVIDER": value})
    original = signature()
    for policy in (None, {WEB: DUCK}, {WEB: {"review": DUCK}}):
        lab = SimpleNamespace(search_policy=policy)
        assert WEB in search_access(lab).review
        assert next(t for t in public_tools(lab) if t["name"] == WEB)["reviewRequired"]
    settings.SEARCH_SERVICES = load_search(SERPER_ENV)
    assert signature() != original
    assert not search_access(SimpleNamespace(search_policy={WEB: DUCK})).services
    assert WEB not in search_access().review and "private" not in str(public_tools())


@pytest.mark.parametrize(
    "link",
    [
        "http://example.org/",
        "javascript:alert(1)",
        "https://localhost/path",
        "https://example.org@public.org/",
        "https://127.0.0.1/",
        "https://[::1]/",
        "https://example.org:1234",
        "https://bad.local/",
        "https://example.org/\nlink",
        "https://example.org/" + "x" * 500,
        "//duckduckgo.com/l/?uddg=file%3A%2F%2Fbad",
    ],
)
def test_unusable_result_links(link):
    assert destination(link, DUCK) is None


def test_only_organic_snippets():
    count, rows = listings(DUCK, DDG_PAGE.encode(), 5)
    assert count == 2
    (row,) = rows
    assert row["url"] == "https://grants.nih.gov/updates"
    assert row["title"] == "News & events" and row["excerpt"] == "Research funding news and events"
    assert "publicationYear" not in row
    organic = [
        {
            "title": "Data update",
            "link": "https://example.org/" + str(i),
            "snippet": "Recent release",
            "date": "yesterday",
        }
        for i in range(9)
    ]
    count, rows = listings(SERPER, {"organic": organic, "ads": [organic[0]]}, 5)
    assert count == 9 and len(rows) == 5 and "yesterday" not in str(rows)


@pytest.mark.parametrize("status", [200, 202, 302, 429])
async def test_provider_failure_never_switches_or_follows(status):
    def unavailable(req):
        assert req.url.host == "html.duckduckgo.com"
        return httpx.Response(status, text="Challenge", headers={"Location": "https://example.org"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(unavailable), follow_redirects=True
    ) as client:
        trace, rows = await evidence.search(client, WEB, ["NIH", "grants", "announcements"])
    assert not rows and trace["count"] is None and trace["requests"] == 1
    assert trace["failure"] == {302: "unavailable", 429: "rate_limited"}.get(
        status, "invalid_response"
    )
    assert not evidence.can_relax(WEB, ["NIH", "grants", "announcements"])


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("decision", ["approve", "cancel", "change", "direct"])
def test_web_optional_review(client, settings, monkeypatch, decision):
    client.force_login(User.objects.create_user("researcher"))
    calls = []

    async def plan(*args, **kwargs):
        return ["NIH", "grant", "updates"], None, []

    async def respond(self, request):
        calls.append(request.url.host)
        assert request.url.params["q"] == "NIH grant updates"
        return httpx.Response(200, text=DDG_PAGE)

    async def answer(*args, **kwargs):
        yield "A research funding listing [1]."

    monkeypatch.setattr(evidence, "plan", plan)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr("solvio.agent.generate", answer)

    def post(path, **data):
        return client.post("/api/" + path, data, content_type="application/json")

    def run():
        async_to_sync(worker.execute)(async_to_sync(worker.claim)())

    assert post("chat", mode="chat", question="Updates?", tools=[WEB]).status_code == 400
    job = post(
        "chat",
        mode="research",
        question="Private request",
        tools=[WEB],
        reviewSearch=decision != "direct",
    ).json()
    run()
    turn = Turn.objects.get(pk=job["id"])
    if decision == "direct":
        assert calls == ["html.duckduckgo.com"] and turn.status == "complete"
        assert "snippets" in turn.notice
        return
    assert not calls and turn.status == "awaiting"
    (query,) = turn.plan["queries"]
    assert query["query"] == "NIH grant updates" and "retry" not in query
    if decision == "change":
        settings.SEARCH_SERVICES = load_search(SERPER_ENV)
    response = post(
        f"runs/{turn.pk}/decision", decision="cancel" if decision == "cancel" else "approve"
    )
    if decision == "change":
        assert response.status_code == 409
    else:
        assert response.status_code == 200
    if decision != "approve":
        assert async_to_sync(worker.claim)() is None and not calls
        return
    run()
    turn.refresh_from_db()
    assert calls == ["html.duckduckgo.com"] and turn.status == "complete"
    (source,) = turn.sources
    assert source["service"] == DUCK and turn.searches[0]["citations"] == [1]
    assert "Retrieved " in source["detail"] and "snippets" in turn.notice
    assert "private" not in str(turn.searches).lower()


async def test_web_snippets_cannot_verify_a_claim():
    quote = "Funding notice posted last week"
    sources = [{"kind": WEB, "excerpt": quote}]
    turn = SimpleNamespace(answer=quote + " [1].", sources=sources)
    pairs = review.cited_claims(turn.answer)
    raw = json.dumps([{"index": 0, "quote": quote, "verdict": "support"}])
    assert review.validate_review(pairs, sources, raw)[0]["verdict"] == "unclear"
    rows, warning = await review.assess(turn, None)
    assert rows[0]["verdict"] == "unclear" and "manual review" in warning


def test_web_off_excludes_prior_snippets_and_assisted_answer():
    previous = SimpleNamespace(
        sources=[{"kind": WEB, "excerpt": "a web snippet"}],
        question="Prior question",
        attachment=None,
        answer="Web-assisted opinion [1].",
    )
    turn = SimpleNamespace(
        tools=[],
        sources=[],
        question="What does [1] say?",
        plan={},
        mode="research",
        attachment=None,
        project_context={},
    )
    assert agent.reuse_records(turn, [previous])
    assert "web snippets" in turn.notice and not turn.sources
    assert "Web-assisted opinion" not in str(agent.dialogue(turn, [previous]))
