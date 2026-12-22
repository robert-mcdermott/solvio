import hashlib
import json
import socket
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from solvio import anndata_pilot as pilot
from solvio import inspect_anndata as inspector
from solvio.models import ArtifactRevision, Lab, Project
from solvio.pilot_http import listening

URL = "/api/analysis/anndata"
TYPE = "application/octet-stream"
DATA = b"synthetic"


@pytest.fixture
def web(settings, monkeypatch):
    settings.ANNDATA_PILOT = True
    settings.GUESTS = True
    cache.delete("attempts:anndata-pilot:127.0.0.1")
    monkeypatch.setattr(pilot, "listening", lambda endpoint: True)
    return Client(HTTP_HOST="localhost")


@pytest.fixture
def report():
    return {
        "schema": "solvio.anndata.inventory.v1",
        "image": "a" * 64,
        "environment": {
            "script": "b" * 64,
            "lock": "c" * 64,
            "python": "3.12.1",
            "numpy": "2.3.2",
            "h5py": "3.16.0",
        },
        "inventory": {
            "sha256": hashlib.sha256(DATA).hexdigest(),
            "observations": 5,
            "variables": 3,
            "X": {"storage": "csr", "units": None},
            "layers": {},
            "fields": {"sample": {"missing": 1, "distinct": 2, "units": None}},
        },
        "candidates": {"donor": [], "condition": [], "visit": [], "sample": ["sample"]},
    }


def test_stale_socket(tmp_path, monkeypatch):
    # Keep the Unix address short even under a long macOS temporary path.
    monkeypatch.chdir(tmp_path)
    path = Path("runner.sock")
    assert not listening(path)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(path))
        server.listen()
        assert listening(path)
    assert path.is_socket() and not listening(path)


def test_gate(web, settings, monkeypatch):
    def post(**headers):
        return web.post(URL, DATA, content_type=TYPE, **headers).status_code

    assert web.get(URL).status_code == 405
    assert post(HTTP_X_SOLVIO_LAB="any") == 404
    assert post(REMOTE_ADDR="192.0.2.1") == 404
    assert post(HTTP_HOST="testserver") == 404
    assert (
        Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        .post(URL, DATA, content_type=TYPE)
        .status_code
        == 403
    )
    assert post(HTTP_CONTENT_ENCODING="gzip") == 415
    assert web.post(URL, DATA, content_type="application/json").status_code == 415
    monkeypatch.setattr(pilot, "MAX_BYTES", 4)
    assert post() == 413
    for flag, value in (("GUESTS", False), ("PRODUCTION", True), ("ANNDATA_PILOT", False)):
        previous = getattr(settings, flag)
        setattr(settings, flag, value)
        assert post() == 404
        setattr(settings, flag, previous)
    monkeypatch.setattr(pilot, "listening", lambda endpoint: False)
    assert post() == 404


def test_private_bridge(web, report, monkeypatch):
    runner = inspector.InspectionRunner(None, "a" * 64)
    runner.inspect = AsyncMock(return_value=report)

    def transport(*, uds):
        assert uds == str(pilot.SOCKET)
        return httpx.ASGITransport(app=inspector.inspection_service(runner))

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", transport)
    response = web.post(URL, DATA, content_type=TYPE)
    assert response.json() == report and response["Cache-Control"] == "no-store"
    runner.inspect.assert_awaited_once_with(DATA)
    runner.inspect.side_effect = inspector.InspectionError(inspector.ERRORS["invalid"])
    assert web.post(URL, DATA, content_type=TYPE).status_code == 422
    runner.inspect.side_effect = RuntimeError("sensitive")
    failed = web.post(URL, DATA, content_type=TYPE)
    assert failed.status_code == 502 and b"sensitive" not in failed.content


@pytest.mark.parametrize("case", ["extra", "hash", "candidates", "counts", "oversized"])
def test_reject_unverified_inventory(web, report, monkeypatch, case):
    if case == "extra":
        report["identifiers"] = ["private"]
    elif case == "hash":
        report["inventory"]["sha256"] = "d" * 64
    elif case == "candidates":
        report["candidates"]["donor"] = ["sample"]
    elif case == "counts":
        report["inventory"]["fields"]["sample"]["missing"] = 5
    else:
        report["identifiers"] = "private" * 30000
    monkeypatch.setattr(
        httpx,
        "AsyncHTTPTransport",
        lambda **kwargs: httpx.MockTransport(lambda req: httpx.Response(200, json=report)),
    )
    response = web.post(URL, DATA, content_type=TYPE)
    assert response.status_code == 502 and b"private" not in response.content


