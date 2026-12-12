import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.db import connection, connections
from django.test import Client
from django.utils import timezone

from solvio.models import Bookmark, Conversation, Lab, LabUsage, Membership, Project, Turn

pytestmark = pytest.mark.django_db(transaction=True)
JSON = "application/json"


def client(user, lab):
    browser = Client(HTTP_X_SOLVIO_LAB=str(lab.pk))
    browser.force_login(user)
    return browser


@pytest.fixture
def team():
    owner = User.objects.create_user("owner")
    lab = Lab.objects.create(owner=owner, name="Research")
    user = User.objects.create_user("member")
    Membership.objects.create(user=user, lab=lab, role="editor")
    return lab, user, client(owner, lab)


def configure(browser, days, revision=1):
    return browser.patch(
        "/api/lab", {"action": "retention", "days": days, "revision": revision}, content_type=JSON
    )


def cleanup(browser, revision=2, token=None, confirm="DELETE"):
    data = {"action": "preview", "revision": revision}
    if token is not None:
        data.update(action="delete", preview=token, confirm=confirm)
    return browser.post("/api/lab/retention", data, content_type=JSON)


def old_chat(lab, user, days=40, status="complete"):
    thread = Conversation.objects.create(lab=lab, owner=user, title="Private title")
    turn = Turn.objects.create(
        thread=thread,
        status=status,
        question="Private request",
        answer="Private answer",
        attachment={"text": "Private data"},
    )
    date = timezone.now() - timedelta(days=days)
    Conversation.objects.filter(pk=thread.pk).update(updated=date)
    Turn.objects.filter(pk=turn.pk).update(created=date)
    return turn


def test_disabled_and_owner_only(team):
    lab, user, owner = team
    member = client(user, lab)
    assert cleanup(owner, 1).status_code == 409
    assert cleanup(member).status_code == configure(member, 30).status_code == 403
    assert cleanup(Client()).status_code == 404
    assert cleanup(client(User.objects.create_user("other"), lab)).status_code == 404
    for value in [True, 0, -1, 36501, 3.5, "30"]:
        assert configure(owner, value).status_code == 400
    assert configure(owner, 30).json()["retentionDays"] == 30
    assert member.get("/api/workspace").json()["lab"]["retentionDays"] == 30
    assert configure(owner, 1).status_code == 409
    assert "preview" not in cleanup(owner).json()
    assert configure(owner, None, 2).json()["retentionDays"] is None
    assert cleanup(owner, 3).status_code == 409


def test_retention_preserves_recent_active_and_independent_data(team):
    lab, user, owner = team
    expired = old_chat(lab, user)
    old_chat(lab, user, status="running")
    old_chat(lab, user, days=5)
    old_chat(None, user)
    old_chat(Lab.objects.create(owner=lab.owner, name="Elsewhere"), user)
    recent = old_chat(lab, user)
    Turn.objects.filter(pk=recent.pk).update(started=timezone.now())
    boundary = old_chat(lab, user)
    cutoff = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=30)
    Turn.objects.filter(pk=boundary.pk).update(created=cutoff)
    project = Project.objects.create(
        owner=lab.owner, lab=lab, title="Shared", notes="Independent copy"
    )
    project.papers.create(source={"key": "Study"}, fingerprint="test")
    Bookmark.objects.create(lab=lab, owner=user, key="Study", source={"key": "Study"})
    Turn.objects.filter(pk=expired.pk).update(
        project_origin=project.pk, project_context={"notes": "snapshot"}
    )
    LabUsage.objects.create(lab=lab, run_id=expired.pk, stage="answer", usd="0.05")
    lab.members.all().delete()
    configure(owner, 30)
    preview = cleanup(owner)
    assert preview.headers["Cache-Control"] == "no-store"
    report = preview.json()
    assert report["chats"] == report["turns"] == report["attachments"] == 1
    assert not report["more"] and report["cutoff"] == cutoff.isoformat()
    assert Conversation.objects.count() == 7
    assert all(
        x not in json.dumps(report)
        for x in [str(expired.thread_id), "Private", "member", "snapshot"]
    )
    stale = report["preview"]
    result = cleanup(owner, token=stale)
    assert result.status_code == 200 and "preview" not in result.json()
    assert not Turn.objects.filter(pk=expired.pk).exists()
    assert Conversation.objects.count() == Turn.objects.count() == 6
    assert project.papers.count() == Bookmark.objects.count() == LabUsage.objects.count() == 1
    project.refresh_from_db()
    assert project.notes == "Independent copy"
    assert lab.events.first().detail == result.json()
    assert lab.events.count() == 2
    assert cleanup(owner, token=stale).status_code == 409


def test_preview_binds_scope_policy_time_and_candidates(team):
    lab, user, owner = team
    turn = old_chat(lab, user)
    configure(owner, 30)
    token = cleanup(owner).json()["preview"]
    assert cleanup(owner, token=token, confirm="").status_code == 400
    assert cleanup(owner, token=token + "x").status_code == 409
    with patch("django.core.signing.time.time", return_value=timezone.now().timestamp() + 700):
        assert cleanup(owner, token=token).status_code == 409
    other = Lab.objects.create(owner=lab.owner, name="Other", retention_days=30, revision=2)
    old_chat(other, user)
    assert cleanup(client(lab.owner, other), token=token).status_code == 409
    assert cleanup(client(user, lab), token=token).status_code == 403
    # The count stays identical, but the set of eligible chats changes.
    turn.thread.save(update_fields=["updated"])
    old_chat(lab, user)
    assert cleanup(owner, token=token).status_code == 409
    preview = cleanup(owner).json()["preview"]
    configure(owner, 20, 2)
    assert cleanup(owner, token=preview).status_code == 409
    assert cleanup(owner, 3, preview).status_code == 409
    assert Conversation.objects.count() == 3


def test_cleanup_is_bounded_and_rolls_back_on_log_failure(team):
    lab, user, owner = team
    configure(owner, 30)
    Conversation.objects.bulk_create(
        [Conversation(owner=user, lab=lab, title="Test") for _ in range(101)]
    )
    Conversation.objects.update(updated=timezone.now() - timedelta(days=60))
    report = cleanup(owner).json()
    assert report["chats"] == 100 and report["more"] and not report["turns"]
    with (
        patch("solvio.retention.record", side_effect=RuntimeError("Unavailable")),
        pytest.raises(RuntimeError),
    ):
        cleanup(owner, token=report["preview"])
    assert Conversation.objects.count() == 101
    assert cleanup(owner, token=report["preview"]).status_code == 200
    assert cleanup(owner).json()["chats"] == 1


def test_concurrent_retention_confirmation(team):
    if connection.vendor == "sqlite" and "memory" in connection.settings_dict["NAME"]:
        pytest.skip("Shared in-memory SQLite does not wait on concurrent table locks")
    lab, user, owner = team
    old_chat(lab, user)
    configure(owner, 30)
    token = cleanup(owner).json()["preview"]
    barrier = Barrier(2)

    def attempt(browser):
        try:
            barrier.wait(timeout=5)
            return cleanup(browser, token=token).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, [owner, client(lab.owner, lab)])) == [200, 409]
    assert lab.events.filter(action="Expired lab chats deleted").count() == 1
