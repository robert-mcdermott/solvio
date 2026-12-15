import base64
import json

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from PIL import Image

from deploy.nextflow import check, rehearse
from deploy.nextflow.rehearse import sha
from solvio import agent, worker
from solvio.labs import policy_for
from solvio.management.commands import import_rehearsal
from solvio.models import ArtifactRevision, Lab, Membership, Project, ProjectRestriction, Turn

pytestmark = pytest.mark.django_db


def task(stage, job, status="COMPLETED", exit_code="0"):
    return dict(
        process=stage,
        native_id=job,
        workdir=f"/work/{job}",
        attempt="1",
        status=status,
        exit=exit_code,
    )


@pytest.fixture
def bundle(settings, tmp_path):
    settings.ROOT = tmp_path
    folder = tmp_path / "output" / "nextflow" / "run-12345678"
    folder.mkdir(parents=True)
    figure = folder / "figure.png"
    Image.new("RGB", (1800, 900)).save(figure)
    tasks = [
        task("PROJECT", "2"),
        task("ESTIMATE", "3"),
        task("HISTOGRAM", "4", "FAILED", "42"),
        task("HISTOGRAM", "5"),
    ]
    receipts = [dict(job=t["native_id"], directory=t["workdir"]) for t in tasks]
    receipts[0]["recovered"] = "PENDING"
    checkpoint = {"runId": "b" * 32, "task": receipts[0]}
    report = {
        "format": "solvio.nextflow.rehearsal.v1",
        "executor": "slurm",
        "referenceMatched": True,
        "selection": rehearse.reference_job("0" * 64).selection.model_dump(),
        "summary": check.EXPECTED.copy(),
        "counts": [3, 6, 4, 1],
        "files": {"fatigue.csv": rehearse.TABLE},
        "first": {t["process"]: t for t in tasks[:3]},
        "resume": {t["process"]: t | {"status": "CACHED"} for t in tasks[:2]}
        | {"HISTOGRAM": tasks[3]},
        "scheduler": {
            "runId": checkpoint["runId"],
            "receipts": receipts,
            "reconnect": dict(
                hostCheckpoint="a" * 64,
                observerExit=75,
                job="2",
                checkpointSha256=sha((json.dumps(checkpoint) + "\n").encode()),
            ),
            "jobs": [
                dict(
                    JobId=t["native_id"],
                    Stage=t["process"],
                    JobState=t["status"],
                    ExitCode=t["exit"] + ":0",
                    Partition="test",
                    NodeList="solvio",
                )
                for t in tasks
            ],
        },
        "hashes": {
            "projection": "bd8136cc47cbe867c09aaf691cb0092bb696e4ffba602ad739c86738118003e4",
            "estimate": "8d4d62716bd405b7c56101dc5d0d41e4983d58658eef2b62d91446efa9574dba",
            "figure.png": sha(figure.read_bytes()),
        },
    }
    return folder, report


def save(bundle, project, user, lab=None, checksum=None):
    folder, report = bundle
    manifest = folder / "manifest.json"
    manifest.write_text(json.dumps(report))
    call_command(
        "import_rehearsal",
        folder.name,
        "--manifest-sha256",
        checksum or sha(manifest.read_bytes()),
        "--project",
        str(project.pk),
        "--user",
        user.username,
        *(["--lab", str(lab.pk)] if lab else []),
    )
    return project.artifacts.get()


def test_review_export_and_revoke(bundle):
    owner = User.objects.create_user("owner")
    lab = Lab.objects.create(owner=owner, name="Research")
    project = Project.objects.create(owner=owner, lab=lab)
    reader = User.objects.create_user("reader")
    member = Membership.objects.create(user=reader, lab=lab, role="reader")
    editor = User.objects.create_user("editor")
    Membership.objects.create(user=editor, lab=lab, role="editor")
    with pytest.raises(CommandError, match="cannot save"):
        save(bundle, project, reader, lab)
    with pytest.raises(CommandError, match="cannot save"):
        save(bundle, project, owner)
    item = save(bundle, project, editor, lab)
    with pytest.raises(CommandError, match="already saved"):
        save(bundle, project, owner, lab)
    browser = Client(HTTP_X_SOLVIO_LAB=str(lab.pk))
    browser.force_login(reader)
    path = f"/api/projects/{project.pk}/artifacts"
    detail = f"{path}/{item.pk}"
    download = detail + "?download=png"
    assert b"histogram" not in browser.get(path).content
    png = (bundle[0] / "figure.png").read_bytes()
    response = browser.get(detail)
    assert response["Cache-Control"] == "no-store"
    assert response.json() == dict(
        summary=check.EXPECTED,
        manifest=sha((bundle[0] / "manifest.json").read_bytes()),
        sha256=sha(png),
        histogram=base64.b64encode(png).decode(),
    )
    exported = browser.get(download)
    assert exported.content == png and exported["Content-Type"] == "image/png"
    assert exported["Cache-Control"] == "no-store"
    assert browser.delete(detail).status_code == 403
    other = Project.objects.create(owner=owner, lab=lab)
    assert browser.get(f"/api/projects/{other.pk}/artifacts/{item.pk}").status_code == 404
    restriction = ProjectRestriction.objects.create(project_id=project.pk, lab=lab)
    for url in (detail, download):
        assert browser.get(url).status_code == 404
    restriction.members.add(member)
    assert browser.get(detail).status_code == 200
    member.delete()
    assert browser.get(download).status_code == 404
    browser.force_login(owner)
    assert (
        browser.post(
            path, {"parent": str(item.pk), "report": SimpleUploadedFile("report.json", b"{}")}
        ).status_code
        == 404
    )
    assert browser.delete(detail).status_code == 200
    events = list(lab.events.values_list("action", "detail"))
    assert {"Rehearsal imported", "Project data served", "Project export prepared"} <= {
        a for a, _ in events
    }
    assert all(set(d) <= {"project", "artifact", "role", "version", "artifacts"} for _, d in events)


