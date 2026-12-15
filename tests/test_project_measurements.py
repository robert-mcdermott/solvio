import asyncio
import json

import httpx
import pytest
from asgiref.sync import async_to_sync, sync_to_async
from django.contrib.auth.models import User
from django.test import Client

from deploy.nextflow.runner import serial_service
from solvio import project_measurements as workflow
from solvio import worker
from solvio.labs import policy_for
from solvio.measurement_contract import Measurements, Offer, Submission, method
from solvio.models import (
    ArtifactRevision,
    Lab,
    Membership,
    PipelineExecutionPolicy,
    Project,
    RunnerEvent,
    Turn,
)
from solvio.visit_contract import digest

pytestmark = pytest.mark.django_db


def profile():
    return Offer(image="a" * 64, reference="b" * 64, instance="1" * 32, digest=method(), capacity=3)


@pytest.fixture
def project(client, settings, monkeypatch):
    owner = User.objects.create_user("researcher")
    client.force_login(owner)
    client.defaults["HTTP_HOST"] = "localhost"
    settings.MEASUREMENT_USER_ID = str(owner.pk)
    settings.MEASUREMENT_LAB_ID = ""
    monkeypatch.setattr(workflow, "offer", profile)
    return Project.objects.create(owner=owner, title="Outcomes")


def path(project):
    return f"/api/projects/{project.pk}/artifacts"


def save(client, project, values=(4, None, 8), unit="points", **extra):
    return client.post(
        path(project),
        {
            "kind": "measurement",
            "title": "Week 8",
            "data": {"column": "Score", "unit": unit, "values": values},
            **extra,
        },
        content_type="application/json",
    )


def chat(client, project, pipeline, thread=None):
    return client.post(
        "/api/chat",
        {
            "question": "/workflow",
            "mode": "chat",
            "project": str(project.pk),
            "thread": thread,
            "pipeline": pipeline,
        },
        content_type="application/json",
    )


def finish(response, status="complete"):
    assert response.status_code == 202, response.content
    turn = Turn.objects.get(pk=response.json()["id"])
    async_to_sync(worker.execute)(turn)
    turn.refresh_from_db()
    assert turn.status == status, turn.notice
    assert not turn.usage and not turn.answer and not turn.tools
    return turn


def review(client, project):
    key = save(client, project).json()["id"]
    item = finish(chat(client, project, {"action": "measure", "artifact": key}))
    plan = item.plan["pipelineReview"]
    assert plan["spec"]["included"] == 2 and plan["spec"]["excluded"] == 1
    assert "values" not in json.dumps(plan)
    return str(item.thread_id), {
        "action": "runMean",
        "after": str(item.pk),
        "digest": plan["digest"],
    }


def test_versions_access_and_reuse(client, project):
    first = save(client, project).json()["id"]
    assert save(client, project, parent=first, unit="days").status_code == 409
    second = save(client, project, [3, 4], parent=first).json()
    assert second["version"] == 2
    assert save(client, project, parent=first).status_code == 409
    endpoint = path(project) + "/" + first
    assert client.get(endpoint).json()["values"] == [4, None, 8]
    outsider = Client(HTTP_HOST="localhost")
    outsider.force_login(User.objects.create_user("elsewhere"))
    assert outsider.get(endpoint).status_code == 404
    assert save(outsider, project).status_code == 404
    assert client.delete(endpoint).status_code == 409
    assert client.delete(path(project) + "/" + second["id"]).status_code == 200
    assert not project.artifacts.exists()


def test_reject_bad_input(client, project, settings):
    for values in ([1, None], [True, 2], ["3", 4], [4, 1e13], [4, 1e-16], [4] * 2001):
        assert save(client, project, values).status_code == 400
    assert save(client, project, command="other").status_code == 400
    assert save(client, project, unit=" ").status_code == 400
    client.defaults["REMOTE_ADDR"] = "192.0.2.1"
    assert save(client, project).status_code == 403
    client.defaults["REMOTE_ADDR"] = "127.0.0.1"
    settings.PRODUCTION = True
    assert save(client, project).status_code == 403
    assert not project.artifacts.exists()


