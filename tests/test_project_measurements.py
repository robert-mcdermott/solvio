import asyncio
import base64
import hashlib
import io
import json
from statistics import fmean
from uuid import uuid4

import httpx
import pytest
from asgiref.sync import async_to_sync, sync_to_async
from django.contrib.auth.models import User
from django.test import Client
from PIL import Image

from deploy.analysis.bootstrap import analyze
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


@pytest.fixture
def completed_run(client, project, monkeypatch):
    output = io.BytesIO()
    Image.new("RGB", (1800, 900)).save(output, format="PNG")
    png = output.getvalue()

    async def dispatch(plan, data, update):
        observed = [v for v in data.values if v is not None]
        return {
            "tasks": 2,
            "estimate": fmean(observed),
            "interval95": [min(observed), max(observed)]
            if min(observed) != max(observed)
            else None,
            "included": len(observed),
            "excluded": len(data.values) - len(observed),
            "input": plan["spec"]["input"],
            "session": str(uuid4()),
            "profile": profile().verify(method()),
            "sha256": hashlib.sha256(png).hexdigest(),
            "histogram": base64.b64encode(png).decode(),
        }

    monkeypatch.setattr(workflow, "dispatch", dispatch)

    def run(values=(1, 2, None), column="Score", unit="points", parent=None, key=None):
        if not key:
            key = save(
                client,
                project,
                data={"column": column, "values": values, "unit": unit},
                parent=parent,
            ).json()["id"]
        preview = finish(chat(client, project, {"action": "measure", "artifact": key}))
        return finish(
            chat(
                client,
                project,
                {
                    "action": "runMean",
                    "after": str(preview.pk),
                    "digest": preview.plan["pipelineReview"]["digest"],
                },
                str(preview.thread_id),
            )
        )

    return run


def results(client, project):
    response = client.get(f"/api/projects/{project.pk}/measurements")
    assert response.status_code == 200, response.content
    return response.json()["rows"]


def comparison(rows):
    return {
        "action": "compareMeans",
        "confirmed": True,
        "missingReviewed": True,
        "selections": [
            {"label": f"Group {index}", "run": row["run"], "checksum": row["checksum"]}
            for index, row in enumerate(rows)
        ],
    }


def test_compare_across_project_threads_and_versions(client, project, completed_run, monkeypatch):
    first = completed_run()
    key = first.plan["pipelineReview"]["spec"]["artifact"]
    rerun = completed_run(key=key)
    completed_run([3, 3, 3], parent=key)
    completed_run([-2, 0, 4, None])
    monkeypatch.setattr(
        workflow, "offer", lambda: pytest.fail("Comparisons must never probe the runner")
    )
    rows = results(client, project)
    assert len(rows) == 3 and rows[-1]["run"] == str(rerun.pk)
    assert rows[1]["spec"]["version"] == 2 and rows[1]["interval95"] is None
    assert "histogram" not in json.dumps(rows) and "values" not in json.dumps(rows)
    action = comparison(rows[::-1])
    saved = finish(chat(client, project, action))
    review = saved.plan["pipelineReview"]
    assert [r["estimate"] for r in review["rows"]] == [1.5, 3, pytest.approx(2 / 3)]
    assert [r["spec"]["excluded"] for r in review["rows"]] == [1, 0, 1]
    assert (
        client.get(f"/api/conversations/{saved.thread_id}").json()["turns"][0]["plan"][
            "pipelineReview"
        ]
        == review
    )
    assert RunnerEvent.objects.filter(outcome="verified").count() == 4


@pytest.mark.parametrize(
    "field,value,reason", [("unit", "Points", "Units"), ("column", "Week 4", "Endpoint")]
)
def test_incompatible_labels(client, project, completed_run, field, value, reason):
    completed_run()
    completed_run([4, 5], **{field: value})
    response = chat(client, project, comparison(results(client, project)))
    assert response.status_code == 409 and reason in response.content.decode()


