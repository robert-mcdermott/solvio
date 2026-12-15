import hashlib
import json

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from solvio.models import ArtifactRevision, Lab, Membership, Project, ProjectRestriction

pytestmark = pytest.mark.django_db
DATA = b"\xef\xbb\xbfScore,Group\r\n1,A\r\n2,B\r\n"


def packet(data=DATA, parent=None, **patch):
    report = {
        "version": "solvio-descriptive-1",
        "input": {
            "sha256": hashlib.sha256(data).hexdigest(),
            "delimiter": ",",
            "rows": 2,
            "columns": 2,
        },
        "column": {"name": "Score", "position": 1, "unit": ""},
        "method": "numeric",
        "missingRule": "common",
        "observed": 2,
        "missing": 0,
        "statistics": {
            "mean": 1.5,
            "sampleSD": 0.707,
            "min": 1,
            "q1": 1.25,
            "median": 1.5,
            "q3": 1.75,
            "max": 2,
        },
        "distribution": [
            {"kind": "interval", "lower": 1, "upper": 2, "inclusive": True, "count": 2}
        ],
        **patch,
    }
    fields = (
        {"parent": parent}
        if parent
        else {"title": "Survey", "table": SimpleUploadedFile("table.csv", data)}
    )
    return {**fields, "report": SimpleUploadedFile("report.json", json.dumps(report).encode())}


def endpoint(project):
    return f"/api/projects/{project.pk}/artifacts"


def sign_in(name, lab=None):
    user = User.objects.create_user(name)
    browser = Client()
    browser.force_login(user)
    if lab:
        browser.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    return browser, user


def test_immutable_revisions_preserve_bytes_and_expire_together():
    browser, user = sign_in("alice")
    project = Project.objects.create(owner=user, title="Methods")
    path = endpoint(project)
    first = browser.post(path, packet())
    assert first.status_code == 201
    key = first.json()["id"]
    assert first.json()["series"] == key
    detail = path + "/" + key
    original = browser.get(detail)
    assert original.json()["table"].encode() == DATA
    assert original["Cache-Control"] == "no-store"
    second = browser.post(path, packet(parent=key, missingRule="blank")).json()
    assert second["series"] == key and second["version"] == 2
    assert ArtifactRevision.objects.filter(table__isnull=False).count() == 1
    assert browser.get(detail).json() == original.json()
    assert browser.post(path, packet(parent=key)).status_code == 409
    assert browser.delete(detail).status_code == 409
    assert browser.patch(detail, {}, content_type="application/json").status_code == 405
    listing = browser.get(path)
    assert listing["Cache-Control"] == "no-store"
    assert listing.json()["items"] == [second, first.json()]
    assert not {"table", "report", "sha256"} & second.keys()
    assert "artifacts" not in browser.get(path.removesuffix("/artifacts")).json()
    assert browser.delete(path + "/" + second["id"]).status_code == 200
    assert browser.get(detail).status_code == 404
    assert not ArtifactRevision.objects.exists()


def test_scope_guest_and_tamper_checks():
    browser, user = sign_in("alice")
    other, _ = sign_in("bob")
    guest, guest_user = sign_in("guest-test")
    assert (
        guest.post(endpoint(Project.objects.create(owner=guest_user)), packet()).status_code == 404
    )
    project = Project.objects.create(owner=user)
    path = endpoint(project)
    key = browser.post(path, packet()).json()["id"]
    detail = path + "/" + key
    for blocked in (other, Client()):
        assert blocked.get(path).status_code == 404
        assert blocked.get(detail).status_code == 404
        assert blocked.delete(detail).status_code == 404
        assert blocked.post(path, packet()).status_code == 404
    elsewhere = endpoint(Project.objects.create(owner=user))
    assert browser.get(elsewhere + "/" + key).status_code == 404
    assert browser.post(elsewhere, packet(parent=key)).status_code == 404
    assert browser.post(path, packet(parent=key, data=DATA.replace(b"1", b"9"))).status_code == 400
    ArtifactRevision.objects.update(report="{}")
    assert browser.get(detail).status_code == 409
    assert browser.delete(path.removesuffix("/artifacts")).status_code == 200
    assert not ArtifactRevision.objects.exists()


