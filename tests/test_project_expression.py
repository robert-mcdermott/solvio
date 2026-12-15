"""Project results never carry the author's private chat into a colleague's context."""

import hashlib
import json

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.test import Client

from solvio import agent, expression_results, worker
from solvio.labs import PROJECT_EXPORT, policy_for
from solvio.models import ArtifactRevision, Lab, Membership, Project, ProjectRestriction, Turn

pytestmark = pytest.mark.django_db(transaction=True)


def post(client, path="/api/chat", **fields):
    if path == "/api/chat":
        fields = {"mode": "chat", "question": "Discuss this gene", **fields}
    return client.post(path, fields, content_type="application/json")


def finish(response, status="complete"):
    assert response.status_code == 202, response.content[:180]
    item = Turn.objects.get(pk=response.json()["id"])
    async_to_sync(worker.execute)(item)
    item.refresh_from_db()
    assert item.status == status, item.notice
    return item


@pytest.fixture
def team(settings, tmp_path, monkeypatch):
    settings.EXPRESSION_EXAMPLE = ""
    settings.LOCAL = tmp_path
    owner, editor, reader = [User.objects.create_user(k) for k in ("owner", "editor", "reader")]
    lab = Lab.objects.create(owner=owner, name="Study", policy=policy_for({"default": []}))
    Membership.objects.create(lab=lab, user=editor, role="editor")
    membership = Membership.objects.create(lab=lab, user=reader, role="reader")
    project = Project.objects.create(owner=owner, lab=lab, title="Study")
    clients = []
    for user in (owner, editor, reader):
        c = Client(HTTP_X_SOLVIO_LAB=str(lab.pk))
        c.force_login(user)
        clients.append(c)
    calls = []

    async def collect(system, messages, **kw):
        calls.append(messages)
        yield "Simulated gene."

    monkeypatch.setattr(agent, "generate", collect)
    return project, membership, *clients, calls


@pytest.fixture
def shared(team):
    project, _, _, editor, reader, _ = team
    pid = str(project.pk)
    turn = finish(
        post(
            editor,
            project=pid,
            expressionResult={"comparison": "reverse", "digest": expression_results.DIGEST},
        )
    )
    turn.thread.title = "private question"
    turn.thread.save()
    url = f"/api/projects/{pid}/artifacts"
    payload = {"kind": "pipelineResult", "turn": str(turn.pk)}
    result = post(editor, url, **payload)
    assert result.status_code == 201, result.content[:180]
    artifact = result.json()["id"]
    path = url + "/" + artifact
    data = reader.get(path).json()
    assert data["snapshot"] == turn.attachment
    ref = {"kind": "expression", "artifact": artifact, "manifest": data["manifest"]}
    return turn, url, path, ref, payload


def test_access_exports_and_private_chat(team, shared):
    project, member, owner, editor, reader, calls = team
    source, url, path, ref, payload = shared
    assert reader.get("/api/conversations/" + str(source.thread_id)).status_code == 404
    assert post(reader, url, **payload).status_code == 403
    assert post(owner, url, **payload).status_code == 404
    assert post(editor, url, **payload, attachment=source.attachment).status_code == 400
    assert post(editor, url, **payload).json()["id"] == ref["artifact"]
    assert project.artifacts.count() == 1
    assert editor.delete(path).status_code == 403
    assert reader.delete(path).status_code == 403
    assert Client().get(path).status_code == 404
    assert b"private question" not in reader.get(path).content
    for fmt in ("svg", "json", "tsv"):
        response = reader.get(path, {"manifest": ref["manifest"], "download": fmt})
        assert response.status_code == 200 and response["Cache-Control"] == "no-store"
        assert reader.get(path, {"manifest": "0" * 64, "download": fmt}).status_code == 409
        if fmt == "svg":
            assert len(response.json()["snapshot"]["figure"]["genes"]) == 600
        elif fmt == "json":
            assert hashlib.sha256(response.content).hexdigest() == expression_results.DIGEST
        else:
            assert (
                response.content
                == (expression_results.ROOT / "reverse_study.limma.results.tsv").read_bytes()
            )
    assert project.lab.events.filter(action=PROJECT_EXPORT).count() == 3
    assert not calls
    member.delete()
    for fmt in ("svg", "json", "tsv"):
        assert reader.get(path, {"download": fmt}).status_code == 404
    assert reader.get(path).status_code == 404