def test_reject_unreviewed_or_stale_comparison(client, project, completed_run):
    first = completed_run()
    completed_run([5, 6])
    rows = results(client, project)
    action = comparison(rows)
    assert chat(client, project, {**action, "confirmed": False}).status_code == 409
    assert chat(client, project, {**action, "missingReviewed": False}).status_code == 409
    assert chat(client, project, comparison(rows[:1])).status_code == 400
    assert chat(client, project, comparison([rows[0], rows[0]])).status_code == 409
    assert chat(client, project, {**action, "estimate": 0}).status_code == 400
    assert (
        chat(client, project, comparison([{**rows[0], "checksum": "f" * 64}, rows[1]])).status_code
        == 409
    )
    other = Project.objects.create(owner=project.owner, title="Other")
    assert not results(client, other)
    assert chat(client, other, action).status_code == 409
    first.plan["pipelineReview"]["result"]["estimate"] = 999
    first.save(update_fields=["plan"])
    assert len(results(client, project)) == 1
    assert chat(client, project, action).status_code == 409
    project.artifacts.all().delete()
    assert not results(client, project)


def test_measurement_inventory_private_in_lab(client, project, settings, completed_run):
    lead = project.owner
    lab = Lab.objects.create(owner=lead, name="Study", policy=policy_for({"default": []}))
    project.lab = lab
    project.save()
    settings.MEASUREMENT_LAB_ID = str(lab.pk)
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    completed_run()
    completed_run([3, 5])
    action = comparison(results(client, project))
    reviewed_series(client, project, [[0, 3, 4, 5], [1, 2, None, 3]])
    visits = {**comparison(visit_results(client, project)), "action": "compareVisits"}
    assert len(visits["selections"]) == 1
    colleague = User.objects.create_user("colleague")
    Membership.objects.create(lab=lab, user=colleague, role="editor")
    client.force_login(colleague)
    assert not visit_results(client, project)
    assert chat(client, project, visits).status_code == 409
    assert not results(client, project)
    assert chat(client, project, action).status_code == 409


PAIRED = {
    "baseline": "Initial",
    "followup": "Week 8",
    "unit": "points",
    "confirmed": True,
    "pairs": [[7, 4], "missingBaseline", [4, 5], "missingFollowup", "missingBoth", [0, 0]],
}


@pytest.mark.parametrize(
    "invalid",
    [
        {"baseline": "week 8"},
        {"followup": "\tVisit"},
        {"confirmed": False},
        {"confirmed": 1},
        {"pairs": [[1, 2], "missingBoth"]},
        {"pairs": [[1, 2], [1, None]]},
        {"pairs": [[1, 2], [1, 2, 3]]},
        {"pairs": [[1, 2], [-1e12, 1e12]]},
        {"pairs": [[1, 2], [True, 1]]},
        {"ids": ["sensitive"]},
        {"values": [1, 2]},
        {"pairs": [[1, 2]] * 2001},
    ],
)
def test_invalid_pairs(client, project, invalid):
    assert save(client, project, data={**PAIRED, **invalid}).status_code == 400


def test_paired_workflow(client, project, completed_run):
    key = save(client, project, data=PAIRED).json()["id"]
    data = client.get(path(project) + "/" + key).json()
    run = completed_run(key=key).plan["pipelineReview"]
    assert "pairs" not in json.dumps(run)
    assert run["spec"]["paired"] == {
        "baseline": "Initial",
        "followup": "Week 8",
        "baselineMean": pytest.approx(11 / 3),
        "followupMean": 3,
        "missingBaseline": 1,
        "missingFollowup": 1,
        "missingBoth": 1,
        "digest": data.pop("pairDigest"),
    }
    assert data == PAIRED
    assert run["result"]["estimate"] == pytest.approx(-2 / 3)
    assert run["result"]["interval95"] == [-3, 1]
    assert run["spec"]["included"] == run["spec"]["excluded"] == 3
    reversed_visits = {**PAIRED, "baseline": "Week 8", "followup": "Initial"}
    assert save(client, project, parent=key, data=reversed_visits).status_code == 409
    assert save(client, project, parent=key).status_code == 409
    second = save(client, project, parent=key, data={**PAIRED, "pairs": [[0, 5], [1, 6]]}).json()[
        "id"
    ]
    completed_run(key=second)
    rows = results(client, project)
    assert rows[0]["interval95"] is None
    assert chat(client, project, {**comparison(rows), "missingReviewed": False}).status_code == 409
    finish(chat(client, project, comparison(rows)))
    completed_run(column="Week 8 − Initial")
    assert chat(client, project, comparison(results(client, project)[:2])).status_code == 409

    # Changes, visit means and missing counts stay identical. The trajectories do not.
    item = ArtifactRevision.objects.get(pk=key)
    raw = json.loads(item.report)
    raw["data"]["pairs"][0] = [8, 5]
    raw["data"]["pairs"][2] = [3, 4]
    report = json.dumps(raw)
    ArtifactRevision.objects.filter(pk=key).update(
        report=report, report_sha256=workflow.digest(report)
    )
    assert all(row["spec"]["artifact"] != key for row in results(client, project))


