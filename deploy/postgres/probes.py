"""Integration probes for the private cluster created by verify.py."""

import base64
import hashlib
import io
import json
import os
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from asgiref.sync import async_to_sync
from django.conf import settings as config
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection, transaction
from django.test import Client, override_settings
from django.utils import timezone
from PIL import Image

from solvio import (
    dataset_copies,
    dataset_records,
    pdf_files,
    pipeline_review,
    recovered,
    study_lists,
    watches,
    worker,
)
from solvio.accounting import record_calls
from solvio.catalog import make_route, routes
from solvio.db_scope import bind_workspace
from solvio.management.commands.move_files import sees_everything
from solvio.meter import Meter
from solvio.models import (
    ArtifactRevision,
    Bookmark,
    CodeInput,
    CodeRun,
    Conversation,
    DatasetCopy,
    EvidenceTemplate,
    Lab,
    LabBudget,
    LabEvent,
    LabMethod,
    LabUsage,
    LibraryFile,
    LibraryFolder,
    LibraryPaper,
    LibraryUpload,
    LiteratureWatch,
    Membership,
    OIDCIdentity,
    OpenArticle,
    Paper,
    Preference,
    Project,
    PublicDataset,
    ScreeningConflictReview,
    ScreeningResolution,
    ScreeningRound,
    SharedChat,
    StudyList,
    StudyRecord,
    TrialAssessment,
    Turn,
    WatchRead,
)
from solvio.outbound import before_inference
from solvio.podman_limits import SLURM_LIMITS
from solvio.runtime import snapshot
from solvio.study_passages import FIELDS


def login(role):
    connection.close()
    connection.settings_dict["USER"] = role
    with connection.cursor() as cursor:
        cursor.execute("select current_user")
        assert cursor.fetchone()[0] == role


def connect(role):
    login(role)
    if role != "solvio_migrator":
        call_command("check_db_role", role.removeprefix("solvio_"))


def rejected_login(service):
    try:
        call_command("check_db_role", service)
    except CommandError:
        return
    raise AssertionError("Deployment check accepted an incorrect login")


def denied(operation):
    try:
        with transaction.atomic():
            operation()
    except DatabaseError as exc:
        if getattr(exc.__cause__, "sqlstate", None) != "42501":
            raise
    else:
        raise AssertionError("A restricted database operation succeeded")


def request(browser, path, method="post", **data):
    response = getattr(browser, method)("/api/" + path, data, content_type="application/json")
    assert response.status_code in (200, 201, 202), response.content[:160]
    return response.json()


def workspace(browser):
    return browser.get("/api/workspace").json()


@override_settings(DATASET_ACCESS={"iris": "review"})
def dataset_approval(browser):
    item = workspace(browser)["datasets"][0]
    spec = {"id": item["id"], "version": item["version"]}
    receipt = request(browser, "analysis/datasets/review", **spec)
    spec["approval"] = receipt["approval"]
    with patch("solvio.datasets.download", side_effect=OSError) as download:
        for status in (502, 409):
            result = browser.post(
                "/api/analysis/datasets/import", spec, content_type="application/json"
            )
            assert result.status_code == status, result.content[:160]
        download.assert_awaited_once()


def empty():
    assert not LiteratureWatch.objects.exists()
    assert not EvidenceTemplate.objects.exists()
    assert not ArtifactRevision.objects.exists()
    assert not Project.objects.exists()
    assert not Paper.objects.exists()
    assert not Bookmark.objects.exists()
    assert not Conversation.objects.exists()
    assert not Turn.objects.exists()
    assert not LabEvent.objects.exists()


def check_runs(reader, owner, lab, project, first, settings, people):
    thread = first["thread"]
    url = "conversations/" + thread
    session = reader.cookies[config.SESSION_COOKIE_NAME].value
    read = async_to_sync(snapshot)
    claim = async_to_sync(worker.claim)
    assert read(session, first["id"], True, lab)["answer"] == "Synthetic output"
    assert read(owner.cookies[config.SESSION_COOKIE_NAME].value, first["id"], True, lab) is None
    assert not read(session, first["id"], True)
    listing = reader.get("/api/runs", {"project": project}).json()
    assert listing["runs"][0]["id"] == first["id"] and listing["counts"]["complete"] == 1
    assert owner.get("/api/runs").json()["runs"] == []
    read_items = [{"id": first["id"], "status": "complete"}]
    assert request(owner, "notifications/read", items=read_items)["unread"] == 0
    assert reader.get("/api/notifications").json()["items"][0]["id"] == first["id"]
    assert request(reader, "notifications/read", items=read_items)["unread"] == 0
    with transaction.atomic():
        bind_workspace(people["reader"], lab)
        denied(lambda: Turn.objects.update(unread_since=None))
    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        assert not Conversation.objects.exists() and not Turn.objects.exists()
        assert LabEvent.objects.exists() and not LabEvent.objects.exclude(lab_id=lab).exists()
        denied(
            lambda: Conversation.objects.create(
                owner_id=people["reader"], lab_id=lab, title="Wrong"
            )
        )
        denied(lambda: Turn.objects.create(thread_id=thread, question="Denied", mode="chat"))
    with transaction.atomic():
        bind_workspace(people["reader"], lab)
        assert str(Conversation.objects.get().pk) == thread and Turn.objects.count() == 1
        assert not LabEvent.objects.exists()
        denied(lambda: Turn.objects.update(question="Changed"))
        denied(lambda: LabEvent.objects.create(lab_id=lab, actor="owner", action="Denied"))
        denied(lambda: Conversation.objects.update(owner_id=people["owner"]))
    request(reader, url, "patch", project=None)
    next_run = request(reader, "chat", mode="chat", question="Second", thread=thread)
    other_run = request(owner, "chat", mode="chat", question="Other")
    connect("solvio_worker")
    assert not Turn.objects.exists() and not Conversation.objects.exists()
    with connection.cursor() as cur:
        denied(lambda: cur.execute("SELECT token FROM solvio_job_lease"))
    one = claim()
    two = claim()
    assert claim() is None
    assert str(one.pk) == next_run["id"] and str(two.pk) == other_run["id"]
    assert one._lease != two._lease
    assert not Turn.objects.exists()
    with worker.job_scope(one):
        assert set(str(key) for key in Turn.objects.values_list("id", flat=True)) == {
            first["id"],
            next_run["id"],
        }
        assert Turn.objects.filter(pk=two.pk).update(answer="Wrong") == 0
        assert Turn.objects.filter(pk=first["id"]).update(answer="Wrong") == 0
    with worker.job_scope(two):
        assert Turn.objects.get().pk == two.pk
    with transaction.atomic(), connection.cursor() as cur:
        cur.execute("SELECT set_config('solvio.lease', %s, true)", [str(uuid4())])
        assert not Turn.objects.exists()
    assert async_to_sync(worker.active_jobs)({one.pk: one, two.pk: two}) == {one.pk, two.pk}
    connect("solvio_web")
    request(owner, "runs/" + other_run["id"] + "/stop")
    settings(action="project", project=project, visibility="selected", members=[])
    assert not read(session, next_run["id"], True, lab)
    assert not reader.get("/api/runs/open").json()["open"]
    assert not reader.get("/api/runs").json()["runs"]
    assert reader.get("/api/" + url).status_code == 404
    with transaction.atomic():
        bind_workspace(people["reader"], lab)
        assert not Conversation.objects.exists() and not Turn.objects.exists()
    connect("solvio_worker")
    for job in [one, two]:
        with worker.job_scope(job):
            assert not Turn.objects.exists()
        assert not async_to_sync(worker.update_job)(job, answer="Late result")
    connect("solvio_web")
    settings(action="project", project=project, visibility="lab", members=[])
    assert read(session, next_run["id"], True, lab)["status"] == "stopped"
    print(
        "Chat privacy, lab events, isolated claims, SSE, stop and moved history revocation passed"
    )

    timed = request(reader, "chat", mode="chat", question="Expiry", project=project)
    connect("solvio_worker")
    job = claim()
    assert str(job.pk) == timed["id"]
    connect("solvio_migrator")
    with connection.cursor() as cur:
        cur.execute(
            "UPDATE solvio_job_lease SET deadline=now()-interval '1 second' WHERE run_id=%s",
            [job.pk],
        )
        cur.execute(
            "UPDATE solvio_turn SET started=now()-interval '5 minutes' WHERE id=%s", [job.pk]
        )
    connect("solvio_worker")
    with worker.job_scope(job):
        assert not Turn.objects.exists()
    async_to_sync(worker.expire)()
    connect("solvio_web")
    assert read(session, timed["id"], True, lab)["status"] == "failed"
    policy_run = request(reader, "chat", mode="chat", question="Policy", project=project)
    settings(
        action="policy", models={}, catalogVersion=owner.get("/api/lab").json()["catalogVersion"]
    )
    assert read(session, policy_run["id"], True, lab)["status"] == "stopped"
    settings(
        action="policy",
        models={"default": []},
        catalogVersion=owner.get("/api/lab").json()["catalogVersion"],
    )
    search_run = request(reader, "chat", mode="papers", question="Search")
    connect("solvio_worker")
    job = claim()
    assert str(job.pk) == search_run["id"]
    connect("solvio_web")
    version = owner.get("/api/lab").json()["searchVersion"]
    settings(action="sources", access="selected", tools=[], dailyLimit=None, searchVersion=version)
    assert read(session, search_run["id"], True, lab)["status"] == "stopped"
    assert not workspace(reader)["tools"]
    connect("solvio_worker")
    assert not async_to_sync(worker.update_job)(job, answer="Late write")
    connect("solvio_web")
    print("Search policy revoked a private run and expired its lease")
    revoked = request(reader, "chat", mode="chat", question="Membership", project=project)
    settings(action="remove", username="reader")
    assert not read(session, revoked["id"], True, lab)
    settings(action="member", username="reader", role="reader")
    assert read(session, revoked["id"], True, lab)["status"] == "stopped"
    print("Lease expiry, model policy and membership changes passed")


