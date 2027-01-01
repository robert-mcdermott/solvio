"""The public catalog, review plan and actual requests must agree."""

import json
from dataclasses import replace

import httpx
import pytest
from django.core.exceptions import ImproperlyConfigured

from solvio import evidence, ncbi
from solvio import sources as src
from solvio.outbound import AccessChanged
from solvio.search_http import EUROPE, ROUTES, PublicSearch
from solvio.search_policy import load_search, public_tools, signature
from solvio.study_lists import LISTED
from solvio.web_search import DUCK, SERPER


# Lists that are searched on this server have tests of their own.
@pytest.mark.parametrize(("kind", "service"), [r for r in ROUTES if r[0] not in LISTED])
async def test_catalog_to_wire(kind, service, settings, monkeypatch):
    provider = "ncbi" if service == ncbi.NCBI else "europe_pmc"
    env = {"SOLVIO_PUBMED_PROVIDER": provider}
    if service == SERPER:
        monkeypatch.setenv("SERPER_API_KEY", "private-serper")
        env.update(SOLVIO_WEB_SEARCH_PROVIDER="serper", SERPER_API_KEY="private-serper")
    settings.SEARCH_SERVICES = load_search(env)
    settings.NCBI_EMAIL = "operator@example.org"
    monkeypatch.setenv("OPENALEX_API_KEY", "private-alex")
    monkeypatch.setenv("SEMANTIC_SCHOLAR_API_KEY", "private-scholar")
    terms = ["Sample", "outcomes"]
    (preview,) = evidence.preview_search(
        {"terms": terms, "sources": [kind]}, settings.SEARCH_SERVICES
    )
    tool = next(t for t in public_tools() if t["name"] == kind)
    for field in ("service", "destination", "requestLimit", "limit", "identifiers"):
        assert preview[field] == tool[field]
    assert tool["timeoutSeconds"] == preview["timeoutSeconds"] == src.TOOLS[kind].timeout
    calls = []

    def respond(req):
        calls.append(req)
        assert req.url.scheme == "https" and req.url.host == tool["destination"]
        assert "cookie" not in req.headers and "authorization" not in req.headers
        assert "ambient" not in req.url.params
        assert ("email" in req.url.params) == (service == ncbi.NCBI)
        assert ("api_key" in req.url.params) == (kind == src.ALEX)
        assert ("x-api-key" in req.headers) == (kind == src.SEMANTIC or service == SERPER)
        if service == SERPER:
            assert req.method == "POST" and not req.url.params
            assert req.headers["X-API-KEY"] == "private-serper"
            assert json.loads(req.content) == {"q": preview["query"], "num": 5}
            return httpx.Response(200, json={"organic": []})
        if kind == src.REPORTER:
            assert req.method == "POST" and not req.url.params
            body = json.loads(req.content)
            assert body["criteria"] == {
                "advanced_text_search": {
                    "operator": "and",
                    "search_field": "projecttitle,terms,abstracttext",
                    "search_text": preview["query"],
                }
            }
            assert body["sort_field"] == "award_notice_date" and body["sort_order"] == "desc"
            assert body["limit"] == preview["limit"] == 5 and body["offset"] == 0
            return httpx.Response(200, json={"meta": {"total": 0}, "results": []})
        if kind == src.TARGETS:
            assert req.method == "POST" and not req.url.params
            body = json.loads(req.content)
            assert body["variables"] == {"q": preview["query"]}
            assert "Sample" not in body["query"] and body["query"].startswith("query Find(")
            return httpx.Response(200, json={"data": {"search": {"total": 0, "hits": []}}})
        assert req.method == "GET" and not req.content
        if kind == src.ENSEMBL:
            assert req.url.path.endswith("/" + preview["query"])
            return httpx.Response(404)
        assert preview["query"] in req.url.params.values()
        if service == DUCK:
            return httpx.Response(200, text='<div class="no-results"></div>')
        if service == ncbi.NCBI:
            assert (
                req.url.params["db"]
                == {src.GEO: "gds", src.GENE: "gene", src.PUBMED: "pubmed"}[kind]
            )
            return httpx.Response(200, json={"esearchresult": {"count": "0"}})
        if service == EUROPE:
            return httpx.Response(200, json={"hitCount": 0, "resultList": {"result": []}})
        return httpx.Response(
            200,
            json={
                src.TRIALS: {"totalCount": 0, "studies": []},
                src.ALEX: {"meta": {"count": 0}, "results": []},
                src.SEMANTIC: {"total": 0, "data": []},
                src.CHEMBL: {"page_meta": {"total_count": 0}, "molecules": []},
                src.UNIPROT: {"results": []},
                src.REACTOME: {"results": []},
            }[kind],
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(respond),
        cookies={"session": "secret"},
        params={"ambient": "unapproved"},
        auth=("user", "secret"),
    ) as client:
        trace, rows = await evidence.search(client, kind, terms)
    for field in ("toolId", "toolVersion"):
        assert trace[field] == preview[field] == tool[field]
    assert trace["count"] == 0 and not rows
    assert trace["requests"] == len(calls) == 1
    assert trace["destination"] == preview["destination"] and trace["query"] == preview["query"]
    assert "operator@" not in str((preview, tool, trace)) and "private-" not in str(
        (preview, tool, trace)
    )