def test_shared_grants_revocation_and_metadata_only_audit():
    owner, user = sign_in("owner")
    lab = Lab.objects.create(name="Team", owner=user)
    owner.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    reader, r = sign_in("reader", lab)
    editor, e = sign_in("editor", lab)
    membership = Membership.objects.create(user=r, lab=lab, role="reader")
    Membership.objects.create(user=e, lab=lab, role="editor")
    project = Project.objects.create(lab=lab, owner=user)
    path = endpoint(project)
    key = editor.post(path, packet()).json()["id"]
    detail = path + "/" + key
    assert reader.get(path).json()["items"][0]["id"] == key
    assert reader.get(detail).status_code == 200
    assert reader.post(path, packet()).status_code == 403
    assert reader.delete(detail).status_code == editor.delete(detail).status_code == 403
    restriction = ProjectRestriction.objects.create(project_id=project.pk, lab=lab)
    assert reader.get(detail).status_code == 404
    assert editor.post(path, packet(parent=key)).status_code == 404
    restriction.members.add(membership)
    assert reader.get(detail).status_code == 200
    membership.delete()
    assert reader.get(detail).status_code == 404
    assert owner.delete(detail).status_code == 200
    events = list(lab.events.values_list("action", "detail"))
    assert {a for a, _ in events} == {"Analysis saved", "Analysis deleted", "Project data served"}
    assert all(set(d) <= {"role", "project", "artifact", "version", "artifacts"} for _, d in events)


def test_invalid_payloads_are_rejected_and_quota_is_enforced(monkeypatch):
    browser, user = sign_in("alice")
    path = endpoint(Project.objects.create(owner=user))
    for payload in [
        packet(data=b"x,y\n1,2\n"),
        packet(data=b"x" * 1048577),
        packet(data=DATA + b"\x00"),
        packet(version="python"),
        packet(input={}),
        packet(column={"name": "Group", "position": 1, "unit": ""}),
        packet(missingRule="bad"),
        packet(method=[]),
        packet(code="unsupported"),
        packet(
            distribution=[{"kind": "category", "value": "abc", "count": 1, "code": "untrusted"}]
        ),
        {**packet(), "question": "not saved"},
        {**packet(), "title": " "},
        {**packet(), "report": SimpleUploadedFile("report.json", b"[]")},
    ]:
        assert browser.post(path, payload).status_code == 400
    assert not ArtifactRevision.objects.exists()
    monkeypatch.setattr("solvio.artifacts.MAX_VERSIONS", 1)
    assert browser.post(path, packet()).status_code == 201
    assert browser.post(path, packet()).status_code == 409


def workflow(parent=None, score="c1", second=False):
    step = dict(operation="summary", x=score, y=None, unit="points", yUnit="", missing="common")
    return {
        "kind": "workflow",
        **({"parent": parent} if parent else {"title": "Follow-up scores"}),
        "snapshot": dict(
            schemaVersion="solvio.table-workflow.v1",
            plan=dict(steps=[step, step | dict(operation="groups", y="c2")], focus=0),
            labels={score: "Follow-up" if second else "Score", "c2": "Site"},
            rows=3,
            synthetic=True,
            input=("b" if second else "a") * 64,
            output=("d" if second else "c") * 64,
            estimates=[
                dict(operation="summary", n=2, mean=2, median=2),
                dict(
                    operation="groups",
                    n=2,
                    categories=[dict(label="North", n=1, mean=1), dict(label="South", n=1, mean=3)],
                ),
            ],
        ),
    }


