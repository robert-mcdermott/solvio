"""Follow the approved question from mocked searches through separate worker claims."""

import json

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User

from solvio import agent, evidence, review, study_review, worker
from solvio.catalog import make_route
from solvio.meter import Meter
from solvio.models import LabUsage, Turn
from solvio.study_passages import FIELDS, OUTCOME_FIELDS, parse_choices

pytestmark = pytest.mark.django_db(transaction=True)
claim = async_to_sync(worker.claim)
execute = async_to_sync(worker.execute)
EMPTY = dict.fromkeys(FIELDS)
STEPS = [
    {"focus": "Symptoms", "terms": ["fatigue", "score"]},
    {"focus": "Follow-up", "terms": ["fatigue", "completion"]},
]
RESULT = "Mean fatigue fell by 2 points at week 8."


def post(client, path, **data):
    return client.post("/api/" + path, data, content_type="application/json")


def record(i):
    return {
        "kind": "PubMed",
        "key": f"PMID {i}",
        "doi": "",
        "title": f"Study {i}",
        "excerpt": f"We enrolled {100 + i} participants. {RESULT} Unselected sentence.",
    }


@pytest.fixture
def ready(client, monkeypatch, request, settings):
    client.force_login(User.objects.create_user("reviewer"))
    lab = post(client, "labs", name="Outcomes").json()["id"]
    client.defaults["HTTP_X_SOLVIO_LAB"] = lab
    calls = []
    selection = None
    if getattr(request, "param", None) == "independent":
        second = make_route(id="reviewer", provider="ollama", model="test:cloud", levels=["high"])
        settings.EXTRA_MODELS = {"reviewer": second}
        info = client.get("/api/lab").json()
        assert (
            client.patch(
                "/api/lab",
                {
                    "revision": 1,
                    "catalogVersion": info["catalogVersion"],
                    "action": "policy",
                    "models": {"default": [], "reviewer": ["high"]},
                },
                content_type="application/json",
            ).status_code
            == 200
        )
        selection = {"route": second.id, "version": second.fingerprint, "reasoning": "high"}

    async def plan(*args, **kwargs):
        Meter(kwargs["route"], "planning").report(10, 5)
        yield json.dumps({"steps": STEPS})

    async def fetch(kind, terms):
        calls.append(terms)
        rows = [record(i) for i in (range(1, 7) if terms[-1] == "score" else [1, 7, 8])]
        if terms[-1] == "score":
            rows[1]["publicationAlerts"] = [{"kind": "correction"}]
        return [{"kind": kind, "count": len(rows)}], rows

    monkeypatch.setattr(evidence, "generate", plan)
    monkeypatch.setattr(evidence, "retrieve", fetch)
    response = post(
        client,
        "chat",
        mode="investigation",
        studyReview=True,
        screenStudies=bool(getattr(request, "param", False)) and not selection,
        reviewer=selection,
        studyTemplate="outcomes" if getattr(request, "param", None) == "outcomes" else "general",
        question="Compare fatigue",
    )
    execute(claim())
    turn = Turn.objects.get(pk=response.json()["id"])
    assert turn.plan["studyReview"] and turn.status == "awaiting" and not calls
    assert post(client, f"runs/{turn.pk}/decision", decision="approve").status_code == 200
    for expected in ["search", "extraction"]:
        execute(claim())
        turn.refresh_from_db()
        assert turn.started is None and turn.plan["resumeAt"] == expected
    assert len(calls) == 2
    return turn


async def extract(prompt, messages, **kwargs):
    assert kwargs["stage"] == "extraction"
    records = json.loads(messages[0]["content"])
    assert len(records) == 5 and "107 participants" in records["R2"]["R2.1"]
    assert "102 participants" not in messages[0]["content"]
    Meter(kwargs["route"], "extraction").report(300, 100)
    yield json.dumps({k: EMPTY | {"size": k + ".1", "outcomes": k + ".2"} for k in records})


