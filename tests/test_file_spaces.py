"""Lab files, folders, recently deleted files, copies and previews."""

import gzip
import os
from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.utils import timezone

from solvio import research_files
from solvio.models import Lab, LibraryFile, LibraryFolder, Membership, Project, ProjectRestriction
from solvio.research_files import purge, valid_folder

pytestmark = pytest.mark.django_db(transaction=True)
TABLE = b"person,sleep\nA,7\nB,6\n"


@pytest.fixture
def store(request, tmp_path, settings, monkeypatch):
    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    settings.LIBRARY_QUOTA = 1024**2
    if os.getenv("SOLVIO_TEST_S3_BUCKET"):
        from benchmarks.live_storage import use_bucket

        return use_bucket(request, settings, monkeypatch)
    return tmp_path


def objects(store):
    return len(store) if isinstance(store, dict) else len(list(store.rglob("*.csv")))


class Person:
    def __init__(self, name, lab=None, role=None):
        from django.test import Client

        self.user = User.objects.create_user(name)
        self.client = Client()
        self.client.force_login(self.user)
        self.lab = lab
        if role:
            Membership.objects.create(user=self.user, lab=lab, role=role)

    def call(self, method, path, data=None, *, personal=False):
        headers = {} if personal or not self.lab else {"HTTP_X_SOLVIO_LAB": str(self.lab.pk)}
        kind = {"content_type": "application/json"} if data is not None else {}
        return getattr(self.client, method)("/api/files" + path, data or {}, **kind, **headers)

    def add(self, name, data=TABLE, project=None, folder="", previous=None, *, personal=False):
        headers = {} if personal or not self.lab else {"HTTP_X_SOLVIO_LAB": str(self.lab.pk)}
        form = {"file": SimpleUploadedFile(name, data), "folder": folder}
        if project:
            form["project"] = str(project)
        if previous:
            form["previous"] = previous
        return self.client.post("/api/files", form, **headers)

    def files(self, **options):
        return {f["name"]: f for f in self.call("get", "", **options).json()["files"]}

    def remove(self, file):
        return self.call("delete", "/" + file["id"], {"previous": file["versions"][0]["id"]})

    def change(self, file, **data):
        return self.call("patch", "/" + file["id"], {"previous": file["versions"][0]["id"], **data})

    def deleted(self, **options):
        return {f["name"]: f for f in self.call("get", "/deleted", **options).json()["files"]}


@pytest.fixture
def team(store):
    owner = Person("owner")
    lab = Lab.objects.create(owner=owner.user, name="Sleep lab")
    owner.lab = lab
    people = [owner, *(Person(role, lab, role) for role in ("editor", "reader"))]
    return [*people, Person("outsider")]


def test_lab_files_follow_the_role_of_each_member(team):
    owner, editor, reader, outsider = team
    project = Project.objects.create(owner=owner.user, lab=owner.lab, title="lab")
    assert editor.add("codebook.csv", project="lab", folder="Reference").status_code == 200
    assert owner.add("roster.csv", project="lab").status_code == 200
    # A project called "lab" doesn't take the name of the lab's own space.
    assert owner.add("roster.csv", project=project.pk).status_code == 200
    assert reader.add("mine.csv", project="lab").status_code == 403
    assert editor.add("mine.csv").status_code == 400
    items = {f["mention"]: f for f in reader.call("get", "").json()["files"]}
    assert set(items) == {
        "@lab/Reference/codebook.csv",
        "@lab/roster.csv",
        f"@lab~{project.pk.hex}/roster.csv",
    }
    codebook = items["@lab/Reference/codebook.csv"]
    assert (codebook["project"], codebook["folder"], codebook["by"]) == (
        None,
        "Reference",
        "editor",
    )
    assert not any(f["remove"] for f in items.values())
    url = "/versions/" + codebook["versions"][0]["id"]
    assert reader.call("get", url).content == TABLE
    assert outsider.call("get", url).status_code == 404
    assert reader.call("get", url, personal=True).status_code == 404
    assert not outsider.call("get", "").json()["files"]
    assert reader.change(codebook, name="other.csv").status_code == 403
    assert reader.remove(codebook).status_code == 403

    roster = items["@lab/roster.csv"]
    assert editor.change(roster, folder="Reference").status_code == 200
    assert editor.remove(roster).status_code == 403
    assert editor.remove(codebook).status_code == 200
    assert reader.call("get", url).status_code == 404
    assert not reader.deleted()["codebook.csv"]["remove"]
    assert reader.call("post", "/deleted/" + codebook["id"]).status_code == 403
    # Only what nobody else added to belongs to the editor.
    assert owner.remove(roster).status_code == 200
    assert editor.call("post", "/deleted/" + roster["id"]).status_code == 403
    assert editor.call("delete", "/deleted/" + roster["id"]).status_code == 403
    assert editor.call("post", "/deleted/" + codebook["id"]).status_code == 200
    assert reader.call("get", url).content == TABLE
    later = owner.add(
        "codebook.csv",
        b"x\n1\n",
        project="lab",
        folder="Reference",
        previous=codebook["versions"][0]["id"],
    )
    assert later.status_code == 200
    assert editor.remove(editor.files()["codebook.csv"]).status_code == 403
    actions = set(owner.lab.events.values_list("action", flat=True))
    assert {"library.move", "library.delete", "library.restore"} <= actions


