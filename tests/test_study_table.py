import json

import pytest
from asgiref.sync import sync_to_async
from django.contrib.auth.models import User
from django.test import Client

from solvio import study_table as studies
from solvio.catalog import routes
from solvio.meter import Meter
from solvio.models import Lab, Membership, Paper, Project
from solvio.study_passages import parse_choices

pytestmark = pytest.mark.django_db(transaction=True)
MODEL = {"route": "default", "provider": "ollama", "model": "ergo:cloud", "reasoning": "off"}
ABSTRACT = "We enrolled 42 adults. The mean score fell by 3.5 points. Follow-up was incomplete."
OTHER = "We enrolled 18 adults. The mean score rose by 1 point."
EMPTY = dict.fromkeys(studies.FIELDS)
ANSWERS = {
    "R1": EMPTY | {"population": "R1.1", "size": "R1.1", "outcomes": "R1.2", "limitations": "R1.3"},
    "R2": EMPTY | {"size": "R2.1", "outcomes": "R2.2"},
}


def post(client, url, **data):
    return client.post(url, data, content_type="application/json")


def make_project(user, lab=None):
    project = Project.objects.create(owner=user, title="Test", notes="private notes", lab=lab)
    items = []
    for i, text in enumerate((ABSTRACT, OTHER)):
        paper = Paper.objects.create(
            project=project,
            fingerprint=str(i),
            source={"title": "private title", "kind": "PubMed", "excerpt": text},
        )
        items.append({"id": str(paper.pk), "version": 0})
    return f"/api/projects/{project.pk}/evidence", items


@pytest.fixture
def setup(client):
    user = User.objects.create_user("author")
    client.force_login(user)
    return make_project(user)


def model(monkeypatch, answer=ANSWERS, during=None):
    async def generate(prompt, messages, **kw):
        assert "untrusted" in prompt and kw["planning"]
        assert kw["stage"] == "extraction"
        assert json.loads(messages[0]["content"]) == {
            "R1": {
                "R1.1": "We enrolled 42 adults.",
                "R1.2": "The mean score fell by 3.5 points.",
                "R1.3": "Follow-up was incomplete.",
            },
            "R2": {"R2.1": "We enrolled 18 adults.", "R2.2": "The mean score rose by 1 point."},
        }
        Meter(kw["route"], kw["stage"]).report(90, 21)
        if during:
            await sync_to_async(during)()
        yield json.dumps(answer)

    monkeypatch.setattr(studies, "generate", generate)


def test_extract_review_reopen_export(client, setup, monkeypatch):
    url, papers = setup
    model(monkeypatch)
    result = post(client, url + "/extract", papers=papers, **MODEL)
    assert result.status_code == 200
    assert result.json()["usage"][0]["input"] == 90
    first, second = result.json()["rows"]
    assert first["original"]["size"] == 1 and first["original"]["methods"] is None
    assert first["origin"]["model"] == "ergo:cloud"
    assert (
        second["passages"][second["original"]["outcomes"] - 1] == "The mean score rose by 1 point."
    )
    assert post(client, url + "/extract", papers=papers, **MODEL).status_code == 409
    edit = dict(
        action="review",
        id=first["id"],
        version=1,
        field="outcomes",
        passage=2,
        status="conflict",
        note="Different direction in second study.",
    )
    saved = post(client, url, **edit).json()["rows"][0]
    assert saved["original"] == first["original"]
    assert saved["reviews"]["outcomes"]["status"] == "conflict"
    assert post(client, url, **edit).status_code == 409
    assert post(client, url, action="export", papers=papers).status_code == 409
    assert post(client, url, action="open", papers=papers).json()["rows"][0] == saved
    current = [papers[0] | {"version": 2}, papers[1] | {"version": 1}]
    export = post(client, url, action="export", papers=current)
    assert export["Cache-Control"] == "no-store" and export.json()["rows"] == [saved, second]
    correction = post(
        client,
        url,
        **(edit | {"field": "population", "status": "missing", "passage": None, "version": 2}),
    )
    row = correction.json()["rows"][0]
    assert row["original"]["population"] == 1 and row["reviews"]["population"]["passage"] is None
    assert post(client, url, action="open", papers=[papers[0]]).json()["rows"] == [row]


