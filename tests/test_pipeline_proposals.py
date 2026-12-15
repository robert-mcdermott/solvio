import hashlib
import shutil
from datetime import timedelta

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone

from benchmarks import differentialabundance_full
from solvio import expression_results, nfcore, pipeline_review, worker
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
from solvio.pipeline_contract import fingerprint
from solvio.pipeline_proposals import RESOURCE_CONFIG

pytestmark = pytest.mark.django_db


@pytest.fixture
def study(client, settings, tmp_path, monkeypatch):
    settings.LOCAL = tmp_path
    settings.EXPRESSION_EXAMPLE = ""
    owner, editor = [User.objects.create_user(name) for name in ("owner", "editor")]
    lab = Lab.objects.create(name="Shared", owner=owner, policy=policy_for({"default": []}))
    membership = Membership.objects.create(user=editor, lab=lab, role="editor")
    project = Project.objects.create(owner=owner, lab=lab, title="Project")
    admin = Client(HTTP_X_SOLVIO_LAB=str(lab.pk))
    admin.force_login(owner)
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    client.force_login(editor)
    [profile] = admin.get("/api/lab").json()["pipelineReview"]["available"]
    key = profile["pin"]["fingerprint"]
    request = {"action": "propose", "fingerprint": key}

    def change(decision, revision):
        response = admin.patch(
            "/api/lab",
            {"revision": revision, "action": "pipeline", "decision": decision, "fingerprint": key},
            content_type="application/json",
        )
        assert response.status_code == 200

    assert send(client, project, request).status_code == 409
    change("approve", 1)

    def unexpected(*args, **kwargs):
        pytest.fail("No model or runner service should be used")

    monkeypatch.setattr(pipeline_review, "offer", unexpected)
    monkeypatch.setattr(pipeline_review, "dispatch", unexpected)
    monkeypatch.setattr(worker, "stream_job", unexpected)
    return project, membership, request, change


def send(client, project, action, **extra):
    return client.post(
        "/api/chat",
        {
            "question": "Review",
            "mode": "chat",
            "pipeline": action,
            "project": str(project.pk) if project else None,
            **extra,
        },
        content_type="application/json",
    )


def finish(response, status="complete"):
    assert response.status_code == 202, response.content[:220]
    item = Turn.objects.get(pk=response.json()["id"])
    async_to_sync(worker.execute)(item)
    item.refresh_from_db()
    assert item.status == status and not item.usage and not item.attachment
    return item


def decision(item, action="confirm"):
    return {
        "action": action,
        "proposal": str(item.pk),
        "digest": item.plan["pipelineReview"]["digest"],
    }


@pytest.mark.parametrize("choice", ["confirm", "reject"])
def test_review_round_trip_and_resources(client, study, settings, choice):
    project, _, proposal, _ = study
    settings.PRODUCTION = True
    item = finish(send(client, project, proposal))
    review = item.plan["pipelineReview"]
    spec = review["spec"]
    assert fingerprint(spec) == review["digest"]
    assert spec["fingerprint"] == proposal["fingerprint"] == fingerprint(spec["configuration"])
    assert spec["execution"] == "review-only" and spec["project"] == str(project.pk)
    assert spec["configuration"]["synthetic"]
    costs = spec["resources"]
    assert costs["tasks"] == 14 and costs["referenceSeconds"] == 706.3
    assert sum(s["tasks"] for s in costs["stages"]) == 14
    assert sum(s["seconds"] for s in costs["stages"]) == pytest.approx(706.3)
    config = differentialabundance_full.config()
    assert hashlib.sha256(config.encode()).hexdigest() == RESOURCE_CONFIG
    assert f"executor.queueSize = {costs['parallelTasks']}" in config
    assert f"--cpus={costs['cpusPerTask']} --memory={costs['memoryGiBPerTask']}g" in config
    assert f"--timeout={costs['timeoutMinutesPerTask'] * 60}" in config
    assert costs["parallelTasks"] == 1
    thread = str(item.thread_id)
    result = finish(send(client, project, decision(item, choice), thread=thread))
    assert result.plan["pipelineReview"] == decision(item, choice)
    assert send(client, project, decision(item), thread=thread).status_code == 409
    assert send(client, project, decision(item, "approve"), thread=thread).status_code == 403
    assert async_to_sync(worker.previous_turns)(result) == []
    events = project.lab.events.filter(action="Pipeline proposal review")
    assert [e.detail["decision"] for e in events] == [choice, "propose"]
    assert all(e.detail["proposal"] == str(item.pk) and "spec" not in e.detail for e in events)
    project.lab.refresh_from_db()
    assert not project.lab.usage_count
    assert client.get("/api/conversations/" + thread).json()["turns"][0]["plan"] == item.plan


