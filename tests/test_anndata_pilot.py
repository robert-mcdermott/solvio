import hashlib
import socket
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from django.core.cache import cache
from django.test import Client

from solvio import anndata_pilot as pilot
from solvio import inspect_anndata as inspector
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
