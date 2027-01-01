"""Saving public studies to Files: whole or not at all, after interruptions and access changes."""

import asyncio
import csv
import gzip
import io
import threading
import time
from datetime import timedelta

import httpx
import pytest
from asgiref.sync import async_to_sync, sync_to_async
from django.utils import timezone

from solvio import dataset_copies, dataset_groups, dataset_records, geo_files
from solvio import geo_records as geo
from solvio import library_storage as storage
from solvio.models import (
    DatasetCopy,
    Lab,
    LibraryFile,
    LibraryRemoval,
    LibraryVersion,
    Membership,
    PublicDataset,
)
from solvio.search_policy import load_search
from tests.geo_samples import Server, numbers, people, series
from tests.test_file_spaces import Person, store  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)
STUDY = "GSE900001"
ROWS = numbers(["p1_at", "p2_at", *(f"x{i}_at" for i in range(600))], 3)
MATRIX = geo.matrix_folder(STUDY) + STUDY + "_series_matrix.txt.gz"
SEQUENCING = "Expression profiling by high throughput sequencing"
FACTS = [["smoking: current", "smoking: never", "smoking: never"]]


@pytest.fixture
def ncbi(monkeypatch, store):  # noqa: F811
    async def now():
        pass

    server = Server()
    server.study(STUDY, series(STUDY, people(3), rows=ROWS, facts=FACTS))
    real = httpx.AsyncClient
    for module in (dataset_copies, dataset_records):
        fake = type("Fake", (), {k: getattr(httpx, k) for k in ("HTTPError", "HTTPStatusError")})
        fake.AsyncClient = lambda **options: real(transport=httpx.MockTransport(server))
        monkeypatch.setattr(module, "httpx", fake)
    monkeypatch.setattr(geo_files, "pace", now)
    monkeypatch.setattr(geo_files, "WAIT", 0)
    return server


@pytest.fixture
def ann(ncbi):
    return Person("ann")


def call(person, method, path="copies", data=None):
    headers = {"HTTP_X_SOLVIO_LAB": str(person.lab.pk)} if person.lab else {}
    kind = {"content_type": "application/json"} if data is not None else {}
    return getattr(person.client, method)(
        "/api/public-datasets/" + path, data or {}, **kind, **headers
    )


def ask(person, **data):
    return call(person, "post", data={"accession": STUDY, **data})


def work():
    async_to_sync(dataset_copies.poll)()


def due():
    """Let the lease of a waiting copy end."""
    DatasetCopy.objects.update(claimed=timezone.now() - timedelta(hours=1))


def table(person, name):
    file = person.files()[name]
    data = person.client.get(
        f"/api/files/versions/{file['versions'][0]['id']}",
        **({"HTTP_X_SOLVIO_LAB": str(person.lab.pk)} if person.lab else {}),
    )
    raw = b"".join(data.streaming_content) if data.streaming else data.content
    text = gzip.decompress(raw) if name.endswith(".gz") else raw
    return list(csv.reader(io.StringIO(text.decode())))


def ranges(server):
    return [r.headers.get("range") for r in server.requests if str(r.url) == MATRIX]


def test_a_study_becomes_two_files(ann, ncbi):
    answer = ask(ann)
    assert answer.status_code == 200, answer.json()
    work()
    (copy,) = call(ann, "get").json()["copies"]
    assert (copy["state"], copy["problem"], copy["folder"]) == ("ready", "", "Public data/" + STUDY)
    files = ann.files()
    assert set(files) == {STUDY + "_samples.csv", STUDY + "_values.csv.gz"}
    assert {f["folder"] for f in files.values()} == {"Public data/" + STUDY}
    assert table(ann, STUDY + "_samples.csv")[1:] == [
        [s, t, "Airway cells", "Homo sapiens", "GPL570", fact[9:]]
        for (s, t), fact in zip(people(3), FACTS[0], strict=True)
    ]
    head, *rows = table(ann, STUDY + "_values.csv.gz")
    assert head == ["probe", "gene", *(s for s, _ in people(3))]
    assert [[r[0], *map(float, r[2:])] for r in rows] == ROWS
    assert [r[1] for r in rows[:3]] == ["TP53", "EGFR; ERBB2", ""]
    # Where each file came from is kept with it.
    version = files[STUDY + "_values.csv.gz"]["versions"][0]
    assert version["study"] == STUDY
    origin = ann.call("get", f"/versions/{version['id']}/origin").json()
    assert (origin["kind"], origin["from"], origin["rows"]) == ("dataset", MATRIX, len(ROWS))
    assert "samples" not in origin
    (saved,) = call(ann, "get").json()["saved"]
    assert (saved["accession"], saved["count"], len(saved["files"])) == (STUDY, 3, 2)
    assert not any(dataset_copies.workplace().iterdir())


