import json
from types import SimpleNamespace

import httpx
import pytest
from asgiref.sync import async_to_sync

from solvio import evidence, worker
from solvio import trial_registry as registry
from solvio.models import Turn
from solvio.outbound import AccessChanged, run_access
from solvio.sources import PUBMED, TRIALS

ORG = "Example University"
PROPOSAL = {"role": "lead", "organization": ORG, "condition": ""}
LEAD = {**PROPOSAL, "status": "", "trials": True}
SITE = {**LEAD, "role": "site", "status": "RECRUITING"}
QUESTION = f"Count all clinical trials sponsored by {ORG}."


def study(number=1, lead=ORG, locations=None):
    return {
        "protocolSection": {
            "identificationModule": {"nctId": f"NCT{number:08d}", "briefTitle": "Example study"},
            "designModule": {"studyType": "INTERVENTIONAL", "phases": ["PHASE2"]},
            "statusModule": {"overallStatus": "RECRUITING", "startDateStruct": {"date": "2025-04"}},
            "sponsorCollaboratorsModule": {
                "leadSponsor": {"name": lead},
                "collaborators": [{"name": ORG}],
            },
            "contactsLocationsModule": {"locations": locations or []},
        }
    }


def test_roles_and_scopes():
    assert registry.scope(PROPOSAL, QUESTION, []) == LEAD
    assert registry.requested(QUESTION)
    assert not registry.requested("How many patients did this trial enroll?")
    assert not registry.requested("Compare eligibility in trials sponsored by Example University")
    assert (
        registry.params(LEAD)["filter.advanced"]
        == 'AREA[StudyType]INTERVENTIONAL AND AREA[LeadSponsorName]"Example University"'
    )
    data = {**PROPOSAL, "role": "site"}
    assert registry.scope(data, f"How many trials are recruiting at {ORG}?", []) == SITE
    params = registry.params(SITE)
    assert (
        'SEARCH[Location](AREA[LocationFacility]"Example University" AND AREA[LocationStatus]RECRUITING)'
        in params["filter.advanced"]
    )
    assert "filter.overallStatus" not in params
    data = {"organization": "", "role": "none", "condition": "melanoma"}
    spec = registry.scope(data, "How many melanoma studies are active, not recruiting?", [])
    params = registry.params(spec)
    assert params["filter.overallStatus"] == "ACTIVE_NOT_RECRUITING"
    assert params["query.cond"] == '"melanoma"' and "filter.advanced" not in params
    assert registry.scope(PROPOSAL, "Graph those by status", [QUESTION]) == LEAD
    assert (
        registry.scope(data, "Graph those by status", ["Count all completed melanoma trials"])[
            "status"
        ]
        == "COMPLETED"
    )
    assert registry.status_in("not yet recruiting") == "NOT_YET_RECRUITING"
    assert registry.status_in("enrolling by invitation") == "ENROLLING_BY_INVITATION"


@pytest.mark.parametrize(
    "proposal,question",
    [
        (dict(PROPOSAL, organization="Invented University"), QUESTION),
        (dict(PROPOSAL, role="site"), QUESTION),
        (dict(PROPOSAL, role="other"), QUESTION),
        (dict(PROPOSAL, url="https://example.org"), QUESTION),
        (dict(PROPOSAL, condition="x]test"), QUESTION + " x]test"),
        (PROPOSAL, QUESTION + " since 2021"),
        (PROPOSAL, QUESTION + " recruiting or completed"),
        (PROPOSAL, QUESTION + " active"),
        (PROPOSAL, QUESTION + " not recruiting"),
        (PROPOSAL, QUESTION + " no longer recruiting"),
    ],
)
def test_no_broader_fallback_for_invalid_filters(proposal, question):
    with pytest.raises(ValueError):
        registry.scope(proposal, question, [])


def test_same_site_constraint_and_one_record_per_trial():
    named = {"facility": ORG, "status": "COMPLETED"}
    other = {"facility": "Different Clinic", "status": "RECRUITING"}
    recruiting = {**named, "status": "RECRUITING", "phone": "private"}
    data = registry.Inventory(SITE)
    data.add(
        {
            "totalCount": 2,
            "studies": [
                study(1, locations=[named, other]),
                study(2, locations=[recruiting, recruiting]),
            ],
        }
    )
    result = data.result()
    (row,) = result["rows"]
    assert row["id"] == "NCT00000002" and row["match"] == ORG + " (RECRUITING)"
    assert result["statuses"] == {"RECRUITING": 1}
    assert "private" not in json.dumps(result)
    assert "Excluded 1" in registry.answer(
        {
            "registry": result,
            "count": 2,
            "kept": 1,
            "time": "2026-12-14",
            "query": registry.describe(SITE),
        }
    )


