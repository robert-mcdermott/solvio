from uuid import uuid4

import pytest
from django.test import Client
from django.utils import timezone

from solvio.models import Turn
from solvio.runs import PAGE_SIZE

pytestmark = pytest.mark.django_db


def submit(client, question="Example", **options):
    response = client.post(
        "/api/chat", {"question": question, **options}, content_type="application/json"
    )
    assert response.status_code == 202
    return response.json()


def test_private_run_listing_and_open_summary(client):
    assert client.get("/api/runs").json()["counts"]["all"] == 0
    assert client.get("/api/runs/open").json() == {"open": {}, "unread": 0}
    item = submit(client, "x" * 120 + "PRIVATE")
    assert client.get("/api/workspace").json()["threads"][0]["running"]
    other = Client()
    submit(other)
    assert other.get("/api/runs").json()["counts"]["all"] == 1
    assert item["thread"] not in other.get("/api/runs/open").json()["open"]
    assert other.get("/api/runs", {"before": item["id"]}).status_code == 409
    Turn.objects.filter(pk=item["id"]).update(
        answer="PRIVATE",
        notice="PRIVATE",
        attachment={"text": "PRIVATE"},
        sources=[{"title": "PRIVATE"}],
        retrieval={"test": "PRIVATE"},
        project_context={"notes": "PRIVATE"},
        plan={"terms": ["PRIVATE"]},
        searches=[{"query": "PRIVATE"}],
        usage=[{"stage": "PRIVATE"}],
        review=[{"claim": "PRIVATE"}],
    )
    summary = client.get("/api/runs/open")
    assert summary.json() == {"open": {item["thread"]: "running"}, "unread": 0}
    assert summary.headers["Cache-Control"] == "no-store"
    response = client.get("/api/runs")
    assert response.headers["Cache-Control"] == "no-store"
    assert b"PRIVATE" not in response.content
    (row,) = response.json()["runs"]
    assert row["preview"] == "x" * 120 + "…" and row["stage"] == "Queued"
    assert row["thread_id"] == item["thread"] and row["id"] == item["id"]
    expiry = timezone.now().isoformat()
    Turn.objects.filter(pk=item["id"]).update(status="awaiting", plan={"expires": expiry})
    assert client.get("/api/runs/open").json()["open"] == {item["thread"]: "awaiting"}
    assert client.get("/api/runs?status=awaiting").json()["runs"][0]["expires"] == expiry
    assert client.get("/api/runs?status=running").json()["runs"] == []
    assert client.get("/api/runs?status=running").json()["counts"]["awaiting"] == 1
    Turn.objects.filter(pk=item["id"]).update(status="stopped")
    assert not client.get("/api/runs/open").json()["open"]
    (stopped,) = client.get("/api/runs?status=ended").json()["runs"]
    assert not stopped["stage"] and not stopped["expires"]


def test_pagination_stable_for_ties_new_runs_and_status_changes(client):
    first = submit(client)
    template = Turn.objects.get()
    template.status = "complete"
    template.save()
    Turn.objects.bulk_create(
        [
            Turn(
                thread_id=first["thread"], mode="chat", status="complete", question=f"Follow-up {i}"
            )
            for i in range(PAGE_SIZE + 2)
        ]
    )
    Turn.objects.update(created=timezone.now())
    expected = [str(pk) for pk in Turn.objects.order_by("-pk").values_list("id", flat=True)]
    page = client.get("/api/runs?status=complete").json()
    assert [r["id"] for r in page["runs"]] == expected[:PAGE_SIZE]
    assert page["next"] == expected[PAGE_SIZE - 1]
    Turn.objects.filter(pk=page["next"]).update(status="failed")
    submit(client)
    rest = client.get("/api/runs", {"before": page["next"], "status": "complete"}).json()
    assert [r["id"] for r in rest["runs"]] == expected[PAGE_SIZE:]
    assert rest["next"] is None
    assert rest["counts"] == dict(
        all=PAGE_SIZE + 4,
        complete=PAGE_SIZE + 2,
        running=1,
        queued=1,
        active=0,
        awaiting=0,
        ended=1,
    )
    assert client.delete("/api/conversations/" + first["thread"]).status_code == 200
    assert client.get("/api/runs", {"before": page["next"]}).status_code == 409
    assert client.get("/api/runs").json()["counts"]["all"] == 1


def test_filters_and_scope(client):
    project = client.post(
        "/api/projects", {"title": "Papers"}, content_type="application/json"
    ).json()["id"]
    item = submit(client, project=project)
    submit(client)
    data = client.get("/api/runs", {"project": project}).json()
    assert data["counts"]["all"] == 1 and data["runs"][0]["id"] == item["id"]
    assert client.get("/api/runs", {"project": str(uuid4())}).json()["counts"]["all"] == 0
    for query in (
        "before=bad",
        "project=bad",
        "status=no",
        "status=all&status=running",
        "user=other",
    ):
        assert client.get("/api/runs?" + query).status_code == 400
    for path in ("/api/runs", "/api/runs/open"):
        assert client.post(path).status_code == 405
        assert client.get(path, HTTP_X_SOLVIO_LAB=str(uuid4())).status_code == 404


def test_queue_filters_use_claim_state_and_stay_private(client):
    waiting = submit(client)
    active = submit(client)
    submit(Client(), question="Elsewhere")
    Turn.objects.filter(pk=waiting["id"]).update(stage="Resuming saved search")
    Turn.objects.filter(pk=active["id"]).update(started=timezone.now())
    for group, item in (("queued", waiting), ("active", active)):
        page = client.get("/api/runs", {"status": group}).json()
        assert page["counts"]["queued"] == page["counts"]["active"] == 1
        assert page["counts"]["running"] == page["counts"]["all"] == 2
        (row,) = page["runs"]
        assert row["id"] == item["id"] and row["queued"] == (group == "queued")
        assert "started" not in row
    assert len(client.get("/api/runs?status=running").json()["runs"]) == 2


def test_evidence_export_only_for_visible_finished_search(client):
    item = submit(client, "Private prompt")
    path = f"/api/runs/{item['id']}/evidence"
    snapshot = {"searches": [{"query": "example"}], "sources": [{"key": "PMID 1"}]}
    review = [{"claim": "Private claim [1]", "source": 1, "quote": "", "verdict": "unclear"}]
    Turn.objects.update(**snapshot, review=review, attachment={"text": "Private attachment"})
    assert client.get(path, {"review": 1}).status_code == 404
    assert client.get(path).status_code == 404
    Turn.objects.update(status="complete")
    response = client.get(path)
    assert response.headers["Cache-Control"] == "no-store" and response.json() == snapshot
    assert client.get(path, {"review": 1}).json() == snapshot | {"review": review}
    assert Client().get(path, {"review": 1}).status_code == 404
    assert Client().get(path).status_code == 404
    other = Client()
    submit(other)
    assert other.get(path).status_code == 404
    assert client.get(path, HTTP_X_SOLVIO_LAB=str(uuid4())).status_code == 404
    assert client.delete("/api/conversations/" + item["thread"]).status_code == 200
    assert client.get(path).status_code == 404