def test_restricted_projects_stay_hidden_from_other_members(team):
    owner, editor, *_ = team
    project = Project.objects.create(owner=owner.user, lab=owner.lab, title="Closed")
    owner.add("closed.csv", project=project.pk, folder="Private")
    file = owner.files()["closed.csv"]
    ProjectRestriction.objects.create(project_id=project.pk, lab=owner.lab)
    listed = editor.call("get", "").json()
    assert not listed["files"] and not listed["folders"]
    for method, data in (("post", {}), ("patch", {"to": "Open"}), ("delete", {})):
        folder = {"project": str(project.pk), "path": "Private", **data}
        assert editor.call(method, "/folders", folder).status_code == 404
    owner.remove(file)
    assert not editor.deleted()
    assert editor.call("post", "/deleted/" + file["id"]).status_code == 404
    assert editor.call("get", f"/versions/{file['versions'][0]['id']}/preview").status_code == 404


def test_folders(store):
    me = Person("me")
    for bad in ("/a", "a/", "a//b", "..", ".hidden", "a/../b", " a", "a@b", "a#b", "a?", "x" * 61):
        assert not valid_folder(bad), bad
    assert not valid_folder("a/b/c/d/e/f")
    assert me.add("a.csv", folder="../secret").status_code == 400
    assert me.add("a.csv", folder="Base line/Été").status_code == 200
    assert me.add("a.csv", folder="base line").status_code == 200
    assert me.add("a.csv").status_code == 200
    assert me.add("a.csv").status_code == 409
    assert {f["mention"] for f in me.call("get", "").json()["files"]} == {
        "@me/a.csv",
        "@me/base%20line/a.csv",
        "@me/Base%20line/%C3%89t%C3%A9/a.csv",
    }
    assert me.call("post", "/folders", {"path": "Empty"}).status_code == 200
    assert me.call("post", "/folders", {"path": "Empty"}).status_code == 409
    move = {"path": "Base line", "to": "First/Base"}
    assert me.call("patch", "/folders", {**move, "to": "Empty"}).status_code == 409
    assert me.call("patch", "/folders", {**move, "to": "Base line/In"}).status_code == 400
    assert me.call("patch", "/folders", {**move, "to": "a/b/c/d/e"}).status_code == 400
    listed = me.call("patch", "/folders", move).json()
    # Another folder whose name differs only in case stays where it was.
    assert {f["path"] for f in listed["folders"]} == {
        "Empty",
        "First",
        "First/Base",
        "First/Base/Été",
        "base line",
    }
    assert {f["folder"] for f in listed["files"]} == {"", "base line", "First/Base/Été"}
    listed = me.call("delete", "/folders", {"path": "First"}).json()
    assert {f["path"] for f in listed["folders"]} == {"Empty", "base line"}
    [gone] = me.deleted().values()
    listed = me.call("post", "/deleted/" + gone["id"]).json()
    assert "First/Base/Été" in {f["path"] for f in listed["folders"]}


def test_a_file_that_is_still_arriving_moves_with_its_folder(team):
    owner, editor, _, _ = team
    first = editor.add("data.csv", project="lab", folder="Raw/Deep").json()["files"][0]
    new = b"x\n1\n"
    details = dict(size=len(new), modified=1, project="lab", folder="Raw/Deep")

    def begin(name, **more):
        path = (
            "/uploads/"
            + editor.call("post", "/uploads", {"name": name, **details, **more}).json()["id"]
        )
        sent = editor.client.put(
            "/api/files" + path + "/1",
            new,
            content_type="application/octet-stream",
            HTTP_X_SOLVIO_LAB=str(editor.lab.pk),
        )
        assert sent.status_code == 200, sent.content
        return path

    before = first["versions"][0]["id"]
    version = begin("data.csv", previous=before)
    other, last = begin("other.csv"), begin("last.csv", folder="Raw data")
    move = {"project": "lab", "path": "Raw", "to": "Baseline"}
    # The deepest folder of an upload has to stay valid too.
    assert owner.call("patch", "/folders", {**move, "to": "a/b/c/d/e"}).status_code == 400
    assert owner.call("patch", "/folders", move).status_code == 200
    assert editor.call("post", other, {}).status_code == 200
    file = editor.files()["data.csv"]
    assert editor.change(file, name="renamed.csv", folder="").status_code == 200
    listed = editor.call("post", version, {})
    assert listed.status_code == 200, listed.content
    files = editor.files()
    assert (files["other.csv"]["folder"], files["renamed.csv"]["folder"]) == ("Baseline/Deep", "")
    assert [v["number"] for v in files["renamed.csv"]["versions"]] == [2, 1]
    assert {f["path"] for f in listed.json()["folders"]} == {"Baseline", "Baseline/Deep"}
    # A folder whose name only begins the same stays.
    assert editor.call("post", last, {}).status_code == 200
    assert editor.files()["last.csv"]["folder"] == "Raw data"