@pytest.mark.parametrize("ready", [None, "independent"], indirect=True)
def test_review_stages_preserve_original_citations_and_sample_across_searches(
    ready, monkeypatch, client
):
    turn = ready

    async def answer(system, messages, **kwargs):
        data = json.loads(messages[-1]["content"])
        assert len(messages) == 1 and "Do not pool" in system
        assert [r["number"] for r in data["records"]] == [1, 7, 3, 8, 4]
        assert data["records"][1]["fields"]["outcomes"] == RESULT
        assert data["records"][1]["fields"]["methods"] is None
        assert "Unselected sentence" in data["records"][1]["excerpt"]
        assert "102 participants" not in messages[0]["content"]
        assert data["searches"][0]["citations"] == [1, 3, 4]
        Meter(kwargs["route"], "answer").report(300, 15)
        yield "Fatigue fell [7]. Another claim [6]. Scores fell by 20 points [1]."

    async def check(system, messages, **kwargs):
        assert kwargs["route"].id == turn.reviewer["route"]
        assert kwargs["effort"] == turn.reviewer["reasoning"]
        assert "denominators" in system
        data = json.loads(messages[0]["content"])
        assert list(data["sources"]) == ["7", "1"]
        assert "Unselected sentence" in data["sources"]["7"]["excerpt"]
        Meter(kwargs["route"], "review").report(50, 12)
        yield json.dumps([{"index": i, "verdict": "support", "quote": RESULT} for i in range(3)])

    monkeypatch.setattr(study_review, "generate", extract)
    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(review, "generate", check)
    for stage in ("synthesis", "review", None):
        job = claim()
        execute(job)
        turn.refresh_from_db()
        assert turn.plan.get("resumeAt") == stage
        assert not async_to_sync(worker.update_job)(job, answer="late")
        assert turn.retrieval is None
        table = turn.plan["studyTable"]
        assert table["rows"][1]["quotes"]["2"] == RESULT
        assert table["skipped"] == [
            {"source": 2, "reason": "Publication alert"},
            {"source": 5, "reason": "Five-study limit"},
            {"source": 6, "reason": "Five-study limit"},
        ]
    assert turn.status == "complete" and claim() is None
    assert [row["verdict"] for row in turn.review] == ["support", "unclear", "unclear"]
    assert "outside the study table" in turn.notice
    assert "absent from" in turn.notice
    assert [item["stage"] for item in turn.usage] == ["planning", "extraction", "answer", "review"]
    assert dict(LabUsage.objects.filter(run_id=turn.id).values_list("stage", "route")) == {
        "planning": "default",
        "extraction": "default",
        "answer": "default",
        "review": turn.reviewer["route"],
    }

    # The same mock requires the original study rubric, numbering and exclusions.
    retry = post(
        client,
        f"runs/{turn.pk}/recheck",
        latest=str(turn.pk),
        reviewer={key: turn.reviewer[key] for key in ("route", "version", "reasoning")},
    )
    assert retry.status_code == 202
    execute(claim())
    repeated = Turn.objects.get(pk=retry.json()["id"])
    assert repeated.status == "complete" and repeated.review == turn.review
    report = client.get(f"/api/runs/{turn.pk}/synthesis").json()
    assert len(report["assessments"]) == 2 and report["table"] == turn.plan["studyTable"]
    assert report["assessments"][1]["claims"][2]["quantityChecks"]
    assert "outside the study table" in repeated.notice
    assert [call["stage"] for call in repeated.usage] == ["review"]
    assert [t.id for t in async_to_sync(worker.previous_turns)(turn)] == [turn.id]


@pytest.mark.parametrize("invalid", [True, False])
def test_no_synthesis_from_invalid_or_empty_extraction(ready, monkeypatch, invalid):
    async def empty(prompt, messages, **kwargs):
        records = json.loads(messages[0]["content"])
        result = dict.fromkeys(records, EMPTY)
        if invalid:
            result["R1"] = EMPTY | {"outcomes": "R2.1"}
        yield json.dumps(result)

    monkeypatch.setattr(study_review, "generate", empty)
    execute(claim())
    ready.refresh_from_db()
    assert claim() is None and len(ready.sources) == 8 and not ready.answer
    assert ready.status == ("failed" if invalid else "complete")
    assert ("studyTable" in ready.plan) != invalid


def test_changed_study_checkpoint_cannot_be_used_for_synthesis(ready, monkeypatch):
    monkeypatch.setattr(study_review, "generate", extract)
    execute(claim())
    ready.refresh_from_db()
    ready.plan["studyTable"]["rows"][0]["quotes"]["2"] = "Fabricated"
    ready.save(update_fields=["plan"])
    monkeypatch.setattr(agent, "generate", lambda *a, **kw: pytest.fail("unexpected model call"))
    execute(claim())
    ready.refresh_from_db()
    assert ready.status == "stopped" and claim() is None