def test_paired_projection_resamples_participants():
    # Marginal visit means would use different participants if partial scores leaked in.
    rows = [[42, 36], [None, 99], [31, 36], [0, 0], [75, None], [None, None], [12, 15]]
    data = workflow.PairedInput.model_validate(
        {
            **PAIRED,
            "pairs": [
                [42, 36],
                "missingBaseline",
                [31, 36],
                [0, 0],
                "missingFollowup",
                "missingBoth",
                [12, 15],
            ],
        }
    )
    runner_rows = json.loads(data.projection().data())
    assert runner_rows == [[-6], [None], [5], [0], [None], [None], [3]]
    assert analyze(runner_rows, "bootstrap_mean", 42) == analyze(rows, "paired_change", 42)


SERIES = {
    "schedule": {"endpoint": "Fatigue", "days": [0, 7, 14, 28], "tolerance": 2, "target": 28},
    "unit": "points",
    "confirmed": True,
    "outside": 1,
    "tracks": [
        [{"day": -2, "score": 8}, None, None, {"day": 30, "score": 4}],
        [{"day": 0, "score": 0}, {"day": 9, "score": 3}, None, {"day": 27, "score": 2}],
        [{"day": 2, "score": 4}, {"day": 7, "score": None}, None, None],
        [None, {"day": 5, "score": 7}, None, {"day": 26, "score": 3}],
        [None, None, None, None],
    ],
}


def test_longitudinal_workflow(client, project, completed_run):
    key = save(client, project, data=SERIES).json()["id"]
    saved = client.get(path(project) + "/" + key).json()
    run = completed_run(key=key).plan["pipelineReview"]
    assert "tracks" not in json.dumps(run)
    assert run["result"]["estimate"] == -1
    p = run["spec"]["paired"]
    assert p["digest"] == saved.pop("pairDigest") and saved == SERIES
    assert p["missingBaseline"] == p["missingFollowup"] == p["missingBoth"] == 1
    summary = p["longitudinal"]
    assert summary["participants"] == 5 and summary["complete"] == 0
    assert summary["intermittent"] == 3 and summary["trailing"] == 1 and summary["unobserved"] == 1
    assert summary["visits"][1] == {
        "day": 7,
        "observed": 2,
        "absent": 2,
        "missingScore": 1,
        "retained": 1,
        "mean": 5,
        "change": 3,
    }
    assert summary["visits"][2]["mean"] is None and summary["visits"][2]["change"] is None
    assert summary["visits"][3]["change"] == -1 and summary["visits"][3]["mean"] == 3
    changed = {**SERIES, "schedule": {**SERIES["schedule"], "tolerance": 3}}
    assert save(client, project, parent=key, data=changed).status_code == 409
    completed_run(key=save(client, project, data=changed).json()["id"])
    response = chat(client, project, comparison(results(client, project)))
    assert response.status_code == 409 and "windows" in response.content.decode()
    version = save(client, project, parent=key, data=SERIES).json()["id"]
    completed_run(key=version)
    rows = results(client, project)
    finish(chat(client, project, comparison([rows[0], rows[-1]])))


@pytest.mark.parametrize(
    "invalid",
    [
        {"days": [0, 4, 14, 28]},
        {"days": [0, 7, 28, 14]},
        {"days": [0, 28]},
        {"target": 0},
        {"target": 7},
        {"days": [1, 7, 14, 28]},
        {"tolerance": 1},
        {"tolerance": -1},
        {"endpoint": " Fatigue"},
    ],
)
def test_invalid_schedule(client, project, invalid):
    assert (
        save(
            client, project, data={**SERIES, "schedule": {**SERIES["schedule"], **invalid}}
        ).status_code
        == 400
    )


@pytest.mark.parametrize(
    "invalid",
    [
        {"outside": 0},
        {"confirmed": False},
        {"tracks": [*SERIES["tracks"], [None, None]]},
        {"tracks": [*SERIES["tracks"], [None, None, None, {"day": 30, "score": "4"}]]},
        {
            "tracks": [
                *SERIES["tracks"],
                [None, None, None, {"day": 30, "score": 4, "id": "private"}],
            ]
        },
    ],
)
def test_invalid_assessments(client, project, invalid):
    assert save(client, project, data={**SERIES, **invalid}).status_code == 400