@pytest.mark.parametrize(
    "patch",
    [
        {"size": "9999 patients"},
        {"size": "R2.1"},
        {"size": "R1.3"},
        {"outcomes": "R1.99"},
        {"design": True},
        {"new": "R1.1"},
    ],
)
def test_bad_extractions_are_atomic(client, setup, monkeypatch, patch):
    url, papers = setup
    model(monkeypatch, ANSWERS | {"R1": ANSWERS["R1"] | patch})
    assert post(client, url + "/extract", papers=papers, **MODEL).status_code == 502
    assert not Paper.objects.exclude(evidence_version=0).exists()


def test_manual_review_and_cross_project_payloads(client, setup, monkeypatch):
    url, papers = setup
    monkeypatch.setattr(studies, "generate", lambda *a, **kw: pytest.fail("unexpected model call"))
    edit = dict(action="review", **papers[0], field="size", passage=1, status="verified", note="")
    for patch in (
        {"passage": 0},
        {"status": "missing"},
        {"note": "\0"},
        {"field": "title"},
        {"status": "conflict"},
        {"passage": 5},
        {"original": EMPTY},
    ):
        assert post(client, url, **(edit | patch)).status_code == 400
    assert post(Client(), url, **edit).status_code == 404
    other, _ = make_project(User.objects.get(username="author"))
    assert post(client, other, **edit).status_code == 404
    assert (
        post(client, url + "/extract", papers=papers, excerpt="not accepted", **MODEL).status_code
        == 400
    )
    assert post(client, url + "/extract", papers=papers * 2, **MODEL).status_code == 400
    assert (
        post(client, url + "/extract", papers=papers, **(MODEL | {"model": "other"})).status_code
        == 409
    )
    assert post(client, url, **edit).status_code == 200
    assert post(client, url + "/extract", papers=papers, **MODEL).status_code == 409
    assert post(Client(enforce_csrf_checks=True), url, **edit).status_code == 403
    Paper.objects.filter(pk=papers[1]["id"]).update(
        source={"kind": "Project file", "excerpt": "private"}
    )
    assert post(client, url + "/extract", papers=[papers[1]], **MODEL).status_code == 400


def test_review_wins_over_pending_extraction(client, setup, monkeypatch):
    url, papers = setup
    model(
        monkeypatch,
        during=lambda: Paper.objects.filter(pk=papers[0]["id"]).update(evidence_version=1),
    )
    assert post(client, url + "/extract", papers=papers, **MODEL).status_code == 409
    assert all(not p.extraction for p in Paper.objects.all())


def test_lab_reader_limits_policy_change_and_audit(client, monkeypatch):
    owner = User.objects.create_user("owner")
    member = User.objects.create_user("reviewer")
    lab = Lab.objects.create(
        owner=owner,
        name="Outcomes",
        daily_limit=0,
        policy={"default": {"fingerprint": routes()["default"].fingerprint, "levels": ["off"]}},
    )
    membership = Membership.objects.create(user=member, lab=lab, role="reader")
    url, papers = make_project(owner, lab)
    client.force_login(member)
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    args = {"papers": papers, **MODEL}
    assert post(client, url, action="export", papers=papers).status_code == 200
    assert post(client, url + "/extract", **args).status_code == 403
    assert (
        post(
            client,
            url,
            action="review",
            **papers[0],
            field="design",
            passage=None,
            status="missing",
            note="",
        ).status_code
        == 403
    )
    membership.role = "editor"
    membership.save()
    assert post(client, url + "/extract", **args).status_code == 429
    lab.daily_limit = 2
    lab.save()
    model(monkeypatch, during=lambda: Lab.objects.filter(pk=lab.pk).update(policy={}))
    assert post(client, url + "/extract", **args).status_code == 403
    assert lab.model_usage.get().input_tokens == 90
    assert not Paper.objects.exclude(evidence_version=0).exists()
    assert "enrolled" not in str(list(lab.events.values_list("detail", flat=True)))
    lab.restrictions.create(project_id=Paper.objects.first().project_id)
    assert post(client, url, action="export", papers=papers).status_code == 404