def test_reject_mixed_investigations(client):
    for change in [
        {"mode": "deep"},
        {"adaptive": True},
        {"traceTrial": True},
        {"attachment": {"name": "example.txt", "text": "private"}},
    ]:
        data = {
            "mode": "investigation",
            "question": "Compare findings",
            "studyReview": True,
        } | change
        assert post(client, "chat", **data).status_code == 400
    assert not Turn.objects.exists()


def test_quantities_keep_signs_and_percentages():
    assert review.reported_numbers("−2.5 points in 1,200 adults [12] and 10% [3].") == {
        "-2.5",
        "1,200",
        "10%",
    }
    assert review.reported_numbers("Record 1 reported 96 pairs [1].") == {"96"}
    assert review.reported_numbers("2 [1]") != review.reported_numbers("20 [1]")


@pytest.mark.parametrize("ready", [False, True, "outcomes"], indirect=True)
def test_all_flagged_searches_skip_inference(ready, monkeypatch):
    for _, sources in ready.retrieval.values():
        for source in sources:
            source["publicationAlerts"] = [{"kind": "correction"}]
    ready.save(update_fields=["retrieval"])
    monkeypatch.setattr(
        study_review, "generate", lambda *a, **kw: pytest.fail("unexpected extraction")
    )
    execute(claim())
    ready.refresh_from_db()
    assert ready.status == "complete" and claim() is None
    assert not ready.plan["studyTable"]["rows"]
    assert ready.plan["studyTable"].get("template") == ready.plan.get("studyTemplate")
    assert {r["reason"] for r in ready.plan["studyTable"]["skipped"]} == {"Publication alert"}


def test_interrupted_reviewer_discards_partial_verdict_and_keeps_table(ready, monkeypatch):
    async def answer(*args, **kwargs):
        yield "Fatigue fell by 2 points [7]."

    async def interrupted(*args, **kwargs):
        yield json.dumps([{"index": 0, "quote": RESULT, "verdict": "support"}])
        raise review.ProviderError("The model reached its output limit.")

    monkeypatch.setattr(study_review, "generate", extract)
    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(review, "generate", interrupted)
    for _ in range(3):
        execute(claim())
    ready.refresh_from_db()
    assert claim() is None and ready.status == "complete"
    assert "output limit" in ready.notice and "manually" in ready.notice
    assert ready.plan["studyTable"]["rows"] and ready.answer
    assert ready.review[0]["verdict"] == "unclear" and not ready.review[0]["quote"]


@pytest.fixture
def screening(ready, monkeypatch):
    async def forbidden(*args, **kwargs):
        pytest.fail("Unexpected lookup or model call")

    monkeypatch.setattr(evidence, "retrieve", forbidden)
    monkeypatch.setattr(study_review, "generate", forbidden)
    execute(claim())
    ready.refresh_from_db()
    assert ready.status == "awaiting" and ready.retrieval is None and claim() is None
    assert ready.plan["screening"]["blocked"] == {"2": "Publication alert"}
    assert ready.plan["screening"]["eligible"] == [1, 3, 4, 5, 6, 7, 8]
    return ready


def decisions(turn):
    return dict(
        decision="select",
        reviewId=turn.plan["reviewId"],
        criteria="Private note",
        choices={str(n): "Outcome" for n in turn.plan["screening"]["eligible"]},
    )


@pytest.mark.parametrize("ready", [True], indirect=True)
def test_screen_studies(client, screening, monkeypatch):
    turn = screening
    url = f"runs/{turn.pk}/decision"
    data = decisions(turn)
    outsider = type(client)()
    outsider.force_login(User.objects.create_user("other"))
    assert post(outsider, url, **data).status_code == 404
    data["choices"]["6"] = "Include"
    for invalid in (
        {"decision": "approve"},
        {"decision": "approve", "reviewId": data["reviewId"]},
        {"reviewId": "stale"},
        {"criteria": "x" * 501},
        {"choices": {"6": "Include"}},
        {"choices": dict.fromkeys(data["choices"], "Include")},
        {"choices": data["choices"] | {"2": "Include"}},
        {"choices": data["choices"] | {"3": True}},
        {"choices": data["choices"] | {"3": "Unknown"}},
    ):
        assert post(client, url, **(data | invalid)).status_code in (400, 409)
    assert post(client, url, **data).status_code == 200
    assert post(client, url, **data).status_code == 409

    async def selected(prompt, messages, **kwargs):
        records = json.loads(messages[0]["content"])
        assert list(records) == ["R1"] and "106 participants" in records["R1"]["R1.1"]
        assert "Private note" not in messages[0]["content"]
        yield json.dumps({"R1": EMPTY | {"size": "R1.1"}})

    async def compare(system, messages, **kwargs):
        assert len(messages) == 1 and "Private note" not in messages[0]["content"]
        assert "101 participants" not in messages[0]["content"]
        assert [r["number"] for r in json.loads(messages[0]["content"])["records"]] == [6]
        yield "Enrollment [6]."

    monkeypatch.setattr(study_review, "generate", selected)
    monkeypatch.setattr(agent, "generate", compare)
    execute(claim())
    turn.refresh_from_db()
    assert turn.plan["screening"]["criteria"] == "Private note"
    assert turn.plan["studyTable"]["rows"][0]["source"] == 6
    assert turn.plan["studyTable"]["skipped"][0]["reason"] == "Excluded · Outcome"
    execute(claim())
    turn.refresh_from_db()
    assert turn.answer == "Enrollment [6]." and turn.plan["resumeAt"] == "review"


