import asyncio

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.core.exceptions import ImproperlyConfigured

from solvio import evidence, ncbi, worker
from solvio.models import Turn
from solvio.outbound import AccessChanged, run_access
from solvio.search_policy import load_search, public_tools, signature
from solvio.sources import GENE, GEO, PMC, PUBMED, TOOLS, TRIALS


@pytest.fixture
def direct(settings):
    settings.SEARCH_SERVICES = load_search(
        {"SOLVIO_PUBMED_PROVIDER": "ncbi", "SOLVIO_SEARCH_SERVICES": "ncbi"}
    )
    settings.NCBI_EMAIL = "operator@example.org"


def test_defaults_and_validation(settings):
    assert settings.SEARCH_SERVICES[PUBMED] == ncbi.NCBI
    assert settings.SEARCH_SERVICES[PMC] == "Europe PMC"
    assert [t["name"] for t in public_tools()] == list(TOOLS)
    for env in ({"SOLVIO_PUBMED_PROVIDER": "NCB"}, {"SOLVIO_SEARCH_SERVICES": "ncbi,typo"}):
        with pytest.raises(ImproperlyConfigured):
            load_search(env)
    assert PUBMED not in load_search({"SOLVIO_SEARCH_SERVICES": "europe_pmc"})
    assert PUBMED not in load_search(
        {"SOLVIO_SEARCH_SERVICES": "ncbi", "SOLVIO_PUBMED_PROVIDER": "europe_pmc"}
    )


def article(uid, kind="Journal Article", abstract="An <i>example</i> result.", extra=""):
    return f"""<PubmedArticle><MedlineCitation><PMID>{uid}</PMID>
    <Article><ArticleTitle>Test <i>paper</i> {uid}</ArticleTitle>
    <Journal><JournalIssue><PubDate><MedlineDate>2025 Jan-Feb</MedlineDate>
    </PubDate></JournalIssue></Journal>
    <AuthorList><Author><LastName>Smith</LastName><Initials>A</Initials></Author>
    <Author><CollectiveName>Group</CollectiveName></Author></AuthorList>
    <Abstract><AbstractText Label="RESULTS">{abstract}</AbstractText></Abstract>
    <PublicationTypeList><PublicationType>{kind}</PublicationType></PublicationTypeList>
    </Article><MedlineJournalInfo><MedlineTA>J Example</MedlineTA></MedlineJournalInfo>
    {extra}</MedlineCitation><PubmedData><ArticleIdList>
    <ArticleId IdType="doi">10.0/{uid}</ArticleId></ArticleIdList></PubmedData></PubmedArticle>"""


