import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.db import connection, connections
from django.test import Client, override_settings
from django.utils import timezone

from solvio import evidence, terms, worker
from solvio.catalog import make_route, routes
from solvio.models import Bookmark, Lab, LabBudget, LabEvent, Membership, Turn
from solvio.runtime import snapshot
from solvio.search_policy import load_search, signature

pytestmark = pytest.mark.django_db(transaction=True)
JSON = "application/json"


def account(name):
    client = Client()
    client.force_login(User.objects.create_user(name))
    return client


def post(client, path, **data):
    return client.post("/api/" + path, data, content_type=JSON)


def update(owner, **changes):
    if changes.get("action") == "policy":
        changes.setdefault("catalogVersion", owner.get("/api/lab").json().get("catalogVersion"))
    return owner.patch(
        "/api/lab", {"revision": Lab.objects.get().revision, **changes}, content_type=JSON
    )


def chat(client, **options):
    return post(client, "chat", question="Private research question", mode="chat", **options)


def workspace(client):
    return client.get("/api/workspace").json()


@pytest.fixture
def team():
    owner, editor, reader, other = map(account, ["owner", "editor", "reader", "other"])
    lab = post(owner, "labs", name="Evidence group").json()["id"]
    for c in [owner, editor, reader, other]:
        c.defaults["HTTP_X_SOLVIO_LAB"] = lab
    for role in ["editor", "reader"]:
        assert update(owner, action="member", username=role, role=role).status_code == 200
    return owner, editor, reader, other


def test_grants_and_optimistic_edits(team):
    owner, editor, reader, other = team
    assert other.get("/api/workspace").status_code == 404
    assert Client().get("/api/workspace", HTTP_X_SOLVIO_LAB="bad").status_code == 404
    assert post(Client(), "labs", name="Guest lab").status_code == 403
    assert workspace(reader)["lab"]["role"] == "reader"
    assert "events" not in editor.get("/api/lab").json()
    assert update(editor, action="member", username="reader", role="editor").status_code == 403
    assert update(reader, action="remove", username="owner").status_code == 403
    assert update(owner, action="remove", username="owner").status_code == 400
    assert update(owner, action="member", username="reader", role="owner").status_code == 400
    assert (
        owner.patch(
            "/api/lab", {"revision": 1, "action": "policy", "models": {}}, content_type=JSON
        ).status_code
        == 409
    )
    assert update(owner, action="member", username="reader", role="editor").status_code == 200
    assert workspace(reader)["lab"]["role"] == "editor"
    assert len(owner.get("/api/lab").json()["members"]) == 2


def test_shared_materials_and_private_chats(team):
    owner, editor, reader, other = team
    project = post(editor, "projects", title="Study group").json()["id"]
    path = f"/api/projects/{project}"
    assert post(reader, "projects", title="x").status_code == 403
    assert workspace(owner)["projects"] == workspace(reader)["projects"]
    assert owner.get(path, HTTP_X_SOLVIO_LAB=str(uuid4())).status_code == 404
    assert (
        editor.patch(
            path, {"revision": 1, "notes": "Shared observation"}, content_type=JSON
        ).status_code
        == 200
    )
    assert reader.get(path).json()["notes"] == "Shared observation"
    assert (
        reader.patch(path, {"revision": 2, "notes": "Overwrite"}, content_type=JSON).status_code
        == 403
    )
    assert (
        reader.post(path + "/papers", {"items": [{"title": "abc"}]}, content_type=JSON).status_code
        == 403
    )
    assert (
        editor.post(path + "/papers", {"items": [{"title": "abc"}]}, content_type=JSON).status_code
        == 200
    )
    paper = reader.get(path).json()["papers"][0]
    assert reader.delete(path + "/papers/" + paper["id"]).status_code == 403
    run = post(
        reader,
        "chat",
        project=project,
        question="Private question",
        papers=[paper["id"]],
        mode="collection",
    ).json()
    url = "/api/conversations/" + run["thread"]
    assert owner.get(url).status_code == 404
    assert editor.get(url).status_code == 404
    assert other.get(path).status_code == 404
    assert editor.delete(path).status_code == 403
    assert post(reader, "bookmarks", key=paper["source"]["key"], turn=run["id"]).status_code == 200
    assert len(workspace(reader)["bookmarks"]) == 1
    assert not workspace(editor)["bookmarks"]
    assert owner.delete(path).status_code == 200
    assert reader.get(url).status_code == 200
    assert workspace(reader)["threads"][0]["project_id"] is None
    assert "Private question" not in json.dumps(owner.get("/api/lab").json())
    assert "Shared observation" not in json.dumps(owner.get("/api/lab").json())


def test_personal_and_second_lab_isolation(team):
    owner, editor, reader, other = team
    lab = owner.defaults.pop("HTTP_X_SOLVIO_LAB")
    private = post(owner, "projects", title="Personal").json()["id"]
    other_lab = post(owner, "labs", name="Another group").json()["id"]
    Bookmark.objects.create(owner=Lab.objects.get(pk=lab).owner, key="copy", source={"key": "copy"})
    owner.defaults["HTTP_X_SOLVIO_LAB"] = lab
    assert not workspace(owner)["projects"] and not workspace(owner)["bookmarks"]
    assert chat(owner, project=private).status_code == 404
    shared = post(owner, "projects", title="Shared").json()["id"]
    assert post(owner, f"projects/{shared}/papers", bookmark="copy").status_code == 404
    run = chat(owner, project=shared).json()
    url = "/api/conversations/" + run["thread"]
    assert owner.patch(url, {"project": private}, content_type=JSON).status_code == 404
    owner.defaults["HTTP_X_SOLVIO_LAB"] = other_lab
    assert owner.get(url).status_code == 404
    assert owner.get("/api/projects/" + shared).status_code == 404
    owner.defaults.clear()
    assert owner.get(url).status_code == 404
    assert owner.get("/api/projects/" + shared).status_code == 404
    assert len(workspace(owner)["labs"]) == 2


def test_revocation_applies_to_stream_and_queue(team, settings):
    owner, editor, *_ = team
    run = chat(editor).json()
    lab = owner.defaults["HTTP_X_SOLVIO_LAB"]
    key = editor.cookies[settings.SESSION_COOKIE_NAME].value
    read = async_to_sync(snapshot)
    assert read(key, run["id"], True, lab)
    assert not read(key, run["id"], True)
    assert update(owner, action="remove", username="editor").status_code == 200
    assert not read(key, run["id"], True, lab)
    assert editor.get("/api/workspace").status_code == 404
    assert not async_to_sync(worker.claim)()
    assert Turn.objects.get().status == "stopped"


def test_worker_checks_membership_again(team, monkeypatch):
    _, editor, *_ = team
    chat(editor)
    claimed = async_to_sync(worker.claim)()
    Membership.objects.filter(role="editor").delete()

    def no_generation(*args):
        pytest.fail("Worker bypassed revocation")

    monkeypatch.setattr(worker, "run", no_generation)
    async_to_sync(worker.execute)(claimed)
    assert Turn.objects.get().status == "stopped"


def test_lab_policy_covers_every_model_request(team, settings):
    owner, editor, *_ = team
    settings.EXTRA_MODELS = {
        "alt": make_route(id="alt", provider="ollama", model="test:cloud", levels=["low", "high"])
    }
    assert [m["id"] for m in workspace(editor)["models"]] == ["default"]
    assert chat(editor, route="alt").status_code == 403
    assert chat(editor, reasoning="on").status_code == 403
    assert update(owner, action="policy", models={"alt": ["invalid"]}).status_code == 400
    assert update(owner, action="policy", models={"alt": ["low"]}).status_code == 200
    assert workspace(editor)["models"][0]["levels"] == ["low"]
    project = post(editor, "projects", title="Lab project").json()["id"]
    assert (
        post(
            editor,
            f"projects/{project}/terms",
            query="public",
            route="default",
            model="ergo:cloud",
            provider="ollama",
            reasoning="default",
        ).status_code
        == 403
    )
    assert chat(editor, route="alt", reasoning="high").status_code == 403
    assert chat(editor, route="alt", reasoning="low").status_code == 202
    assert update(owner, action="policy", models={"alt": []}).status_code == 200
    assert Turn.objects.get().status == "stopped"
    settings.EXTRA_MODELS = {"alt": make_route(id="alt", provider="ollama", model="changed:cloud")}
    assert workspace(editor)["models"] == []
    assert chat(editor, route="alt").status_code == 403
    assert update(owner, action="policy", models={}).status_code == 200
    assert chat(editor).status_code == 403


def test_stale_catalog_authorization_is_rejected(team, settings):
    owner, editor, *_ = team
    old = owner.get("/api/lab").json()["catalogVersion"]
    settings.BASE_URL = "http://localhost:11435"
    assert workspace(editor)["models"] == []
    assert (
        update(owner, action="policy", models={"default": []}, catalogVersion=old).status_code
        == 409
    )
    assert chat(editor).status_code == 403


def test_worker_blocks_out_of_band_policy_change(team, monkeypatch):
    _, editor, *_ = team
    chat(editor)
    claimed = async_to_sync(worker.claim)()
    Lab.objects.update(policy={})

    def fail(*args):
        pytest.fail("Worker sent a request after the model was disabled")

    monkeypatch.setattr(worker, "run", fail)
    async_to_sync(worker.execute)(claimed)
    assert Turn.objects.get().status == "stopped"


def access(owner, project, members, visibility="selected"):
    return update(owner, action="project", project=project, visibility=visibility, members=members)


