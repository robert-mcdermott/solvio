"""Questions about files that stay on a worker: fetching, checks, access and deletion."""

import base64
import gzip
import hashlib
import json
import os
import subprocess
import sys
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone

from solvio import code_chat, code_files, code_runs, large_files, worker_pool
from solvio.code_contract import profile
from solvio.models import CodeInput, CodeRun, ComputeAgent, LibraryFile, LibraryVersion, Turn
from tests.test_code_chat import (  # noqa: F401
    desk,
    final,
    native_pool,
    program,
    result,
    shared,
)
from tests.test_research_tasks import lead, look, one_by_one, reported, states  # noqa: F401

pytestmark = pytest.mark.django_db
# Four columns and 400 rows. Its size stands for a file over 50 MB.
ROWS = [
    f"{i},{'AB'[i % 2]},{'' if i % 40 == 0 else i % 7 + i % 2},{'FM'[i % 3 // 2]}"
    for i in range(400)
]
BIG = ("id,arm,change,sex\n" + "\n".join(ROWS) + "\n").encode()
SPACE = 10**12


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def bench(desk, monkeypatch, tmp_path, settings):  # noqa: F811
    """A worker that keeps files, and a limit that makes small ones large."""
    d = desk
    settings.LIBRARY_ROOT = tmp_path / "library"
    monkeypatch.setattr(code_files, "MAX_INPUT", 1000)
    monkeypatch.setattr(code_chat, "MAX_INPUT", 1000)
    monkeypatch.setattr(large_files, "PART", 1500)
    d.kept, d.held, d.parts = {}, "", []
    before = list(Turn.objects.values_list("pk", flat=True))
    d.turns = lambda: Turn.objects.exclude(pk__in=before)
    d.ready["HTTP_X_SOLVIO_FILES"] = str(SPACE)
    ComputeAgent.objects.update(file_space=SPACE)
    lab = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}

    def save(name="big.csv", data=BIG, space="", client=None):
        form = {"file": SimpleUploadedFile(name, data), **({"project": "lab"} if space else {})}
        answer = (client or d.client).post("/api/files", form, **(lab if space else {}))
        assert answer.status_code == 200, answer.content
        return next(f for f in answer.json()["files"] if f["name"] == name)

    def attach(file, **headers):
        body = {"version": file["versions"][0]["id"]}
        return d.client.post("/api/code/inputs", body, content_type="application/json", **headers)

    def part(sha256, offset=0, **extra):
        headers = {k: v for k, v in d.pool.headers.items()}
        headers.update(HTTP_X_SOLVIO_FILE=sha256, HTTP_X_SOLVIO_OFFSET=str(offset), **extra)
        return Client().get("/api/worker/file", **headers)

    def tell(files, **extra):
        body = json.dumps(dict(files=files))
        headers = {**d.pool.headers, **extra}
        return Client().post("/api/worker/files", body, content_type="application/json", **headers)

    def fetch():
        """Get the files of the next job, as the agent does. Return the reply after that."""
        offer = d.pool.poll(**d.ready)
        while offer["X-Solvio-Action"] == "files":
            for f in json.loads(offer.content):
                data = d.kept.get(f["sha256"], b"")
                while len(data) < f["size"]:
                    d.parts.append(len(data))
                    answer = part(f["sha256"], len(data))
                    assert answer.status_code == 200
                    data += answer.content
                assert digest(data) == f["sha256"]
                d.kept[f["sha256"]] = data
            tell(list(d.kept))
            offer = d.pool.poll(**{**d.ready, "HTTP_X_SOLVIO_HELD": offer["X-Solvio-Key"]})
        d.held = offer.get("X-Solvio-Key", "")
        return offer

    def finish(offer, files=(), **changes):
        job = json.loads(gzip.decompress(offer.content))
        reply = dict(
            request=offer["X-Solvio-Checksum"],
            run=job["key"],
            exit=0,
            reason="ok",
            seconds=2.0,
            stdout="",
            stderr="",
            files=[
                dict(name=n, size=len(b), sha256=digest(b), data=base64.b64encode(b).decode())
                for n, b in dict(files).items()
            ],
            rejected=[],
        )
        body = json.dumps({**reply, **changes}).encode()
        done = d.pool.poll(offer["X-Solvio-Key"], "complete", body, **d.ready)
        assert done["X-Solvio-Action"] == "ack"
        return job

    def describe(**about):
        """The worker reads the new files of a question."""
        d.step()
        offer = fetch()
        asked = given(offer, "solvio_describe.json")
        found = {k: about.get(k) or profile("t.csv", d.kept[k]) for k in asked}
        return finish(offer, {"files.json": json.dumps(found).encode()})

    d.save, d.attach, d.part, d.tell = save, attach, part, tell
    d.fetch, d.finish, d.describe, d.in_lab = fetch, finish, describe, lab
    return d