def test_reference_followups_and_withdrawal(team, shared):
    project, _, owner, editor, reader, calls = team
    source, url, path, ref, payload = shared
    pid = str(project.pk)
    saved = finish(post(reader, project=pid, recoveredRef=ref))
    assert not calls and not saved.attachment
    assert "Luminal vs Basal" in saved.question
    assert str(source.thread_id) not in str(saved.plan)
    fields = dict(project=pid, thread=str(saved.thread_id), analysisRef=str(saved.pk))
    assert post(reader, **fields, analysisFocus=600).status_code == 409
    assert post(reader, **fields, fresh=True).status_code == 400
    index = next(
        i for i, x in enumerate(source.attachment["figure"]["genes"]) if x["name"] == "KRT5"
    )
    reply = finish(post(reader, **fields, analysisFocus=index))
    assert not reply.attachment and not reply.project_context
    context = json.loads(calls[-1][-1]["content"])["recoveredAnalysis"]
    assert context["selection"]["label"] == "KRT5" and "-3.839" in context["selection"]["detail"]
    assert "Synthetic" in context["text"] and "GATA3" not in str(calls[-1])
    assert "pipelineResult" not in str(calls[-1])
    finish(post(reader, **fields, analysisFocus=0))
    assert len(calls[-1]) == 1
    finish(post(reader, **fields))
    assert (
        len(calls[-1]) == 1
        and "selection" not in json.loads(calls[-1][-1]["content"])["recoveredAnalysis"]
    )
    transcript = reader.get("/api/conversations/" + str(saved.thread_id)).content
    assert b"genes" not in transcript and b"pipelineResult" not in transcript
    assert owner.delete(path).status_code == 200
    assert reader.get(path).status_code == 404
    assert post(reader, **fields).status_code == 409
    assert post(editor, url, **payload).json()["id"] != ref["artifact"]
    assert post(reader, project=pid, recoveredRef=ref).status_code == 409


def test_cross_project_and_tamper(team, shared):
    project, _, _, editor, reader, _ = team
    source, url, path, ref, payload = shared
    other = Project.objects.create(owner=project.owner, lab=project.lab)
    assert post(reader, project=str(other.pk), recoveredRef=ref).status_code == 409
    assert post(editor, f"/api/projects/{other.pk}/artifacts", **payload).status_code == 409
    assert (
        post(
            reader,
            project=str(project.pk),
            recoveredRef={k: v for k, v in ref.items() if k != "kind"},
        ).status_code
        == 409
    )
    source.attachment["figure"]["genes"][0]["effect"] = 50
    source.save()
    assert post(editor, url, **payload).status_code == 409
    ArtifactRevision.objects.filter(pk=ref["artifact"]).update(table=b"changed")
    assert reader.get(path, {"download": "tsv"}).status_code == 409
    ArtifactRevision.objects.filter(pk=ref["artifact"]).update(report="changed")
    assert reader.get(path).status_code == 409


@pytest.mark.parametrize("change", ["revoke", "restrict", "delete", "move", "damage"])
def test_recheck_before_inference(team, shared, change):
    project, member, _, _, reader, calls = team
    _, _, path, ref, _ = shared
    saved = finish(post(reader, project=str(project.pk), recoveredRef=ref))
    queued = post(
        reader,
        project=str(project.pk),
        thread=str(saved.thread_id),
        analysisRef=str(saved.pk),
        analysisFocus=0,
    )
    if change == "revoke":
        member.delete()
    if change == "restrict":
        ProjectRestriction.objects.create(lab=project.lab, project_id=project.pk)
        assert reader.get(path, {"download": "json"}).status_code == 404
    if change == "delete":
        project.artifacts.all().delete()
    if change == "move":
        saved.thread.project = None
        saved.thread.save()
    if change == "damage":
        project.artifacts.update(report="changed")
    stopped = finish(queued, "stopped")
    assert not calls and not stopped.usage


def test_personal_copy_survives_source_deletion_and_stays_private(team):
    project, _, _, editor, reader, calls = team
    author = User.objects.get(username="editor")
    personal = Project.objects.create(owner=author, title="Private analysis")
    client = Client()
    client.force_login(author)
    source = finish(
        post(
            client,
            expressionResult={"comparison": "forward", "digest": expression_results.DIGEST},
        )
    )
    payload = {"kind": "pipelineResult", "turn": str(source.pk)}
    url = f"/api/projects/{personal.pk}/artifacts"
    assert post(editor, f"/api/projects/{project.pk}/artifacts", **payload).status_code == 404
    result = post(client, url, **payload)
    assert result.status_code == 201
    path = url + "/" + result.json()["id"]
    source.thread.delete()
    assert client.get(path).json()["snapshot"] == source.attachment
    assert reader.get(path).status_code == 404
    assert editor.get(path).status_code == 404
    assert client.delete(path).status_code == 200
    assert not calls