def test_saving_again_adds_a_version_only_after_a_change(ann, ncbi):
    ask(ann)
    work()
    ask(ann)
    work()
    assert {len(f["versions"]) for f in ann.files().values()} == {1}
    ncbi.study(STUDY, series(STUDY, people(3), rows=ROWS[:-1], facts=FACTS))
    ask(ann)
    work()
    counts = {name: len(f["versions"]) for name, f in ann.files().items()}
    assert counts == {STUDY + "_samples.csv": 1, STUDY + "_values.csv.gz": 2}


def test_each_chip_gets_its_own_pair_of_files(ann, ncbi):
    ncbi.files.pop(MATRIX)
    texts = [
        series(STUDY, people(2), rows=[["p1_at", 1, 2]]),
        series(STUDY, people(2, start=3), rows=[["p1_at", 3, 4]], platform="GPL96"),
    ]
    ncbi.study(STUDY, *texts)
    ask(ann)
    work()
    assert set(ann.files()) == {
        f"{STUDY}_{chip}_{table}"
        for chip in ("GPL570", "GPL96")
        for table in ("samples.csv", "values.csv.gz")
    }
    assert call(ann, "get").json()["saved"][0]["count"] == 4


def test_samples_and_values_are_in_the_same_order(ann, ncbi):
    text = series(STUDY, people(3), rows=[], strategy="RNA-Seq", kind=SEQUENCING)
    ncbi.study(STUDY, text, counts="GeneID\tGSM900003\tGSM900001\n7157\t12\t0\n1956\t3\t4\n")
    ask(ann)
    work()
    values = table(ann, STUDY + "_values.csv.gz")
    assert values[:2] == [
        ["gene_id", "gene", "GSM900003", "GSM900001"],
        ["7157", "TP53", "12", "0"],
    ]
    samples = table(ann, STUDY + "_samples.csv")
    assert [[r[0], r[-1]] for r in samples] == [
        ["sample", "has_values"],
        ["GSM900003", "yes"],
        ["GSM900001", "yes"],
        ["GSM900002", "no"],
    ]


# Interruptions


def test_a_broken_connection_continues_where_it_stopped(ann, ncbi):
    ask(ann)
    # The first request reads the head of the record. The next ones copy the file.
    ncbi.cuts[MATRIX] = [None, 3000, 2000]
    work()
    assert ranges(ncbi) == [None, None, "bytes=3000-", "bytes=5000-"]
    assert [[r[0], *map(float, r[2:])] for r in table(ann, STUDY + "_values.csv.gz")[1:]] == ROWS


def stop_during(monkeypatch, stage):
    """Make the worker stop at the first sign of a stage."""
    say = dataset_copies.Progress.say

    async def stopping(self, **fields):
        await say(self, **fields)
        if fields.get("stage") == stage:
            monkeypatch.setattr(dataset_copies.Progress, "say", say)
            raise asyncio.CancelledError

    monkeypatch.setattr(dataset_copies.Progress, "say", stopping)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(dataset_copies.poll())


@pytest.mark.parametrize("stage", ["copying", "genes", "checking", "saving"])
def test_a_stopped_worker_goes_on_after_its_restart(ann, ncbi, monkeypatch, stage):
    ask(ann)
    stop_during(monkeypatch, stage)
    row = DatasetCopy.objects.get()
    assert (row.state, row.claimed, row.tries) == ("waiting", None, 0)
    assert not LibraryFile.objects.exists()
    before = len(ranges(ncbi))
    work()
    assert DatasetCopy.objects.get().state == "ready"
    # The head of the record is read again. The values are copied once.
    assert len(ranges(ncbi)) - before == (2 if stage == "copying" else 1)
    assert len(ann.files()) == 2