def given(offer, name):
    job = json.loads(gzip.decompress(offer.content))
    return json.loads(next(base64.b64decode(f["data"]) for f in job["files"] if f["name"] == name))


def analysed(**changes):
    rows = [dict(file="big.csv", read=400, used=390, excluded=[dict(reason="no change", n=10)])]
    groups = [
        dict(label=f"arm {a}", file="big.csv", where=dict(arm=a), n=n)
        for a, n in (("A", 190), ("B", 200))
    ]
    return result(**{**dict(rows=rows, groups=groups, files=[]), **changes})


COUNTED = {
    "big.csv": [
        dict(where=dict(arm="A"), alike=200, exact=200, filled=[[["change"], 190]], unknown=[]),
        dict(where=dict(arm="B"), alike=200, exact=200, filled=[], unknown=[]),
    ]
}


def output(found=COUNTED, **changes):
    files = {"result.json": json.dumps(analysed(**changes)).encode(), "means.csv": b"a,b\n1,2\n"}
    return files | ({code_files.COUNTS: json.dumps(found).encode()} if found is not None else {})


def test_a_question_about_a_large_file(bench):
    d = bench
    file = d.save()
    item = d.attach(file)
    # Nothing was read yet, so there are no columns to show.
    assert item.status_code == 200 and "columns" not in item.json() and item.json()["mounted"]
    assert bytes(CodeInput.objects.get().data) == b""
    turn = Turn.objects.get(pk=d.ask(files=[item.json()["id"]]).json()["id"])
    job = d.describe()
    assert d.parts == list(range(0, len(BIG), 1500)) and list(d.kept.values()) == [BIG]
    assert job["program"] == large_files.READER.read_text()
    d.script = [program("big"), final("B exceeded A by 3.0.")]
    d.step()
    turn.refresh_from_db()
    version = LibraryVersion.objects.get(file__name="big.csv")
    assert version.profile["rows"] == 400
    assert version.columns == ["id", "arm", "change", "sex"]
    assert turn.plan["generated"]["files"][0]["columns"][2]["blank"] == 10
    # The model learns what the file holds, how large it is and how to read it.
    asked = d.sent[0][0]
    assert "Large files: in/big.csv (1 MB)" in asked and "8 GB of memory" in asked
    assert '"rows": 400' in asked and "chunksize" in asked
    offer = d.fetch()
    # The worker had the file already, and the program finds it under its own name.
    assert len(d.parts) == len(range(0, len(BIG), 1500))
    spec = given(offer, "solvio_packed.json")
    assert spec["links"] == {"big.csv": "/files/" + digest(BIG)} and spec["program"] == "big\n"
    assert spec["seconds"] == 585 and spec["reader"] == large_files.READER.read_text()
    job = d.finish(offer, output())
    assert job["program"] == code_files.LINK
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert turn.status == "complete" and plan["passed"], plan["checks"]
    sizes = next(c for c in plan["checks"] if c["name"] == "Group sizes match the file")
    assert not sizes["problems"] and not sizes.get("skipped")
    # Solvio's own counts and the first look are not shown as part of the answer.
    assert [o["name"] for o in plan["outputs"]] == ["means.csv"]
    assert code_files.COUNTS not in d.sent[1][2]
    shown = d.client.get(f"/api/code/analyses/{turn.pk}").json()["attempts"]
    assert [a["program"] for a in shown] == ["big\n"] and plan["runs"] == 1


