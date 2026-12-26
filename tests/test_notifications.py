from datetime import timedelta
from uuid import uuid4

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone

from solvio import watches, worker
from solvio.models import LiteratureWatch, Project, Turn
from solvio.runs import PAGE_SIZE
from solvio.runtime import snapshot

pytestmark = pytest.mark.django_db(transaction=True)


def send(client, **kwargs):
    response = client.post(
        "/api/chat", {"question": "Synthetic question", **kwargs}, content_type="application/json"
    )
    assert response.status_code == 202
    return async_to_sync(worker.claim)()


def finish(job, status):
    assert async_to_sync(worker.update_job)(
        job, status=status, answer="private body", notice="provider message"
    )


def read(client, *items):
    response = client.post(
        "/api/notifications/read", {"items": list(items)}, content_type="application/json"
    )
    assert response.status_code == 200
    return response.json()["unread"]


def inbox(client):
    response = client.get("/api/notifications")
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    return response.json()


def test_measurement_alert_omits_private_details(client):
    job = send(client)
    finish(job, "complete")
    Turn.objects.filter(pk=job.pk).update(
        plan={
            "studyRelease": {
                "label": "wave-03",
                "sensitivity": {"scaleCheck": {"note": "private field name × 2"}},
            }
        }
    )
    page = inbox(client)
    assert page["items"][0]["scaleReview"] is True
    assert page["items"][0]["release"] == "wave-03"
    assert "private field name" not in str(page)


@pytest.mark.parametrize(
    "status,release,hint",
    [
        ("failed", {"retryable": True}, "retry options"),
        ("failed", {"validation": {"passed": False}}, "flagged records"),
        (
            "complete",
            {"alertReview": {"recorded": ["threshold"], "scheduled": []}},
            "No alert at scheduled",
        ),
        (
            "complete",
            {"alertReview": {"recorded": ["interval"], "scheduled": ["interval"]}},
            "Same rules",
        ),
        (
            "complete",
            {"alertReview": {"recorded": ["direction"], "scheduled": ["threshold"]}},
            "Different rules",
        ),
        (
            "complete",
            {"alertReview": {"recorded": ["private marker"], "detail": "private note"}},
            "",
        ),
    ],
)
def test_study_alert_hints_use_only_fixed_descriptions(client, status, release, hint):
    job = send(client)
    finish(job, status)
    release.update(label="release-01", sources=[{"name": "private input"}])
    Turn.objects.filter(pk=job.pk).update(plan={"studyRelease": release})
    page = inbox(client)
    assert "private" not in str(page)
    item = page["items"][0]
    assert hint in item["studyHint"] if hint else "studyHint" not in item
    assert not {"recorded", "scheduled", "retryable", "passed"}.intersection(item)
    assert inbox(client)["unread"] == 1


def test_sync_across_sessions_and_isolation(client, settings):
    author = User.objects.create_user("author")
    client.force_login(author)
    second = Client()
    second.force_login(author)
    outsider = Client()
    outsider.force_login(User.objects.create_user("other"))
    job = send(client)
    assert inbox(client) == {"items": [], "unread": 0}
    finish(job, "complete")
    alert = {"id": str(job.pk), "status": "complete"}
    page = inbox(second)
    (item,) = page["items"]
    assert set(item) == {"id", "status", "thread_id", "title", "unread_since"}
    assert item["id"] == str(job.pk) and item["thread_id"] == str(job.thread_id)
    assert second.get("/api/workspace").json()["unread"] == 1
    assert not inbox(outsider)["items"] and read(outsider, alert) == 0
    path = f"/api/conversations/{job.thread_id}"
    session = client.cookies[settings.SESSION_COOKIE_NAME].value
    assert async_to_sync(snapshot)(session, job.pk, True)["unread"]
    assert second.get(path).json()["turns"][0]["unread"]
    assert read(second, alert) == read(second, alert) == 0
    assert not inbox(client)["items"] and not client.get("/api/runs/open").json()["unread"]
    assert not client.get(path).json()["turns"][0]["unread"]
    assert not async_to_sync(snapshot)(session, job.pk, True)["unread"]
    assert Turn.objects.get().answer == "private body"