@pytest.mark.parametrize("ready", [True], indirect=True)
@pytest.mark.parametrize("action", ["cancel", "exclude", "tamper"])
def test_screening_stops_without_inference(client, screening, action):
    turn = screening
    data = decisions(turn)
    if action == "cancel":
        data = {"decision": "cancel", "reviewId": data["reviewId"]}
    if action == "tamper":
        data["choices"]["1"] = "Include"
    assert post(client, f"runs/{turn.pk}/decision", **data).status_code == 200
    if action == "tamper":
        turn.sources[0]["excerpt"] = "Changed after approval."
        turn.save(update_fields=["sources"])
        execute(claim())
    turn.refresh_from_db()
    assert turn.status == "stopped" and len(turn.sources) == 8 and claim() is None
    assert ("choices" in turn.plan["screening"]) == (action != "cancel")
    assert [c["stage"] for c in turn.usage] == ["planning"]


def test_screening_requires_study_review(client):
    client.force_login(User.objects.create_user("reader"))
    assert (
        post(
            client, "chat", mode="investigation", screenStudies=True, question="Review"
        ).status_code
        == 400
    )


@pytest.mark.parametrize("ready", ["outcomes"], indirect=True)
def test_outcome_template_survives_screening_extraction_and_comparison(
    client, screening, monkeypatch
):
    turn = screening
    assert turn.plan["studyTemplate"] == "outcomes"
    data = decisions(turn)
    data["choices"]["6"] = "Include"
    assert post(client, f"runs/{turn.pk}/decision", **data).status_code == 200

    async def extract_outcomes(system, messages, **kwargs):
        assert "prespecified" in system and "Attrition counts" in system
        records = json.loads(messages[0]["content"])
        assert list(records) == ["R1"] and "106 participants" in records["R1"]["R1.1"]
        yield json.dumps(
            {
                "R1": dict.fromkeys(OUTCOME_FIELDS)
                | {"enrolled": "R1.1", "window": "R1.2", "outcomes": "R1.2", "analyzed": "R1.2"}
            }
        )

    async def compare(system, messages, **kwargs):
        assert "Never interpret a protocol as a result" in system
        (record,) = json.loads(messages[0]["content"])["records"]
        assert record["number"] == 6
        assert record["fields"]["enrolled"] == "We enrolled 106 participants."
        assert record["fields"]["analyzed"] is None and record["fields"]["planned"] is None
        assert record["fields"]["outcomes"] == RESULT
        assert len(record["methodQuestions"]) == 2
        assert "No analysis denominator" in record["methodQuestions"][0]
        assert "not evidence of bias" in system
        yield "Mean fatigue fell by 2 points at week 8 [6]."

    async def check(system, messages, **kwargs):
        assert list(json.loads(messages[0]["content"])["sources"]) == ["6"]
        yield json.dumps([{"index": 0, "verdict": "support", "quote": RESULT}])

    monkeypatch.setattr(study_review, "generate", extract_outcomes)
    monkeypatch.setattr(agent, "generate", compare)
    monkeypatch.setattr(review, "generate", check)
    for stage in ("synthesis", "review", None):
        execute(claim())
        turn.refresh_from_db()
        assert turn.plan.get("resumeAt") == stage
        assert turn.plan["studyTable"]["template"] == "outcomes"
    assert turn.status == "complete" and turn.review[0]["verdict"] == "support"
    assert turn.plan["studyTable"]["version"] == 2
    assert turn.plan["studyTable"]["rows"][0]["checks"][0]["fields"] == ["analyzed", "outcomes"]
    # Only the selected public record can leave the chat, without screening metadata.
    project = post(client, "projects", title="Follow-up").json()["id"]
    path = f"projects/{project}/evidence"
    save = {"action": "import", "run": str(turn.pk)}
    assert post(client, path, **save, choices={}).status_code == 400
    response = post(client, path, **save)
    (paper,) = response.json()["papers"]
    assert paper["source"]["key"] == "PMID 6"
    assert b"Private note" not in response.content
    edit = {
        "action": "review",
        "id": paper["id"],
        "field": "analyzed",
        "passage": None,
        "status": "missing",
        "note": "No paired count",
        "version": 1,
    }
    assert post(client, path, **(edit | {"field": "design"})).status_code == 400
    assert post(client, path, **edit).status_code == 200
    assert post(client, path, **save).json()["papers"][0]["evidence_version"] == 2
    reviewed = post(
        client, path, action="export", papers=[{"id": paper["id"], "version": 2}]
    ).json()["rows"][0]
    assert reviewed["template"] == "outcomes" and reviewed["original"]["enrolled"] == 1
    assert reviewed["reviews"]["analyzed"]["note"] == "No paired count"
    assert "Private note" not in json.dumps(reviewed)
    extra = post(
        client,
        path,
        action="fields",
        papers=[{"id": paper["id"], "version": 2}],
        fields=[{"label": "Cohort", "question": "Which cohort contributed to follow-up?"}],
    ).json()["rows"][0]
    assert extra["template"] == "outcomes" and extra["reviews"] == reviewed["reviews"]
    assert post(client, path, **save).json()["papers"][0]["evidence_version"] == 3
    turn.plan.pop("studyTemplate")
    with pytest.raises(study_review.AccessChanged):
        study_review.checked_records(turn)