def visit_results(client, project):
    response = client.get(f"/api/projects/{project.pk}/measurements?view=visits")
    assert response.status_code == 200
    return response.json()["rows"]


def reviewed_series(client, project, rows, **changes):
    days = [0, 7, 14, 28]
    data = {
        **SERIES,
        "outside": 0,
        "tracks": [
            [
                {"day": day, "score": score} if score is not None else None
                for day, score in zip(days, row, strict=True)
            ]
            for row in rows
        ],
        **changes,
    }
    key = save(client, project, data=data).json()["id"]
    return finish(chat(client, project, {"action": "measure", "artifact": key}))


def test_visit_sensitivity_uses_a_fixed_population(client, project, settings, monkeypatch):
    settings.MEASUREMENT_USER_ID = ""
    monkeypatch.setattr(workflow, "offer", lambda: pytest.fail("No runner needed"))
    first = reviewed_series(
        client, project, [[10, 8, 7, 4], [0, 4, 5, 2], [20, None, 40, 50], [None, 1, 6, 8]]
    )
    reviewed_series(client, project, [[2, 4, 5, 3], [0, 0, 0, 2]])
    review(client, project)
    assert not results(client, project)
    rows = visit_results(client, project)
    assert len(rows) == 2 and rows[1]["run"] == str(first.pk)
    assert all(r["verifiedVisits"] for r in rows)
    assert rows[1]["completeChanges"] == [0, 1, 1, -2]
    assert rows[0]["completeChanges"] == [0, 1, 1.5, 1.5]
    coverage = rows[1]["spec"]["paired"]["longitudinal"]
    assert coverage["complete"] == 2 and coverage["visits"][3]["change"] == pytest.approx(26 / 3)
    assert "tracks" not in json.dumps(rows) and "session" not in rows[1]
    assert chat(client, project, comparison(rows)).status_code == 409
    action = {**comparison(rows), "action": "compareVisits"}
    assert chat(client, project, {**action, "missingReviewed": False}).status_code == 409
    assert chat(client, project, {**action, "completeChanges": [0]}).status_code == 400
    saved = finish(chat(client, project, action))
    assert saved.plan["pipelineReview"]["rows"][1]["completeChanges"] == [0, 1, 1, -2]
    project.artifacts.all().delete()
    assert not visit_results(client, project)
    assert chat(client, project, action).status_code == 409
    assert (
        client.get(f"/api/conversations/{saved.thread_id}").json()["turns"][0]["plan"][
            "pipelineReview"
        ]
        == saved.plan["pipelineReview"]
    )


def test_visit_gaps_require_review_even_if_target_complete(client, project, completed_run):
    plan = reviewed_series(client, project, [[4, 5, 3, 1], [2, 8, None, 3]]).plan["pipelineReview"]
    completed_run(key=plan["spec"]["artifact"])
    rows = visit_results(client, project)
    assert rows[0]["spec"]["excluded"] == 0
    assert rows[0]["completeChanges"] == [None] * 4
    assert results(client, project)[0]["completeChanges"] == [None] * 4
    action = {**comparison(rows), "action": "compareVisits"}
    assert chat(client, project, {**action, "missingReviewed": False}).status_code == 409
    finish(chat(client, project, action))
    other = Project.objects.create(owner=project.owner, title="Other")
    assert not visit_results(client, other)
    assert chat(client, other, action).status_code == 409
    reviewed_series(
        client,
        project,
        [[4, 5, 3, 1], [2, 8, None, 3]],
        schedule={**SERIES["schedule"], "tolerance": 0},
    )
    assert (
        chat(
            client,
            project,
            {**comparison(visit_results(client, project)), "action": "compareVisits"},
        ).status_code
        == 409
    )
    assert (
        chat(
            client, project, {**comparison(results(client, project)), "action": "compareVisits"}
        ).status_code
        == 409
    )