def upgrade():
    research = Path("deploy/postgres/research.sql").read_text()
    login("solvio_web")
    rejected_login("web")
    guest = Client()
    prior = request(guest, "chat", mode="chat", question="Before upgrade")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        try:
            cursor.execute(research)
        except DatabaseError as exc:
            if getattr(exc.__cause__, "sqlstate", None) != "P0001":
                raise
            cursor.execute("ROLLBACK")
        else:
            raise AssertionError("Upgrade accepted a running job")
    login("solvio_web")
    request(guest, "runs/" + prior["id"] + "/stop")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(research)
    login("solvio_web")
    rejected_login("web")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/search.sql").read_text())
    login("solvio_web")
    rejected_login("web")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/usage.sql").read_text())
    login("solvio_web")
    rejected_login("web")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/budget.sql").read_text())
    login("solvio_web")
    rejected_login("web")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/retention.sql").read_text())
    login("solvio_web")
    rejected_login("web")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/holds.sql").read_text())
    login("solvio_web")
    rejected_login("web")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/checkpoints.sql").read_text())
    login("solvio_web")
    rejected_login("web")
    login("solvio_worker")
    rejected_login("worker")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/recovery.sql").read_text())
    login("solvio_web")
    rejected_login("web")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/notifications.sql").read_text())
    login("solvio_web")
    rejected_login("web")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/queue.sql").read_text())
    login("solvio_worker")
    rejected_login("worker")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/investigations.sql").read_text())
        cursor.execute(Path("deploy/postgres/analysis.sql").read_text())
        cursor.execute(Path("deploy/postgres/adaptive.sql").read_text())
        cursor.execute(Path("deploy/postgres/followup.sql").read_text())
        cursor.execute(Path("deploy/postgres/datasets.sql").read_text())
        cursor.execute(Path("deploy/postgres/library.sql").read_text())
        cursor.execute(Path("deploy/postgres/study_releases.sql").read_text())
        cursor.execute(Path("deploy/postgres/generated_code.sql").read_text())
        cursor.execute(Path("deploy/postgres/study_records.sql").read_text())
        cursor.execute(Path("deploy/postgres/file_spaces.sql").read_text())
        cursor.execute(Path("deploy/postgres/open_papers.sql").read_text())
        cursor.execute(Path("deploy/postgres/library_papers.sql").read_text())
        cursor.execute(Path("deploy/postgres/public_datasets.sql").read_text())
        cursor.execute(Path("deploy/postgres/artifacts.sql").read_text())
        cursor.execute(Path("deploy/postgres/evidence.sql").read_text())
        cursor.execute(Path("deploy/postgres/study_review.sql").read_text())
        cursor.execute(Path("deploy/postgres/screening.sql").read_text())
        cursor.execute(Path("deploy/postgres/branding.sql").read_text())
        cursor.execute(Path("deploy/postgres/templates.sql").read_text())
        cursor.execute(Path("deploy/postgres/watches.sql").read_text())
        cursor.execute(Path("deploy/postgres/watch_digests.sql").read_text())
    login("solvio_worker")
    rejected_login("worker")
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/reviewer.sql").read_text())
        cursor.execute(Path("deploy/postgres/screening_rounds.sql").read_text())
        cursor.execute(Path("deploy/postgres/project_collaboration.sql").read_text())
        cursor.execute(Path("deploy/postgres/screening_batches.sql").read_text())
        cursor.execute(Path("deploy/postgres/cohort_assessments.sql").read_text())
        cursor.execute(Path("deploy/postgres/screening_conflicts.sql").read_text())
        cursor.execute(Path("deploy/postgres/multi_step.sql").read_text())
        cursor.execute(Path("deploy/postgres/trial_assessments.sql").read_text())
        cursor.execute(Path("deploy/postgres/execution_policy.sql").read_text())
        cursor.execute(Path("deploy/postgres/runner_events.sql").read_text())
    connect("solvio_web")
    assert workspace(guest)["threads"][0]["id"] == prior["thread"]
    assert (
        guest.get("/api/conversations/" + prior["thread"]).json()["turns"][0]["status"] == "stopped"
    )
    request(guest, "account/logout")
    print("Upgrade refused an active queue and preserved an existing chat")


def generated_code(guest):
    """The profile allows deletions that look for generated code, and nothing else."""
    assert not workspace(guest)["generatedCode"]
    project = request(guest, "projects", title="Record")["id"]
    connect("solvio_migrator")
    author = User.objects.create_user("program-author")
    lab = Lab.objects.create(owner=author, name="Programs")
    CodeRun.objects.create(lab=lab, author=author, language="python", program="print()", plan={})
    Preference.objects.create(user=author, generated_code=False)
    StudyRecord.objects.create(owner=author, project_id=project)
    connect("solvio_web")
    for role in ("solvio_web", "solvio_worker"):
        connect(role)
        denied(lambda: list(CodeRun.objects.values("program", "output")))
        denied(lambda: list(CodeInput.objects.values("data")))
        denied(lambda: list(LabMethod.objects.values("program")))
        denied(lambda: list(Preference.objects.values("generated_code")))
        denied(lambda: Preference.objects.create(user_id=author.pk))
        denied(lambda: list(StudyRecord.objects.values("added")))
        denied(lambda: StudyRecord.objects.create(owner_id=author.pk, project_id=project))
    connect("solvio_web")
    # No row is visible, so these change nothing.
    assert not CodeRun.objects.values_list("id", flat=True)
    assert CodeRun.objects.update(turn=None) == 0
    assert not StudyRecord.objects.values_list("id", flat=True)
    connect("solvio_migrator")
    assert CodeRun.objects.filter(author=author).exists()
    lab.delete()
    author.delete()
    assert not StudyRecord.objects.exists()
    connect("solvio_web")
    # Deleting a project looks for its study records.
    assert guest.delete(f"/api/projects/{project}").status_code in (200, 204)
    print("Generated code stayed hidden while accounts and chats could be deleted")


def library_papers():
    """No PDF is read with this profile, and a file can still be deleted."""
    connect("solvio_worker")
    denied(lambda: LibraryPaper.objects.exists())
    assert pdf_files.next_paper() is None
    connect("solvio_web")
    denied(lambda: LibraryPaper.objects.create(version_id=uuid4()))
    denied(lambda: LibraryPaper.objects.update(state="waiting"))
    assert not LibraryPaper.objects.exists()
    print("Text of PDFs stayed out of the database")


def public_datasets(guest):
    """The web service asks for a study, the worker stores it, and nothing is saved to Files."""
    now = timezone.now()
    record = dict(fetched=now, content={"title": "Example"})
    connect("solvio_web")
    denied(lambda: PublicDataset.objects.create(accession="GSE1", **record))
    PublicDataset.objects.create(accession="GSE1", asked=now)
    denied(lambda: PublicDataset.objects.update(**record))
    denied(lambda: PublicDataset.objects.all().delete())
    denied(lambda: DatasetCopy.objects.create(accession="GSE1", uploader=1, folder="a"))
    assert guest.get("/api/public-datasets/GSE1").status_code == 403
    connect("solvio_worker")
    denied(lambda: DatasetCopy.objects.exists())
    assert dataset_records.claim() == "GSE1"
    dataset_records.keep("GSE1", {"title": "Example", "facts": [], "samples": []})
    # The worker has nothing to save, and this must not stop it.
    async_to_sync(dataset_copies.poll)()
    connect("solvio_web")
    assert PublicDataset.objects.get().content["title"] == "Example"
    assert PublicDataset.objects.update(used=now) == 1
    connect("solvio_worker")
    assert PublicDataset.objects.all().delete()[0] == 1
    study_lists.store("CELLxGENE", [{"key": "a", "title": "Example"}])
    assert StudyList.objects.update(claimed=None) == 1
    connect("solvio_web")
    assert not DatasetCopy.objects.exists()
    assert study_lists.stored("CELLxGENE")[1]["a"]["title"] == "Example"
    assert StudyList.objects.update(used=now) == 1
    denied(lambda: StudyList.objects.update(content=[]))
    denied(lambda: StudyList.objects.create(kind="cBioPortal"))
    denied(lambda: StudyList.objects.all().delete())
    print("Records of public studies were stored by the worker and only read by the web service")


def study_lookup(owner):
    """A signed-in person can look a study up, and is told that it can't be saved."""
    asked = owner.get("/api/public-datasets/GSE2")
    assert asked.json() == {"state": "reading"}, asked.content[:160]
    listed = owner.get("/api/public-datasets/copies")
    assert listed.json() == {"copies": [], "saved": []}, listed.content[:160]
    refused = owner.post(
        "/api/public-datasets/copies", json.dumps({"accession": "GSE2"}), "application/json"
    )
    assert refused.status_code == 403, refused.content[:160]
    print("A public study could be looked up but not saved to Files")


def open_papers():
    """The worker keeps public texts. The web service reads them and marks their use."""
    now = timezone.now()
    row = dict(pmcid="PMC1", service="NCBI", fetched=now, used=now, content={"version": 1})
    connect("solvio_web")
    denied(lambda: OpenArticle.objects.create(**row))
    connect("solvio_worker")
    OpenArticle.objects.create(**row)
    connect("solvio_web")
    assert OpenArticle.objects.get().service == "NCBI"
    assert OpenArticle.objects.update(used=now) == 1
    denied(lambda: OpenArticle.objects.update(content={}))
    denied(lambda: OpenArticle.objects.all().delete())
    connect("solvio_worker")
    assert OpenArticle.objects.all().delete()[0] == 1
    connect("solvio_web")
    print("Texts of open papers were stored by the worker and only read by the web service")


def paper_tables(browser):
    """A comparison is filled in by the restricted worker. Later changes are refused."""
    first = request(browser, "chat", mode="chat", question="Calls")
    connect("solvio_migrator")
    sources = [
        dict(
            key=f"PMID {n}",
            title=f"Paper {n}",
            url=f"https://pubmed.ncbi.nlm.nih.gov/{n}/",
            kind="PubMed",
            authors="Smith J",
            detail="Journal, 2024",
            excerpt="We called 412 people.",
        )
        for n in (1, 2)
    ]
    Turn.objects.filter(pk=first["id"]).update(status="complete", answer="[1]", sources=sources)
    connect("solvio_web")
    made = request(
        browser,
        "papers/comparisons",
        question="Do calls help?",
        route="default",
        modelVersion=routes()["default"].fingerprint,
        thread=first["thread"],
        papers=[dict(turn=first["id"], source=n) for n in (1, 2)],
        fields=["How many people took part?"],
    )
    connect("solvio_worker")
    job = async_to_sync(worker.claim)()
    assert str(job.pk) == made["id"]

    async def answers(system, messages, *, stage, **options):
        cell = dict(column="f1", value="412 people", evidence=[dict(p="P1", quote="412 people")])
        yield json.dumps(dict(cells=[cell]))

    with patch("solvio.papers.generate", answers):
        async_to_sync(worker.execute)(job)
    connect("solvio_web")
    turn = request(browser, "conversations/" + first["thread"], method="get")["turns"][-1]
    table = turn["plan"]["comparison"]
    assert turn["status"] == "complete", turn["notice"]
    assert [table["cells"][n]["f1"]["value"] for n in "12"] == ["412 people"] * 2
    change = browser.post(
        "/api/papers/comparisons/" + made["id"],
        dict(cell="1:f1", checked=True),
        content_type="application/json",
    )
    assert change.status_code == 403
    assert browser.delete("/api/conversations/" + first["thread"]).status_code in (200, 204)
    print("A table of papers was filled in by the restricted worker")


def lab_files(owner, editor, reader, outsider, lab, root):
    """Files for the whole lab, folders and restoring, under the database's own rules."""

    def add(client, name):
        form = {"file": SimpleUploadedFile(name, b"x,y\n1,2"), "project": "lab", "folder": "Base/A"}
        return client.post("/api/files", form)

    mine = add(editor, "editor.csv").json()["files"][0]
    files = {f["name"]: f for f in add(owner, "owner.csv").json()["files"]}
    assert add(reader, "reader.csv").status_code == 403
    seen = reader.get("/api/files").json()
    assert seen["files"][0]["mention"] == "@lab/Base/A/editor.csv"
    assert [f["path"] for f in seen["folders"]] == ["Base", "Base/A"]
    assert not outsider.get("/api/files").json()["files"]
    other = files["owner.csv"]
    refused = editor.delete(
        "/api/files/" + other["id"],
        json.dumps({"previous": other["versions"][0]["id"]}),
        "application/json",
    )
    assert refused.status_code == 403
    moved = {"project": "lab", "path": "Base", "to": "First"}
    renamed = editor.patch("/api/files/folders", json.dumps(moved), "application/json")
    assert renamed.status_code == 200, renamed.content[:160]
    version = mine["versions"][0]["id"]
    request(editor, "files/" + mine["id"], "delete", previous=version)
    assert reader.get("/api/files/versions/" + version).status_code == 404
    request(editor, "files/deleted/" + mine["id"])
    assert reader.get("/api/files/versions/" + version).status_code == 200
    request(editor, "files/" + mine["id"], "delete", previous=version)
    request(editor, "files/deleted/" + mine["id"], "delete")
    assert len(list(Path(root).rglob("*.csv"))) == 1
    people = dict(User.objects.values_list("username", "id"))
    # The database refuses what the application would never ask for.
    with transaction.atomic():
        bind_workspace(people["reader"], lab)
        assert LibraryFile.objects.count() == 1
        assert LibraryFile.objects.update(folder="") == 0
        assert LibraryFolder.objects.all().delete()[0] == 0
        denied(lambda: LibraryFolder.objects.create(lab_id=lab, path="Reader"))
    with transaction.atomic():
        bind_workspace(people["editor"], lab)
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM solvio_libraryversion")
            assert cursor.rowcount == 0
        denied(lambda: LibraryFile.objects.create(owner_id=people["owner"], name="a.csv"))
        denied(lambda: LibraryFile.objects.update(owner_id=people["editor"]))
    with transaction.atomic():
        bind_workspace(people["owner"])
        assert not LibraryFile.objects.exists() and not LibraryFolder.objects.exists()
    request(owner, "files/" + other["id"], "delete", previous=other["versions"][0]["id"])
    request(owner, "files/deleted/" + other["id"], "delete")
    # A PDF is a file like any other, but nothing reads it here.
    (paper,) = add(owner, "paper.pdf").json()["files"]
    assert "paper" not in paper and not LibraryPaper.objects.exists()
    request(owner, "files/" + paper["id"], "delete", previous=paper["versions"][0]["id"])
    request(owner, "files/deleted/" + paper["id"], "delete")
    print("Lab files, folders and restoring passed role checks")


