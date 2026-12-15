import base64
import json

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from PIL import Image

from deploy.nextflow import check, rehearse
from deploy.nextflow.rehearse import sha
from solvio.management.commands import import_rehearsal
from solvio.models import ArtifactRevision, Lab, Membership, Project, ProjectRestriction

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