def test_a_file_that_changed_meanwhile_is_copied_from_the_start(ann, ncbi):
    place = dataset_copies.workplace() / "x"
    place.mkdir(parents=True)

    async def copy():
        async with httpx.AsyncClient(transport=httpx.MockTransport(ncbi)) as client:
            return await geo_files.copy(client, MATRIX, place / "values", most=10**9)

    whole = ncbi.files[MATRIX]
    ncbi.cuts[MATRIX] = [500] * geo_files.TRIES
    with pytest.raises(httpx.ReadError):
        async_to_sync(copy)()
    assert 0 < (place / "values").stat().st_size < len(whole)
    ncbi.changed = "Mon, 05 Oct 2026 10:00:00 GMT"
    ncbi.requests.clear()
    async_to_sync(copy)()
    assert (place / "values").read_bytes() == whole
    # It asked for the rest, and the server sent the whole new file.
    assert ranges(ncbi)[0].startswith("bytes=")


def test_a_copy_waits_while_ncbi_is_down(ann, ncbi):
    ask(ann)
    ncbi.down = True
    work()
    (copy,) = call(ann, "get").json()["copies"]
    assert (copy["state"], copy["stage"]) == ("waiting", "away")
    ncbi.down = False
    work()
    assert DatasetCopy.objects.get().state == "waiting", "It waits for the end of its lease."
    due()
    work()
    assert DatasetCopy.objects.get().state == "ready"
    DatasetCopy.objects.all().delete()
    ncbi.down = True
    ask(ann)
    for _ in range(dataset_copies.TRIES):
        work()
        due()
    row = DatasetCopy.objects.get()
    assert (row.state, row.problem) == ("failed", geo.PROBLEMS["away"])
    # The person can try again.
    ncbi.down = False
    ask(ann)
    work()
    assert DatasetCopy.objects.get().state == "ready"


def test_a_canceled_copy_leaves_nothing(ann, ncbi, monkeypatch):
    ask(ann)
    say = dataset_copies.Progress.say

    async def cancel(self, **fields):
        if fields.get("stage") == "checking":
            await dataset_copies.sync_to_async(DatasetCopy.objects.all().delete)()
        await say(self, **fields)

    monkeypatch.setattr(dataset_copies.Progress, "say", cancel)
    work()
    assert not LibraryFile.objects.exists() and not LibraryVersion.objects.exists()
    assert not any(dataset_copies.workplace().iterdir())


# What can't be saved


def test_a_study_without_usable_values_says_why(ann, ncbi):
    ncbi.study(STUDY, series(STUDY, people(3)), authors={STUDY + "_RAW.tar": b"x"})
    ask(ann)
    work()
    row = DatasetCopy.objects.get()
    assert (row.state, row.problem) == ("failed", geo.PROBLEMS["raw"])
    assert not LibraryFile.objects.exists()


def test_a_table_with_fewer_rows_than_the_record_says_is_refused(ann, ncbi):
    text = series(STUDY, people(3), rows=ROWS)
    ncbi.study(STUDY, text.replace(f'"{len(ROWS)}"', f'"{len(ROWS) + 1}"'))
    ask(ann)
    work()
    assert DatasetCopy.objects.get().problem == dataset_copies.STATED["short"]
    # A new try doesn't reuse the copy that was no good.
    assert not any(dataset_copies.workplace().iterdir())
    ncbi.study(STUDY, text)
    ask(ann)
    work()
    assert (DatasetCopy.objects.get().state, ranges(ncbi)[-1]) == ("ready", None)


def test_both_tables_are_saved_or_none(ann, ncbi, settings):
    # Only the table of the samples fits.
    settings.LIBRARY_QUOTA = 2000
    ask(ann)
    work()
    row = DatasetCopy.objects.get()
    assert row.state == "failed" and "not enough space" in row.problem
    assert not LibraryFile.objects.exists()


def test_the_limit_for_one_study(ann, ncbi, settings):
    settings.DATASET_MAX_COPY = 100
    ask(ann)
    work()
    assert DatasetCopy.objects.get().problem == geo.PROBLEMS["large"]
    settings.DATASET_MAX_COPY = 0
    assert ask(ann).status_code == 403


def test_a_file_of_the_person_is_never_covered(ann, ncbi):
    ann.add(STUDY + "_samples.csv", folder="Mine")
    ask(ann, folder="Mine")
    work()
    assert "already in Mine. Rename or move it" in DatasetCopy.objects.get().problem
    assert len(ann.files()) == 1


# Access


@pytest.fixture
def lab(ann):
    lab = Lab.objects.create(name="Lab", owner=ann.user)
    ann.lab = lab
    return lab


