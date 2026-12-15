"""Catalog metadata can never add execution or modify existing reviews."""

import hashlib
import json
from contextlib import contextmanager

import httpx
import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError

from solvio import nfcore
from solvio.management.commands import refresh_nfcore
from solvio.models import Lab, Membership, Turn
from solvio.nfcore_tasks import TASKS


def release(version="2.0.0", **changes):
    return {
        "tag_name": version,
        "tag_sha": "a" * 40,
        "has_schema": True,
        "published_at": "2025-11-01T00:00:00Z",
        **changes,
    }


def entry(name="example", **changes):
    return {
        "name": name,
        "full_name": "nf-core/" + name,
        "archived": False,
        "topics": ["quality-control"],
        "releases": [release()],
        **changes,
    }


def raw(*rows):
    return json.dumps(
        {"remote_workflows": rows, "local_workflows": [{"local_path": "/ignored"}]}
    ).encode()


def test_numeric_release_by_publication_date_and_public_fields_only():
    source = raw(
        entry("one", releases=[release("v3")]),
        entry(
            "two",
            releases=[
                release("dev"),
                release("1.2", published_at="2025-11-02T01:30:00+02:00"),
                release("2.1-rc.1"),
                release(),
                release("2.1", prerelease=True),
                release("2.2", draft=True),
                release("2.3", published_at=None),
            ],
            homepage="https://ignored.invalid",
            description="ignored",
            local_wf={"path": "ignored"},
            enabled=True,
            workflowCheck="ignored",
            inputs=["ignored"],
            status="validated",
        ),
        entry("three", archived=True),
        entry("four", private=True),
        entry("five", disabled=True),
        entry("six", releases=[release("dev")]),
        entry("seven", releases=[]),
    )
    snapshot = nfcore.normalize(source, "file")
    assert [(p.name, p.version) for p in snapshot.pipelines] == [("one", "v3"), ("two", "1.2")]
    assert snapshot.sha256 == hashlib.sha256(source).hexdigest()
    assert "ignored" not in snapshot.model_dump_json()
    assert "enabled" not in snapshot.model_dump_json()
    assert nfcore.catalog(snapshot)["pipelines"][1]["inputs"] == []


def test_bundled_metadata_and_input_hints_require_exact_revisions():
    snapshot = nfcore.Snapshot.model_validate_json(nfcore.BUNDLED.read_bytes())
    entries = nfcore.catalog(snapshot)["pipelines"]
    assert {e["name"] for e in entries} == set(TASKS)
    assert all(e["summary"] for e in entries)
    assert {(e["name"], e["version"], e["revision"]) for e in entries if e["inputs"]} == set(
        nfcore.INPUTS
    )
    checked = [e for e in entries if "moduleCheck" in e]
    assert len(checked) == 1
    assert checked[0]["name"] == "differentialabundance"
    assert "600 synthetic genes" in checked[0]["moduleCheck"]
    assert "Shiny" in checked[0]["workflowCheck"]
    for item in snapshot.pipelines:
        item.revision = "0" * 40
    assert not any(
        row["inputs"] or "moduleCheck" in row or "workflowCheck" in row
        for row in nfcore.catalog(snapshot)["pipelines"]
    )


@pytest.mark.parametrize(
    "bad",
    [
        b"not json",
        raw(),
        raw(entry(), entry()),
        raw(entry("outside", full_name="other/outside")),
        raw(entry("../bad")),
        raw(entry(topics=["<script>"])),
        raw(entry(archived="no")),
        raw(entry(releases=[release("dev")])),
        raw(entry(releases=[release(), release()])),
        raw(entry(releases=[release(tag_sha="short")])),
        raw(entry(releases=[release(has_schema="yes")])),
        raw(entry(releases=[release(published_at="2100-01-01T00:00:00Z")])),
    ],
)
def test_invalid_refresh_preserves_previous_catalog(tmp_path, settings, bad):
    settings.LOCAL = tmp_path
    source = tmp_path / "snapshot.json"
    source.write_bytes(raw(entry()))
    call_command("refresh_nfcore", file=str(source), dry_run=True)
    path = tmp_path / "nfcore.json"
    assert not path.exists()
    call_command("refresh_nfcore", file=str(source))
    previous = path.read_bytes()
    source.write_bytes(bad)
    with pytest.raises(CommandError):
        call_command("refresh_nfcore", file=str(source))
    assert path.read_bytes() == previous