@pytest.mark.parametrize(
    "change",
    [
        "project",
        "role",
        "restrict",
        "tamper",
        "rehash",
        "move",
        "newer",
        "reapprove",
        "catalog",
        "trace",
        "expired",
        "digest",
        "author",
    ],
)
def test_only_latest_intact_authorized_plan_can_be_confirmed(
    client, study, change, monkeypatch, tmp_path
):
    project, member, proposal, policy = study
    item = finish(send(client, project, proposal))
    action = decision(item)
    thread = str(item.thread_id)
    code = 409
    if change == "project":
        project.revision += 1
        project.save()
    elif change == "role":
        member.role = "reader"
        member.save()
        code = 403
    elif change == "restrict":
        ProjectRestriction.objects.create(lab=project.lab, project_id=project.pk)
        code = 404
    elif change == "move":
        project = Project.objects.create(owner=project.owner, lab=project.lab, title="Other")
        item.thread.project = project
        item.thread.save()
    elif change in ("tamper", "rehash"):
        review = item.plan["pipelineReview"]
        review["spec"]["resources"]["cpusPerTask"] = 200
        if change == "rehash":
            action["digest"] = review["digest"] = fingerprint(review["spec"])
        item.save()
    elif change == "newer":
        finish(send(client, project, proposal, thread=thread))
    elif change == "reapprove":
        policy("revoke", 2)
        policy("approve", 3)
    elif change == "catalog":
        snapshot = nfcore.current_snapshot()
        for p in snapshot.pipelines:
            p.revision = "a" * 40
        nfcore.install(snapshot)
    elif change == "trace":
        root = shutil.copytree(expression_results.ROOT, tmp_path / "bundle")
        monkeypatch.setattr(expression_results, "ROOT", root)
        (root / "task-trace.tsv").write_text("changed")
    elif change == "expired":
        future = timezone.now() + timedelta(minutes=31)
        monkeypatch.setattr(timezone, "now", lambda: future)
    elif change == "digest":
        action["digest"] = "0" * 64
    elif change == "author":
        client.force_login(project.owner)
        code = 404
    assert send(client, project, action, thread=thread).status_code == code
    assert not Turn.objects.filter(plan__pipelineReview__action="confirm").exists()


@pytest.mark.parametrize("stage", ["propose", "confirm"])
def test_revocation_stops_pending_review(client, study, stage):
    project, _, request, policy = study
    response = send(client, project, request)
    if stage == "confirm":
        item = finish(response)
        response = send(client, project, decision(item), thread=str(item.thread_id))
    policy("revoke", 2)
    finish(response, "stopped")


def test_fixed_profile_and_project_scope(client, study):
    project, _, request, _ = study
    assert send(client, None, request).status_code == 403
    assert send(client, project, request | {"fingerprint": "a" * 64}).status_code == 409
    assert send(client, project, request | {"params": {}}).status_code == 400
    assert send(client, project, request, tools=["PubMed"]).status_code == 400
    assert (
        send(client, project, request, attachment={"name": "data.csv", "text": "x"}).status_code
        == 400
    )
    client.defaults.clear()
    personal = Project.objects.create(owner=User.objects.get(username="editor"))
    assert send(client, personal, request).status_code == 403
    assert not Turn.objects.exists()


def check_request(latest):
    return {
        "action": "readiness",
        "after": str(latest.pk),
        "digest": latest.plan["pipelineReview"]["digest"],
    }


def test_check_requires_confirmation_and_allows_fresh_retry(client, study, monkeypatch, tmp_path):
    from solvio import pipeline_readiness

    project, _, request, _ = study
    proposal = finish(send(client, project, request))
    thread = str(proposal.thread_id)
    assert send(client, project, check_request(proposal), thread=thread).status_code == 409
    confirmed = finish(send(client, project, decision(proposal), thread=thread))
    check = check_request(confirmed)
    assert send(client, project, check | {"digest": "0" * 64}, thread=thread).status_code == 409
    assert send(client, project, check | {"socket": "/some/path"}, thread=thread).status_code == 400
    monkeypatch.setattr(pipeline_readiness, "ENDPOINT", tmp_path / "offline.sock")
    offline = finish(send(client, project, check, thread=thread))
    assert offline.plan["pipelineReview"]["readiness"]["status"] == "unavailable"
    assert send(client, project, check, thread=thread).status_code == 409

    async def inspect(spec):
        assert spec == proposal.plan["pipelineReview"]["spec"]
        return pipeline_readiness.receipt("busy")

    monkeypatch.setattr(pipeline_readiness, "inspect", inspect)
    recheck = finish(send(client, project, check_request(offline), thread=thread))
    saved = recheck.plan["pipelineReview"]
    assert saved["confirmation"] == str(confirmed.pk)
    assert saved["readiness"]["status"] == "busy" and "runner" not in saved
    assert async_to_sync(worker.previous_turns)(recheck) == []
    assert project.lab.events.first().detail["decision"] == "readiness"


