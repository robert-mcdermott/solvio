from datetime import timedelta

import httpx
import pytest
from asgiref.sync import async_to_sync, sync_to_async
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone

from solvio import watches
from solvio.models import Lab, LiteratureWatch, Membership, Project
from solvio.sources import PUBMED

pytestmark = pytest.mark.django_db(transaction=True)
CREATE = dict(
    action="create", terms=["fatigue", "survivorship"], days=7, policy=watches.POLICY, approved=True
)


def post(client, path, **data):
    return client.post(path, data, content_type="application/json")


@pytest.fixture
def project(client):
    user = User.objects.create_user("owner")
    client.force_login(user)
    project = Project.objects.create(owner=user, title="Private title", notes="Private notes")
    return project, f"/api/projects/{project.pk}/watches"


def edit(client, path, action, **extra):
    row = client.get(path).json()["items"][0]
    return post(client, path, id=row["id"], version=row["version"], action=action, **extra)


def fixture_network(monkeypatch, after=None):
    requests = []

    async def send(self, request, **kw):
        requests.append(request)
        assert request.url.host == "eutils.ncbi.nlm.nih.gov"
        assert kw["follow_redirects"] is False and kw["auth"] is None
        if request.url.path.endswith("esearch.fcgi"):
            if after:
                await sync_to_async(after)()
            return httpx.Response(
                200,
                request=request,
                json={"esearchresult": {"count": "15", "idlist": ["23", "26"]}},
            )
        assert request.url.params["id"] == "23,26"
        content = "<PubmedArticleSet>"
        for pid, kind in (("23", "Clinical Trial"), ("26", "Retracted Publication")):
            content += f"<PubmedArticle><MedlineCitation><PMID>{pid}</PMID><Article><ArticleTitle>Fatigue after therapy</ArticleTitle><Abstract><AbstractText>Fictional cohort.</AbstractText></Abstract><PublicationTypeList><PublicationType>{kind}</PublicationType></PublicationTypeList></Article></MedlineCitation></PubmedArticle>"
        return httpx.Response(
            200, request=request, content=(content + "</PubmedArticleSet>").encode()
        )

    async def pace():
        pass

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr("solvio.ncbi.pace", pace)
    return requests


def test_scheduled_search_screening_dedup_and_save(client, project, monkeypatch):
    p, path = project
    requests = fixture_network(monkeypatch)
    assert post(client, path, **CREATE).status_code == 200
    assert (
        post(client, path, **(CREATE | {"terms": list(reversed(CREATE["terms"]))})).status_code
        == 409
    )
    assert not requests
    async_to_sync(watches.poll)()
    assert len(requests) == 2
    row = LiteratureWatch.objects.get()
    first, last = watches.window(LiteratureWatch(started=row.success, days=7))
    query = f"(fatigue AND survivorship) AND hasabstract AND {first:%Y/%m/%d}:{last:%Y/%m/%d}[crdt]"
    assert requests[0].url.params["term"] == query == row.last["query"]
    assert row.last["count"] == 15 and row.last["excludedPublications"] == 1
    assert row.last["added"] == row.delivered == 1 and row.last["initial"]
    assert row.digest[0]["source"]["key"] == "PMID 23"
    assert not watches.claim()
    assert not p.papers.exists()
    assert client.get(path).get("Cache-Control") == "no-store"
    assert client.get(path.removesuffix("/watches")).json()["watchUnread"] == 1
    assert edit(client, path, "save", key="PMID 26").status_code == 404
    for _ in range(2):
        assert edit(client, path, "save", key="PMID 23").status_code == 200
    assert p.papers.get().source["excerpt"] == "Fictional cohort."
    assert edit(client, path, "read").status_code == 200
    LiteratureWatch.objects.update(next_run=timezone.now())
    async_to_sync(watches.poll)()
    row.refresh_from_db()
    assert (
        len(requests) == 4
        and client.get(path).json()["items"][0]["unread"] == row.last["added"] == 0
        and not row.last["initial"]
    )
    assert len(row.digest) == 1
    assert edit(client, path, "remove").status_code == 200
    assert not LiteratureWatch.objects.exists() and p.papers.count() == 1


@pytest.mark.parametrize(
    "change",
    [
        {"days": 2},
        {"days": True},
        {"approved": False},
        {"policy": "stale"},
        {"terms": ["x", "x"]},
        {"terms": []},
        {"terms": ["a"] * 5},
        {"terms": ["https://private"]},
        {"terms": ["a" * 56]},
        {"source": "Web search"},
    ],
)
def test_invalid_schedule_rejected(client, project, change):
    _, path = project
    assert post(client, path, **(CREATE | change)).status_code in (400, 403)
    assert not LiteratureWatch.objects.exists()