def test_workflow_series_uses_no_table_and_cannot_mix_with_table_artifacts():
    browser, user = sign_in("researcher")
    project = Project.objects.create(owner=user)
    path = endpoint(project)
    data = workflow()
    first = browser.post(path, data, content_type="application/json")
    assert first.status_code == 201
    key = first.json()["id"]
    detail = path + "/" + key
    original = browser.get(detail)
    assert original["Cache-Control"] == "no-store"
    assert original.json() == data["snapshot"]
    assert ArtifactRevision.objects.get().table is None
    assert browser.post(path, packet(parent=key)).status_code == 404
    ordinary = browser.post(path, packet()).json()["id"]
    assert (
        browser.post(path, workflow(ordinary), content_type="application/json").status_code == 404
    )
    packet2 = workflow(key, "c3", True)
    other = endpoint(Project.objects.create(owner=user))
    assert browser.post(other, packet2, content_type="application/json").status_code == 404
    second = browser.post(path, packet2, content_type="application/json")
    assert (
        second.status_code == 201
        and second.json()["version"] == 2
        and second.json()["series"] == key
    )
    assert browser.get(detail).json() == data["snapshot"]
    assert browser.post(path, packet2, content_type="application/json").status_code == 409
    assert browser.delete(detail).status_code == 409
    last = path + "/" + second.json()["id"]
    ArtifactRevision.objects.filter(operation="workflow").update(report="{}")
    assert browser.get(last).status_code == 409
    assert browser.delete(last).status_code == 200
    assert browser.get(detail).status_code == 404
    assert ArtifactRevision.objects.count() == 1


def test_workflow_validates_steps_aggregates_and_column_lineage():
    browser, user = sign_in("a")
    path = endpoint(Project.objects.create(owner=user))

    def post(data):
        return browser.post(path, data, content_type="application/json")

    base = workflow()
    snap = base["snapshot"]
    for invalid in [
        dict(table="file"),
        dict(rows=[1]),
        dict(input="bad"),
        dict(labels=snap["labels"] | {"c3": "unused"}),
        dict(labels={"c1": "X", "c2": "X"}),
        dict(estimates=[]),
        dict(estimates=[snap["estimates"][0] | dict(n=4), snap["estimates"][1]]),
        dict(estimates=[snap["estimates"][0], snap["estimates"][1] | dict(n=1)]),
        dict(estimates=list(reversed(snap["estimates"]))),
        dict(
            estimates=[
                snap["estimates"][0],
                snap["estimates"][1] | {"categories": [dict(label="North", n=2, mean=2)]},
            ]
        ),
    ]:
        assert post(base | {"snapshot": snap | invalid}).status_code == 400
    assert post(base | {"question": "private"}).status_code == 400
    key = post(base).json()["id"]
    for change in [dict(rows=4), dict(synthetic=False)]:
        altered = workflow(key)
        altered["snapshot"].update(change)
        assert post(altered).status_code == 409
    altered = workflow(key)
    altered["snapshot"]["estimates"][0]["mean"] = 99
    assert post(altered).status_code == 409
    altered = workflow(key, second=True)
    altered["snapshot"]["plan"]["steps"][1]["unit"] = "days"
    assert post(altered).status_code == 409
    altered = workflow(key, second=True)
    altered["snapshot"]["labels"]["c3"] = "Another measurement"
    altered["snapshot"]["plan"]["steps"][1]["x"] = "c3"
    assert post(altered).status_code == 409
    assert ArtifactRevision.objects.count() == 1