async def test_no_queue_or_oversized_stream(monkeypatch):
    runner = inspector.InspectionRunner(None, "a" * 64)
    runner.inspect = AsyncMock()
    transport = httpx.ASGITransport(app=inspector.inspection_service(runner))
    async with httpx.AsyncClient(transport=transport, base_url="http://runner/") as client:
        async with runner.guard:
            assert (await client.post("/", content=DATA)).status_code == 429
        assert (
            await client.post("/", content=DATA, headers={"Content-Length": "1"})
        ).status_code == 413
        monkeypatch.setattr(inspector, "MAX_BYTES", 4)
        assert (await client.post("/", content=DATA)).status_code == 413
    runner.inspect.assert_not_awaited()


@pytest.fixture
def coverage():
    plan = {
        "operation": "anndata.coverage.v1",
        "image": "a" * 64,
        "sha256": hashlib.sha256(DATA).hexdigest(),
        "mapping": {"donor": "person", "sample": "", "condition": "", "visit": "week"},
    }

    def counts(n):
        return {"observations": n, "donor": {"distinct": 1, "missing": 0}, "sample": None}

    return {
        "plan": plan,
        "counts": counts(2),
        "groups": [
            {
                "condition": None,
                "counts": counts(2),
                "at_all_visits": 1,
                "visits": [{"visit": v, "counts": counts(1)} for v in ("0", "8")],
            }
        ],
        "shared_donors": 0,
        "conflicting_samples": 0,
    }


def submission(plan):
    return json.dumps(plan).encode() + b"\n" + DATA


def test_verified_coverage_and_stale_image(web, coverage, report, monkeypatch):
    runner = inspector.InspectionRunner(None, "a" * 64)
    runner.prepare = AsyncMock(return_value=report["environment"])
    runner.container = AsyncMock(return_value=json.dumps(coverage).encode())
    monkeypatch.setattr(
        httpx,
        "AsyncHTTPTransport",
        lambda **kwargs: httpx.ASGITransport(app=inspector.inspection_service(runner)),
    )
    url = URL + "/coverage"
    body = submission(coverage["plan"])
    assert web.post(url, body, content_type=TYPE, HTTP_X_SOLVIO_LAB="x").status_code == 404
    assert web.post(url, body, content_type=TYPE, REMOTE_ADDR="192.0.2.1").status_code == 404
    result = web.post(url, body, content_type=TYPE)
    assert result.json() == coverage and result["Cache-Control"] == "no-store"
    header, binary = runner.container.await_args.args[0].split(b"\n", 1)
    assert json.loads(header) == coverage["plan"] and binary == DATA
    runner.image = "f" * 64
    assert web.post(url, body, content_type=TYPE).status_code == 409
    assert runner.container.await_count == 1


@pytest.mark.parametrize("problem", ["file", "unknown", "donor", "group", "duplicate", "header"])
def test_coverage_input_rejected_before_runner(web, coverage, monkeypatch, problem):
    plan = coverage["plan"]
    if problem == "unknown":
        plan["code"] = "ignored"
    if problem == "donor":
        plan["mapping"]["donor"] = ""
    if problem == "group":
        plan["mapping"]["visit"] = ""
    if problem == "duplicate":
        plan["mapping"]["sample"] = "person"
    body = submission(plan)
    if problem == "file":
        body += b"changed"
    if problem == "header":
        body = b" " * 4097 + body
    monkeypatch.setattr(
        httpx, "AsyncHTTPTransport", lambda **kwargs: pytest.fail("sent invalid job")
    )
    assert web.post(URL + "/coverage", body, content_type=TYPE).status_code == 400