def test_provider_change_and_user_isolation(client, project, settings):
    p, path = project
    post(client, path, **CREATE)
    other = Client()
    other.force_login(User.objects.create_user("other"))
    assert other.get(path).status_code == 404
    assert post(other, path, **CREATE).status_code == 404
    settings.SEARCH_SERVICES = {PUBMED: "Europe PMC"}
    assert client.get(path).json()["policy"] is None
    assert post(client, path, **CREATE).status_code == 403
    async_to_sync(watches.poll)()
    assert LiteratureWatch.objects.get().next_run is None
    assert edit(client, path, "resume", approved=True, policy=watches.POLICY).status_code == 403
    p.delete()
    assert not LiteratureWatch.objects.exists()


def test_pause_reclaim_and_late_results(client, project):
    _, path = project
    post(client, path, **CREATE)
    first = watches.claim()
    assert first and not watches.claim()
    LiteratureWatch.objects.update(started=timezone.now() - timedelta(minutes=5))
    second = watches.claim()
    assert second and second.started != first.started
    watches.finish(first, {"count": 1}, [{"key": "PMID 2"}])
    assert not LiteratureWatch.objects.get().digest
    assert edit(client, path, "pause").status_code == 200
    assert post(client, path, id=str(first.pk), action="remove", version=1).status_code == 409
    assert edit(client, path, "resume").status_code == 403
    assert edit(client, path, "resume", approved=True, policy=watches.POLICY).status_code == 200
    watches.finish(second, {"count": 1}, [{"key": "PMID 2"}])
    assert not LiteratureWatch.objects.get().digest
    watch = watches.claim()
    watches.finish(watch, {"count": 1}, [{"key": "PMID 23"}])
    prior = LiteratureWatch.objects.get()
    LiteratureWatch.objects.update(next_run=timezone.now())
    watches.finish(watches.claim(), {"failure": "timeout", "error": "Timed out"}, [])
    row = LiteratureWatch.objects.get()
    assert (
        row.success == prior.success
        and row.last["error"] == "Timed out"
        and row.digest == prior.digest
    )
    assert row.next_run > timezone.now()


@pytest.mark.parametrize("change", ["member", "policy", "disabled", "project", "pause"])
def test_lab_recheck_before_fetch(client, project, monkeypatch, change):
    p, path = project
    lab = Lab.objects.create(owner=p.owner, name="Research")
    p.lab = lab
    p.save()
    user = User.objects.create_user("editor")
    member = Membership.objects.create(user=user, role="reader", lab=lab)
    client.force_login(user)
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    assert post(client, path, **CREATE).status_code == 403
    member.role = "editor"
    member.save()
    assert post(client, path, **CREATE).status_code == 200
    assert edit(client, path, "remove").status_code == 403
    assert "fatigue" not in str(list(lab.events.values_list("detail", flat=True)))

    def revoke():
        if change == "policy":
            Lab.objects.filter(pk=lab.pk).update(search_policy={PUBMED: {"review": "NCBI"}})
        elif change == "disabled":
            User.objects.filter(pk=user.pk).update(is_active=False)
        elif change == "member":
            member.delete()
        elif change == "project":
            lab.restrictions.create(project_id=p.pk)
        else:
            assert edit(client, path, "pause").status_code == 200

    calls = fixture_network(monkeypatch, revoke)
    async_to_sync(watches.poll)()
    row = LiteratureWatch.objects.get()
    assert len(calls) == 1 and row.next_run is None and not row.digest
    if change == "policy":
        assert client.get(path).json()["policy"] is None
        assert post(client, path, **CREATE).status_code == 403


def test_window_and_digest_bounds(client, project):
    _, path = project
    post(client, path, **CREATE)
    LiteratureWatch.objects.update(
        success=timezone.now() - timedelta(days=90),
        delivered=30,
        digest=[{"source": {"key": str(i)}} for i in range(30)],
        seen=[str(i) for i in range(500)],
    )
    watch = watches.claim()
    first, last = watches.window(watch)
    assert first == watch.success.date() - timedelta(days=1)
    assert (last - first).days == 8
    watches.finish(watch, {"count": 2}, [{"key": "A"}, {"key": "B"}])
    row = LiteratureWatch.objects.get()
    assert (
        row.seen[:2] == ["A", "B"]
        and len(row.seen) == 500
        and len(row.digest) == row.delivered == 32
    )
    assert row.through == last and row.last["catchingUp"]
    assert timedelta(minutes=14) < row.next_run - timezone.now() <= timedelta(minutes=15)
    LiteratureWatch.objects.update(next_run=timezone.now())
    next_check = watches.claim()
    assert watches.window(next_check) == (last - timedelta(days=1), last + timedelta(days=7))
    watches.finish(next_check, {"failure": "timeout"}, [])
    assert LiteratureWatch.objects.get().through == last