def test_the_next_question_starts_at_once(bench):
    d = bench
    file = d.save()
    for n in range(2):
        item = d.attach(file).json()
        assert ("columns" in item) == bool(n)
        d.ask(files=[item["id"]])
        if not n:
            d.describe()
        d.script = [program(), final("B exceeded A by 3.0.")]
        d.step()
        d.finish(d.fetch(), output())
        d.step()
    assert d.turns().filter(status="complete").count() == 2
    assert CodeRun.objects.filter(plan__purpose=large_files.PURPOSE).count() == 1


@pytest.mark.parametrize(
    "found, said",
    [
        (dict(where=dict(arm="B"), alike=150, exact=150, filled=[[["change"], 140]]), "has 150"),
        (dict(where=dict(arm="B"), alike=0, exact=0), "no row of big.csv"),
        (dict(where=dict(arm="B"), alike=None), "a column that big.csv does not have"),
    ],
)
def test_wrong_groups_in_a_large_file_are_noticed(bench, found, said):
    d = bench
    d.ask(files=[d.attach(d.save()).json()["id"]])
    d.describe()
    d.script = [program(), program("again")]
    d.step()
    d.finish(d.fetch(), output({"big.csv": [COUNTED["big.csv"][0], found]}))
    d.step()
    assert said in d.sent[1][2]


@pytest.mark.parametrize("found", [None, "not a table of counts"])
def test_a_missing_count_is_said_and_costs_nothing(bench, found):
    d = bench
    turn = Turn.objects.get(pk=d.ask(files=[d.attach(d.save()).json()["id"]]).json()["id"])
    d.describe()
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    d.finish(d.fetch(), output(found))
    d.step()
    turn.refresh_from_db()
    checks = {c["name"]: c for c in turn.plan["generated"]["checks"]}
    sizes = checks["Group sizes match the file"]
    assert turn.status == "complete" and sizes["skipped"] and "no time left" in sizes["note"]
    assert "Group sizes match the file: There was no time left" in turn.answer


def test_the_checks_run_the_program_again_on_the_same_file(bench):
    d = bench
    d.ask(files=[d.attach(d.save()).json()["id"]], check=True)
    d.describe()
    d.script = [program(), final("B exceeded A by 3.0."), program("second")]
    d.step()
    d.finish(d.fetch(), output())
    d.step()
    offers = {}
    for _ in range(2):
        offer = d.fetch()
        spec = given(offer, "solvio_packed.json")
        offers[spec["program"]] = spec
        if spec["program"] == "second\n":
            assert spec["reader"] and "Large files" in d.sent[-1][0]
            d.finish(offer, output())
            continue
        again = given(offer, "solvio_checks.json")
        assert again["runs"] == {"same": 1} and not spec["reader"]
        assert again["files"] == [dict(name="big.csv", linked=True, shuffle=[])]
        estimates = [
            {k: e.get(k) for k in ("name", "value", "low", "high", "p")}
            for e in analysed()["estimates"]
        ]
        report = dict(runs=[dict(kind="same", seed=0, state="ok", estimates=estimates)])
        d.finish(offer, {"checks.json": json.dumps(report).encode()})
    assert len(offers) == 2
    d.step()
    plan = d.turns().get().plan["generated"]
    checks = {c["name"]: c for c in plan["checks"]}
    assert "once" in checks["Gives the same numbers when run again"]["note"]
    for name in ("Numbers come from the data", "Finds no effect when the outcome is shuffled"):
        assert checks[name]["skipped"] and "very large" in checks[name]["note"]
    assert plan["label"] == "Generated code · checks passed"