def test_lab_owner_starts_series_editor_can_reuse(client, project, settings):
    owner = User.objects.create_user("lead")
    lab = Lab.objects.create(owner=owner, name="Study", policy=policy_for({"default": []}))
    member = Membership.objects.create(lab=lab, user=project.owner, role="editor")
    team = Project.objects.create(owner=owner, lab=lab, title="Cohort")
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    assert save(client, team).status_code == 403
    lead = Client(HTTP_HOST="localhost", HTTP_X_SOLVIO_LAB=str(lab.pk))
    lead.force_login(owner)
    key = save(lead, team).json()["id"]
    assert save(client, team, parent=key).status_code == 201
    action = {"action": "measure", "artifact": key}
    assert finish(chat(client, team, action)).plan["pipelineReview"]["availability"] == "disabled"
    settings.MEASUREMENT_LAB_ID = str(lab.pk)
    assert finish(chat(client, team, action)).plan["pipelineReview"]["availability"] == "ready"
    member.role = "reader"
    member.save()
    assert chat(client, team, action).status_code == 403


def test_each_run_requires_review_of_exact_input(client, project, monkeypatch):
    thread, action = review(client, project)
    assert chat(client, project, {**action, "digest": "0" * 64}, thread).status_code == 409
    assert chat(client, project, action).status_code == 409
    calls = []

    async def dispatch(plan, data, update):
        calls.append(data.values)
        return {"tasks": 2, "estimate": 6}

    monkeypatch.setattr(workflow, "dispatch", dispatch)
    turn = finish(chat(client, project, action, thread))
    assert turn.plan["pipelineReview"]["result"]["estimate"] == 6
    assert calls == [[4, None, 8]]
    assert chat(client, project, action, thread).status_code == 409
    event = RunnerEvent.objects.get(outcome="verified")
    assert event.runner == "measurement" and event.tasks == 2


@pytest.mark.parametrize(
    "change", ["account", "policy", "project", "runner", "deleted", "corrupt", "expired"]
)
def test_review_invalidated(client, project, change, settings, monkeypatch):
    thread, action = review(client, project)
    if change == "account":
        settings.MEASUREMENT_USER_ID = ""
    elif change == "policy":
        PipelineExecutionPolicy.objects.update(project_paused=True)
    elif change == "project":
        project.revision += 1
        project.save()
    elif change == "runner":
        monkeypatch.setattr(workflow, "offer", lambda: profile().model_copy(update={"attempt": 2}))
    elif change == "deleted":
        project.artifacts.all().delete()
    elif change == "expired":
        now = workflow.timezone.now()
        monkeypatch.setattr(workflow.timezone, "now", lambda: now + workflow.timedelta(minutes=31))
    else:
        project.artifacts.update(report="{}")
    assert chat(client, project, action, thread).status_code == 409
    assert not Turn.objects.filter(status="running").exists()


@pytest.mark.parametrize("before", [True, False])
def test_recheck_input_at_dispatch_and_return(client, project, monkeypatch, before):
    thread, action = review(client, project)
    queued = chat(client, project, action, thread)

    async def dispatch(plan, data, update):
        assert not before
        await sync_to_async(ArtifactRevision.objects.all().delete)()
        return {"tasks": 2, "estimate": 6}

    monkeypatch.setattr(workflow, "dispatch", dispatch)
    if before:
        project.artifacts.all().delete()
    assert "result" not in finish(queued, "stopped").plan["pipelineReview"]


def test_ticket_rejected_before_consumption_and_cannot_be_replayed():
    async def stream(offer, ticket):
        yield b"ok"

    current = profile()
    values = Measurements(values=[1, None, 2])
    ticket = Submission(
        values=values.values,
        input=digest(values.data()),
        profile=current.verify(method()),
        digest=current.digest,
    )

    async def attempt():
        transport = httpx.ASGITransport(app=serial_service(current, 3, Submission, stream))
        async with httpx.AsyncClient(transport=transport, base_url="http://runner") as service:
            altered = await service.post("/", json={**ticket.model_dump(), "values": [4, None, 2]})
            assert altered.status_code == 422
            assert (await service.post("/", json=ticket.model_dump())).text == "ok"
            assert (await service.post("/", json=ticket.model_dump())).status_code == 409
            assert (await service.get("/")).json()["attempt"] == 2

    asyncio.run(attempt())