def test_project_access_rules(team):
    owner, editor, reader, outsider = team
    project = post(owner, "projects", title="Restricted", restricted=True).json()["id"]
    path = "/api/projects/" + project
    assert post(editor, "projects", title="Test", restricted=True).status_code == 403
    assert post(outsider, "projects", title="Test", restricted=True).status_code == 404
    assert owner.get(path).status_code == 200
    assert not workspace(reader)["projects"]
    assert not workspace(editor)["projects"]
    assert editor.get(path).status_code == 404
    assert (
        editor.patch(path, {"title": "changed", "revision": 1}, content_type=JSON).status_code
        == 404
    )
    assert (
        editor.post(
            path + "/papers", {"items": [{"title": "paper"}]}, content_type=JSON
        ).status_code
        == 404
    )
    assert (
        post(
            editor,
            f"projects/{project}/terms",
            query="test",
            route="default",
            model="ergo:cloud",
            provider="ollama",
            reasoning="default",
        ).status_code
        == 404
    )
    assert chat(editor, project=project).status_code == 404
    assert access(editor, project, [], "lab").status_code == 403
    assert access(owner, str(uuid4()), [], "lab").status_code == 404
    for invalid in [["other"], ["reader", "reader"], [{}], None, "reader"]:
        assert access(owner, project, invalid).status_code == 400
    assert access(owner, project, ["reader"], "lab").status_code == 400
    assert access(owner, project, [], None).status_code == 400
    before = owner.get("/api/lab").json()["revision"]
    result = access(owner, project, ["reader"]).json()
    assert result["restrictions"] == {project: ["reader"]}
    assert result["events"][0]["detail"]["members"] == ["reader"]
    assert "restrictions" not in reader.get("/api/lab").json()
    assert (
        update(
            owner, action="project", project=project, visibility="lab", members=[], revision=before
        ).status_code
        == 409
    )
    assert reader.get(path).status_code == 200
    assert (
        reader.patch(path, {"title": "changed", "revision": 1}, content_type=JSON).status_code
        == 403
    )
    assert editor.get(path).status_code == 404
    assert access(owner, project, [], "lab").json()["restrictions"] == {}
    assert (
        editor.patch(path, {"title": "changed", "revision": 1}, content_type=JSON).status_code
        == 200
    )


def test_project_grant_does_not_survive_membership_removal(team):
    owner, editor, *_ = team
    pid = post(owner, "projects", title="Lab project").json()["id"]
    assert access(owner, pid, ["editor"]).status_code == 200
    assert workspace(editor)["projects"]
    assert update(owner, action="remove", username="editor").status_code == 200
    assert update(owner, action="member", username="editor", role="editor").status_code == 200
    assert not workspace(editor)["projects"]
    assert access(owner, pid, ["editor"]).status_code == 200
    assert workspace(editor)["projects"]


def test_project_restriction_stops_moved_chats_and_streams(team, settings):
    owner, editor, reader, _ = team
    pid = post(owner, "projects", title="Study").json()["id"]
    moved = chat(editor, project=pid).json()
    url = "/api/conversations/" + moved["thread"]
    assert editor.patch(url, {"project": None}, content_type=JSON).status_code == 200
    kept = chat(reader, project=pid).json()
    unrelated = chat(editor).json()
    key = editor.cookies[settings.SESSION_COOKIE_NAME].value
    read = async_to_sync(snapshot)
    lab = owner.defaults["HTTP_X_SOLVIO_LAB"]
    assert read(key, moved["id"], True, lab)
    assert editor.get("/api/runs").json()["counts"]["all"] == 2
    assert owner.get("/api/runs").json()["counts"]["all"] == 0
    assert not owner.get("/api/runs/open").json()["open"]
    assert not editor.get("/api/runs", HTTP_X_SOLVIO_LAB=None).json()["runs"]
    assert access(owner, pid, ["reader"]).status_code == 200
    assert not read(key, moved["id"], True, lab)
    assert editor.get(url).status_code == 404
    assert chat(editor, thread=moved["thread"]).status_code == 404
    assert [t["id"] for t in workspace(editor)["threads"]] == [unrelated["thread"]]
    assert [r["id"] for r in editor.get("/api/runs").json()["runs"]] == [unrelated["id"]]
    assert editor.get("/api/runs/open").json()["open"] == {unrelated["thread"]: "running"}
    assert Turn.objects.get(pk=moved["id"]).status == "stopped"
    for run in [kept, unrelated]:
        assert Turn.objects.get(pk=run["id"]).status == "running"
    assert owner.delete("/api/projects/" + pid).status_code == 200
    assert editor.get(url).status_code == 404
    assert reader.get("/api/conversations/" + kept["thread"]).status_code == 200


def test_worker_rechecks_project_grants(team, monkeypatch):
    owner, editor, *_ = team
    pid = post(owner, "projects", title="Study").json()["id"]
    chat(editor, project=pid)
    claimed = async_to_sync(worker.claim)()
    Lab.objects.get().restrictions.create(project_id=pid)

    def fail(*args):
        pytest.fail("Sent a model request after project access ended")

    monkeypatch.setattr(worker, "run", fail)
    async_to_sync(worker.execute)(claimed)
    assert Turn.objects.get().status == "stopped"


def limits(owner, tools, limit=None, **options):
    return update(
        owner,
        action="sources",
        tools=tools,
        dailyLimit=limit,
        access=options.get("access", "selected"),
        searchVersion=options.get("version", signature()),
        **({"reviewTools": options["review"]} if "review" in options else {}),
    )


def test_search_permissions_are_scoped_and_owner_only(team, settings, europe_pubmed):
    owner, editor, reader, _ = team
    old = workspace(editor)["searchPolicy"]
    assert "searchCatalog" not in reader.get("/api/lab").json()
    assert limits(editor, []).status_code == 403
    assert limits(reader, []).status_code == 403
    assert limits(owner, [], version="old").status_code == 409
    for tools in (["unknown"], ["PubMed", "PubMed"], [None], "PubMed", [{}], None):
        assert limits(owner, tools).status_code == 400
    for limit in (-1, True, "2", 1.5, 1000001):
        assert limits(owner, [], limit).status_code == 400
    assert limits(owner, [], access="invalid").status_code == 400
    assert limits(owner, ["PubMed"], access="inherit").status_code == 400
    assert limits(owner, ["PubMed"]).status_code == 200
    for member in (owner, editor, reader):
        assert [t["name"] for t in workspace(member)["tools"]] == ["PubMed"]
        assert post(member, "chat", question="test", mode="trials").status_code == 403
        assert post(member, "chat", question="test", tools=["PubMed Central"]).status_code == 403
    assert post(editor, "chat", question="stale", searchPolicy=old).status_code == 409
    assert not Turn.objects.exists()
    settings.SEARCH_SERVICES = load_search({"SOLVIO_PUBMED_PROVIDER": "ncbi"})
    assert workspace(editor)["tools"] == []
    assert owner.get("/api/lab").json()["unavailableSources"] == ["PubMed"]
    assert post(reader, "chat", question="test", mode="papers").status_code == 403
    assert limits(owner, ["PubMed"]).status_code == 200
    assert workspace(reader)["tools"][0]["service"] == "NCBI"
    editor.defaults.clear()
    assert len(workspace(editor)["tools"]) > 1
    assert limits(owner, [], access="inherit").status_code == 200
    personal = workspace(editor)["tools"]
    assert workspace(owner)["tools"] == [
        {**tool, "reviewRequired": tool["name"] == "Web search"} for tool in personal
    ]


def test_search_change_stops_search_only(team):
    owner, editor, reader, _ = team
    job = post(editor, "chat", question="Private search", tools=["PubMed"]).json()
    private = chat(reader).json()
    assert limits(owner, [], 8, access="inherit").status_code == 200
    assert Turn.objects.get(pk=job["id"]).status == "running"
    admin = limits(owner, [], 8).json()
    assert Turn.objects.get(pk=job["id"]).status == "stopped"
    assert Turn.objects.get(pk=private["id"]).status == "running"
    assert not workspace(reader)["tools"]
    assert post(reader, "chat", question="test").status_code == 403
    assert chat(editor).status_code == 202
    assert admin["usedToday"] == 2
    assert admin["events"][0]["detail"] == {"sources": {}, "dailyLimit": 8}
    assert "Private search" not in json.dumps(admin["events"])
    assert admin["events"][3]["detail"]["tools"] == ["PubMed"]


def test_automatic_search_filters_and_rechecks_between_requests(team, monkeypatch, settings):
    owner, editor, *_ = team
    settings.SEARCH_SERVICES = load_search({"SOLVIO_PUBMED_PROVIDER": "ncbi"})
    assert limits(owner, ["PubMed"]).status_code == 200
    assert post(editor, "chat", question="test", mode="deep").status_code == 202
    calls = []

    async def plan(*args):
        return ["example"], "ClinicalTrials.gov", []

    async def respond(self, request):
        calls.append(request.url.path)
        assert request.url.host == "eutils.ncbi.nlm.nih.gov"
        # Simulate a revocation after ESearch returns IDs but before EFetch.
        await Lab.objects.aupdate(search_policy={})
        return httpx.Response(200, json={"esearchresult": {"count": "1", "idlist": ["21"]}})

    monkeypatch.setattr(evidence, "plan", plan)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    assert calls == ["/entrez/eutils/esearch.fcgi"]
    result = Turn.objects.get()
    assert result.plan["sources"] == ["PubMed"] and result.status == "stopped"