async def test_direct_ranking_and_filters(direct):
    calls = []

    def respond(req):
        calls.append(req.url.path)
        assert req.url.host == "eutils.ncbi.nlm.nih.gov"
        p = req.url.params
        assert p["tool"] == "solvio" and p["email"] == "operator@example.org"
        assert p["db"] == "pubmed"
        if req.url.path.endswith("/esearch.fcgi"):
            assert p["term"] == "(sample AND terms) AND hasabstract"
            assert p["sort"] == "relevance" and p["retmax"] == "6" and p["retmode"] == "json"
            ids = ["2", "1", "3", "4", "5", "//bad", "6"]
            return httpx.Response(200, json={"esearchresult": {"count": "20", "idlist": ids}})
        assert req.url.path.endswith("/efetch.fcgi")
        assert p["id"] == "2,1,3,4,5" and p["retmode"] == "xml"
        linked = '<CommentsCorrectionsList><CommentsCorrections RefType="RetractionIn"/></CommentsCorrectionsList>'
        rows = article(1) + article(2) + article(3, "Retracted Publication")
        rows += article(4, abstract="") + article(5, extra=linked) + article(6)
        return httpx.Response(200, content=f"<PubmedArticleSet>{rows}</PubmedArticleSet>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, rows = await evidence.search(client, PUBMED, ["sample", "terms"])
    assert len(calls) == 2
    assert trace["count"] == 20 and trace["kept"] == 2 and trace["sort"] == "relevance"
    assert [r["key"] for r in rows] == ["PMID 2", "PMID 1"]
    assert trace["service"] == rows[0]["service"] == "NCBI"
    assert rows[0]["url"] == "https://pubmed.ncbi.nlm.nih.gov/2/"
    assert rows[0]["excerpt"] == "RESULTS: An example result."
    assert rows[0]["publicationYear"] == 2025
    assert rows[0]["detail"] == "J Example · 2025"
    assert rows[0]["authors"] == "Smith A, Group"
    assert rows[0]["title"] == "Test paper 2"
    assert rows[0]["doi"] == "10.0/2"
    assert "operator" not in str((trace, rows))


@pytest.mark.parametrize(
    "response,error",
    [
        (httpx.Response(200, json={"esearchresult": {"count": "0", "idlist": []}}), None),
        (
            httpx.Response(200, json={"esearchresult": {"count": "2", "idlist": ["not an id"]}}),
            "No usable response",
        ),
        (
            httpx.Response(200, json={"esearchresult": {"count": "1", "idlist": "123"}}),
            "No usable response",
        ),
        (httpx.Response(429), "Rate limited"),
        (httpx.Response(503, headers={"Retry-After": "60"}), "Service unavailable"),
        (
            httpx.Response(302, headers={"Location": "https://www.ebi.ac.uk/"}),
            "Service unavailable",
        ),
    ],
)
async def test_no_fallback_or_unnecessary_fetch(settings, response, error):
    settings.SEARCH_SERVICES = load_search({"SOLVIO_PUBMED_PROVIDER": "ncbi"})
    calls = []

    def respond(req):
        calls.append(req.url.host)
        return response

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, rows = await evidence.search(client, PUBMED, ["sample"])
    assert calls == ["eutils.ncbi.nlm.nih.gov"] and not rows
    assert trace.get("error") == error
    assert trace["count"] == (None if error else 0)


@pytest.mark.parametrize(
    "raw",
    [
        b"<PubmedArticleSet>",
        b"<ERROR>unavailable</ERROR>",
        b'<!DOCTYPE x [<!ENTITY e "text">]><PubmedArticleSet>&e;</PubmedArticleSet>',
    ],
)
def test_unusable_xml(raw):
    with pytest.raises(ValueError):
        ncbi.articles(raw, ["23"])


async def test_deep_research_excludes_disabled_services(direct, monkeypatch):
    async def terms(*args):
        return ["sample"], True, []

    monkeypatch.setattr(evidence, "plan", terms)
    plan = await evidence.prepare("deep", "example", [], [], None)
    assert plan["sources"] == [PUBMED]
    assert {t["name"] for t in public_tools()} == {PUBMED, GENE, GEO}
    assert next(t["description"] for t in public_tools() if t["name"] == PUBMED).endswith(
        "via NCBI"
    )


async def test_no_egress_for_disabled_services(settings):
    settings.SEARCH_SERVICES = load_search({"SOLVIO_SEARCH_SERVICES": ""})

    def unexpected(req):
        pytest.fail(f"Unexpected request to {req.url.host}")

    async with httpx.AsyncClient(transport=httpx.MockTransport(unexpected)) as client:
        for kind in TOOLS:
            trace, rows = await evidence.search(client, kind, ["sample"])
            assert trace["error"] == "Disabled by administrator" and not rows
            assert not trace.get("requests")


async def test_shared_ncbi_budget(direct, monkeypatch):
    times = []

    def respond(req):
        times.append(ncbi.monotonic())
        return httpx.Response(200, json={"esearchresult": {"count": "0", "idlist": []}})

    monkeypatch.setattr(ncbi, "_next_request", 0.0)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        await asyncio.gather(
            *(evidence.search(client, kind, ["sample"]) for kind in (PUBMED, GENE, GEO, PUBMED))
        )
    assert len(times) == 4
    assert all(b - a >= 0.50 for a, b in zip(times, times[1:], strict=False))


@pytest.mark.django_db(transaction=True)
def test_web_and_worker_recheck_policy(client, direct, settings, monkeypatch):
    def submit(**data):
        return client.post(
            "/api/chat", {"question": "test", **data}, content_type="application/json"
        )

    ws = client.get("/api/workspace").json()
    assert ws["tools"] == public_tools() and ws["searchPolicy"] == signature()
    assert submit(mode="trials").status_code == 400
    for tool in (PMC, TRIALS):
        assert submit(tools=[tool]).status_code == 400
    assert submit(mode="deep", searchPolicy=ws["searchPolicy"]).status_code == 202
    turn = async_to_sync(worker.claim)()
    settings.SEARCH_SERVICES = load_search({})
    assert submit(mode="papers", searchPolicy=ws["searchPolicy"]).status_code == 409
    monkeypatch.setattr(worker, "run", lambda *args: pytest.fail("Stale job started"))
    async_to_sync(worker.execute)(turn)
    turn.refresh_from_db()
    assert turn.status == "failed" and "Search settings changed" in turn.notice
    settings.SEARCH_SERVICES = {}
    assert submit().status_code == 400
    assert submit(mode="chat").status_code == 202
    assert Turn.objects.count() == 2


async def test_default_retries_only_failed_abstract_fetch(settings):
    calls = []

    def respond(req):
        calls.append(req)
        assert req.url.host == "eutils.ncbi.nlm.nih.gov"
        if len(calls) == 1:
            return httpx.Response(200, json={"esearchresult": {"count": "1", "idlist": ["123"]}})
        if len(calls) == 2:
            assert req.extensions["timeout"]["read"] < TOOLS[PUBMED].timeout
            raise httpx.ReadTimeout("private query details")
        return httpx.Response(200, content=f"<PubmedArticleSet>{article(123)}</PubmedArticleSet>")

    plan = {"terms": ["fatigue", "survivorship"], "sources": [PUBMED]}
    (preview,) = evidence.preview_search(plan, settings.SEARCH_SERVICES)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
        trace, rows = await evidence.search(c, PUBMED, plan["terms"])
    assert trace["requests"] == len(calls) == preview["requestLimit"] == 3
    assert calls[1].url == calls[2].url and calls[2].url.params["id"] == "123"
    assert trace["retries"] == preview["transientRetries"] == 1
    assert trace["elapsedMs"] > 0 and "private" not in str(trace)
    assert rows[0]["key"] == "PMID 123" and not evidence.combine([([trace], rows)])[2]


async def test_transient_retry_is_bounded_and_never_switches_provider(europe_pubmed):
    calls = []

    def respond(req):
        calls.append(req.url)
        raise httpx.ReadTimeout("private error")

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
        trace, rows = await evidence.search(c, PUBMED, ["test"])
    assert trace["requests"] == len(calls) == 2
    assert calls[0] == calls[1] and calls[0].host == "www.ebi.ac.uk"
    assert trace["failure"] == "timeout" and "private" not in str(trace)
    assert (
        "PubMed via Europe PMC timed out after one retry" in evidence.combine([([trace], rows)])[2]
    )


async def test_revoking_access_prevents_retry(settings):
    calls = []

    def respond(req):
        calls.append(req.url)
        return httpx.Response(502)

    async def authorized():
        return not calls

    with run_access(settings.SEARCH_SERVICES, frozenset(), authorized, None):
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            with pytest.raises(AccessChanged):
                await evidence.search(c, PUBMED, ["test"])
    assert len(calls) == 1


async def test_retry_budget_shared_between_id_lookup_and_abstract_fetch():
    urls = []

    def respond(req):
        urls.append(req.url)
        if len(urls) == 1:
            return httpx.Response(503)
        if len(urls) == 2:
            return httpx.Response(200, json={"esearchresult": {"count": "1", "idlist": ["123"]}})
        raise httpx.ReadTimeout("already used retry")

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
        trace, rows = await evidence.search(c, PUBMED, ["example"])
    assert trace["requests"] == len(urls) == 3
    assert urls[0] == urls[1] and urls[2].params["id"] == "123"
    assert trace["retries"] == 1 and trace["failure"] == "timeout" and not rows


async def test_timeout_during_backoff_does_not_start_another_request(europe_pubmed, monkeypatch):
    from dataclasses import replace

    calls = []

    def respond(req):
        calls.append(req.url)
        return httpx.Response(504)

    monkeypatch.setitem(TOOLS, PUBMED, replace(TOOLS[PUBMED], timeout=0.05))
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
        trace, rows = await evidence.search(c, PUBMED, ["example"])
    assert trace["requests"] == len(calls) == 1 and "retries" not in trace
    assert trace["failure"] == "timeout" and not rows


async def test_topic_pool_is_separate_from_answer_and_standard_limits(direct, monkeypatch):
    calls = []

    async def propose(*args):
        return ["shift work", "sleep duration"], False, []

    monkeypatch.setattr(evidence, "plan", propose)

    async def respond(self, req):
        params = req.url.params
        calls.append(req.url.path)
        ids = [str(i) for i in range(1, 49)]
        if req.url.path.endswith("esearch.fcgi"):
            assert params["retmax"] == "48"
            return httpx.Response(200, json={"esearchresult": {"count": "186", "idlist": ids}})
        assert params["id"] == ",".join(ids)
        rows = [
            article(i, abstract="Shift work and sleep duration." if i >= 40 else "Work patterns.")
            for i in range(1, 48)
        ]
        rows.append(article(48, "Retracted Publication"))
        return httpx.Response(
            200, content=f"<PubmedArticleSet>{''.join(reversed(rows))}</PubmedArticleSet>"
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    plan = await evidence.prepare(
        "papers", "Find studies of shift work and sleep duration", [], [], None
    )
    (disclosure,) = evidence.preview_search(plan, {PUBMED: ncbi.NCBI})
    assert disclosure["candidateLimit"] == 48 and disclosure["limit"] == 6
    assert disclosure["requestLimit"] == 3
    results = [batch async for _, batch in evidence.collect(plan, {})]
    (trace,), sources, _ = evidence.combine(results)
    assert trace["requests"] == len(calls) == 2
    assert trace["count"] == 186 and trace["kept"] == 6
    assert [row["key"] for row in sources] == [f"PMID {i}" for i in range(40, 46)]
    candidates = trace["topicScreen"]
    assert len(candidates) == 47 and trace["excludedPmids"] == ["48"]
    assert all("excerpt" not in row for row in candidates)
    assert [row["citation"] for row in candidates[:7]] == [1, 2, 3, 4, 5, 6, None]
    assert candidates[-1]["missing"] == ["shift work", "sleep duration"]
    assert candidates[0]["match"] == "sentence"
    assert evidence.topic_screen.coverage(trace)["termOverlap"] == dict.fromkeys(
        range(1, 7), "sentence"
    )


async def test_investigation_looks_past_previously_retained_papers(direct, monkeypatch):
    plan = {
        "steps": [
            {"focus": "First", "terms": ["exercise", "activity"]},
            {"focus": "Comparison", "terms": ["exercise", "sleep"]},
        ],
        "sources": [PUBMED, PUBMED],
        "orchestrated": True,
        "adaptive": True,
        "searchOrder": [1, 2],
        "continuation": {"keys": ["PMID 14"]},
    }
    calls = []

    async def run(self):
        calls.append(self.limit)
        return 28, [
            dict(
                pmid=str(i),
                title=f"Paper {i}",
                abstractText=(
                    "Exercise increased activity and improved sleep."
                    if i != 7
                    else "Unrelated outcome."
                ),
            )
            for i in range(1, 15)
        ]

    monkeypatch.setattr(evidence.PublicSearch, "run", run)
    completed = {}
    async for focus, batch in evidence.collect(plan, completed):
        completed[focus] = batch
    traces, sources, notice = evidence.combine(completed.values())
    assert calls == [48, 48] and not notice
    assert len(sources) == 12
    assert [s["key"] for s in sources[6:]] == [f"PMID {i}" for i in range(8, 14)]
    assert traces[1]["abstractsRanked"] == 14
    assert traces[1]["citations"] == [7, 8, 9, 10, 11, 12]
    assert [r["pmid"] for r in traces[1]["topicScreen"] if r["repeat"]] == [
        "1",
        "2",
        "3",
        "4",
        "5",
        "6",
        "14",
    ]
    assert not [batch async for batch in evidence.collect(plan, completed)]


async def test_topic_screen_europe_uses_single_page(europe_pubmed):
    def respond(req):
        assert req.url.params["pageSize"] == "48"
        rows = [
            dict(pmid=str(i), title=f"Study {i}", abstractText="Context only.") for i in range(1, 9)
        ] + [
            dict(
                pmid="9", title="Atrial fibrillation and stroke risk", abstractText="Outcome data."
            )
        ]
        return httpx.Response(200, json={"hitCount": 9, "resultList": {"result": rows}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, rows = await evidence.search(
            client, PUBMED, ["atrial fibrillation", "stroke"], screen=True
        )
    assert trace["requests"] == 1 and trace["kept"] == 6
    assert len(trace["topicScreen"]) == 9 and rows[0]["key"] == "PMID 9"


async def test_followup_screen_skips_previous_assessments_and_alerts(direct, monkeypatch):
    plan = {
        "steps": [
            {"focus": "First", "terms": ["exercise", "activity"]},
            {"focus": "Comparison", "terms": ["exercise", "sleep"]},
        ],
        "sources": [PUBMED, PUBMED],
        "orchestrated": True,
        "adaptive": True,
        "searchOrder": [1, 2],
        "checkpoint": "approved",
    }

    async def run(self):
        return 100, [
            dict(pmid=str(i), title=f"Study {i}", abstractText=f"Exercise and sleep in cohort {i}.")
            for i in range(1, 49)
        ]

    monkeypatch.setattr(evidence.PublicSearch, "run", run)
    previous = {
        "excludedPmids": ["1"],
        "topicScreen": [
            dict(pmid="2", flagged=True),
            dict(pmid="3", flagged=False, screen={"fit": "context"}),
        ],
    }
    done = {"First": ([previous], [{"key": "PMID 4"}])}
    [(name, ([trace], records))] = [item async for item in evidence.collect(plan, done)]
    assert name == "Comparison" and len(records) == 6
    assert [r["key"] for r in trace["_pool"]] == [f"PMID {i}" for i in range(5, 29)]