def test_rejected_proposals_cannot_request_checks(client, study):
    project, _, request, _ = study
    proposal = finish(send(client, project, request))
    thread = str(proposal.thread_id)
    declined = finish(send(client, project, decision(proposal, "reject"), thread=thread))
    assert send(client, project, check_request(declined), thread=thread).status_code == 409


@pytest.mark.parametrize("when", ["queued", "during", "expired", "project", "member"])
def test_readiness_requires_current_approval(client, study, monkeypatch, when):
    from asgiref.sync import sync_to_async

    from solvio import pipeline_readiness

    project, member, request, policy = study
    proposal = finish(send(client, project, request))
    thread = str(proposal.thread_id)
    confirmed = finish(send(client, project, decision(proposal), thread=thread))
    if when == "project":
        project.revision += 1
        project.save()
    if when == "expired":
        future = timezone.now() + timedelta(minutes=31)
        monkeypatch.setattr(timezone, "now", lambda: future)
    response = send(client, project, check_request(confirmed), thread=thread)
    if when in ("expired", "project"):
        assert response.status_code == 409
        return
    if when == "queued":
        policy("revoke", 2)
    if when == "member":
        member.role = "reader"
        member.save()

    async def inspect(spec):
        assert when == "during"
        await sync_to_async(policy)("revoke", 2)
        return pipeline_readiness.receipt("passed")

    monkeypatch.setattr(pipeline_readiness, "inspect", inspect)
    item = finish(response, "stopped")
    assert "readiness" not in item.plan["pipelineReview"]


@pytest.fixture
def executable(client, study, monkeypatch, settings):
    from solvio import pipeline_execution
    from solvio import pipeline_readiness as ready

    project, member, request, policy = study
    settings.PROJECT_PIPELINE_USER_ID = str(member.user_id)
    settings.PROJECT_PIPELINE_LAB_ID = str(project.lab_id)
    submitted = []

    async def inspect(spec, *, stage=False):
        assert spec["fingerprint"] == ready.PROFILE
        return ready.receipt(
            "passed",
            profile=ready.PROFILE,
            instance="1" * 64,
            **({"challenge": "2" * 64} if stage else {}),
        )

    async def messages(ticket):
        submitted.append(ticket)
        yield {"completed": 0}
        yield {"completed": 10}
        yield {"verifying": True}
        yield {"run": ticket.run, "record": (expression_results.ROOT / "verified.json").read_text()}

    monkeypatch.setattr(ready, "inspect", inspect)

    async def missing(review):
        yield {"unavailable": True}

    monkeypatch.setattr(pipeline_execution, "RECONNECT_DELAYS", (0, 0, 0))
    monkeypatch.setattr(pipeline_execution, "follow", missing)
    monkeypatch.setattr(pipeline_execution, "cancel", lambda review: None)
    monkeypatch.setattr(pipeline_execution, "messages", messages)
    proposal = finish(send(client, project, request))
    thread = str(proposal.thread_id)
    confirmed = finish(send(client, project, decision(proposal), thread=thread))

    def launch(previous, **changes):
        return send(
            client,
            project,
            check_request(previous) | {"action": "execute"} | changes,
            thread=thread,
        )

    assert launch(confirmed).status_code == 409
    checked = finish(send(client, project, check_request(confirmed), thread=thread))
    assert "launchUntil" in checked.plan["pipelineReview"]
    return checked, launch, submitted


