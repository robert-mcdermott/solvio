import hashlib
import json

import httpx
import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile

from solvio import anndata_pilot, library_storage
from solvio.analysis_packages import BUNDLE
from solvio.inspect_anndata import InspectionRunner, inspection_service
from solvio.library_contract import Plan, Result, script_hash
from solvio.library_runner import LibraryRunner

DATA = b"value\n1\n1\n"
ENV = {
    "lock": hashlib.sha256((BUNDLE / "uv.lock").read_bytes()).hexdigest(),
    "script": script_hash(),
    "h5py": "3.16.0",
    "numpy": "2.3.0",
    "pyarrow": "24.0.0",
}


def result(plan):
    return {
        "plan": plan,
        "fields": [{"name": "value", "shape": [2], "kind": "numeric"}],
        "stats": {
            "mean": 1.0,
            "sd": 0.0,
            "observed": 2,
            "missing": 0,
            "zeros": 0,
            "bins": [2],
            "edges": [1.0, 1.0],
        },
    }


@pytest.mark.parametrize(
    "change",
    [{"bins": [1]}, {"missing": 1}, {"zeros": 1}, {"mean": 0.5}, {"edges": [0, 2]}, {"sd": 1.0}],
)
def test_inconsistent_measurements(change):
    plan = Plan(
        format="csv", field="value", sha256=hashlib.sha256(DATA).hexdigest(), size=len(DATA)
    )
    report = result(plan.model_dump())
    report["stats"].update(change)
    with pytest.raises(ValueError):
        Result.model_validate(report).verify(plan)


@pytest.mark.django_db(transaction=True)
def test_storage_dispatch_rechecks_authority_and_output(settings, client, tmp_path, monkeypatch):
    settings.ANNDATA_PILOT = True
    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    monkeypatch.setattr(anndata_pilot, "listening", lambda endpoint: True)
    runner = InspectionRunner(None, "a" * 64)
    app = inspection_service(runner)
    monkeypatch.setattr(httpx, "AsyncHTTPTransport", lambda **kw: httpx.ASGITransport(app=app))
    calls = []
    mode = "ok"

    async def analyze(self, data=None):
        if data is None:
            return json.dumps(ENV).encode()
        raw = b"".join([chunk async for chunk in data])
        header, content = raw.split(b"\n", 1)
        calls.append(content)
        assert b"private.csv" not in header and b"owner" not in header
        out = result(json.loads(header))
        if mode == "wrong":
            out["plan"]["sha256"] = "b" * 64
        elif mode == "bad":
            out["stats"]["bins"] = [1000]
        elif mode == "invalid":
            return b'{"error":"numeric"}'
        return json.dumps(out).encode()

    monkeypatch.setattr(LibraryRunner, "container", analyze)
    owner = User.objects.create_user("owner")
    client.force_login(owner)
    entry = client.post("/api/files", {"file": SimpleUploadedFile("private.csv", DATA)}).json()[
        "files"
    ][0]
    ver = entry["versions"][0]
    source = {"name": entry["name"], **{k: ver[k] for k in ("id", "number", "sha256")}}
    url = "/api/files/versions/" + ver["id"] + "/summary"

    def send(**kwargs):
        payload = {"source": source, "field": "value"}
        return client.post(
            url, payload, HTTP_HOST="localhost", content_type="application/json", **kwargs
        )

    assert send(HTTP_X_SOLVIO_LAB="lab").status_code == 404
    assert send(REMOTE_ADDR="192.0.2.1").status_code == 404
    client.force_login(User.objects.create_user("other"))
    assert send().status_code == 404
    client.force_login(owner)
    source["number"] = 2
    assert send().status_code == 404 and not calls
    source["number"] = 1
    assert send().json()["result"]["stats"]["observed"] == 2 and calls == [DATA]
    for mode, expected in [("wrong", 502), ("bad", 502), ("invalid", 422)]:
        assert send().status_code == expected, mode
    old = library_storage.verified_copy

    def revoke(version):
        handle = old(version)
        version.file.delete()
        return handle

    monkeypatch.setattr(library_storage, "verified_copy", revoke)
    assert send().status_code == 404 and len(calls) == 4