@pytest.mark.parametrize(
    "problem", ["image", "map", "missing", "count", "sample", "common", "label", "pii"]
)
def test_unverified_coverage_blocked(web, coverage, monkeypatch, problem):
    body = submission(coverage["plan"])
    group = coverage["groups"][0]
    if problem == "image":
        coverage["plan"]["image"] = "f" * 64
    elif problem == "map":
        coverage["plan"]["mapping"]["donor"] = "other"
    elif problem == "count":
        group["counts"]["observations"] = 1
    elif problem == "missing":
        group["visits"][0]["counts"]["donor"]["missing"] = 2
    elif problem == "sample":
        group["counts"]["sample"] = {"missing": 1, "distinct": 1}
    elif problem == "common":
        group["at_all_visits"] = 0
    elif problem == "label":
        group["visits"][0]["visit"] = "8"
    elif problem == "pii":
        group["donors"] = ["secret"]
    monkeypatch.setattr(
        httpx,
        "AsyncHTTPTransport",
        lambda **kwargs: httpx.MockTransport(lambda req: httpx.Response(200, json=coverage)),
    )
    res = web.post(URL + "/coverage", body, content_type=TYPE)
    assert res.status_code == 502 and b"secret" not in res.content


@pytest.fixture
def reviewed(db, web, report, coverage, monkeypatch):
    owner = User.objects.create_user("reviewer")
    project = Project.objects.create(owner=owner, title="Pilot")
    web.force_login(owner)
    report["inventory"].update(
        observations=2,
        fields={
            "person": {"missing": 0, "distinct": 1, "units": None},
            "week": {"missing": 0, "distinct": 2, "units": "week"},
        },
    )
    report["candidates"].update(sample=[], visit=["week"])

    def reply(request):
        return httpx.Response(200, json=coverage if request.url.path == "/coverage" else report)

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", lambda **kwargs: httpx.MockTransport(reply))
    first = web.post(URL, DATA, content_type=TYPE)
    second = web.post(URL + "/coverage", submission(coverage["plan"]), content_type=TYPE)
    return f"/api/projects/{project.pk}/artifacts", {
        "title": "Visit review",
        "inspectionReceipt": first["X-Solvio-Inspection"],
        "coverageReceipt": second["X-Solvio-Inspection"],
        "snapshot": {
            "report": first.json(),
            "coverage": second.json(),
            "metric": "Donors",
            "proposal": {
                "intent": {
                    "groupBy": "visit",
                    "steps": ["missingness", "coverage", "complete_visits", "donor_plot"],
                },
                "source": "Browser rules",
                "edited": False,
            },
        },
    }


@pytest.mark.parametrize("annotations", [True, False])
def test_project_snapshots_have_no_input_or_receipts(reviewed, web, settings, annotations):
    path, payload = reviewed
    if annotations:
        payload.pop("coverageReceipt")
        snap = payload["snapshot"]
        snap.update(coverage=None, metric=None)
        snap["proposal"]["intent"] = {"groupBy": "none", "steps": ["missingness"]}
    response = web.post(path, payload, content_type="application/json")
    assert response.status_code == 201
    saved = response.json()
    assert saved["operation"] == ("ad-annotations" if annotations else "ad-coverage")
    assert saved["rows"] == 2
    item = ArtifactRevision.objects.get()
    assert item.table is None and json.loads(item.report) == payload["snapshot"]
    assert web.get(path).json()["items"] == [saved]
    url = path + "/" + saved["id"]
    assert (
        web.post(
            path, {"parent": saved["id"], "report": SimpleUploadedFile("file.json", b"{}")}
        ).status_code
        == 404
    )
    settings.ANNDATA_PILOT = False
    assert web.post(path, payload, content_type="application/json").status_code == 404
    assert web.get(url).json() == payload["snapshot"]
    assert web.get(url)["Cache-Control"] == "no-store"
    ArtifactRevision.objects.update(report="{}")
    assert web.get(url).status_code == 409
    assert web.delete(url).status_code == 200
    assert web.get(url).status_code == 404