def test_compressed_tables(bench):
    d = bench
    small = gzip.compress(b"arm,change\nA,1\nB,2\n")
    item = d.attach(d.save("few.csv.gz", small)).json()
    assert item["rows"] == 2 and item["notes"] == ["few.csv.gz was unpacked."]
    # It becomes an ordinary table. A large one is read as it is.
    big = d.attach(d.save("big.csv.gz", gzip.compress(BIG))).json()
    assert big["mounted"] and "rows" not in big
    accepted = d.ask(files=[item["id"], big["id"]]).json()
    assert [f["name"] for f in accepted["plan"]["generated"]["files"]] == ["few.csv", "big.csv.gz"]
    assert d.upload("few.csv.gz", small).json()["rows"] == 2
    bomb = d.upload("bomb.csv.gz", gzip.compress(b"a\n" + b"1\n" * 5000))
    assert bomb.status_code == 413 and "Files page" in bomb.json()["error"]
    assert "damaged" in d.upload("cut.csv.gz", small[:-9]).json()["error"]


def test_a_small_parquet_file_becomes_a_table(bench):
    d = bench
    file = d.save("few.parquet", b"PAR1 stands for a real one")
    sha = digest(b"PAR1 stands for a real one")
    assert "Files page" in d.upload("few.parquet", b"PAR1").json()["error"]
    turn = Turn.objects.get(pk=d.ask(files=[d.attach(file).json()["id"]]).json()["id"])
    d.step()
    text = b"arm,change\nA,1\nB,2\n"
    found = {sha: dict(profile("t.csv", text), plain=True)}
    files = {"files.json": json.dumps(found).encode(), sha + ".csv.gz": gzip.compress(text)}
    d.finish(d.fetch(), files)
    d.script = [program()]
    d.step()
    turn.refresh_from_db()
    made = turn.plan["generated"]["files"][0]
    assert (made["name"], made["original"], made["rows"]) == ("few.csv", "few.parquet", 2)
    assert d.client.get("/api/files").json()["files"][0]["columns"] == ["arm", "change"]
    assert made["converted"]["sha256"] == sha and "mounted" not in made
    job = json.loads(gzip.decompress(d.fetch().content))
    assert [(f["name"], base64.b64decode(f["data"])) for f in job["files"]] == [("few.csv", text)]
    # The table is ready for the next question of the same day.
    again = d.attach(file).json()
    assert again["rows"] == 2 and CodeInput.objects.count() == 1


@pytest.mark.parametrize(
    "found, said",
    [
        (dict(unreadable="This file could not be read. It may be damaged."), "big.csv: This file"),
        (None, "couldn’t read the files"),
    ],
)
def test_a_file_that_cannot_be_read_ends_the_question(bench, found, said):
    d = bench
    d.ask(files=[d.attach(d.save()).json()["id"]])
    d.step()
    files = {"files.json": json.dumps({digest(BIG): found}).encode()} if found else {}
    d.finish(d.fetch(), files, **({} if found else dict(exit=1, reason="memory")))
    d.step()
    turn = d.turns().get()
    assert turn.status == "failed" and said in turn.notice and not d.sent


def test_files_that_are_too_large_together_stay_in_the_library(bench, monkeypatch):
    d = bench
    table = b"a,b\n" + b"1,2\n" * 150
    ids = [d.attach(d.save(f"{n}.csv", table + n.encode())).json()["id"] for n in "pq"]
    uploaded = d.upload("own.csv", b"a,b\n1,2\n").json()["id"]
    plan = d.ask(files=[*ids, uploaded]).json()["plan"]["generated"]
    assert [bool(f.get("mounted")) for f in plan["files"]] == [True, False, False]
    assert [f["name"] for f in plan["files"]] == ["p.csv", "q.csv", "own.csv"]


def test_a_worker_without_room_is_named_before_the_question(bench):
    d = bench
    file = d.save()
    item = d.attach(file).json()["id"]
    ComputeAgent.objects.update(file_space=100)
    refused = d.attach(file)
    assert refused.status_code == 409 and "Workers page" in refused.json()["error"]
    assert d.ask(files=[item]).status_code == 409 and not d.turns().exists()
    offered = d.client.get("/api/workspace").json()["generatedCode"]
    assert offered["space"] == 100


