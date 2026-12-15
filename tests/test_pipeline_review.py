import json
from datetime import timedelta

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone

from deploy.nextflow import spec
from solvio import pipeline_review, worker
from solvio.labs import policy_for
from solvio.models import Lab, Membership, Project, ProjectRestriction, Turn

pytestmark = pytest.mark.django_db


def post(client, pipeline, **extra):
    return client.post(
        "/api/chat",
        {"question": "/pipeline", "mode": "chat", "pipeline": pipeline, **extra},
        content_type="application/json",
    )


def complete(response):
    assert response.status_code == 202, response.content
    item = Turn.objects.get(pk=response.json()["id"])
    assert item.plan["pipelineReview"] == response.json()["pipelineReview"]
    assert item.plan["savedAnalysis"]
    async_to_sync(worker.execute)(item)
    item.refresh_from_db()
    assert item.status == "complete" and not item.usage and not item.tools and not item.answer
    return item


def decide(item, action="approve"):
    return {
        "action": action,
        "digest": item.plan["pipelineReview"]["digest"],
        "proposal": str(item.pk),
    }


@pytest.fixture
def team(client):
    owner = User.objects.create_user("lead")
    lab = Lab.objects.create(owner=owner, name="Study group", policy=policy_for({"default": []}))
    editor = User.objects.create_user("editor")
    membership = Membership.objects.create(lab=lab, user=editor, role="editor")
    project = Project.objects.create(owner=owner, lab=lab, title="Outcomes")
    client.force_login(editor)
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    return project, membership


@pytest.mark.parametrize("choice", ["approve", "decline"])
def test_saved_review_round_trip(client, team, choice, monkeypatch):
    project, _ = team
    monkeypatch.setattr(worker, "stream_job", lambda *args: pytest.fail("Unexpected model call"))
    assert client.get("/api/workspace").json()["pipelineReview"]
    item = complete(post(client, {"action": "preview"}, project=str(project.pk)))
    review = item.plan["pipelineReview"]
    plan = review["spec"]
    assert review["digest"] == pipeline_review.fingerprint(plan)
    assert plan["execution"] == "review-only" and plan["synthetic"]
    assert plan["input"]["sha256"] == spec.TABLE
    assert plan["input"]["included"] == 14 and plan["input"]["missing"] == 2
    assert plan["software"]["Slurm"] == spec.SLURM_VERSION
    assert [step["output"] for step in plan["steps"]] == [
        "rows.json",
        "estimate.json",
        "figure.png",
    ]
    assert plan["sources"]["nextflow/main.nf"] == spec.sha((spec.HERE / "main.nf").read_bytes())
    assert "https://" not in json.dumps(plan)
    where = {"thread": str(item.thread_id), "project": str(project.pk)}
    assert post(client, decide(item) | {"digest": "f" * 64}, **where).status_code == 409
    result = complete(post(client, decide(item, choice), **where))
    assert result.plan["pipelineReview"] == decide(item, choice)
    assert post(client, decide(item), **where).status_code == 409
    turns = client.get("/api/conversations/" + where["thread"]).json()["turns"]
    assert [t["plan"] for t in turns] == [item.plan, result.plan]
    assert async_to_sync(worker.previous_turns)(result) == []
    events = project.lab.events.filter(action="Pipeline review recorded")
    assert {e.detail["decision"] for e in events} == {"preview", choice}
    assert all("spec" not in event.detail for event in events)


@pytest.mark.parametrize(
    "extra",
    [
        {"pipeline": {"action": "run"}},
        {"pipeline": {"action": "preview", "command": "nextflow run"}},
        {"pipeline": {"action": "preview", "params": {"input": "custom.csv"}}},
        {"mode": "research"},
        {"tools": ["PubMed"]},
        {"attachment": {"name": "data.csv", "text": "sample"}},
        {"fresh": True},
        {"scatter": True},
    ],
)
def test_no_arbitrary_parameters_or_other_context(client, extra):
    client.force_login(User.objects.create_user("researcher"))
    assert post(client, **({"pipeline": {"action": "preview"}} | extra)).status_code == 400
    assert not Turn.objects.exists()


@pytest.mark.parametrize(
    "change", ["source", "expiry", "stored", "project", "other chat", "other user", "newer turn"]
)
def test_reject_stale_or_misdirected_approval(client, monkeypatch, change):
    user = User.objects.create_user("researcher")
    client.force_login(user)
    item = complete(post(client, {"action": "preview"}))
    decision = decide(item)
    where = {"thread": str(item.thread_id)}
    if change == "source":
        old = spec.scheduler_sources()
        monkeypatch.setattr(spec, "scheduler_sources", lambda: old | {"cluster.py": b"changed"})
    elif change == "expiry":
        future = timezone.now() + timedelta(minutes=31)
        monkeypatch.setattr(timezone, "now", lambda: future)
    elif change == "stored":
        item.plan["pipelineReview"]["spec"]["method"]["seed"] = 100
        item.save(update_fields=["plan"])
    elif change == "project":
        project = Project.objects.create(owner=user)
        item.thread.project = project
        item.thread.save()
        where["project"] = str(project.pk)
    elif change == "other chat":
        other = complete(post(client, {"action": "preview"}))
        where["thread"] = str(other.thread_id)
    elif change == "other user":
        client.force_login(User.objects.create_user("outsider"))
    elif change == "newer turn":
        complete(post(client, {"action": "preview"}, **where))
    assert post(client, decision, **where).status_code == (404 if change == "other user" else 409)
    assert not Turn.objects.filter(plan__pipelineReview__action="approve").exists()


def test_scope_rechecked_for_new_reviews_and_at_decision(client, team, settings):
    project, membership = team
    request = {"project": str(project.pk)}
    assert post(client, {"action": "preview"}).status_code == 403
    preview = complete(post(client, {"action": "preview"}, **request))
    request["thread"] = str(preview.thread_id)
    project.revision += 1
    project.save()
    assert post(client, decide(preview), **request).status_code == 409
    membership.role = "reader"
    membership.save()
    assert not client.get("/api/workspace").json()["pipelineReview"]
    assert post(client, decide(preview), **request).status_code == 403
    membership.role = "editor"
    membership.save()
    ProjectRestriction.objects.create(lab=project.lab, project_id=project.pk)
    assert post(client, decide(preview), **request).status_code == 404
    assert post(Client(), {"action": "preview"}).status_code == 401
    guest = Client()
    guest.force_login(User.objects.create_user("guest-user"))
    assert post(guest, {"action": "preview"}).status_code == 403
    settings.PRODUCTION = True
    client.defaults.clear()
    assert post(client, {"action": "preview"}).status_code == 403
    assert not client.get("/api/workspace").json()["pipelineReview"]
