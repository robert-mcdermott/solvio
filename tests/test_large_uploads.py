"""Uploads in parts, space limits, and moving from a folder to a bucket."""

import hashlib
import json
import os
import uuid
from datetime import timedelta
from io import BytesIO, StringIO
from pathlib import Path

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError
from django.core.management import CommandError, call_command
from django.utils import timezone

from solvio import library_storage as storage
from solvio import library_uploads as uploads
from solvio import research_files
from solvio.library_metadata import column_names
from solvio.management.commands import check_storage, move_files
from solvio.models import (
    Lab,
    LibraryFile,
    LibraryRemoval,
    LibraryUpload,
    LibraryVersion,
    Project,
)
from tests.test_file_spaces import Person

pytestmark = pytest.mark.django_db(transaction=True)
LIVE = os.getenv("SOLVIO_TEST_S3_BUCKET")
# A bucket needs parts of at least 5 MiB. Smaller ones keep the other tests fast.
PART = (5 if LIVE else 1) << 20
DATA = b"person,sleep\n" + bytes(range(97, 122)) * ((2 * PART + PART // 3) // 25)


def refused(code):
    return ClientError({"Error": {"Code": code}}, "Operation")


class Bucket:
    """The parts of S3 that Solvio uses, in memory."""

    def __init__(self):
        self.objects, self.begun, self.drops = {}, {}, 0

    def put_object(self, *, Bucket, Key, Body):
        self.objects[Key] = Body if isinstance(Body, bytes) else Body.read()

    def upload_fileobj(self, stream, bucket, name, Config=None):
        self.objects[name] = stream.read()

    def copy(self, source, bucket, name, Config=None):
        self.objects[name] = self.objects[source["Key"]]

    def head_object(self, *, Bucket, Key):
        if Key not in self.objects:
            raise refused("404")

    def get_object(self, *, Bucket, Key, Range="bytes=0-"):
        if Key not in self.objects:
            raise refused("NoSuchKey")
        body = BytesIO(self.objects[Key][int(Range[6:-1]) :])
        if self.drops:
            self.drops -= 1
            whole = body.read
            body.read = lambda size: whole(size // 2) if body.tell() == 0 else self.fail()
        return {"Body": body}

    def fail(self):
        raise ReadTimeoutError(endpoint_url="bucket")

    def delete_object(self, *, Bucket, Key):
        self.objects.pop(Key, None)

    def create_multipart_upload(self, *, Bucket, Key):
        self.begun[key := uuid.uuid4().hex] = {}
        return {"UploadId": key}

    def upload_part(self, *, Bucket, Key, UploadId, PartNumber, Body):
        if UploadId not in self.begun:
            raise refused("NoSuchUpload")
        self.begun[UploadId][PartNumber] = Body
        return {"ETag": hashlib.md5(Body).hexdigest()}

    def complete_multipart_upload(self, *, Bucket, Key, UploadId, MultipartUpload):
        if UploadId not in self.begun:
            raise refused("NoSuchUpload")
        stored = self.begun[UploadId]
        for part in MultipartUpload["Parts"]:
            if hashlib.md5(stored.get(part["PartNumber"], b"")).hexdigest() != part["ETag"]:
                raise refused("InvalidPart")
        numbers = [part["PartNumber"] for part in MultipartUpload["Parts"]]
        assert numbers == sorted(numbers)
        self.objects[Key] = b"".join(stored[n] for n in numbers)
        del self.begun[UploadId]

    def abort_multipart_upload(self, *, Bucket, Key, UploadId):
        if self.begun.pop(UploadId, None) is None:
            raise refused("NoSuchUpload")


@pytest.fixture(params=["folder", "bucket"])
def place(request, tmp_path, settings, monkeypatch):
    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    settings.LIBRARY_QUOTA = 0
    monkeypatch.setattr(uploads, "PART", PART)
    monkeypatch.setattr(storage.time, "sleep", lambda seconds: None)
    uploads.checks.clear()
    if request.param == "folder":
        return tmp_path
    if LIVE:
        from benchmarks.live_storage import use_bucket

        return use_bucket(request, settings, monkeypatch)
    return use(settings, monkeypatch)


def use(settings, monkeypatch):
    bucket = Bucket()
    settings.LIBRARY_BUCKET = "test-research"
    monkeypatch.setattr(storage, "client", lambda: bucket)
    return bucket


@pytest.fixture
def team(place):
    owner = Person("owner")
    owner.lab = lab = Lab.objects.create(owner=owner.user, name="Sleep lab")
    return [owner, *(Person(role, lab, role) for role in ("editor", "reader")), Person("outsider")]


def stored(place):
    if isinstance(place, Bucket):
        return len(place.objects) + len(place.begun)
    return len(place) if isinstance(place, dict) else sum(p.is_file() for p in place.rglob("*"))


def start(person, name="large.csv", data=DATA, **more):
    return person.call("post", "/uploads", {"name": name, "size": len(data), "modified": 5, **more})


def send(person, upload, *numbers, data=DATA):
    for number in numbers:
        response = person.client.put(
            f"/api/files/uploads/{upload['id']}/{number}",
            data[(number - 1) * upload["part"] : number * upload["part"]],
            content_type="application/octet-stream",
            **({"HTTP_X_SOLVIO_LAB": str(person.lab.pk)} if person.lab else {}),
        )
        assert response.status_code == 200, response.content
    return response.json()


def finish(person, upload, **more):
    return person.call("post", "/uploads/" + upload["id"], more)


def whole(person, name="large.csv", data=DATA, **more):
    upload = start(person, name, data, **more).json()
    send(person, upload, *upload["missing"], data=data)
    return finish(person, upload)


def content(response):
    return b"".join(response.streaming_content) if response.streaming else response.content


def test_an_upload_continues_after_an_interruption(place):
    person = Person("owner")
    upload = start(person, folder="Baseline").json()
    assert upload["part"] == PART and upload["missing"] == [1, 2, 3]
    assert send(person, upload, 3)["received"] == len(DATA) - 2 * PART
    send(person, upload, 1)
    # The browser was closed. Choosing the same file again finds the same upload.
    again = start(person, folder="Baseline").json()
    assert again["id"] == upload["id"] and again["missing"] == [2]
    assert start(person, folder="Baseline", modified=6).json()["id"] != upload["id"]
    assert finish(person, upload).json()["missing"] == [2]
    listed = person.call("get", "").json()
    assert not listed["files"] and listed["uploads"][0]["received"] == len(DATA) - PART
    assert listed["used"] == [{"project": None, "size": 2 * len(DATA)}]
    send(person, upload, 2)
    # Sending a part twice does no harm.
    send(person, upload, 2)
    done = finish(person, upload).json()
    file = done["files"][0]
    assert file["mention"] == "@me/Baseline/large.csv"
    assert file["columns"] == ["person", "sleep"]
    version = file["versions"][0]
    assert version["id"] == upload["id"]
    assert (version["size"], version["sha256"]) == (len(DATA), hashlib.sha256(DATA).hexdigest())
    assert content(person.call("get", "/versions/" + version["id"])) == DATA
    assert len(done["uploads"]) == 1 and not LibraryRemoval.objects.exists()
    assert finish(person, upload).status_code == 404
    assert not uploads.checks


def test_a_canceled_or_forgotten_upload_leaves_nothing_behind(place):
    person = Person("owner")
    upload = start(person).json()
    send(person, upload, 1)
    assert person.call("delete", "/uploads/" + upload["id"]).json()["uploads"] == []
    assert not stored(place)
    send(person, start(person).json(), 1)
    LibraryUpload.objects.update(updated=timezone.now() - timedelta(days=6))
    research_files.purge()
    assert LibraryUpload.objects.count() == 1
    LibraryUpload.objects.update(updated=timezone.now() - timedelta(days=8))
    research_files.purge()
    assert not LibraryUpload.objects.exists() and not LibraryRemoval.objects.exists()
    assert not stored(place)
    project = Project.objects.create(owner=person.user, title="Trial")
    send(person, start(person, project=str(project.pk)).json(), 1)
    project.delete()
    assert not LibraryUpload.objects.exists() and not stored(place)


def test_only_editors_upload_and_only_to_their_own_uploads(team):
    owner, editor, reader, outsider = team
    upload = start(editor, project="lab").json()
    assert start(reader, project="lab").status_code == 403
    assert start(outsider, project="lab").status_code == 404
    for person in (owner, reader, outsider):
        assert person.call("get", "/uploads/" + upload["id"]).status_code == 404
        assert not person.call("get", "").json()["uploads"]
    assert finish(owner, upload).status_code == 404
    # Its size counts for everyone who shares the space.
    assert owner.call("get", "").json()["used"] == [{"project": None, "size": len(DATA)}]
    send(editor, upload, 1, 2, 3)
    done = finish(editor, upload).json()["files"][0]
    assert done["mention"] == "@lab/large.csv" and done["by"] == "editor"
    assert reader.call("get", "/versions/" + upload["id"]).status_code == 200
    editor.user.membership_set.all().delete()
    assert start(editor, project="lab").status_code == 404


def test_space_is_reserved_while_a_file_arrives(place, settings):
    person = Person("owner")
    settings.LIBRARY_PERSONAL_SPACE = 2 * len(DATA)
    first = start(person, "a.csv").json()
    assert start(person, "b.csv").status_code == 200
    full = start(person, "c.csv")
    assert full.status_code == 413 and "unfinished uploads" in full.json()["error"]
    # A project has its own space.
    project = Project.objects.create(owner=person.user, title="Trial")
    assert start(person, "c.csv", project=str(project.pk)).status_code == 200
    # The space that this file reserved is enough to finish it.
    send(person, first, 1, 2, 3)
    done = finish(person, first).json()
    assert {u["project"]: u["size"] for u in done["used"]} == {
        None: 2 * len(DATA),
        str(project.pk): len(DATA),
    }
    settings.LIBRARY_QUOTA = 5
    assert person.add("small.csv").status_code == 413
    settings.LIBRARY_MAX_FILE = len(DATA) - 1
    assert start(person, "d.csv").status_code == 413


@pytest.mark.parametrize(
    "change",
    [
        {"name": "../a.csv"},
        {"name": 4},
        {"size": 0},
        {"size": "9"},
        {"size": True},
        {"folder": "a//b"},
        {"release": "one"},
        {"release": 7, "previous": "x"},
        {"project": "none"},
    ],
)
def test_an_upload_needs_valid_details(place, change):
    response = start(Person("owner"), **change)
    assert response.status_code in (400, 404, 409, 413) and not stored(place)


def test_a_damaged_part_is_refused(place):
    person = Person("owner")
    upload = start(person).json()
    for number, data in ((1, DATA[:-1]), (1, DATA[: PART - 1]), (4, b"x"), (0, b"x"), (3, b"")):
        response = person.client.put(
            f"/api/files/uploads/{upload['id']}/{number}",
            data,
            content_type="application/octet-stream",
        )
        assert response.status_code == 400
    assert finish(person, upload).json()["missing"] == [1, 2, 3]


def test_a_file_that_appeared_meanwhile_is_not_replaced(place):
    person = Person("owner")
    upload = start(person).json()
    send(person, upload, 1, 2, 3)
    small = person.add("large.csv").json()["files"][0]["versions"][0]["id"]
    response = finish(person, upload)
    assert response.status_code == 409 and LibraryUpload.objects.exists()
    # The person decides to add it as a newer version.
    file = finish(person, upload, previous=small).json()["files"][0]
    assert [v["number"] for v in file["versions"]] == [2, 1]
    assert file["versions"][0]["id"] == upload["id"]


def test_a_new_version_can_have_a_release_label(place):
    person = Person("owner")
    first = person.add("large.csv").json()["files"][0]["versions"][0]["id"]
    done = whole(person, previous=first, release="wave-2").json()["files"][0]["versions"]
    assert done[0]["release"] == "wave-2" and done[0]["number"] == 2
    assert start(person, previous=str(uuid.uuid4()), modified=9).status_code == 409


def test_a_label_that_was_used_meanwhile_can_be_dropped(place):
    person = Person("owner")
    first = person.add("large.csv").json()["files"][0]["versions"][0]["id"]
    upload = start(person, previous=first, release="wave-2").json()
    send(person, upload, 1, 2, 3)
    taken = whole(person, data=b"x\n1\n", modified=9, previous=first, release="wave-2")
    assert taken.status_code == 200, taken.content
    assert finish(person, upload).status_code == 409
    second = taken.json()["files"][0]["versions"][0]["id"]
    refused = finish(person, upload, previous=second)
    assert refused.status_code == 422 and "release" in refused.json()["error"]
    done = finish(person, upload, previous=second, release=None).json()["files"][0]["versions"]
    assert [(v["number"], v.get("release")) for v in done] == [(3, None), (2, "wave-2"), (1, None)]


def test_a_full_disk_stops_uploads_but_keeps_what_arrived(place, monkeypatch):
    person = Person("owner")
    upload = start(person).json()
    send(person, upload, 1)
    monkeypatch.setattr(storage, "free_space", lambda: 0)
    in_bucket = not isinstance(place, os.PathLike)
    expected = 200 if in_bucket else 507
    assert start(person, "other.csv").status_code == expected
    assert person.add("small.csv").status_code == expected
    response = person.client.put(
        f"/api/files/uploads/{upload['id']}/2",
        DATA[PART : 2 * PART],
        content_type="application/octet-stream",
    )
    assert response.status_code == expected
    monkeypatch.undo()
    assert LibraryUpload.objects.get(pk=upload["id"]).parts


def test_another_web_process_waits_for_a_running_check(place, monkeypatch):
    person = Person("owner")
    upload = start(person).json()
    send(person, upload, 1, 2, 3)
    LibraryUpload.objects.update(checker="other", checked=7, checked_at=timezone.now())
    assert finish(person, upload).json()["checking"] == 7 and not uploads.checks
    # That process stopped.
    LibraryUpload.objects.update(checked_at=timezone.now() - timedelta(minutes=2))
    monkeypatch.setattr(uploads, "WAIT", 0)
    release = uploads.threading.Event()
    assemble = storage.assemble
    monkeypatch.setattr(storage, "assemble", lambda u: (release.wait(9), assemble(u)))
    assert finish(person, upload).json()["checking"] == 0
    release.set()
    monkeypatch.setattr(uploads, "WAIT", 30)
    assert finish(person, upload).json()["files"]


def test_a_check_that_fails_can_be_repeated(place, monkeypatch):
    person = Person("owner")
    upload = start(person).json()
    send(person, upload, 1, 2, 3)
    assemble = storage.assemble

    def fail(item):
        raise OSError("gone")

    monkeypatch.setattr(storage, "assemble", fail)
    assert finish(person, upload).status_code == 503
    # A mistake in Solvio isn't an outage, so the log names it.
    monkeypatch.setattr(storage, "assemble", assemble)
    monkeypatch.setattr(uploads, "column_names", lambda *a, **k: [][0])
    monkeypatch.setattr(uploads.log, "error", lambda *a, exc_info: noted.append(exc_info))
    noted = []
    wrong = finish(person, upload)
    assert wrong.status_code == 400 and "log of the server" in wrong.json()["error"]
    assert isinstance(noted[0], IndexError)
    monkeypatch.setattr(uploads, "column_names", column_names)
    # Finishing the parts twice in the bucket is harmless.
    assemble(LibraryUpload.objects.get())
    assert finish(person, upload).json()["files"]


@pytest.fixture
def bucket(tmp_path, settings, monkeypatch):
    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_QUOTA = 0
    monkeypatch.setattr(uploads, "PART", PART)
    monkeypatch.setattr(storage.time, "sleep", lambda seconds: None)
    uploads.checks.clear()
    return use(settings, monkeypatch)


def test_an_upload_that_the_bucket_dropped_starts_over(bucket, monkeypatch):
    person = Person("owner")
    upload = start(person).json()
    send(person, upload, 1)
    bucket.begun.clear()
    lost = LibraryUpload.objects.get()
    assert send(person, upload, 2)["missing"] == [1, 2, 3]
    # Parts that were on their way at the same time don't start it over again.
    write_part = storage.write_part
    for late in (storage.PartsLost, "tag"):
        restarted = LibraryUpload.objects.get()

        def delayed(item, number, data, late=late):
            LibraryUpload.objects.update(multipart="newer")
            if late is storage.PartsLost:
                raise late
            return late

        monkeypatch.setattr(storage, "write_part", delayed)
        assert send(person, upload, 3)["missing"] == [1, 2, 3]
        assert LibraryUpload.objects.get().multipart == "newer" and len(bucket.begun) == 1
        LibraryUpload.objects.update(multipart=restarted.multipart)
    monkeypatch.setattr(storage, "write_part", write_part)
    assert restarted.multipart != lost.multipart
    send(person, upload, 1, 2, 3)
    next(iter(bucket.begun.values()))[2] = b"changed"
    assert finish(person, upload).json()["missing"] == [1, 2, 3]
    send(person, upload, 1, 2, 3)
    assert finish(person, upload).json()["files"]


def test_a_lost_connection_to_the_bucket_continues(bucket):
    person = Person("owner")
    upload = start(person).json()
    send(person, upload, 1, 2, 3)
    bucket.drops = 3
    assert finish(person, upload).json()["files"][0]["versions"][0]["sha256"] == (
        hashlib.sha256(DATA).hexdigest()
    )


def test_a_large_download_ends_early_if_it_was_changed(place, monkeypatch):
    if LIVE and isinstance(place, dict):
        pytest.skip("Changes stored objects")
    monkeypatch.setattr(research_files, "MAX_SIZE", PART)
    person = Person("owner")
    path = "/versions/" + whole(person).json()["files"][0]["versions"][0]["id"]
    response = person.call("get", path)
    assert response.streaming and content(response) == DATA
    assert int(response["Content-Length"]) == len(DATA)
    changed = DATA[:-1] + b"?"
    if isinstance(place, Bucket):
        place.objects = dict.fromkeys(place.objects, changed)
    else:
        kept = next(p for p in place.rglob("*.csv"))
        # A checked file is protected against a part that arrives late.
        assert kept.stat().st_mode & 0o777 == 0o400
        kept.chmod(0o600)
        kept.write_bytes(changed)
    received = 0
    with pytest.raises(OSError):
        for chunk in person.call("get", path).streaming_content:
            received += len(chunk)
    assert received < len(DATA)


def test_a_large_copy_has_its_own_life(place, monkeypatch):
    monkeypatch.setattr(research_files, "MAX_SIZE", PART)
    person = Person("owner")
    project = Project.objects.create(owner=person.user, title="Trial")
    file = whole(person).json()["files"][0]
    version = file["versions"][0]["id"]
    copied = person.call("post", f"/versions/{version}/copy", {"project": str(project.pk)})
    assert copied.status_code == 200
    person.remove(file)
    person.call("delete", "/deleted/" + file["id"])
    assert stored(place) == 1
    twin = LibraryVersion.objects.get()
    assert twin.columns == ["person", "sleep"]
    assert content(person.call("get", f"/versions/{twin.pk}")) == DATA


@pytest.fixture
def folder(tmp_path, settings, monkeypatch):
    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    settings.LIBRARY_QUOTA = 0
    monkeypatch.setattr(uploads, "PART", PART)
    uploads.checks.clear()
    return tmp_path


def run(command, *args):
    out = StringIO()
    try:
        call_command(command, *args, stdout=out, stderr=out)
    except CommandError as exc:
        return out.getvalue() + str(exc), False
    return out.getvalue(), True


def test_files_move_to_a_bucket_while_people_use_them(folder, settings, monkeypatch):
    person = Person("owner")
    assert not run("move_files")[1]
    names = ["a.csv", "b.csv", "c.csv", "d.csv"]
    for name in names:
        person.add(name, name.encode())
    arriving = start(person).json()
    bucket = use(settings, monkeypatch)
    # Before the move, the files in the folder still work, and new ones go to the bucket.
    assert person.add("new.csv").status_code == 200 and len(bucket.objects) == 1
    versions = {name: f["versions"][0]["id"] for name, f in person.files().items()}

    def readable():
        for name in names:
            assert content(person.call("get", "/versions/" + versions[name])) == name.encode()

    readable()
    text, _ = run("move_files", "--dry-run")
    assert text.startswith("4 file versions") and len(bucket.objects) == 1
    # Stop twice: before a copy is complete, and after it but before it is in use.
    send_file, copies = storage.send, []

    def interrupted(source, target):
        copies.append(source.pk)
        if len(copies) == 2:
            raise KeyboardInterrupt
        send_file(source, target)

    monkeypatch.setattr(storage, "send", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run("move_files")
    readable()
    read = storage.Checked.read

    def stop(self, size=storage.CHUNK):
        raise KeyboardInterrupt

    monkeypatch.setattr(storage.Checked, "read", stop)
    with pytest.raises(KeyboardInterrupt):
        run("move_files")
    monkeypatch.setattr(storage.Checked, "read", read)
    readable()
    assert LibraryVersion.objects.filter(store=storage.folder_id()).count() == 3
    text, done = run("move_files")
    assert done and "Moved 3 file versions" in text and "1 unfinished uploads" in text
    readable()
    # An upload that began in the folder ends there, and a last run moves it.
    send(person, arriving, 1, 2, 3)
    assert finish(person, arriving).json()["files"]
    text, done = run("move_files")
    assert done and "Nothing in" in text
    assert set(LibraryVersion.objects.values_list("store", flat=True)) == {storage.store_id()}
    assert len(bucket.objects) == 6
    # Deleting a moved file also removes the copy that is left in the folder.
    file = person.files()["a.csv"]
    left = len(list(folder.rglob("*.csv")))
    person.remove(file)
    person.call("delete", "/deleted/" + file["id"])
    assert len(list(folder.rglob("*.csv"))) == left - 1 and len(bucket.objects) == 5


def test_an_account_that_sees_only_some_files_cannot_move_them(folder, settings, monkeypatch):
    for module in (move_files, check_storage):
        assert module.sees_everything()
        monkeypatch.setattr(module, "sees_everything", lambda: False)
    assert "maintenance role" in run("check_storage")[0]
    use(settings, monkeypatch)
    text, done = run("move_files")
    assert not done and "maintenance role" in text and "needed" not in text


def test_a_damaged_or_deleted_file_does_not_stop_a_move(folder, settings, monkeypatch):
    person = Person("owner")
    for name in ("a.csv", "b.csv", "c.csv"):
        person.add(name)
    first, second, third = LibraryVersion.objects.order_by("created")
    (folder / storage.key(first)).write_bytes(b"changed")
    bucket = use(settings, monkeypatch)
    send_file = storage.send

    def delete_meanwhile(source, target):
        send_file(source, target)
        if source.pk == second.pk:
            LibraryFile.objects.get(pk=source.file_id).delete()

    monkeypatch.setattr(storage, "send", delete_meanwhile)
    text, done = run("move_files")
    assert not done and str(first.pk) in text and "Moved 1 file versions" in text
    first.refresh_from_db()
    assert first.store == storage.folder_id()
    # The deleted file is in neither place.
    assert storage.key(third) in bucket.objects and storage.key(second) not in bucket.objects
    assert not (folder / storage.key(second)).exists()


def test_check_storage_says_what_to_fix(folder, settings, monkeypatch):
    text, done = run("check_storage")
    assert done and "There is room for" in text and not list(folder.rglob("*.check"))
    folder.chmod(0o755)
    assert "may open the folder" not in run("check_storage")[0]
    # Every folder above it lets others in too.
    with monkeypatch.context() as m:
        m.setattr(Path, "parents", property(lambda p: ()))
        assert "may open the folder" in run("check_storage")[0]
    Person("owner").add("a.csv")
    monkeypatch.setattr(storage, "free_space", lambda: 0)
    text, done = run("check_storage")
    assert not done and "almost full" in text and "1 file versions are in this place" in text
    bucket = use(settings, monkeypatch)
    settings.LIBRARY_ENDPOINT = "http://files.example"
    answers = dict(
        get_public_access_block=refused("NoSuchPublicAccessBlockConfiguration"),
        get_bucket_encryption=refused("AccessDenied"),
        get_bucket_policy={"Policy": json.dumps({"Condition": "aws:SecureTransport"})},
        get_bucket_lifecycle_configuration={
            "Rules": [
                {
                    "Status": "Enabled",
                    "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 2},
                }
            ]
        },
        get_bucket_versioning={"Status": "Enabled"},
    )

    def reply(answer):
        def method(Bucket):
            if isinstance(answer, Exception):
                raise answer
            return answer

        return method

    for name, answer in answers.items():
        setattr(bucket, name, reply(answer))
    text, done = run("check_storage")
    assert not done and "3 to fix" not in text and "2 to fix" in text
    for part in (
        "Use an https:// endpoint",
        "can be made public",
        "Could not read the encryption",
        "after 2 days",
        "keeps deleted files forever",
        "run move_files",
    ):
        assert part in text, part
    assert not bucket.objects and not bucket.begun
    monkeypatch.setattr(bucket, "upload_part", reply(refused("AccessDenied")), raising=False)
    bucket.upload_part = lambda **values: (_ for _ in ()).throw(refused("AccessDenied"))
    text, done = run("check_storage")
    assert "could not receive a file in parts: AccessDenied. Allow s3:PutObject" in text
    assert not done and not bucket.objects and not bucket.begun
    settings.LIBRARY_ROOT = folder / "other"
    assert "a place that these settings don't include" in run("check_storage")[0]
