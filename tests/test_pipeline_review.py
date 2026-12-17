import asyncio
import base64
import io
import json
import uuid
from datetime import timedelta

import httpx
import pytest
from asgiref.sync import async_to_sync, sync_to_async
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone
from PIL import Image

from deploy.nextflow import check, runner, spec
from solvio import pipeline_review, worker
from solvio.labs import policy_for
from solvio.models import (
    Lab,
    Membership,
    PipelineExecutionPolicy,
    Project,
    ProjectRestriction,
    RunnerEvent,
    Turn,
)
from solvio.pipeline_contract import Profile, fingerprint, manifest
from solvio.podman_limits import SLURM_LIMITS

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


@pytest.fixture
def pilot(client, settings, monkeypatch):
    client.defaults["HTTP_HOST"] = "localhost"
    user = User.objects.create_user("pilot")
    client.force_login(user)
    settings.NEXTFLOW_PILOT_USER_ID = str(user.pk)
    profile = Profile(
        instance="1" * 32,
        digest=fingerprint(manifest()),
        architecture="aarch64",
        image="a" * 64,
        workflow="b" * 64,
        reference="c" * 64,
        limits=SLURM_LIMITS,
    )
    monkeypatch.setattr(pipeline_review, "offer", lambda: profile)
    return profile


def approved(client, profile):
    item = complete(post(client, {"action": "preview"}))
    where = {"thread": str(item.thread_id)}
    approval = complete(post(client, decide(item), **where))
    identity = profile.verify(profile.digest)
    assert approval.plan["pipelineReview"]["profile"] == identity
    return {
        "action": "launch",
        "digest": profile.digest,
        "approval": str(approval.pk),
        "profile": identity,
    }, where


@pytest.mark.parametrize(
    "change",
    [
        "account",
        "host",
        "profile",
        "image",
        "limits",
        "approval",
        "unavailable",
        "expired",
        "newer",
        "source",
    ],
)
def test_reject_changed_launch(client, pilot, settings, monkeypatch, change):
    action, where = approved(client, pilot)
    if change == "account":
        settings.NEXTFLOW_PILOT_USER_ID = "different"
    elif change == "host":
        client.defaults["REMOTE_ADDR"] = "192.0.2.1"
    elif change in ("profile", "approval"):
        action[change] = "f" * 64 if change == "profile" else str(uuid.uuid4())
    elif change == "image":
        pilot.image = "f" * 64
    elif change == "limits":
        pilot.limits = ["--cpus=2"]
    elif change == "unavailable":
        monkeypatch.setattr(pipeline_review, "offer", lambda: None)
    elif change == "expired":
        now = timezone.now() + timedelta(minutes=31)
        monkeypatch.setattr(timezone, "now", lambda: now)
    elif change == "newer":
        complete(post(client, {"action": "preview"}, **where))
    elif change == "source":
        monkeypatch.setattr(pipeline_review, "manifest", lambda: {"changed": True})
    assert post(client, action, **where).status_code == 409
    assert not Turn.objects.filter(plan__pipelineReview__action="launch").exists()
    expected = {
        "account": "disabled",
        "host": "disabled",
        "unavailable": "offline",
        "approval": "stale",
        "newer": "stale",
        "expired": "expired",
    }.get(change, "changed")
    assert RunnerEvent.objects.get(outcome="blocked").reason == expected


@pytest.mark.parametrize("change", ["disabled", "expired", "stopped", "paused"])
def test_worker_rechecks_before_contacting_runner(client, pilot, settings, monkeypatch, change):
    action, where = approved(client, pilot)
    turn = Turn.objects.get(pk=post(client, action, **where).json()["id"])
    if change == "paused":
        policy = PipelineExecutionPolicy.current()
        policy.personal_limit = 0
        policy.save()
    elif change == "disabled":
        settings.NEXTFLOW_PILOT_USER_ID = ""
    elif change == "expired":
        now = timezone.now() + timedelta(minutes=31)
        monkeypatch.setattr(timezone, "now", lambda: now)
    elif change == "stopped":
        Turn.objects.filter(pk=turn.pk).update(status="stopped")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: pytest.fail("Runner contacted"))
    async_to_sync(worker.execute)(turn)
    turn.refresh_from_db()
    if change == "paused":
        assert RunnerEvent.objects.filter(outcome="blocked", reason="paused").exists()
    assert turn.status in ("stopped", "failed")
    assert "result" not in turn.plan["pipelineReview"]


def fixture_output(profile):
    stream = io.BytesIO()
    Image.new("RGB", (1800, 900)).save(stream, "PNG")
    return {
        **check.EXPECTED,
        "histogram": base64.b64encode(stream.getvalue()).decode(),
        "sha256": spec.sha(stream.getvalue()),
        "jobs": ["2", "3", "4", "5"],
        "session": str(uuid.uuid4()),
        "profile": fingerprint(profile.model_dump()),
    }


