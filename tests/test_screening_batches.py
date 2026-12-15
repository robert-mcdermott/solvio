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
    assert preview["flow"] == {
        "exclusions": {"Outcome": 1},
        "holds": {"decision": 1, "text": 1},
        "resolutions": {},
    }
    audit = preview["audit"]
    assert len(audit["papers"]) == 13 and sum(len(p["entries"]) for p in audit["papers"]) == 17
    assert [r["id"] for r in audit["rounds"]] == payload["screeningReview"]["ids"]
    papers = {p["pmid"]: p for p in audit["papers"]}
    assert papers["3"]["hold"] == "decision" and papers["4"]["hold"] == "text"
    assert papers["5"]["excluded"] == "Outcome"
    assert [e["choice"] for e in papers["3"]["entries"]] == ["Include", "Outcome"]
    assert papers["1"]["hold"] is None and papers["1"]["excluded"] is None
    assert "Private" not in str(audit) and "excerpt" not in str(audit)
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


def test_conflict_review_is_scoped_to_exact_copies_and_never_admits_papers(pool):
    client, project, path, preview, payload = pool
    ids = payload["screeningReview"]["ids"]
    url = path.removesuffix("preview") + "conflicts"
    first, second = preview["conflicts"]
    assert [p["choice"] for p in first["copies"]] == ["Include", "Outcome"]
    assert all(not r["sharedCriteria"] for r in preview["rounds"])
    data = dict(
        ids=ids,
        pmid="3",
        fingerprint=first["fingerprint"],
        revision=0,
        action="rescreen",
        rationale="Revisit eligibility at week eight.",
    )
    for bad in [
        {"rationale": " "},
        {"rationale": "x" * 501},
        {"action": "include"},
        {"revision": True},
        {"reviewer": "other"},
        {"ids": ids[:1]},
    ]:
        assert post(client, url, data | bad).status_code == 400
    for bad in [{"fingerprint": second["fingerprint"]}, {"pmid": "2"}, {"ids": ids[1:]}]:
        assert post(client, url, data | bad).status_code == 409
    assert not project.conflict_reviews.exists()
    response = post(client, url, data)
    assert response.status_code == 200 and response["Cache-Control"] == "no-store"
    saved = response.json()
    assert saved["reviewer"] == "reviewer" and saved["revision"] == 1
    assert post(client, url, data).status_code == 409
    assert data["rationale"] not in str(list(project.lab.events.values_list("detail", flat=True)))
    for subset in [ids, ids[::-1], ids[:2]]:
        result = post(client, path, {"ids": subset}).json()
        match = next(c for c in result["conflicts"] if c["pmid"] == "3")
        assert match["reviews"] == [saved]
        assert all(p["pmid"] != "3" for p in result["papers"])
    revision = post(client, url, data | {"revision": 1, "action": "open"}).json()
    updated = post(client, path, {"ids": ids}).json()
    assert updated["conflicts"][0]["reviews"] == [revision, saved]
    assert not updated["conflicts"][1]["reviews"]
    assert updated["version"] == preview["version"] and updated["flow"] == preview["flow"]
    assert "reviews" not in json.dumps(updated["audit"])
    item = project.screenings.get(pk=ids[0])
    item.shared_criteria = "Require a week eight assessment"
    item.save()
    changed = post(client, path, {"ids": ids}).json()
    assert not changed["conflicts"][0]["reviews"]
    assert post(client, url, data | {"revision": 2}).status_code == 409
    Membership.objects.update(role="reader")
    assert post(client, url, data).status_code == 403


def test_conflict_notes_and_shared_criteria_stay_out_of_chat(pool, extraction):
    client, project, path, _, payload = pool
    ids = payload["screeningReview"]["ids"]
    project.screenings.filter(pk=ids[0]).update(shared_criteria="Private project criteria")
    preview = post(client, path, {"ids": ids}).json()
    conflict = preview["conflicts"][1]
    response = post(
        client,
        path.removesuffix("preview") + "conflicts",
        dict(
            ids=ids,
            pmid="4",
            fingerprint=conflict["fingerprint"],
            revision=0,
            action="verify",
            rationale="Private follow-up note",
        ),
    )
    assert response.status_code == 200
    payload["screeningReview"]["version"] = preview["version"]
    turn = begin(pool)
    assert "Private" not in json.dumps(turn.plan)
    assert "sharedCriteria" not in json.dumps(turn.plan)
    assert all(s["pmid"] not in {"3", "4"} for s in turn.sources)
    changed = screening(project, "49", changed="4")
    expanded = post(client, path, {"ids": ids + [str(changed.pk)]}).json()
    assert not next(c for c in expanded["conflicts"] if c["pmid"] == "4")["reviews"]


