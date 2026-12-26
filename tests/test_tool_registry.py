import asyncio
import json
from dataclasses import replace
from io import StringIO
from types import SimpleNamespace

import httpx
import pytest
from django.core.management import CommandError, call_command

from solvio import evidence, tool_health
from solvio.outbound import AccessChanged
from solvio.search_http import EUROPE, PublicSearch
from solvio.search_policy import load_search, public_tools, search_access, signature
from solvio.sources import PUBMED, TOOLS
from solvio.tool_registry import SearchArguments, contracts, validate_result


def inspect(*args):
    out = StringIO()
    call_command("inspect_tools", *args, stdout=out)
    return json.loads(out.getvalue())


def test_offline_contracts_match_access_and_strict_schemas(
    settings, tmp_path, monkeypatch, europe_pubmed
):
    settings.LOCAL = tmp_path
    settings.NCBI_EMAIL = "operator@example.org"
    monkeypatch.setenv("OPENALEX_API_KEY", "hidden_token")
    monkeypatch.setattr(
        httpx.AsyncClient, "send", lambda *a, **kw: pytest.fail("unexpected network")
    )
    tools = inspect("--schemas")
    assert len(tools) == len({t["toolId"] for t in tools}) == len(TOOLS) + 14
    for t in tools:
        assert t["toolVersion"] > 0 and t["timeoutSeconds"] and t["requestLimit"]
        assert t["terms"] and t["transfer"] and t["failures"]
        assert not t["inputSchema"]["additionalProperties"]
        assert not t["outputSchema"]["additionalProperties"]
    assert "operator@" not in str(tools) and "hidden_token" not in str(tools)
    assert not list(tmp_path.iterdir())
    lab = SimpleNamespace(search_policy={PUBMED: {"review": EUROPE}})
    scoped = list(contracts(*search_access(lab)))
    assert {t["toolId"] for t in scoped} == {
        "search_pubmed",
        "plan_chat",
        "plan_schema",
        "plan_objective",
        "plan_computation",
        "plan_refinement",
        "plan_anndata",
        "plan_fit",
        "plan_browser",
        "plan_workflow",
        "plan_measurement",
        "plan_next_check",
        "plan_python",
        "plan_dataset",
        "suggest_skill",
    }
    assert all(t["access"] == "review" for t in scoped)
    assert public_tools(lab)[0]["toolId"] == "search_pubmed"
    settings.SEARCH_SERVICES = {}
    assert {t["toolId"] for t in inspect()} == {
        "plan_chat",
        "plan_objective",
        "plan_schema",
        "plan_computation",
        "plan_refinement",
        "plan_anndata",
        "plan_fit",
        "plan_browser",
        "plan_workflow",
        "plan_measurement",
        "plan_next_check",
        "plan_python",
        "plan_dataset",
        "suggest_skill",
    }
    for name in ("plan_python", "search_pubmed", "unknown"):
        with pytest.raises(CommandError):
            inspect("--live", name)


def test_operator_check_is_fixed_minimal_dated_and_route_bound(
    settings, tmp_path, monkeypatch, europe_pubmed
):
    settings.LOCAL = tmp_path
    calls = []

    async def respond(self, request):
        calls.append(request)
        assert request.url.host == "www.ebi.ac.uk"
        assert request.url.params["query"] == "(example) AND SRC:MED AND HAS_ABSTRACT:Y"
        if len(calls) > 1:
            return httpx.Response(429, text="private error")
        return httpx.Response(200, json={"hitCount": 0})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    original = signature()
    (checked,) = inspect("--live", "search_pubmed")
    health = checked["health"]
    assert health["status"] == "ok" and health["checkedAt"] == health["lastSuccess"]
    assert health["elapsedMs"] >= 0
    with pytest.raises(CommandError):
        inspect("--live", "search_pubmed")
    snapshot = public_tools()[0]["health"]
    assert snapshot["status"] == "rate_limited"
    assert snapshot["lastSuccess"] == health["checkedAt"]
    assert signature() == original and inspect()[0]["health"] == snapshot and len(calls) == 2
    (path,) = tmp_path.iterdir()
    assert json.loads(path.read_text()) == snapshot and "private" not in path.read_text()
    settings.SEARCH_SERVICES = load_search({"SOLVIO_PUBMED_PROVIDER": "ncbi"})
    assert public_tools()[0]["health"] is None
    settings.SEARCH_SERVICES = load_search({"SOLVIO_PUBMED_PROVIDER": "europe_pmc"})
    path.write_text('{"status":"ok","secret":"hidden"}')
    assert tool_health.latest(PUBMED, EUROPE) is None
    monkeypatch.setitem(TOOLS, PUBMED, replace(TOOLS[PUBMED], version=TOOLS[PUBMED].version + 1))
    assert signature() != original and tool_health.path_for(PUBMED, EUROPE) != path


async def test_tool_rejects_invalid_input_and_does_not_swallow_revocation(monkeypatch):
    with pytest.raises(ValueError):
        SearchArguments.model_validate({"terms": ["test"], "endpoint": "example"})

    async def revoked(self):
        raise AccessChanged

    monkeypatch.setattr(PublicSearch, "run", revoked)
    for terms in ([], [" "], ["x" * 56], ["query"] * 5, ["a/b"], [12]):
        trace, records = await evidence.search(None, PUBMED, terms)
        assert trace["failure"] == "invalid_input" and not records and not trace["requests"]
    with pytest.raises(AccessChanged):
        await evidence.search(None, PUBMED, ["example"])


async def test_deadline_and_cancellation(monkeypatch):
    started = asyncio.Event()

    async def stalled(self):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(PublicSearch, "run", stalled)
    task = asyncio.create_task(evidence.search(None, PUBMED, ["sample"]))
    await asyncio.wait_for(started.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    monkeypatch.setitem(TOOLS, PUBMED, replace(TOOLS[PUBMED], timeout=0))
    trace, records = await evidence.search(None, PUBMED, ["sample"])
    assert trace["failure"] == "timeout" and not records


def test_tool_output_requires_attribution_and_enforces_record_limits():
    row = evidence.publication({"pmid": "1", "title": "Example", "abstractText": "Sample"}) | {
        "service": EUROPE
    }
    assert validate_result(PUBMED, EUROPE, 1, [row]).records[0].key == "PMID 1"
    for patch in (
        {"kind": "wrong"},
        {"service": "wrong"},
        {"extra": True},
        {"url": "file:///example"},
        {"excerpt": "a" * 3502},
    ):
        with pytest.raises(ValueError):
            validate_result(PUBMED, EUROPE, 1, [row | patch])
    for count, records in ((0, [row]), (-1, []), (7, [row] * 7)):
        with pytest.raises(ValueError):
            validate_result(PUBMED, EUROPE, count, records)