def large_uploads(owner, editor, reader, outsider, lab, root):
    """Uploads in parts, under the database's own rules."""

    def start(client):
        return client.post(
            "/api/files/uploads",
            json.dumps({"name": "large.csv", "size": 7, "modified": 1, "project": "lab"}),
            "application/json",
        )

    assert start(reader).status_code == 403
    first = start(editor)
    assert first.status_code == 200, first.content[:160]
    path = "/api/files/uploads/" + first.json()["id"]
    # Its size counts for everyone in the lab, but nobody else can continue it.
    assert owner.get("/api/files").json()["used"] == [{"project": None, "size": 7}]
    assert not outsider.get("/api/files").json()["used"]
    assert owner.put(path + "/1", b"x,y\n1,2", "application/octet-stream").status_code == 404
    sent = editor.put(path + "/1", b"x,y\n1,2", "application/octet-stream")
    assert sent.status_code == 200, sent.content[:160]
    people = dict(User.objects.values_list("username", "id"))
    with transaction.atomic():
        bind_workspace(people["reader"], lab)
        assert LibraryUpload.objects.count() == 1
        assert LibraryUpload.objects.all()._raw_delete("default") == 0
        denied(lambda: LibraryUpload.objects.update(name="other.csv"))
    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        denied(lambda: LibraryUpload.objects.update(checked=1))
    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        # An upload moves with its folder, also if somebody else renames that.
        assert LibraryUpload.objects.update(folder="Moved") == 1
    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        assert LibraryUpload.objects.update(folder="") == 1
    with transaction.atomic():
        bind_workspace(people["other"])
        assert not LibraryUpload.objects.exists()
    done = editor.post(path, "{}", "application/json")
    assert done.status_code == 200, done.content[:160]
    file = done.json()["files"][0]
    assert file["columns"] == ["x", "y"] and not done.json()["uploads"]
    request(owner, "files/" + file["id"], "delete", previous=file["versions"][0]["id"])
    request(owner, "files/deleted/" + file["id"], "delete")
    # Moving files with this account would miss most of them, so the command refuses.
    assert not sees_everything()
    # The owner can clear an upload that somebody abandoned.
    assert start(editor).status_code == 200
    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        assert LibraryUpload.objects.all().delete()[0]
    assert not list(Path(root).rglob("*.csv"))
    print("Large uploads passed role checks")


def trial_review(guest):
    item = request(
        guest, "chat", mode="investigation", traceTrial=True, question="Compare endpoints"
    )
    connect("solvio_worker")
    denied(lambda: TrialAssessment.objects.exists())

    async def fixture(turn, *args, **kwargs):
        turn.status = "complete"
        turn.plan.update(
            checkpoint="approved", registration={"id": "NCT12345678", "citations": [1]}
        )
        turn.sources = [
            dict(
                kind="PubMed", key="PMID 1", excerpt="The primary outcome was fatigue. NCT12345678"
            ),
            dict(kind="ClinicalTrials.gov", key="NCT12345678", excerpt="Fatigue"),
        ]
        turn.searches = [dict(focus="Trial registration", citations=[2])]
        yield turn

    with patch.object(worker, "run", fixture):
        async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    connect("solvio_web")
    path = "/api/conversations/" + item["thread"]
    saved = guest.get(path).json()["turns"][0]["trialComparison"]
    request(
        guest,
        "runs/" + item["id"] + "/trial-review",
        version=saved["version"],
        paper=1,
        endpoint=1,
        revision=0,
        study="uncertain",
        measure="unclear",
        timing="unclear",
        primary=1,
        window=None,
        rationale="No structured time frame",
    )
    assert guest.get(path).json()["turns"][0]["trialComparison"]["reviews"][0]["revision"] == 1
    assert not TrialAssessment.objects.exists()
    assert guest.delete(path).status_code == 200
    print("Private trial assessments passed worker isolation, scoped read and deletion checks")


def workflow_review():
    """Check the same preview and single decision with the restricted web and worker roles."""
    connect("solvio_web")
    # Use a distinct loopback client so earlier probes do not consume this test's request budget.
    browser = Client(REMOTE_ADDR="::1")
    request(
        browser,
        "account/register",
        username="workflow-editor",
        password="Example-test-password-0945",
    )
    browser.defaults["HTTP_X_SOLVIO_LAB"] = request(browser, "labs", name="Workflow review")["id"]
    project = request(browser, "projects", title="Pilot")["id"]
    data = dict(mode="chat", question="/pipeline", project=project)
    draft = request(browser, "chat", **data, pipeline={"action": "preview"})
    connect("solvio_worker")
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    connect("solvio_web")
    data.update(
        thread=draft["thread"],
        pipeline={
            "action": "approve",
            "proposal": draft["id"],
            "digest": draft["pipelineReview"]["digest"],
        },
    )
    request(browser, "chat", **data)
    connect("solvio_worker")
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    connect("solvio_web")
    turns = browser.get("/api/conversations/" + draft["thread"]).json()["turns"]
    assert [t["plan"]["pipelineReview"]["action"] for t in turns] == ["preview", "approve"]
    assert all(t["status"] == "complete" and not t["usage"] for t in turns)
    assert browser.post("/api/chat", data, content_type="application/json").status_code == 409
    print("Workflow approval stayed in the original lab chat and rejected a duplicate decision")

    browser.defaults.pop("HTTP_X_SOLVIO_LAB")
    browser.defaults["HTTP_HOST"] = "localhost"
    account = User.objects.get(username="workflow-editor")
    profile = pipeline_review.Profile(
        instance=uuid4().hex,
        digest=pipeline_review.fingerprint(pipeline_review.manifest()),
        architecture="aarch64",
        image="1" * 64,
        workflow="2" * 64,
        reference="3" * 64,
        limits=SLURM_LIMITS,
    )

    def step(action, **kwargs):
        response = request(
            browser, "chat", mode="chat", question="/pipeline", pipeline=action, **kwargs
        )
        connect("solvio_worker")
        async_to_sync(worker.execute)(async_to_sync(worker.claim)())
        connect("solvio_web")
        return response

    with (
        override_settings(NEXTFLOW_PILOT_USER_ID=str(account.pk), ALLOWED_HOSTS=["localhost"]),
        patch.object(pipeline_review, "offer", return_value=profile),
        patch.object(pipeline_review, "dispatch", side_effect=ValueError) as dispatch,
    ):
        preview = step({"action": "preview"})
        thread = preview["thread"]
        approval = step(
            {"action": "approve", "proposal": preview["id"], "digest": profile.digest},
            thread=thread,
        )
        step(
            {
                "action": "launch",
                "approval": approval["id"],
                "digest": profile.digest,
                "profile": approval["pipelineReview"]["profile"],
            },
            thread=thread,
        )
        dispatch.assert_awaited_once()
        turns = browser.get("/api/conversations/" + thread).json()["turns"]
        assert [t["status"] for t in turns] == ["complete", "complete", "failed"]
        assert "result" not in turns[-1]["plan"]["pipelineReview"]
    print(
        "Personal launch checked the account ID under the worker lease and recorded runner failure"
    )