def test_a_file_is_not_restored_into_a_full_space(store, monkeypatch):
    me = Person("me")
    me.add("a.csv")
    first = me.files()["a.csv"]
    me.remove(first)
    me.add("b.csv")
    monkeypatch.setattr(research_files, "MAX_FILES", 1)
    full = me.call("post", "/deleted/" + first["id"])
    assert full.status_code == 409 and "limit" in full.json()["error"]
    monkeypatch.setattr(research_files, "MAX_FILES", 2)
    assert me.call("post", "/deleted/" + first["id"]).status_code == 200


def test_an_editor_deletes_only_a_folder_of_their_own_files(team):
    owner, editor, reader, _ = team
    editor.add("mine.csv", project="lab", folder="Shared")
    owner.add("theirs.csv", project="lab", folder="Shared/Deep")
    folder = {"project": "lab", "path": "Shared"}
    assert reader.call("post", "/folders", folder).status_code == 403
    assert editor.call("delete", "/folders", folder).status_code == 403
    assert len(editor.files()) == 2
    assert editor.remove(editor.files()["mine.csv"]).status_code == 200
    assert editor.call("delete", "/folders", folder).status_code == 403
    assert owner.call("delete", "/folders", folder).status_code == 200
    assert not owner.files() and len(owner.deleted()) == 2


def test_a_deleted_file_can_be_restored_until_its_time_is_over(store, settings):
    me = Person("me")
    me.add("a.csv")
    first = me.files()["a.csv"]
    version = first["versions"][0]["id"]
    assert me.remove(first).status_code == 200
    assert not me.files()
    assert me.call("get", "/versions/" + version).status_code == 404
    assert me.change(first, name="b.csv").status_code == 404
    # The name is free again, so restoring must not hide the newer file.
    assert me.add("a.csv", b"x\n1\n").status_code == 200
    again = me.call("post", "/deleted/" + first["id"])
    assert again.status_code == 409 and "newer file" in again.json()["error"]
    assert me.change(me.files()["a.csv"], name="new.csv").status_code == 200
    assert me.call("post", "/deleted/" + first["id"]).status_code == 200
    assert me.call("get", "/versions/" + version).content == TABLE

    other = Person("other")
    me.remove(first)
    assert not other.deleted()
    assert other.call("delete", "/deleted/" + first["id"]).status_code == 404
    LibraryFile.objects.filter(pk=first["id"]).update(
        deleted=timezone.now() - timedelta(days=settings.LIBRARY_KEEP_DELETED, minutes=1)
    )
    # It is over even before the cleanup has run.
    assert not me.deleted()
    assert me.call("post", "/deleted/" + first["id"]).status_code == 404
    assert objects(store) == 2
    call_command("clean_library")
    assert objects(store) == 1
    assert purge() == 0 and LibraryFile.objects.count() == 1


def test_a_full_space_first_removes_files_that_can_no_longer_be_restored(store, settings):
    me = Person("me")
    settings.LIBRARY_QUOTA = len(TABLE)
    me.add("a.csv")
    me.remove(me.files()["a.csv"])
    full = me.add("b.csv")
    assert full.status_code == 413 and "recently deleted" in full.json()["error"]
    LibraryFile.objects.update(deleted=timezone.now() - timedelta(days=31))
    assert me.add("b.csv").status_code == 200


