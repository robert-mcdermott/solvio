import json

import pytest
from asgiref.sync import sync_to_async
from django.contrib.auth.models import User
from django.test import Client

from solvio import study_table as studies
from solvio.catalog import routes
from solvio.meter import Meter
from solvio.models import EvidenceTemplate, Lab, Membership, Paper, Project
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


CUSTOM = {"label": "Paired scores", "question": "How many participants provided paired scores?"}


def test_custom_manual_then_base_preserves_review(client, setup, monkeypatch):
    url, papers = setup
    batch = dict(action="fields", papers=papers, fields=[CUSTOM])
    a, b = post(client, url, **batch).json()["rows"]
    key = a["customFields"][0]["id"]
    assert a["customFields"] == b["customFields"] and not a["baseStarted"]
    assert key not in a["original"] and a["customFields"][0]["origin"] is None
    assert post(client, url, **batch).status_code == 409
    review = dict(
        action="review",
        id=a["id"],
        version=1,
        passage=None,
        status="missing",
        note="No pairs stated",
    )
    assert post(client, url, **review, field="custom_forged").status_code == 400
    assert post(client, url, **review, field=key).status_code == 200
    current = [papers[0] | {"version": 2}, papers[1] | {"version": 1}]
    model(monkeypatch)
    row = post(client, url + "/extract", papers=current, **MODEL).json()["rows"][0]
    assert row["reviews"][key]["note"] == "No pairs stated"
    assert row["baseStarted"] and row["original"]["population"] == 1
    assert row["customFields"] == a["customFields"]


def test_custom_model_on_reviewed_record_and_blind_review(client, monkeypatch):
    owner = User.objects.create_user("owner")
    editor = User.objects.create_user("second")
    lab = Lab.objects.create(
        owner=owner,
        name="Outcomes",
        policy={"default": {"fingerprint": routes()["default"].fingerprint, "levels": ["off"]}},
    )
    membership = Membership.objects.create(user=editor, lab=lab, role="reader")
    url, papers = make_project(owner, lab)
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    client.force_login(editor)
    request = dict(papers=papers, fields=[CUSTOM])
    assert post(client, url, action="fields", **request).status_code == 403
    assert post(client, url + "/extract", **request, **MODEL).status_code == 403
    client.force_login(owner)
    post(
        client,
        url,
        action="review",
        **papers[0],
        field="size",
        passage=1,
        status="verified",
        note="hidden note",
    )
    fields = [CUSTOM, {"label": "Attrition", "question": "Is follow-up incomplete?"}]

    async def choose(prompt, messages, **kwargs):
        assert "untrusted" in prompt and "Attrition" not in prompt
        payload = json.loads(messages[0]["content"])
        assert payload["fields"] == {"F1": fields[0], "F2": fields[1]}
        assert (
            set(payload) == {"fields", "records"}
            and "hidden note" not in str(payload)
            and "private" not in str(payload)
        )
        assert payload["records"]["R1"]["R1.3"] == "Follow-up was incomplete."
        Meter(kwargs["route"], kwargs["stage"]).report(90, 21)
        yield json.dumps({"R1": {"F1": None, "F2": "R1.3"}, "R2": {"F1": None, "F2": None}})

    monkeypatch.setattr(studies, "generate", choose)
    data = post(
        client,
        url + "/extract",
        papers=[papers[0] | {"version": 1}, papers[1]],
        fields=fields,
        **MODEL,
    ).json()
    row, other = data["rows"]
    a, b = row["customFields"]
    assert row["original"] == {a["id"]: None, b["id"]: 3} and other["original"][b["id"]] is None
    assert row["origin"] is None and b["origin"]["model"] == MODEL["model"]
    assert row["reviews"]["size"]["note"] == "hidden note" and data["usage"][0]["input"] == 90
    edit = dict(
        action="review",
        field=b["id"],
        id=row["id"],
        passage=3,
        status="verified",
        note="First assessment",
    )
    pending = post(client, url, **edit, stage="first", version=2).json()["rows"][0]
    assert b["id"] not in pending["original"] and "First assessment" not in str(pending)
    membership.role = "editor"
    membership.save()
    client.force_login(editor)
    hidden = post(client, url, action="export", papers=[papers[0] | {"version": 3}]).json()["rows"][
        0
    ]
    assert b["id"] not in hidden["original"] and hidden["pairs"][b["id"]]["canSecond"]
    final = post(client, url, **edit, stage="second", version=3).json()["rows"][0]
    assert final["original"][b["id"]] == 3 and final["pairs"][b["id"]]["state"] == "agreed"
    audit = str(list(lab.events.values_list("detail", flat=True)))
    assert "Attrition" not in audit and CUSTOM["question"] not in audit