def test_recheck_after_file_read(bundle, monkeypatch):
    owner = User.objects.create_user("owner")
    lab = Lab.objects.create(owner=owner, name="Lab")
    project = Project.objects.create(owner=owner, lab=lab)
    user = User.objects.create_user("editor")
    member = Membership.objects.create(lab=lab, user=user, role="editor")
    read = import_rehearsal.read_result

    def revoke(*args):
        result = read(*args)
        member.delete()
        return result

    monkeypatch.setattr(import_rehearsal, "read_result", revoke)
    with pytest.raises(CommandError, match="cannot save"):
        save(bundle, project, user, lab)
    assert not project.artifacts.exists() and not lab.events.exists()


def test_personal_import_and_signature_binding(bundle, settings, client):
    owner = User.objects.create_user("owner")
    project = Project.objects.create(owner=owner)
    other = Project.objects.create(owner=owner)
    for user in (
        User.objects.create_user("other"),
        User.objects.create_user("guest-test"),
        User.objects.create_user("inactive", is_active=False),
    ):
        with pytest.raises(CommandError, match="cannot save"):
            save(
                bundle,
                project if user.username == "other" else Project.objects.create(owner=user),
                user,
            )
    settings.PRODUCTION = True
    with pytest.raises(CommandError, match="production"):
        save(bundle, project, owner)
    settings.PRODUCTION = False
    item = save(bundle, project, owner)
    client.force_login(owner)

    def status(target):
        return client.get(f"/api/projects/{target.pk}/artifacts/{item.pk}?download=png").status_code

    assert status(project) == 200
    ArtifactRevision.objects.filter(pk=item.pk).update(project=other)
    assert status(other) == 409
    broken = item.report + "junk"
    ArtifactRevision.objects.filter(pk=item.pk).update(
        project=project, report=broken, report_sha256=sha(broken.encode())
    )
    assert status(project) == 409


@pytest.mark.parametrize(
    "problem",
    [
        "digest",
        "replaced",
        "corrupt",
        "dimensions",
        "symlink",
        "receipt",
        "cache",
        "exit",
        "estimate",
        "missing",
    ],
)
def test_import_fails_closed(bundle, problem):
    owner = User.objects.create_user("owner")
    project = Project.objects.create(owner=owner)
    folder, report = bundle
    png = folder / "figure.png"
    if problem == "replaced":
        png.write_bytes(b"changed")
    if problem in ("corrupt", "dimensions"):
        if problem == "corrupt":
            png.write_bytes(b"bad")
        else:
            Image.new("RGB", (1, 1)).save(png)
        report["hashes"]["figure.png"] = sha(png.read_bytes())
    if problem == "symlink":
        png.symlink_to(png.rename(folder / "other.png"))
    if problem == "receipt":
        report["scheduler"]["receipts"][0]["script"] = "changed"
    if problem == "cache":
        report["resume"]["PROJECT"]["workdir"] = "/different"
    if problem == "exit":
        report["scheduler"]["jobs"][2]["ExitCode"] = "0:0"
    if problem == "estimate":
        report["summary"]["estimate"] = 99
    if problem == "missing":
        del report["scheduler"]["reconnect"]["hostCheckpoint"]
    with pytest.raises(CommandError, match="trusted manifest"):
        save(bundle, project, owner, checksum="f" * 64 if problem == "digest" else None)
    assert not project.artifacts.exists()


