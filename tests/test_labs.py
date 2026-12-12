import json
from uuid import uuid4

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.test import Client

from solvio import worker
from solvio.catalog import make_route
from solvio.models import Bookmark, Lab, Membership, Turn
from solvio.runtime import snapshot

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
    assert access(owner, pid, ["reader"]).status_code == 200
    assert not read(key, moved["id"], True, lab)
    assert editor.get(url).status_code == 404
    assert chat(editor, thread=moved["thread"]).status_code == 404
    assert [t["id"] for t in workspace(editor)["threads"]] == [unrelated["thread"]]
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
