import json

import pytest
from django.contrib.auth.models import User

from solvio import analysis_plans, chat_planning
from solvio.catalog import routes
from solvio.models import Lab, Turn
from solvio.search_policy import signature
from solvio.sources import PUBMED, TRIALS

pytestmark = pytest.mark.django_db(transaction=True)


def propose(client, **changes):
    route = routes()["default"]
    return client.post(
        "/api/analysis/plan",
        {
            "question": "Compare outcomes between groups",
            "target": "chat",
            "route": route.id,
            "model": route.model,
            "provider": route.provider,
            "reasoning": "default",
            "modelVersion": route.fingerprint,
            "searchPolicy": signature(),
        }
        | changes,
        content_type="application/json",
    )


@pytest.mark.parametrize(
    "key", list(chat_planning.TABLES) + list(chat_planning.QUESTIONS) + ["investigate"]
)
def test_bounded_handoff(client, monkeypatch, key):
    async def fake(prompt, payload, *args):
        assert set(payload) == {"question", "menu"}
        assert key in payload["menu"] and "search_web" not in payload["menu"]
        return json.dumps({"tools": [key]})

    monkeypatch.setattr(analysis_plans, "request_plan", fake)
    response = propose(client)
    assert response.status_code == 200
    assert response.json()["toolId"] == "plan_chat"
    plan = response.json()["plan"]
    assert plan["id"] == key
    if key in chat_planning.TABLES:
        assert plan["requires"] and plan["kind"] == "table"
    elif key == "investigate":
        assert PUBMED in plan["sources"] and TRIALS in plan["sources"]
    else:
        assert plan["question"] == chat_planning.QUESTIONS[key]
    assert not Turn.objects.exists()


@pytest.mark.parametrize(
    "raw",
    [
        '{"tools":["search_web"]}',
        '{"tools":["search_pubmed","search_pubmed"]}',
        '{"tools":["search_pubmed","investigate"]}',
        '{"tools":["search_pubmed","proteomics"]}',
        '{"tools":["plan_browser","search_trials"]}',
        '{"tools":["plan_browser","search_pubmed","search_trials"]}',
        '{"tools":["plan_browser","investigate"]}',
        '{"tools":["input","design"]}',
        '{"tools":["search_trials"],"code":"execute"}',
        '{"tools":["search_trials"],"tools":["input"]}',
        '{"tools":["launch_pipeline"]}',
        '{"tools":[]}',
        '{"tools":["search_trials","search_pmc","search_pubmed","search_geo"]}',
        "I already ran the analysis",
    ],
)
def test_invalid_model_output_never_runs(client, monkeypatch, raw):
    async def fake(*args):
        return raw

    monkeypatch.setattr(analysis_plans, "request_plan", fake)
    response = propose(client)
    assert response.status_code == 502 and "plan" not in response.json()
    assert not Turn.objects.exists()


def test_input_and_stale_settings_rejected_before_model(client, monkeypatch):
    monkeypatch.setattr(analysis_plans, "request_plan", lambda *args: pytest.fail("model called"))
    assert propose(client, modelVersion="a" * 64).status_code == 409
    assert propose(client, searchPolicy="a" * 64).status_code == 409
    for key in ("file", "rows", "columns", "history", "menu", "tools"):
        assert propose(client, **{key: []}).status_code == 400


def test_only_authorized_sources_and_recheck_at_completion(client, monkeypatch, settings):
    client.force_login(User.objects.create_user("owner"))
    lab_id = client.post("/api/labs", {"name": "Scope"}, content_type="application/json").json()[
        "id"
    ]
    client.defaults["HTTP_X_SOLVIO_LAB"] = lab_id
    access = {name: {"review": settings.SEARCH_SERVICES[name]} for name in (PUBMED, TRIALS)}
    Lab.objects.filter(pk=lab_id).update(search_policy=access)
    policy = signature(Lab.objects.get(pk=lab_id))
    revoked = False

    async def fake(prompt, payload, *args):
        menu = payload["menu"]
        assert {k for k in menu if k.startswith("search_")} == {"search_trials", "search_pubmed"}
        assert menu["investigate"]["sources"] == [PUBMED, TRIALS]
        if revoked:
            await Lab.objects.filter(pk=lab_id).aupdate(search_policy={})
        return '{"tools":["search_pubmed","search_trials"]}'

    monkeypatch.setattr(analysis_plans, "request_plan", fake)
    assert propose(client, searchPolicy=policy).json()["plan"] == {
        "kind": "search",
        "sources": [PUBMED, TRIALS],
    }
    revoked = True
    assert propose(client, searchPolicy=policy).status_code == 403

    async def blocked(prompt, payload, *args):
        assert all(t["kind"] in {"table", "clarify"} for t in payload["menu"].values())
        return '{"tools":["search_trials"]}'

    monkeypatch.setattr(analysis_plans, "request_plan", blocked)
    assert propose(client, searchPolicy=signature(Lab.objects.get(pk=lab_id))).status_code == 502


@pytest.mark.parametrize("method", list(chat_planning.TABLES))
def test_table_then_pubmed_only_proposes_steps(client, monkeypatch, method):
    async def fake(*args):
        return json.dumps({"tools": [method, "search_pubmed"]})

    monkeypatch.setattr(analysis_plans, "request_plan", fake)
    response = propose(client)
    assert response.status_code == 200
    assert response.json()["toolVersion"] == 2
    plan = response.json()["plan"]
    assert plan["kind"] == "table" and plan["evidence"] is True and plan["id"] == method
    assert not Turn.objects.exists()
    menu = chat_planning.menu(None)
    del menu["search_pubmed"]
    with pytest.raises(ValueError):
        chat_planning.resolve(chat_planning.ChatChoice(tools=[method, "search_pubmed"]), menu)
