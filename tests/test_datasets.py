import asyncio
import hashlib
import ipaddress
from dataclasses import replace
from datetime import timedelta

import httpx
import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured
from django.test import Client
from django.utils import timezone

from solvio import dataset_fetch as fetch
from solvio import datasets
from solvio.dataset_catalog import CATALOG, load_datasets
from solvio.models import DatasetPermit, Lab, Membership

BASE = "/api/analysis/datasets/"
DATA = b"1,2\n3,4\n"
ITEM = replace(
    CATALOG["iris"],
    rows=2,
    columns=2,
    header="one,two",
    size=len(DATA),
    sha256=hashlib.sha256(DATA).hexdigest(),
)
SPEC = {"id": "iris", "version": ITEM.version}
JSON = "application/json"


def post(c, action="import", **extra):
    return c.post(BASE + action, SPEC | extra, content_type=JSON)


def test_deployment_is_offline_unless_both_settings_are_valid():
    assert load_datasets({}) == {}
    assert load_datasets({"SOLVIO_PUBLIC_DATASETS": "iris"}) == {}
    for mode, names in [("restricted", ""), ("all", "iris"), ("review", "iris,unknown")]:
        with pytest.raises(ImproperlyConfigured):
            load_datasets({"SOLVIO_DATASET_ACCESS": mode, "SOLVIO_PUBLIC_DATASETS": names})
    assert load_datasets({"SOLVIO_DATASET_ACCESS": "review", "SOLVIO_PUBLIC_DATASETS": "iris"}) == {
        "iris": "review"
    }


@pytest.fixture
def importer(monkeypatch, settings):
    settings.DATASET_ACCESS = {"iris": "review"}
    monkeypatch.setitem(CATALOG, "iris", ITEM)
    monkeypatch.setitem(
        datasets.CSV_HASHES, "iris", hashlib.sha256(b"one,two\n1,2\n3,4\n").hexdigest()
    )
    calls = []

    async def stub(item):
        calls.append(item)
        return DATA

    monkeypatch.setattr(datasets, "download", stub)
    return calls


@pytest.mark.django_db(transaction=True)
def test_guest_review_one_use_expiry_and_no_arbitrary_destination(importer, settings):
    c = Client()
    assert post(Client(enforce_csrf_checks=True), "review").status_code == 403
    for extra in [{"url": "other"}, {"headers": {}}, {"version": "stale"}, {"id": "penguins"}]:
        assert post(c, "review", **extra).status_code in (403, 409)
    assert post(c).status_code == 409
    result = post(c, "review").json()
    assert result["source"]["url"] == ITEM.url
    token = result["approval"]
    assert post(Client(), approval=token).status_code == 409
    assert post(c, approval=token, url=ITEM.url).status_code == 409
    assert not importer
    saved = post(c, approval=token)
    assert saved.json()["csv"] == "one,two\n1,2\n3,4\n"
    assert saved["Cache-Control"] == "no-store"
    assert post(c, approval=token).status_code == 409
    old = post(c, "review").json()["approval"]
    DatasetPermit.objects.update(expires=timezone.now() - timedelta(seconds=1))
    assert post(c, approval=old).status_code == 409
    settings.DATASET_ACCESS = {}
    assert post(c, "review").status_code == 403
    assert importer == [ITEM]


@pytest.mark.django_db(transaction=True)
def test_lab_requires_owner_grant_and_rechecks_before_return(importer, settings, monkeypatch):
    owner = User.objects.create_user("owner")
    editor = User.objects.create_user("editor")
    lab = Lab.objects.create(owner=owner, name="Lab")
    Membership.objects.create(lab=lab, user=editor, role="editor")
    c = Client(HTTP_X_SOLVIO_LAB=str(lab.pk))
    staff = Client(HTTP_X_SOLVIO_LAB=str(lab.pk))
    c.force_login(editor)
    staff.force_login(owner)

    def configure(client, mode):
        return client.patch(
            "/api/lab",
            {
                "action": "datasets",
                "revision": 1,
                "datasets": {"iris": {"mode": mode, "version": ITEM.version}},
            },
            content_type=JSON,
        )

    assert post(c, "review").status_code == 403
    assert configure(c, "review").status_code == 403
    assert configure(staff, "restricted").status_code == 409
    assert configure(staff, "review").status_code == 200
    token = post(c, "review").json()["approval"]
    assert post(staff, approval=token).status_code == 409
    lab.refresh_from_db()
    lab.revision += 1
    lab.save()
    assert post(c, approval=token).status_code == 409
    assert not importer
    token = post(c, "review").json()["approval"]
    assert post(c, approval=token).status_code == 200
    assert lab.events.filter(action="Dataset imported").exists()
    assert token not in str(list(lab.events.values_list("detail", flat=True)))

    async def revoke(item):
        await Lab.objects.filter(pk=lab.pk).aupdate(dataset_policy={})
        return DATA

    monkeypatch.setattr(datasets, "download", revoke)
    token = post(c, "review").json()["approval"]
    assert post(c, approval=token).status_code == 409


@pytest.mark.django_db(transaction=True)
def test_restricted_direct_import_and_changed_bytes(importer, settings, monkeypatch):
    settings.DATASET_ACCESS = {"iris": "restricted"}
    c = Client()
    assert post(c).status_code == 200

    async def changed(item):
        return b"1,2\n3,5\n"

    monkeypatch.setattr(datasets, "download", changed)
    r = post(c)
    assert r.status_code == 502 and "csv" not in r.json()
    settings.GUESTS = False
    assert post(c).status_code == 401


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "::1",
        "10.0.0.1",
        "169.254.169.254",
        "::ffff:127.0.0.1",
        "224.0.0.1",
        "fe80::1",
        "100.64.0.1",
    ],
)
async def test_refuse_non_public_or_mixed_dns(monkeypatch, ip):
    async def resolve(*args, **kwargs):
        return [(0, 0, 0, "", (host, 443)) for host in ("8.8.8.8", ip)]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
    with pytest.raises(ValueError):
        await fetch.resolve("example.org")


@pytest.mark.parametrize(
    "status,headers,data",
    [
        (200, {}, DATA),
        (302, {"location": "https://example.org/"}, DATA),
        (200, {}, DATA + b"x"),
        (200, {"content-encoding": "gzip"}, DATA),
        (200, {"content-length": "123"}, DATA),
    ],
)
async def test_pinned_transport(monkeypatch, status, headers, data):
    seen = []

    async def resolve(host):
        assert host == "archive.ics.uci.edu"
        return ipaddress.ip_address("8.8.8.8")

    async def handler(request):
        seen.append(request.url)
        assert request.url.host == "8.8.8.8"
        assert (
            request.headers["host"] == request.extensions["sni_hostname"] == "archive.ics.uci.edu"
        )
        assert not {"authorization", "cookie"} & request.headers.keys()
        return httpx.Response(status, headers=headers, stream=httpx.ByteStream(data))

    monkeypatch.setattr(fetch, "resolve", resolve)
    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handler), **kw)
    )
    if status == 200 and not headers and data == DATA:
        assert await fetch.download(ITEM) == DATA
    else:
        with pytest.raises(ValueError):
            await fetch.download(ITEM)
    assert len(seen) == 1