def test_outcome_fields_require_own_passages_and_keep_denominators_distinct():
    records = {
        "R1": {
            "R1.1": "120 participants enrolled.",
            "R1.2": "96 participants had paired data.",
            "R1.3": "At month 12, 78% returned the survey.",
            "R1.4": "We used complete-case analysis.",
        },
        "R2": {"R2.1": "The planned outcome is fatigue at week 8."},
    }
    empty = dict.fromkeys(OUTCOME_FIELDS)
    choices = {
        "R1": empty | {"enrolled": "R1.1", "analyzed": "R1.2", "missing": "R1.4"},
        "R2": empty | {"planned": "R2.1"},
    }

    def parse():
        return parse_choices(json.dumps(choices), records, template="outcomes")

    a, b = parse()
    assert (a["enrolled"], a["analyzed"], a["missing"]) == (1, 2, 4)
    assert b["planned"] == 1 and b["outcomes"] is None
    choices["R1"]["analyzed"] = "R1.3"
    assert parse()[0]["analyzed"] is None
    choices["R2"]["planned"] = "R1.1"
    with pytest.raises(ValueError):
        parse()
    choices["R2"] = EMPTY
    with pytest.raises(ValueError):
        parse()


def test_template_validation(client):
    client.force_login(User.objects.create_user("template-reader"))
    for mode, study, template in [("chat", False, "outcomes"), ("investigation", True, "other")]:
        assert (
            post(
                client,
                "chat",
                mode=mode,
                studyReview=study,
                studyTemplate=template,
                question="Compare fatigue",
            ).status_code
            == 400
        )


def test_project_import_requires_author_and_rejects_conflicting_batch(ready, client, monkeypatch):
    from django.test import Client

    from solvio.library import fingerprint
    from solvio.models import Membership, Paper, Project

    monkeypatch.setattr(study_review, "generate", extract)
    execute(claim())
    ready.refresh_from_db()
    ready.status = "stopped"
    ready.save(update_fields=["status"])
    pk = post(client, "projects", title="Review").json()["id"]
    path = f"projects/{pk}/evidence"
    lab = Project.objects.get(pk=pk).lab
    other = Client(HTTP_X_SOLVIO_LAB=str(lab.pk))
    member = User.objects.create_user("second")
    Membership.objects.create(user=member, lab=lab, role="editor")
    other.force_login(member)
    data = dict(action="import", run=str(ready.pk))
    assert post(other, path, **data).status_code == 404
    last = ready.sources[ready.plan["studyTable"]["rows"][-1]["source"] - 1]
    Paper.objects.create(
        project_id=pk, source={**last, "excerpt": "Different"}, fingerprint=fingerprint(last)
    )
    assert post(client, path, **data).status_code == 409
    assert Paper.objects.filter(project_id=pk).count() == 1