def test_lab_quota_counts_terms_and_runs_once(team, monkeypatch):
    owner, editor, reader, _ = team
    assert limits(owner, [], 2).status_code == 200
    pid = post(owner, "projects", title="test").json()["id"]

    def related():
        return post(
            reader,
            f"projects/{pid}/terms",
            query="private term",
            model="ergo:cloud",
            route="default",
            provider="ollama",
            reasoning="default",
        )

    calls = []

    async def generate(*args, **kwargs):
        calls.append(True)
        yield '{"terms":["sample"]}'

    monkeypatch.setattr(terms, "generate", generate)
    run = chat(editor).json()
    assert chat(editor, thread=run["thread"]).status_code == 409
    assert related().status_code == 200
    assert chat(owner).status_code == 429
    assert related().status_code == 429
    assert len(calls) == 1
    assert not workspace(owner)["threads"]
    info = owner.get("/api/lab").json()
    assert info["usedToday"] == 2 and "private term" not in json.dumps(info["events"])
    assert editor.delete("/api/conversations/" + run["thread"]).status_code == 200
    assert chat(editor).status_code == 429
    Lab.objects.update(usage_day=timezone.now().date() - timedelta(days=1))
    assert owner.get("/api/lab").json()["usedToday"] == 0
    assert chat(editor).status_code == 202
    assert limits(owner, [], 0).json()["usedToday"] == 1
    assert chat(editor).status_code == 429
    editor.defaults.clear()
    assert chat(editor).status_code == 202


def test_concurrent_lab_budget(team):
    if connection.vendor == "sqlite" and "memory" in connection.settings_dict["NAME"]:
        pytest.skip("Shared in-memory SQLite does not wait on concurrent table locks")
    owner, editor, reader, _ = team
    assert limits(owner, [], 1).status_code == 200
    barrier = Barrier(2)

    def send(client):
        try:
            barrier.wait(timeout=5)
            return chat(client).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(send, [editor, reader])) == [202, 429]
    assert Lab.objects.get().usage_count == Turn.objects.count() == 1


def budget(client, daily="1", reserve="0.1", **kwargs):
    return update(client, action="budget", dailyUsd=daily, reserveUsd=reserve, **kwargs)


def test_lab_budget_settings_and_unpriced_calls(team):
    owner, editor, reader, _ = team
    admin = owner.get("/api/lab").json()
    assert admin["budget"] is None and admin["unpricedRoutes"] == ["default"]
    assert "budget" not in reader.get("/api/lab").json()
    assert budget(editor).status_code == 403
    assert update(owner, action="budget").status_code == 400
    for daily, reserve in [
        ("1", "2"),
        (None, "1"),
        (1, "1"),
        ("1", "0"),
        ("1", "0.0000001"),
        ("NaN", "1"),
    ]:
        assert budget(owner, daily, reserve).status_code == 400
    result = budget(owner).json()
    assert result["events"][0]["detail"] == {"dailyUsd": "1", "reserveUsd": "0.1"}
    assert budget(owner, None, None, revision=admin["revision"]).status_code == 409
    denied = chat(reader)
    assert denied.status_code == 429 and "priced model" in str(denied.content)
    assert Lab.objects.get().usage_count == Turn.objects.count() == 0
    reader.defaults.clear()
    assert chat(reader).status_code == 202
    assert budget(owner, None, None).json()["budget"] is None
    assert chat(editor).status_code == 202


@pytest.fixture
def priced(settings, monkeypatch):
    settings.INPUT_USD_PER_MILLION = "1"
    settings.OUTPUT_USD_PER_MILLION = "2"
    responses = []

    async def respond(self, request):
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "ergo:cloud",
                            "remote_host": "https://ollama.com",
                            "remote_model": "ergo",
                        }
                    ]
                },
            )
        assert request.url.path == "/api/chat"
        response = responses.pop(0)
        counts = {"prompt_eval_count": 100, "eval_count": 20} if response is not None else {}
        return httpx.Response(
            200, json={"message": {"content": response or "No counts"}, "done": True, **counts}
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    return responses


def run_next():
    job = async_to_sync(worker.claim)()
    async_to_sync(worker.execute)(job)
    return Turn.objects.get(pk=job.pk)


def test_lab_budget_counts_prior_usage_terms_unknown_and_rollover(team, priced):
    owner, editor, reader, _ = team
    priced.extend(["Private", '{"terms":["related"]}', None])
    assert chat(reader).status_code == 202
    first = run_next()
    assert first.status == "complete"
    assert reader.delete("/api/conversations/" + str(first.thread_id)).status_code == 200
    assert budget(owner, "0.0004", "0.0001").json()["budget"]["spentUsd"] == "0.00014"
    project = post(editor, "projects", title="Study").json()["id"]
    args = dict(
        query="Search", provider="ollama", model="ergo:cloud", reasoning="default", route="default"
    )
    path = f"projects/{project}/terms"
    assert post(reader, path, **args).status_code == 200
    assert chat(editor).status_code == 202
    assert run_next().status == "complete"
    expected = {
        "dailyUsd": "0.0004",
        "reserveUsd": "0.0001",
        "spentUsd": "0.00028",
        "heldUsd": "0.0001",
        "availableUsd": "0.00002",
    }
    assert owner.get("/api/lab").json()["budget"] == expected
    assert not priced
    assert chat(reader).status_code == post(reader, path, **args).status_code == 429
    assert Lab.objects.get().usage_count == 3
    assert budget(owner, None, None).status_code == 200
    assert budget(owner, "0.0004", "0.0001").json()["budget"] == expected
    LabBudget.objects.update(day=timezone.now().date() - timedelta(days=1))
    assert owner.get("/api/lab").json()["budget"]["availableUsd"] == "0.0004"
    assert chat(reader).status_code == 202
    assert LabBudget.objects.get().held == LabBudget.objects.get().spent == 0


def test_lab_budget_stops_review_but_retains_answer(team, priced, monkeypatch):
    owner, _, reader, _ = team

    async def records(kind, terms, **options):
        return [{"kind": kind, "count": 1}], [
            {"key": "PMID 1", "kind": kind, "excerpt": "Test observation"}
        ]

    monkeypatch.setattr(evidence, "retrieve", records)
    priced.extend(['{"terms":["example"]}', "Observation [1]"])
    assert budget(owner, "0.00024", "0.0001").status_code == 200
    assert post(reader, "chat", question="Question", mode="deep").status_code == 202
    turn = run_next()
    assert turn.status == "complete" and turn.answer == "Observation [1]"
    assert "Citation review skipped" in turn.notice
    assert [c["stage"] for c in turn.usage] == ["planning", "answer"]
    state = owner.get("/api/lab").json()["budget"]
    assert state["heldUsd"] == state["availableUsd"] == "0"
    assert state["spentUsd"] == "0.00028"
    assert chat(owner).status_code == 429


def test_lab_budget_rechecks_queued_requests(team, priced, settings):
    owner, _, reader, _ = team
    assert budget(owner).status_code == 200
    assert chat(reader).status_code == 202
    settings.INPUT_USD_PER_MILLION = settings.OUTPUT_USD_PER_MILLION = None
    turn = run_next()
    assert turn.status == "failed" and "priced model" in turn.notice
    assert not turn.usage and LabBudget.objects.get().held == 0


def test_concurrent_model_reservations(team, priced):
    from solvio.budget import BudgetDenied

    if connection.vendor == "sqlite" and "memory" in connection.settings_dict["NAME"]:
        pytest.skip("Shared in-memory SQLite does not wait on concurrent table locks")
    owner, editor, reader, _ = team
    assert budget(owner, "0.05", "0.05").status_code == 200
    assert chat(editor).status_code == chat(reader).status_code == 202
    jobs = [async_to_sync(worker.claim)() for _ in range(2)]
    barrier = Barrier(2)

    def attempt(job):
        try:
            barrier.wait(timeout=5)
            return async_to_sync(worker.reserve_call)(job, routes()["default"]).amount
        except BudgetDenied:
            return 0
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, jobs)) == [0, 50000]
    assert LabBudget.objects.get().held == 50000


def test_lab_access_history_and_exports(team):
    owner, editor, reader, other = team
    pid = post(editor, "projects", title="Confidential title").json()["id"]
    path = f"projects/{pid}"
    url = "/api/" + path
    assert (
        editor.patch(
            url,
            {"revision": 1, "notes": "Private notes", "instructions": "Secret brief"},
            content_type=JSON,
        ).status_code
        == 200
    )
    assert (
        post(
            editor,
            path + "/papers",
            items=[{"title": "Paper title", "abstract": "Private abstract"}],
        ).status_code
        == 200
    )
    notes = reader.get(url + "?library=0").json()
    assert not notes["papers"]
    papers = reader.get(url).json()["papers"]
    ids = [p["id"] for p in papers]
    endpoint = path + "/export"
    md = post(reader, endpoint, format="markdown", revision=2)
    assert md.json() == {"markdown": "# Confidential title\n\nPrivate notes"}
    assert md.headers["Cache-Control"] == "no-store"
    ris = post(reader, endpoint, format="ris", papers=ids)
    assert ris.json()["references"][0]["title"] == "Paper title"
    assert "excerpt" not in ris.json()["references"][0]
    assert (
        post(
            reader,
            "chat",
            mode="collection",
            question="Private question",
            project=pid,
            papers=ids,
            context=["notes"],
            revision=2,
        ).status_code
        == 202
    )
    assert chat(editor, project=pid).status_code == 202
    history = "/api/lab/activity"
    for client in [editor, reader, other, Client()]:
        assert client.get(history).status_code == 404
    result = owner.get(history, {"kind": "access", "project": pid})
    assert result.headers["Cache-Control"] == "no-store"
    events = result.json()["events"]
    assert [e["action"] for e in events] == [
        "Run queued",
        "Project export prepared",
        "Project export prepared",
        "Project data served",
        "Project data served",
    ]
    assert all(e["actor"] == "reader" and e["detail"]["role"] == "reader" for e in events)
    assert events[0]["detail"]["context"] == ["notes"]
    assert events[0]["detail"]["records"] == 1
    assert events[-1]["detail"]["records"] is None and events[-2]["detail"]["records"] == 1
    assert owner.get(history, {"kind": "exports"}).json()["events"] == events[1:3]
    assert owner.get(history, {"project": str(uuid4())}).json()["events"] == []
    for private in [
        "Confidential title",
        "Secret brief",
        "Private notes",
        "Paper title",
        "Private abstract",
        "Private question",
        ids[0],
    ]:
        assert private not in json.dumps(owner.get(history).json())
    assert owner.delete(url).status_code == 200
    assert owner.get(history, {"kind": "access", "project": pid}).json()["events"] == events