def test_a_lab_has_one_copy_for_everyone(ann, lab):
    bob = Person("bob", lab, "editor")
    eve = Person("eve", lab, "reader")
    assert ask(bob, project="lab").status_code == 200
    assert ask(eve, project="lab").status_code == 403
    assert ask(bob).status_code == 400, "A lab has no personal space."
    work()
    assert set(eve.files()) == {STUDY + "_samples.csv", STUDY + "_values.csv.gz"}
    # Only the person who asked sees the copy itself.
    assert (len(call(bob, "get").json()["copies"]), call(eve, "get").json()["copies"]) == (1, [])
    assert call(eve, "get").json()["saved"]


@pytest.mark.parametrize("lost", ["member", "geo", "active"])
def test_access_is_checked_again_before_saving(ann, lab, monkeypatch, lost):
    bob = Person("bob", lab, "editor")
    ask(bob, project="lab")
    say = dataset_copies.Progress.say

    def lose():
        if lost == "member":
            Membership.objects.all().delete()
        elif lost == "geo":
            Lab.objects.update(search_policy={})
        else:
            type(bob.user).objects.filter(pk=bob.user.pk).update(is_active=False)

    async def losing(self, **fields):
        await say(self, **fields)
        if fields.get("stage") == "copying":
            await dataset_copies.sync_to_async(lose)()

    monkeypatch.setattr(dataset_copies.Progress, "say", losing)
    work()
    row = DatasetCopy.objects.get()
    assert (row.state, row.problem) == ("failed", dataset_copies.STATED["access"])
    assert not LibraryFile.objects.exists()


def test_a_workspace_without_geo_can_not_look_or_save(ann, lab, settings):
    lab.search_policy = {"PubMed": "NCBI"}
    lab.save()
    assert ask(ann, project="lab").status_code == 403
    assert call(ann, "get", STUDY).status_code == 403
    ann.lab = None
    settings.SEARCH_SERVICES = load_search({"SOLVIO_SEARCH_SERVICES": "europe_pmc"})
    assert ask(ann).status_code == 403


def test_the_interface_knows_what_this_server_can_do(ann, lab, settings, monkeypatch):
    def told(person):
        extra = {"HTTP_X_SOLVIO_LAB": str(person.lab.pk)} if person.lab else {}
        return person.client.get("/api/workspace", **extra).json()["publicDatasets"]

    offer = {"collections": ["GEO", "CELLxGENE", "cBioPortal"], "mostGenes": 100}
    assert told(ann) == {"save": True, **offer}
    settings.DATASET_MAX_COPY = 0
    assert told(ann) == {"save": False, **offer}
    assert ask(ann).status_code == 403
    settings.DATASET_MAX_COPY = 1 << 30
    # A restricted database doesn't let the worker write files.
    monkeypatch.setattr(dataset_copies, "supported", lambda: False)
    assert told(ann) == {"save": False, **offer}
    assert ask(ann).status_code == 403
    settings.SEARCH_SERVICES = load_search({"SOLVIO_SEARCH_SERVICES": "europe_pmc"})
    assert told(ann) is None


def test_another_person_can_not_stop_a_copy(ann, lab):
    bob = Person("bob", lab, "editor")
    ask(ann, project="lab")
    pk = str(DatasetCopy.objects.get().pk)
    assert call(bob, "delete", "copies/" + pk).status_code == 404
    assert call(ann, "delete", "copies/" + pk).status_code == 200
    assert not DatasetCopy.objects.exists()


@pytest.mark.parametrize("number", ["", "GSE", "GSM12", "GSE1/../../x", 5, None])
def test_only_numbers_of_studies_are_accepted(ann, number):
    assert ask(ann, accession=number).status_code == 400


# Looking a study up


def look(person, path=STUDY):
    return call(person, "get", path).json()


def test_a_study_is_looked_up_by_the_worker_and_kept_for_everyone(ann, ncbi):
    assert look(ann) == {"state": "reading"}
    async_to_sync(dataset_records.poll)()
    found = look(ann)
    assert found["state"] == "ready"
    study = found["study"]
    assert (study["count"], study["problem"], study["platforms"]) == (3, "", ["GPL570"])
    assert study["facts"][1] == {
        "name": "smoking",
        "known": 3,
        "values": [["never", 2], ["current", 1]],
    }
    assert len(study["rows"]) == 3 and study["columns"][-1] == "smoking"
    asked = len(ncbi.requests)
    assert look(Person("bob"))["state"] == "ready"
    async_to_sync(dataset_records.poll)()
    assert len(ncbi.requests) == asked
    # Nothing in the table says who looked.
    assert {f.name for f in PublicDataset._meta.fields} == {
        *("accession", "asked", "claimed", "fetched", "used", "problem", "content")
    }