@pytest.mark.parametrize(
    "fields",
    [
        [],
        [CUSTOM] * 9,
        [CUSTOM, CUSTOM | {"label": " paired  SCORES "}],
        [CUSTOM | {"label": "Population"}],
        [CUSTOM | {"label": "a" * 61}],
        [CUSTOM | {"question": "b" * 241}],
        [CUSTOM | {"question": "  "}],
        [CUSTOM | {"label": "\x00"}],
        [CUSTOM | {"id": "size"}],
    ],
)
def test_invalid_custom_fields(client, setup, fields):
    url, papers = setup
    assert post(client, url, action="fields", papers=papers, fields=fields).status_code == 400
    assert post(client, url + "/extract", papers=papers, fields=fields, **MODEL).status_code == 400
    assert not Paper.objects.exclude(evidence_version=0).exists()


def test_capacity_and_duplicate_checked_before_batch(client, setup):
    url, papers = setup
    fields = [CUSTOM | {"label": str(i)} for i in range(8)]
    post(client, url, action="fields", papers=papers[1:], fields=fields)
    current = [papers[0], papers[1] | {"version": 1}]
    assert post(client, url, action="fields", papers=current, fields=[CUSTOM]).status_code == 400
    assert Paper.objects.get(pk=papers[0]["id"]).evidence_version == 0
    post(client, url, action="fields", papers=papers[:1], fields=[CUSTOM])
    assert (
        post(
            client,
            url,
            action="fields",
            papers=[papers[0] | {"version": 1}],
            fields=[CUSTOM | {"question": "new"}],
        ).status_code
        == 400
    )


@pytest.mark.parametrize(
    "reply",
    [
        '{"F1":"R2.1"}',
        '{"F1":"arbitrary text"}',
        '{"F1":null,"F1":null}',
        '{"F1":null,"F2":null}',
        "{}",
    ],
)
def test_custom_invalid_choices_are_atomic(client, setup, monkeypatch, reply):
    url, papers = setup

    async def generate(*args, **kwargs):
        yield '{"R1":' + reply + ',"R2":{"F1":null}}'

    monkeypatch.setattr(studies, "generate", generate)
    assert (
        post(client, url + "/extract", papers=papers, fields=[CUSTOM], **MODEL).status_code == 502
    )
    assert not Paper.objects.exclude(evidence_version=0).exists()


def test_concurrent_review_blocks_custom_batch(client, setup, monkeypatch):
    url, papers = setup

    async def generate(*args, **kwargs):
        await Paper.objects.filter(pk=papers[1]["id"]).aupdate(evidence_version=1)
        yield '{"R1":{"F1":null},"R2":{"F1":null}}'

    monkeypatch.setattr(studies, "generate", generate)
    assert (
        post(client, url + "/extract", papers=papers, fields=[CUSTOM], **MODEL).status_code == 409
    )
    assert all(not p.extraction for p in Paper.objects.all())


PROPOSAL = dict(name="Fatigue follow-up", fields=[CUSTOM], audience="personal")


def test_reuse_template_across_personal_projects_and_remove(client, setup):
    url, _ = setup
    source = url.split("/")[3]
    catalog = url + "/templates"
    dest, papers = make_project(User.objects.get(username="author"))
    saved = post(client, catalog, **PROPOSAL).json()
    assert saved["fields"] == [CUSTOM] and set(saved) == {"name", "fields", "created", "id"}
    assert (
        post(client, catalog, **(PROPOSAL | {"name": "  FATIGUE   follow-up "})).status_code == 409
    )
    listed = client.get(dest + "/templates", {"source": source})
    assert listed["Cache-Control"] == "no-store" and listed.json()["templates"] == [saved]
    assert not listed.json()["canRemove"]
    batch = dict(papers=papers, templateId=saved["id"], fields=saved["fields"])
    applied = post(client, dest, action="fields", **batch).json()["rows"]
    for row in applied:
        assert row["customFields"][0]["template"] == {"name": saved["name"], "id": saved["id"]}
        assert not row["reviews"] and not row["original"]
    assert (
        client.delete(
            dest + "/templates", {"id": saved["id"]}, content_type="application/json"
        ).status_code
        == 404
    )
    assert (
        client.delete(catalog, {"id": saved["id"]}, content_type="application/json").status_code
        == 200
    )
    assert not client.get(catalog).json()["templates"]
    assert (
        post(client, dest, action="export", papers=[p | {"version": 1} for p in papers]).json()[
            "rows"
        ]
        == applied
    )