def test_export_verifies_current_project_access_and_contents(team):
    owner, editor, reader, other = team
    pid = post(owner, "projects", title="Study").json()["id"]
    path = f"projects/{pid}"
    endpoint = path + "/export"
    url = "/api/" + path
    assert (
        editor.patch(url, {"revision": 1, "notes": "New data"}, content_type=JSON).status_code
        == 200
    )
    post(editor, path + "/papers", items=[{"title": "Original"}])
    paper = reader.get(url).json()["papers"][0]["id"]
    post(editor, path + "/papers", items=[{"title": "Added"}])
    assert post(reader, endpoint, format="ris", papers=[paper]).status_code == 409
    assert post(reader, endpoint, format="ris", papers=[paper, paper]).status_code == 409
    assert post(reader, endpoint, format="markdown", revision=1).status_code == 409
    for invalid in [
        {"format": "markdown", "revision": True},
        {"format": "ris", "papers": [{}]},
        {"format": "csv"},
        {"format": "ris", "papers": []},
        {"format": "markdown", "revision": 2, "actor": "owner"},
    ]:
        assert post(reader, endpoint, **invalid).status_code == 400
    assert access(owner, pid, ["editor"]).status_code == 200
    assert reader.get(url).status_code == 404
    for client in [reader, other, Client()]:
        assert post(client, endpoint, format="markdown", revision=2).status_code == 404
    assert owner.get("/api/lab/activity", {"kind": "exports"}).json()["events"] == []
    assert len(owner.get("/api/lab/activity", {"kind": "access"}).json()["events"]) == 1
    reader.defaults.clear()
    personal = post(reader, "projects", title="Personal").json()["id"]
    assert reader.get(f"/api/projects/{personal}").status_code == 200
    assert (
        post(reader, f"projects/{personal}/export", format="markdown", revision=1).status_code
        == 404
    )
    assert not LabEvent.objects.filter(detail__project=personal).exists()


def test_lab_activity_cursor_is_scoped_and_stable(team):
    owner, _, _, _ = team
    lab = Lab.objects.get()
    other = Lab.objects.create(owner=lab.owner, name="Separate")
    LabEvent.objects.bulk_create(
        [LabEvent(lab=lab, actor="reader", action="Project data served") for _ in range(52)]
    )
    LabEvent.objects.create(lab=other, actor="owner", action="Other lab")
    url = "/api/lab/activity"
    expected = list(lab.events.values_list("id", flat=True))
    first = owner.get(url).json()
    assert len(first["events"]) == 50
    LabEvent.objects.create(lab=lab, actor="reader", action="New activity")
    second = owner.get(url, {"before": first["next"]}).json()
    assert [e["id"] for e in first["events"] + second["events"]] == expected
    assert second["next"] is None
    for query in [
        "before=-1",
        "before=0",
        "before=9223372036854775808",
        "before=text",
        "project=bad",
        "kind=bogus",
        "kind=exports&kind=all",
        "unknown=1",
    ]:
        assert owner.get(url + "?" + query).status_code == 400


def test_notification_access_after_project_move_and_revocation(team):
    owner, editor, reader, _ = team
    project = post(owner, "projects", title="Study").json()["id"]
    moved = chat(editor, project=project).json()
    Turn.objects.filter(pk=moved["id"]).update(status="failed", unread_since=timezone.now())
    url = "/api/conversations/" + moved["thread"]
    assert editor.patch(url, {"project": None}, content_type=JSON).status_code == 200
    assert editor.get("/api/notifications").json()["unread"] == 1
    assert not editor.get("/api/notifications", HTTP_X_SOLVIO_LAB=None).json()["items"]
    assert not owner.get("/api/notifications").json()["items"]
    assert not reader.get("/api/notifications").json()["items"]
    assert access(owner, project, ["reader"]).status_code == 200
    assert editor.get("/api/notifications").json()["unread"] == 0
    post(editor, "notifications/read", items=[{"id": moved["id"], "status": "failed"}])
    assert Turn.objects.get(pk=moved["id"]).unread_since
    assert update(owner, action="remove", username="editor").status_code == 200
    assert editor.get("/api/notifications").status_code == 404


def test_review_permissions_are_provider_bound_and_versioned(team, settings, europe_pubmed):
    owner, editor, reader, _ = team
    sources = ["PubMed", "ClinicalTrials.gov"]
    assert limits(owner, sources).status_code == 200
    old = workspace(editor)["searchPolicy"]
    for bad in (["PubMed", "PubMed"], ["OpenAlex"], [None], None, {}, "PubMed"):
        assert limits(owner, sources, review=bad).status_code == 400
    assert limits(owner, [], access="inherit", review=["PubMed"]).status_code == 400
    assert limits(editor, sources, review=["PubMed"]).status_code == 403
    admin = limits(owner, sources, review=["PubMed"]).json()
    assert admin["reviewTools"] == ["PubMed"]
    assert admin["events"][0]["detail"] == {
        "sources": {"PubMed": "Europe PMC", "ClinicalTrials.gov": "ClinicalTrials.gov"},
        "reviewTools": ["PubMed"],
        "dailyLimit": None,
    }
    assert workspace(reader)["searchPolicy"] != old
    assert post(editor, "chat", question="stale", searchPolicy=old).status_code == 409
    assert limits(owner, sources, limit=5).status_code == 409
    for member in owner, editor, reader:
        assert {t["name"] for t in workspace(member)["tools"] if t["reviewRequired"]} == {"PubMed"}
    reader.defaults.clear()
    assert not any(t["reviewRequired"] for t in workspace(reader)["tools"])
    settings.SEARCH_SERVICES = load_search({"SOLVIO_PUBMED_PROVIDER": "ncbi"})
    assert owner.get("/api/lab").json()["unavailableSources"] == ["PubMed"]
    assert post(editor, "chat", mode="papers", question="changed").status_code == 403
    assert limits(owner, sources, review=[]).status_code == 200
    assert not any(t["reviewRequired"] for t in workspace(editor)["tools"])


@pytest.mark.parametrize(
    ("mode", "tools", "trials", "expected"),
    [
        ("research", [], True, ["ClinicalTrials.gov"]),
        ("research", ["ClinicalTrials.gov", "PubMed"], False, ["ClinicalTrials.gov"]),
        ("deep", [], False, ["PubMed Central"]),
        ("trials", [], False, ["ClinicalTrials.gov"]),
        ("research", [], False, []),
        ("deep", ["PubMed"], True, []),
    ],
)
def test_planned_sources_drive_mandatory_review(team, monkeypatch, mode, tools, trials, expected):
    owner, editor, *_ = team
    names = ["PubMed", "ClinicalTrials.gov", "PubMed Central"]
    assert limits(owner, names, review=names[1:]).status_code == 200
    calls = []

    async def plan(*args):
        calls.append("plan")
        return ["example", "terms"], "ClinicalTrials.gov" if trials else None, []

    async def retrieve(kind, terms, *, screen=False, whole=False):
        assert screen == (mode == "research" and not tools and not trials)
        # Papers found in PubMed Central are read whole, so their excerpts aren't fetched.
        assert whole == (kind == "PubMed Central")
        calls.append(kind)
        return [{"kind": kind, "count": 0}], []

    monkeypatch.setattr(evidence, "plan", plan)
    monkeypatch.setattr(evidence, "retrieve", retrieve)
    job = post(
        editor, "chat", question="Sensitive example", mode=mode, tools=tools, reviewSearch=False
    ).json()
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    turn = Turn.objects.get(pk=job["id"])
    if expected:
        assert calls == ["plan"] and turn.status == "awaiting"
        assert turn.plan["reviewTools"] == expected
        assert [q["kind"] for q in turn.plan["queries"]] == turn.plan["sources"]
        path = f"runs/{job['id']}/decision"
        assert post(owner, path, decision="approve").status_code == 404
        assert post(editor, path, decision="approve").status_code == 200
        async_to_sync(worker.execute)(async_to_sync(worker.claim)())
        turn.refresh_from_db()
        assert turn.plan["checkpoint"] == "approved"
    else:
        assert "checkpoint" not in turn.plan
    assert calls[0] == "plan" and sorted(calls[1:]) == sorted(turn.plan["sources"])
    assert turn.status == "failed"  # Synthetic searches have zero results.
    assert Lab.objects.get().usage_count == 1
    events = owner.get("/api/lab").json()["events"]
    assert "Sensitive example" not in str(events) and "example" not in str(events)