@pytest.mark.django_db(transaction=True)
def test_second_input_must_be_owned_and_current(settings, client, tmp_path, monkeypatch):
    settings.ANNDATA_PILOT = True
    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    monkeypatch.setattr(anndata_pilot, "listening", lambda endpoint: True)

    def upload(user, name):
        client.force_login(user)
        files = client.post("/api/files", {"file": SimpleUploadedFile(name, DATA)}).json()["files"]
        ver = next(f for f in files if f["name"] == name)["versions"][0]
        return {"name": name, **{k: ver[k] for k in ("id", "number", "sha256")}}

    foreign = upload(User.objects.create_user("colleague"), "theirs.csv")
    user = User.objects.create_user("owner")
    first = upload(user, "values.csv")
    second = upload(user, "groups.csv")
    third = upload(user, "visits.csv")
    monkeypatch.setattr(
        library_storage, "verified_copy", lambda v: pytest.fail("read before authorization")
    )
    for pin in (foreign, dict(second, number=2), dict(second, sha256="0" * 64), first):
        reply = client.post(
            "/api/files/versions/" + first["id"] + "/summary",
            dict(
                source=first,
                other=pin,
                field="value",
                predictors=["arm"],
                key="id",
                method="groups",
            ),
            HTTP_HOST="localhost",
            content_type="application/json",
        )
        assert reply.status_code == (400 if pin == first else 404)
        reply = client.post(
            "/api/files/versions/" + first["id"] + "/summary",
            dict(source=first, other=second, additional=[third, pin], field=None, discover=True),
            HTTP_HOST="localhost",
            content_type="application/json",
        )
        assert reply.status_code == (400 if pin == first else 404)


def test_independent_digests_across_arbitrary_chunk_boundaries():
    import asyncio

    from fastapi import HTTPException

    from solvio.library_runner import input_stream

    other = b"id,arm\n1,A\n"
    plan = Plan(
        format="csv",
        field="value",
        sha256=hashlib.sha256(DATA).hexdigest(),
        size=len(DATA),
        method="groups",
        predictors=["arm"],
        key="id",
        other=dict(format="csv", size=len(other), sha256=hashlib.sha256(other).hexdigest()),
    )

    class Request:
        def __init__(self, tail):
            self.tail = tail

        async def stream(self):
            yield DATA[:2]
            yield DATA[2:] + other[:2]
            yield self.tail

    async def consume(tail):
        return b"".join([part async for part in input_stream(Request(tail), plan)])

    tail = other[2:]
    assert asyncio.run(consume(tail)).split(b"\n", 1)[1] == DATA + other
    for tail in (other[2:-1], other[2:-1] + b"x", other[2:] + b"x"):
        with pytest.raises(HTTPException):
            asyncio.run(consume(tail))


def test_panel_contract_binds_roles_and_coverage():
    from solvio.library_contract import Panel

    spec = dict(format="csv", size=20, sha256="a" * 64)
    base = dict(
        **spec,
        other=spec,
        additional=[spec, spec],
        key="participant_id",
        visit="day",
        unit="visit",
        method="investigation",
        field="score",
        predictors=["albumin", "age"],
        family="repeated",
        participant="participant_id",
    )
    plan = Plan(**base)
    assert plan.total == 80
    for change in (
        dict(visit=None),
        dict(participant="other_id"),
        dict(unit="baseline"),
        dict(unit=None, visit=None, key="other_id"),
        dict(additional=[spec] * 3),
    ):
        with pytest.raises(ValueError):
            Plan(**(base | change))
    panel = Panel(
        key="participant_id",
        visit="day",
        rows=[120, 288, 300, 108],
        people=[120, 103, 100, 108],
        many=[1, 2],
        common=98,
        matched=198,
        participants=91,
        baseline=88,
    )
    panel.check(plan)
    for change in (
        dict(many=[1]),
        dict(people=[120, 103, 100]),
        dict(matched=285),
        dict(baseline=92),
        dict(participants=99),
    ):
        with pytest.raises(ValueError):
            panel.model_copy(update=change).check(plan)

    from solvio.library_contract import LabTiming

    window = dict(exposure="albumin", days=7)
    timed = Plan(**base, window=window)
    timing = LabTiming(lab=1, anchor=2, days=7, prior=50, distinct=170, oldest=6)
    panel.model_copy(update=dict(timing=timing)).check(timed)
    for update in (dict(days=0), dict(days=366), dict(exposure="age")):
        with pytest.raises(ValueError):
            Plan(**base, window=window | update)
    for update in (dict(lab=2), dict(days=5), dict(distinct=110), dict(oldest=8), dict(prior=199)):
        with pytest.raises(ValueError):
            panel.model_copy(update=dict(timing=timing.model_copy(update=update))).check(timed)
    with pytest.raises(ValueError):
        panel.check(timed)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("pipeline", [False, True])