@pytest.mark.parametrize("text", ["", "Observation. " * 101])
def test_ineligible_records_are_not_sent(client, setup, monkeypatch, text):
    url, papers = setup
    monkeypatch.setattr(studies, "generate", lambda *a, **kw: pytest.fail("unexpected model call"))
    Paper.objects.filter(pk=papers[0]["id"]).update(source={"kind": "Zotero", "excerpt": text})
    assert post(client, url + "/extract", papers=papers, **MODEL).status_code == 400
    opened = post(client, url, action="open", papers=papers).json()
    assert len(opened["rows"][0]["passages"]) == (101 if text else 0)
    result = post(
        client,
        url,
        action="review",
        **papers[0],
        field="size",
        passage=None,
        status="missing",
        note="",
    )
    assert result.status_code == (200 if text else 400)


def test_duplicate_reference_and_invalid_shapes():
    for raw in ['{"R1":null,"R1":{}}', '["R1"]', "not json", '{"R1":{}}']:
        with pytest.raises(ValueError):
            parse_choices(raw, {"R1": {"R1.1": "Excerpt."}})


@pytest.mark.parametrize("second,expected", [(1, "agreed"), (2, "disputed"), (None, "disputed")])
def test_independent_lab_review_and_resolution(client, second, expected):
    owner = User.objects.create_user("first")
    editor = User.objects.create_user("second")
    reader = User.objects.create_user("reader")
    lab = Lab.objects.create(owner=owner, name="Evidence review")
    Membership.objects.create(user=editor, lab=lab, role="editor")
    Membership.objects.create(user=reader, lab=lab, role="reader")
    url, items = make_project(owner, lab)
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    key = items[0]["id"]
    paper = Paper.objects.get(pk=key)
    studies.save(paper, {"reviews": {}, "original": {"size": 1}, "passages": [ABSTRACT, OTHER]})

    def choose(stage, version, passage=1, note=""):
        return post(
            client,
            url,
            action="review",
            id=key,
            version=version,
            stage=stage,
            field="size",
            passage=passage,
            note=note,
            status="verified" if passage else "missing",
        )

    def read(version):
        return post(client, url, action="export", papers=[{"id": key, "version": version}]).json()[
            "rows"
        ][0]

    client.force_login(owner)
    saved = choose("first", 1, note="Private first decision")
    assert saved.status_code == 200
    assert b"Private first" not in saved.content
    assert read(2)["pairs"]["size"] == {"state": "pending", "canSecond": False}
    assert choose("second", 2).status_code == 403
    assert choose("single", 2).status_code == 409
    client.force_login(reader)
    assert choose("second", 2).status_code == 403
    client.force_login(editor)
    pending = read(2)
    assert pending["pairs"]["size"] == {"state": "pending", "canSecond": True}
    assert "size" not in pending["original"] and not pending["reviews"]
    assert "Private first" not in str(pending)
    assert choose("second", 1).status_code == 409
    assert choose("second", 2, second, "Independent decision").status_code == 200
    reviewed = read(3)
    pair = reviewed["pairs"]["size"]
    assert pair["state"] == expected and "author" not in pair
    assert pair["first"]["note"] == "Private first decision"
    assert pair["second"]["by"] == "second"
    assert reviewed["original"]["size"] == 1
    assert choose("single", 3).status_code == 409
    assert choose("second", 3).status_code == 409
    if expected == "disputed":
        assert not reviewed["reviews"]
        assert choose("resolve", 3, note="  ").status_code == 400
        client.force_login(owner)
        assert choose("resolve", 3, note="Use the enrollment passage").status_code == 200
        final = read(4)
        assert final["pairs"]["size"] == {**pair, "state": "resolved"}
        assert final["reviews"]["size"]["note"] == "Use the enrollment passage"
        assert choose("resolve", 4, note="overwrite").status_code == 409
    else:
        assert reviewed["reviews"]["size"]["passage"] == 1
        assert choose("resolve", 3, note="overwrite").status_code == 409
    assert "Private first" not in str(list(lab.events.values_list("detail", flat=True)))


def test_personal_projects_cannot_request_second_reviewer(client, setup):
    url, papers = setup
    assert (
        post(
            client,
            url,
            action="review",
            stage="first",
            **papers[0],
            field="size",
            passage=1,
            status="verified",
            note="",
        ).status_code
        == 400
    )
    assert not Paper.objects.exclude(evidence_version=0).exists()