@pytest.mark.parametrize(
    "case", ["counts", "plan", "approval", "file", "receipt", "prompt", "metric", "empty", "expiry"]
)
def test_project_rejects_invalid_saves(reviewed, web, case, monkeypatch):
    path, payload = reviewed
    snap = payload["snapshot"]
    if case == "counts":
        snap["coverage"]["groups"][0]["at_all_visits"] = 0
    elif case == "plan":
        snap["proposal"]["intent"]["groupBy"] = "both"
    elif case == "approval":
        snap["proposal"]["approved"] = True
    elif case == "file":
        snap["report"]["inventory"]["sha256"] = "0" * 64
    elif case == "receipt":
        payload["coverageReceipt"] = payload["inspectionReceipt"]
    elif case == "prompt":
        snap["proposal"]["source"] = "private question"
    elif case == "metric":
        snap["metric"] = None
    elif case == "empty":
        payload["title"] = " "
    elif case == "expiry":
        import time

        now = time.time()
        monkeypatch.setattr(time, "time", lambda: now + 86402)
    assert web.post(path, payload, content_type="application/json").status_code == 400
    assert not ArtifactRevision.objects.exists()


def test_project_snapshots_are_private_and_account_bound(reviewed, web):
    path, payload = reviewed

    def save(url, **headers):
        return web.post(url, payload, content_type="application/json", **headers)

    assert save(path, REMOTE_ADDR="192.0.2.1").status_code == 404
    owner = User.objects.get(username="reviewer")
    lab = Lab.objects.create(owner=owner, name="Lab")
    shared = Project.objects.create(owner=owner, lab=lab, title="Shared")
    assert (
        save(f"/api/projects/{shared.pk}/artifacts", HTTP_X_SOLVIO_LAB=str(lab.pk)).status_code
        == 404
    )
    key = save(path).json()["id"]
    for name in ("guest-test", "other"):
        user = User.objects.create_user(name)
        web.force_login(user)
        other = Project.objects.create(owner=user, title="Other")
        assert save(f"/api/projects/{other.pk}/artifacts").status_code == (
            404 if name == "guest-test" else 400
        )
        assert web.get(path + "/" + key).status_code == 404
        assert web.delete(path + "/" + key).status_code == 404
    assert ArtifactRevision.objects.count() == 1


@pytest.mark.parametrize(
    "case", ["valid", "metric", "step", "counts", "missing", "single", "quartiles", "sd", "leak"]
)
def test_donor_summary_contract(web, coverage, monkeypatch, case):
    plan = coverage["plan"]
    plan.update(operation="anndata.donor_summary.v1")
    plan["mapping"]["measurement"] = "signal"
    group = coverage["groups"][0]
    for counts in [coverage["counts"], group["counts"]]:
        counts.update(observations=4, donor={"distinct": 2, "missing": 0})
    group["at_all_visits"] = 2
    for visit in group["visits"]:
        visit["counts"].update(observations=2, donor={"distinct": 2, "missing": 0})
        visit["summary"] = dict(
            donors=2,
            used=2,
            missing=0,
            statistics=dict(mean=2.0, sd=1.414, median=2.0, q1=1.5, q3=2.5),
        )
    summary = group["visits"][0]["summary"]
    if case == "metric":
        plan["mapping"]["measurement"] = "person"
    elif case == "step":
        plan["operation"] = "anndata.coverage.v1"
    elif case == "counts":
        summary["donors"] = 3
    elif case == "missing":
        summary["missing"] = 1
    elif case == "single":
        summary.update(donors=1, used=1, missing=1)
    elif case == "quartiles":
        summary["statistics"]["q1"] = 2.1
    elif case == "sd":
        summary["statistics"]["sd"] = -1
    elif case == "leak":
        summary["identifiers"] = ["private-A"]
    monkeypatch.setattr(
        httpx,
        "AsyncHTTPTransport",
        lambda **kwargs: httpx.MockTransport(lambda req: httpx.Response(200, json=coverage)),
    )
    response = web.post(URL + "/coverage", submission(plan), content_type=TYPE)
    assert b"private-A" not in response.content
    if case == "valid":
        assert response.status_code == 200 and response.json() == coverage
    elif case in ("metric", "step"):
        assert response.status_code == 400
    else:
        assert response.status_code == 502