@pytest.mark.parametrize("change", ["none", "sha256", "jobs", "estimate", "profile", "truncated"])
def test_launch_once_and_verify_stream(client, pilot, monkeypatch, change):
    action, where = approved(client, pilot)
    output = fixture_output(pilot)
    output["usage"] = {"cpu_ms": 12853, "peak_mib": 324}
    calls = []

    async def simulated(profile, engine):
        calls.append(profile.image)
        for stage in pipeline_review.STAGES:
            yield (json.dumps({"stage": stage}) + "\n").encode()
        if change == "truncated":
            return
        if change != "none":
            output[change] = {"jobs": ["1"] * 4, "estimate": 42.0}.get(change, "f" * 64)
        yield (json.dumps(output) + "\n").encode()

    app = runner.service(pilot, None)
    monkeypatch.setattr(runner, "run", simulated)
    monkeypatch.setattr(httpx, "AsyncHTTPTransport", lambda **kwargs: httpx.ASGITransport(app=app))
    assert post(client, action | {"command": "unapproved"}, **where).status_code == 400
    launch = post(client, action, **where)
    assert launch.status_code == 202 and not calls
    turn = Turn.objects.get(pk=launch.json()["id"])
    async_to_sync(worker.execute)(turn)
    turn.refresh_from_db()
    assert not turn.usage and calls == [pilot.image]
    assert post(client, action, **where).status_code == 409
    if change == "none":
        assert turn.status == "complete"
        assert turn.plan["pipelineReview"]["result"] == output
        event = RunnerEvent.objects.get(outcome="verified")
        assert event.reference == RunnerEvent.objects.get(outcome="queued").reference
        assert event.attempt == 1 and event.tasks == 4 and event.elapsed_ms is not None
        assert (event.cpu_ms, event.peak_mib) == (12853, 324)
        assert RunnerEvent.objects.filter(outcome="blocked").exists()
        assert async_to_sync(worker.previous_turns)(turn) == []
    else:
        assert turn.status == "failed" and "result" not in turn.plan["pipelineReview"]

    async def replay():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://runner"
        ) as api:
            assert (await api.get("/")).status_code == 409
            assert (
                await api.post("/", json={"profile": action["profile"], "digest": action["digest"]})
            ).status_code == 409

    async_to_sync(replay)()
    assert len(calls) == 1


@pytest.mark.parametrize("state", ["ready", "offline", "disabled", "changed"])
def test_chat_request_previews_only_and_rechecks_availability(
    client, pilot, state, settings, monkeypatch
):
    prompt = "Run a Nextflow demo on synthetic data"
    if state == "disabled":
        settings.NEXTFLOW_PILOT_USER_ID = ""
        monkeypatch.setattr(pipeline_review, "offer", lambda: pytest.fail("Unscoped probe"))
    elif state == "offline":
        monkeypatch.setattr(pipeline_review, "offer", lambda: None)
    elif state == "changed":
        pilot.digest = "f" * 64
    item = complete(post(client, {"action": "preview"}, question=prompt))
    review = item.plan["pipelineReview"]
    assert item.question == prompt and review["requested"]
    assert review["availability"] == state
    assert "runner" not in review and "profile" not in review
    assert prompt not in json.dumps(review)
    assert Turn.objects.count() == 1
    if state == "ready":
        monkeypatch.setattr(pipeline_review, "offer", lambda: None)
        approval = complete(
            post(client, decide(item), thread=str(item.thread_id), question="Run it")
        )
        assert approval.question == pipeline_review.QUESTIONS["approve"]
        assert "runner" not in approval.plan["pipelineReview"]


def test_admin_controls_local_policy(client, settings):
    from django.contrib.admin.models import LogEntry

    url = "/admin/solvio/pipelineexecutionpolicy/"
    form = {"personal_limit": "3", "personal_minutes": "5", "project_paused": "on", "_save": "Save"}
    client.force_login(User.objects.create_user("staff", is_staff=True))
    assert client.post(url + "1/change/", form).status_code == 403
    admin = User.objects.create_superuser("operator")
    client.force_login(admin)
    assert client.get(url + "add/").status_code == 403
    assert client.get(url + "1/delete/").status_code == 403
    for invalid in (
        {"personal_limit": 101},
        {"personal_limit": -1},
        {"personal_minutes": 0},
        {"personal_minutes": 31},
    ):
        assert client.post(url + "1/change/", form | invalid).status_code == 200
    assert PipelineExecutionPolicy.current().personal_limit == 1
    assert client.post(url + "1/change/", form).status_code == 302
    policy = PipelineExecutionPolicy.current()
    assert policy.personal_limit == 3 and policy.personal_minutes == 5 and policy.project_paused
    assert LogEntry.objects.filter(user=admin, object_id="1").count() == 1
    settings.PRODUCTION = True
    assert client.get(url + "1/change/").status_code == 403