def test_copying_between_personal_and_lab_files(team):
    owner, editor, reader, outsider = team
    project = Project.objects.create(owner=owner.user, lab=owner.lab, title="Trial")
    editor.add("mine.csv", personal=True)
    original = editor.files(personal=True)["mine.csv"]
    mine = original["versions"][0]
    copy = "/versions/" + mine["id"] + "/copy"
    lab = str(owner.lab.pk)
    to = {"lab": lab, "project": "lab", "folder": "From me"}
    assert editor.call("post", copy, to, personal=True).json() == {}
    assert editor.call("post", copy, to, personal=True).status_code == 409
    assert reader.files()["mine.csv"]["folder"] == "From me"
    shared = "/versions/" + reader.files()["mine.csv"]["versions"][0]["id"] + "/copy"
    assert reader.call("post", shared, {"lab": lab, "project": str(project.pk)}).status_code == 403
    assert reader.call("post", shared, {}).status_code == 200
    # A copy has its own contents.
    gone = editor.call("delete", "/" + original["id"], {"previous": mine["id"]}, personal=True)
    assert gone.status_code == 200
    assert editor.call("delete", "/deleted/" + original["id"], personal=True).status_code == 200
    assert reader.call("get", shared.removesuffix("/copy")).content == TABLE
    assert reader.files(personal=True)["mine.csv"]["versions"][0]["sha256"] == mine["sha256"]
    assert outsider.call("post", shared, {}).status_code == 404
    outsider.add("theirs.csv")
    theirs = "/versions/" + outsider.files()["theirs.csv"]["versions"][0]["id"] + "/copy"
    assert outsider.call("post", theirs, to).status_code == 404
    assert outsider.call("post", theirs, {"lab": "nonsense"}).status_code == 404
    assert outsider.call("post", theirs, {"project": str(project.pk)}).status_code == 404


def test_preview_shows_only_the_beginning(store):
    me = Person("me")
    rows = b"id,note\n" + b"".join(b"%d,%s\n" % (i, b"x" * 300) for i in range(2000))

    def preview(name, data):
        me.add(name, data)
        version = me.files()[name]["versions"][0]["id"]
        return me.call("get", f"/versions/{version}/preview").json()

    seen = preview("long.csv", rows)
    assert seen["columns"] == ["id", "note"] and seen["more"]
    assert len(seen["rows"]) == 20 and seen["rows"][-1] == ["19", "x" * 120]
    assert preview("packed.csv.gz", gzip.compress(rows)) == seen
    assert preview("short.tsv", b"a\tb\n1\t2\n") == {
        "kind": "table",
        "columns": ["a", "b"],
        "rows": [["1", "2"]],
        "more": False,
    }
    assert preview("notes.txt", b"one\ntwo\n") == {
        "kind": "text",
        "text": "one\ntwo",
        "more": False,
    }
    assert preview("wide.json", b"[" + b"1," * 90000)["text"] == "[" + ("1," * 200)[:399]
    assert preview("broken.csv.gz", b"not gzip") == {"kind": None}
    # Only a worker opens single-cell files, and there is none.
    refused = preview("cells.h5ad", b"\x89HDF")
    assert refused["kind"] is None and "No worker is available here" in refused["why"]


def test_a_file_belongs_to_exactly_one_space(team):
    owner, *_ = team
    for extra in ({}, {"owner": owner.user, "lab": owner.lab}):
        for model, label in ((LibraryFile, "name"), (LibraryFolder, "path")):
            with pytest.raises(IntegrityError), transaction.atomic():
                model.objects.create(**extra, **{label: "a.csv"})


def test_deleting_an_analysis_input_stops_new_uses_until_it_is_restored(team, monkeypatch):
    from solvio.library_storage import store_id
    from solvio.models import LibraryVersion

    owner, *_ = team
    project = Project.objects.create(owner=owner.user, lab=owner.lab, title="Trial")
    owner.add("a.csv", project=project.pk)
    file = owner.files()["a.csv"]
    from types import SimpleNamespace

    from django.http import Http404

    from solvio.lab_compute import storage_source

    version = LibraryVersion.objects.get(store=store_id())
    pin = SimpleNamespace(id=str(version.pk), number=1, sha256=version.sha256, name="a.csv")
    assert storage_source(project.pk, pin) == version
    owner.remove(file)
    with pytest.raises(Http404):
        storage_source(project.pk, pin)
    owner.call("post", "/deleted/" + file["id"])
    assert storage_source(project.pk, pin) == version


def test_a_study_check_refuses_two_tables_with_the_same_name(store):
    owner = Person("owner")
    pins = []
    for folder in ("", "After"):
        response = owner.add("sleep.csv", b"id,week\n1,0\n2,0\n", folder=folder)
        assert response.status_code == 200
        file = next(f for f in response.json()["files"] if f["folder"] == folder)
        version = file["versions"][0]
        pins.append(dict(id=version["id"], number=1, name="sleep.csv", sha256=version["sha256"]))
    response = owner.call("post", "/validate-study", {"sources": pins, "protocol": None})
    assert response.status_code == 409 and "same name" in response.json()["error"]