@pytest.mark.parametrize(
    "case",
    ["valid", "swap", "same", "unknown", "extra", "missing", "overlap", "count", "disclosure"],
)
def test_paired_change_requires_exact_endpoints_and_verified_overlap(
    web, coverage, monkeypatch, case
):
    plan = coverage["plan"]
    plan.update(operation="anndata.paired_change.v1", pair={"baseline": "0", "followup": "8"})
    plan["mapping"]["measurement"] = "signal"
    group = coverage["groups"][0]
    group["change"] = dict(donors=1, both_visits=1, statistics=None)
    for v in group["visits"]:
        v["summary"] = dict(donors=1, used=1, missing=0, statistics=None)
    if case == "same":
        plan["pair"]["baseline"] = "8"
    if case == "extra":
        plan["pair"]["code"] = "unsupported"
    if case == "unknown":
        plan["pair"]["followup"] = "4"
    body = submission(plan)
    if case == "swap":
        plan["pair"] = {"baseline": "8", "followup": "0"}
    if case == "missing":
        del group["change"]
    if case == "overlap":
        group["change"]["both_visits"] = 0
    if case == "count":
        group["change"]["donors"] = 0
    if case == "disclosure":
        group["change"]["statistics"] = dict(mean=2, sd=0, median=2, q1=2, q3=2)
    monkeypatch.setattr(
        httpx,
        "AsyncHTTPTransport",
        lambda **kwargs: httpx.MockTransport(lambda req: httpx.Response(200, json=coverage)),
    )
    response = web.post(URL + "/coverage", body, content_type=TYPE)
    if case == "valid":
        assert response.status_code == 200 and response.json() == coverage
    elif case in ("same", "extra"):
        assert response.status_code == 400
    else:
        assert response.status_code == 502


@pytest.fixture
def saved_checkpoint(reviewed, web, coverage, report):
    path, payload = reviewed
    report["inventory"]["fields"]["signal"] = dict(missing=0, distinct=2, units="AU", numeric=True)
    plan = coverage["plan"]
    plan.update(operation="anndata.donor_summary.v1")
    plan["mapping"]["measurement"] = "signal"
    for visit in coverage["groups"][0]["visits"]:
        visit["summary"] = dict(donors=1, used=1, missing=0, statistics=None)
    inventory = web.post(URL, DATA, content_type=TYPE)
    summary = web.post(URL + "/coverage", submission(plan), content_type=TYPE)
    payload["snapshot"].update(
        report=inventory.json(), coverage=summary.json(), metric="Donor medians"
    )
    payload["snapshot"]["proposal"]["intent"]["steps"] = [
        "missingness",
        "coverage",
        "donor_summary",
        "summary_plot",
    ]
    payload.update(
        inspectionReceipt=inventory[pilot.history.RECEIPT],
        coverageReceipt=summary[pilot.history.RECEIPT],
    )
    saved = web.post(path, payload, content_type="application/json")
    assert saved.status_code == 201
    plan.update(operation="anndata.paired_change.v1", pair={"baseline": "0", "followup": "8"})
    coverage["groups"][0]["change"] = dict(donors=1, both_visits=1, statistics=None)
    return path + "/" + saved.json()["id"] + "/paired-change", plan


def test_resume_saved_summary_and_save_new_result(
    saved_checkpoint, reviewed, web, coverage, monkeypatch
):
    url, plan = saved_checkpoint
    path, payload = reviewed
    calls = []

    def reply(request):
        calls.append(request.url.path)
        return httpx.Response(200, json=coverage)

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", lambda **kw: httpx.MockTransport(reply))
    result = web.post(url, submission(plan), content_type=TYPE)
    assert result.status_code == 200 and calls == ["/coverage"]
    assert result["Cache-Control"] == "no-store"
    assert result.json() == coverage
    payload.update(
        inspectionReceipt=result["X-Solvio-Inventory"],
        coverageReceipt=result[pilot.history.RECEIPT],
    )
    payload["snapshot"].update(coverage=result.json(), metric="Paired change")
    steps = payload["snapshot"]["proposal"]["intent"]["steps"]
    steps[-1:] = ["paired_change", "change_plot"]
    assert web.post(path, payload, content_type="application/json").status_code == 201
    assert ArtifactRevision.objects.filter(table__isnull=True).count() == 2
    assert "pair" not in web.get(url.removesuffix("/paired-change")).json()["coverage"]["plan"]


