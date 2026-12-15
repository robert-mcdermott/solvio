from datetime import timedelta

import httpx
import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from deploy.slurm.cluster import container_usage
from solvio import pipeline_review, runner_dashboard, runner_events
from solvio.models import RunnerEvent

URL = "/admin/solvio/runnerevent/"


@pytest.mark.django_db
def test_only_local_superusers_can_probe(client, settings, monkeypatch):
    monkeypatch.setattr(runner_dashboard, "runners", lambda: pytest.fail("Probed runners"))
    assert client.get(URL).status_code == 302
    client.force_login(User.objects.create_user("staff", is_staff=True))
    assert client.get(URL).status_code == 403
    assert not client.get("/api/workspace").json()["canManageRunners"]
    assert URL not in client.get("/admin/").content.decode()
    client.force_login(User.objects.create_superuser("operator"))
    assert client.post(URL).status_code == 405
    assert client.get(URL + "add/").status_code == 404
    settings.PRODUCTION = True
    assert client.get(URL).status_code == 403
    assert not client.get("/api/workspace").json()["canManageRunners"]
    assert URL not in client.get("/admin/").content.decode()


@pytest.mark.django_db
def test_filtered_history_is_separate_from_daily_usage(client, monkeypatch):
    client.force_login(User.objects.create_superuser("operator"))
    monkeypatch.setattr(pipeline_review, "offer", lambda: "busy")
    monkeypatch.setattr(runner_dashboard, "project_status", lambda: "Checks only")
    assert client.get("/api/workspace").json()["canManageRunners"]
    assert URL in client.get("/admin/").content.decode()
    assert URL in client.get("/admin/solvio/pipelineexecutionpolicy/1/change/").content.decode()
    assert b"No events yet" in client.get(URL).content
    prior = RunnerEvent.objects.create(
        runner="personal", outcome="verified", cpu_ms=99000, peak_mib=500
    )
    RunnerEvent.objects.filter(pk=prior.pk).update(created=timezone.now() - timedelta(days=2))
    runner_events.record("personal", "verified", cpu_ms=12010, peak_mib=229, elapsed_ms=26001)
    runner_events.record("personal", "verified", cpu_ms=2000, peak_mib=129)
    runner_events.record("project", "recovered")
    runner_events.record("project", "review", "readonly")
    runner_events.blocked("project", "memory")
    runner_events.blocked("personal", "private payload")
    assert not RunnerEvent.objects.filter(reason__contains="private").exists()
    page = client.get(URL, {"runner": "project", "outcome": "blocked"})
    html = page.content.decode()
    assert page.status_code == 200 and "no-cache" in page["Cache-Control"]
    assert "Busy" in html and "Checks only" in html and "Insufficient available memory" in html
    assert "14.01 s" in html and "229 MiB" in html and "500 MiB" not in html
    assert page.context["totals"] == dict(verified=3, blocked=2, measured=2, cpu=14010, peak=229)
    assert len(page.context["history"]) == 1
    assert RunnerEvent.objects.count() == 7
    for _ in range(25):
        runner_events.blocked("project", "memory")
    page = client.get(URL, {"runner": "project", "outcome": "blocked", "page": 2})
    assert len(page.context["history"]) == 1
    assert "runner=project&amp;outcome=blocked&amp;page=1" in page.content.decode()


@pytest.mark.parametrize(
    "body,expected",
    [
        ({"busy": False, "launch": True}, "Idle"),
        ({"busy": True, "launch": True}, "Busy"),
        ({"busy": False, "launch": False}, "Checks only"),
        ({"busy": "no", "launch": True}, "Unknown"),
        ({"busy": False, "launch": True, "instance": "secret"}, "Unknown"),
    ],
)
def test_project_status_only_reads_lightweight_endpoint(monkeypatch, body, expected):
    def handle(request):
        assert request.method == "GET" and request.url.path == "/status"
        assert "x-stage" not in request.headers and "x-readiness" not in request.headers
        return httpx.Response(200, json=body)

    monkeypatch.setattr(httpx, "HTTPTransport", lambda **kwargs: httpx.MockTransport(handle))
    assert runner_dashboard.project_status() == expected


def test_container_metrics_are_optional_and_require_local_limits(tmp_path):
    assert container_usage(tmp_path) is None
    for name, data in {
        "memory.max": str(512 * 2**20),
        "memory.peak": str(200 * 2**20 + 1),
        "cpu.max": "100000 100000",
        "cpu.stat": "usage_usec 10404567\nuser_usec 700000\n",
    }.items():
        (tmp_path / name).write_text(data)
    assert container_usage(tmp_path) == {"cpu_ms": 10405, "peak_mib": 201}
    (tmp_path / "cpu.max").write_text("max 100000")
    assert container_usage(tmp_path) is None
    (tmp_path / "cpu.max").write_text("100000 100000")
    (tmp_path / "memory.max").write_text("max")
    assert container_usage(tmp_path) is None