def test_review_change_revokes_queued_and_pending_but_preserves_chat(team, monkeypatch):
    owner, editor, reader, _ = team
    names = ["PubMed"]
    assert limits(owner, names, review=names).status_code == 200

    async def plan(*args):
        return ["example", "terms"], None, []

    monkeypatch.setattr(evidence, "plan", plan)
    pending = post(editor, "chat", question="example").json()
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    queued = post(reader, "chat", question="example").json()
    private = chat(editor).json()
    assert limits(owner, names, limit=9, review=names).status_code == 200
    assert Turn.objects.get(pk=pending["id"]).status == "awaiting"
    assert limits(owner, names, limit=9, review=[]).status_code == 200
    assert post(editor, f"runs/{pending['id']}/decision", decision="approve").status_code == 409
    assert Turn.objects.get(pk=queued["id"]).status == "stopped"
    assert Turn.objects.get(pk=private["id"]).status == "running"


def test_saved_evidence_access_after_move_and_revocation(team):
    owner, editor, reader, _ = team
    project = post(owner, "projects", title="Study").json()["id"]
    saved = chat(editor, project=project).json()
    Turn.objects.filter(pk=saved["id"]).update(status="complete", searches=[{"query": "test"}])
    url = "/api/conversations/" + saved["thread"]
    path = f"/api/runs/{saved['id']}/evidence"
    assert editor.patch(url, {"project": None}, content_type=JSON).status_code == 200
    assert editor.get(path).status_code == 200
    assert editor.get(path, HTTP_X_SOLVIO_LAB=None).status_code == 404
    assert owner.get(path).status_code == reader.get(path).status_code == 404
    assert owner.get(path, {"review": 1}).status_code == 404
    assert access(owner, project, ["reader"]).status_code == 200
    assert editor.get(path).status_code == 404
    assert editor.get(path, {"review": 1}).status_code == 404


@pytest.fixture
def second_model(team, settings):
    owner, editor, *_ = team
    route = make_route(
        id="reader",
        provider="ollama",
        model="review:cloud",
        levels=["low", "high"],
        input_usd_per_million="3",
        output_usd_per_million="6",
    )
    settings.EXTRA_MODELS = {route.id: route}
    assert (
        update(owner, action="policy", models={"default": [], "reader": ["low"]}).status_code == 200
    )
    shown = next(m for m in workspace(editor)["models"] if m["id"] == route.id)
    assert shown["levels"] == ["low"]
    return dict(route=route.id, version=shown["version"], reasoning="low")


def test_reviewer_requires_eligible_mode_current_route_and_lab_level(team, second_model):
    owner, editor, *_ = team

    def submit(**changes):
        return post(
            editor, "chat", mode="deep", question="Evidence", reviewer={**second_model, **changes}
        )

    assert chat(editor, reviewer=second_model).status_code == 400
    assert submit(version="0" * 64).status_code == 409
    assert submit(reasoning="high").status_code == 403
    assert submit(reasoning="invalid").status_code == 400
    assert submit(base_url="https://example.invalid").status_code == 400
    assert update(owner, action="policy", models={"default": []}).status_code == 200
    assert submit().status_code == 403
    assert Lab.objects.get().usage_count == 0 and not Turn.objects.exists()


def test_reviewer_cannot_bypass_pricing_requirement(team, priced, second_model, settings):
    owner, editor, *_ = team
    settings.EXTRA_MODELS = {
        "reader": make_route(id="reader", provider="ollama", model="review:cloud", levels=["low"])
    }
    assert budget(owner).status_code == 200
    assert (
        post(
            editor, "chat", mode="deep", question="Compare surveys", reviewer=second_model
        ).status_code
        == 429
    )
    assert Lab.objects.get().usage_count == 0 and not Turn.objects.exists()


@pytest.mark.parametrize("failure", [False, True])
def test_independent_reviewer_payload_and_charges(team, priced, second_model, monkeypatch, failure):
    from solvio import review
    from solvio.meter import Meter
    from solvio.models import LabUsage
    from solvio.outbound import before_inference

    owner, editor, *_ = team
    assert budget(owner).status_code == 200
    quote = "Only adults completed this survey."
    calls = []

    async def records(kind, terms):
        return [{"kind": kind, "count": 1}], [
            {"key": "PMID 1", "kind": kind, "excerpt": quote, "title": "Private title"}
        ]

    async def check(system, messages, *, route, stage, effort):
        calls.append((route.id, stage, effort, messages))
        await before_inference(stage)
        Meter(route, stage).report(100, 20)
        if failure:
            raise review.ProviderError("Review unavailable.")
        yield json.dumps([dict(index=0, verdict="conflict", quote=quote)])

    monkeypatch.setattr(evidence, "retrieve", records)
    monkeypatch.setattr(review, "generate", check)
    priced.extend(['{"terms":["survey"]}', "Children completed the survey [1]."])
    result = post(
        editor,
        "chat",
        mode="deep",
        question="Private question",
        tools=["PubMed"],
        reviewer=second_model,
        attachment={"name": "notes.txt", "text": "Private attachment"},
    ).json()
    assert result["reviewer"] == {**second_model, "provider": "ollama", "model": "review:cloud"}
    turn = run_next()
    assert turn.status == "complete" and turn.answer == "Children completed the survey [1]."
    assert turn.review[0]["verdict"] == ("unclear" if failure else "conflict")
    assert ("Review unavailable" in turn.notice) == failure
    assert not priced and len(calls) == 1
    assert calls[0][:3] == ("reader", "review", "low")
    assert "Private" not in json.dumps(calls[0][3]) and quote in json.dumps(calls[0][3])
    assert list(LabUsage.objects.order_by("stage").values_list("stage", "route")) == [
        ("answer", "default"),
        ("planning", "default"),
        ("review", "reader"),
    ]
    assert LabBudget.objects.get().spent == 700 and not LabBudget.objects.get().held
    assert Lab.objects.get().usage_count == 1
    saved = editor.get("/api/conversations/" + result["thread"]).json()["turns"][0]
    assert saved["reviewer"] == result["reviewer"]
    assert owner.get("/api/lab").json()["events"][0]["detail"]["reviewer"] == "reader"


@pytest.mark.parametrize("action", ["revoke", "change", "approve"])
def test_checkpoint_pins_reviewer_through_reapproval(team, priced, second_model, settings, action):
    owner, editor, *_ = team
    priced.append('{"terms":["survey"]}')
    assert (
        post(
            editor,
            "chat",
            mode="deep",
            question="Survey results",
            tools=["PubMed"],
            reviewSearch=True,
            reviewer=second_model,
        ).status_code
        == 202
    )
    turn = run_next()
    assert turn.status == "awaiting"
    if action == "revoke":
        assert (
            update(owner, action="policy", models={"default": [], "reader": []}).status_code == 200
        )
    elif action == "change":
        settings.EXTRA_MODELS = {
            "reader": make_route(
                id="reader", provider="ollama", model="other:cloud", levels=["low"]
            )
        }
    result = post(editor, f"runs/{turn.pk}/decision", decision="approve")
    turn.refresh_from_db()
    if action == "approve":
        assert result.status_code == 200 and turn.status == "running"
        settings.EXTRA_MODELS = {}
        assert run_next().status == "failed"
    else:
        assert result.status_code == 409 and turn.status == "stopped"
    assert not priced


def test_default_review_follows_lab_reasoning_permissions(team):
    owner, editor, *_ = team
    first = post(editor, "chat", mode="investigation", question="Compare studies").json()
    assert first["reviewer"]["route"] == "default" and first["reviewer"]["reasoning"] == "default"
    assert update(owner, action="policy", models={"default": ["off"]}).status_code == 200
    second = post(editor, "chat", mode="deep", question="Compare studies").json()
    assert second["reviewer"]["reasoning"] == "off"


@pytest.fixture
def saved_review(team, priced, second_model, monkeypatch):
    from solvio import review

    _, editor, *_ = team

    async def records(kind, terms):
        return [{"kind": kind, "count": 1}], [
            {
                "key": "PMID 1",
                "kind": kind,
                "excerpt": "Only adults completed the survey.",
                "title": "Private title",
            }
        ]

    async def timeout(*args, **kwargs):
        raise TimeoutError
        yield

    monkeypatch.setattr(evidence, "retrieve", records)
    monkeypatch.setattr(review, "generate", timeout)
    priced.extend(['{"terms":["survey"]}', "Children completed the survey [1]."])
    assert (
        post(
            editor,
            "chat",
            mode="deep",
            tools=["PubMed"],
            question="Private question",
            attachment={"name": "notes.txt", "text": "Private attachment"},
        ).status_code
        == 202
    )
    original = run_next()
    assert original.status == "complete" and "timed out" in original.notice

    async def unexpected(*args, **kwargs):
        pytest.fail("A citation recheck cannot search again")

    monkeypatch.setattr(evidence, "retrieve", unexpected)
    return (
        original,
        f"runs/{original.pk}/recheck",
        dict(latest=str(original.pk), reviewer=second_model),
    )