@pytest.mark.parametrize("change", ["attempt", "policy", "expired"])
def test_preview_binds_attempt_policy_and_window(client, pilot, monkeypatch, change):
    policy = PipelineExecutionPolicy.current()
    policy.personal_limit = 3
    policy.personal_minutes = 2
    policy.save()
    pilot.capacity = 2
    item = complete(post(client, {"action": "preview"}))
    plan = item.plan["pipelineReview"]
    assert (plan["attempt"], plan["limit"]) == (1, 2)
    if change == "attempt":
        pilot.attempt = 2
        pilot.instance = "2" * 32
    elif change == "policy":
        policy.personal_limit = 2
        policy.save()
    else:
        later = timezone.now() + timedelta(minutes=3)
        monkeypatch.setattr(timezone, "now", lambda: later)
    assert post(client, decide(item), thread=str(item.thread_id)).status_code == 409


def test_personal_policy_limits_and_pause(client, pilot):
    pilot.capacity = 4
    pilot.attempt = 2
    policy = PipelineExecutionPolicy.current()
    for status in ("limited", "paused"):
        item = complete(post(client, {"action": "preview"}))
        assert item.plan["pipelineReview"]["availability"] == status
        approval = complete(post(client, decide(item), thread=str(item.thread_id)))
        assert "runner" not in approval.plan["pipelineReview"]
        assert RunnerEvent.objects.filter(reason=status, outcome="review").exists()
        policy.personal_limit = 0
        policy.save()


@pytest.mark.parametrize("interrupt", [False, True])
def test_serial_runner_rejects_competing_and_replayed_tickets(pilot, monkeypatch, interrupt):
    async def exercise():
        started, release = asyncio.Event(), asyncio.Event()
        attempts = []

        async def simulate(profile, engine):
            attempts.append(profile.attempt)
            started.set()
            await release.wait()
            yield b"done"

        monkeypatch.setattr(runner, "run", simulate)
        app = runner.service(pilot, None, max_runs=2)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://runner"
        ) as api:
            first = (await api.get("/")).json()
            ticket = {"profile": fingerprint(first), "digest": pilot.digest}
            task = asyncio.create_task(api.post("/", json=ticket))
            await asyncio.wait_for(started.wait(), 2)
            assert (await api.get("/")).status_code == 423
            assert (await api.post("/", json=ticket)).status_code == 409
            if interrupt:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                release.set()
            else:
                release.set()
                assert (await task).status_code == 200
            second = (await api.get("/")).json()
            assert second["instance"] != first["instance"]
            assert second["attempt"] == second["capacity"] == 2
            assert (await api.post("/", json=ticket)).status_code == 409
            assert (
                await api.post("/", json=ticket | {"profile": fingerprint(second)})
            ).status_code == 200
            assert (await api.get("/")).status_code == 409
            assert attempts == [1, 2]

    async_to_sync(exercise)()


@pytest.mark.parametrize("change", ["pause", "access"])
def test_recheck_personal_access_after_dispatch(client, pilot, settings, monkeypatch, change):
    action, where = approved(client, pilot)
    turn = Turn.objects.get(pk=post(client, action, **where).json()["id"])
    policy = PipelineExecutionPolicy.current()

    async def dispatch(review, update):
        if change == "pause":
            policy.personal_limit = 0
            await sync_to_async(policy.save)()
        else:
            settings.NEXTFLOW_PILOT_USER_ID = ""
        return fixture_output(pilot)

    monkeypatch.setattr(pipeline_review, "dispatch", dispatch)
    async_to_sync(worker.execute)(turn)
    turn.refresh_from_db()
    assert turn.status == ("complete" if change == "pause" else "stopped")
    assert ("result" in turn.plan["pipelineReview"]) == (change == "pause")


def test_pipeline_options_do_not_reserve_a_personal_runner(client, pilot, settings, monkeypatch):
    path = "/api/pipeline-options"
    response = client.get(path)
    assert response.json() == {"scope": "personal", "status": "idle"}
    assert response["Cache-Control"] == "no-store"
    assert not Turn.objects.exists() and not RunnerEvent.objects.exists()
    monkeypatch.setattr(pipeline_review, "offer", lambda: None)
    assert client.get(path).json()["status"] == "offline"
    monkeypatch.setattr(pipeline_review, "offer", lambda: pytest.fail("unexpected probe"))
    PipelineExecutionPolicy.objects.update(personal_limit=0)
    assert client.get(path).json()["status"] == "paused"
    assert Client().get(path).json()["status"] == "disabled"
    settings.PRODUCTION = True
    assert client.get(path).json()["status"] == "disabled"


def test_pipeline_options_check_lab_access_before_probe(client, team, settings, monkeypatch):
    from solvio import runner_dashboard

    project, member = team
    path = "/api/pipeline-options"
    settings.PROJECT_PIPELINE_LAB_ID = str(project.lab_id)
    settings.PROJECT_PIPELINE_USER_ID = str(member.user_id)
    monkeypatch.setattr(runner_dashboard, "project_status", lambda: "Checks only")
    assert client.get(path).json() == {"scope": "lab", "status": "checks only"}
    monkeypatch.setattr(runner_dashboard, "project_status", lambda: pytest.fail("unexpected probe"))
    PipelineExecutionPolicy.objects.update(project_paused=True)
    assert client.get(path).json()["status"] == "paused"
    member.role = "reader"
    member.save()
    assert client.get(path).json()["status"] == "disabled"
    member.delete()
    assert client.get(path).status_code == 404