def test_flow_assigns_one_outcome_per_pmid_even_with_multiple_differences(pool):
    client, project, path, *_ = pool
    a = screening(project, "123", exclude="12")
    b = screening(project, "123", exclude="123", changed="123")
    b.first["choices"]["1"] = b.second["choices"]["1"] = "Population"
    b.save()
    for ids in ([a, b], [b, a]):
        preview = post(client, path, {"ids": [str(r.pk) for r in ids]}).json()
        assert not preview["papers"]
        audit = preview["audit"]
        assert [r["id"] for r in audit["rounds"]] == [str(r.pk) for r in ids]
        assert audit["papers"][2]["hold"] == "both"
        assert audit["papers"][0]["excluded"] == "Different reasons across screenings"
        assert [e["choice"] for e in audit["papers"][0]["entries"]] == [
            r.first["choices"]["1"] for r in ids
        ]
        assert preview["flow"] == {
            "exclusions": {"Different reasons across screenings": 1, "Outcome": 1},
            "holds": {"both": 1},
            "resolutions": {},
        }
        assert preview["excluded"] == 2 and len(preview["conflicts"]) == 1


def test_flow_counts_resolutions_as_entries_and_omits_unrecognized_labels():
    from types import SimpleNamespace

    from solvio.screening_flow import summary

    item = SimpleNamespace(
        first={"choices": dict(enumerate(["Defer", "Defer", "Include", "Comparator", "Include"]))},
        second={"choices": dict(enumerate(["Defer", "Outcome", "Outcome", "Outcome", "Include"]))},
    )
    flow = summary([item], [{"Private note"}])
    assert flow["resolutions"] == {"deferred": 2, "inclusion": 1, "reason": 1}
    assert flow["exclusions"] == {"Unspecified": 1}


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
    assert "audit" not in summary and "audit" not in turn.plan["screeningReview"]
    assert summary["flow"] == pool[3]["flow"]
    assert summary["conflicts"] == 2 and summary["excluded"] == 1
    assert [row["pmids"] for row in summary["rounds"]] == [
        ["1", "2"],
        ["2", "6", "7", "8"],
        ["9", "10", "11", "12"],
    ]
    assert not report["searches"] and len(report["sources"]) == 9
    assert "Private" not in json.dumps(report) and "voter" not in json.dumps(report)
    turn.plan["screeningReview"]["flow"]["holds"]["text"] = 0
    turn.save()
    assert client.get(f"/api/runs/{turn.pk}/synthesis").status_code == 409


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


@pytest.fixture
def overlap(pool):
    client, project, path, _, payload = pool
    ids = payload["screeningReview"]["ids"]
    for item in project.screenings.all():
        for paper in item.papers:
            if paper["pmid"] in {"1", "2", "3", "4", "5", "9", "13"}:
                paper["excerpt"] += " Mention of NCT12345678."
        item.save()
    preview = post(client, path, {"ids": ids}).json()
    payload["screeningReview"]["version"] = preview["version"]
    data = {
        "ids": ids,
        "version": preview["version"],
        "decision": "uncertain",
        "passages": {"1": 2, "9": 1},
        "rationale": "Private rationale about follow-up",
    }
    return path.removesuffix("preview") + "cohorts", data


def test_assessment_requires_current_eligible_flagged_pair_and_real_passages(pool, overlap):
    client, project, path, _, payload = pool
    endpoint, data = overlap
    assert post(client, endpoint, data | {"version": "0" * 64}).status_code == 409
    for change in [
        {"passages": p}
        for p in [
            {"1": 1},
            {"1": 1, "2": 2, "9": 1},
            {"1": 0, "9": 1},
            {"1": 1, "9": 3},
            {"1": True, "9": 1},
            {"1": "1", "9": 2},
            {"1": 2, "3": 1},
            {"1": 1, "5": 1},
            {"1": 1, "6": 1},
            {"1": 1, "12345": 1},
        ]
    ] + [
        {"rationale": "  "},
        {"rationale": "x" * 501},
        {"decision": "yes"},
        {"reviewer": "other"},
        {"ids": []},
        {"ids": data["ids"] * 2},
    ]:
        assert post(client, endpoint, data | change).status_code == 400
    assert not project.cohort_reviews.exists()
    saved = post(client, endpoint, data)
    assert saved.status_code == 200 and saved["Cache-Control"] == "no-store"
    assert saved.json()["cohortReviews"][0]["reviewer"] == "reviewer"
    assert post(client, endpoint, data).status_code == 409
    assert post(client, "/api/chat", payload).status_code == 409
    assert not Turn.objects.exists()
    assert project.cohort_reviews.count() == 1
    assert "Private" not in str(list(project.lab.events.values_list("detail", flat=True)))
    Membership.objects.update(role="reader")
    assert post(client, endpoint, data | {"version": saved.json()["version"]}).status_code == 403