def test_run_once_verified_result(client, executable, study):
    checked, launch, submitted = executable
    assert launch(checked, digest="0" * 64).status_code == 409
    assert launch(checked, command="ignored").status_code == 400
    response = launch(checked)
    assert response.status_code == 202, response.content
    assert launch(checked).status_code == 409
    turn = async_to_sync(worker.claim)()
    assert str(turn.pk) == response.json()["id"]
    started = turn.started
    async_to_sync(worker.execute)(turn)
    turn.refresh_from_db()
    assert turn.status == "complete" and not turn.usage and turn.started > started
    assert len(submitted) == 1
    event = RunnerEvent.objects.get(outcome="verified")
    assert event.tasks == turn.plan["pipelineReview"]["tasks"]
    assert event.elapsed_ms is not None and event.cpu_ms is None and event.peak_mib is None
    receipt = turn.plan["pipelineReview"]
    assert submitted[0].run == fingerprint(receipt["proposal"]) == receipt["run"]
    assert "challenge" not in receipt["observed"]
    assert len(turn.attachment["figure"]["genes"]) == 600
    assert turn.attachment["pipelineResult"]["digest"] == receipt["recordDigest"]
    assert launch(checked).status_code == 409
    assert study[0].lab.events.first().detail["decision"] == "execute"


@pytest.mark.parametrize(
    "change",
    [
        "lab",
        "user",
        "production",
        "expired",
        "project",
        "approved",
        "after_check",
        "host",
        "unavailable",
        "review",
        "stopped",
    ],
)
def test_deny_changed_launch(executable, study, settings, monkeypatch, change):
    from asgiref.sync import sync_to_async

    from solvio import pipeline_readiness as ready

    checked, launch, submitted = executable
    project, member, _, policy = study
    if change == "expired":
        later = timezone.now() + timedelta(seconds=121)
        monkeypatch.setattr(timezone, "now", lambda: later)
        assert launch(checked).status_code == 409
        return
    if change in ("user", "lab", "production"):
        settings.PROJECT_PIPELINE_USER_ID = "other" if change == "user" else str(member.user_id)
        settings.PROJECT_PIPELINE_LAB_ID = "other" if change == "lab" else str(project.lab_id)
        settings.PRODUCTION = change == "production"
        assert launch(checked).status_code == 403
        return
    response = launch(checked)
    if change == "project":
        project.revision += 1
        project.save()
    if change == "approved":
        policy("revoke", 2)
    if change == "stopped":
        Turn.objects.filter(pk=response.json()["id"]).update(status="stopped")

    async def inspect(spec, *, stage):
        assert stage and change in ("after_check", "host", "unavailable", "review")
        if change == "after_check":
            await sync_to_async(policy)("revoke", 2)
        return ready.receipt(
            change if change in ("review", "unavailable") else "passed",
            profile=ready.PROFILE,
            instance=("3" if change == "host" else "1") * 64,
            challenge="2" * 64,
        )

    monkeypatch.setattr(ready, "inspect", inspect)
    finish(response, "stopped")
    assert not submitted and launch(checked).status_code == 409


@pytest.mark.parametrize(
    "change", ["revoke", "invalid", "early", "wrong_run", "bad_count", "timeout"]
)
def test_no_publication_after_interruption(executable, study, monkeypatch, change):
    from asgiref.sync import sync_to_async

    from solvio import pipeline_execution

    checked, launch, _ = executable
    response = launch(checked)

    async def messages(ticket):
        yield {"completed": 5}
        if change == "revoke":
            await sync_to_async(study[-1])("revoke", 2)
        if change == "timeout":
            raise TimeoutError
        if change == "bad_count":
            yield {"completed": 3}
        if change != "early":
            yield {"verifying": True}
        yield {
            "run": "0" * 64 if change == "wrong_run" else ticket.run,
            "record": "{}"
            if change == "invalid"
            else (expression_results.ROOT / "verified.json").read_text(),
        }

    monkeypatch.setattr(pipeline_execution, "messages", messages)
    item = finish(response, "stopped" if change == "revoke" else "failed")
    assert "verified" not in item.plan["pipelineReview"]
    assert launch(checked).status_code == 409