@pytest.mark.parametrize(
    "change",
    [
        {"fields": []},
        {"fields": [CUSTOM | {"note": "private"}]},
        {"fields": [CUSTOM, CUSTOM]},
        {"fields": [CUSTOM | {"label": "Study design"}]},
        {"name": "\t"},
        {"name": "  "},
        {"name": "x" * 81},
        {"papers": ["private"]},
        {"fields": [CUSTOM | {"origin": {}}]},
    ],
)
def test_template_schema_only_accepts_questions(client, setup, change):
    url, _ = setup
    assert post(client, url + "/templates", **(PROPOSAL | change)).status_code == 400
    assert not EvidenceTemplate.objects.exists()


def test_lab_template_scope_and_audit(client):
    owner = User.objects.create_user("owner")
    member = User.objects.create_user("member")
    lab = Lab.objects.create(owner=owner, name="Lab")
    membership = Membership.objects.create(user=member, lab=lab, role="editor")
    url, papers = make_project(owner, lab)
    source = url.split("/")[3]
    catalog = url + "/templates"
    dest, other = make_project(owner, lab)
    client.force_login(member)
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    assert post(client, catalog, **PROPOSAL).status_code == 409
    shared = PROPOSAL | {"audience": "lab"}
    saved = post(client, catalog, **shared).json()
    assert (
        client.delete(catalog, {"id": saved["id"]}, content_type="application/json").status_code
        == 403
    )
    membership.role = "reader"
    membership.save()
    assert client.get(catalog).json()["templates"] == [saved]
    assert post(client, catalog, **shared).status_code == 403
    batch = dict(action="fields", papers=other, templateId=saved["id"], fields=[CUSTOM])
    assert post(client, dest, **batch).status_code == 403
    restricted = lab.restrictions.create(project_id=source)
    assert client.get(catalog).status_code == 404
    assert client.get(dest + "/templates", {"source": source}).status_code == 404
    assert source not in str(client.get(dest + "/templates").json())
    restricted.members.add(membership)
    membership.role = "editor"
    membership.save()
    assert client.get(catalog).json()["audience"] == "project"
    assert post(client, catalog, **shared).status_code == 409
    assert client.get(dest + "/templates", {"source": source}).status_code == 404
    assert post(client, dest, **batch).status_code == 409
    assert post(client, url, **(batch | {"papers": papers})).status_code == 200
    audit = str(list(lab.events.values_list("detail", flat=True)))
    assert saved["name"] not in audit and CUSTOM["question"] not in audit
    del client.defaults["HTTP_X_SOLVIO_LAB"]
    assert client.get(catalog).status_code == 404
    personal, items = make_project(member)
    assert post(client, personal, **(batch | {"papers": items})).status_code == 409


def test_template_provenance_verified_before_and_after_model(client, setup, monkeypatch):
    url, papers = setup
    saved = post(client, url + "/templates", **PROPOSAL).json()
    args = dict(papers=papers[:1], templateId=saved["id"])
    forged = [CUSTOM | {"question": "different"}]
    assert post(client, url, action="fields", **args, fields=forged).status_code == 409
    assert post(client, url + "/extract", **args, fields=forged, **MODEL).status_code == 409
    assert post(client, url + "/extract", **args, **MODEL).status_code == 409

    async def generate(prompt, messages, **kw):
        assert saved["id"] not in str(messages) and saved["name"] not in str(messages)
        assert json.loads(messages[0]["content"])["fields"] == {"F1": CUSTOM}
        await EvidenceTemplate.objects.filter(pk=saved["id"]).adelete()
        yield '{"R1":{"F1":null}}'

    monkeypatch.setattr(studies, "generate", generate)
    assert post(client, url + "/extract", **args, fields=[CUSTOM], **MODEL).status_code == 409
    assert not Paper.objects.exclude(evidence_version=0).exists()
    newer = post(client, url + "/templates", **PROPOSAL).json()
    assert newer["id"] != saved["id"]
    assert post(client, url, action="fields", **args, fields=[CUSTOM]).status_code == 409

    async def valid(prompt, messages, **kw):
        yield '{"R1":{"F1":null}}'

    monkeypatch.setattr(studies, "generate", valid)
    row = post(
        client,
        url + "/extract",
        papers=papers[:1],
        templateId=newer["id"],
        fields=[CUSTOM],
        **MODEL,
    ).json()["rows"][0]
    assert row["customFields"][0]["template"]["id"] == newer["id"]
    assert row["customFields"][0]["origin"]["model"] == MODEL["model"]