def test_older_workers_get_no_large_files_and_keep_their_other_work(bench):
    d = bench
    d.ask(files=[d.attach(d.save()).json()["id"]])
    d.step()
    old = {k: v for k, v in d.ready.items() if k != "HTTP_X_SOLVIO_FILES"}
    assert d.pool.poll(**old)["X-Solvio-Action"] == "idle"
    ComputeAgent.objects.get(file_space=0)
    d.ask("Small", files=[d.upload("few.csv", b"arm,change\nA,1\n").json()["id"]])
    d.script = [program()]
    d.step()
    offer = d.pool.poll(**old)
    assert offer["X-Solvio-Action"] == "part"
    assert json.loads(gzip.decompress(offer.content))["program"] == "print('hello')\n"


def test_jobs_that_a_worker_cannot_take_hide_none_behind_them(bench):
    d = bench
    d.ask(files=[d.attach(d.save()).json()["id"]])
    d.step()
    large = CodeRun.objects.get()
    for _ in range(45):
        large.pk = uuid.uuid4()
        large.save(force_insert=True)
    d.ask("Small", files=[d.upload("few.csv", b"arm,change\nA,1\n").json()["id"]])
    d.script = [program()]
    d.step()
    d.ready["HTTP_X_SOLVIO_FILES"] = "100"
    offer = d.pool.poll(**d.ready)
    assert offer["X-Solvio-Action"] == "part"
    assert json.loads(gzip.decompress(offer.content))["program"] == "print('hello')\n"
    assert CodeRun.objects.filter(state="queued").count() == 46


def test_a_worker_that_has_the_file_goes_first(bench):
    d = bench
    # A worker with another type of processor has an image of its own.
    images = [d.ready["HTTP_X_SOLVIO_CODE"], "sha256:" + "d" * 64]
    d.policy["code_images"] = images
    d.pool.cfg.write_text(json.dumps(d.policy))
    d.ask(files=[d.attach(d.save()).json()["id"]])
    d.step()
    other = ComputeAgent.objects.create(
        lab=d.lab,
        alias="second",
        token_hash="0" * 64,
        image=d.pool.image,
        code_image=images[1],
        file_space=SPACE,
        seen=timezone.now(),
        files=[digest(BIG)],
    )
    assert d.pool.poll(**d.ready)["X-Solvio-Action"] == "idle"
    run = CodeRun.objects.get()
    assert run.state == "queued"
    first = ComputeAgent.objects.get(alias="first")
    # A busy worker is worth a wait only as long as fetching the file would take.
    for size, waits in ((400, False), (6 * 10**9, True)):
        run.plan["mounts"][0]["size"] = size
        run.created = timezone.now() - timedelta(seconds=60)
        with_job = ComputeAgent.objects.filter(alias="second")
        with_job.update(code_run=run)
        assert large_files.suits(first, run, images) is not waits
        with_job.update(code_run=None)
        assert large_files.suits(first, run, images)
    run.refresh_from_db()
    # It doesn't wait for a paused worker, or for long.
    other.paused = True
    other.save()
    assert large_files.suits(ComputeAgent.objects.get(alias="first"), run, images)
    other.paused = False
    other.save()
    assert not large_files.suits(ComputeAgent.objects.get(alias="first"), run, images)
    CodeRun.objects.update(created=timezone.now() - timedelta(minutes=1))
    assert d.pool.poll(**d.ready)["X-Solvio-Action"] == "files"