def test_recheck_only_bills_new_reviewer_and_preserves_original(team, saved_review, monkeypatch):
    from solvio import review
    from solvio.meter import Meter
    from solvio.models import LabUsage
    from solvio.outbound import before_inference, services

    owner, editor, *_ = team
    original, path, data = saved_review
    assert budget(owner).status_code == 200
    sent = []

    async def check(system, messages, *, route, stage, effort):
        assert (route.id, stage, effort) == ("reader", "review", "low")
        assert not services()
        sent.append(json.loads(messages[0]["content"]))
        await before_inference(stage)
        Meter(route, stage).report(100, 20)
        yield json.dumps([dict(index=0, verdict="conflict", quote=original.sources[0]["excerpt"])])

    monkeypatch.setattr(review, "generate", check)
    assert post(owner, path, **data).status_code == 404
    assert post(editor, path, **data, answer="Replace this").status_code == 400
    accepted = post(editor, path, **data)
    assert accepted.status_code == 202
    assert post(editor, path, **data).status_code == 409
    job = run_next()
    assert job.status == "complete" and str(job.pk) == accepted.json()["id"]
    assert job.review[0]["verdict"] == "conflict" and job.searches == original.searches
    assert not job.answer and not job.attachment and not job.notice
    assert len(sent) == 1 and "Private" not in json.dumps(sent)
    assert sent[0]["checks"] == [{"index": 0, "claim": original.answer, "source": 1}]
    assert all(x["stage"] == "review" for x in job.usage)
    assert LabUsage.objects.get(run_id=job.pk).route == "reader"
    assert LabBudget.objects.get().spent == 700 and not LabBudget.objects.get().held
    assert post(editor, path, **data).status_code == 409
    assert (
        post(
            editor, f"runs/{job.pk}/recheck", latest=str(job.pk), reviewer=data["reviewer"]
        ).status_code
        == 409
    )
    assert Lab.objects.get().usage_count == 2
    assert not async_to_sync(worker.previous_turns)(job)
    assert editor.get(f"/api/runs/{job.pk}/evidence?review=1").json()["review"] == job.review
    original.refresh_from_db()
    assert "timed out" in original.notice and original.review[0]["verdict"] == "unclear"
    assert original.reviewer["route"] == "default"


@pytest.mark.parametrize(
    "reason", ["access", "version", "level", "policy", "alert", "web", "study", "changed", "quota"]
)
def test_recheck_rejects_stale_or_ineligible_requests(team, saved_review, reason):
    owner, editor, *_ = team
    original, path, data = saved_review
    expected = 409
    if reason == "access":
        assert update(owner, action="policy", models={"default": []}).status_code == 200
        expected = 403
    elif reason == "version":
        data["reviewer"]["version"] = "0" * 64
    elif reason == "level":
        data["reviewer"]["reasoning"] = "high"
        expected = 403
    elif reason == "quota":
        Lab.objects.update(daily_limit=1)
        expected = 429
    elif reason == "policy":
        original.plan["policy"] = "old"
    elif reason == "alert":
        original.sources[0]["publicationAlerts"] = ["withdrawn"]
    elif reason == "web":
        original.sources[0]["kind"] = "Web search"
    elif reason == "study":
        original.plan["studyTable"] = {"rows": []}
    else:
        original.answer = "A different claim [1]."
    original.save()
    assert post(editor, path, **data).status_code == expected
    assert Lab.objects.get().usage_count == 1 and Turn.objects.count() == 1


def test_recheck_requires_same_evidence_policy_at_dispatch(team, saved_review):
    _, editor, *_ = team
    original, path, data = saved_review
    assert post(editor, path, **data).status_code == 202
    original.plan["policy"] = "changed"
    original.save()
    job = run_next()
    assert job.status == "stopped" and not job.usage


@pytest.fixture
def completed_study(team):
    from solvio import study_review
    from solvio.study_passages import FIELDS

    owner, editor, *_ = team
    project = post(owner, "projects", title="Study report").json()["id"]
    submitted = post(
        editor,
        "chat",
        project=project,
        mode="investigation",
        studyReview=True,
        screenStudies=True,
        question="Compare changes",
    ).json()
    job = Turn.objects.get(pk=submitted["id"])
    quote = "Mean fatigue fell by 4 points at week 8."
    job.sources = [
        dict(kind="PubMed", key="PMID 1", excerpt="Outside the sample."),
        dict(kind="PubMed", key="PMID 2", excerpt=quote + " Unselected text."),
        dict(kind="PubMed", key="PMID 3", excerpt="Mean fatigue rose by 3 points at week 8."),
    ]
    job.searches = [
        dict(kind="PubMed", query="fatigue", citations=[1, 2, 3], private="Internal trace")
    ]
    job.plan.update(
        checkpoint="approved",
        screening={
            **study_review.candidates(job.sources),
            "criteria": "Free-form screening notes",
            "choices": {"1": "Outcome", "2": "Include", "3": "Include"},
        },
    )
    selected, skipped = study_review.selection(job)
    job.plan["studyTable"] = study_review.snapshot(
        selected, skipped, [dict.fromkeys(FIELDS) | {"outcomes": 1}] * 2, sources=job.sources
    )
    job.status = "complete"
    job.answer = "Fatigue fell by 4 points at week 8 [2]."
    job.review = [dict(source=2, claim=job.answer, verdict="support", quote=quote)]
    job.save()
    return job, f"/api/runs/{job.pk}/synthesis", project


def test_synthesis_private_snapshot_and_project_revocation(team, completed_study):
    owner, editor, reader, _ = team
    job, path, project = completed_study
    assert owner.get(path).status_code == reader.get(path).status_code == 404
    assert editor.get(path, HTTP_X_SOLVIO_LAB=None).status_code == 404
    result = editor.get(path)
    assert result.status_code == 200 and "no-store" in result.headers["Cache-Control"]
    data = result.json()
    assert data["screened"] and data["table"]["skipped"] == [
        {"source": 1, "reason": "Excluded · Outcome"}
    ]
    assert data["table"]["comparison"]["pairs"][0]["signal"] == "opposite"
    assert data["assessments"][0]["claims"] == job.review and data["citationCount"] == 1
    assert len(data["digest"]) == 64 and data == editor.get(path).json()
    for value in (
        "Free-form screening notes",
        "Internal trace",
        "Outside the sample.",
        "Unselected text.",
        job.route_fingerprint,
    ):
        assert value and value not in result.content.decode()
    repeat = Turn.objects.create(
        thread=job.thread,
        project_origin=job.project_origin,
        mode="deep",
        question="Recheck citations",
        status="complete",
        plan={"reviewOf": str(job.pk)},
        reviewer=job.reviewer,
        review=[{**job.review[0], "verdict": "unclear", "quote": ""}],
    )
    updated = editor.get(path).json()
    assert updated["digest"] != data["digest"]
    assert [r["id"] for r in updated["assessments"]] == [str(job.pk), str(repeat.pk)]
    assert (
        editor.patch(
            f"/api/conversations/{job.thread_id}", {"project": None}, content_type=JSON
        ).status_code
        == 200
    )
    assert access(owner, project, ["reader"]).status_code == 200
    assert editor.get(path).status_code == 404


@pytest.mark.parametrize("field", ["answer", "review", "selection", "comparison", "status", "mode"])
def test_synthesis_rejects_ineligible_or_changed_evidence(team, completed_study, field):
    _, editor, *_ = team
    job, path, _ = completed_study
    if field == "answer":
        job.answer = "A different statement [3]."
    if field == "review":
        job.review[0]["quote"] = "Invented quote"
    if field == "selection":
        job.plan["studyTable"]["rows"][0]["quotes"]["1"] = "Replacement"
    if field == "comparison":
        job.plan["studyTable"]["comparison"]["pairs"][0]["reason"] = "Unsupported"
    if field == "status":
        job.status = "failed"
    if field == "mode":
        job.mode = "deep"
    job.save()
    assert editor.get(path).status_code == (404 if field in ("mode", "status") else 409)