@pytest.mark.parametrize(
    "case",
    [
        "other",
        "guest",
        "lab",
        "removed",
        "broken",
        "file",
        "mapping",
        "image",
        "unknown",
        "summary",
    ],
)
def test_checkpoint_rechecks_access_and_plan_before_dispatch(
    saved_checkpoint, web, monkeypatch, case
):
    url, plan = saved_checkpoint
    headers = {}
    data = DATA
    if case == "other":
        web.force_login(User.objects.create_user("someone-else"))
    if case == "guest":
        web.logout()
    if case == "lab":
        headers["HTTP_X_SOLVIO_LAB"] = "lab"
    if case == "removed":
        ArtifactRevision.objects.all().delete()
    if case == "broken":
        ArtifactRevision.objects.update(report="{}")
    if case == "mapping":
        plan["mapping"]["donor"] = "other"
    if case == "image":
        plan["image"] = "f" * 64
    if case == "file":
        data = b"changed"
        plan["sha256"] = hashlib.sha256(data).hexdigest()
    if case == "unknown":
        plan["pair"]["followup"] = "2"
    if case == "summary":
        plan["operation"] = "anndata.donor_summary.v1"
        del plan["pair"]
    monkeypatch.setattr(
        httpx, "AsyncHTTPTransport", lambda **kw: pytest.fail("unexpected dispatch")
    )
    res = web.post(url, json.dumps(plan).encode() + b"\n" + data, content_type=TYPE, **headers)
    assert res.status_code == (404 if case in {"other", "guest", "lab", "removed"} else 409)
    assert "X-Solvio-Inventory" not in res


def test_checkpoint_blocks_inconsistent_aggregates(saved_checkpoint, web, coverage):
    url, plan = saved_checkpoint
    coverage["groups"][0]["visits"][0]["summary"].update(donors=0, used=0, missing=1)
    coverage["groups"][0]["change"]["donors"] = 0
    res = web.post(url, submission(plan), content_type=TYPE)
    assert res.status_code == 409 and "Visit results differ" in res.json()["error"]
    assert "X-Solvio-Inventory" not in res and pilot.history.RECEIPT not in res


def test_checkpoint_removed_during_run_withholds_result(
    saved_checkpoint, web, coverage, monkeypatch
):
    from asgiref.sync import sync_to_async

    async def reply(request):
        await sync_to_async(ArtifactRevision.objects.all().delete)()
        return httpx.Response(200, json=coverage)

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", lambda **kw: httpx.MockTransport(reply))
    url, plan = saved_checkpoint
    response = web.post(url, submission(plan), content_type=TYPE)
    assert response.status_code == 404
    assert "X-Solvio-Inventory" not in response and pilot.history.RECEIPT not in response
    assert b"both_visits" not in response.content


@pytest.mark.django_db(transaction=True)
def test_library_inspection_rechecks_pinned_input(web, report, settings, monkeypatch, tmp_path):
    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    web.force_login(User.objects.create_user("reader"))
    item = web.post("/api/files", {"file": SimpleUploadedFile("cells.h5ad", DATA)}).json()["files"][
        0
    ]
    version = item["versions"][0]
    pin = {"name": item["name"], **{k: version[k] for k in ("id", "number", "sha256")}}
    url = "/api/files/versions/" + pin["id"] + "/anndata"
    runner = inspector.InspectionRunner(None, "a" * 64)
    runner.inspect = AsyncMock(return_value=report)
    monkeypatch.setattr(
        httpx,
        "AsyncHTTPTransport",
        lambda **kwargs: httpx.ASGITransport(app=inspector.inspection_service(runner)),
    )

    def inspect(**changes):
        return web.post(url, pin | changes, content_type="application/json")

    assert inspect(number=2).status_code == 404
    assert inspect(sha256="0" * 64).status_code == 404
    assert inspect(name="different.h5ad").status_code == 404
    runner.inspect.assert_not_awaited()
    assert inspect().json() == report
    web.delete("/api/files/" + item["id"], {"previous": pin["id"]}, content_type="application/json")
    assert inspect().status_code == 404
    runner.inspect.assert_awaited_once_with(DATA)