def test_a_worker_reads_only_the_files_of_its_job(bench):
    d = bench
    mine, other = d.save(), d.save("other.csv", BIG + b"9,A,1,F\n")
    shas = [digest(BIG), digest(BIG + b"9,A,1,F\n")]
    # Without a job, no file leaves the server.
    d.pool.poll(**d.ready)
    assert [d.part(s).status_code for s in shas] == [409, 409]
    d.ask(files=[d.attach(mine).json()["id"]])
    d.step()
    assert d.pool.poll(**d.ready)["X-Solvio-Action"] == "files"
    assert [d.part(s).status_code for s in shas] == [200, 409]
    assert d.part(shas[0], 10).content == BIG[10 : 10 + 1500]
    assert d.part(shas[0], len(BIG)).status_code == 416
    assert d.part(shas[0], "-1").status_code == 400
    for wrong in (
        dict(HTTP_AUTHORIZATION="Bearer " + "7" * 64),
        dict(HTTP_X_SOLVIO_INSTALLATION="b" * 64),
        dict(HTTP_COOKIE="sessionid=fake"),
    ):
        assert d.part(shas[0], **wrong).status_code == 403
        assert d.tell([], **wrong).status_code == 403
    assert d.client.get("/api/worker/file").status_code == 403
    # The stage tells the person what is on its way.
    assert "Sending big.csv to the worker" in d.turns().get().stage
    assert other


def test_another_workspace_cannot_use_a_file(bench):
    d = bench
    own, shared_file = d.save(), d.save("shared.csv", BIG + b"9,A,1,F\n", space="lab")
    assert d.attach(own).status_code == 200 and d.attach(shared_file, **d.in_lab).status_code == 200
    # A person's file stays out of the lab, and a lab's file out of other workspaces.
    assert d.attach(own, **d.in_lab).status_code == 404
    assert d.attach(shared_file).status_code == 404
    item = d.attach(shared_file, **d.in_lab).json()["id"]
    turn = Turn.objects.get(pk=d.ask(files=[item], headers=d.in_lab).json()["id"])
    d.step()
    assert d.pool.poll(**d.ready)["X-Solvio-Action"] == "files"
    sha = digest(BIG + b"9,A,1,F\n")
    assert d.part(sha).status_code == 200
    # Someone who leaves the lab stops the transfer in the middle.
    d.pool.shared.member.delete()
    assert d.part(sha, 1500).status_code == 409
    assert d.pool.poll(**d.ready)["X-Solvio-Action"] == "cancel"
    assert turn.status == "running"


# Workers hear of a deletion once it is saved, so this needs real transactions.
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("forever", [False, True])
def test_deleting_a_file_removes_the_copies(bench, forever):
    d = bench
    file = d.save()
    d.ask(files=[d.attach(file).json()["id"]])
    d.describe()
    d.script = [program()]
    d.step()
    offer = d.fetch()
    key = offer["X-Solvio-Key"]
    assert "X-Solvio-Check" not in offer and ComputeAgent.objects.get().files == [digest(BIG)]
    path, previous = "/api/files/" + file["id"], {"previous": file["versions"][0]["id"]}
    d.client.delete(path, previous, content_type="application/json")
    if forever:
        d.client.delete(f"/api/files/deleted/{file['id']}", {}, content_type="application/json")
        assert not LibraryFile.objects.filter(name="big.csv").exists()
        assert not CodeInput.objects.exists()
    # The next contact stops the program that reads it, and asks the worker to compare its files.
    look = d.pool.poll(key, "running", **d.ready)
    assert (look["X-Solvio-Action"], look["X-Solvio-Check"]) == ("cancel", "files")
    assert d.tell([digest(BIG)]).json() == {"remove": [digest(BIG)]}
    done = d.pool.poll(key, "cancelled", **d.ready)
    assert "X-Solvio-Check" not in done and ComputeAgent.objects.get().files == []
    d.step()
    turn = d.turns().get()
    assert turn.status == "failed" and "was deleted" in turn.notice


def test_a_file_stays_while_someone_else_has_the_same(bench):
    d = bench
    one, two = d.save(), d.save("copy.csv")
    assert one["versions"][0]["sha256"] == two["versions"][0]["sha256"]
    body = {"previous": one["versions"][0]["id"]}
    d.client.delete("/api/files/" + one["id"], body, content_type="application/json")
    assert d.tell([digest(BIG), "0" * 64]).json() == {"remove": ["0" * 64]}
    for bad in ("x", None, 1, ["0" * 64] * 9999):
        assert d.tell(bad).status_code == 400


