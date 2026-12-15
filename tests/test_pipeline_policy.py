"""Only the owner can approve a verified profile in the selected lab."""

import hashlib
import json
import shutil

import pytest
from django.contrib.auth.models import User
from django.test import Client

from solvio import expression_results, nfcore
from solvio.models import Lab, Membership, Turn

pytestmark = pytest.mark.django_db


def session(user, lab):
    browser = Client(HTTP_X_SOLVIO_LAB=str(lab.pk))
    browser.force_login(user)
    return browser


@pytest.fixture
def team(settings, tmp_path):
    settings.LOCAL = tmp_path
    settings.EXPRESSION_EXAMPLE = ""
    owner = User.objects.create_user("owner")
    lab = Lab.objects.create(name="Lab", owner=owner)
    return lab, session(owner, lab)


def settings_for(client):
    return client.get("/api/lab").json()["pipelineReview"]


def decision(client, key, revision=1, decision="approve", **fields):
    return client.patch(
        "/api/lab",
        {
            "action": "pipeline",
            "fingerprint": key,
            "revision": revision,
            "decision": decision,
            **fields,
        },
        content_type="application/json",
    )


def inventory(client):
    response = client.get("/api/nfcore")
    assert response["Cache-Control"] == "no-store"
    return next(
        item for item in response.json()["pipelines"] if item["name"] == "differentialabundance"
    )


def test_approval_scope_activity_and_revocation(team):
    lab, owner = team
    [item] = settings_for(owner)["available"]
    assert not item["approved"]
    pin = item["pin"]
    configuration = item["configuration"]
    key = pin["fingerprint"]
    assert (
        key
        == hashlib.sha256(
            json.dumps(configuration, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    )
    assert configuration["synthetic"] and configuration["profile"] == "generic_matrix,podman"
    assert configuration["reviewSHA256"] == expression_results.DIGEST
    assert all("@sha256:" in image for image in configuration["images"].values())
    assert not inventory(owner)["labReview"]["approved"]
    for role in ("editor", "reader"):
        user = User.objects.create_user(role)
        Membership.objects.create(lab=lab, user=user, role=role)
        member = session(user, lab)
        assert "pipelineReview" not in member.get("/api/lab").json()
        assert decision(member, key).status_code == 403
    assert decision(session(User.objects.create_user("outsider"), lab), key).status_code == 404
    personal = Client()
    personal.force_login(lab.owner)
    assert decision(personal, key).status_code == 404
    assert decision(owner, key).status_code == 200
    assert settings_for(owner)["available"][0]["approved"]
    lab.refresh_from_db()
    assert lab.pipeline_policy == {key: pin}
    assert inventory(member)["labReview"] == {
        "approved": True,
        "profile": pin["profile"],
        "fingerprint": key,
    }
    assert "labReview" not in inventory(personal)
    other = Lab.objects.create(name="Other", owner=lab.owner)
    assert not inventory(session(lab.owner, other))["labReview"]["approved"]
    assert decision(owner, key, 1, "revoke").status_code == 409
    assert decision(owner, key, 2).status_code == 409
    assert decision(member, key, 2, "revoke").status_code == 403
    assert decision(owner, key, 2, "revoke").status_code == 200
    assert not inventory(member)["labReview"]["approved"]
    assert decision(owner, key, 3, "revoke").status_code == 409
    assert list(lab.events.values_list("actor", "action", "detail")) == [
        ("owner", "Pipeline configuration revoked", {"configuration": pin}),
        ("owner", "Pipeline configuration approved", {"configuration": pin}),
    ]
    assert not Turn.objects.exists()


def test_only_server_configurations_are_eligible(team):
    lab, owner = team
    key = settings_for(owner)["available"][0]["pin"]["fingerprint"]
    assert decision(owner, "0" * 64).status_code == 409
    for invalid in (
        {"profile": "custom"},
        {"launch": True},
        {"decision": "run"},
        {"revision": True},
    ):
        assert decision(owner, key, **invalid).status_code == 400
    assert decision(owner, [key]).status_code == 400
    lab.refresh_from_db()
    assert not lab.pipeline_policy and lab.revision == 1 and not lab.events.exists()


@pytest.mark.parametrize("change", ["version", "revision", "corrupt", "table"])
def test_inactive_approvals_can_be_revoked_without_current_catalog(
    team, change, tmp_path, monkeypatch
):
    lab, owner = team
    pin = settings_for(owner)["available"][0]["pin"]
    key = pin["fingerprint"]
    assert decision(owner, key).status_code == 200
    if change == "corrupt":
        (tmp_path / "nfcore.json").write_text("{}")
    elif change == "table":
        root = shutil.copytree(expression_results.ROOT, tmp_path / "results")
        monkeypatch.setattr(expression_results, "ROOT", root)
        (root / "reverse_study.limma.results.tsv").write_text("changed")
    else:
        catalog = nfcore.current_snapshot()
        entry = next(p for p in catalog.pipelines if p.name == "differentialabundance")
        setattr(entry, change, "9.0" if change == "version" else "0" * 40)
        nfcore.install(catalog)
        assert "labReview" not in inventory(owner)
    state = settings_for(owner)
    assert not state["available"] and state["notice"] and state["inactive"] == [pin]
    assert decision(owner, key, 2, "revoke").status_code == 200
    assert decision(owner, key, 3).status_code == 409
    assert not settings_for(owner)["inactive"]


@pytest.mark.parametrize(
    "field", ["images", "inputs", "thresholds", "configSHA256", "workflowSHA256"]
)
def test_changed_configuration_never_inherits_approval(team, monkeypatch, field):
    lab, owner = team
    pin = settings_for(owner)["available"][0]["pin"]
    original = expression_results.manifest

    def changed():
        raw, report, root, digest = original()
        if isinstance(report[field], dict):
            report[field]["other"] = "changed"
        else:
            report[field] = "0" * 64
        return raw, report, root, digest

    with monkeypatch.context() as patch:
        patch.setattr(expression_results, "manifest", changed)
        assert decision(owner, pin["fingerprint"]).status_code == 409
    assert decision(owner, pin["fingerprint"]).status_code == 200
    monkeypatch.setattr(expression_results, "manifest", changed)
    state = settings_for(owner)
    assert state["inactive"] == [pin]
    assert not state["available"][0]["approved"]
    assert not inventory(owner)["labReview"]["approved"]