def test_workflow_roles_and_revocation():
    owner, user = sign_in("pi")
    lab = Lab.objects.create(name="Study", owner=user)
    owner.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    reader, r = sign_in("read-only", lab)
    editor, e = sign_in("author", lab)
    Membership.objects.create(user=r, lab=lab, role="reader")
    m = Membership.objects.create(user=e, lab=lab, role="editor")
    project = Project.objects.create(lab=lab, owner=user)
    path = endpoint(project)
    assert reader.post(path, workflow(), content_type="application/json").status_code == 403
    first = editor.post(path, workflow(), content_type="application/json")
    key = first.json()["id"]
    detail = path + "/" + key
    assert reader.get(detail).status_code == 200
    assert editor.delete(detail).status_code == 403
    restriction = ProjectRestriction.objects.create(project_id=project.pk, lab=lab)
    assert reader.get(detail).status_code == 404
    restriction.members.add(m)
    assert editor.get(detail).status_code == 200
    m.delete()
    assert editor.post(path, workflow(key), content_type="application/json").status_code == 404
    assert owner.delete(detail).status_code == 200
    assert "North" not in str(list(lab.events.values_list("detail", flat=True)))


def expression_workflow():
    return dict(
        schemaVersion="solvio.expression-workflow.v1",
        synthetic=True,
        input="a" * 64,
        output="b" * 64,
        rows=600,
        labels={"c1": "Gene"},
        tested=599,
        skipped=1,
        higher=38,
        lower=39,
        filters=dict(alpha=0.05, minimum=1),
        plan=dict(
            method="moderated",
            gene=0,
            effect=-1,
            p=-1,
            reference=[1, 2, 3],
            comparison=[4, 5, 6],
            baseline="Luminal",
            contrast="Basal-like",
            correction="BH",
        ),
    )


def survival_workflow():
    return dict(
        schemaVersion="solvio.survival-workflow.v1",
        synthetic=True,
        input="a" * 64,
        output="b" * 64,
        rows=12,
        labels={"c1": "ID", "c2": "Months", "c3": "Status", "c4": "Arm", "c5": "Age"},
        plan=dict(
            columns=dict(id=0, time=1, status=2, group=3),
            event="1",
            censored="0",
            unit="months",
            origin="Enrollment",
            endpoint="Death",
            comparison=dict(logRank=True, cox=True, reference="A", covariates=[4]),
        ),
        cohorts=[
            dict(name="A", n=6, events=4, median=11),
            dict(name="B", n=6, events=2, median=None),
        ],
        logRankP=0.12,
        coxP=0.14,
        ratios=[dict(hr=0.8, lower=0.4, upper=1.3), dict(hr=1.1, lower=1.0, upper=1.2)],
    )


@pytest.mark.parametrize(
    "factory,operation", [(expression_workflow, "expression"), (survival_workflow, "survival")]
)
def test_skill_workflow_round_trip_and_settings(factory, operation):
    browser, user = sign_in("owner")
    path = endpoint(Project.objects.create(owner=user))
    original = factory()

    def save(snapshot, **target):
        return browser.post(
            path,
            dict(kind="workflow", snapshot=snapshot, **target),
            content_type="application/json",
        )

    first = save(original, title="Independent cohorts")
    assert first.status_code == 201 and first.json()["operation"] == operation
    key = first.json()["id"]
    assert browser.get(path + "/" + key).json() == original
    assert browser.post(path, packet(parent=key)).status_code == 404
    assert save(original | dict(output="f" * 64), parent=key).status_code == 409
    assert save(workflow()["snapshot"], parent=key).status_code == 404
    nxt = original | dict(input="c" * 64, output="d" * 64)
    plan = nxt["plan"]
    if operation == "expression":
        for changes in [
            dict(baseline="Basal-like", contrast="Luminal"),
            dict(correction="Bonferroni"),
            dict(method="welch"),
        ]:
            assert save(nxt | dict(plan=plan | changes), parent=key).status_code == 409
        assert save(nxt | dict(filters=dict(alpha=0.1, minimum=1)), parent=key).status_code == 409
        nxt["plan"] = plan | dict(reference=[1, 2, 3, 7])
    else:
        for changes in [
            dict(event="0", censored="1"),
            dict(unit="days"),
            dict(origin="Diagnosis"),
            dict(comparison=plan["comparison"] | dict(reference="B")),
        ]:
            assert save(nxt | dict(plan=plan | changes), parent=key).status_code == 409
        nxt["plan"] = plan | dict(columns=plan["columns"] | dict(time=5))
        nxt["labels"] = nxt["labels"] | {"c6": "Follow-up"}
        del nxt["labels"]["c2"]
    assert save(nxt, parent=key).status_code == 201
    assert not ArtifactRevision.objects.exclude(table=None).exists()