@pytest.mark.parametrize("why, said", [("space", "disk space"), ("damaged", "checksum")])
def test_a_worker_says_why_it_has_no_files(bench, why, said):
    d = bench
    d.ask(files=[d.attach(d.save()).json()["id"]])
    d.step()
    offer = d.pool.poll(**d.ready)
    done = d.pool.poll(offer["X-Solvio-Key"], "failed", HTTP_X_SOLVIO_WHY=why, **d.ready)
    assert done["X-Solvio-Action"] == "ack"
    d.step()
    turn = d.turns().get()
    assert turn.status == "failed" and said in turn.notice


def test_broken_storage_answers_so_that_the_worker_tries_again(bench, monkeypatch):
    d = bench
    d.ask(files=[d.attach(d.save()).json()["id"]])
    d.step()
    d.pool.poll(**d.ready)

    def broken(*args):
        raise OSError

    monkeypatch.setattr(large_files.storage, "open_at", broken)
    assert d.part(digest(BIG)).status_code == 503


def test_a_follow_up_and_a_repeat_find_the_file_again(bench):
    from solvio.catalog import routes

    d = bench
    first = d.ask(files=[d.attach(d.save()).json()["id"]]).json()
    d.describe()
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    d.finish(d.fetch(), output())
    d.step()
    # After a day the note about the file is gone, and the file is not.
    CodeInput.objects.all().delete()
    more = d.ask("Only women", files=[], thread=first["thread"], parent=first["id"])
    assert more.status_code == 202, more.content
    plan = more.json()["plan"]["generated"]
    assert plan["files"][0]["mounted"] and plan["files"][0]["columns"]
    Turn.objects.filter(pk=more.json()["id"]).update(status="stopped")
    CodeRun.objects.exclude(state="complete").delete()
    route = routes()["default"]
    body = dict(
        turn=first["id"], thread=first["thread"], route="default", modelVersion=route.fingerprint
    )

    def reproduce():
        return d.client.post("/api/code/reproduce", body, content_type="application/json")

    again = reproduce()
    assert again.status_code == 202, again.content
    d.step()
    d.finish(d.fetch(), output())
    d.step()
    turn = Turn.objects.get(pk=again.json()["id"])
    assert turn.status == "complete" and turn.plan["generated"]["label"] == "Reproduced"
    LibraryFile.objects.all().delete()
    gone = reproduce()
    assert gone.status_code == 409 and "no longer in Files" in gone.json()["error"]


def test_a_research_task_uses_a_large_file(bench, lead):  # noqa: F811
    d = bench
    made = d.start(files=[d.attach(d.save()).json()["id"]])
    assert made.status_code == 202, made.content
    root = Turn.objects.get(pk=made.json()["id"])
    # The plan waits until a worker has read the file.
    d.describe()
    asked = "In big.csv, does change differ between arm A and arm B?"
    steps = [dict(title="Main", question=asked, kind="analysis")]
    d.script = [f"```json\n{json.dumps(dict(approach='Compare the arms.', steps=steps))}\n```"]
    d.step()
    assert states(look(root)) == [("Main", "running")]
    assert '"path": "big.csv", "rows": 400' in d.sent[0][0]
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    assert "Large files: in/big.csv" in d.sent[1][0]
    d.finish(d.fetch(), output())
    d.step()
    task = look(root)
    assert task["steps"][0]["state"] == "done", task
    d.script = [f"```json\n{json.dumps(dict(next='report'))}\n```", one_by_one(1), reported()]
    for _ in range(3):
        d.step()
    task = look(root)
    assert task["state"] == "done", task
    # One look at the file served every part of the task.
    assert CodeRun.objects.filter(plan__purpose=large_files.PURPOSE).count() == 1