def test_an_unknown_study_says_so_and_can_be_asked_again(ann, ncbi):
    look(ann, "GSE900009")
    async_to_sync(dataset_records.poll)()
    assert look(ann, "GSE900009") == {"state": "failed", "problem": geo.PROBLEMS["missing"]}
    PublicDataset.objects.update(fetched=timezone.now() - timedelta(hours=2))
    ncbi.study("GSE900009", series("GSE900009", people(2)))
    assert look(ann, "GSE900009") == {"state": "reading"}
    async_to_sync(dataset_records.poll)()
    assert look(ann, "GSE900009")["state"] == "ready"


def test_guests_have_no_public_datasets(ncbi, client):
    assert client.get("/api/public-datasets/" + STUDY).status_code in (401, 403, 404)
    assert client.get("/api/public-datasets/copies").status_code in (401, 403, 404)


def test_records_that_nobody_uses_are_removed(ann, monkeypatch):
    look(ann)
    PublicDataset.objects.update(used=timezone.now() - timedelta(days=40))
    monkeypatch.setattr(dataset_records, "_cleaned", 0.0)
    dataset_records.purge()
    assert not PublicDataset.objects.exists()


def test_large_files_go_to_a_bucket_in_parts(ann, monkeypatch, tmp_path):
    sent = []
    path = tmp_path / "values"
    path.write_bytes(b"abc")
    monkeypatch.setattr(storage, "remote", lambda version: True)
    monkeypatch.setattr(storage, "send_file", lambda path, version, stop: sent.append(path))
    storage.store_file(path, LibraryVersion(suffix=".gz", store=storage.folder_id()))
    assert sent == [path]


# Storing the tables


def contents(store):  # noqa: F811
    """The stored objects, without the working files of copies."""
    return [p for p in store.rglob("*") if p.is_file() and "copies" not in p.parts]


def test_nothing_else_waits_while_the_tables_are_stored(ann, monkeypatch):
    real = storage.store_file

    def slow(*args):
        time.sleep(0.4)
        real(*args)

    monkeypatch.setattr(storage, "store_file", slow)
    ask(ann)

    async def both():
        copying, longest = asyncio.create_task(dataset_copies.poll()), 0
        while not copying.done():
            start = time.monotonic()
            await sync_to_async(lambda: None)()
            longest = max(longest, time.monotonic() - start)
            await asyncio.sleep(0.01)
        await copying
        return longest

    assert asyncio.run(both()) < 0.3
    assert DatasetCopy.objects.get().state == "ready"


def test_a_copy_keeps_its_claim_while_its_tables_are_stored(ann, monkeypatch):
    real, wait, others = storage.store_file, asyncio.wait, []
    renew, renewed = dataset_copies.extend, threading.Event()
    monkeypatch.setattr(
        dataset_copies.asyncio, "wait", lambda tasks, timeout: wait(tasks, timeout=0.02)
    )

    def extend(row, fields):
        if kept := renew(row, fields):
            renewed.set()
        return kept

    def slow(*args):
        # Only what is renewed from here on counts. Reading the claim in this thread could lock it.
        renewed.clear()
        others.append(renewed.wait(5))
        real(*args)

    monkeypatch.setattr(dataset_copies, "extend", extend)
    monkeypatch.setattr(storage, "store_file", slow)
    ask(ann)
    work()
    assert others == [True, True] and DatasetCopy.objects.get().state == "ready"


def test_a_stopped_worker_ends_the_transfer_and_removes_what_arrived(ann, store, monkeypatch):  # noqa: F811
    real, started, ended = storage.store_file, threading.Event(), []

    def slow(path, version, stop):
        real(path, version)
        started.set()
        ended.append(stop.wait(5))

    monkeypatch.setattr(storage, "store_file", slow)
    ask(ann)

    async def stop():
        copying = asyncio.create_task(dataset_copies.poll())
        await asyncio.to_thread(started.wait, 5)
        copying.cancel()
        await asyncio.gather(copying, return_exceptions=True)

    asyncio.run(stop())
    row = DatasetCopy.objects.get()
    assert (row.state, row.claimed, row.tries, row.result) == ("waiting", None, 0, None)
    assert ended == [True] and not contents(store) and not LibraryRemoval.objects.exists()
    monkeypatch.setattr(storage, "store_file", real)
    work()
    assert len(contents(store)) == 2


