import hashlib
import json

import httpx
import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile

from solvio import anndata_pilot, library_storage
from solvio.analysis_packages import BUNDLE
from solvio.inspect_anndata import InspectionRunner, inspection_service
from solvio.library_contract import Plan, Result
from solvio.library_runner import LibraryRunner

DATA = b"value\n1\n1\n"
ENV = {
    "lock": hashlib.sha256((BUNDLE / "uv.lock").read_bytes()).hexdigest(),
    "script": hashlib.sha256((BUNDLE / "library.py").read_bytes()).hexdigest(),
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