def test_skill_workflow_rejects_raw_data_and_invalid_aggregates():
    browser, user = sign_in("owner")
    path = endpoint(Project.objects.create(owner=user))
    ex = expression_workflow()
    km = survival_workflow()
    for snapshot in [
        ex | dict(genes=["EGFR"]),
        ex | dict(tested=600),
        ex | dict(lower=598),
        ex | dict(labels={"c1": "Gene", "c2": "Sample A"}),
        ex | dict(plan=ex["plan"] | dict(reference=[1, 2, 4])),
        km | dict(participants=["sample"]),
        km | dict(coxP=1.1),
        km | dict(ratios=[]),
        km | dict(ratios=[dict(hr=2, lower=0.5, upper=1.2), km["ratios"][1]]),
        km | dict(rows=8),
        km | dict(cohorts=[km["cohorts"][0], km["cohorts"][1] | dict(events=7)]),
        km | dict(plan=km["plan"] | dict(comparison=None)),
        km | dict(plan=km["plan"] | dict(event="0")),
        km | dict(labels=km["labels"] | {"c7": "Other"}),
    ]:
        assert (
            browser.post(
                path,
                dict(kind="workflow", snapshot=snapshot, title="Example"),
                content_type="application/json",
            ).status_code
            == 400
        )
    assert not ArtifactRevision.objects.exists()


def test_followup_workflow_validates_group_sizes_and_missing_baselines():
    browser, user = sign_in("followup")
    path = endpoint(Project.objects.create(owner=user))
    data = workflow()
    item = data["snapshot"]
    item["labels"]["c2"] = "Week 8"
    item["plan"]["steps"][1]["operation"] = "followup"
    recorded = dict(label="Follow-up recorded", total=2, n=2, mean=2)
    missing = dict(label="Follow-up missing", total=1, n=0, mean=None)
    item["estimates"][1] = dict(operation="followup", n=2, categories=[recorded, missing])
    for patch in [dict(total=2), dict(n=1), dict(label="Other"), dict(mean=0)]:
        item["estimates"][1]["categories"][1] = missing | patch
        assert browser.post(path, data, content_type="application/json").status_code == 400
    item["estimates"][1]["categories"][1] = missing
    assert browser.post(path, data, content_type="application/json").status_code == 201


def test_followup_project_table_reopens_with_its_own_operation():
    browser, user = sign_in("baseline")
    path = endpoint(Project.objects.create(owner=user))
    data = b"Score,Week 8\n0,0\n2,\n"
    stats = dict(mean=0, sampleSD=None, min=0, q1=0, median=0, q3=0, max=0)

    def status(label, number):
        return dict(
            value=label,
            count=1,
            observed=1,
            missing=0,
            statistics={k: number if v is not None else v for k, v in stats.items()},
        )

    report = dict(
        version="solvio-followup-1",
        input=dict(sha256=hashlib.sha256(data).hexdigest(), delimiter=",", rows=2, columns=2),
        column=dict(name="Score", position=1, unit=""),
        groupBy=dict(name="Week 8", position=2),
        missingRule="common",
        observed=2,
        missing=0,
        figure=dict(width=175, palette="teal"),
        groups=[status("Follow-up recorded", 0), status("Follow-up missing", 2)],
    )

    def save():
        return browser.post(
            path,
            dict(
                title="Coverage",
                table=SimpleUploadedFile("t.csv", data),
                report=SimpleUploadedFile("r.json", json.dumps(report).encode()),
            ),
        )

    result = save()
    assert result.status_code == 201 and result.json()["operation"] == "followup"
    report["groups"].reverse()
    assert save().status_code == 400
