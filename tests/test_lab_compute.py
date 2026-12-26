import json
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from solvio import compute_backend
from solvio import compute_service as worker
from solvio.models import (
    Conversation,
    Lab,
    LabComputation,
    LibraryVersion,
    Membership,
    Project,
    ProjectRestriction,
    Turn,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def shared(client, settings, tmp_path, monkeypatch):
    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    owner = User.objects.create_user("lead")
    editor = User.objects.create_user("analyst")
    lab = Lab.objects.create(name="Methods", owner=owner)
    member = Membership.objects.create(lab=lab, user=editor, role="editor")
    project = Project.objects.create(lab=lab, owner=owner, title="Field records")
    settings.COMPUTE_LABS = {str(lab.id)}
    client.force_login(editor)
    headers = {"HTTP_X_SOLVIO_LAB": str(lab.id)}
    data = b"outcome,arm,age,notes\n" + b"".join(
        f"{i % 5 + i},{i % 2},{i + 30},private\n".encode() for i in range(16)
    )
    source = client.post(
        "/api/files",
        {"file": SimpleUploadedFile("study.csv", data), "project": project.pk},
        **headers,
    ).json()["files"][0]["versions"][0]

    def step(operation, x, y=None):
        return dict(operation=operation, x=x, y=y, missing="common", unit="", yUnit="")

    plan = dict(
        steps=[step("summary", "c1"), step("groups", "c1", "c2"), step("scatter", "c3", "c1")],
        focus=1,
    )
    run = dict(
        version="solvio.chat-run.v1",
        input=source["sha256"],
        output="a" * 64,
        files=[dict(id=source["id"], number=1, format="csv")],
        settings=dict(kind="workflow", rowCoverage=True, sharedRows=True, plan=plan),
    )
    chat = Conversation.objects.create(owner=editor, project=project, lab=lab, title="Private")
    turn = Turn.objects.create(
        thread=chat,
        project_origin=project.id,
        status="complete",
        question="private question",
        attachment={"run": run},
        plan={"savedAnalysis": True},
    )
    env = dict(image="a" * 64, profile="b" * 64, r_version="4.2.2")
    monkeypatch.setattr(compute_backend, "environment", lambda: env.copy())
    path = f"/api/compute/{project.id}"

    def post(approval=None, **extra):
        body = {"origin": str(turn.pk), **extra}
        if approval is not None:
            body["approval"] = approval
        return client.post(path, body, content_type="application/json", **headers)

    return SimpleNamespace(**locals())


def submit(s):
    preview = s.post().json()
    assert len(preview["codes"]) == 2 and not LabComputation.objects.exists()
    response = s.post(preview["approval"])
    assert response.status_code == 202
    assert s.post(preview["approval"]).json()["run"]["id"] == response.json()["run"]["id"]
    return LabComputation.objects.get()


def test_approval_identity_and_project_boundaries(shared, client, settings):
    s = shared
    token = s.post().json()["approval"]
    assert s.post(token + "x").status_code == 409
    s.env["profile"] = "c" * 64
    assert s.post(token).status_code == 409
    settings.COMPUTE_LABS = set()
    assert s.post().status_code == 403
    settings.COMPUTE_LABS = {str(s.lab.id)}
    client.force_login(s.owner)
    assert s.post(token).status_code == 404
    client.force_login(s.editor)
    run = submit(s)
    assert not any("private" in item for item in run.inputs)
    assert "inputs" not in client.get(s.path, **s.headers).json()["runs"][0]
    path = f"{s.path}/{run.pk}/inputs/0"
    assert client.get(path).status_code == 404
    reader = User.objects.create_user("reader")
    Membership.objects.create(lab=s.lab, user=reader, role="reader")
    client.force_login(reader)
    assert s.post().status_code == 403
    assert client.get(s.path, **s.headers).json()["runs"][0]["origin"] is None
    assert client.get(path, **s.headers).json() == json.loads(run.inputs[0])
    ProjectRestriction.objects.create(lab=s.lab, project_id=s.project.id)
    assert client.get(path, **s.headers).status_code == 404
    assert client.get(s.path, **s.headers).status_code == 404
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "blocked"
    client.force_login(s.owner)
    assert (
        client.post(
            f"{s.path}/{run.pk}", {"action": "resume"}, content_type="application/json", **s.headers
        ).status_code
        == 409
    )
    LibraryVersion.objects.get(pk=s.source["id"]).delete()
    assert not LabComputation.objects.exists()


def missing():
    httpx.Response(404, request=httpx.Request("GET", "http://runner/")).raise_for_status()


def test_reattach_after_lost_reply_and_interruption(shared, monkeypatch):
    run = submit(shared)
    jobs = {}
    sent = []

    def rpc(path, payload=None):
        if payload:
            key = payload["key"]
            sent.append(key)
            jobs[key] = dict(table=run.plan["source"], state="running", key=key)
            raise httpx.ReadTimeout("Lost acknowledgement")
        key = path.split("/")[-1]
        return jobs[key] if key in jobs else missing()

    monkeypatch.setattr(compute_backend, "rpc", rpc)

    def advance(expected):
        worker.cycle()
        run.refresh_from_db()
        assert run.state == expected

    advance("running")
    advance("waiting")
    advance("running")
    assert len(sent) == 1 and run.acknowledged
    jobs[sent[0]]["state"] = "interrupted"
    advance("queued")
    assert run.attempt == 1
    advance("running")
    advance("waiting")
    advance("running")
    assert len(set(sent)) == 2 and len(sent) == 2
    jobs.clear()
    advance("unknown")
    worker.cycle()
    assert len(sent) == 2


def test_expired_intent_does_not_submit(shared, monkeypatch):
    run = submit(shared)
    run.dispatched = timezone.now() - timedelta(days=1)
    run.save()
    monkeypatch.setattr(compute_backend, "rpc", lambda path: missing())
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "unknown"


def test_reject_changed_projection_and_image(shared, monkeypatch, client):
    s = shared
    run = submit(s)
    s.env["profile"] = "e" * 64
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "blocked"
    s.env["profile"] = "b" * 64
    path = f"{s.path}/{run.pk}"
    run.inputs[0] = "[]"
    run.save()
    assert client.get(path + "/inputs/0", **s.headers).status_code == 409
    assert (
        client.post(
            path, {"action": "resume"}, content_type="application/json", **s.headers
        ).status_code
        == 200
    )
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "failed" and not run.results
    assert client.delete(path, **s.headers).status_code == 403
    client.force_login(s.owner)
    assert client.delete(path, **s.headers).status_code == 200


def test_interruptions_are_bounded(shared, monkeypatch):
    run = submit(shared)

    def rpc(path):
        return dict(table=run.plan["source"], key=path.split("/")[-1], state="expired")

    monkeypatch.setattr(compute_backend, "rpc", rpc)
    for _ in range(8):
        worker.cycle()
    run.refresh_from_db()
    assert run.state == "failed" and run.attempt == 2


def test_recovery_never_resubmits_a_checkpointed_step(shared, monkeypatch):
    run = submit(shared)
    first = worker.job_for(run, 0)
    # Seed the same checkpoint a previous worker committed before shutdown.
    run.results = [{"job": first.key, "finished": 1, "output": {"n": 16}}]
    run.save()
    seen = []

    def interrupted(path):
        seen.append(path.split("/")[-1])
        return dict(table=run.plan["source"], key=seen[-1], state="interrupted")

    monkeypatch.setattr(compute_backend, "rpc", interrupted)
    for _ in range(4):
        worker.cycle()
    run.refresh_from_db()
    assert len(set(seen)) == 2 and first.key not in seen and run.results[0]["job"] == first.key
    shared.member.role = "reader"
    shared.member.save()
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "blocked" and len(run.results) == 1 and len(seen) == 2


def test_bad_output_stops_the_sequence(shared, monkeypatch):
    run = submit(shared)
    job = worker.job_for(run, 0)
    monkeypatch.setattr(
        compute_backend,
        "rpc",
        lambda path: dict(
            table=run.plan["source"],
            key=job.key,
            state="completed",
            profile=shared.env,
            selection=job.selection.model_dump(),
            sha256=job.sha256,
            output={"n": 16, "series": [], "metrics": []},
        ),
    )
    for _ in range(3):
        worker.cycle()
    run.refresh_from_db()
    assert run.state == "failed" and not run.results


def test_revoke_while_pinning_the_source(shared, monkeypatch):
    from solvio import library_storage

    copy = library_storage.verified_copy

    def revoke(source):
        shared.member.delete()
        return copy(source)

    monkeypatch.setattr(library_storage, "verified_copy", revoke)
    assert shared.post().status_code == 404
    assert not LabComputation.objects.exists()


def test_adaptive_policy_is_explicit_signed_and_scoped(shared, client):
    s = shared
    assert s.post(adaptive=1).status_code == 400
    assert s.post(s.post().json()["approval"], adaptive=True).status_code == 409
    preview = s.post(adaptive=True).json()
    assert preview["plan"]["adaptive"]["cutoff"] == 2.5
    assert s.post(preview["approval"]).status_code == 409
    assert s.post(preview["approval"], adaptive=True).status_code == 202
    run = LabComputation.objects.get()
    assert run.plan == preview["plan"]
    path = f"{s.path}/{run.pk}/programs"
    assert client.get(path).status_code == 404
    assert client.get(path, **s.headers).status_code == 409
    s.member.delete()
    assert client.get(path, **s.headers).status_code == 404


def test_adaptive_branch_checks_variation_and_curve_bounds():
    from solvio.sensitivity_rule import decide

    rows = [[1, 0]] * 10 + [[101, 0], [2, 1], [3, 1]]
    output = {"series": [[11, 10, 0, 0, 30], [2, 2.5, 0, 0, 0.7071]]}
    assert decide("groups", rows, output)["status"] == "insufficient"
    rows[0] = [2, 0]
    result = decide("groups", rows, output)
    assert result["status"] == "refit" and result["row"] == 11
    assert decide("groups", [[1, 0], [2, 0], [2, 1], [3, 1]], output)["status"] == "below"
    curve = {"metrics": [[0, 0, 0, 1, 1, 1, 1, 2, 0, 15]]}
    linear = [[i, i] for i in range(14)]
    assert decide("curve", linear, curve)["status"] == "negligible"
    linear[3][0] += 100
    assert decide("curve", linear[:12], curve)["status"] == "insufficient"
    assert decide("curve", linear, curve)["row"] == 4
    curve["metrics"][0][6] = 3
    rows = [[i + i * i, i] for i in range(14)]
    rows[6][0] += 50
    decision = decide("curve", rows, curve)
    assert decision["row"] == 7 and decision["model"] == "quadratic"


def test_adaptive_checkpoint_appends_once_and_reuses_exact_program(shared):
    from solvio.compute_checks import checkpoint

    s = shared
    token = s.post(adaptive=True).json()["approval"]
    run = s.post(token, adaptive=True).json()["run"]
    run = LabComputation.objects.get(pk=run["id"])
    primary = json.loads(run.inputs[0])
    data = {"output": {"series": [[8, 0, 0, 0, 2], [8, 0, 0, 0, 2]]}}
    checkpoint(run, data)
    assert len(run.inputs) == 3 and run.plan["steps"][2]["parent"] == 0
    assert len(primary) == 16
    del primary[data["decision"]["row"] - 1]
    assert json.loads(run.inputs[2]) == primary
    assert worker.job_for(run, 2).selection.program() == worker.job_for(run, 0).selection.program()
    run.results.append({})
    checkpoint(run, {"output": {}})
    assert len(run.inputs) == 3 and "decision" not in run.results[-1]


def test_two_cohort_approval_binds_both_sources_and_disposal(shared, client):
    s = shared
    data = b"arm,outcome\n" + b"".join(f"{i % 2},{i + 4}\n".encode() for i in range(16))
    inventory = client.post(
        "/api/files",
        {"file": SimpleUploadedFile("second.csv", data), "project": s.project.pk},
        **s.headers,
    ).json()
    second = next(f for f in inventory["files"] if f["name"] == "second.csv")["versions"][0]
    s.run["files"].append(dict(id=second["id"], number=1, format="csv"))
    plan = dict(
        first=dict(steps=s.plan["steps"][:2], focus=1),
        standardize="pooled",
        external=second["sha256"],
        investigation="auto",
        second=dict(steps=[s.step("summary", "c2"), s.step("groups", "c2", "c1")], focus=1),
    )
    s.run["settings"] = dict(kind="workflowComparison", plan=plan)
    s.turn.save()
    assert s.post().status_code == 409
    preview = s.post(adaptive=True).json()
    assert [step["cohort"] for step in preview["plan"]["steps"]] == ["A", "B"]
    assert preview["plan"]["comparison"]["source"] == second["sha256"]
    plan["external"] = "0" * 64
    s.turn.save()
    assert s.post(preview["approval"], adaptive=True).status_code == 404
    plan["external"] = second["sha256"]
    s.turn.save()
    assert s.post(preview["approval"], adaptive=True).status_code == 202
    run = LabComputation.objects.get()
    assert worker.eligible(run, s.lab)
    assert json.loads(run.inputs[1])[0] == [4, 0]
    run.plan["steps"][1]["selection"]["table"] = run.plan["source"]
    with pytest.raises(ValueError):
        worker.verify_branch(run, 1)
    run.plan["comparison"]["source"] = "f" * 64
    assert not worker.eligible(run, s.lab)
    LibraryVersion.objects.get(pk=second["id"]).delete()
    assert not LabComputation.objects.exists()


def test_planner_bound_to_explicit_project_approval(shared):
    s = shared
    s.env["robust"] = "f" * 64
    assert s.post(investigate=True).status_code == 400
    prior = s.post(adaptive=True).json()
    assert "planner" not in prior["plan"]
    assert s.post(prior["approval"], adaptive=True, investigate=True).status_code == 409
    review = s.post(adaptive=True, investigate=True).json()
    assert review["plan"]["planner"]["rule"] == "conflicts-v1"
    assert s.post(review["approval"], adaptive=True).status_code == 409
    assert s.post(review["approval"], adaptive=True, investigate=True).status_code == 202
    assert s.post(review["approval"], adaptive=True, investigate=True).status_code == 200
    assert LabComputation.objects.count() == 1


@pytest.fixture
def experiment_run(shared, monkeypatch):
    from solvio.labs import policy_for

    s = shared
    s.lab.policy = policy_for({"default": []})
    s.lab.save()
    s.env["robust"] = "f" * 64
    args = dict(adaptive=True, investigate=True)
    old = s.post(**args).json()["approval"]
    args["experiment"] = dict(
        route="default", version=worker.routes()["default"].fingerprint, reasoning="default"
    )
    assert s.post(old, **args).status_code == 409
    ticket = s.post(**args).json()["approval"]
    assert s.post(ticket, **args).status_code == 202
    run = LabComputation.objects.get()
    # Isolate dispatch and admission from the numerical checker.
    monkeypatch.setattr(worker, "verify_round", lambda run: None)
    run.results = [
        dict(finding=dict(reasons=["rank"]), decision=dict(status="below")) for _ in run.inputs
    ]
    run.save()
    return run


@pytest.mark.parametrize(
    "case", ["pause", "revoke", "unavailable", "malformed", "select", "budget", "crash"]
)
def test_single_experiment_claim(experiment_run, shared, monkeypatch, case):
    run = experiment_run
    lab = shared.lab
    count = []

    async def propose(prompt, payload, planner, route, effort):
        assert len(payload["options"]) == 2
        assert all(set(o) == {"analysis", "test", "matched", "signals"} for o in payload["options"])
        assert "study.csv" not in json.dumps(payload) and "question" not in json.dumps(payload)
        count.append(1)
        if case == "unavailable":
            raise TimeoutError
        return '{"choice":1,"script":"no"}' if case == "malformed" else '{"choice":1}'

    monkeypatch.setattr(worker.analysis_plans, "request_plan", propose)
    if case == "budget":
        lab.daily_limit = 0
        lab.save()
    if case in ("pause", "revoke", "crash"):
        stamp, route, level, options, holds = worker.locked_tick(run.pk, lab.pk)
        assert worker.locked_tick(run.pk, lab.pk) is None
        if case == "crash":
            LabComputation.objects.filter(pk=run.pk).update(
                dispatched=stamp - timedelta(seconds=65)
            )
            worker.tick(run.pk, lab.pk)
        else:
            if case == "pause":
                LabComputation.objects.filter(pk=run.pk).update(state="paused")
            else:
                lab.refresh_from_db()
                lab.policy = {}
                lab.save()
            worker.locked_tick(run.pk, lab.pk, (stamp, options, "selected", 1), (route, [], holds))
    else:
        worker.tick(run.pk, lab.pk)
    run.refresh_from_db()
    lab.refresh_from_db()
    assert lab.usage_count == (0 if case == "budget" else 1)
    assert len(count) == int(case in ("unavailable", "malformed", "select"))
    if case == "pause":
        assert run.state == "paused" and "trial" not in run.plan
    elif case == "select":
        assert run.state == "queued" and len(run.inputs) == 3
        assert run.plan["steps"][-1]["experiment"]
    else:
        assert run.state == "complete" and len(run.inputs) == 2
        assert (
            run.plan["trial"]["status"]
            == dict(
                crash="interrupted",
                revoke="policy",
                budget="policy",
                unavailable="unavailable",
                malformed="invalid",
            )[case]
        )


def test_iteration_approval_and_budget_between_rounds(shared, monkeypatch):
    from solvio.labs import policy_for

    s = shared
    s.lab.policy = policy_for({"default": []})
    s.lab.daily_limit = 1
    s.lab.save()
    s.env["robust"] = "f" * 64
    spec = dict(
        route="default", version=worker.routes()["default"].fingerprint, reasoning="default"
    )
    args = dict(adaptive=True, investigate=True, experiment=spec)
    single = s.post(**args).json()["approval"]
    spec["iterate"] = 1
    assert s.post(**args).status_code == 400
    spec["iterate"] = True
    assert s.post(single, **args).status_code == 409
    preview = s.post(**args).json()
    assert preview["plan"]["iteration"]["limit"] == 3
    assert s.post(preview["approval"], **args).status_code == 202
    run = LabComputation.objects.get()
    # Exercise authorization with already checked numerical results.
    monkeypatch.setattr(worker, "verify_round", lambda run: None)
    run.results = [
        dict(
            finding=dict(reasons=["rank"]),
            decision=dict(status="below"),
            output=dict(metrics=[[1] * 4]),
        )
        for _ in run.inputs
    ]
    run.save()
    calls = []

    async def propose(prompt, payload, *args, **kwargs):
        calls.append(payload)
        assert "competing explanations" in prompt
        return '{"choice":1}'

    monkeypatch.setattr(worker.analysis_plans, "request_plan", propose)
    worker.tick(run.pk, s.lab.pk)
    run.refresh_from_db()
    assert run.plan["steps"][-1]["round"] == 1
    run.results.append(dict(output=dict(metrics=[[-1] * 4])))
    run.save()
    worker.tick(run.pk, s.lab.pk)
    run.refresh_from_db()
    assert len(calls) == 1 and run.state == "complete"
    assert [r["status"] for r in run.plan["rounds"]] == ["selected", "policy"]
    assert run.plan["rounds"][1]["options"][0]["prior"] == [dict(test="cap", outcomes=["reversed"])]


def test_adjusted_investigation_is_separately_approved_and_rechecked(shared, client):
    s = shared
    data = b"arm,outcome,age\n" + b"".join(
        f"{i % 2},{i + 4},{i + 22}\n".encode() for i in range(16)
    )
    inventory = client.post(
        "/api/files",
        {"file": SimpleUploadedFile("second.csv", data), "project": s.project.pk},
        **s.headers,
    ).json()
    second = next(f for f in inventory["files"] if f["name"] == "second.csv")["versions"][0]
    s.run["files"].append(dict(id=second["id"], number=1, format="csv"))
    reference = [[0, 16, 0.5, 0.25, 0.75]]
    plan = dict(
        first=["c1", "c3", "c2"],
        second=["c2", "c3", "c1"],
        binary=False,
        automatic=False,
        external=second["sha256"],
        checks=[reference, reference],
    )
    s.run["settings"] = dict(kind="adjustedCohorts", plan=plan)
    s.turn.save()
    base = s.post().json()["approval"]
    args = dict(
        alternatives=[
            dict(crude=[[0, 16, 0.3, 0.2, 0.4]], available=None, omissions=[None], joint=None)
            for _ in range(2)
        ]
    )
    assert s.post(base, **args).status_code == 409
    preview = s.post(**args).json()
    ticket = preview["approval"]
    assert list(preview["plan"]["sequence"]["candidates"]) == ["crude"]
    assert s.post(ticket).status_code == 409
    args["alternatives"][0]["crude"][0][2] = 0.31
    assert s.post(ticket, **args).status_code == 409
    args["alternatives"][0]["crude"][0][1] = 15
    assert s.post(ticket, **args).status_code == 409
    args["alternatives"][0]["crude"] = [[0, 16, 0.3, 0.2, 0.4]]
    assert s.post(ticket, **args).status_code == 202
    run = LabComputation.objects.get()
    from solvio.compute_checks import checkpoint, replay_sources

    def accept():
        series = run.plan["steps"][len(run.results)]["selection"]["reference"]
        checkpoint(run, dict(output=dict(n=16, series=series, metrics=[], r_values=series[0])))

    accept()
    assert len(run.inputs) == 2
    accept()
    assert len(run.inputs) == 4 and run.plan["steps"][2]["test"] == "crude"
    worker.verify_branch(run, 2)
    accept()
    accept()
    run.state = "complete"
    assert replay_sources(run)["models"]
    run.save()
    exercise_validation(s, client, run)
    run.results[2]["output"]["series"] = [[0, 16, 0.33, 0.2, 0.4]]
    with pytest.raises(ValueError):
        replay_sources(run)


def exercise_validation(s, client, run):
    from solvio import compute_checks, estimate_evidence, finding_evidence, replication_evidence
    from solvio.sources import PUBMED

    def validate(version, **extra):
        return client.post(
            s.path + "/validate",
            dict(origin=str(s.turn.pk), version=str(version), **extra),
            content_type="application/json",
            **s.headers,
        )

    def upload(name, offset):
        data = b"arm,age,outcome\n" + b"".join(
            f"{i % 2},{i + 30},{offset + i * 2 + i % 5}\n".encode() for i in range(30)
        )
        files = client.post(
            "/api/files",
            {"file": SimpleUploadedFile(name, data), "project": s.project.pk},
            **s.headers,
        ).json()["files"]
        return next(f["versions"][0]["id"] for f in files if f["name"] == name)

    assert validate(run.source_id).status_code == 409
    third = upload("third.csv", 3)
    other = upload("fourth.csv", 5)
    client.force_login(s.owner)
    assert validate(third).status_code == 404
    client.force_login(s.editor)
    registered = validate(third).json()["run"]
    assert registered["state"] == "registered"
    assert not registered["plan"]["steps"] and not registered["results"]
    assert validate(other).status_code == 409
    model = [[0, 30, 2, 1.75, 2.25]]
    refs = dict(model=model, crude=None)
    assert (
        validate(third, references=dict(model=[[1, *model[0][1:]]], crude=None)).status_code == 409
    )
    ticket = validate(third, references=refs).json()["approval"]
    model[0][2] = 2.1
    assert validate(third, references=refs, approval=ticket).status_code == 409
    model[0][2] = 2
    assert validate(third, references=refs, approval=ticket).status_code == 202
    assert validate(third, references=refs, approval=ticket).json()["run"]["id"] == registered["id"]
    assert LabComputation.objects.count() == 2
    child = LabComputation.objects.get(discovery_run=run)
    child.discovery_run.plan["heldout"] = other
    with pytest.raises(ValueError):
        worker.verify_branch(child, 0)
    child.discovery_run.plan["heldout"] = third
    worker.verify_branch(child, 0)
    compute_checks.checkpoint(
        child, dict(output=dict(n=30, series=model, metrics=[], r_values=model[0]))
    )
    child.state = "complete"
    child.save()
    assert compute_checks.replay_sources(child)["forecast"]
    s.turn.attachment["chart"] = dict(synthetic=False)
    s.turn.mode = "chat"
    s.turn.save()
    args = (s.chat, s.project.pk, s.turn.pk)
    methods = finding_evidence.resolve(*args, 1, replication=True)
    assert "age" not in json.dumps(methods)
    assert replication_evidence.seed_terms(methods["replication"]) == [
        "regression analysis",
        "sensitivity analysis",
    ]
    with pytest.raises(ValueError):
        finding_evidence.resolve(
            *args, 2, quantitative=["age", "outcome"], question="Use private labels"
        )
    link = finding_evidence.resolve(
        *args,
        2,
        quantitative=["age", "outcome"],
        question="Compare cohort C with published studies on age and outcome.",
    )
    assert link["quantitative"]["estimate"] == 2 and link["quantitative"]["bounds"] == [1.75, 2.25]
    paper = dict(
        kind=PUBMED,
        key="PMID 42",
        title="Regression",
        excerpt="Age was associated with outcome (beta = -2.0, 95% CI -3.0 to -1.0) after adjustment for arm.",
    )
    comparisons = estimate_evidence.compare(link, link["publicTerms"], [paper], [])
    assert comparisons[0]["relation"] == estimate_evidence.OPPOSITE
    child.plan["validation"]["findings"][0]["status"] = "Reversed"
    child.save()
    with pytest.raises(ValueError):
        finding_evidence.resolve(*args, 1, replication=True)


@pytest.fixture
def pool(shared, settings, tmp_path, monkeypatch):
    import certifi

    from solvio.compufab import CompuFab
    from solvio.visit_contract import digest

    file = tmp_path / "pool.json"
    file.touch(mode=0o600)
    settings.COMPUFAB_CONFIG = str(file)
    config = dict(
        lab=str(shared.lab.pk),
        server="https://pool.example.org",
        user="research",
        project="one",
        image="sha256:" + "f" * 64,
        r_version="4.2.2",
        ca=certifi.where(),
        public_sources=[shared.source["sha256"]],
        token="fake-test-token",
    )

    def configure(**changes):
        file.write_text(json.dumps({**config, **changes}))

    configure()
    state = SimpleNamespace(
        requests=[],
        account=dict(name="research", role="member", projects=["one"]),
        run=None,
        artifact=None,
        lose=False,
        gone=False,
    )

    def handle(request):
        assert request.headers["Authorization"] == "Bearer fake-test-token"
        path = request.url.path
        state.requests.append(request)
        if path == "/api/v1/whoami":
            return httpx.Response(200, json=state.account)
        if request.method == "POST":
            assert path == "/api/v1/projects/one/runs"
            spec = json.loads(request.content)
            assert request.headers["Idempotency-Key"] == spec["name"]
            assert spec["image"] == config["image"] and spec["on_node_loss"] == "wait"
            payload = spec["env"]["SOLVIO_REQUEST"]
            assert set(json.loads(payload)) == {
                "method",
                "transforms",
                "script",
                "robust",
                "rows",
                "key",
                "profile",
                "sha256",
            }
            assert all(
                secret not in payload
                for secret in (
                    "private",
                    "notes",
                    "age",
                    "study.csv",
                    "fake-test-token",
                    shared.source["sha256"],
                )
            )
            if state.run:
                assert spec == state.run["spec"]
            state.run = dict(
                id="run-1",
                project="one",
                user="research",
                spec=spec,
                state="queued",
                attempt=1,
                finished_at="2026-01-01T00:00:00Z",
                exit_code=0,
            )
            state.artifact = dict(
                run="run-1", request=digest(payload), r_version="4.2.2", output={}
            )
            if state.lose:
                state.lose = False
                raise httpx.ReadTimeout("lost acknowledgement")
            return httpx.Response(201, json=state.run)
        if path == "/api/v1/runs/run-1/outputs/result.json":
            return httpx.Response(200, json=state.artifact)
        assert path == "/api/v1/runs/run-1"
        return httpx.Response(404 if state.gone else 200, json=state.run)

    monkeypatch.setattr(
        CompuFab,
        "client",
        lambda self: httpx.Client(
            base_url=config["server"] + "/api/v1/",
            headers={"Authorization": "Bearer " + config["token"]},
            transport=httpx.MockTransport(handle),
        ),
    )
    monkeypatch.setattr(
        compute_backend, "rpc", lambda *args: pytest.fail("Unexpected local submission")
    )
    state.configure = configure
    return state


def test_external_review_requires_public_source_and_binds_destination(shared, pool, settings):
    pool.configure(public_sources=["0" * 64])
    assert shared.post().status_code == 409
    pool.configure(server="http://pool.example.org")
    assert shared.post().status_code == 409
    pool.configure()
    preview = shared.post().json()
    assert "fake-test-token" not in json.dumps(preview)
    assert preview["plan"]["environment"]["backend"] == "compufab"
    pool.configure(project="other")
    assert shared.post(preview["approval"]).status_code == 409
    assert not LabComputation.objects.exists()
    pool.configure()
    run = submit(shared)
    worker.cycle()
    settings.COMPUFAB_CONFIG = ""
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "blocked" and not pool.requests


def test_external_lost_reply_then_missing_record_never_relaunches(shared, pool):
    run = submit(shared)
    pool.lose = True
    for expected in ["running", "waiting", "running"]:
        worker.cycle()
        run.refresh_from_db()
        assert run.state == expected
    assert run.acknowledged and run.plan["remote_run"] == "run-1"
    assert "fake-test-token" not in json.dumps(run.plan)
    pool.gone = True
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "unknown"
    assert sum(req.method == "POST" for req in pool.requests) == 2


def test_external_wrong_account_does_not_receive_pairs(shared, pool):
    run = submit(shared)
    pool.account["role"] = "admin"
    worker.cycle()
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "blocked"
    assert [req.method for req in pool.requests] == ["GET"]


@pytest.mark.parametrize(
    "wrong",
    ["project", "user", "image", "attempt", "run", "request", "r_version", "numbers", "policy"],
)
def test_external_rejects_misbound_artifacts(shared, pool, wrong, monkeypatch):
    run = submit(shared)
    worker.cycle()
    worker.cycle()
    pool.run["state"] = "succeeded"
    if wrong in ("project", "user", "attempt"):
        pool.run[wrong] = "other"
    elif wrong == "image":
        pool.run["spec"]["image"] = "other"
    elif wrong == "policy":
        pool.configure(server="https://other.example.org")
    elif wrong != "numbers":
        pool.artifact[wrong] = "other"
    if wrong != "numbers":
        monkeypatch.setattr(
            worker, "validated_output", lambda *args: pytest.fail("Invalid attribution accepted")
        )
    worker.cycle()
    run.refresh_from_db()
    assert run.state == ("blocked" if wrong == "policy" else "failed")
    assert run.results == []
    if wrong == "policy":
        assert len(pool.requests) == 2


def test_external_expired_acknowledgement_window(shared, pool):
    run = submit(shared)
    pool.lose = True
    worker.cycle()
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "waiting"
    run.dispatched = timezone.now() - timedelta(minutes=6)
    run.save(update_fields=["dispatched"])
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "unknown" and not run.results
    assert sum(req.method == "POST" for req in pool.requests) == 1


def test_external_node_loss_waits_for_same_job(shared, pool):
    run = submit(shared)
    worker.cycle()
    worker.cycle()
    for state in ("unreachable", "preparing", "running"):
        pool.run["state"] = state
        worker.cycle()
        run.refresh_from_db()
        assert run.plan["remote_run"] == "run-1" and run.state == "running"
    pool.run["state"] = "cancelled"
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "failed" and not run.results
    assert sum(req.method == "POST" for req in pool.requests) == 1


def survival_step(shared, *, count=6, unit="days", duplicate=False):
    from solvio.analysis_records import SurvivalPlan
    from solvio.lab_compute import MISSING, number
    from solvio.project_survival import prepare_survival

    plan = SurvivalPlan(
        columns=dict(id=0, time=1, status=2, group=3),
        event="1",
        censored="0",
        unit=unit,
        origin="baseline",
        endpoint="Event",
    )
    rows = [[f"participant-{i}", str(i // 2 + 1), str(i % 2), "example"] for i in range(count)]
    if duplicate:
        rows[-1][0] = rows[0][0]
    return prepare_survival(
        SimpleNamespace(sha256=shared.source["sha256"]),
        plan,
        (["ID", "Days", "Event", "Group"], rows),
        number,
        MISSING,
    )


def test_public_survival_numeric_projection_and_verification(shared, pool):
    from solvio.compufab import CHUNK
    from solvio.compute_checks import selection, validated_output

    backend = compute_backend.backend_for(str(shared.lab.pk))
    steps, inputs = survival_step(shared, count=10000)
    backend.review(steps, inputs)
    run = SimpleNamespace(
        id=shared.project.id,
        attempt=0,
        inputs=inputs,
        plan=dict(steps=steps, environment=backend.environment()),
    )
    spec = backend.spec(worker.job_for(run, 0))
    env = spec["env"]
    assert len(env) >= 3 and all(len(v) <= CHUNK for v in env.values())
    request = "".join(env.values())
    assert "participant-" not in request and "example" not in request and "Days" not in request
    body = json.loads(request)
    assert body["method"] == "survival" and len(body["rows"]) == 10000
    assert body["rows"][-1] == [5000, 1, 0]
    steps, inputs = survival_step(shared)
    settings = selection(steps[0])
    rows = settings.rows(inputs[0])
    output = dict(
        n=6,
        metrics=[[0, 6, 3, 3]],
        r_values=[5 / 6, 5 / 8, 5 / 16],
        series=[[0, 1, 6, 1, 1, 5 / 6], [0, 2, 4, 1, 1, 5 / 8], [0, 3, 2, 1, 1, 5 / 16]],
    )
    assert validated_output(settings, output, rows).n == 6
    for key in ("series", "metrics", "r_values"):
        bad = json.loads(json.dumps(output))
        if key == "series":
            bad[key][1][2] += 1
        elif key == "metrics":
            bad[key][0][3] = 2
        else:
            bad[key][1] = 0.6
        with pytest.raises(ValueError):
            validated_output(settings, bad, rows)
    with pytest.raises(ValueError):
        survival_step(shared, unit="months")
    with pytest.raises(ValueError):
        survival_step(shared, duplicate=True)
    with pytest.raises(compute_backend.PolicyError):
        compute_backend.Local(str(shared.lab.pk)).review(steps, inputs)
    pool.configure(public_sources=["a" * 64])
    with pytest.raises(compute_backend.PolicyError):
        compute_backend.backend_for(str(shared.lab.pk)).review(steps, inputs)


@pytest.mark.parametrize("binary", [False, True])
def test_pool_regression_hides_browser_estimates(shared, pool, binary):
    from deploy.analysis.r_check import adjusted_program
    from solvio.generated_contract import AdjustedSettings
    from solvio.visit_contract import digest

    backend = compute_backend.backend_for(str(shared.lab.pk))
    data = json.dumps(
        [[i % 2 if binary else i, i + 2, None if i == 3 else i % 2] for i in range(20)]
    )
    spec = AdjustedSettings(
        method="adjusted",
        table=shared.source["sha256"],
        verify_r=True,
        columns=[1, 2, 3],
        transforms=["category" if binary else "raw", "raw", "category"],
        included=20,
        excluded=0,
        seed=2417,
        script=digest(adjusted_program(binary, [0, 6], 2417)),
        reference=[[0, 19, 0.75, 0.22, 1.1], [6, 20, 0.7, 0.2, 1.2]],
    )
    body = backend.projection(spec, data)
    assert set(body) == {"method", "transforms", "script", "robust", "rows", "terms", "seed"}
    assert body["rows"] == json.loads(data)
    assert body["terms"] == [0, 6] and body["seed"] == 2417
    spec.reference[0][2] = 0.987
    assert body == backend.projection(spec, data)
    with pytest.raises(compute_backend.PolicyError):
        backend.projection(spec, data.ljust(240001))


@pytest.fixture
def native_pool(shared, settings, tmp_path):
    import io

    from django.core.management import call_command
    from django.test import Client

    from solvio.models import ComputeAgent
    from solvio.visit_contract import digest

    cfg = tmp_path / "worker-policy.json"
    image = "sha256:" + "f" * 64
    cfg.touch(mode=0o600)
    cfg.write_text(
        json.dumps(
            dict(
                lab=str(shared.lab.pk),
                public_sources=[shared.source["sha256"]],
                images=[image],
                r_version="4.2.2",
            )
        )
    )
    settings.WORKER_CONFIG = str(cfg)
    settings.COMPUFAB_CONFIG = ""
    out = tmp_path / "enroll.json"
    log = io.StringIO()
    call_command(
        "compute_agent",
        "register",
        "--name",
        "first",
        "--server",
        "https://example.org",
        "--image",
        image,
        "--output",
        str(out),
        stdout=log,
    )
    token = json.loads(out.read_text())["token"]
    agent = ComputeAgent.objects.get()
    assert agent.token_hash == digest(token) and token not in log.getvalue()
    assert out.stat().st_mode & 0o777 == 0o600
    headers = dict(
        HTTP_AUTHORIZATION="Bearer " + token,
        HTTP_X_SOLVIO_INSTALLATION="a" * 64,
        HTTP_X_SOLVIO_IMAGE=image,
    )

    def poll(key=None, state=None, data=b"", **extra):
        if key:
            extra.update(HTTP_X_SOLVIO_KEY=key, HTTP_X_SOLVIO_STATE=state)
        return Client().post(
            "/api/worker", data, content_type="application/octet-stream", **{**headers, **extra}
        )

    def cancel(run):
        return shared.client.post(
            f"{shared.path}/{run.pk}",
            {"action": "cancel"},
            content_type="application/json",
            **shared.headers,
        )

    return SimpleNamespace(**locals())


def test_worker_enrollment_and_revocation(native_pool, settings):
    from django.core.management import call_command

    from solvio.worker_pool import PolicyError, load

    p = native_pool
    assert p.poll(HTTP_AUTHORIZATION="Bearer " + "7" * 64).status_code == 403
    assert p.poll(HTTP_X_SOLVIO_IMAGE="sha256:" + "b" * 64).status_code == 403
    assert p.poll(HTTP_COOKIE="sessionid=fake").status_code == 403
    assert p.poll()["X-Solvio-Action"] == "idle"
    assert p.poll(HTTP_X_SOLVIO_INSTALLATION="b" * 64).status_code == 403
    settings.PRODUCTION = True
    assert p.poll().status_code == 403
    settings.PRODUCTION = False
    call_command("compute_agent", "revoke", "--name", "first")
    assert p.poll().status_code == 403
    p.cfg.chmod(0o644)
    with pytest.raises(PolicyError):
        load(p.cfg)


def test_worker_recovers_same_step_then_cancels(native_pool):
    import gzip

    from solvio.models import ComputeAgent
    from solvio.visit_contract import digest

    p = native_pool
    run = submit(p.shared)
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "waiting" and not run.dispatched
    p.poll()
    worker.cycle()
    offer = p.poll()
    assert offer["X-Solvio-Action"] == "submit"
    key = offer["X-Solvio-Key"]
    data = gzip.decompress(offer.content)
    assert digest(data.decode()) == offer["X-Solvio-Checksum"]
    assert not any(
        s in data for s in (b"private", b"notes", b"age", b"study.csv", p.token.encode())
    )
    assert p.poll().content == offer.content
    assert p.poll(key, "running")["X-Solvio-Action"] == "lookup"
    ComputeAgent.objects.update(seen=timezone.now() - timedelta(minutes=1))
    ComputeAgent.objects.create(
        lab=p.shared.lab, alias="second", token_hash="0" * 64, image=p.image, seen=timezone.now()
    )
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "waiting" and run.plan["worker"]["alias"] == "first"
    assert p.poll()["X-Solvio-Key"] == key
    assert p.cancel(run).status_code == 200
    worker.cycle()
    assert p.poll(key, "running")["X-Solvio-Action"] == "cancel"
    assert p.poll(key, "cancelled")["X-Solvio-Action"] == "ack"
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "cancelled" and not run.results
    assert p.poll(key, "cancelled")["X-Solvio-Action"] == "ack"
    assert not ComputeAgent.objects.filter(run=run).exists()


@pytest.mark.parametrize("phase", ["queued", "pending", "tamper", "restricted"])
def test_worker_never_releases_unapproved_jobs(native_pool, phase):
    p = native_pool
    p.poll()
    run = submit(p.shared)
    if phase != "queued":
        worker.cycle()
    if phase == "restricted":
        p.shared.member.delete()
        assert p.poll()["X-Solvio-Action"] == "idle"
        worker.cycle()
        run.refresh_from_db()
        assert run.state == "blocked"
        return
    if phase == "tamper":
        key = p.poll()["X-Solvio-Key"]
        assert p.poll(key, "complete", b'{"request":"invalid"}')["X-Solvio-Action"] == "ack"
    else:
        assert p.cancel(run).status_code == 200
        assert p.poll()["X-Solvio-Action"] == "idle"
    worker.cycle()
    run.refresh_from_db()
    assert run.state == ("failed" if phase == "tamper" else "cancelled")
    assert not run.results


@pytest.mark.parametrize("offered", [False, True])
def test_worker_can_only_be_replaced_before_delivery(native_pool, offered):
    from django.core.management import call_command

    from solvio.models import ComputeAgent

    p = native_pool
    p.poll()
    run = submit(p.shared)
    worker.cycle()
    if offered:
        assert p.poll()["X-Solvio-Action"] == "submit"
    call_command("compute_agent", "revoke", "--name", "first")
    other = ComputeAgent.objects.create(
        lab=p.shared.lab, alias="second", token_hash="d" * 64, image=p.image, seen=timezone.now()
    )
    worker.cycle()
    worker.cycle()
    run.refresh_from_db()
    other.refresh_from_db()
    if offered:
        assert run.state == "unknown" and not other.run_id
    else:
        assert run.state == "running" and other.run_id == run.pk
        assert run.plan["worker"]["alias"] == "second"
    assert p.poll().status_code == 403


def test_mixed_pool_chooses_once_and_respects_explicit_scope(native_pool, settings):
    p = native_pool
    settings.BOOTSTRAP_PILOT = True
    source = SimpleNamespace(sha256=p.shared.source["sha256"], size=1024**2 + 1)

    def choose(preference="auto", **kwargs):
        return compute_backend.choose_backend(
            str(p.shared.lab.pk), [source], survival=False, preference=preference, **kwargs
        )[0].name

    assert choose() == "local"
    p.poll()
    assert choose() == "solvio"
    assert choose(stored_model=True) == "local"
    p.poll(HTTP_X_SOLVIO_PARTS="1")
    assert choose(stored_model=True) == "solvio"
    assert choose("local") == choose(pinned="local") == "local"
    source.size = 1024
    assert choose() == "local"
    assert choose("remote") == "solvio"
    source.sha256 = "b" * 64
    source.size = 2 * 1024**2
    assert choose() == "local"

    draft = p.shared.post(execution="remote").json()
    assert draft["plan"]["environment"]["backend"] == "solvio"
    assert p.shared.post(draft["approval"], execution="local").status_code == 409
    assert p.shared.post(draft["approval"]).status_code == 409
    assert not LabComputation.objects.exists()
    assert p.shared.post(draft["approval"], execution="remote").status_code == 202
    worker.cycle()
    assert p.poll()["X-Solvio-Action"] == "submit"


def test_mixed_pool_no_silent_dispatch_on_runner_loss(native_pool, settings, monkeypatch):
    p = native_pool
    settings.BOOTSTRAP_PILOT = True
    p.poll()
    draft = p.shared.post().json()
    assert "backend" not in draft["plan"]["environment"]

    def down():
        raise httpx.ConnectError("test outage")

    monkeypatch.setattr(compute_backend, "environment", down)
    assert p.shared.post(draft["approval"]).status_code == 409
    assert p.shared.post(execution="local").status_code == 409
    assert p.shared.post().json()["plan"]["environment"]["backend"] == "solvio"
    config = json.loads(p.cfg.read_text())
    config["public_sources"] = ["b" * 64]
    p.cfg.write_text(json.dumps(config))
    for preference in ("remote", "auto"):
        assert p.shared.post(execution=preference).status_code == 409
    assert not LabComputation.objects.exists()


def test_explicit_remote_requires_agents(shared):
    assert shared.post(execution="remote").status_code == 409
    assert not LabComputation.objects.exists()


def test_large_public_file_stays_remote_after_worker_goes_offline(native_pool, settings):
    """Review a real file, lose the heartbeat, approve and reconnect to retrieve the projection."""
    import gzip

    from solvio.models import ComputeAgent

    p = native_pool
    s = p.shared
    settings.BOOTSTRAP_PILOT = True
    data = b"outcome,arm,age,notes\n" + b"".join(
        f"{i % 991}.125,{i % 2},{i % 61 + 22},not-for-transfer\n".encode() for i in range(50000)
    )
    version = s.client.post(
        "/api/files",
        {"file": SimpleUploadedFile("large.csv", data), "project": s.project.pk},
        **s.headers,
    ).json()["files"][0]["versions"][0]
    assert version["size"] > 1024**2
    s.run["input"] = version["sha256"]
    s.run["files"][0]["id"] = version["id"]
    s.turn.attachment = {"run": s.run}
    s.turn.save()
    p.poll()
    assert "backend" not in s.post().json()["plan"]["environment"]
    config = json.loads(p.cfg.read_text())
    config["public_sources"] = [version["sha256"]]
    p.cfg.write_text(json.dumps(config))
    p.poll()
    proposal = s.post().json()
    assert proposal["plan"]["environment"]["backend"] == "solvio"
    assert proposal["plan"]["steps"][0]["selection"]["included"] == 50000
    ComputeAgent.objects.update(seen=timezone.now() - timedelta(minutes=1))
    assert s.post(proposal["approval"]).status_code == 202
    worker.cycle()
    assert LabComputation.objects.get().state == "waiting"
    p.poll()
    worker.cycle()
    offer = p.poll()
    assert offer["X-Solvio-Action"] == "submit"
    payload = gzip.decompress(offer.content)
    assert b"not-for-transfer" not in payload and b"large.csv" not in payload
    assert len(json.loads(payload)["rows"]) == 50000


def single_request(s):
    s.run["settings"] = dict(
        kind="regression", plan=dict(outcome="c1", exposure="c3", adjust=["c2"])
    )
    s.turn.save()
    return dict(
        checks=[[0, 16, 1.0, 0.8, 1.2]],
        alternatives=dict(
            crude=[[0, 16, 1.1, 0.9, 1.3]], available=None, omissions=[None], joint=None
        ),
    )


def start_single(s, execution):
    args = dict(single=single_request(s), execution=execution)
    preview = s.post(**args).json()
    assert len(preview["plan"]["steps"]) == 1
    assert s.post(preview["approval"], **args).status_code == 202
    return LabComputation.objects.get()


def output_for_step(run):
    series = run.plan["steps"][len(run.results)]["selection"]["reference"]
    return dict(n=16, series=series, metrics=[], r_values=series[0])


def test_single_review_pins_candidate_fits(shared):
    fit = single_request(shared)
    token = shared.post(single=fit).json()["approval"]
    fit["alternatives"]["crude"][0][2] = 1.11
    assert shared.post(token, single=fit).status_code == 409
    fit["checks"] = [{}]
    assert shared.post(single=fit).status_code == 409
    assert not LabComputation.objects.exists()


def test_single_local_recovers_current_fit_only(shared, monkeypatch):
    run = start_single(shared, "local")
    keys = []

    def rpc(path):
        run.refresh_from_db()
        job = worker.job_for(run, len(run.results))
        assert path.endswith(job.key)
        keys.append(job.key)
        if len(keys) == 2:
            return dict(state="interrupted", key=job.key, table=job.selection.table)
        return dict(
            state="completed",
            key=job.key,
            table=job.selection.table,
            selection=job.selection.model_dump(),
            profile={"profile": job.profile},
            sha256=job.sha256,
            finished=1,
            output=output_for_step(run),
        )

    monkeypatch.setattr(compute_backend, "rpc", rpc)
    for _ in range(4):
        worker.cycle()
    run.refresh_from_db()
    assert len(run.results) == 1 and run.attempt == 1
    assert len(json.loads(run.inputs[0])[0]) == 3 and len(json.loads(run.inputs[1])[0]) == 2
    check = run.inputs[1]
    for _ in range(2):
        worker.cycle()
    run.refresh_from_db()
    assert run.state == "complete" and run.inputs[1] == check
    assert len(keys) == len(set(keys)) == 3
    assert [item["job"] for item in run.results] == [keys[0], keys[2]]
    path = f"{shared.path}/{run.pk}/programs"
    assert "inputs" not in shared.client.get(path, **shared.headers).json()
    assert shared.client.get(path + "?inputs=1", **shared.headers).json()["inputs"] == run.inputs
    run.inputs[1] = "[]"
    run.save(update_fields=["inputs"])
    assert shared.client.get(path + "?inputs=1", **shared.headers).status_code == 409


def test_single_worker_reconnect_and_finish(native_pool):
    import gzip
    from functools import partial

    from solvio.compute_checks import replay_sources
    from solvio.models import ComputeAgent
    from solvio.visit_contract import digest

    p = native_pool
    p.poll()
    run = start_single(p.shared, "remote")
    other = "b" * 64
    second = partial(
        p.poll, HTTP_AUTHORIZATION="Bearer " + other, HTTP_X_SOLVIO_INSTALLATION="c" * 64
    )
    for width, poll in ((3, p.poll), (2, second)):
        worker.cycle()
        offer = poll()
        key = offer["X-Solvio-Key"]
        request = json.loads(gzip.decompress(offer.content))
        assert "reference" not in request and len(request["rows"][0]) == width
        assert poll(key, "running")["X-Solvio-Action"] == "lookup"
        ComputeAgent.objects.update(seen=timezone.now() - timedelta(minutes=1))
        if width == 3:
            ComputeAgent.objects.create(
                lab=p.shared.lab, alias="second", token_hash=digest(other), image=p.image
            )
            assert second()["X-Solvio-Action"] == "idle"
        worker.cycle()
        run.refresh_from_db()
        assert run.state == "waiting"
        resume = poll()
        assert resume["X-Solvio-Action"] == "lookup" and resume["X-Solvio-Key"] == key
        response = dict(
            request=offer["X-Solvio-Checksum"],
            run=key,
            r_version="4.2.2",
            cuda=None,
            usage=dict(seconds=1.0, cpu_seconds=0.5, max_process_kib=512),
            output=output_for_step(run),
        )
        assert poll(key, "complete", json.dumps(response).encode())["X-Solvio-Action"] == "ack"
        worker.cycle()
        run.refresh_from_db()
    assert run.state == "complete" and len(run.results) == 2 and "worker" not in run.plan
    assert [r["usage"]["alias"] for r in run.results] == ["first", "second"]
    assert replay_sources(run)["single"]
    with pytest.raises(ValueError):
        run.inputs.pop()
        run.results.pop()
        run.plan["steps"].pop()
        replay_sources(run)


@pytest.mark.parametrize("tamper", ["saved_input", "future_fit", "prior_result", "source_version"])
def test_single_refuses_modified_checkpoint(native_pool, tamper):
    from solvio.compute_checks import checkpoint

    p = native_pool
    p.poll()
    run = start_single(p.shared, "remote")
    checkpoint(run, dict(output=output_for_step(run)))
    run.save()
    worker.cycle()
    run.refresh_from_db()
    if tamper == "source_version":
        run.plan["version"] = "unreviewed"
    elif tamper == "saved_input":
        run.inputs[1] = "[]"
    elif tamper == "future_fit":
        run.plan["single"]["candidates"]["crude"]["reference"][0][2] = 1.12
    else:
        run.results[0]["output"]["series"][0][2] = 1.04
    run.save()
    assert p.poll().status_code == 409
    s = p.shared
    assert s.client.get(f"{s.path}/{run.pk}/inputs/1", **s.headers).status_code == 409


@pytest.mark.parametrize("binary", [False, True])
def test_single_followups_depend_on_verified_shift_and_interval(monkeypatch, binary):
    from solvio import single_trials

    monkeypatch.setattr(single_trials, "projection", lambda primary, data, key, fit, number: key)
    policy = {"candidates": dict.fromkeys(["crude", "curve", "omit2", "interaction", "joint"])}
    primary = {"selection": {"transforms": ["category" if binary else "raw"]}}
    steps = [primary, {"test": "crude"}]

    def fit(point, *terms):
        return {"output": {"series": [[0, 60, point, 0.75, 2.25], *terms]}}

    results = [fit(1.5), fit(1.48)]

    def next_fit():
        return single_trials.following(policy, steps, ["unused"], results)

    assert next_fit() == "curve"
    results[1] = fit(2.15)
    assert next_fit() == "omit2"
    steps.extend([{"test": "omit2"}, {"test": "curve"}, {"test": "interaction"}])
    null = int(binary)
    results.extend(
        [
            fit(1.48),
            fit(1.5, [1, 60, 0.9 + null, null, 2 + null]),
            fit(1.5, [2, 60, null, null - 0.1, null + 0.1]),
        ]
    )
    assert next_fit() is None
    results[-2] = fit(1.5, [1, 60, 0.9 + null, null + 0.1, 2 + null])
    assert next_fit() == "joint"


def test_project_storage_adjustment_and_pinned_coverage(shared, settings):
    s = shared
    data = (
        b"notes\tage\tdose\tscore\n"
        + b"".join(
            f"hidden_{i}\t{i % 29 if i % 10 else 'NA'}\t{i % 23}\t{2 * (i % 23) + 8 * (i % 29) + i % 5}\n".encode()
            for i in range(10037)
        )
        + b"skip\t42\t5\tNA\n"
    )
    source = s.client.post(
        "/api/files",
        {"file": SimpleUploadedFile("panel.tsv", data), "project": s.project.pk},
        **s.headers,
    ).json()["files"][0]["versions"][0]
    pin = dict(id=source["id"], name="panel.tsv", number=1, sha256=source["sha256"])
    roles = ["Score", "dose", "age"]

    def coverage(keys=roles, **extra):
        return s.client.post(
            s.path + "/coverage",
            dict(inspection={**pin, **extra}, roles=keys),
            content_type="application/json",
            **s.headers,
        )

    assert coverage().json() == dict(total=10038, pairs=10037, complete=9033)
    assert coverage(["dose", "Dose", "age"]).status_code == 409
    assert coverage(["dose", "score", "wrong"]).status_code == 409
    assert coverage(sha256="a" * 64).status_code == 404
    assert coverage(number=2).status_code == 404
    s.turn.attachment = {"storageRoles": roles, "inspection": pin}
    s.turn.save()
    assert s.post(single={"checks": [], "alternatives": {}}).status_code == 409
    preview = s.post(execution="local").json()
    assert not LabComputation.objects.exists()
    assert "hidden_" not in str(preview)
    plan = preview["plan"]
    spec = plan["steps"][0]["selection"]
    assert spec["columns"] == [3, 2, 1]
    assert (spec["included"], spec["excluded"]) == (10037, 1)
    assert spec["reference"][0][1:3] == pytest.approx([9033, 2], abs=0.001)
    assert plan["single"]["candidates"]["available"] is True
    assert "impute" not in plan["single"]["candidates"]
    assert s.post(preview["approval"], execution="local").status_code == 202
    run = LabComputation.objects.get()
    assert "hidden_" not in run.inputs[0]
    assert json.loads(run.inputs[0])[:2] == [[0, 0, None], [11, 1, 1]]
    worker.verify_branch(run, 0)
    run.plan["storage"] = "0" * 64
    with pytest.raises(ValueError):
        worker.verify_branch(run, 0)
    from solvio import compute_checks

    run.refresh_from_db()
    compute_checks.checkpoint(run, dict(output=output_for_step(run)))
    run.save()
    path = f"{s.path}/{run.pk}/inputs/0"
    assert s.client.get(path, **s.headers).status_code == 200
    pending = worker.locked_tick(run.pk, s.lab.pk)
    trial = compute_checks.prepare_trial(pending)
    # A delayed Python fit cannot race pause, or publish a second refit.
    worker.change(run, "paused", "Paused")
    worker.locked_tick(run.pk, s.lab.pk, trial=trial)
    run.refresh_from_db()
    assert run.state == "paused" and len(run.inputs) == 1
    worker.change(run, "queued", "Resumed")
    worker.tick(run.pk, s.lab.pk)
    worker.locked_tick(run.pk, s.lab.pk, trial=trial)
    run.refresh_from_db()
    assert len(run.inputs) == 2 and run.plan["steps"][1]["test"] == "crude"
    worker.verify_branch(run, 1)
    run.results[0]["output"]["series"][0][2] += 1
    with pytest.raises(ValueError):
        worker.verify_branch(run, 1)
    settings.COMPUTE_LABS = set()
    assert coverage().status_code == 404


def test_storage_reference_limits_and_independent_r_estimates():
    import math

    from solvio.generated_contract import AdjustedRows
    from solvio.storage_regression import critical, fit

    # R qt(.975, df) at low, transition and high residual degrees of freedom.
    assert [critical(df) for df in (1, 2, 17, 30, 100, 50000)] == pytest.approx(
        [12.706204736, 4.302652730, 2.109815578, 2.042272456, 1.983971519, 1.960011431], abs=1e-7
    )
    # glm(y ~ x + z, family=binomial()) and exponentiated confint.default.
    x = [i % 17 for i in range(1, 401)]
    z = [i % 23 for i in range(1, 401)]
    y = [int(i % 71 < 18 + i % 17 + i % 23) for i in range(1, 401)]
    assert fit([y, x, z], True) == pytest.approx(
        [0, 400, math.exp(0.05901171745208), 1.01677013789, 1.10671078912], rel=1e-6
    )
    for invalid in ([y, x, x], [[int(a > 7) for a in x], x, z], [[1] * 400, x, z]):
        with pytest.raises(ValueError):
            fit(invalid, True)
    rows = [[1, 2, None]] * 200000
    assert len(AdjustedRows.validate_json(json.dumps(rows), strict=True)) == 200000
    with pytest.raises(ValueError):
        AdjustedRows.validate_json(json.dumps(rows + [[1, 2, None]]), strict=True)


def test_resumable_input_validates_assignment_prefix_and_cancellation(native_pool, monkeypatch):
    import hashlib

    from solvio import worker_pool

    p = native_pool
    monkeypatch.setattr(worker_pool, "PART", 64)
    headers = dict(HTTP_X_SOLVIO_PARTS="1")
    p.poll(**headers)
    run = submit(p.shared)
    worker.cycle()
    one = p.poll(**headers)
    key = one["X-Solvio-Key"]
    assert one["X-Solvio-Action"] == "part" and one["X-Solvio-Offset"] == "0"
    assert (
        len(one.content) == 64 and one["X-Solvio-Part"] == hashlib.sha256(one.content).hexdigest()
    )
    resume = dict(headers, HTTP_X_SOLVIO_RESUME=f"{key}:64:{one['X-Solvio-Part']}")
    assert p.poll(**resume, HTTP_X_SOLVIO_INSTALLATION="b" * 64).status_code == 403
    assert p.poll().status_code == 409
    two = p.poll(**resume)
    assert two["X-Solvio-Offset"] == "64" and two.content == p.poll(**resume).content
    assert two["X-Solvio-Packed"] == one["X-Solvio-Packed"]
    for prefix in (f"{key}:64:damaged", f"old:64:{one['X-Solvio-Part']}"):
        assert p.poll(**headers, HTTP_X_SOLVIO_RESUME=prefix).content == one.content
    assert p.poll(**headers, HTTP_X_SOLVIO_RESUME="bad").status_code == 400
    run.refresh_from_db()
    assert one.content + two.content == bytes(run.transfer[:128])
    assert hashlib.sha256(run.transfer).hexdigest() == one["X-Solvio-Packed"]
    LabComputation.objects.filter(pk=run.pk).update(transfer=b"broken")
    assert p.poll(**resume).status_code == 409
    assert p.cancel(run).status_code == 200
    worker.cycle()
    assert p.poll(**resume)["X-Solvio-Action"] == "cancel"
    assert p.poll(key, "cancelled", **headers)["X-Solvio-Action"] == "ack"
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "cancelled" and not run.transfer


def stream_proposal(s):
    data = b"score,dose,age,notes\n" + b"".join(
        f"{3 * (i % 23) + i % 29 + i % 7},{i % 23},{i % 29 if i % 10 else 'NA'},secret\n".encode()
        for i in range(300)
    )
    files = s.client.post(
        "/api/files",
        {"file": SimpleUploadedFile("study2.csv", data), "project": s.project.pk},
        **s.headers,
    ).json()["files"]
    pin = next(f for f in files if f["name"] == "study2.csv")["versions"][0]
    s.turn.attachment = dict(
        inspection=dict(id=pin["id"], name="study2.csv", number=1, sha256=pin["sha256"]),
        streamRoles=["score", "dose", "age"],
    )
    s.turn.save()
    return s.post().json()


def test_stream_checkpoint_resume_and_dataset(shared, monkeypatch):
    from solvio import library_storage, stream_jobs, stream_stats

    s = shared
    monkeypatch.setattr(stream_stats, "BATCH", 71)
    draft = stream_proposal(s)
    assert "secret" not in str(draft)
    assert s.post(draft["approval"], execution="remote").status_code == 409
    assert s.post(draft["approval"]).status_code == 202
    run = LabComputation.objects.get()
    path = f"{s.path}/{run.pk}"

    def action(a):
        return s.client.post(path, {"action": a}, content_type="application/json", **s.headers)

    first = worker.locked_tick(run.pk, s.lab.pk)

    def pause(update):
        worker.locked_tick(run.pk, s.lab.pk, stream=update)
        assert action("pause").status_code == 200
        return None

    stream_jobs.advance(first, pause)
    run.refresh_from_db()
    assert run.plan["stream"]["counts"] == [71]
    assert run.state == "paused" and len(run.inputs[0]) == 1
    assert s.client.get(path + "/programs", **s.headers).status_code == 409
    assert action("resume").status_code == 200
    # A stale concurrent reader cannot advance the next checkpoint.
    stream_jobs.advance(first, lambda update: worker.locked_tick(run.pk, s.lab.pk, stream=update))
    run.refresh_from_db()
    assert run.plan["stream"]["counts"] == [71]
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "complete" and len(run.inputs[0]) == 5
    result = run.plan["stream"]["report"]["cohorts"][0]
    assert (result["complete"], result["pairs"], result["total"]) == (270, 300, 300)
    # Independent R lm(score ~ dose + age), then add I(dose^2) on the same rows.
    for key, estimate, se in [
        ("primary", 2.968271219563660, 0.0182506598036394),
        ("quadratic", -0.00180801421577634, 0.00308369888103908),
    ]:
        actual = result["tests"][key]
        assert [actual["estimate"], actual["se"]] == pytest.approx([estimate, se], rel=1e-9)
    export = s.client.get(path + "/programs", **s.headers).json()
    assert "outcome" not in export["moments"]["groups"][0]
    assert "secret" not in str(export)
    s.client.post(path + "/dataset/0", {}, content_type="application/json", **s.headers)
    saved = LibraryVersion.objects.get(file__name__startswith="analysis-")
    rows = library_storage.read(saved).splitlines()
    assert len(rows) == 271 and rows[0] == b"score,dose,age"
    assert b"secret" not in b"".join(rows)
    assert (
        s.client.post(
            path + "/dataset/0", {}, content_type="application/json", **s.headers
        ).status_code
        == 409
    )
    run.inputs[0].pop()
    run.save()
    assert s.client.get(path + "/programs", **s.headers).status_code == 409
    assert (
        s.client.post(
            path + "/dataset/0", {}, content_type="application/json", **s.headers
        ).status_code
        == 409
    )


@pytest.mark.parametrize("mode", ["cancel", "revoke", "tamper", "corrupt"])
def test_stream_refuses_unapproved_continuation(shared, mode):
    from solvio import library_storage, stream_jobs

    s = shared
    draft = stream_proposal(s)
    s.post(draft["approval"])
    run = LabComputation.objects.get()
    pending = worker.locked_tick(run.pk, s.lab.pk)
    if mode == "cancel":
        assert (
            s.client.post(
                f"{s.path}/{run.pk}",
                {"action": "cancel"},
                content_type="application/json",
                **s.headers,
            ).status_code
            == 200
        )
    elif mode == "revoke":
        s.member.delete()
    elif mode == "corrupt":
        (library_storage.root() / library_storage.key(run.source)).write_bytes(b"changed")
    else:
        pending.plan["stream"]["roles"].reverse()
        pending.save(update_fields=["plan"])
    stream_jobs.advance(pending, lambda update: worker.locked_tick(run.pk, s.lab.pk, stream=update))
    run.refresh_from_db()
    assert run.inputs == [[]] and "report" not in run.plan["stream"]
    assert (
        run.state
        == dict(cancel="cancelled", revoke="blocked", tamper="failed", corrupt="blocked")[mode]
    )


@pytest.mark.parametrize("mode", ["valid", "mismatch", "cancel", "policy"])
@pytest.mark.parametrize("bundle", [False, True])
def test_clinical_agent_stages(native_pool, mode, bundle):
    import gzip

    from deploy.worker import clinical
    from solvio.visit_contract import digest

    p = native_pool
    s = p.shared
    data = b"response,arm,age,notes\n" + b"".join(
        f"{int(i % 7 < 3 + i % 2)},{i % 2},{i % 11},private\n".encode() for i in range(300)
    )
    files = s.client.post(
        "/api/files",
        {"file": SimpleUploadedFile("clinical.csv", data), "project": s.project.pk},
        **s.headers,
    ).json()["files"]
    pin = next(f for f in files if f["name"] == "clinical.csv")["versions"][0]
    s.turn.attachment = dict(
        inspection=dict(id=pin["id"], name="clinical.csv", number=1, sha256=pin["sha256"]),
        streamRoles=["arm", "age"] if bundle else ["response", "arm", "age"],
        streamKind="outcomes" if bundle else "binary",
    )
    s.turn.save()
    p.poll()
    assert s.post().json()["plan"]["environment"]["backend"] == "stream"
    config = json.loads(p.cfg.read_text())
    config.update(public_sources=[pin["sha256"]], stream_images=[p.image])
    p.cfg.write_text(json.dumps(config))
    if bundle:
        assert s.post().json()["plan"]["environment"]["backend"] == "stream"
        config["model_images"] = [p.image]
        p.cfg.write_text(json.dumps(config))
    draft = s.post().json()
    assert draft["plan"]["environment"]["backend"] == "solvio"
    assert s.post(draft["approval"]).status_code == 202
    run = LabComputation.objects.get()
    worker.cycle()
    for i, stage in enumerate(["risk", "odds", "adjusted"]):
        worker.cycle()
        offer = p.poll()
        assert offer["X-Solvio-Action"] == "submit"
        raw = gzip.decompress(offer.content)
        job = json.loads(raw)
        assert job["stage"] == stage and "private" not in raw.decode()
        assert job["method"] == ("clinical_models" if bundle else "clinical")
        assert len(job["rows"]) == 22
        key = job["key"]
        assert p.poll(key, "running")["X-Solvio-Action"] == "lookup"
        if i == 1:
            if mode == "cancel":
                p.cancel(run)
                assert p.poll(key, "running")["X-Solvio-Action"] == "cancel"
                p.poll(key, "cancelled")
                worker.cycle()
                run.refresh_from_db()
                assert run.state == "cancelled" and len(run.plan["stream"]["verified"]) == 1
                return
            if mode == "policy":
                p.cfg.write_text(json.dumps(dict(config, stream_images=[], model_images=[])))
                worker.cycle()
                run.refresh_from_db()
                assert run.state == "blocked" and "report" not in run.plan["stream"]
                return
            p.agent.refresh_from_db()
            p.agent.seen = timezone.now() - timedelta(minutes=2)
            p.agent.save()
            worker.cycle()
            run.refresh_from_db()
            assert run.state == "waiting"
            assert p.poll()["X-Solvio-Action"] == "lookup"
            assert run.plan["remote_run"] == key
        out = clinical.execute(stage, job["rows"])
        if mode == "mismatch" and i == 1:
            out["effect"]["estimate"] += 0.01
        envelope = dict(
            run=key,
            request=digest(raw.decode()),
            r_version="4.2.2",
            usage=dict(seconds=1, cpu_seconds=1, max_process_kib=1234),
            cuda=None,
            output=out,
        )
        assert p.poll(key, "complete", json.dumps(envelope).encode())["X-Solvio-Action"] == "ack"
        worker.cycle()
        run.refresh_from_db()
        if i == 1 and mode == "mismatch":
            assert run.state == "failed" and "report" not in run.plan["stream"]
            return
        assert len(run.plan["stream"]["verified"]) == i + 1
    assert run.state == "complete"
    replay = s.client.get(f"{s.path}/{run.pk}/programs", **s.headers).json()["moments"]
    assert len(replay["stages"]) == 3 and "outputs" not in replay["groups"][0]
    if bundle:
        from deploy.worker import clinical_models

        assert "outputs" not in replay["groups"][0]["endpoints"][0]
        assert replay["report"] == clinical_models.report(replay["groups"], replay["endpoints"])
    else:
        assert replay["report"] == clinical.report(replay["groups"], replay["roles"], "binary")


def test_clinical_two_file_restart_inside_participant(shared, monkeypatch):
    from solvio import stream_jobs, stream_stats

    s = shared

    def pin(name, slope):
        payload = b"pid,week,y\n" + b"".join(
            f"{i},{t},{i + t * slope}\n".encode() for i in range(50) for t in (0, 1, 5)
        )
        files = s.client.post(
            "/api/files",
            {"project": s.project.pk, "file": SimpleUploadedFile(name, payload)},
            **s.headers,
        ).json()["files"]
        version = next(f for f in files if f["name"] == name)["versions"][0]
        return dict(id=version["id"], name=name, sha256=version["sha256"], number=1)

    s.turn.attachment = dict(
        inspection=pin("a.csv", 2),
        joinedSource=pin("b.csv", -1),
        streamKind="longitudinal",
        streamRoles=["y", "week", "pid"],
    )
    s.turn.save()
    monkeypatch.setattr(stream_stats, "BATCH", 43)
    draft = s.post().json()
    assert s.post(draft["approval"]).status_code == 202
    run = LabComputation.objects.get()

    def interrupt(update):
        worker.locked_tick(run.pk, s.lab.pk, stream=update)

    initial = worker.locked_tick(run.pk, s.lab.pk)
    stream_jobs.advance(initial, interrupt)
    run.refresh_from_db()
    assert json.loads(run.inputs[0][0])["subject"]["n"] == 1
    worker.cycle()
    worker.cycle()
    worker.cycle()
    run.refresh_from_db()
    assert len(run.plan["stream"]["verified"]) == 1
    path = f"{s.path}/{run.pk}"
    for action in ["pause", "resume"]:
        assert (
            s.client.post(
                path, dict(action=action), content_type="application/json", **s.headers
            ).status_code
            == 200
        )
        worker.cycle()
    worker.cycle()
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "complete"
    info = run.plan["stream"]
    assert info["counts"] == [150, 150]
    assert [c["trajectory"]["effect"]["estimate"] for c in info["report"]["cohorts"]] == [2, -1]
    exported = s.client.get(path + "/programs", **s.headers).json()["moments"]
    assert all("subject" not in g and g["participants"] == 50 for g in exported["groups"])
    assert len(exported["stages"]) == 4
    assert (
        s.client.post(
            path + "/dataset/1", {}, content_type="application/json", **s.headers
        ).status_code
        == 200
    )


@pytest.mark.parametrize("mismatch", [False, True])
def test_trajectory_third_source_read_only_after_lock(shared, monkeypatch, mismatch):
    import random
    import uuid

    from solvio import library_storage, stream_jobs

    s = shared

    def pin(i):
        rng = random.Random(i)
        records = ["id,time,score"]
        for p in range(100):
            base = rng.gauss(10, 3) + (4 if i else 0)
            slope = rng.gauss(0.2, 0.3)
            for t in (0, 1, 3, 4, 7):
                records.append(f"{p},{t},{base + slope * t + rng.gauss(0, 1)}")
        name = f"test{i}.csv"
        files = s.client.post(
            "/api/files",
            {
                "project": s.project.pk,
                "file": SimpleUploadedFile(name, "\n".join(records).encode()),
            },
            **s.headers,
        ).json()["files"]
        version = next(f for f in files if f["name"] == name)["versions"][0]
        return dict(id=version["id"], name=name, sha256=version["sha256"], number=1)

    a, b, c = map(pin, range(3))
    s.turn.attachment = dict(
        inspection=a,
        joinedSource=b,
        additionalSources=[c],
        streamRoles=["score"],
        streamKind="trajectoryAuto",
    )
    if mismatch:
        s.turn.attachment["streamLock"] = "f" * 64
    s.turn.save()
    opened = []
    original = library_storage.open_source

    def watch(version):
        if str(version.pk) == c["id"]:
            run = LabComputation.objects.get()
            stream_jobs.verify(run)
            assert run.plan["stream"]["protocol"]["selected"] in ("offset", "drift")
            assert run.plan["stream"]["verified"][-1]["protocol"]
            opened.append(version.pk)
        return original(version)

    monkeypatch.setattr(library_storage, "open_source", watch)
    draft = s.post().json()
    assert s.post(draft["approval"]).status_code == 202
    run = LabComputation.objects.get()
    for _ in range(14):
        worker.cycle()
    run.refresh_from_db()
    assert not opened and run.inputs[2] == []
    if mismatch:
        assert run.state == "failed" and "not opened" in run.note
        return
    assert run.plan["stream"]["counts"] == [500, 500, 0]
    assert len(run.plan["stream"]["verified"]) == 12
    locked = run.plan["stream"]["protocol"]
    assert locked["threshold"] == 0.05
    worker.cycle()
    assert len(opened) == 1
    worker.cycle()
    run.refresh_from_db()
    assert run.state == "complete"
    assert run.plan["stream"]["report"]["confirmation"]["protocol"] == locked
    assert run.confirmation_source_id
    other = Turn.objects.get(pk=s.turn.pk)

    other.pk = uuid.uuid4()
    other.save(force_insert=True)
    assert (
        s.client.post(
            s.path, {"origin": str(other.pk)}, content_type="application/json", **s.headers
        ).status_code
        == 409
    )
    run.confirmation_source.delete()
    assert not LabComputation.objects.filter(pk=run.pk).exists()