@pytest.mark.parametrize("scenario", ["complete", "malformed", "revoked", "retry"])
def test_bounded_pages_are_one_check(client, project, monkeypatch, scenario):
    _, path = project
    route = client.get(path).json()["route"]
    assert (route["limit"], route["pageSize"], route["requestLimit"]) == (60, 6, 12)
    post(client, path, **CREATE)
    pages = []
    ids = [str(n) for n in range(1, 61)]

    async def send(self, request, **kw):
        params = request.url.params
        if "term" in params:
            assert params["retmax"] == "60" and not pages
            return httpx.Response(
                200, request=request, json={"esearchresult": {"count": "120", "idlist": ids}}
            )
        batch = params["id"].split(",")
        pages.append(batch)
        if scenario == "revoked" and len(pages) == 1:
            await LiteratureWatch.objects.aupdate(policy="revoked")
        if len(pages) == 2:
            if scenario == "malformed":
                return httpx.Response(200, request=request, content=b"broken")
            if scenario == "retry":
                return httpx.Response(503, request=request)
        entries = "".join(
            f"<PubmedArticle><MedlineCitation><PMID>{pid}</PMID><Article><ArticleTitle>Study {pid}</ArticleTitle><Abstract><AbstractText>Fictional cohort.</AbstractText></Abstract></Article></MedlineCitation></PubmedArticle>"
            for pid in reversed(batch)
        )
        return httpx.Response(
            200, request=request, content=f"<PubmedArticleSet>{entries}</PubmedArticleSet>".encode()
        )

    async def pace():
        pass

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr("solvio.ncbi.pace", pace)
    async_to_sync(watches.poll)()
    row = LiteratureWatch.objects.get()
    if scenario in ("malformed", "revoked"):
        assert not row.digest and not row.through and not row.success and not row.delivered
        if scenario == "revoked":
            assert len(pages) == 1 and row.next_run is None
        else:
            assert len(pages) == 2 and row.last["failure"] == "invalid_response"
        return
    if scenario == "retry":
        assert pages.pop(1) == pages[1] and row.last["retries"] == 1
    assert pages == [ids[i : i + 6] for i in range(0, 60, 6)]
    assert [r["source"]["key"] for r in row.digest] == ["PMID " + pid for pid in ids]
    assert row.last["checked"] == row.delivered == 60 and row.last["count"] == 120
    assert row.last["pages"] == 10 and row.last["requests"] == (12 if scenario == "retry" else 11)


def test_previous_policy_needs_fresh_consent(client, project, monkeypatch):
    _, path = project
    calls = fixture_network(monkeypatch)
    post(client, path, **CREATE)
    LiteratureWatch.objects.update(policy="old")
    assert client.get(path).json()["items"][0]["needsApproval"]
    async_to_sync(watches.poll)()
    assert not calls and LiteratureWatch.objects.get().next_run is None
    assert edit(client, path, "resume", approved=True, policy="old").status_code == 403
    assert edit(client, path, "resume", approved=True, policy=watches.POLICY).status_code == 200
    async_to_sync(watches.poll)()
    assert len(calls) == 2


def test_shared_watch_private_receipts_and_stale_bell(client, project):
    p, path = project
    lab = Lab.objects.create(owner=p.owner, name="Outcomes")
    p.lab = lab
    p.save()
    reader = Client()
    user = User.objects.create_user("reader")
    Membership.objects.create(user=user, role="reader", lab=lab)
    reader.force_login(user)
    for browser in (client, reader):
        browser.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    post(client, path, **CREATE)
    watches.finish(watches.claim(), {"count": 1}, [{"key": "PMID 23"}])
    inbox = "/api/notifications"
    (item,) = reader.get(inbox).json()["items"]
    assert item["matches"] == 1 and item["title"] == p.title and "fatigue" not in str(item)
    assert reader.get("/api/workspace").json()["unread"] == 1
    assert reader.get("/api/runs/open").json()["unread"] == 1
    assert edit(reader, path, "read").status_code == 200
    assert reader.get(inbox).json()["unread"] == 0
    assert client.get(inbox).json()["unread"] == 1
    LiteratureWatch.objects.update(next_run=timezone.now())
    watches.finish(watches.claim(), {"count": 1}, [{"key": "PMID 24"}])
    receipt = {key: item[key] for key in ("id", "status", "delivered")}
    assert post(reader, inbox + "/read", items=[receipt]).json()["unread"] == 1
    assert post(client, inbox + "/read", items=[receipt]).json()["unread"] == 1
    assert client.get(inbox).json()["items"][0]["matches"] == 2
    assert reader.get(inbox).json()["items"][0]["matches"] == 1
    receipt["delivered"] = 2
    assert post(reader, inbox + "/read", items=[receipt]).json()["unread"] == 0
    assert client.get(path.removesuffix("/watches")).json()["watchUnread"] == 2
    assert post(client, inbox + "/read", items=[receipt | {"delivered": True}]).status_code == 400
    lab.restrictions.create(project_id=p.pk)
    assert reader.get(path).status_code == 404
    assert not reader.get(inbox).json()["items"]
    assert client.get(inbox).json()["unread"] == 1