@pytest.fixture
def linked(bundle, client, monkeypatch):
    owner = User.objects.create_user("researcher")
    lab = Lab.objects.create(owner=owner, name="Lab", policy=policy_for({"default": []}))
    project = Project.objects.create(owner=owner, lab=lab)
    member = Membership.objects.create(
        user=User.objects.create_user("reader"), lab=lab, role="reader"
    )
    client.force_login(member.user)
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    item = save(bundle, project, owner, lab)
    ref = {"artifact": str(item.pk), "manifest": sha((bundle[0] / "manifest.json").read_bytes())}
    calls = []

    async def collect(system, messages, **options):
        calls.append(messages)
        yield "Figure discussion."

    monkeypatch.setattr(agent, "generate", collect)

    def post(**options):
        return client.post(
            "/api/chat",
            {
                "project": str(project.pk),
                "mode": "chat",
                "question": "How many scores were missing?",
                **options,
            },
            content_type="application/json",
        )

    response = post(recoveredRef=ref)
    assert response.status_code == 202, response.content
    saved = Turn.objects.get(pk=response.json()["id"])
    async_to_sync(worker.execute)(saved)
    saved.refresh_from_db()
    assert saved.status == "complete" and not calls and not saved.usage
    assert saved.plan == {"recoveredRef": ref, "savedAnalysis": True}
    assert not saved.attachment and not saved.project_context
    return saved, item, member, post, calls


def test_reference_in_chat_and_scoped_context(linked, client):
    saved, item, _, post, calls = linked
    thread = str(saved.thread_id)
    for _ in range(2):
        response = post(thread=thread, analysisRef=str(saved.pk))
        assert response.status_code == 202
        question = Turn.objects.get(pk=response.json()["id"])
        async_to_sync(worker.execute)(question)
        question.refresh_from_db()
        assert (
            question.status == "complete"
            and not question.attachment
            and not question.project_context
        )
        payload = json.loads(calls[-1][-1]["content"])
        assert payload["recoveredAnalysis"]["estimate"] == check.EXPECTED["estimate"]
        assert payload["recoveredAnalysis"]["excluded"] == 2
        assert payload["recoveredAnalysis"]["histogramCountsLowToHigh"] == [3, 6, 4, 1]
        assert "synthetic" in payload["recoveredAnalysis"]["measurement"]
        for value in (
            str(item.pk),
            item.sha256,
            saved.plan["recoveredRef"]["manifest"],
            'histogram"',
        ):
            assert value not in calls[-1][-1]["content"]
    assert len(calls[1]) == 3
    transcript = client.get("/api/conversations/" + thread).content
    assert (
        b"recoveredRef" in transcript
        and b"44.571" not in transcript
        and item.sha256.encode() not in transcript
    )
    plain = post(thread=thread)
    async_to_sync(worker.execute)(Turn.objects.get(pk=plain.json()["id"]))
    assert len(calls[-1]) == 1 and "recoveredAnalysis" not in calls[-1][0]["content"]


def test_reject_unverified_or_cross_project_references(linked, client):
    saved, item, member, post, calls = linked
    ref = saved.plan["recoveredRef"]
    other = Project.objects.create(owner=item.project.owner, lab=member.lab)
    assert post(project=str(other.pk), recoveredRef=ref).status_code == 409
    assert post(recoveredRef=ref | {"manifest": "0" * 64}).status_code == 409
    for options in (
        {"mode": "research"},
        {"project": None},
        {"attachment": {"name": "data.txt", "text": "sample"}},
        {"recoveredRef": ref | {"estimate": 1}},
    ):
        assert post(**({"recoveredRef": ref} | options)).status_code == 400
    other_chat = post(recoveredRef=ref).json()
    assert post(thread=other_chat["thread"], analysisRef=str(saved.pk)).status_code == 409
    args = {"thread": str(saved.thread_id), "analysisRef": str(saved.pk)}
    assert post(**args, fresh=True).status_code == 400
    assert post(**args, analysisFocus=0).status_code == 400
    endpoint = f"/api/projects/{item.project_id}/artifacts/{item.pk}"
    assert client.get(endpoint, {"manifest": "a" * 64, "download": "png"}).status_code == 409
    item.delete()
    assert post(**args).status_code == 409 and not calls


@pytest.mark.parametrize("change", ["revoke", "delete", "damage", "move", "restrict"])
def test_linked_figure_rechecked_at_dispatch(linked, change):
    saved, item, member, post, calls = linked
    queued = post(thread=str(saved.thread_id), analysisRef=str(saved.pk))
    turn = Turn.objects.get(pk=queued.json()["id"])
    if change == "revoke":
        member.delete()
    if change == "restrict":
        ProjectRestriction.objects.create(project_id=item.project_id, lab=member.lab)
    if change == "delete":
        item.delete()
    if change == "damage":
        ArtifactRevision.objects.filter(pk=item.pk).update(report="damaged")
    if change == "move":
        saved.thread.project = None
        saved.thread.save()
    async_to_sync(worker.execute)(turn)
    turn.refresh_from_db()
    assert not calls and not turn.usage and turn.status == "stopped"