@pytest.mark.parametrize("discussion", [False, True])
def test_verified_cohort_pubmed_interpretation(
    client, project, completed_run, monkeypatch, europe_pubmed, discussion
):
    from solvio import agent, evidence
    from solvio.catalog import routes
    from solvio.search_policy import signature

    completed_run()
    completed_run([2, 4, 6])
    action = comparison(results(client, project))
    action["selections"][0]["label"] = "Private study name"
    saved = finish(chat(client, project, action))
    review = saved.plan["pipelineReview"]
    ref = {
        "turn": str(saved.pk),
        "digest": review["digest"],
        "modelVersion": routes()["default"].fingerprint,
        "reference": 1,
        "terms": ["mobility", "rehabilitation"],
        "discussion": discussion,
        "synthetic": True,
    }

    def send(selection=ref, **extra):
        return client.post(
            "/api/chat",
            {
                "mode": "research",
                "question": "How comparable is follow-up?",
                "thread": str(saved.thread_id),
                "project": str(project.pk),
                "searchPolicy": signature(),
                "tools": ["PubMed"],
                "cohortRef": selection,
                **extra,
            },
            content_type="application/json",
        )

    for patch in [
        {"reference": 3},
        {"terms": ["private@example.com"]},
        {"digest": "0" * 64},
        {"modelVersion": "0" * 64},
        {"turn": str(uuid4())},
    ]:
        assert send(ref | patch).status_code == 409
    for patch in [{"tools": []}, {"mode": "chat"}, {"context": ["notes"]}, {"attachment": None}]:
        assert send(**patch).status_code == 400
    calls = []

    async def retrieve(kind, terms, *, screen=False, screen_pool=False, prior=()):
        calls.append((kind, terms))
        assert terms == ref["terms"]
        trace = {"kind": kind, "query": "mobility AND rehabilitation", "kept": 1, "count": 1}
        return [trace], [
            {
                "kind": kind,
                "key": "PMID 99",
                "title": "Walking",
                "excerpt": "Follow-up varied. Outcomes were assessed after six weeks.",
                "url": "https://pubmed.ncbi.nlm.nih.gov/99/",
            }
        ]

    async def generate(system, messages, **kwargs):
        calls.append(kwargs["stage"])
        assert len(messages) == 1 and "Private study name" not in str(messages)
        payload = json.loads(messages[0]["content"])
        data = payload["results"]
        assert data["reference"] == 2 and data["synthetic"]
        assert data["cohorts"][0]["difference"] == 2.5
        assert data["cohorts"][1]["excluded"] == 1
        assert (
            not {"run", "input", "artifact", "session", "project", "label", "title"} & data.keys()
        )
        assert payload["records"][0]["passages"]["2"] == "Outcomes were assessed after six weeks."
        if kwargs["stage"] == "review":
            assert "question" not in payload and len(payload["proposals"]) == 1
            assert payload["proposals"][0]["selectedText"] == payload["records"][0]["passages"]["2"]
            yield json.dumps(
                {
                    "checks": [
                        {
                            "record": 1,
                            "verdict": "support",
                            "reason": "Same visit.",
                            "challenge": None,
                        }
                    ]
                }
            )
            return
        yield json.dumps(
            {
                "interpretation": "Group 1 had a higher mean than group 2.",
                "studies": [
                    {
                        "record": 1,
                        "passage": 2,
                        **(
                            {"finding": "Outcomes were assessed after six weeks."}
                            if discussion
                            else {}
                        ),
                        "comparison": "The study reports six weeks of follow-up. The local timing is unknown.",
                    }
                ],
            }
        )

    monkeypatch.setattr(evidence, "retrieve", retrieve)
    monkeypatch.setattr(agent, "generate", generate)
    response = send()
    assert response.status_code == 202, response.content
    turn = Turn.objects.get(pk=response.json()["id"])
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    turn.refresh_from_db()
    assert turn.status == "awaiting" and not calls
    assert "Private study name" not in json.dumps(turn.plan)
    assert (
        client.post(
            f"/api/runs/{turn.pk}/decision",
            {"decision": "approve"},
            content_type="application/json",
        ).status_code
        == 200
    )
    turn.refresh_from_db()
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    turn.refresh_from_db()
    assert turn.status == "complete", turn.notice
    assert calls == [("PubMed", ref["terms"]), "answer"] + (["review"] if discussion else [])
    if discussion:
        replay = turn.plan["cohortEvidence"]["discussion"]["replay"]
        assert "Private study name" not in replay and "Uncertainty and limitations" in replay
        assert turn.plan["cohortEvidence"]["passages"][0]["verdict"] == "support"
    assert (
        turn.plan["cohortEvidence"]["passages"][0]["quote"]
        == "Outcomes were assessed after six weeks."
    )
    assert "Synthetic example" in turn.answer and "[1]" in turn.answer
    ArtifactRevision.objects.filter(pk=review["rows"][0]["spec"]["artifact"]).delete()
    assert send().status_code == 409