def test_assessment_reused_only_for_same_project_and_exact_papers(pool, overlap):
    client, project, path, _, payload = pool
    endpoint, data = overlap
    first = data["ids"][0]
    detail = path.removesuffix("preview") + first
    original = client.get(detail).json()
    assert "cohortReviews" in original
    request = data | {"ids": [first], "version": original["version"], "passages": {"1": 1, "2": 2}}
    assert post(client, endpoint, request).status_code == 200
    assert client.get(detail).json()["cohortReviews"][0]["passages"] == request["passages"]
    preview = post(client, path, {"ids": data["ids"][::-1]}).json()
    assert preview["cohortReviews"][0]["decision"] == "uncertain"
    other = Project.objects.create(owner=project.owner, lab=project.lab, title="Other")
    source = project.screenings.get(pk=first)
    copy = screening(other, "12")
    copy.papers = source.papers[:2]
    copy.save()
    assert (
        client.get(f"/api/projects/{other.pk}/screenings/{copy.pk}").json()["cohortReviews"] == []
    )
    assert post(client, endpoint, request | {"ids": [str(copy.pk)]}).status_code == 404
    source.papers[0]["title"] = "Another edition"
    source.save()
    assert client.get(detail).json()["cohortReviews"] == []


def test_synthesis_freezes_only_selected_assessments_and_hides_reviewer_text(
    pool, overlap, extraction, monkeypatch
):
    client, project, path, _, payload = pool
    endpoint, data = overlap
    saved = post(client, endpoint, data).json()
    saved = post(
        client, endpoint, data | {"version": saved["version"], "passages": {"1": 1, "13": 1}}
    ).json()
    saved = post(
        client, endpoint, data | {"version": saved["version"], "decision": "shared"}
    ).json()
    payload["screeningReview"]["version"] = saved["version"]
    turn = begin(pool)
    origin = turn.plan["screeningReview"]
    (review,) = origin["cohortReviews"]
    assert review["revision"] == 2 and review["decision"] == "shared"
    assert origin["cohortEvidence"] == {
        "PMID 1 §2": "Mention of NCT12345678.",
        "PMID 9 §1": "Group 9 reported fatigue at week eight.",
    }
    assert "Private" not in str(origin) and "reviewer" not in str(origin)
    newer = post(
        client, endpoint, data | {"version": saved["version"], "decision": "independent"}
    ).json()
    assert len(newer["cohortReviews"]) == 4
    assert (
        post(client, path, {"ids": data["ids"]}).json()["cohortReviews"] == newer["cohortReviews"]
    )
    turn = step(turn.pk)
    assert turn.plan["studyTable"]["comparison"]["pairs"][0]["signal"] == "overlap"

    async def answer(system, messages, **kwargs):
        assert "Private" not in str(messages)
        checks = json.loads(messages[0]["content"])["crossStudyChecks"]
        assert [
            (x["records"], x["reviewerAssessment"]) for x in checks if "reviewerAssessment" in x
        ] == [([1, 6], "shared")]
        yield "Group 9 reported fatigue at week eight [6]."

    async def assess(turn, route):
        return [], "Test"

    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(agent, "assess", assess)
    turn = step(turn.pk)
    turn = step(turn.pk)
    assert turn.status == "complete"
    report = client.get(f"/api/runs/{turn.pk}/synthesis").json()["screeningReview"]
    assert (
        report["cohortReviews"] == [review] and report["cohortEvidence"] == origin["cohortEvidence"]
    )
    assert "Private" not in str(report)
    turn.plan["screeningReview"]["cohortReviews"][0]["decision"] = "independent"
    turn.save()
    assert client.get(f"/api/runs/{turn.pk}/synthesis").status_code != 200