def test_missing_or_changed_routes(monkeypatch, europe_pubmed):
    key = (src.PUBMED, EUROPE)
    original = signature()
    monkeypatch.setitem(ROUTES, key, replace(ROUTES[key], url="https://example.org/new"))
    assert signature() != original
    monkeypatch.delitem(ROUTES, key)
    with pytest.raises(ImproperlyConfigured):
        load_search({"SOLVIO_PUBMED_PROVIDER": "europe_pmc"})
    with pytest.raises(AccessChanged):
        PublicSearch(None, *key, "Sample")
    with pytest.raises(AccessChanged):
        PublicSearch(None, src.PUBMED, src.CHEMBL, "Sample")


async def test_followups_bounded_to_eligible_records():
    calls = []

    def respond(req):
        calls.append(req.url.path)
        if len(calls) == 1:
            rows = [{"pmcid": f"PMC{i}", "isOpenAccess": "Y"} for i in range(1, 5)]
            return httpx.Response(200, json={"hitCount": 4, "resultList": {"result": rows}})
        return httpx.Response(200, content=b"<article/>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        lookup = PublicSearch(client, src.PMC, EUROPE, "Sample")
        await lookup.run()
        with pytest.raises(AccessChanged):
            await lookup.run()
    assert len(calls) == lookup.route.disclosure(src.PMC)["requestLimit"] == 3
    assert calls[1].endswith("/PMC1/fullTextXML") and calls[2].endswith("/PMC2/fullTextXML")


async def test_no_redirect_or_extra_request(europe_pubmed):
    calls = []

    def respond(req):
        calls.append(req.url.host)
        return httpx.Response(302, headers={"Location": "https://example.org/"})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(respond), follow_redirects=True
    ) as client:
        trace, _ = await evidence.search(client, src.PUBMED, ["example"])
        assert trace["requests"] == 1 and trace["error"] == "Service unavailable"
        trace, _ = await evidence.search(client, src.ENSEMBL, ["../unapproved"])
        assert trace["requests"] == 0
    assert calls == ["www.ebi.ac.uk"]


async def test_ncbi_only_returns_valid_ids_to_same_database(monkeypatch):
    calls = []

    async def no_delay():
        pass

    monkeypatch.setattr(ncbi, "pace", no_delay)

    def respond(req):
        calls.append(req.url.path)
        assert req.url.params["db"] == "gds"
        if len(calls) == 1:
            return httpx.Response(
                200,
                json={
                    "esearchresult": {
                        "count": "9",
                        "idlist": ["42", "bad&term=extra", *["42"] * 4, "99"],
                    }
                },
            )
        assert "term" not in req.url.params and req.url.params["id"] == "42"
        return httpx.Response(
            200,
            json={"result": {"42": {"accession": "GSE42", "title": "Study", "summary": "Example"}}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, records = await evidence.search(client, src.GEO, ["Sample"])
        assert trace["requests"] == 2 and records[0]["key"] == "GSE42"
        assert calls[-1].endswith("/esummary.fcgi")


async def test_oversized_search_result_stops_before_follow_up():
    calls = []

    def respond(req):
        calls.append(req.url.host)
        return httpx.Response(200, content=b" " * 10_000_000 + b'{"hitCount":0}')

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, rows = await evidence.search(client, src.PMC, ["example"])
    assert trace["error"] == "No usable response" and not rows
    assert calls == ["www.ebi.ac.uk"]
