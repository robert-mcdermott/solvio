import json

import pytest
from asgiref.sync import async_to_sync
from django.test import Client

from solvio import agent, worker
from solvio.models import Bookmark, Conversation, Paper, Project, Turn

pytestmark = pytest.mark.django_db(transaction=True)
JSON = "application/json"
ITEM = {
    "title": "<i>Example</i> study",
    "abstract": "The selected text.",
    "DOI": "https://doi.org/10.1234/Abc",
    "author": [{"family": "Lee", "given": "Alex"}, {"literal": "Group"}],
    "issued": {"date-parts": [[2024, 4, 1]]},
    "container-title": "Test Journal",
    "URL": "javascript:alert(1)",
}


def post(client, path, **data):
    return client.post("/api/" + path, data, content_type=JSON)


def create(client, title="Evidence"):
    response = post(client, "projects", title=title)
    assert response.status_code == 201
    return response.json()["id"]


def path(pid):
    return "/api/projects/" + pid


def paper(client, pid, **data):
    return client.post(path(pid) + "/papers", data, content_type=JSON)


def save(client, pid, revision=1, **data):
    return client.patch(path(pid), {"revision": revision, **data}, content_type=JSON)


def test_private_project_access(client, settings):
    pid = create(client)
    assert paper(client, pid, items=[ITEM]).status_code == 200
    pk = client.get(path(pid)).json()["papers"][0]["id"]
    other = Client()
    theirs = create(other)
    ws = other.get("/api/workspace").json()
    assert ws["projects"] == [{"id": theirs, "title": "Evidence"}]
    assert other.get(path(pid)).status_code == 404
    assert save(other, pid, title="Mine").status_code == 404
    assert other.delete(path(pid)).status_code == 404
    assert paper(other, pid, items=[ITEM]).status_code == 404
    assert other.delete(path(theirs) + "/papers/" + pk).status_code == 404
    assert post(other, "chat", question="Hi", project=pid).status_code == 404
    assert (
        post(
            other, "chat", question="Hi", project=theirs, mode="collection", papers=[pk]
        ).status_code
        == 404
    )
    assert not Conversation.objects.exists()
    assert Paper.objects.count() == 1
    settings.GUESTS = False
    assert client.get(path(pid)).status_code == 404
    assert client.get("/api/workspace").json()["projects"] == []
    assert post(Client(), "projects", title="x").status_code == 401


def test_upgrade_revision_and_validation(client):
    assert post(Client(enforce_csrf_checks=True), "projects", title="x").status_code == 403
    assert post(client, "projects", title=" ").status_code == 400
    assert not Project.objects.exists()
    pid = create(client)
    assert save(client, pid, notes="a" * 20001).status_code == 400
    assert save(client, pid, instructions="a" * 2001).status_code == 400
    assert save(client, pid, notes="a\0b").status_code == 400
    assert save(client, pid, notes="Draft").json()["revision"] == 2
    assert save(client, pid, notes="Overwrite").status_code == 409
    assert (
        post(
            client, "account/register", username="reader", password="abcde1234567890abcdefg"
        ).status_code
        == 200
    )
    assert client.get(path(pid)).json()["notes"] == "Draft"
    assert "Draft" not in client.get("/api/workspace").content.decode()


def test_zotero_duplicate_and_untrusted_fields(client):
    pid = create(client)
    result = paper(
        client,
        pid,
        items=[
            ITEM,
            dict(ITEM, DOI="10.1234/abc"),
            {"title": "Record", "DOI": "javascript:test", "URL": "https://invalid.example"},
        ],
    )
    assert result.json() == {"added": 2, "duplicates": 1}
    assert paper(client, pid, items=[ITEM]).json()["added"] == 0
    sources = {s["source"]["title"]: s["source"] for s in client.get(path(pid)).json()["papers"]}
    assert sources["Example study"]["url"] == "https://doi.org/10.1234/Abc"
    assert sources["Example study"]["detail"] == "Test Journal · 2024"
    assert sources["Example study"]["authors"] == "Alex Lee, Group"
    assert not sources["Record"]["url"]
    assert not sources["Record"]["excerpt"]


@pytest.mark.parametrize(
    "payload",
    [
        {"items": [ITEM, {"title": None}]},
        {"items": [ITEM] * 101},
        {"items": [{"title": "<b></b>"}]},
        {"items": [{"title": "a" * 300000}]},
        {"document": {"name": "binary.exe", "text": "hi"}},
        {"document": {"name": "file.md", "text": " "}},
        {"document": {"name": "file.md", "text": "x" * 40001}},
    ],
)
def test_bad_import_is_atomic(client, payload):
    pid = create(client)
    assert paper(client, pid, **payload).status_code == 400
    assert not Paper.objects.exists()


def test_bookmark_copy_uses_owner(client):
    pid = create(client)
    other = Client()
    theirs = create(other)
    paper(client, pid, items=[ITEM])
    source = Paper.objects.get().source
    Bookmark.objects.create(
        owner=Project.objects.get(pk=pid).owner, key=source["key"], source=source
    )
    assert paper(other, theirs, bookmark=source["key"]).status_code == 404
    assert paper(client, pid, bookmark=source["key"]).json()["duplicates"] == 1
    second = create(client)
    assert paper(client, second, bookmark=source["key"]).json()["added"] == 1
    Bookmark.objects.all().delete()
    assert Paper.objects.count() == 2