def test_lab_storage_investigation_rechecks_grants(
    settings, client, tmp_path, monkeypatch, pipeline
):
    from solvio.models import Lab, Membership, Project, ProjectRestriction

    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    monkeypatch.setattr(anndata_pilot, "listening", lambda endpoint: True)
    owner = User.objects.create_user("labowner")
    editor = User.objects.create_user("editor")
    lab = Lab.objects.create(owner=owner, name="Test")
    project = Project.objects.create(owner=owner, lab=lab, title="Research")
    membership = Membership.objects.create(user=editor, lab=lab, role="editor")
    client.force_login(editor)
    headers = {"HTTP_X_SOLVIO_LAB": str(lab.pk)}
    item = client.post(
        "/api/files",
        {"file": SimpleUploadedFile("values.csv", DATA), "project": str(project.pk)},
        **headers,
    ).json()["files"][0]
    version = item["versions"][0]
    source = {"name": item["name"], **{k: version[k] for k in ("id", "number", "sha256")}}

    def send(**changes):
        if pipeline and not changes:
            changes = {
                "field": "value",
                "predictors": ["age"],
                "method": "pipeline",
                "discover": False,
            }
        return client.post(
            "/api/files/versions/" + version["id"] + "/summary",
            {"source": source, "field": None, "discover": True, **changes},
            content_type="application/json",
            **headers,
        ).status_code

    settings.COMPUTE_LABS = {str(lab.pk)}
    settings.LIBRARY_COMPUTE_LABS = set()
    assert send() == 404
    settings.LIBRARY_COMPUTE_LABS = {str(lab.pk)}
    settings.COMPUTE_LABS = set()
    assert send() == 404
    settings.COMPUTE_LABS = {str(lab.pk)}
    assert send(discover=False, field="value") == 400
    membership.role = "reader"
    membership.save()
    assert send() == 404
    membership.role = "editor"
    membership.save()
    restriction = ProjectRestriction.objects.create(project_id=project.pk, lab=lab)
    assert send() == 404
    restriction.delete()
    copies = []
    original = library_storage.verified_copy

    def revoke(version):
        handle = original(version)
        copies.append(handle)
        Membership.objects.filter(pk=membership.pk).delete()
        return handle

    monkeypatch.setattr(library_storage, "verified_copy", revoke)
    assert send() == 404
    assert len(copies) == 1 and copies[0].closed


def test_pipeline_verifies_provenance_decisions_and_curve():
    plan = Plan(
        format="csv",
        field="response",
        predictors=["age"],
        method="pipeline",
        size=1900,
        sha256="a" * 64,
    )
    program = hashlib.sha256(
        b"\0".join(
            (BUNDLE / name).read_bytes()
            for name in ("library.py", "stored.py", "storage_pipeline.py", "trajectory_check.R")
        )
    ).hexdigest()
    p = dict(
        source=plan.sha256,
        program=program,
        pairs="b" * 64,
        outcome="response",
        predictor="age",
        used=100,
        missing=2,
        minimum=0,
        maximum=10,
        center=5,
        scale=2,
        signal=0.25,
        fits=[
            dict(degree=1, coefficients=[2, 1], rmse=1, diagnostics="c" * 64, r="4.4.1"),
            dict(degree=2, coefficients=[2, 1, 0.2], rmse=0.98, diagnostics="d" * 64, r="4.4.1"),
        ],
        selected=1,
        lower_x=3,
        upper_x=7,
        change=2,
        se=0.15,
        points=[[0, 50, 3, 1], [1, 50, 7, 3]],
    )
    fields = [dict(name=name, shape=[102], kind="numeric") for name in ["response", "age"]]

    def check(**overrides):
        Result.model_validate(
            dict(plan=plan.model_dump(), fields=fields, stats=None, pipeline=dict(p, **overrides))
        ).verify(plan)

    check()
    for bad in [
        dict(source="0" * 64),
        dict(program="0" * 64),
        dict(predictor="other"),
        dict(selected=2),
        dict(signal=0.04),
        dict(change=-2),
        dict(missing=1),
        dict(points=[[0, 1, 3, 1], [1, 99, 7, 3]]),
        dict(points=[[0, 100, 4, 3]]),
    ]:
        with pytest.raises(ValueError):
            check(**bad)
    for bad in [
        dict(format="xlsx"),
        dict(predictors=["age", "second"]),
        dict(field="age"),
        dict(family="logistic"),
        dict(other=plan.model_dump(), key="ID"),
    ]:
        with pytest.raises(ValueError):
            Plan.model_validate(dict(plan.model_dump(), **bad))