def test_lab_screening_seals_first_vote_and_keeps_chat_private(team):
    from solvio import study_review
    from solvio.models import Conversation

    owner, editor, reader, outsider = team
    project = post(owner, "projects", title="Review").json()["id"]
    thread = Conversation.objects.create(
        owner=User.objects.get(username="owner"), lab=Lab.objects.get(), project_id=project
    )
    sources = [
        {
            "key": "PMID " + uid,
            "title": "Paper " + uid,
            "kind": "PubMed",
            "excerpt": "Result " + uid,
        }
        for uid in "1234"
    ]
    run = Turn.objects.create(
        thread=thread,
        project_origin=project,
        question="Which cohorts?",
        answer="Private answer",
        mode="investigation",
        status="complete",
        sources=sources,
        plan={
            "inventoryReview": {"pmids": list("1234")},
            "suggestions": {"1": {"quote": "AI suggestion"}},
            "screening": {
                **study_review.candidates(sources, inventory=True),
                "choices": {"1": "Include", "2": "Study design", "3": "Defer", "4": "Outcome"},
                "criteria": "Private note",
            },
        },
    )
    path = f"projects/{project}/screenings"
    assert post(editor, path, run=str(run.pk)).status_code == 404
    assert post(owner, path, run=str(run.pk), sharedCriteria="x" * 1001).status_code == 400
    shared = post(owner, path, run=str(run.pk), sharedCriteria="  Include week 8 outcomes.  ")
    assert shared.status_code == 200
    assert post(owner, path, run=str(run.pk)).status_code == 409
    key = shared.json()["id"]
    assert editor.get(f"/api/{path}/{key}").json()["sharedCriteria"] == "Include week 8 outcomes."
    url = path + "/" + key
    for endpoint in [path, url]:
        for c, status in [(reader, 403), (outsider, 404)]:
            assert c.get("/api/" + endpoint).status_code == status
        response = editor.get("/api/" + endpoint)
        assert response.status_code == 200
        assert not any(
            word in response.content
            for word in [b"Private", b"AI suggestion", b'"choices"', b'"first"', b'"origin"']
        )
    assert editor.get(f"/api/conversations/{thread.pk}").status_code == 404
    choices = {"1": "Include", "2": "Outcome", "3": "Include", "4": "Include"}
    assert post(owner, url, choices=choices).status_code == 403
    for bad in [{"1": "Include"}, choices | {"3": "unknown"}, choices | {"5": "Defer"}]:
        assert post(editor, url, choices=bad).status_code == 400

    def resolve(actor, decisions):
        return actor.patch("/api/" + url, {"decisions": decisions}, content_type=JSON)

    decisions = {
        "2": {"choice": "Outcome", "reason": "Endpoint outside the review."},
        "3": {"choice": "Include", "reason": "Eligible cohort confirmed."},
        "4": {"choice": "Include", "reason": "Secondary endpoint qualifies."},
    }
    assert resolve(editor, decisions).status_code == 409
    result = post(editor, url, choices=choices)
    assert result.status_code == 200
    assert "audit" not in shared.json() and "audit" not in result.json()
    assert result.json()["disputed"] == ["2", "3", "4"]
    assert editor.get("/api/" + path).json()["items"][0]["pending"] == 3
    assert "final" not in result.json()
    assert result.json()["first"]["assisted"] and result.json()["second"]["name"] == "editor"
    assert result.json()["agreement"] == dict(
        decided=3,
        agreed=2,
        deferred=1,
        bothIn=1,
        bothOut=1,
        firstOnly=0,
        secondOnly=1,
        differentReasons=1,
        kappa=0.4,
    )
    assert post(editor, url, choices=choices).status_code == 409
    assert editor.delete("/api/" + url).status_code == 403
    assert resolve(reader, decisions).status_code == 403
    assert resolve(outsider, decisions).status_code == 404
    for bad in [
        {},
        decisions | {"1": decisions["2"]},
        *[
            decisions | {"2": d}
            for d in [
                None,
                {"choice": "Include", "reason": " "},
                {"choice": "Defer", "reason": "later"},
                {"choice": "Five-study limit", "reason": "capacity"},
                {"choice": "Include", "reason": "x" * 501},
            ]
        ],
    ]:
        assert resolve(owner, bad).status_code == 400
    resolved = resolve(owner, decisions)
    assert resolved.status_code == 200
    final = resolved.json()
    assert editor.get("/api/" + path).json()["items"][0]["pending"] == 0
    assert final["resolution"]["name"] == "owner"
    assert final["resolution"]["decisions"] == decisions
    assert final["final"] == choices
    assert [p["entries"][0]["resolution"] for p in final["audit"]["papers"]] == [
        None,
        "reason",
        "deferred",
        "inclusion",
    ]
    assert resolve(editor, decisions).status_code == 409
    assert editor.get("/api/" + url).json() == final | {"mine": False}
    for field in ["first", "second", "agreement"]:
        assert final[field] == result.json()[field]
    assert update(owner, action="remove", username="editor").status_code == 200
    assert editor.get("/api/" + url).status_code == 404
    assert owner.delete("/api/" + url).status_code == 200
    assert owner.get("/api/" + url).status_code == 404
    run.refresh_from_db()
    assert run.plan["screening"]["choices"]["3"] == "Defer"


def test_agreement_handles_missing_classes_and_disagreement():
    from solvio.screening_rounds import agreement

    votes = {"1": "Include", "2": "Include"}
    assert agreement(votes, votes)["kappa"] is None
    assert agreement(votes, dict.fromkeys(votes, "Defer"))["kappa"] is None
    assert (
        agreement({"1": "Include", "2": "Outcome"}, {"2": "Include", "1": "Outcome"})["kappa"] == -1
    )


@pytest.fixture
def publication(team):
    _, editor, *_ = team
    project = post(editor, "projects", title="Study group").json()["id"]
    run = chat(editor, project=project).json()
    turn = Turn.objects.get(pk=run["id"])
    turn.thread.title = "Secret title"
    turn.thread.save()
    turn.question = "Which cohorts?"
    turn.answer = "Attrition was common [1]."
    turn.status = "complete"
    turn.plan = {"terms": ["Secret plan"]}
    turn.sources = [
        {
            "kind": "PubMed",
            "title": "Study",
            "key": "PMID 123",
            "url": "https://pubmed.ncbi.nlm.nih.gov/123/",
            "excerpt": "Abbreviated abstract",
            "notes": "Secret source annotation",
        }
    ]
    turn.save()
    return project, "projects/" + project + "/shared", turn


def test_publication_version_privacy_and_private_reuse(team, publication):
    owner, editor, reader, other = team
    project, path, turn = publication
    base = "/api/" + path
    thread = str(turn.thread_id)
    assert reader.get(base).json()["items"] == []
    assert post(owner, path, thread=thread).status_code == 404
    assert post(reader, path, thread=thread).status_code == 403
    assert other.get(base).status_code == 404
    later = Turn.objects.create(
        thread=turn.thread,
        project_origin=project,
        mode="chat",
        status="complete",
        question="Private next step",
        answer="MRN 1234",
    )
    draft = post(editor, path, thread=thread).json()
    assert draft["entries"][1]["warning"]
    assert "Secret" not in json.dumps(draft)
    args = dict(thread=thread, count=1, digest=draft["digest"])
    assert post(editor, path, **args, entries=[]).status_code == 400
    assert post(editor, path, **(args | {"count": 3})).status_code == 400
    later.answer = "Changed"
    later.save()
    assert post(editor, path, **args).status_code == 409
    args["digest"] = post(editor, path, thread=thread).json()["digest"]
    item = post(editor, path, **args).json()
    assert post(editor, path, **args).status_code == 409
    url = base + "/" + item["id"]
    detail = reader.get(url)
    assert detail["Cache-Control"] == "no-store"
    assert LabEvent.objects.filter(
        actor="reader", action="Project data served", detail__sharedChat=item["id"]
    ).exists()
    assert detail.json()["entries"] == draft["entries"][:1]
    for secret in ["Secret", thread, str(turn.pk), "Private next step", "Changed"]:
        assert secret not in detail.content.decode()
    assert reader.get(base + "?q=attrition").json()["items"][0]["id"] == item["id"]
    assert reader.get(base + "?q=Private").json()["items"] == []
    assert reader.get("/api/conversations/" + thread).status_code == 404
    assert reader.delete(url).status_code == 404
    assert other.get(url).status_code == 404
    ref = dict(id=item["id"], entry=0, version=routes()["default"].fingerprint)
    assert chat(reader, project=project, sharedRef=ref | {"version": "old"}).status_code == 409
    assert chat(reader, project=project, sharedRef=ref, thread=thread).status_code == 400
    assert chat(reader, project=project, sharedRef=ref | {"entry": 1}).status_code == 404
    assert chat(reader, project=project, sharedRef=ref | {"source": 1}).status_code == 404
    assert chat(reader, project=project, sharedRef=ref, tools=["PubMed"]).status_code == 400
    elsewhere = post(owner, "projects", title="Other project").json()["id"]
    assert chat(reader, project=elsewhere, sharedRef=ref).status_code == 404
    run = chat(reader, project=project, sharedRef=ref).json()
    copy = Turn.objects.get(pk=run["id"])
    assert str(copy.thread_id) != thread and copy.plan["sharedContext"]["id"] == item["id"]
    assert copy.project_context == {"sharedExcerpt": turn.question + "\n\n" + turn.answer}
    assert editor.get("/api/conversations/" + run["thread"]).status_code == 404
    source = chat(reader, project=project, sharedRef=ref | {"source": 0}).json()
    assert Turn.objects.get(pk=source["id"]).project_context == {
        "sharedExcerpt": "PMID 123\n\nStudy\n\nAbbreviated abstract"
    }
    assert "Attrition" not in owner.get("/api/lab").content.decode()
    from solvio.agent import dialogue

    payload = json.loads(dialogue(copy, [])[-1]["content"])
    assert payload["project"] == copy.project_context
    assert "Secret" not in json.dumps(payload)
    with override_settings(SEARCH_SERVICES={}):
        assert reader.get(base).json()["items"] == []
        assert reader.get(url).status_code == 404
        assert chat(reader, project=project, sharedRef=ref).status_code == 404
    new = post(
        editor,
        path,
        thread=thread,
        count=2,
        digest=post(editor, path, thread=thread).json()["digest"],
    ).json()
    assert reader.get(url).status_code == 404
    assert chat(reader, project=project, sharedRef=ref).status_code == 404
    url = base + "/" + new["id"]
    assert len(reader.get(url).json()["entries"]) == 2
    assert access(owner, project, ["editor"]).status_code == 200
    assert reader.get(url).status_code == 404
    assert reader.get(base).status_code == 404
    assert chat(reader, project=project, sharedRef=ref | {"id": new["id"]}).status_code == 404
    assert owner.delete(url).status_code == 200
    assert editor.get(url).status_code == 404
    copy.refresh_from_db()
    assert turn.answer in copy.project_context["sharedExcerpt"]


@pytest.mark.parametrize(
    "change",
    [
        {"attachment": {"text": "Private file"}},
        {"project_context": {"notes": "Never share"}},
        {"mode": "collection"},
        {"project_origin": None},
        {"status": "awaiting"},
        {"plan": {"screening": {"choices": {"1": "Include"}}}},
        {"plan": {"savedAnalysis": True}},
        {"sources": [{"kind": "PubMed", "url": "https://unapproved.invalid/"}]},
    ],
)
def test_share_stops_before_private_context(team, publication, change):
    _, editor, *_ = team
    project, path, turn = publication
    Turn.objects.filter(pk=turn.pk).update(**change)
    Turn.objects.create(
        thread=turn.thread,
        project_origin=project,
        status="complete",
        answer="Quotes the private answer",
    )
    response = post(editor, path, thread=str(turn.thread_id)).json()
    assert response["entries"] == [] and response["truncated"]