def test_a_large_file_is_not_offered_to_saved_methods(bench):
    from solvio.catalog import routes

    d = bench
    first = d.ask(files=[d.attach(d.save()).json()["id"]]).json()
    d.describe()
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    d.finish(d.fetch(), output())
    d.step()
    body = dict(
        turn=first["id"],
        thread=first["thread"],
        route="default",
        modelVersion=routes()["default"].fingerprint,
        name="Compare arms",
    )
    refused = d.client.post("/api/code/methods/prepare", body, content_type="application/json")
    assert refused.status_code == 409 and "this large" in refused.json()["error"]


def test_a_real_program_reads_a_large_file(bench, monkeypatch, tmp_path):
    """The stand-in worker runs both of Solvio's programs, with PyArrow as in the analysis image."""
    pytest.importorskip("pyarrow")
    d = bench
    files = tmp_path / "worker"
    files.mkdir()
    monkeypatch.setattr(large_files, "path", lambda f: str(files / f["sha256"]))

    def work():
        offer = d.fetch()
        for name, data in d.kept.items():
            (files / name).write_bytes(data)
        job = json.loads(gzip.decompress(offer.content))
        folder = tmp_path / job["key"]
        for name in ("in", "out"):
            (folder / name).mkdir(parents=True)
        for f in job["files"]:
            (folder / "in" / f["name"]).write_bytes(base64.b64decode(f["data"]))
        (folder / "program.py").write_text(job["program"])
        path = f"{Path(sys.executable).parent}:{os.environ['PATH']}"
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"} | {"PATH": path}
        done = subprocess.run(
            [sys.executable, "program.py"], cwd=folder, env=env, capture_output=True, text=True
        )
        assert done.returncode == 0, done.stderr
        written = {p.name: p.read_bytes() for p in (folder / "out").iterdir()}
        d.finish(offer, written, stdout=done.stdout)
        return SimpleNamespace(folder=folder, written=written)

    d.ask(files=[d.attach(d.save()).json()["id"]])
    d.step()
    work()
    found = profile("big.csv", BIG)
    code = (
        "import json\n"
        "lines = open('in/big.csv').read().splitlines()\n"
        f"assert len(lines) == 401\njson.dump({analysed()!r}, open('out/result.json', 'w'))"
    )
    d.script = [program(code), final("B exceeded A by 3.0.")]
    d.step()
    seen = work()
    counts = json.loads(seen.written[code_files.COUNTS])["big.csv"]
    assert [c["alike"] for c in counts] == [200, 200] and counts[0]["filled"] == [[["change"], 190]]
    d.step()
    turn = d.turns().get()
    plan = turn.plan["generated"]
    assert turn.status == "complete" and plan["passed"], plan["checks"]
    assert plan["files"][0]["columns"] == found["columns"]


def test_a_failing_program_keeps_its_exit_code(tmp_path):
    for name in ("in", "out"):
        (tmp_path / name).mkdir()
    (tmp_path / "data").write_bytes(BIG)
    _, launcher, files = code_files.job(
        "python", "import sys; sys.exit(3)", {}, {"big.csv": str(tmp_path / "data")}, "x", 60
    )
    for name, data in files.items():
        (tmp_path / "in" / name).write_bytes(data)
    (tmp_path / "program.py").write_text(launcher)
    path = f"{Path(sys.executable).parent}:{os.environ['PATH']}"
    env = os.environ | {"PATH": path}
    done = subprocess.run([sys.executable, "program.py"], cwd=tmp_path, env=env)
    assert done.returncode == 3 and not list((tmp_path / "out").iterdir())


def test_parts_and_limits_agree_between_the_agent_and_the_server():
    root = Path(worker_pool.__file__).resolve().parents[1]
    agent = (root / "deploy/worker/files.go").read_text()
    assert "const filePart = 16 << 20" in agent and large_files.PART == 16 << 20
    for why in large_files.FAILURES:
        assert f'return "{why}", nil' in agent
    assert code_runs.CHAT_SECONDS == 600