def test_linked_reader_accepts_only_bounded_column_mappings():
    source = dict(format="csv", sha256="a" * 64, size=100)
    binding = dict(source=1, column="h", field="day", unit="hours", target="days")
    plan = dict(**source, other=source, field=None, discover=True, bindings=[binding])
    assert Plan.model_validate(plan).bindings[0].column == "h"
    for invalid in [
        dict(bindings=[binding, binding]),
        dict(bindings=[dict(binding, source=2)]),
        dict(bindings=[dict(binding, unitColumn="h")]),
        dict(bindings=[dict(binding, field="participant_id")]),
        dict(bindings=[dict(binding, scale=123)]),
        dict(bindings=[dict(binding, unit="")]),
        dict(other=None),
        dict(other={**source, "format": "xlsx"}),
    ]:
        with pytest.raises(ValueError):
            Plan.model_validate({**plan, **invalid})


def test_visit_quality_checks_window_population_and_flag_arithmetic():
    from types import SimpleNamespace

    from solvio.library_contract import LabTiming, Panel, VisitQuality

    spec = dict(format="csv", size=20, sha256="a" * 64)
    plan = Plan(
        **spec,
        other=spec,
        key="participant_id",
        participant="participant_id",
        visit="day",
        unit="visit",
        field="score",
        predictors=["marker", "day"],
        method="investigation",
        family="repeated",
        window=dict(exposure="marker", days=7),
    )
    panel = Panel(
        key="participant_id",
        visit="day",
        rows=[70, 75],
        people=[30, 30],
        many=[0, 1],
        common=30,
        matched=65,
        participants=30,
        baseline=24,
        timing=LabTiming(lab=0, anchor=1, days=7, prior=18, oldest=6, distinct=60),
    )
    fit = SimpleNamespace(
        used=60,
        missing=5,
        investigation=SimpleNamespace(missing=[3, 2, 0], longitudinal=SimpleNamespace(sameDay=44)),
    )
    short = dict(days=3, matched=50, used=48, participants=26)
    wide = dict(days=14, matched=70, used=63, participants=30)
    lab = dict(noPrior=3, stale=7, missing=2, windows=[short, wide])
    base = dict(
        fields=[
            dict(field="score", extreme=1, negative=0),
            dict(field="marker", extreme=2, negative=0),
        ],
        flagged=2,
        screened=dict(used=58, participants=28),
        lab=lab,
    )
    VisitQuality(**base).verify(plan, panel, fit)
    for change in [
        dict(flagged=1),
        dict(screened=dict(used=57, participants=30)),
        dict(lab=lab | dict(missing=1)),
        dict(lab=lab | dict(stale=8)),
        dict(lab=lab | dict(windows=[wide, short])),
        dict(lab=lab | dict(windows=[short, wide | dict(used=59)])),
        dict(lab=lab | dict(windows=[short | dict(matched=43), wide])),
        dict(lab=lab | dict(windows=[short, wide | dict(matched=73)])),
    ]:
        with pytest.raises(ValueError):
            VisitQuality(**(base | change)).verify(plan, panel, fit)
