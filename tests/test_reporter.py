import json
from types import SimpleNamespace

import httpx
import pytest
from asgiref.sync import async_to_sync

from solvio import evidence, reporter, worker
from solvio.models import Turn
from solvio.search_policy import load_search, search_access
from solvio.sources import PUBMED, REPORTER
from solvio.tool_registry import validate_result

PROJECT = {
    "appl_id": 12345,
    "project_num": "DEMO-12",
    "project_title": "Cancer <i>survivorship</i> and fatigue",
    "fiscal_year": 2025,
    "award_amount": 42000,
    "organization": {"org_name": "Sample University", "phone": "private"},
    "agency_ic_admin": {"name": "Admin institute"},
    "agency_ic_fundings": [
        {"fy": 2024, "name": "Other year"},
        {"fy": 2025, "name": "Funder A"},
        {"fy": 2025, "name": "Funder B"},
    ],
    "contact_pi_name": "Example Investigator",
    "award_notice_date": "2025-08-03T00:00:00",
    "abstract_text": "We will study follow-up.",
    "project_detail_url": "https://example.org/private",
}


def test_project_metadata_and_provenance():
    row = reporter.project(PROJECT)
    assert row["url"] == "https://reporter.nih.gov/project-details/12345"
    assert row["title"] == "Cancer survivorship and fatigue"
    assert not row["authors"] and "publicationYear" not in row
    assert "private" not in str(row) and "Other year" not in str(row)
    assert "FY 2025" in row["excerpt"] and "$42,000" in row["excerpt"]
    assert row["award"]["noticeDate"] == "2025-08-03"
    assert row["award"]["administrator"] == "Admin institute"
    assert row["award"]["funders"] == ["Funder A", "Funder B"]
    assert row["award"]["contactPi"] == "Example Investigator"
    with pytest.raises(ValueError):
        validate_result(PUBMED, "NCBI", 1, [{**row, "kind": PUBMED, "service": "NCBI"}])


@pytest.mark.parametrize("amount", [None, 0, False, -1, "100", 123.5])
def test_missing_and_invalid_amounts_are_never_zeroed(amount):
    row = reporter.project(
        {
            **PROJECT,
            "award_amount": amount,
            "award_notice_date": "2025-02-30",
            "organization": None,
            "contact_pi_name": None,
            "subproject_id": 12,
        }
    )
    award = row["award"]
    assert award["subproject"] and not award["noticeDate"]
    assert not award["institution"] and not award["contactPi"]
    if type(amount) is int and amount == 0:
        assert award["amountUsd"] == 0 and "$0" in row["detail"]
    else:
        assert award["amountUsd"] is None and "unreported" in row["detail"]


@pytest.mark.parametrize(
    "changes",
    [
        {"appl_id": "../bad"},
        {"appl_id": True},
        {"appl_id": 0},
        {"project_num": ""},
        {"fiscal_year": "unknown"},
        {"project_title": None},
    ],
)
def test_skip_incomplete_identity(changes):
    assert reporter.project({**PROJECT, **changes}) is None


async def test_automatic_search_and_lab_access(monkeypatch):
    async def plan(*args):
        return ["fatigue", "survivorship"], None, []

    monkeypatch.setattr(evidence, "plan", plan)
    for mode in ("research", "deep"):
        auto = await evidence.prepare(mode, "example", [], [], None)
        assert REPORTER not in auto["sources"]
    assert load_search({"SOLVIO_SEARCH_SERVICES": "nih_reporter"}) == {REPORTER: REPORTER}
    assert REPORTER not in load_search({"SOLVIO_SEARCH_SERVICES": "ncbi"})
    assert REPORTER not in search_access(SimpleNamespace(search_policy={})).services
    assert (
        REPORTER
        in search_access(SimpleNamespace(search_policy={REPORTER: {"review": REPORTER}})).review
    )


@pytest.mark.django_db(transaction=True)
def test_approved_award_search_and_evidence_export(client, monkeypatch):
    calls = []

    async def plan(*args, **kwargs):
        return ["cancer", "fatigue"], None, []

    async def respond(self, request):
        calls.append(request.url.host)
        assert request.method == "POST" and request.url.path == "/v2/projects/search"
        assert "private" not in request.content.decode()
        assert (
            json.loads(request.content)["criteria"]["advanced_text_search"]["search_text"]
            == "cancer fatigue"
        )
        next_year = {**PROJECT, "appl_id": 12346, "fiscal_year": 2026}
        return httpx.Response(
            200, json={"meta": {"total": 5}, "results": [PROJECT, PROJECT, next_year, {}, None]}
        )

    async def answer(system, messages, **kwargs):
        assert "NIH RePORTER" in system
        assert json.loads(messages[-1]["content"])["records"][0]["award"]["amountUsd"] == 42000
        yield "The project received $42,000 in FY 2025 [1]."

    monkeypatch.setattr(evidence, "plan", plan)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr("solvio.agent.generate", answer)

    def run():
        async_to_sync(worker.execute)(async_to_sync(worker.claim)())

    job = client.post(
        "/api/chat",
        {"question": "private", "tools": [REPORTER], "reviewSearch": True},
        content_type="application/json",
    )
    assert job.status_code == 202
    run()
    turn = Turn.objects.get(pk=job.json()["id"])
    assert turn.status == "awaiting" and not calls
    (query,) = turn.plan["queries"]
    assert query["destination"] == "api.reporter.nih.gov" and query["query"] == "cancer fatigue"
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
    assert turn.status == "complete" and calls == ["api.reporter.nih.gov"]
    assert [r["award"]["fiscalYear"] for r in turn.sources] == [2025, 2026]
    assert turn.searches[0]["citations"] == [1, 2] and turn.searches[0]["requests"] == 1
    assert client.get(f"/api/runs/{turn.pk}/evidence").json()["sources"] == turn.sources