def test_history_retains_gaps_without_double_counting_or_copying_sources(client, project):
    _, path = project
    post(client, path, **CREATE)
    assert client.get(path).json()["items"][0]["history"] == []
    assert edit(client, path, "export").status_code == 400
    first = watches.claim()
    trace = {
        "query": "fatigue AND survivorship",
        "count": 83,
        "checked": 60,
        "pages": 10,
        "kept": 59,
        "excludedPublications": 1,
        "excludedPmids": ["25"],
        "requests": 11,
    }
    watches.finish(first, trace, [{"key": "PMID 23", "excerpt": "Private abstract"}])
    watches.finish(first, {"count": 0}, [])
    partial = client.get(path).json()["items"][0]
    assert len(partial["history"]) == 1 and partial["history"][0]["status"] == "partial"
    for check in [
        {"error": "Timed out", "failure": "timeout", "kept": 0, "checked": 6, "requests": 2},
        {"count": 0, "checked": 0, "kept": 0},
        {"count": 1, "checked": 1, "kept": 1},
    ]:
        LiteratureWatch.objects.update(next_run=timezone.now())
        watches.finish(watches.claim(), check, [])
    assert (
        post(
            client, path, action="export", id=partial["id"], version=partial["version"]
        ).status_code
        == 409
    )
    current = client.get(path).json()["items"][0]
    assert current["unread"] == 1 and "previous" not in current["last"]
    exported = edit(client, path, "export")
    assert exported["Cache-Control"] == "no-store"
    checks = exported.json()["history"]
    assert checks == current["history"]
    assert [r["status"] for r in checks] == ["checked", "empty", "failed", "partial"]
    assert checks[2]["checked"] == 6 and "kept" not in checks[2] and "added" not in checks[2]
    assert checks[3]["query"] == trace["query"] and checks[3]["excludedPublications"] == 1
    assert checks[3]["from"] == watches.window(first)[0].isoformat()
    assert "Private abstract" not in str(checks) and "excludedPmids" not in str(checks)
    assert client.get(path).json()["items"][0] == current


def test_history_rollover_and_access_pause(client, project):
    _, path = project
    post(client, path, **CREATE)
    for i in range(watches.HISTORY_LIMIT + 2):
        LiteratureWatch.objects.update(next_run=timezone.now())
        watches.finish(watches.claim(), {"query": str(i), "count": 0}, [])
    LiteratureWatch.objects.update(next_run=timezone.now())
    watches.finish(watches.claim(), None, [])
    history = client.get(path).json()["items"][0]["history"]
    assert len(history) == watches.HISTORY_LIMIT
    assert history[0]["status"] == "paused" and "query" not in history[0]
    assert history[-1]["query"] == "3"
    assert all("previous" not in item for item in history)
    assert not LiteratureWatch.objects.get().next_run


def test_legacy_check_has_no_invented_counts_or_dates(client, project):
    _, path = project
    post(client, path, **CREATE)
    old = {
        "time": timezone.now().isoformat(),
        "count": 4,
        "limit": 6,
        "kept": 3,
        "query": "fatigue",
    }
    LiteratureWatch.objects.update(last=old)
    assert edit(client, path, "export").json()["history"] == [old | {"status": "unknown"}]
    LiteratureWatch.objects.update(last=old | {"count": 83})
    watches.finish(watches.claim(), {"count": 0}, [])
    assert edit(client, path, "export").json()["history"][1] == old | {
        "count": 83,
        "status": "partial",
    }


def test_lab_reader_export_requires_current_access_and_logs_only_metadata(client, project):
    p, path = project
    lab = Lab.objects.create(owner=p.owner, name="Research")
    p.lab = lab
    p.save()
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    post(client, path, **CREATE)
    watches.finish(watches.claim(), {"query": "fatigue", "count": 0}, [])
    user = User.objects.create_user("reader")
    Membership.objects.create(user=user, role="reader", lab=lab)
    client.force_login(user)
    row = client.get(path).json()["items"][0]
    payload = {"action": "export", "id": row["id"], "version": row["version"]}
    assert post(client, path, **payload).json()["history"] == row["history"]
    events = lab.events.filter(action="Project export prepared")
    event = events.get()
    assert (
        event.actor == "reader"
        and event.detail["records"] == 1
        and event.detail["format"] == "watch_csv"
    )
    assert "fatigue" not in str(event.detail)
    lab.restrictions.create(project_id=p.pk)
    assert post(client, path, **payload).status_code == 404
    assert events.count() == 1