def killed(monkeypatch, where):
    """Let the worker die at this place, without a chance to clean up."""

    class Dead(BaseException):
        pass

    def dying(*args):
        where(*args)
        raise Dead

    monkeypatch.setattr(storage, "store_file", dying)
    monkeypatch.setattr(dataset_copies, "unused", lambda *args: None)
    with pytest.raises(Dead):
        work()
    monkeypatch.undo()


def test_what_a_killed_worker_left_is_removed(ann, ncbi, store):  # noqa: F811
    real = storage.store_file
    ask(ann)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(geo_files, "WAIT", 0)
        unused = dataset_copies.unused
        killed(patch, real)
    assert dataset_copies.unused is unused
    assert len(contents(store)) == 1 and not LibraryFile.objects.exists()
    (copy,) = call(ann, "get").json()["copies"]
    assert copy["result"] is None
    due()
    call(ann, "delete", "copies/" + copy["id"])
    assert not contents(store)


def test_a_study_that_stops_the_worker_again_and_again_is_given_up(ann):
    ask(ann)
    for _ in range(dataset_copies.TRIES):
        assert dataset_copies.claim()
        due()
    assert dataset_copies.claim() is None
    row = DatasetCopy.objects.get()
    assert (row.state, row.problem) == ("failed", dataset_copies.STATED["killed"])


def test_all_tables_of_a_study_have_to_fit(ann, ncbi, settings):
    ncbi.files.pop(MATRIX)
    chips = [
        series(STUDY, people(3, 1 + 3 * n), rows=numbers(["p1_at"] * 400, 3, n), platform=chip)
        for n, chip in enumerate(["GPL570", "GPL96", "GPL97"])
    ]
    ncbi.study(STUDY, *chips)
    settings.LIBRARY_QUOTA = 9_000
    ask(ann)
    work()
    row = DatasetCopy.objects.get()
    assert (row.state, row.problem) == ("failed", dataset_copies.files.NO_SPACE)
    assert not LibraryFile.objects.exists()
    settings.LIBRARY_QUOTA = 30_000
    ask(ann)
    work()
    assert sum(LibraryVersion.objects.values_list("size", flat=True)) > 9_000


def test_a_full_space_is_told_before_anything_is_copied(ann, ncbi, settings):
    look(ann)
    async_to_sync(dataset_records.poll)()
    settings.LIBRARY_QUOTA = 1000
    answer = ask(ann)
    assert (answer.status_code, answer.json()["error"]) == (413, dataset_copies.files.NO_SPACE)
    assert not DatasetCopy.objects.exists()


def test_a_full_disk_says_so_and_is_not_kept_full(ann, monkeypatch):
    def full(*args, **kwargs):
        raise OSError(dataset_copies.errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(geo_files, "copy_once", full)
    ask(ann)
    work()
    row = DatasetCopy.objects.get()
    assert (row.state, row.problem) == ("failed", dataset_copies.STATED["disk"])
    assert not (dataset_copies.workplace() / str(row.pk)).exists()


def test_infinite_values_do_not_stop_a_study(ann, ncbi):
    rows = [["p1_at", "-Inf", 2, 3], *ROWS[1:]]
    ncbi.study(STUDY, series(STUDY, people(3), rows=rows, facts=FACTS))
    ask(ann)
    work()
    assert DatasetCopy.objects.get().state == "ready"
    origin = LibraryVersion.objects.get(origin__table="values").origin
    assert origin["infinite"] == 1 and origin["low"] > 0
    assert "1 value is -Inf or Inf" in dataset_groups.scale(origin)


def test_a_record_with_a_zero_character_can_be_kept(ann, ncbi):
    text = series(STUDY, people(3), rows=ROWS, facts=[["smoking: a\0b"] * 3])
    ncbi.study(STUDY, text)
    look(ann)
    async_to_sync(dataset_records.poll)()
    assert "\0" not in str(PublicDataset.objects.get().content)


def test_looking_up_many_studies_has_a_limit(ann):
    answers = [
        call(ann, "get", f"GSE{n}").status_code for n in range(1, dataset_records.LOOKUPS + 2)
    ]
    assert answers[:-1] == [200] * dataset_records.LOOKUPS and answers[-1] == 429
    # A study that is here or on its way can still be opened.
    assert call(ann, "get", "GSE1").status_code == 200


def test_a_record_that_can_not_be_kept_does_not_read_forever(ann, monkeypatch):
    look(ann)
    monkeypatch.setattr(geo, "pack", lambda record: {"bad": float("nan")})
    async_to_sync(dataset_records.poll)()
    assert look(ann)["state"] == "failed"
