"""Final decisions from different inventories can be combined without opening any private chat."""

import json
from uuid import uuid4

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone

from solvio import agent, study_review, worker
from solvio.catalog import routes
from solvio.labs import policy_for
from solvio.meter import Meter
from solvio.models import Lab, Membership, Project, ScreeningRound, Turn
from solvio.search_policy import signature
from solvio.study_passages import FIELDS

pytestmark = pytest.mark.django_db(transaction=True)


def post(client, url, data):
    return client.post(url, data, content_type="application/json")


def screening(project, ids, exclude=(), changed=()):
    papers = [
        {
            "pmid": uid,
            "title": "Study " + uid,
            "excerpt": f"Group {uid} reported fatigue at week eight."
            + (" Updated." if uid in changed else ""),
        }
        for uid in ids
    ]
    choices = {uid: ("Outcome" if uid in exclude else "Include") for uid in ids}
    return ScreeningRound.objects.create(
        project=project,
        author=project.owner_id,
        origin=uuid4(),
        question="Private criteria",
        papers=papers,
        submitted=timezone.now(),
        first={"name": "first voter", "choices": choices},
        second={"name": "second voter", "choices": choices},
    )


@pytest.fixture
def pool(settings):
    settings.SEARCH_SERVICES = {"PubMed": "NCBI"}
    owner = User.objects.create_user("lead")
    lab = Lab.objects.create(name="Methods", owner=owner, policy=policy_for({"default": []}))
    editor = User.objects.create_user("reviewer")
    Membership.objects.create(lab=lab, user=editor, role="editor")
    client = Client(HTTP_X_SOLVIO_LAB=str(lab.pk))
    client.force_login(editor)
    project = Project.objects.create(owner=owner, title="Lab screening", lab=lab)
    first = screening(project, "12345", exclude="5")
    second = screening(project, "2345678", exclude="35", changed="4")
    third = screening(project, ["9", "10", "11", "12", "13"])
    ids = [str(item.pk) for item in (first, second, third)]
    path = f"/api/projects/{project.pk}/screenings/preview"
    response = post(client, path, {"ids": ids})
    assert response.status_code == 200 and response["Cache-Control"] == "no-store"
    preview = response.json()
    payload = {
        "mode": "investigation",
        "studyReview": True,
        "project": str(project.pk),
        "question": "Compare fatigue outcomes.",
        "searchPolicy": signature(lab),
        "screeningReview": {
            "ids": ids,
            "pmids": [p["pmid"] for p in preview["papers"]],
            "version": preview["version"],
            "modelVersion": routes()["default"].fingerprint,
        },
    }
    return client, project, path, preview, payload


def test_preview_separates_repetition_conflict_and_exclusion(pool):
    client, project, path, preview, payload = pool
    assert preview["excludedPmids"] == ["5"] and preview["overlaps"] == []
    assert preview["records"] == 17 and preview["unique"] == 13 and preview["excluded"] == 1
    assert [(c["pmid"], c["decisions"], c["texts"]) for c in preview["conflicts"]] == [
        ("3", True, False),
        ("4", False, True),
    ]
    assert [c["included"] for c in preview["conflicts"][0]["copies"]] == [True, False]
    assert preview["papers"][1]["rounds"] == [1, 2]
    selection = payload["screeningReview"]
    assert selection["pmids"] == ["1", "2", "6", "7", "8", "9", "10", "11", "12", "13"]
    assert "voter" not in json.dumps(preview)
    ids = selection["ids"]
    other = Project.objects.create(lab=project.lab, owner=project.owner, title="Other")
    foreign = screening(other, "89")
    for invalid in [[ids[0]], ids * 2, ids + [str(foreign.pk)], ids + [str(uuid4())], ids * 4]:
        assert post(client, path, {"ids": invalid}).status_code == 409
    for change in [
        {"pmids": pmids}
        for pmids in [
            ["1"],
            ["1", "2", "2"],
            ["1", "3"],
            ["1", "4"],
            ["1", "5"],
            ["1", "1000"],
            ["9", "10"],
            ["2", "1"],
            [str(i) for i in range(16)],
        ]
    ] + [{"ids": ids[::-1]}, {"version": "0" * 64}, {"ids": ids + [str(foreign.pk)]}]:
        assert post(
            client, "/api/chat", payload | {"screeningReview": selection | change}
        ).status_code in (400, 409)
    ScreeningRound.objects.filter(pk=ids[-1]).update(submitted=None, second=None)
    assert post(client, path, {"ids": ids}).status_code == 409
    assert post(client, "/api/chat", payload).status_code == 409
    Membership.objects.update(role="reader")
    assert post(client, path, {"ids": ids}).status_code == 403
    assert post(client, "/api/chat", payload).status_code == 403
    assert not Turn.objects.exists()


