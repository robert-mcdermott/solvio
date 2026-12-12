import asyncio
import json

import pytest
from django.test import Client
from fastapi import HTTPException

from solvio import podman_runner, visit_pilot
from solvio.visit_contract import Job, Result, digest

URL = "/api/analysis/visits/jobs"
ROWS = "[[1,1,3],[1,3,5],[2,2,7],[3,11,9]]"
DATA = {"profile": "a" * 64, "sha256": digest(ROWS), "data": ROWS}
RESULT = {
    "means": [[1, 2, 2, 4], [2, 1, 2, 7], [3, 1, 11, 9]],
    "pooled": [0.8186082835595733, 0.8],
    "participants": [0.8029550685469663, 0.8660254037844387],
}


@pytest.fixture
def pilot(settings, tmp_path, monkeypatch):
    settings.VISIT_PILOT = True
    monkeypatch.setattr(
        visit_pilot, "SOCKET", type("Endpoint", (), {"is_socket": lambda self: True})()
    )
    return Client(HTTP_HOST="localhost")


def test_local_personal_preview_only(pilot, settings):
    assert pilot.get(URL, REMOTE_ADDR="192.0.2.1").status_code == 404
    assert pilot.get(URL, HTTP_X_SOLVIO_LAB="any").status_code == 404
    assert pilot.get(URL, HTTP_HOST="testserver").status_code == 404
    assert (
        Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        .post(URL, DATA, content_type="application/json")
        .status_code
        == 403
    )
    settings.VISIT_PILOT = False
    assert pilot.get(URL).status_code == 404
    settings.VISIT_PILOT = True
    settings.PRODUCTION = True
    assert pilot.get(URL).status_code == 404


@pytest.mark.django_db(transaction=True)
def test_reject_unreviewed_content_before_connecting(pilot):
    for change in [
        {"code": "print(1)"},
        {"sha256": "0" * 64},
        {"image": "custom"},
        {"data": ""},
        {"filename": "sample.csv"},
    ]:
        assert pilot.post(URL, DATA | change, content_type="application/json").status_code == 400


@pytest.mark.parametrize(
    "data",
    [
        "[[1,1,1],[2,2,2],[3,3,3]]",
        "[[1,1,1],[1,2,2],[3,3,3]]",
        "[[1,1,1],[1,2,2],[1,3,3]]",
        "[[1,1,1],[1,2,2],[2,3,NaN]]",
        '[[1,1,1],[1,2,2],["ID",3,3]]',
        "[[1,1,1],[1,2,2],[2,3,true]]",
        json.dumps([[1, 1, 1]] * 2000 + [[2, 2, 2]]),
    ],
)
def test_reject_bad_projection(data):
    with pytest.raises(ValueError):
        Job(**(DATA | {"data": data, "sha256": digest(data)})).rows()


def test_check_counts_values_and_output_format():
    rows = Job(**DATA).rows()
    Result.model_validate_json(json.dumps(RESULT)).verify(rows)
    for change in [
        {"means": [[1, 1, 2, 4], *RESULT["means"][1:]]},
        {"means": [[1, 2, 2, 4.1], *RESULT["means"][1:]]},
        {"pooled": [0, 1.2]},
        {"pooled": [0, float("nan")]},
        {"html": "<script>"},
    ]:
        with pytest.raises(ValueError):
            Result.model_validate_json(json.dumps(RESULT | change)).verify(rows)


async def test_runner_no_shell_no_mounts_or_credentials(monkeypatch):
    seen = []

    async def command(args, data=b"", **kwargs):
        seen.append(args)
        if "info" in args:
            return b'{"rootless":true,"seccompEnabled":true} v2'
        assert json.loads(data) == {"script": "b" * 64, "rows": json.loads(ROWS)}
        return json.dumps(RESULT).encode()

    monkeypatch.setattr(podman_runner, "command", command)
    runner = podman_runner.Runner("testing", "c" * 64)
    runner.profile = {"profile": "a" * 64}
    runner.script = "b" * 64
    with pytest.raises(HTTPException, match="409"):
        await runner.execute(Job(**(DATA | {"profile": "f" * 64})))
    async with runner.guard:
        with pytest.raises(HTTPException, match="429"):
            await runner.execute(Job(**DATA))
    assert not seen
    await runner.execute(Job(**DATA))
    args = seen[-1]
    assert args[-1] == "c" * 64
    assert {
        "--network=none",
        "--cap-drop=ALL",
        "--read-only",
        "--pull=never",
        "--timeout=20",
        "--rm",
        "--security-opt=no-new-privileges",
    } <= set(args)
    assert all(not arg.startswith(("--volume", "--mount", "--env", "--privileged")) for arg in args)


async def test_fail_closed_and_clean_up(monkeypatch):
    calls = []

    async def command(args, *a, **kw):
        calls.append(args)
        if "info" in args:
            return b'{"rootless":false,"seccompEnabled":true} v2'
        if "run" in args:
            raise TimeoutError

    monkeypatch.setattr(podman_runner, "command", command)
    runner = podman_runner.Runner(None, "c" * 64)
    with pytest.raises(RuntimeError):
        await runner.container()
    assert len(calls) == 1

    async def checked():
        return None

    monkeypatch.setattr(runner, "check", checked)
    with pytest.raises(TimeoutError):
        await runner.container()
    assert calls[-1][-1].startswith("solvio-visits-")
    assert "rm" in calls[-1] and calls[-1][-1] in calls[-2]
    stream = asyncio.StreamReader()
    stream.feed_data(b"x" * 300)
    with pytest.raises(ValueError):
        await podman_runner.bounded(stream, 100)


@pytest.mark.django_db(transaction=True)
def test_detail_route_is_scoped_to_the_same_guest_session(pilot, monkeypatch):
    import httpx

    calls = []

    async def fake(self, method, url, **kwargs):
        calls.append((method, url))
        return httpx.Response(200, json={"state": "completed"}, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx.AsyncClient, "request", fake)
    key = "a" * 32
    url = URL + "/" + key
    assert pilot.get(URL).status_code == 200
    for action in (pilot.get, pilot.post, pilot.delete):
        assert action(url).status_code == 200
        assert calls[-1][1] == calls[0][1] + "/" + key
    assert Client(HTTP_HOST="localhost").get(url).status_code == 200
    assert calls[-1][1] != calls[1][1]
    assert pilot.get(url + "1").status_code == 404