def linked_figure():
    """Opt in only after exercising the default profile with no artifact access."""
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/recovered_figures.sql").read_text())
    connect("solvio_web")
    browser = Client(REMOTE_ADDR="192.0.2.17")
    request(
        browser, "account/register", username="figure-owner", password="Example-test-password-0945"
    )
    project = request(browser, "projects", title="Synthetic outcomes")["id"]
    actor = User.objects.get(username="figure-owner")
    with transaction.atomic():
        bind_workspace(actor.pk)
        destination = Project.objects.get(pk=project)
        for _ in range(2):
            report = {
                "scheduler": {"runId": uuid4().hex},
                "summary": {"included": 14, "excluded": 2},
                "counts": [3, 6, 4, 1],
            }
            item = recovered.build(destination, report, b"synthetic fixture", "a" * 64)
            item.save(force_insert=True)
    link = {"artifact": str(item.pk), "manifest": "a" * 64}
    saved = request(
        browser, "chat", mode="chat", project=project, question="Review", recoveredRef=link
    )
    connect("solvio_worker")
    assert not ArtifactRevision.objects.exists()
    claimed = async_to_sync(worker.claim)()
    assert str(claimed.pk) == saved["id"]
    with worker.job_scope(claimed):
        assert ArtifactRevision.objects.values_list("id", flat=True).get() == item.pk
        denied(lambda: list(ArtifactRevision.objects.values("table")))
    async_to_sync(worker.execute)(claimed)
    with worker.job_scope(claimed):
        assert not ArtifactRevision.objects.exists()
    connect("solvio_web")
    follow = request(
        browser,
        "chat",
        mode="chat",
        project=project,
        thread=saved["thread"],
        question="How many?",
        analysisRef=saved["id"],
    )
    connect("solvio_worker")
    job = async_to_sync(worker.claim)()
    assert str(job.pk) == follow["id"]

    async def answer(system, messages, **kwargs):
        assert json.loads(messages[-1]["content"])["recoveredAnalysis"]["included"] == 14
        yield "14 synthetic scores."

    with patch("solvio.agent.generate", answer):
        async_to_sync(worker.execute)(job)
    connect("solvio_web")
    turns = browser.get("/api/conversations/" + saved["thread"]).json()["turns"]
    assert turns[-1]["answer"] == "14 synthetic scores."
    print("Leased figure access exposed only the selected result and ended on completion")
    from solvio import expression_results

    def complete_job(response):
        connect("solvio_worker")
        claimed = async_to_sync(worker.claim)()
        assert str(claimed.pk) == response["id"]
        async_to_sync(worker.execute)(claimed)
        connect("solvio_web")

    source = request(
        browser,
        "chat",
        mode="chat",
        project=project,
        question="Example",
        expressionResult={"comparison": "forward", "digest": expression_results.DIGEST},
    )
    complete_job(source)
    path = f"projects/{project}/artifacts"
    artifact = request(browser, path, kind="pipelineResult", turn=source["id"])["id"]
    result = request(browser, path + "/" + artifact, method="get")
    link = {"kind": "expression", "artifact": artifact, "manifest": result["manifest"]}
    payload = dict(question="Link", mode="chat", project=project, recoveredRef=link)
    assert browser.post("/api/chat", payload, content_type="application/json").status_code == 409
    connect("solvio_migrator")
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/expression_results.sql").read_text())
        cursor.execute(Path("deploy/postgres/pipeline_execution.sql").read_text())
        cursor.execute(Path("deploy/postgres/pipeline_recovery.sql").read_text())
        cursor.execute(Path("deploy/postgres/measurement_inputs.sql").read_text())
    connect("solvio_web")
    from solvio import project_measurements as measurements

    with override_settings(
        MEASUREMENT_USER_ID=str(actor.pk),
        MEASUREMENT_LAB_ID="",
        ALLOWED_HOSTS=["localhost", "testserver"],
    ):
        # Give this group of local workflow probes its own loopback request budget.
        local = Client(HTTP_HOST="localhost", REMOTE_ADDR="::1")
        local.cookies = browser.cookies
        keys = [
            request(
                local,
                path,
                kind="measurement",
                title="Scores",
                data={"values": [1, i], "column": "Score", "unit": "points"},
            )["id"]
            for i in (2, 3)
        ]
        offer = measurements.Offer(
            instance="a" * 32, reference="b" * 64, image="c" * 64, digest=measurements.method()
        )
        with patch.object(measurements, "offer", return_value=offer):
            preview = request(
                local,
                "chat",
                question="/workflow",
                mode="chat",
                project=project,
                pipeline={"action": "measure", "artifact": keys[1]},
            )
            complete_job(preview)
            run = request(
                local,
                "chat",
                question="Approve",
                mode="chat",
                project=project,
                thread=preview["thread"],
                pipeline={
                    "action": "runMean",
                    "after": preview["id"],
                    "digest": preview["pipelineReview"]["digest"],
                },
            )
        connect("solvio_worker")
        job = async_to_sync(worker.claim)()
        assert str(job.pk) == run["id"]
        with worker.job_scope(job):
            assert str(ArtifactRevision.objects.values_list("id", flat=True).get()) == keys[1]
            denied(lambda: list(ArtifactRevision.objects.values("table")))

        async def estimate(review, data, update):
            png = io.BytesIO()
            Image.new("RGB", (1800, 900)).save(png, format="PNG")
            assert data.values in ([1, 3], [1, 2])
            return {
                "tasks": 2,
                "estimate": sum(data.values) / 2,
                "interval95": data.values,
                "included": 2,
                "excluded": 0,
                "session": str(uuid4()),
                "input": review["spec"]["input"],
                "profile": offer.verify(offer.digest),
                "sha256": hashlib.sha256(png.getvalue()).hexdigest(),
                "histogram": base64.b64encode(png.getvalue()).decode(),
            }

        with patch.object(measurements, "dispatch", estimate):
            async_to_sync(worker.execute)(job)
        with worker.job_scope(job):
            assert not ArtifactRevision.objects.exists()
        connect("solvio_web")
        observed = request(local, "conversations/" + preview["thread"], method="get")["turns"][-1]
        assert observed["status"] == "complete", observed["notice"]
        assert observed["plan"]["pipelineReview"]["result"]["estimate"] == 2
        print("Project measurements exposed only the approved column for one leased run")

        def approve_input(key):
            next_plan = request(
                local,
                "chat",
                question="/workflow",
                mode="chat",
                project=project,
                pipeline={"action": "measure", "artifact": key},
            )
            complete_job(next_plan)
            complete_job(
                request(
                    local,
                    "chat",
                    question="Approve",
                    mode="chat",
                    project=project,
                    thread=next_plan["thread"],
                    pipeline={
                        "action": "runMean",
                        "after": next_plan["id"],
                        "digest": next_plan["pipelineReview"]["digest"],
                    },
                )
            )
            return next_plan

        with (
            patch.object(measurements, "offer", return_value=offer),
            patch.object(measurements, "dispatch", estimate),
        ):
            approve_input(keys[0])
        summaries = request(local, f"projects/{project}/measurements", method="get")["rows"]
        assert len(summaries) == 2 and all("histogram" not in row for row in summaries)
        comparison = request(
            local,
            "chat",
            mode="chat",
            project=project,
            question="Compare",
            pipeline={
                "action": "compareMeans",
                "confirmed": True,
                "missingReviewed": False,
                "selections": [
                    {"label": str(i), "checksum": row["checksum"], "run": row["run"]}
                    for i, row in enumerate(summaries)
                ],
            },
        )
        complete_job(comparison)
        turn = request(local, "conversations/" + comparison["thread"], method="get")["turns"][-1]
        assert turn["status"] == "complete" and len(turn["plan"]["pipelineReview"]["rows"]) == 2
        print("Verified comparison across private project chats without broadening worker access")
        paired = request(
            local,
            path,
            kind="measurement",
            title="Change",
            data={
                "baseline": "Initial",
                "followup": "Final",
                "confirmed": True,
                "pairs": [[5, 6], [2, 4]],
                "unit": "points",
            },
        )
        with (
            patch.object(measurements, "offer", return_value=offer),
            patch.object(measurements, "dispatch", estimate),
        ):
            approval = approve_input(paired["id"])
        assert approval["pipelineReview"]["spec"]["paired"]["baselineMean"] == 3.5
        summaries = request(local, f"projects/{project}/measurements", method="get")["rows"]
        assert (
            len(summaries) == 3
            and summaries[0]["estimate"] == 1.5
            and "pairs" not in str(summaries)
        )
        print("Approved paired workflow dispatched only within-participant changes")
        grid = request(
            local,
            path,
            kind="measurement",
            title="Visit series",
            data={
                "confirmed": True,
                "unit": "points",
                "outside": 0,
                "schedule": {"endpoint": "Score", "days": [0, 7, 14], "target": 14, "tolerance": 1},
                "tracks": [
                    [{"day": 0, "score": 2}, None, {"day": 14, "score": 3}],
                    [{"day": 0, "score": 4}, {"day": 8, "score": 4}, {"day": 15, "score": 6}],
                ],
            },
        )
        with (
            patch.object(measurements, "offer", return_value=offer),
            patch.object(measurements, "dispatch", estimate),
        ):
            approval = approve_input(grid["id"])
        assert approval["pipelineReview"]["spec"]["paired"]["longitudinal"]["complete"] == 1
        summaries = request(local, f"projects/{project}/measurements", method="get")["rows"]
        assert (
            len(summaries) == 4
            and summaries[0]["estimate"] == 1.5
            and "tracks" not in str(summaries)
        )
        print("Longitudinal summaries retained visit coverage without including participant tracks")
        visit_rows = request(local, f"projects/{project}/measurements?view=visits", method="get")[
            "rows"
        ]
        assert len(visit_rows) == 1 and visit_rows[0]["completeChanges"] == [None] * 3
        comparison = request(
            local,
            "chat",
            mode="chat",
            project=project,
            question="Compare visits",
            pipeline={
                "action": "compareVisits",
                "confirmed": True,
                "missingReviewed": True,
                "selections": [
                    {
                        "label": "Study A",
                        "run": visit_rows[0]["run"],
                        "checksum": visit_rows[0]["checksum"],
                    }
                ],
            },
        )
        complete_job(comparison)
        assert (
            request(local, "conversations/" + comparison["thread"], method="get")["turns"][-1][
                "status"
            ]
            == "complete"
        )
        print("Longitudinal sensitivity snapshot passed without a runner")
    saved = request(browser, "chat", **payload)
    complete_job(saved)
    follow = request(
        browser,
        "chat",
        mode="chat",
        project=project,
        thread=saved["thread"],
        question="Which gene?",
        analysisRef=saved["id"],
        analysisFocus=0,
    )
    connect("solvio_worker")
    assert not ArtifactRevision.objects.exists()
    claimed = async_to_sync(worker.claim)()
    assert str(claimed.pk) == follow["id"]
    with worker.job_scope(claimed):
        assert str(ArtifactRevision.objects.values_list("id", flat=True).get()) == artifact
        denied(lambda: list(ArtifactRevision.objects.values("table")))

    async def discuss(system, messages, **kwargs):
        data = json.loads(messages[-1]["content"])["recoveredAnalysis"]
        assert set(data) == {"name", "text", "chart", "selection"}
        assert data["selection"]["index"] == 0
        yield "One synthetic estimate."

    with patch("solvio.agent.generate", discuss):
        async_to_sync(worker.execute)(claimed)
    with worker.job_scope(claimed):
        assert not ArtifactRevision.objects.exists()
    connect("solvio_web")
    turns = browser.get("/api/conversations/" + saved["thread"]).json()["turns"]
    assert turns[-1]["answer"] == "One synthetic estimate."
    print("Project comparison isolated to the assigned worker with one selected gene")


def project_proposal():
    connect("solvio_web")
    browser = Client(REMOTE_ADDR="192.0.2.30")
    request(
        browser,
        "account/register",
        username="proposal-owner",
        password="Example-test-password-0945",
    )
    browser.defaults["HTTP_X_SOLVIO_LAB"] = request(browser, "labs", name="Proposal lab")["id"]
    with override_settings(LOCAL=Path(os.environ["SOLVIO_TEMP_CLUSTER"]), EXPRESSION_EXAMPLE=""):
        [profile] = browser.get("/api/lab").json()["pipelineReview"]["available"]
        key = profile["pin"]["fingerprint"]
        request(
            browser,
            "lab",
            "patch",
            revision=1,
            action="pipeline",
            decision="approve",
            fingerprint=key,
        )
        review_project = request(browser, "projects", title="Pipeline review")["id"]

        def review_step(action, **extra):
            response = request(
                browser,
                "chat",
                mode="chat",
                question="Review",
                project=review_project,
                pipeline=action,
                **extra,
            )
            connect("solvio_worker")
            claimed = async_to_sync(worker.claim)()
            assert str(claimed.pk) == response["id"]
            if action["action"] == "execute":
                try:
                    async_to_sync(worker.execute)(claimed)
                except RuntimeError as err:
                    assert str(err) == "observer interrupted"
                else:
                    raise AssertionError("Expected interrupted execution")
                connect("solvio_migrator")
                Turn.objects.filter(pk=claimed.pk).update(
                    started=timezone.now() - timedelta(minutes=5)
                )
                connect("solvio_worker")
                async_to_sync(worker.expire)()
                replacement = async_to_sync(worker.claim)()
                assert replacement.pk == claimed.pk and replacement.plan["pipelineRecovered"]
                assert not async_to_sync(worker.active_jobs)({"old": claimed})
                claimed = replacement
            async_to_sync(worker.execute)(claimed)
            connect("solvio_web")
            saved = browser.get("/api/conversations/" + response["thread"]).json()["turns"][-1]
            assert saved["status"] == "complete", saved["notice"]
            return response

        proposal = review_step({"action": "propose", "fingerprint": key})
        confirmation = review_step(
            {
                "action": "confirm",
                "proposal": proposal["id"],
                "digest": proposal["pipelineReview"]["digest"],
            },
            thread=proposal["thread"],
        )
        with patch(
            "solvio.pipeline_readiness.ENDPOINT",
            Path(os.environ["SOLVIO_TEMP_CLUSTER"]) / "absent.sock",
        ):
            checked = review_step(
                {
                    "action": "readiness",
                    "after": confirmation["id"],
                    "digest": proposal["pipelineReview"]["digest"],
                },
                thread=proposal["thread"],
            )
        saved = browser.get("/api/conversations/" + checked["thread"]).json()["turns"][-1]
        assert saved["plan"]["pipelineReview"]["readiness"]["status"] == "unavailable"
        from solvio import expression_results, pipeline_readiness

        async def inspect(spec, *, stage=False):
            return pipeline_readiness.receipt(
                "passed",
                profile=spec["fingerprint"],
                instance="1" * 64,
                **({"challenge": "2" * 64} if stage else {}),
            )

        launches = []

        async def messages(ticket):
            launches.append(ticket.run)
            yield {"completed": 4}
            raise RuntimeError("observer interrupted")

        async def follow(review):
            assert launches == [review["run"]]
            yield {"verifying": True}
            yield {
                "run": review["run"],
                "record": (expression_results.ROOT / "verified.json").read_text(),
            }

        with (
            override_settings(
                PROJECT_PIPELINE_LAB_ID=browser.defaults["HTTP_X_SOLVIO_LAB"],
                PROJECT_PIPELINE_USER_ID=str(browser.session["_auth_user_id"]),
            ),
            patch("solvio.pipeline_readiness.inspect", inspect),
            patch("solvio.pipeline_execution.messages", messages),
            patch("solvio.pipeline_execution.follow", follow),
        ):
            for action in ("readiness", "execute"):
                checked = review_step(
                    {
                        "action": action,
                        "after": checked["id"],
                        "digest": proposal["pipelineReview"]["digest"],
                    },
                    thread=proposal["thread"],
                )
            saved = browser.get("/api/conversations/" + checked["thread"]).json()["turns"][-1]
            assert len(saved["attachment"]["figure"]["genes"]) == 600
            assert saved["plan"]["pipelineReview"]["reconnected"] and len(launches) == 1
    print("Interrupted project job recovered under a new lease without resubmission")


