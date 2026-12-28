import base64
import gzip
import json
import random
import subprocess
import sys

import pytest

from solvio import code_checks, code_files, code_runs
from solvio.code_contract import Unreadable, profile
from solvio.models import CodeInput, CodeRun, Turn
from tests.test_code_chat import (  # noqa: F401
    TABLE,
    desk,
    final,
    native_pool,
    png,
    program,
    result,
    shared,
)

HEAD, *ROWS = TABLE.splitlines(keepends=True)


def sent(run):
    request = json.loads(gzip.decompress(bytes(run.transfer)))
    files = {f["name"]: base64.b64decode(f["data"]) for f in request["files"]}
    return request, files


def unpack(folder, request, files):
    """What the container does with a job, without its limits."""
    for name in ("in", "out"):
        (folder / name).mkdir()
    for name, data in files.items():
        (folder / "in" / name).write_bytes(data)
    (folder / "program.py").write_text(request["program"])
    bin_ = folder / "bin"
    bin_.mkdir()
    (bin_ / "python").symlink_to(sys.executable)
    return subprocess.run(
        [sys.executable, "program.py"],
        cwd=folder,
        env=dict(PATH=str(bin_)),
        capture_output=True,
        text=True,
    )


def test_small_files_travel_as_they_are():
    files = {"a.csv": b"x\n1\n", "solvio_v3.py": b"pass"}
    assert code_files.job("r", "cat(1)", files) == ("r", "cat(1)", files)


def test_large_files_unpack_themselves_before_the_program_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(code_files, "SMALL", 100)
    monkeypatch.setattr(code_files, "PLAIN", 1000)
    table = b"id,value\n" + b"".join(b"%d,%d\n" % (i, i * i) for i in range(5000))
    script = (
        "import os, sys\nprint(sorted(os.listdir('in')), sorted(os.listdir('.')))\n"
        "print(len(open('in/big.csv').read()))\nraise SystemExit('é', )\n"
    )
    files = {"big.csv": table, "small.csv": b"x\n1\n"}
    language, first, packed = code_files.job("python", script, files)
    assert (language, first) == ("python", code_files.UNPACK)
    assert sum(map(len, packed.values())) < len(table) and "small.csv" in packed
    done = unpack(tmp_path, dict(program=first), packed)
    # The program sees only its files, and its own exit code and errors come back.
    assert done.stdout.splitlines() == [
        "['big.csv', 'small.csv'] ['bin', 'in', 'out', 'program.py']",
        str(len(table)),
    ]
    assert done.returncode == 1 and done.stderr == "é\n"
    assert (tmp_path / "in" / "big.csv").read_bytes() == table
    assert (tmp_path / "program.py").read_text() == script
    # An R program goes the same way.
    language, _, packed = code_files.job("r", "cat(1)", files)
    spec = json.loads(packed["solvio_packed.json"])
    assert language == "python" and spec["command"] == ["Rscript", "--vanilla", "program.R"]


@pytest.mark.django_db
def test_a_large_table_is_answered_and_checked_like_any_other(desk, monkeypatch):  # noqa: F811
    d = desk
    # The table is tiny, so compress it whether or not that makes it smaller.
    monkeypatch.setattr(code_files, "packed", lambda d: gzip.compress(d) if d == TABLE else d)
    monkeypatch.setattr(code_files, "PLAIN", 50)
    monkeypatch.setattr(code_checks, "LARGE", 50)
    turn = Turn.objects.get(pk=d.ask(check=True).json()["id"])
    kept = CodeInput.objects.get()
    assert bytes(kept.data).startswith(code_files.MAGIC) and kept.size == len(TABLE)
    assert code_files.contents(kept) == TABLE
    d.script = [program(), final("B exceeded A by 3.0."), program()]
    d.step()
    run = CodeRun.objects.get()
    request, files = sent(run)
    # The saved run describes the program and the file, not how they traveled.
    assert request["program"] == code_files.UNPACK and run.program != code_files.UNPACK
    assert run.plan["files"][0] == dict(name="trial.csv", size=len(TABLE), sha256=kept.sha256)
    spec = json.loads(files["solvio_packed.json"])
    assert spec["program"] == run.program and list(spec["files"].values()) == ["trial.csv"]
    d.run(result(), files={"plot.png": png()})
    d.step()
    repeat = CodeRun.objects.get(plan__purpose="repeat")
    spec = json.loads(sent(repeat)[1]["solvio_checks.json"])
    assert spec["slots"] == 2 and spec["files"][0]["name"] == "trial.csv"
    turn.refresh_from_db()
    assert turn.plan["generated"]["result"] and not turn.notice


@pytest.mark.django_db
def test_limits_apply_to_the_size_and_to_what_is_sent(desk, monkeypatch):  # noqa: F811
    d = desk
    pick = random.Random(1)
    dense = b"x,y\n" + b"".join(b"%d,%.12f\n" % (i, pick.random()) for i in range(400))
    monkeypatch.setattr("solvio.code_chat.MAX_INPUT", len(dense))
    assert d.upload(data=dense + b"1,2\n").status_code == 413
    first, second = d.upload(data=dense).json()["id"], d.upload(data=TABLE).json()["id"]
    assert "50 MB in total" in d.ask(files=[first, second]).json()["error"]
    monkeypatch.setattr("solvio.code_chat.MAX_INPUT", 10**6)
    monkeypatch.setattr("solvio.code_chat.MAX_PACKED", len(dense) + 10)
    assert "even when compressed" in d.ask(files=[first, second]).json()["error"]
    monkeypatch.setattr("solvio.code_chat.MAX_PACKED", 1000)
    refused = d.upload(data=dense)
    assert refused.status_code == 413 and "even when compressed" in refused.json()["error"]


@pytest.mark.django_db
def test_uploads_count_by_the_room_they_take(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(code_files, "SMALL", 50)
    table = HEAD + ROWS[0] * 500
    monkeypatch.setattr("solvio.code_chat.MAX_KEPT", len(table))
    assert all(desk.upload(data=table).status_code == 200 for _ in range(3))
    assert code_files.stored(CodeInput.objects) < len(table) < 3 * len(table)


def test_a_compressed_file_is_not_a_table():
    with pytest.raises(Unreadable, match="Unpack it"):
        profile("trial.csv", gzip.compress(TABLE))


def test_a_full_job_fits_the_worker():
    # Base64 adds a third. Leave room for the longest program.
    assert code_files.MAX_PACKED * 4 / 3 + 200_000 * 2 < code_runs.MAX_REQUEST