def test_collaborator_is_not_the_lead_sponsor():
    item = study(lead="Another organization")
    assert registry.study(item, LEAD) is None
    spec = {**LEAD, "role": "collaborator"}
    assert "AREA[CollaboratorName]" in registry.params(spec)["filter.advanced"]
    assert registry.study(item, spec)["match"] == ORG
    assert registry.study(item, spec)["lead"] == "Another organization"


@pytest.mark.parametrize(
    "last",
    [
        {"studies": [study(1), study(3)]},
        {"studies": [study(2)]},
        {"studies": [study(2)], "nextPageToken": "token"},
        {"studies": [study(2), study(3)], "totalCount": 7},
        {"studies": [], "nextPageToken": "another"},
        {"studies": [study(2)], "nextPageToken": True},
        {"studies": [study(2), study(3)], "nextPageToken": "extra"},
        {"studies": [{}, study(3)]},
    ],
)
async def test_incomplete_inventory_never_emits_counts(last):
    def respond(request):
        if "pageToken" in request.url.params:
            return httpx.Response(200, json=last)
        return httpx.Response(
            200, json={"totalCount": 3, "studies": [study()], "nextPageToken": "token"}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, records = await evidence.search(client, TRIALS, [ORG], registry=LEAD)
    assert not records and "registry" not in trace and trace["count"] is None
    assert trace["failure"] == "invalid_response"
    assert "breakdown" in registry.answer(trace)


def test_limit_and_empty_registry():
    inventory = registry.Inventory(LEAD)
    with pytest.raises(registry.Incomplete):
        inventory.add({"totalCount": registry.LIMIT + 1, "studies": []})
    with pytest.raises(ValueError):
        inventory.add({"studies": []})
    assert inventory.add({"totalCount": 0, "studies": []}) is None
    assert inventory.result()["rows"] == []


async def test_access_rechecked_for_next_page():
    calls = []

    async def check():
        return not calls

    def respond(request):
        calls.append(request)
        return httpx.Response(
            200, json={"totalCount": 2, "studies": [study()], "nextPageToken": "token"}
        )

    with run_access({TRIALS: TRIALS}, [], check, None):
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with pytest.raises(AccessChanged):
                await evidence.search(client, TRIALS, [ORG], registry=LEAD)
    assert len(calls) == 1


async def test_registry_plan_is_scoped_and_review_bound(monkeypatch):
    async def propose(*a):
        return PROPOSAL

    async def ordinary(*a):
        return ["example"], "ClinicalTrials.gov", []

    monkeypatch.setattr(evidence, "proposal", propose)
    monkeypatch.setattr(evidence, "plan", ordinary)
    for kinds in ([], [PUBMED, TRIALS], [PUBMED]):
        assert "registry" not in await evidence.prepare("research", QUESTION, [], kinds, None)
    for mode, kinds in (("trials", []), ("research", [TRIALS]), ("deep", [TRIALS])):
        plan = await evidence.prepare(mode, QUESTION, [], kinds, None)
        assert plan["registry"] == LEAD
        services = {TRIALS: TRIALS}
        plan.update(policy="valid", queries=evidence.preview_search(plan, services))
        turn = SimpleNamespace(plan=plan)
        assert evidence.matches_review(turn, services)
        plan["registry"]["role"] = "collaborator"
        assert not evidence.matches_review(turn, services)


@pytest.mark.django_db(transaction=True)
def test_approved_inventory_and_access_checked_export(client, monkeypatch):
    calls = []

    async def propose(*a):
        return PROPOSAL

    async def respond(self, request):
        assert request.url.host == "clinicaltrials.gov" and request.url.path == "/api/v2/studies"
        token = request.url.params.get("pageToken")
        calls.append(token)
        if not token:
            return httpx.Response(
                200,
                json={
                    "totalCount": 7,
                    "studies": [study(i) for i in range(1, 6)],
                    "nextPageToken": "A+/=",
                },
            )
        return httpx.Response(200, json={"studies": [study(6), study(7)]})

    monkeypatch.setattr(evidence, "proposal", propose)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr("solvio.agent.generate", lambda *a, **kw: pytest.fail("No model totals"))

    def run():
        async_to_sync(worker.execute)(async_to_sync(worker.claim)())

    job = client.post(
        "/api/chat",
        {"question": QUESTION, "mode": "trials", "reviewSearch": True},
        content_type="application/json",
    )
    run()
    turn = Turn.objects.get(pk=job.json()["id"])
    assert turn.status == "awaiting" and not calls
    (query,) = turn.plan["queries"]
    assert query["requestLimit"] == registry.MAX_PAGES and "Lead sponsor" in query["query"]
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
    assert turn.status == "complete" and calls == [None, "A+/="]
    assert "7 distinct NCT IDs" in turn.answer and not turn.sources
    (trace,) = client.get(f"/api/runs/{turn.pk}/evidence").json()["searches"]
    assert trace["requests"] == 2 and trace["kept"] == len(trace["registry"]["rows"]) == 7
    assert "A+/=" not in json.dumps(trace)


SITE_QUESTION = (
    "what clinical trials are currently active and recruiting at the Fred Hutchinson Cancer Center?"
)


async def test_direct_site_search_uses_both_filters_without_inference(monkeypatch):
    async def no_model(*args):
        pytest.fail("No planner required for this site and status")

    monkeypatch.setattr(evidence, "proposal", no_model)
    for mode, tools in (("trials", []), ("research", []), ("deep", []), ("research", [TRIALS])):
        plan = await evidence.prepare(mode, SITE_QUESTION, [], tools, None)
        assert plan["sources"] == [TRIALS]
        assert plan["terms"] == ["Fred Hutchinson Cancer Center"]
        spec = plan["registry"]
        assert spec == dict(
            SITE, organization="Fred Hutchinson Cancer Center", overallRecruiting=True
        )
        params = registry.params(spec)
        assert "AREA[LocationStatus]RECRUITING" in params["filter.advanced"]
        assert params["filter.overallStatus"] == "RECRUITING"
        assert "Overall status RECRUITING" in registry.describe(spec)
        available = {TRIALS: TRIALS}
        plan.update(policy="valid", queries=evidence.preview_search(plan, available))
        assert evidence.matches_review(SimpleNamespace(plan=plan), available)
        del spec["overallRecruiting"]
        assert not evidence.matches_review(SimpleNamespace(plan=plan), available)


async def test_site_intent_respects_explicit_sources_and_policy(monkeypatch):
    async def basic(*args):
        return ["cancer", "trials"], "ClinicalTrials.gov", []

    monkeypatch.setattr(evidence, "plan", basic)
    for tools in ([PUBMED], [PUBMED, TRIALS]):
        plan = await evidence.prepare("research", SITE_QUESTION, [], tools, None)
        assert "registry" not in plan and plan["sources"] == tools
    monkeypatch.setattr(evidence, "services", lambda: {PUBMED: "NCBI"})
    plan = await evidence.prepare("research", SITE_QUESTION, [], [], None)
    assert plan["sources"] == [PUBMED] and "registry" not in plan


def test_site_recruitment_handles_natural_language_and_keeps_ambiguous_filters_out():
    assert (
        registry.direct_site("List actively recruiting clinical trials at Example University")
        == SITE
    )
    assert registry.direct_site("Which trials are recruiting at the Example University?") == SITE
    for query in (
        "Which trials are active or recruiting at Example University?",
        "Which trials are active, not recruiting at Example University?",
        "What phase 3 trials are recruiting at Example University?",
        "Which trials are recruiting at Example University and Another Hospital?",
        "What are the outcomes of trials recruiting at Example University?",
        "How many melanoma trials are recruiting at Example University?",
    ):
        assert registry.direct_site(query) is None
    assert registry.status_in("active, not recruiting") == "ACTIVE_NOT_RECRUITING"
    with pytest.raises(ValueError):
        registry.status_in("active or recruiting")
    with pytest.raises(ValueError):
        registry.validate(dict(LEAD, overallRecruiting=True))
    record = study(locations=[{"facility": ORG, "status": "RECRUITING"}])
    record["protocolSection"]["statusModule"]["overallStatus"] = "UNKNOWN"
    assert registry.study(record, SITE)["status"] == "UNKNOWN"
    with pytest.raises(registry.Incomplete):
        registry.study(record, dict(SITE, overallRecruiting=True))


@pytest.mark.django_db(transaction=True)
def test_registry_failure_has_one_actionable_reply(client, monkeypatch):
    async def invalid(*args):
        return {}

    monkeypatch.setattr(evidence, "proposal", invalid)
    job = client.post(
        "/api/chat",
        {"question": "How many active trials are there?", "mode": "trials"},
        content_type="application/json",
    )
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    turn = Turn.objects.get(pk=job.json()["id"])
    assert turn.status == "failed" and not turn.searches
    assert "ClinicalTrials.gov" in turn.answer and "Fast chat" not in turn.answer
    assert "No registry search was sent" in turn.notice


@pytest.mark.parametrize("status", ["open", "enrolling", "recruiting"])
def test_open_facility_lookup_preserves_disease_and_facility(status):
    assert (
        registry.direct_site(f"Show me all clinical trials {status} at Example University.") == SITE
    )
    question = f"Which breast cancer trials are {status} at Example University? Give me a list with registry links."
    data = {"condition": "breast cancer", "role": "site", "organization": ORG}
    assert registry.site_request(question)
    spec = registry.scope(data, question, [])
    assert spec == dict(SITE, condition="breast cancer")
    assert registry.params(spec)["query.cond"] == '"breast cancer"'
    for patch in ({"condition": ""}, {"organization": "University"}, {"role": "lead"}):
        with pytest.raises(ValueError):
            registry.scope(data | patch, question, [])
    with pytest.raises(ValueError):
        registry.status_in("Which trials are not open at Example Hospital?")