@pytest.fixture
def extraction(monkeypatch):
    calls = []

    async def generate(system, messages, **kwargs):
        records = json.loads(messages[0]["content"])
        assert 1 <= len(records) <= 5
        assert "voter" not in str(messages) and "Private" not in str(messages)
        assert not any(f"Group {i} " in str(messages) for i in (3, 4, 5, 13))
        stage = kwargs["stage"]
        calls.append(stage)
        Meter(kwargs["route"], stage).report(150, 43)
        yield json.dumps({key: dict.fromkeys(FIELDS) | {"outcomes": key + ".1"} for key in records})

    monkeypatch.setattr(study_review, "generate", generate)
    monkeypatch.setattr(agent, "search", lambda *a, **kw: pytest.fail("Unexpected search"))
    return calls


def begin(pool):
    client, _, _, _, payload = pool
    payload["screeningReview"]["pmids"].pop()
    response = post(client, "/api/chat", payload)
    assert response.status_code == 202, response.content
    turn = step(response.json()["id"])
    assert len(turn.plan["partialExtraction"]["fields"]) == 5
    assert turn.plan["resumeAt"] == "extraction" and not turn.answer
    return turn


def step(key):
    turn = async_to_sync(worker.claim)()
    assert str(turn.pk) == str(key)
    async_to_sync(worker.execute)(turn)
    turn.refresh_from_db()
    return turn


def test_reconciled_synthesis_has_global_citations_and_coverage(pool, extraction, monkeypatch):
    client, project, *_ = pool

    async def answer(system, messages, **kwargs):
        records = json.loads(messages[0]["content"])["records"]
        assert [r["number"] for r in records] == list(range(1, 10))
        assert records[5]["fields"]["outcomes"] == "Group 9 reported fatigue at week eight."
        assert "Private" not in str(messages) and "voter" not in str(messages)
        yield "Group 9 reported fatigue at week eight [6]."

    async def review(turn, route):
        return [], "Synthetic review"

    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(agent, "assess", review)
    turn = begin(pool)
    turn = step(turn.pk)
    assert "partialExtraction" not in turn.plan
    assert len(turn.plan["studyTable"]["comparison"]["pairs"]) == 36
    assert extraction == ["extraction", "extraction2"]
    assert project.lab.model_usage.count() == 2
    turn = step(turn.pk)
    turn = step(turn.pk)
    assert turn.status == "complete"
    assert "Private" not in json.dumps(turn.plan)
    report = client.get(f"/api/runs/{turn.pk}/synthesis").json()
    summary = report["screeningReview"]
    assert summary["records"] == 17 and summary["total"] == 13 and summary["included"] == 10
    assert summary["conflicts"] == 2 and summary["excluded"] == 1
    assert [row["pmids"] for row in summary["rounds"]] == [
        ["1", "2"],
        ["2", "6", "7", "8"],
        ["9", "10", "11", "12"],
    ]
    assert not report["searches"] and len(report["sources"]) == 9
    assert "Private" not in json.dumps(report) and "voter" not in json.dumps(report)


@pytest.mark.parametrize("change", ["checkpoint", "source", "usage", "role"])
def test_no_second_extraction_after_change(pool, extraction, change):
    turn = begin(pool)
    if change == "checkpoint":
        turn.plan["partialExtraction"]["fields"][0]["outcomes"] = None
    elif change == "usage":
        turn.usage = []
    elif change == "source":
        turn.sources[-1]["excerpt"] = "Unexpected"
    else:
        Membership.objects.update(role="reader")
    turn.save()
    turn = step(turn.pk)
    assert turn.status in ("failed", "stopped") and extraction == ["extraction"]
    assert not turn.answer and "studyTable" not in turn.plan


def test_overlap_preview_does_not_merge_papers_or_include_held_records(pool):
    client, project, path, _, payload = pool
    ids = payload["screeningReview"]["ids"]
    for item in project.screenings.all():
        for paper in item.papers:
            if paper["pmid"] in {"1", "2", "3", "4", "5", "9"}:
                paper["excerpt"] += " NCT12345678."
        item.save()
    preview = post(client, path, {"ids": ids}).json()
    assert preview["overlaps"] == [
        {"signal": "Shared trial mention NCT12345678", "pmids": ["1", "2", "9"]}
    ]
    assert len(preview["papers"]) == 10
    assert post(client, "/api/chat", payload).status_code == 409
    payload["screeningReview"]["version"] = preview["version"]
    assert post(client, "/api/chat", payload).status_code == 202
    turn = Turn.objects.get()
    assert {s["pmid"] for s in turn.sources} == set(payload["screeningReview"]["pmids"])
    assert "excludedPmids" not in turn.plan["screeningReview"]