@pytest.mark.parametrize("action", ["move", "delete", "retention", "unshare", "remove"])
def test_share_lifetime(team, publication, action):
    owner, editor, reader, _ = team
    project, path, turn = publication
    thread = str(turn.thread_id)
    draft = post(editor, path, thread=thread).json()
    item = post(editor, path, thread=thread, count=1, digest=draft["digest"]).json()
    url = "/api/" + path + "/" + item["id"]
    chat_path = "/api/conversations/" + thread
    if action == "move":
        assert editor.patch(chat_path, {"project": None}, content_type=JSON).status_code == 200
    elif action == "delete":
        assert editor.delete(chat_path).status_code == 200
    elif action == "retention":
        turn.thread.delete()
    elif action == "remove":
        assert update(owner, action="remove", username="reader").status_code == 200
        assert reader.get(url).status_code == 404
        assert editor.get(url).status_code == 200
        return
    else:
        assert editor.delete(url).status_code == 200
        assert editor.get(chat_path).status_code == 200
    assert reader.get(url).status_code == 404
    assert owner.get("/api/" + path).json()["items"] == []


def test_unanimous_screening_is_final_without_resolution(team):
    from solvio.models import ScreeningRound

    owner, editor, *_ = team
    project = post(owner, "projects", title="Screening").json()["id"]
    votes = {"12": "Include", "13": "Study design"}
    item = ScreeningRound.objects.create(
        project_id=project,
        origin=uuid4(),
        author=User.objects.get(username="owner").pk,
        question="Which cohorts?",
        papers=[{"pmid": uid} for uid in votes],
        first={"name": "owner", "choices": votes},
    )
    url = f"projects/{project}/screenings/{item.pk}"
    result = post(editor, url, choices=votes).json()
    assert result["final"] == votes and not result["disputed"] and "resolution" not in result
    assert owner.patch("/api/" + url, {"decisions": {}}, content_type=JSON).status_code == 409


@pytest.fixture
def final_screening(team, settings):
    from solvio.models import ScreeningRound

    settings.SEARCH_SERVICES = {"PubMed": "NCBI"}
    owner, editor, *_ = team
    project = post(owner, "projects", title="Review").json()["id"]
    papers = [
        {
            "pmid": uid,
            "title": "Study " + uid,
            "excerpt": f"Sample {uid} enrolled adults. Fatigue was measured in group {uid}.",
        }
        for uid in "1234"
    ]
    item = ScreeningRound.objects.create(
        project_id=project,
        origin=uuid4(),
        author=User.objects.get(username="owner").pk,
        question="Private eligibility question",
        papers=papers,
        first={
            "name": "owner",
            "assisted": True,
            "choices": {"1": "Include", "2": "Outcome", "3": "Defer", "4": "Include"},
        },
    )
    path = f"projects/{project}/screenings/{item.pk}"
    second = post(
        editor, path, choices={"1": "Include", "2": "Outcome", "3": "Include", "4": "Include"}
    )
    assert second.json()["pending"] == 1
    assert "audit" not in second.json()
    final = owner.patch(
        "/api/" + path,
        {"decisions": {"3": {"choice": "Include", "reason": "Private rationale"}}},
        content_type=JSON,
    )
    audit = final.json()["audit"]
    assert audit["rounds"] == [
        {"id": str(item.pk), "finalized": item.resolution.created.isoformat()}
    ]
    assert audit["papers"][1]["excluded"] == "Outcome"
    assert audit["papers"][2]["entries"] == [
        {"round": 1, "choice": "Include", "resolution": "deferred", "title": "Study 3"}
    ]
    assert "Private" not in json.dumps(audit)
    payload = dict(
        question="Compare fatigue outcomes.",
        mode="investigation",
        studyReview=True,
        project=project,
        searchPolicy=signature(Lab.objects.get()),
        screeningReview={
            "id": str(item.pk),
            "pmids": ["1", "3"],
            "version": final.json()["version"],
            "modelVersion": routes()["default"].fingerprint,
        },
    )
    return path, payload


def test_final_screening_reuses_only_selected_excerpts(team, final_screening, monkeypatch):
    from solvio import agent, review, study_review
    from solvio.study_passages import FIELDS

    owner, editor, reader, _ = team
    path, payload = final_screening
    stages = []

    async def extract(system, messages, **kw):
        stages.append("extraction")
        records = json.loads(messages[0]["content"])
        assert len(records) == 2 and records["R2"]["R2.1"] == "Sample 3 enrolled adults."
        assert all(
            x not in str(messages) for x in ("Private", "Sample 2", "Sample 4", "owner", "editor")
        )
        yield json.dumps({k: dict.fromkeys(FIELDS) | {"outcomes": k + ".2"} for k in records})

    async def answer(system, messages, **kw):
        stages.append("answer")
        assert len(messages) == 1 and "two-reviewer" in system
        assert all(
            x not in str(messages) for x in ("Private", "Sample 2", "Sample 4", "owner", "editor")
        )
        assert [r["number"] for r in json.loads(messages[0]["content"])["records"]] == [1, 2]
        yield "Fatigue was measured in group 3 [2]."

    async def assess(system, messages, **kw):
        stages.append("review")
        assert "Private" not in str(messages) and "Sample 2" not in str(messages)
        yield json.dumps(
            [{"index": 0, "verdict": "support", "quote": "Fatigue was measured in group 3."}]
        )

    monkeypatch.setattr(study_review, "generate", extract)
    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(review, "generate", assess)
    monkeypatch.setattr(agent, "search", lambda *a, **kw: pytest.fail("No discovery or retrieval"))
    response = post(editor, "chat", **payload)
    assert response.status_code == 202, response.content
    run = response.json()
    url = "/api/conversations/" + run["thread"]
    assert owner.get(url).status_code == reader.get(url).status_code == 404
    assert LabEvent.objects.filter(
        actor="editor", action="Run queued", detail__screening=payload["screeningReview"]["id"]
    ).exists()
    for stage in ("extraction", "synthesis", "review"):
        job = async_to_sync(worker.claim)()
        assert str(job.pk) == run["id"] and job.plan["resumeAt"] == stage
        async_to_sync(worker.execute)(job)
    assert stages == ["extraction", "answer", "review"]
    assert owner.delete("/api/" + path).status_code == 200
    turn = editor.get(url).json()["turns"][0]
    assert turn["status"] == "complete" and turn["review"][0]["verdict"] == "support"
    assert turn["searches"] == [] and "Private" not in json.dumps(turn)
    report_url = "/api/runs/" + run["id"] + "/synthesis"
    report = editor.get(report_url).json()
    assert report["screened"] and not report["searches"]
    assert [r["key"] for r in report["sources"]] == ["PMID 1", "PMID 3"]
    origin = report["screeningReview"]
    assert "audit" not in origin and "audit" not in turn["plan"]["screeningReview"]
    assert origin["flow"] == {
        "resolutions": {"deferred": 1},
        "exclusions": {"Outcome": 1},
        "holds": {},
    }
    assert origin["resolved"] == 1 and origin["assisted"]
    assert origin["total"] == 4 and origin["included"] == 3
    assert origin["pmids"] == ["1", "3"] and "Private" not in json.dumps(report)
    assert owner.get(report_url).status_code == 404
    changed = turn["plan"]
    changed["screeningReview"]["included"] = 4
    Turn.objects.filter(pk=run["id"]).update(plan=changed)
    assert editor.get(report_url).status_code == 409


def test_screening_synthesis_checks_selection_and_access(team, final_screening):
    from solvio.models import ScreeningResolution

    owner, editor, reader, outsider = team
    path, payload = final_screening
    selection = payload["screeningReview"]
    assert post(reader, "chat", **payload).status_code == 403
    assert post(outsider, "chat", **payload).status_code == 404
    other = post(owner, "projects", title="Other").json()["id"]
    assert post(editor, "chat", **(payload | {"project": other})).status_code == 404
    for options in [
        {"thread": str(uuid4())},
        {"mode": "chat"},
        {"screenStudies": True},
        {"tools": ["PubMed"]},
        {"searchPolicy": ""},
    ]:
        assert post(editor, "chat", **(payload | options)).status_code == 400
    for change in [
        {"pmids": ids} for ids in [[], ["2"], ["3", "1"], ["1", "1"], ["7"], list("123456")]
    ] + [{"version": "0" * 64}, {"modelVersion": "0" * 64}]:
        assert post(
            editor, "chat", **(payload | {"screeningReview": selection | change})
        ).status_code in (400, 409)
    ScreeningResolution.objects.all().delete()
    assert post(editor, "chat", **payload).status_code == 409
    assert not Turn.objects.exists()
    assert owner.delete("/api/" + path).status_code == 200
    assert post(editor, "chat", **payload).status_code == 404


@pytest.mark.parametrize("change", ["role", "access", "excerpt", "policy"])
def test_screening_synthesis_rechecks_before_billing(
    team, final_screening, change, monkeypatch, settings
):
    from solvio import study_review

    owner, editor, *_ = team
    _, payload = final_screening
    key = post(editor, "chat", **payload).json()["id"]
    if change == "role":
        assert update(owner, action="member", username="editor", role="reader").status_code == 200
    elif change == "access":
        assert access(owner, payload["project"], []).status_code == 200
    elif change == "policy":
        settings.SEARCH_SERVICES = {}
    else:
        turn = Turn.objects.get(pk=key)
        turn.sources[0]["excerpt"] = "Unexpected substitution."
        turn.save()
    monkeypatch.setattr(study_review, "generate", lambda *a, **kw: pytest.fail("No extraction"))
    job = async_to_sync(worker.claim)()
    if job:
        async_to_sync(worker.execute)(job)
    turn = Turn.objects.get(pk=key)
    assert turn.status in ("failed", "stopped") and not turn.usage