def main():
    if not __debug__ or not os.getenv("SOLVIO_TEMP_CLUSTER"):
        raise RuntimeError("Use verify.py with assertions enabled.")
    with connection.cursor() as cursor:
        cursor.execute("SHOW data_directory")
        if not Path(cursor.fetchone()[0]).samefile(os.environ["SOLVIO_TEMP_CLUSTER"]):
            raise RuntimeError("Refusing to run outside the temporary cluster.")
    with connection.cursor() as cursor:
        cursor.execute("CREATE ROLE solvio_web LOGIN")
        cursor.execute("CREATE ROLE solvio_worker LOGIN")
        cursor.execute("CREATE ROLE solvio_migrator LOGIN")
        cursor.execute("ALTER SCHEMA public OWNER TO solvio_migrator")
    connect("solvio_migrator")
    call_command("migrate", interactive=False, verbosity=0)
    with connection.cursor() as cursor:
        cursor.execute(Path("deploy/postgres/workspace.sql").read_text())
    rejected_login("web")
    upgrade()
    connect("solvio_web")
    rejected_login("worker")
    guest = Client()
    generated_code(guest)
    open_papers()
    library_papers()
    public_datasets(guest)
    trial_review(guest)
    dataset_approval(guest)
    request(guest, "projects", title="Transient")
    assert len(workspace(guest)["projects"]) == 1
    request(guest, "account/logout")
    owner, editor, reader, outsider = [Client() for _ in range(4)]
    for browser, name in zip(
        [owner, editor, reader, outsider], ["owner", "editor", "reader", "other"], strict=True
    ):
        request(browser, "account/register", username=name, password="Example-test-password-0945")
    paper_tables(owner)
    study_lookup(owner)
    private = request(owner, "projects", title="Personal")["id"]
    request(owner, f"projects/{private}/papers", items=[{"title": "Private paper"}])
    second_lab = request(owner, "labs", name="Other lab")["id"]
    owner.defaults["HTTP_X_SOLVIO_LAB"] = second_lab
    request(owner, "lab", "patch", revision=1, action="budget", dailyUsd="7", reserveUsd="0.20")
    other_project = request(owner, "projects", title="Separate", restricted=True)["id"]
    owner.defaults.clear()
    lab = request(owner, "labs", name="Team")["id"]
    for browser in [owner, editor, reader]:
        browser.defaults["HTTP_X_SOLVIO_LAB"] = lab

    def settings(**data):
        return request(owner, "lab", "patch", revision=Lab.objects.get(pk=lab).revision, **data)

    for name in ("reader", "editor"):
        settings(action="member", username=name, role=name)
    with override_settings(LOCAL=Path(os.environ["SOLVIO_TEMP_CLUSTER"]), EXPRESSION_EXAMPLE=""):
        [profile] = owner.get("/api/lab").json()["pipelineReview"]["available"]
        key = profile["pin"]["fingerprint"]
        settings(action="pipeline", decision="approve", fingerprint=key)
        inventory = reader.get("/api/nfcore").json()["pipelines"]
        assert [
            p["labReview"]["fingerprint"]
            for p in inventory
            if p.get("labReview", {}).get("approved")
        ] == [key]
        settings(action="pipeline", decision="revoke", fingerprint=key)
        assert not Lab.objects.get(pk=lab).pipeline_policy
        assert (
            owner.get("/api/lab/activity").json()["events"][0]["detail"]["configuration"]
            == profile["pin"]
        )
    config.INPUT_USD_PER_MILLION = "1"
    config.OUTPUT_USD_PER_MILLION = "2"
    settings(action="budget", dailyUsd="1.00", reserveUsd="0.25")
    project = request(editor, "projects", title="Shared")["id"]
    with TemporaryDirectory() as root, override_settings(LIBRARY_BUCKET="", LIBRARY_ROOT=root):
        uploaded = editor.post(
            "/api/files",
            {"file": SimpleUploadedFile("data.csv", b"x,y\n1,2"), "project": project},
        )
        assert uploaded.status_code == 200, uploaded.content[:160]
        entry = uploaded.json()["files"][0]
        version = entry["versions"][0]["id"]
        url = "/api/files/versions/" + version
        assert reader.get(url).content == b"x,y\n1,2"
        assert outsider.get(url).status_code == 404
        request(editor, "files/" + entry["id"], "patch", previous=version, name="study.csv")
        request(owner, "files/" + entry["id"], "delete", previous=version)
        assert reader.get(url).status_code == 404
        request(owner, "files/deleted/" + entry["id"], "delete")
        assert not list(Path(root).rglob("*.csv"))
        lab_files(owner, editor, reader, outsider, lab, root)
        large_uploads(owner, editor, reader, outsider, lab, root)
        print("Shared file version passed role checks and object cleanup")
    path = f"projects/{project}"
    request(editor, path, "patch", revision=1, notes="Synthetic note")
    request(
        editor,
        path + "/papers",
        items=[{"title": "Shared paper", "abstract": "Synthetic evidence"}],
    )
    paper = reader.get("/api/" + path).json()["papers"][0]
    run = request(
        reader,
        "chat",
        project=project,
        mode="collection",
        papers=[paper["id"]],
        question="Summarize",
    )
    exported = request(reader, path + "/export", format="ris", papers=[paper["id"]])
    assert exported["references"][0]["title"] == "Shared paper"
    assert reader.get("/api/lab/activity").status_code == 404
    events = owner.get("/api/lab/activity", {"kind": "access", "project": project}).json()["events"]
    assert [e["action"] for e in events] == [
        "Project export prepared",
        "Run queued",
        "Project data served",
    ]
    assert all(e["actor"] == "reader" for e in events)
    assert "Synthetic" not in str(events)
    reviewed = request(
        editor,
        path + "/evidence",
        action="review",
        id=paper["id"],
        version=0,
        field="design",
        passage=None,
        status="missing",
        note="No design given",
    )
    assert reviewed["rows"][0]["version"] == 1
    cell = dict(action="review", id=paper["id"], field="population")
    awaiting = request(
        editor,
        path + "/evidence",
        **cell,
        stage="first",
        version=1,
        passage=1,
        status="verified",
        note="First review",
    )["rows"][0]
    assert awaiting["pairs"]["population"] == {"state": "pending", "canSecond": False}
    assert "First review" not in str(awaiting)
    disputed = request(
        owner,
        path + "/evidence",
        **cell,
        stage="second",
        version=2,
        passage=None,
        status="missing",
        note="No population reported",
    )["rows"][0]
    assert disputed["pairs"]["population"]["state"] == "disputed"
    resolved = request(
        owner,
        path + "/evidence",
        **cell,
        stage="resolve",
        version=3,
        passage=None,
        status="missing",
        note="The excerpt has no population details",
    )["rows"][0]
    assert resolved["pairs"]["population"]["state"] == "resolved"
    scheduled = request(
        editor,
        path + "/watches",
        action="create",
        terms=["oncology", "fatigue"],
        days=7,
        policy=watches.POLICY,
        approved=True,
    )
    assert "queued" in scheduled["message"]
    assert request(reader, path + "/watches", method="get")["items"][0]["terms"] == [
        "oncology",
        "fatigue",
    ]
    connect("solvio_worker")
    watch = watches.claim()
    assert watch and watches.permitted(watch)
    denied(lambda: LiteratureWatch.objects.update(terms=["changed"]))
    denied(lambda: WatchRead.objects.exists())
    watches.finish(watch, {"count": 12, "checked": 6}, [{"key": "PMID 23"}])
    assert not LiteratureWatch.objects.exists()
    connect("solvio_web")
    digest = request(reader, path + "/watches", method="get")["items"][0]
    assert digest["unread"] == 1
    exported = request(
        reader, path + "/watches", action="export", id=digest["id"], version=digest["version"]
    )
    assert exported["history"] == digest["history"]
    assert exported["history"][0]["status"] == "partial"
    request(reader, path + "/watches", action="read", id=digest["id"], version=digest["version"])
    assert request(reader, path + "/watches", method="get")["items"][0]["unread"] == 0
    assert request(owner, path + "/watches", method="get")["items"][0]["unread"] == 1
    request(
        owner, "notifications/read", items=[{"id": digest["id"], "status": "watch", "delivered": 1}]
    )
    catalog = path + "/evidence/templates"
    saved = request(
        editor,
        catalog,
        name="Retention",
        audience="lab",
        fields=[{"label": "Attrition", "question": "How many participants withdrew?"}],
    )
    assert request(reader, catalog, method="get")["templates"] == [saved]
    extended = request(
        editor,
        path + "/evidence",
        templateId=saved["id"],
        action="fields",
        papers=[{"id": paper["id"], "version": 4}],
        fields=[{"label": "Attrition", "question": "How many participants withdrew?"}],
    )["rows"][0]
    reopened = request(
        reader, path + "/evidence", action="export", papers=[{"id": paper["id"], "version": 5}]
    )["rows"][0]
    assert reopened["customFields"] == extended["customFields"]
    assert reopened["customFields"][0]["template"]["id"] == saved["id"]
    assert reopened["pairs"] == resolved["pairs"]
    request(reader, "bookmarks", key=paper["source"]["key"], turn=run["id"])
    assert len(workspace(reader)["bookmarks"]) == 1
    assert not workspace(editor)["bookmarks"]
    assert not workspace(outsider)["projects"]
    print("Web role passed guest cleanup, personal library, lab edits, reader chat and bookmarks")

    # These probes deliberately omit the ORM's normal workspace filters.
    people = dict(User.objects.values_list("username", "id"))
    with transaction.atomic():
        bind_workspace(people["editor"], lab)
        artifact = ArtifactRevision.objects.create(
            project_id=project,
            series=uuid4(),
            version=1,
            title="Test",
            operation="summary",
            rows=1,
            table=b"x\n1",
            report="{}",
            sha256="test",
            report_sha256="test",
        )
        assert ArtifactRevision.objects.all().delete()[0] == 0
        denied(lambda: ArtifactRevision.objects.update(title="changed"))
        assert EvidenceTemplate.objects.all().delete()[0] == 0
        denied(lambda: EvidenceTemplate.objects.update(name="changed"))
    empty()
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        pid = cursor.fetchone()
    with transaction.atomic():
        bind_workspace(people["owner"])
        assert str(Project.objects.get().pk) == private
        assert Paper.objects.count() == 1
        assert not Bookmark.objects.exists()
    empty()
    with transaction.atomic():
        bind_workspace(people["owner"], second_lab)
        assert str(Project.objects.get().pk) == other_project
        assert Paper.objects.count() == 0
    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        assert str(Project.objects.get().pk) == project
        assert not Bookmark.objects.exists()
        item = ScreeningRound.objects.create(
            project_id=project,
            origin=project,
            author=people["owner"],
            question="Synthetic screening",
            papers=[],
            first={},
        )
        denied(
            lambda: ScreeningResolution.objects.create(
                screening=item, resolver="owner", decisions={}
            )
        )
        original = Conversation.objects.create(
            owner_id=people["owner"], lab_id=lab, project_id=project, title="Private"
        )
        published = SharedChat.objects.create(
            project_id=project,
            thread=original,
            author=people["owner"],
            name="owner",
            title="Selected",
            entries=[],
            kinds=[],
        )
        assert (
            ScreeningRound.objects.filter(pk=item.pk).update(second={}, submitted=timezone.now())
            == 0
        )
    with transaction.atomic():
        bind_workspace(people["editor"], lab)
        assert (
            ScreeningRound.objects.filter(pk=item.pk).update(second={}, submitted=timezone.now())
            == 1
        )
        assert (
            ScreeningRound.objects.filter(pk=item.pk).update(second={}, submitted=timezone.now())
            == 0
        )
        denied(lambda: ScreeningRound.objects.update(first={}))
        ScreeningResolution.objects.create(screening=item, resolver="editor", decisions={})
        denied(lambda: ScreeningResolution.objects.update(decisions={}))
        denied(lambda: SharedChat.objects.update(title="Changed"))
        assert not Conversation.objects.filter(pk=original.pk).exists()
        assert SharedChat.objects.filter(pk=published.pk).delete()[0] == 0
    with transaction.atomic():
        bind_workspace(people["reader"], lab)
        assert not ScreeningRound.objects.exists()
        assert not ScreeningResolution.objects.exists()
        assert SharedChat.objects.get().pk == published.pk
        assert not Conversation.objects.filter(pk=original.pk).exists()
    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM solvio_conversation WHERE id=%s", [original.pk])
        assert not SharedChat.objects.exists()
    with transaction.atomic():
        bind_workspace(people["reader"], lab)
        assert str(Project.objects.get().pk) == project
        assert LiteratureWatch.objects.update(next_run=None) == 0
        assert WatchRead.objects.get().user_id == people["reader"]
        denied(lambda: WatchRead.objects.update(delivered=2))
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM solvio_literaturewatch")
            assert cursor.rowcount == 0
        assert ArtifactRevision.objects.get().pk == artifact.pk
        assert str(EvidenceTemplate.objects.get().pk) == saved["id"]
        denied(
            lambda: EvidenceTemplate.objects.create(project_id=project, name="Denied", fields=[])
        )
        assert ArtifactRevision.objects.all().delete()[0] == 0
        assert Paper.objects.count() == Bookmark.objects.count() == 1
        assert Project.objects.update(notes="denied") == 0
        assert Paper.objects.update(extraction={}) == 0
        denied(lambda: Paper.objects.update(source={}))
        assert Paper.objects.all().delete()[0] == 0
        denied(lambda: Project.objects.create(owner_id=people["owner"], lab_id=lab, title="Denied"))
        denied(lambda: Paper.objects.create(project_id=project, source={}, fingerprint="denied"))
        denied(
            lambda: Bookmark.objects.create(
                owner_id=people["editor"], lab_id=lab, key="copy", source={}
            )
        )
        transaction.set_rollback(True)
    empty()
    with transaction.atomic():
        bind_workspace(people["other"], lab)
        empty()
    with transaction.atomic():
        bind_workspace(people["editor"], lab)
        assert Project.objects.filter(pk=private).update(notes="Denied") == 0
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM solvio_project WHERE id = %s", [project])
            assert cursor.rowcount == 0
        assert not Bookmark.objects.exists()
        denied(lambda: Project.objects.update(lab_id=None))
        denied(lambda: Project.objects.create(owner_id=people["editor"], title="Wrong workspace"))
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        assert cursor.fetchone() == pid
    print(
        "Same connection passed commit, rollback, missing scope, cross-lab and forbidden write checks"
    )

    settings(action="project", project=project, visibility="selected", members=["reader"])
    with transaction.atomic():
        bind_workspace(people["editor"], lab)
        empty()
    assert reader.get("/api/" + path).status_code == 200
    settings(action="remove", username="editor")
    settings(action="project", project=project, visibility="lab", members=[])
    with transaction.atomic():
        bind_workspace(people["editor"], lab)
        empty()
    connect("solvio_worker")
    rejected_login("web")
    for model in (Project, Paper, ArtifactRevision, EvidenceTemplate, Bookmark, OIDCIdentity):
        denied(lambda model=model: model.objects.exists())
    denied(lambda: list(User.objects.values("password")))
    denied(lambda: Membership.objects.all().update(role="editor"))
    claimed = async_to_sync(worker.claim)()
    assert claimed and str(claimed.pk) == run["id"]
    assert async_to_sync(worker.job_services)(claimed, routes()["default"], None) is not None

    route = routes()["default"]
    probe = Meter(route, "planning").entry
    assert not LabBudget.objects.exists()
    with worker.job_scope(claimed):
        assert str(LabBudget.objects.get().lab_id) == lab
        denied(lambda: LabBudget.objects.update(allowance=999))
        assert LabBudget.objects.filter(pk=second_lab).update(held=10) == 0
        denied(lambda: LabUsage.objects.exists())
        denied(lambda: record_calls(lab, route, [Meter(route, "followup").entry], claimed.pk))
        denied(lambda: record_calls(lab, route, [Meter(route, "followup2").entry], claimed.pk))
        denied(lambda: record_calls(second_lab, route, [probe], claimed.pk))
        denied(lambda: record_calls(lab, route, [probe], uuid4()))

    async def simulated_run(turn, history, route, *, save_batch=None):
        await before_inference("answer")
        Meter(route, "answer").report(152, 36)
        turn.status = "complete"
        turn.answer = "Synthetic output"
        yield turn

    with patch.object(worker, "run", simulated_run):
        async_to_sync(worker.execute)(claimed)
    with worker.job_scope(claimed):
        assert not Turn.objects.exists()
    print(
        "Worker role passed job claim and authorization without access to passwords or original libraries"
    )
    connect("solvio_web")
    with transaction.atomic():
        bind_workspace(people["reader"], lab)
        assert not LabUsage.objects.exists()
        denied(lambda: record_calls(lab, route, [probe], claimed.pk))
        record_calls(
            lab,
            route,
            [
                Meter(route, "terms").entry,
                Meter(route, "analysis").entry,
                Meter(route, "extraction").entry,
            ],
        )
    with transaction.atomic():
        bind_workspace(people["owner"], second_lab)
        assert not LabUsage.objects.exists()
    balance = owner.get("/api/lab").json()["budget"]
    assert balance["spentUsd"] == "0.000224" and balance["heldUsd"] == "0"
    print("Budget reservation settled within the lease and rejected cross-lab and policy writes")
    summary = owner.get("/api/lab").json()["modelUsage"][0]
    assert summary["input"] == 152 and summary["calls"] == 4 and summary["measured"] == 1
    print("Lab usage is owner-only, scoped to the leased run and independent of chat access")
    check_runs(reader, owner, lab, project, run, settings, people)
    settings(action="remove", username="reader")
    with transaction.atomic():
        bind_workspace(people["reader"], lab)
        empty()
    request(owner, path, "delete")
    assert not workspace(owner)["projects"]
    print("Project restriction, membership revocation and owner deletion passed")
    # The author is no longer a member. The owner still cannot open their chat.
    connect("solvio_migrator")
    old = timezone.now() - timedelta(days=90)
    Conversation.objects.filter(pk=run["thread"]).update(updated=old)
    Turn.objects.filter(thread_id=run["thread"]).update(created=old, started=old)
    connect("solvio_web")
    before_cleanup = owner.get("/api/lab").json()["modelUsage"]
    rev = settings(action="retention", days=30)["revision"]
    assert owner.get("/api/conversations/" + run["thread"]).status_code == 404
    cutoff = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=30)

    def inspect(team, when):
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM public.solvio_retention(%s,%s,NULL)", [team, when])

    with transaction.atomic():
        bind_workspace(people["editor"], lab)
        denied(lambda: inspect(lab, cutoff))
    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        denied(lambda: inspect(second_lab, cutoff))
        denied(lambda: inspect(lab, timezone.now()))
    preview = request(owner, "lab/retention", action="preview", revision=rev)
    assert preview["chats"] == 1 and preview["turns"] >= 1
    assert run["thread"] not in str(preview)
    request(
        owner,
        "lab/retention",
        action="delete",
        revision=rev,
        confirm="DELETE",
        preview=preview["preview"],
    )
    assert owner.get("/api/lab").json()["modelUsage"] == before_cleanup
    connect("solvio_migrator")
    assert not Conversation.objects.filter(pk=run["thread"]).exists()
    assert not Turn.objects.filter(pk=run["id"]).exists()
    print("Lab retention limited the owner to aggregate previews and expired chats")
    connect("solvio_web")
    target = request(owner, "chat", mode="chat", question="Held chat")
    request(owner, "runs/" + target["id"] + "/stop")
    connect("solvio_migrator")
    Conversation.objects.filter(pk=target["thread"]).update(updated=old)
    Turn.objects.filter(pk=target["id"]).update(created=old)
    connect("solvio_web")
    held = settings(action="hold", enabled=True)
    assert held["chatHold"]
    with transaction.atomic():
        bind_workspace(people["owner"], lab)

        def remove(table, pk):
            with connection.cursor() as cursor:
                cursor.execute(f"DELETE FROM {table} WHERE id=%s", [pk])

        denied(lambda: remove("solvio_turn", target["id"]))
        denied(lambda: remove("solvio_conversation", target["thread"]))
    rev = settings(action="hold", enabled=False, confirm="RELEASE")["revision"]
    preview = request(owner, "lab/retention", action="preview", revision=rev)
    settings(
        action="schedule", enabled=True, confirm="SCHEDULE", preview=preview["schedulePreview"]
    )
    call_command("run_retention", lab=lab, apply=True)
    call_command("run_retention", lab=lab, apply=True)
    assert owner.get("/api/conversations/" + target["thread"]).status_code == 404
    events = owner.get("/api/lab").json()["events"]
    assert sum(e["action"] == "Daily cleanup completed" for e in events) == 1
    print("Lab holds blocked direct deletes and daily cleanup ran once")

    settings(
        action="sources",
        access="inherit",
        tools=[],
        dailyLimit=None,
        searchVersion=owner.get("/api/lab").json()["searchVersion"],
    )
    for approve in (True, False):
        if not approve:
            settings(
                action="sources",
                access="selected",
                tools=["PubMed"],
                reviewTools=["PubMed"],
                dailyLimit=None,
                searchVersion=owner.get("/api/lab").json()["searchVersion"],
            )
        queued = request(owner, "chat", mode="papers", question="Example", reviewSearch=approve)
        connect("solvio_worker")
        job = async_to_sync(worker.claim)()
        with (
            patch("solvio.evidence.plan", return_value=(["example", "review"], None, [])),
            patch("solvio.evidence.retrieve") as lookup,
        ):
            async_to_sync(worker.execute)(job)
            lookup.assert_not_called()
        assert async_to_sync(worker.claim)() is None
        connect("solvio_web")
        path = "/api/conversations/" + queued["thread"]
        assert owner.get(path).json()["turns"][0]["status"] == "awaiting"
        with transaction.atomic(), connection.cursor() as cur:
            bind_workspace(people["reader"], lab)
            cur.execute("SELECT public.solvio_approve_search(%s)", [job.pk])
            assert not cur.fetchone()[0]
        if not approve:
            assert owner.get(path).json()["turns"][0]["plan"]["reviewTools"] == ["PubMed"]
            settings(
                action="sources",
                access="selected",
                tools=["PubMed"],
                reviewTools=[],
                dailyLimit=None,
                searchVersion=owner.get("/api/lab").json()["searchVersion"],
            )
            assert owner.get(path).json()["turns"][0]["status"] == "stopped"
            break
        request(owner, f"runs/{job.pk}/decision", decision="approve")
        connect("solvio_worker")
        resumed = async_to_sync(worker.claim)()
        assert (
            resumed.pk == job.pk
            and resumed._lease != job._lease
            and resumed.plan["checkpoint"] == "approved"
        )
        assert not async_to_sync(worker.update_job)(job, answer="Late")
        assert async_to_sync(worker.update_job)(resumed, retrieval={}) == 1
        for attempt in range(2):
            connect("solvio_migrator")
            with connection.cursor() as cur:
                cur.execute(
                    "UPDATE solvio_job_lease SET deadline=now()-interval '1 second' WHERE run_id=%s",
                    [job.pk],
                )
                cur.execute(
                    "UPDATE solvio_turn SET started=now()-interval '5 minutes' WHERE id=%s",
                    [job.pk],
                )
            connect("solvio_worker")
            async_to_sync(worker.expire)()
            recovered = async_to_sync(worker.claim)()
            if attempt == 0:
                assert recovered.pk == job.pk and recovered.plan["recovered"]
                assert (
                    recovered._lease != resumed._lease
                    and recovered.plan["checkpoint"] == "approved"
                )
                with worker.job_scope(resumed):
                    assert not Turn.objects.exists()
            else:
                assert recovered is None
        connect("solvio_web")
        final = owner.get(path).json()["turns"][0]
        assert final["status"] == "failed" and "retrieval" not in final
        assert final["unread"]
        request(owner, "notifications/read", items=[{"id": queued["id"], "status": "awaiting"}])
        assert owner.get("/api/notifications").json()["items"][0]["id"] == queued["id"]
        print("Notification reads respected the chat owner and current run state")
        print(
            "Expired read-only searches received one fresh lease without granting access to the prior worker"
        )
    print("Search review released the lease, enforced private approval and honored revocation")

    # Two lab members compete for one slot while an independent personal
    # workspace stays runnable. The worker sees only its leased turn.
    settings(action="member", username="editor", role="editor")
    first = request(owner, "chat", mode="chat", question="First lab job")
    second = request(editor, "chat", mode="chat", question="Second lab job")
    personal = request(outsider, "chat", mode="chat", question="Personal job")
    with connection.cursor() as cur:
        denied(lambda: cur.execute("SELECT * FROM solvio_queuedispatch"))
    connect("solvio_worker")
    with connection.cursor() as cur:
        denied(lambda: cur.execute("SELECT * FROM solvio_queuedispatch"))
        denied(lambda: cur.execute("SELECT * FROM public.solvio_claim()"))
    with patch.object(config, "WORKSPACE_CONCURRENCY", 1):
        claim = async_to_sync(worker.claim)
        a, b = claim(), claim()
        assert str(a.pk) == first["id"] and str(b.pk) == personal["id"]
        assert claim() is None
        assert async_to_sync(worker.update_job)(a, status="complete")
        c = claim()
        assert str(c.pk) == second["id"]
        assert async_to_sync(worker.update_job)(c, status="complete")
        assert async_to_sync(worker.update_job)(b, status="complete")
    async_to_sync(worker.expire)()
    connect("solvio_migrator")
    with connection.cursor() as cur:
        cur.execute("SELECT count(*) FROM solvio_queuedispatch")
        assert cur.fetchone()[0] == 0
    print("Workspace limits and queue isolation passed with restricted worker leases")

    async def extract(*args, **kwargs):
        await before_inference("extraction")
        Meter(kwargs["route"], "extraction").report(32, 21)
        if screen:
            yield '{"R1":{"population":null,"instrument":null,"window":null,"enrolled":null,"analyzed":null,"missing":null,"planned":null,"outcomes":"R1.1"}}'
            return
        yield '{"R1":{"design":null,"population":null,"size":null,"methods":null,"outcomes":"R1.1","limitations":null}}'

    async def answer(*args, **kwargs):
        yield "Example [1]"

    for study, screen in [(False, False), (True, False), (True, True)]:
        connect("solvio_web")
        queued = request(
            owner,
            "chat",
            mode="investigation",
            studyReview=study,
            screenStudies=screen,
            studyTemplate="outcomes" if screen else "general",
            question="Compare outcomes",
        )
        with connection.cursor() as cur:
            denied(
                lambda job_id=queued["id"]: cur.execute(
                    "SELECT public.solvio_yield_investigation(%s)", [job_id]
                )
            )
        steps = [
            {"focus": "First", "terms": ["example", "one"]},
            {"focus": "Second", "terms": ["example", "two"]},
        ]
        connect("solvio_worker")
        with patch("solvio.evidence.proposal", return_value={"steps": steps}):
            async_to_sync(worker.execute)(claim())
        connect("solvio_web")
        request(owner, "runs/" + queued["id"] + "/decision", decision="approve")
        connect("solvio_worker")

        leases = set()
        with (
            patch(
                "solvio.evidence.retrieve",
                return_value=(
                    [{"kind": "PubMed", "count": 1}],
                    [{"key": "Example", "kind": "PubMed", "doi": "", "excerpt": "Sample"}],
                ),
            ),
            patch("solvio.study_review.generate", extract),
            patch("solvio.agent.generate", answer),
            patch("solvio.agent.assess", return_value=([], "")),
        ):
            stages = [None, "search", "extraction", "synthesis", "review"]
            if screen:
                stages.insert(2, "screen")
            for stage in stages:
                if stage == "extraction" and not study:
                    continue
                job = claim()
                assert str(job.pk) == queued["id"] and job.plan.get("resumeAt") == (
                    "extraction" if stage == "screen" else stage
                )
                assert job._lease not in leases
                leases.add(job._lease)
                with worker.job_scope(job), connection.cursor() as cur:
                    cur.execute("SELECT public.solvio_yield_investigation(%s)", [uuid4()])
                    assert not cur.fetchone()[0]
                async_to_sync(worker.execute)(job)
                assert not async_to_sync(worker.update_job)(job, answer="Late output")
                if stage == "screen":
                    assert claim() is None
                    connect("solvio_web")
                    paused = owner.get("/api/conversations/" + queued["thread"]).json()["turns"][0]
                    assert paused["status"] == "awaiting" and not paused["usage"]
                    for actor, choices in [
                        ("reader", '{"1":"Include"}'),
                        ("owner", '{"2":"Include"}'),
                        ("owner", '{"1":"invalid"}'),
                        ("owner", '{"1":null}'),
                    ]:
                        with transaction.atomic(), connection.cursor() as cur:
                            bind_workspace(people[actor], lab)
                            cur.execute("SELECT public.solvio_approve_search(%s)", [queued["id"]])
                            assert not cur.fetchone()[0]
                            cur.execute(
                                "SELECT public.solvio_screen_studies(%s,%s,'',%s::jsonb)",
                                [queued["id"], paused["plan"]["reviewId"], choices],
                            )
                            assert not cur.fetchone()[0]
                    request(
                        owner,
                        "runs/" + queued["id"] + "/decision",
                        decision="select",
                        reviewId=paused["plan"]["reviewId"],
                        criteria="Sample",
                        choices={"1": "Include"},
                    )
                    connect("solvio_worker")
        assert claim() is None
        connect("solvio_web")
        result = owner.get("/api/conversations/" + queued["thread"]).json()["turns"][0]
        assert result["status"] == "complete" and result["answer"] == "Example [1]"
        if screen:
            assert result["plan"]["studyTable"]["template"] == "outcomes"
            destination = request(owner, "projects", title="Study evidence")["id"]
            endpoint = f"projects/{destination}/evidence"
            item = request(owner, endpoint, action="import", run=queued["id"])["papers"][0]
            corrected = request(
                owner,
                endpoint,
                action="review",
                id=item["id"],
                version=1,
                field="analyzed",
                passage=None,
                status="missing",
                note="Count unavailable.",
            )
            assert corrected["rows"][0]["version"] == 2
        if study:
            report_url = "/api/runs/" + queued["id"] + "/synthesis"
            report = owner.get(report_url)
            assert report.status_code == 200 and report.json()["answer"] == result["answer"]
            assert reader.get(report_url).status_code == 404
            assert result["plan"]["studyTable"]["rows"][0]["quotes"] == {"1": "Sample"}
            assert result["usage"][0]["stage"] == "extraction"
    print("Study review stages released old leases and resumed on the same private run")

    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        submitted = ScreeningRound.objects.create(
            project_id=destination,
            origin=uuid4(),
            author=people["owner"],
            question="Synthetic cohort",
            papers=[{"pmid": "123", "title": "Example", "excerpt": "Sample"}],
            first={"name": "owner", "choices": {"123": "Include"}},
        )
    path = f"projects/{destination}/screenings/{submitted.pk}"
    final = request(editor, path, choices={"123": "Include"})
    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        other = ScreeningRound.objects.create(
            project_id=destination,
            origin=uuid4(),
            author=people["owner"],
            question="Follow-up",
            shared_criteria="Week eight",
            papers=submitted.papers,
            first={"name": "owner", "choices": {"123": "Outcome"}},
        )
    root = f"projects/{destination}/screenings"
    request(editor, f"{root}/{other.pk}", choices={"123": "Outcome"})
    conflict_ids = [final["id"], str(other.pk)]
    result = request(owner, root + "/preview", ids=conflict_ids)
    (conflict,) = result["conflicts"]
    assert result["rounds"][1]["sharedCriteria"] == "Week eight"
    note = request(
        editor,
        root + "/conflicts",
        ids=conflict_ids,
        pmid="123",
        revision=0,
        fingerprint=conflict["fingerprint"],
        action="separate",
        rationale="Different outcomes",
    )
    result = request(owner, root + "/preview", ids=conflict_ids)
    assert result["conflicts"][0]["reviews"] == [note] and not result["papers"]
    with transaction.atomic():
        bind_workspace(people["reader"], lab)
        assert not ScreeningConflictReview.objects.exists()
    print("Only authorized project reviewers can read the held-out screening review")
    queued = request(
        owner,
        "chat",
        mode="investigation",
        project=destination,
        question="Which outcomes?",
        studyReview=True,
        studyTemplate="outcomes",
        searchPolicy=workspace(owner)["searchPolicy"],
        screeningReview={
            "id": final["id"],
            "pmids": ["123"],
            "version": final["version"],
            "modelVersion": routes()["default"].fingerprint,
        },
    )
    connect("solvio_worker")
    with (
        patch("solvio.study_review.generate", extract),
        patch("solvio.agent.generate", answer),
        patch("solvio.agent.assess", return_value=([], "")),
        patch("solvio.evidence.retrieve") as lookup,
    ):
        for stage in ("extraction", "synthesis", "review"):
            job = claim()
            assert job and str(job.pk) == queued["id"] and job.plan.get("resumeAt") == stage
            with worker.job_scope(job):
                denied(lambda: ScreeningRound.objects.exists())
                denied(lambda: ScreeningConflictReview.objects.exists())
            async_to_sync(worker.execute)(job)
        lookup.assert_not_called()
    connect("solvio_web")
    report_url = "/api/runs/" + queued["id"] + "/synthesis"
    report = owner.get(report_url).json()
    assert not report["searches"] and report["screeningReview"]["pmids"] == ["123"]
    assert report["screeningReview"]["flow"] == final["flow"]
    assert editor.get(report_url).status_code == 404
    print("Final screening synthesis used only the private snapshot under restricted worker leases")

    ids = []
    for start in (1, 6, 11):
        votes = {str(n): "Include" for n in range(start, start + 5)}
        with transaction.atomic():
            bind_workspace(people["owner"], lab)
            batch = ScreeningRound.objects.create(
                project_id=destination,
                origin=uuid4(),
                author=people["owner"],
                question="Test coverage",
                papers=[
                    {
                        "pmid": uid,
                        "title": f"Test {uid}",
                        "excerpt": f"Sample {uid}."
                        + (" NCT12345678." if uid in ("1", "11") else ""),
                    }
                    for uid in votes
                ],
                first={"name": "owner", "choices": votes},
            )
        ids.append(
            request(editor, f"projects/{destination}/screenings/{batch.pk}", choices=votes)["id"]
        )
    preview = request(owner, f"projects/{destination}/screenings/preview", ids=ids)
    revision = request(
        editor,
        f"projects/{destination}/screenings/cohorts",
        ids=ids,
        version=preview["version"],
        passages={"1": 1, "11": 1},
        decision="uncertain",
        rationale="Private project assessment",
    )
    assert revision["version"] != preview["version"]
    preview = request(owner, f"projects/{destination}/screenings/preview", ids=ids)
    assert revision["cohortReviews"] == preview["cohortReviews"]
    queued = request(
        owner,
        "chat",
        mode="investigation",
        project=destination,
        studyReview=True,
        question="Compare cohorts",
        searchPolicy=workspace(owner)["searchPolicy"],
        screeningReview={
            "ids": ids,
            "pmids": [p["pmid"] for p in preview["papers"]],
            "version": preview["version"],
            "modelVersion": routes()["default"].fingerprint,
        },
    )

    async def batch_extract(system, messages, **kwargs):
        stage = kwargs["stage"]
        await before_inference(stage)
        Meter(kwargs["route"], stage).report(38, 23)
        yield json.dumps(
            {
                k: dict.fromkeys(FIELDS) | {"outcomes": k + ".1"}
                for k in json.loads(messages[0]["content"])
            }
        )

    connect("solvio_worker")
    with (
        patch("solvio.study_review.generate", batch_extract),
        patch("solvio.agent.generate", answer),
        patch("solvio.agent.assess", return_value=([], "")),
    ):
        for stage in ("extraction", "extraction", "extraction", "synthesis", "review"):
            job = claim()
            assert job and str(job.pk) == queued["id"] and job.plan.get("resumeAt") == stage
            async_to_sync(worker.execute)(job)
    connect("solvio_web")
    report = owner.get("/api/runs/" + queued["id"] + "/synthesis").json()
    assert len(preview["audit"]["papers"]) == 15 and "audit" not in report["screeningReview"]
    assert report["screeningReview"]["flow"] == preview["flow"]
    assert report["screeningReview"]["cohortReviews"][0]["decision"] == "uncertain"
    assert "Private project assessment" not in json.dumps(report)
    assert len(report["table"]["rows"]) == 15 and len(report["table"]["comparison"]["pairs"]) == 105
    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        assert set(
            LabUsage.objects.filter(run_id=queued["id"]).values_list("stage", flat=True)
        ) == {"extraction", "extraction2", "extraction3"}
    print("Three screening batches used distinct leases and recorded three extraction charges")

    queued = request(
        owner, "chat", mode="investigation", adaptive=True, multiStep=True, question="Example"
    )
    connect("solvio_worker")
    with patch("solvio.evidence.plan", return_value=(["example", "survey"], None, [])):
        async_to_sync(worker.execute)(claim())

    async def followup(*args, **kwargs):
        stage = kwargs["stage"]
        await before_inference(stage)
        Meter(kwargs["route"], stage).report(20, 12)
        if stage == "followup2":
            yield '{"action":"finish"}'
            return
        yield '{"action":"search","tool":"search_pubmed","terms":["example","period"],"basis":1,"gap":"follow_up"}'

    path = "/api/conversations/" + queued["thread"]
    for index in (1, 2):
        connect("solvio_web")
        turn = owner.get(path).json()["turns"][0]
        assert turn["status"] == "awaiting" and len(turn["plan"]["queries"]) == index
        if index == 2:
            old = turn["plan"]
            terms = ["survey", "duration"]
            with transaction.atomic(), connection.cursor() as cur:
                bind_workspace(people["reader"], lab)
                cur.execute(
                    "SELECT public.solvio_revise_followup(%s,%s,%s,%s)",
                    [queued["id"], old["reviewId"], terms, "example"],
                )
                assert not cur.fetchone()[0]
            request(
                owner,
                "runs/" + queued["id"] + "/decision",
                decision="revise",
                terms=terms,
                reviewId=old["reviewId"],
            )
            turn = owner.get(path).json()["turns"][0]
            assert turn["status"] == "awaiting"
            assert turn["plan"]["reviewId"] != old["reviewId"]
            assert turn["plan"]["modelTerms"] == ["example", "period"]
            assert turn["plan"]["decision"]["terms"] == terms
            assert turn["plan"]["expires"] == old["expires"]
            assert turn["plan"]["queries"][0] == old["queries"][0]
        request(
            owner,
            "runs/" + queued["id"] + "/decision",
            decision="approve",
            reviewId=turn["plan"]["reviewId"],
        )
        connect("solvio_worker")
        with (
            patch(
                "solvio.evidence.retrieve",
                return_value=(
                    [{"kind": "PubMed", "count": 1}],
                    [{"key": str(index), "kind": "PubMed", "title": "Title", "excerpt": "Example"}],
                ),
            ),
            patch("solvio.adaptive.generate", followup),
            patch("solvio.agent.generate", answer),
            patch("solvio.agent.assess", return_value=([], "")),
        ):
            for _ in range(2 if index == 1 else 3):
                async_to_sync(worker.execute)(claim())
    connect("solvio_web")
    turn = owner.get(path).json()["turns"][0]
    assert turn["status"] == "complete" and len(turn["sources"]) == 2
    with transaction.atomic():
        bind_workspace(people["owner"], lab)
        for stage in ("followup", "followup2"):
            assert LabUsage.objects.filter(run_id=queued["id"], stage=stage).count() == 1
    assert turn["plan"]["steps"][1]["terms"] == ["survey", "duration"]
    print("Revised adaptive follow-up passed both reviews with distinct leased planning charges")

    # A linked-publication question reuses only an award from this thread.
    settings(
        action="sources",
        access="inherit",
        tools=[],
        dailyLimit=None,
        searchVersion=owner.get("/api/lab").json()["searchVersion"],
    )
    reporter = "NIH RePORTER"
    award = {
        "kind": reporter,
        "service": reporter,
        "key": "Application 123",
        "title": "Example",
        "excerpt": "Project",
        "award": {"applicationId": 123, "coreProject": "R01XX123456"},
    }
    funded = request(owner, "chat", mode="research", tools=[reporter], question="Example funding")
    connect("solvio_worker")
    with (
        patch("solvio.evidence.plan", return_value=(["example"], None, [])),
        patch("solvio.evidence.retrieve", return_value=([{"kind": reporter, "count": 1}], [award])),
        patch("solvio.agent.generate", answer),
    ):
        async_to_sync(worker.execute)(claim())
    connect("solvio_web")
    queued = request(
        owner,
        "chat",
        thread=funded["thread"],
        tools=[reporter, "PubMed"],
        question="Project papers",
        projectPapers={"turn": funded["id"], "applicationId": 123},
    )
    path = "/api/conversations/" + queued["thread"]
    connect("solvio_worker")
    async_to_sync(worker.execute)(claim())
    for kind, trace, rows in [
        (
            reporter,
            {
                "kind": reporter,
                "service": reporter,
                "query": "R01XX123456",
                "count": 1,
                "linkedPmids": ["123"],
            },
            [],
        ),
        (
            "PubMed",
            {"kind": "PubMed", "count": 1},
            [
                {
                    "kind": "PubMed",
                    "key": "PMID 123",
                    "title": "Example",
                    "excerpt": "Example result",
                }
            ],
        ),
    ]:
        connect("solvio_web")
        paused = owner.get(path).json()["turns"][-1]
        assert paused["status"] == "awaiting" and paused["plan"]["queries"][-1]["kind"] == kind
        request(
            owner,
            "runs/" + queued["id"] + "/decision",
            decision="approve",
            reviewId=paused["plan"]["reviewId"],
        )
        connect("solvio_worker")
        with (
            patch("solvio.agent.retrieve_link", return_value=(trace, rows)),
            patch("solvio.agent.generate", answer),
        ):
            async_to_sync(worker.execute)(claim())
    connect("solvio_web")
    result = owner.get(path).json()["turns"][-1]
    assert result["status"] == "complete" and result["sources"][0]["key"] == "PMID 123"
    print("Funding lookup and PubMed follow-up passed separate restricted approvals")

    reviewer = make_route(
        id="secondary",
        provider="ollama",
        model="test:cloud",
        levels=["low"],
        input_usd_per_million="3",
        output_usd_per_million="4",
    )
    with override_settings(EXTRA_MODELS={"secondary": reviewer}):
        settings(
            action="policy",
            catalogVersion=owner.get("/api/lab").json()["catalogVersion"],
            models={"default": [], "secondary": ["low"]},
        )
        queued = request(
            owner,
            "chat",
            mode="deep",
            question="Check survey coverage",
            reviewer={"route": "secondary", "version": reviewer.fingerprint, "reasoning": "low"},
        )
        connect("solvio_worker")
        assigned = claim()
        assert str(assigned.pk) == queued["id"]
        with worker.job_scope(assigned):
            denied(lambda: Turn.objects.filter(pk=assigned.pk).update(reviewer=None))
            denied(lambda: record_calls(lab, route, [Meter(route, "review").entry], assigned.pk))
            denied(
                lambda: record_calls(lab, reviewer, [Meter(reviewer, "answer").entry], assigned.pk)
            )
        call = Meter(reviewer, "review")
        call.report(10, 5)
        assert (
            async_to_sync(worker.update_job)(
                assigned,
                pending=[call.entry],
                status="complete",
                answer="Example [1]",
                review=[{"claim": "Example [1]", "source": 1, "verdict": "unclear", "quote": ""}],
                sources=[
                    {
                        "key": "DEMO",
                        "kind": "PubMed",
                        "excerpt": "Example survey results from two sites.",
                    }
                ],
                searches=[{"kind": "PubMed"}],
            )
            == 1
        )
        connect("solvio_web")
        with transaction.atomic():
            bind_workspace(people["owner"], lab)
            assert LabUsage.objects.get(run_id=assigned.pk, stage="review").route == "secondary"
        retry = request(
            owner,
            "runs/" + queued["id"] + "/recheck",
            latest=queued["id"],
            reviewer={"route": "secondary", "version": reviewer.fingerprint, "reasoning": "low"},
        )

        async def confirm(*args, **kwargs):
            assert kwargs["stage"] == "review" and kwargs["route"] == reviewer
            yield '[{"index":0,"verdict":"support","quote":"Example survey results from two sites."}]'

        connect("solvio_worker")
        with patch("solvio.review.generate", confirm):
            async_to_sync(worker.execute)(claim())
        connect("solvio_web")
        saved = owner.get("/api/conversations/" + queued["thread"]).json()["turns"]
        assert saved[-1]["id"] == retry["id"] and saved[-1]["review"][0]["verdict"] == "support"
        assert saved[0]["review"][0]["verdict"] == "unclear"
    print("Leased citation review billed the selected reviewer and preserved the first review")
    workflow_review()
    linked_figure()
    project_proposal()