def test_bulk_read_is_limited_to_displayed_items(client):
    first = send(client)
    finish(first, "complete")
    Turn.objects.bulk_create(
        [
            Turn(
                thread_id=first.thread_id,
                mode="chat",
                question="Hidden",
                status="failed",
                unread_since=timezone.now(),
            )
            for _ in range(PAGE_SIZE)
        ]
    )
    page = inbox(client)
    assert page["unread"] == PAGE_SIZE + 1 and len(page["items"]) == PAGE_SIZE
    assert "Hidden" not in str(page)
    recent = send(client)
    finish(recent, "failed")
    seen = [dict(id=r["id"], status=r["status"]) for r in page["items"]]
    assert read(client, *seen) == 2
    assert [r["id"] for r in inbox(client)["items"]] == [str(recent.pk), str(first.pk)]
    assert client.delete(f"/api/conversations/{first.thread_id}").status_code == 200
    assert inbox(client)["unread"] == 1


def test_worker_failure_appears_once_and_stops_are_silent(client):
    task = send(client)
    Turn.objects.filter(pk=task.pk).update(started=timezone.now() - timedelta(minutes=6))
    async_to_sync(worker.expire)()
    assert inbox(client)["items"][0]["status"] == "failed"
    assert read(client, dict(id=str(task.pk), status="failed")) == 0
    async_to_sync(worker.expire)()
    task = send(client)
    assert client.post(f"/api/runs/{task.pk}/stop").status_code == 200
    assert not async_to_sync(worker.update_job)(task, status="complete")
    assert inbox(client)["unread"] == 0


def test_bad_input_and_csrf(client):
    job = send(client)
    finish(job, "failed")
    url = "/api/notifications/read"
    row = {"id": str(job.pk), "status": "failed"}
    assert client.get(url).status_code == 405
    assert (
        Client(enforce_csrf_checks=True)
        .post(url, {"items": [row]}, content_type="application/json")
        .status_code
        == 403
    )
    for items in (
        [],
        None,
        [row, row],
        [row, {"id": "bad", "status": "failed"}],
        [dict(row, status="running")],
        [dict(row, other=1)],
        [{"id": str(uuid4()), "status": "failed"} for _ in range(PAGE_SIZE + 1)],
    ):
        assert (
            client.post(url, {"items": items}, content_type="application/json").status_code == 400
        )
    assert inbox(client)["unread"] == 1


def test_mixed_alerts_share_one_page_and_only_acknowledge_selected_items(client):
    user = User.objects.create_user("researcher")
    client.force_login(user)
    job = send(client)
    finish(job, "complete")
    Turn.objects.bulk_create(
        [
            Turn(
                thread_id=job.thread_id,
                mode="chat",
                question="Hidden",
                status="failed",
                unread_since=timezone.now(),
            )
            for _ in range(PAGE_SIZE - 1)
        ]
    )
    project = Project.objects.create(owner=user, title="Survivorship")
    watch = LiteratureWatch.objects.create(
        project=project,
        authorized_by=user.pk,
        days=1,
        terms=["fatigue"],
        policy=watches.POLICY,
        next_run=timezone.now(),
    )
    watches.finish(watches.claim(), {"count": 1}, [{"key": "PMID 1"}])
    page = inbox(client)
    assert len(page["items"]) == PAGE_SIZE and page["unread"] == PAGE_SIZE + 1
    assert page["items"][0]["status"] == "watch"
    watch_item = dict(id=str(watch.pk), status="watch", delivered=1)
    assert read(client, watch_item) == PAGE_SIZE
    assert all(item["status"] != "watch" for item in inbox(client)["items"])
    LiteratureWatch.objects.update(next_run=timezone.now())
    watches.finish(watches.claim(), {"count": 1}, [{"key": "PMID 2"}])
    assert (
        read(client, watch_item | {"delivered": 2}, dict(id=str(job.pk), status="complete"))
        == PAGE_SIZE - 1
    )
    assert all(item["status"] == "failed" for item in inbox(client)["items"])