@pytest.mark.parametrize("failure", ["response", "crash", "shutdown", "offline", "changed", "stop"])
def test_follow_original_run_only(executable, study, monkeypatch, client, failure):
    from solvio import pipeline_execution as runner
    from solvio import pipeline_readiness

    checked, launch, submitted = executable
    project, _, _, policy = study
    lookups = []
    available = failure != "offline"
    stopped = []

    async def interrupt(ticket):
        submitted.append(ticket.run)
        if failure == "response":
            raise TimeoutError
        yield {"completed": 3}
        if failure in ("crash", "shutdown", "stop"):
            raise RuntimeError("interrupted")
        raise TimeoutError

    async def follow(review):
        lookups.append(review["run"])
        if not available or failure == "changed":
            yield {"unavailable": True}
            return
        yield {"completed": 10}
        yield {"verifying": True}
        yield {
            "run": review["run"],
            "record": (expression_results.ROOT / "verified.json").read_text(),
        }

    monkeypatch.setattr(runner, "messages", interrupt)
    monkeypatch.setattr(runner, "follow", follow)
    monkeypatch.setattr(runner, "cancel", lambda review: stopped.append(review["run"]))
    response = launch(checked)
    assert response.status_code == 202
    item = async_to_sync(worker.claim)()
    if failure in ("crash", "shutdown", "stop"):
        with pytest.raises(RuntimeError, match="interrupted"):
            async_to_sync(worker.execute)(item)
    else:
        async_to_sync(worker.execute)(item)
    item.refresh_from_db()
    review = item.plan["pipelineReview"]
    assert review["observed"]["status"] == "passed"
    assert submitted == [review["run"]]

    def forbidden(*args, **kwargs):
        pytest.fail("Recovery attempted a second staging or submission")

    monkeypatch.setattr(pipeline_readiness, "inspect", forbidden)
    monkeypatch.setattr(runner, "messages", forbidden)
    if failure == "stop":
        from django.test import TestCase

        with TestCase.captureOnCommitCallbacks(execute=True):
            assert client.post(f"/api/runs/{item.pk}/stop").status_code == 200
        assert stopped == submitted
        assert launch(item, action="reconnect").status_code == 409
        return
    if failure == "shutdown":
        deployment = PipelineExecutionPolicy.current()
        deployment.project_paused = True
        deployment.save()
        async_to_sync(worker.shutdown_job)(item)
        item.refresh_from_db()
    if failure == "crash":
        Turn.objects.filter(pk=item.pk).update(started=timezone.now() - timedelta(minutes=5))
        async_to_sync(worker.expire)()
        other = async_to_sync(worker.claim)()
        assert other.pk == item.pk and other.plan["pipelineRecovered"]
        assert not async_to_sync(worker.active_jobs)({"lost": item})
        async_to_sync(worker.execute)(other)
    if failure in ("shutdown", "offline", "changed"):
        assert item.status == "failed"
        assert launch(item, action="reconnect", digest="0" * 64).status_code == 409
        assert launch(item, action="reconnect", run=review["run"]).status_code == 400
        if failure == "changed":
            policy("revoke", 2)
            assert launch(item, action="reconnect").status_code == 409
            return
        future = timezone.now() + timedelta(minutes=45)
        monkeypatch.setattr(timezone, "now", lambda: future)
        available = True
        queued = launch(item, action="reconnect")
        assert queued.status_code == 202, queued.content
        assert launch(item, action="reconnect").status_code == 409
        item = async_to_sync(worker.claim)()
        async_to_sync(worker.execute)(item)
    item.refresh_from_db()
    assert item.status == "complete", item.notice
    assert item.plan["pipelineReview"]["reconnected"]
    recovered = RunnerEvent.objects.get(outcome="recovered")
    assert recovered.elapsed_ms is None
    assert RunnerEvent.objects.get(outcome="queued").reference == recovered.reference
    assert not RunnerEvent.objects.filter(outcome="verified").exists()
    assert len(item.attachment["figure"]["genes"]) == 600
    assert lookups and set(lookups) == set(submitted)
    assert launch(item, action="reconnect").status_code == 409


def test_chat_request_uses_approved_pin_without_leaking_prompt(client, study, settings):
    project, member, proposal, change = study
    prompt = "Please run the Nextflow differential abundance pipeline with sample data"
    settings.PROJECT_PIPELINE_LAB_ID = str(project.lab_id)
    settings.PROJECT_PIPELINE_USER_ID = str(member.user_id)
    item = finish(send(client, project, proposal, question=prompt))
    review = item.plan["pipelineReview"]
    assert review["requested"] and review["launchEnabled"]
    assert item.question == prompt and review["action"] == "propose"
    assert review["spec"]["fingerprint"] == proposal["fingerprint"]
    assert prompt not in str(review)
    assert prompt not in str(project.lab.events.first().detail)
    change("revoke", 2)
    assert send(client, project, proposal, question=prompt).status_code == 409
    assert not Turn.objects.filter(plan__pipelineReview__action="execute").exists()


@pytest.mark.parametrize("queued", [True, False])
def test_project_pause_invalidates_unspent_authorizations(executable, queued):
    checked, launch, submitted = executable
    if queued:
        response = launch(checked)
    policy = PipelineExecutionPolicy.current()
    policy.project_paused = True
    policy.save()
    if queued:
        finish(response, "stopped")
    else:
        assert launch(checked).status_code == 409
        policy.project_paused = False
        policy.save()
        assert launch(checked).status_code == 409
    assert not submitted