def test_oversized_refresh_and_failed_replace(tmp_path, settings, monkeypatch):
    settings.LOCAL = tmp_path
    path = tmp_path / "nfcore.json"
    path.write_bytes(b"previous")
    source = tmp_path / "input.json"
    source.write_bytes(raw(entry()))
    with monkeypatch.context() as m:
        m.setattr(nfcore, "MAX_FEED", 20)
        with pytest.raises(CommandError):
            call_command("refresh_nfcore", file=str(source))

    def fail(*args):
        raise OSError

    monkeypatch.setattr(nfcore.Path, "replace", fail)
    with pytest.raises(CommandError):
        call_command("refresh_nfcore", file=str(source))
    assert path.read_bytes() == b"previous"
    assert set(tmp_path.iterdir()) == {path, source}


@pytest.mark.django_db
def test_inventory_rechecks_lab_scope_and_stays_read_only(client, tmp_path, settings):
    settings.LOCAL = tmp_path
    settings.GUESTS = False
    endpoint = "/api/nfcore"
    assert client.get(endpoint).status_code == 401
    settings.GUESTS = True
    assert client.get(endpoint).json()["source"] == "bundled"
    settings.GUESTS = False
    settings.PRODUCTION = True
    user = User.objects.create_user("reader")
    lab = Lab.objects.create(owner=User.objects.create_user("lead"), name="project")
    membership = Membership.objects.create(user=user, lab=lab, role="reader")
    client.force_login(user)
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    nfcore.install(nfcore.normalize(raw(entry()), "file"))
    response = client.get(endpoint)
    assert response.json()["source"] == "file"
    assert response.json()["pipelines"][0]["name"] == "example"
    assert response["Cache-Control"] == "no-store"
    assert client.post(endpoint, {"action": "launch"}).status_code == 405
    (tmp_path / "nfcore.json").write_bytes(b"{}")
    assert client.get(endpoint).status_code == 503
    membership.delete()
    assert client.get(endpoint).status_code == 404
    assert not Turn.objects.exists()


@pytest.mark.parametrize("failure", [None, "redirect", "over-limit", "encoded"])
def test_download_is_fixed_and_bounded(settings, tmp_path, monkeypatch, failure):
    settings.LOCAL = tmp_path
    path = tmp_path / "nfcore.json"
    path.write_bytes(b"previous")
    source = raw(entry())

    @contextmanager
    def stream(method, url, **options):
        assert method == "GET" and url == "https://nf-co.re/pipelines.json"
        assert not options["follow_redirects"] and not options["trust_env"]
        response = httpx.Response(
            302 if failure == "redirect" else 200,
            request=httpx.Request(method, url),
            headers={"Content-Encoding": "gzip" if failure == "encoded" else "identity"},
            stream=httpx.ByteStream(source),
        )
        try:
            yield response
        finally:
            response.close()

    monkeypatch.setattr(refresh_nfcore.httpx, "stream", stream)
    if failure == "over-limit":
        monkeypatch.setattr(refresh_nfcore, "MAX_FEED", len(source) - 1)
    if failure:
        with pytest.raises(CommandError):
            call_command("refresh_nfcore", fetch=True)
        assert path.read_bytes() == b"previous"
    else:
        call_command("refresh_nfcore", fetch=True)
        snapshot = nfcore.Snapshot.model_validate_json(path.read_bytes())
        assert snapshot.source == "download"
        assert snapshot.sha256 == hashlib.sha256(source).hexdigest()