def test_collection_snapshot_and_consent(client, monkeypatch):
    pid = create(client)
    save(client, pid, instructions="Keep short", notes="Hidden notes")
    paper(client, pid, items=[ITEM, {"title": "Excluded"}])
    paper(client, pid, document={"name": "public.txt", "text": "User-supplied excerpt"})
    docs = {p["source"]["title"]: p["id"] for p in client.get(path(pid)).json()["papers"]}
    ids = [docs["Example study"], docs["public.txt"]]

    def ask(**kwargs):
        return post(client, "chat", project=pid, question="Read these", **kwargs)

    assert ask(mode="chat", context=["notes"], revision=1).status_code == 409
    assert ask(mode="research", context=["notes"], revision=2).status_code == 400
    assert ask(mode="papers", papers=ids).status_code == 400
    assert ask(mode="collection", papers=ids * 2).status_code == 400
    assert ask(mode="collection", papers=[]).status_code == 400
    run = ask(mode="collection", papers=ids, context=["instructions"], revision=2).json()
    save(client, pid, 2, instructions="New version")
    assert client.delete(path(pid) + "/papers/" + ids[0]).status_code == 200
    messages = []

    async def generate(system, dialogue, **options):
        messages.append(dialogue)
        yield "Short answer [1]"

    async def fail(*args):
        pytest.fail("Collection mode attempted an external lookup")

    monkeypatch.setattr(agent, "generate", generate)
    monkeypatch.setattr(agent, "prepare", fail)
    monkeypatch.setattr(agent, "collect", fail)
    async_to_sync(worker.execute)(Turn.objects.get(pk=run["id"]))
    payload = json.loads(messages[0][-1]["content"])
    assert payload["project"] == {"instructions": "Keep short"}
    assert [r["excerpt"] for r in payload["records"]] == [
        "The selected text.",
        "User-supplied excerpt",
    ]
    assert Turn.objects.get().status == "complete"
    follow = ask(mode="chat", thread=run["thread"]).json()
    async_to_sync(worker.execute)(Turn.objects.get(pk=follow["id"]))
    assert len(messages[1]) == 1
    assert "project" not in json.loads(messages[1][0]["content"])
    assert not json.loads(messages[1][0]["content"])["records"]
    assert client.delete(path(pid)).status_code == 200
    assert not Paper.objects.exists()
    assert Conversation.objects.get().project_id is None
    original = client.get("/api/conversations/" + run["thread"]).json()["turns"][0]
    assert original["sources"][0]["title"] == "Example study"
    assert original["project_context"] == {"instructions": "Keep short"}


def test_move_chat_and_stale_tab(client):
    pid = create(client)
    foreign = create(Client())
    run = post(client, "chat", question="Hello", mode="chat").json()
    Turn.objects.update(status="complete", answer="Question answered")
    url = "/api/conversations/" + run["thread"]
    assert client.patch(url, {"project": foreign}, content_type=JSON).status_code == 404
    assert client.patch(url, {"project": pid}, content_type=JSON).status_code == 200
    assert client.get("/api/workspace").json()["threads"][0]["project_id"] == pid
    assert post(client, "chat", question="stale", thread=run["thread"]).status_code == 409
    assert client.patch(url, {"project": None}, content_type=JSON).status_code == 200
    assert Conversation.objects.get().project_id is None


def test_notes_isolate_earlier_public_history(client, monkeypatch):
    pid = create(client)
    save(client, pid, notes="Synthetic notes", instructions="Excluded instructions")
    paper(client, pid, items=[ITEM])
    assert client.get(path(pid) + "?library=0").json()["papers"] == []
    run = post(client, "chat", question="Older exchange", project=pid, mode="research").json()
    Turn.objects.update(
        status="complete", answer="Public answer [1]", sources=[Paper.objects.get().source]
    )
    messages = []

    async def capture(system, dialogue, **kwargs):
        messages.append(dialogue)
        yield "Response"

    monkeypatch.setattr(agent, "generate", capture)
    for extra in ({"revision": 2, "context": ["notes"]}, {}):
        queued = post(
            client,
            "chat",
            thread=run["thread"],
            project=pid,
            question="What is missing?",
            mode="chat",
            **extra,
        ).json()
        async_to_sync(worker.execute)(Turn.objects.get(pk=queued["id"]))
    assert [len(m) for m in messages] == [1, 1]
    assert json.loads(messages[0][0]["content"])["project"] == {"notes": "Synthetic notes"}
    assert "project" not in json.loads(messages[1][0]["content"])


def test_large_selection_and_missing_record_rejected(client):
    pid = create(client)
    for letter in ("a", "b"):
        assert (
            paper(
                client, pid, document={"name": letter + ".txt", "text": letter * 40000}
            ).status_code
            == 200
        )
    ids = [p["id"] for p in client.get(path(pid)).json()["papers"]]
    payload = {"question": "Read", "mode": "collection", "papers": ids, "project": pid}
    assert post(client, "chat", **payload).status_code == 400
    client.delete(path(pid) + "/papers/" + ids[0])
    assert post(client, "chat", **payload).status_code == 404
    assert not Turn.objects.exists()
    assert not Conversation.objects.exists()
