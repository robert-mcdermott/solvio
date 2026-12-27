import base64
import gzip
import hashlib
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.utils import timezone

from solvio import code_runs, compute_service
from solvio.compute_backend import PolicyError
from solvio.models import CodeRun, ComputeAgent
from solvio.worker_pool import Pool, load
from tests.test_lab_compute import native_pool, shared, submit  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy/code"))
import sandbox  # noqa: E402

pytestmark = pytest.mark.django_db
IMAGE = "sha256:" + "c" * 64
DATA = b"dose,response\n1,2\n"


@pytest.fixture
def pool(native_pool):  # noqa: F811
    p = native_pool
    policy = json.loads(p.cfg.read_text())
    policy.update(code_images=[IMAGE])
    policy["public_sources"].append(hashlib.sha256(DATA).hexdigest())
    p.cfg.write_text(json.dumps(policy))
    p.policy = policy
    p.ready = dict(HTTP_X_SOLVIO_PARTS="1", HTTP_X_SOLVIO_CODE=IMAGE)
    p.user = p.shared.editor
    p.run = lambda **k: code_runs.submit(
        p.user, p.shared.lab, "python", "print(1)", {"dose.csv": DATA}, **k
    )
    return p


def answer(offer_or_run, **changes):
    run = offer_or_run
    data = b"name,value\nic50,11.3\n"
    body = dict(
        request=run.plan["worker"]["checksum"],
        run=run.pk.hex,
        exit=0,
        reason="ok",
        seconds=1.5,
        stdout="done",
        stderr="",
        files=[
            dict(
                name="table.csv",
                size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                data=base64.b64encode(data).decode(),
            )
        ],
        rejected=[],
    )
    return json.dumps({**body, **changes}).encode()


def test_program_reaches_the_worker_and_the_result_returns(pool):
    run = pool.run(seconds=60)
    offer = pool.poll(**pool.ready)
    assert (offer["X-Solvio-Action"], offer["X-Solvio-Kind"]) == ("part", "code")
    assert offer["X-Solvio-Device"] == "cpu"
    request = gzip.decompress(offer.content)
    assert hashlib.sha256(request).hexdigest() == offer["X-Solvio-Checksum"]
    job = json.loads(request)
    assert set(job) == {"key", "language", "program", "seconds", "files"}
    assert base64.b64decode(job["files"][0]["data"]) == DATA and job["seconds"] == 60
    key = offer["X-Solvio-Key"]
    assert pool.poll(**pool.ready).content == offer.content
    look = pool.poll(key, "running", **pool.ready)
    assert (look["X-Solvio-Action"], look["X-Solvio-Kind"]) == ("lookup", "code")
    run.refresh_from_db()
    done = pool.poll(key, "complete", answer(run), **pool.ready)
    assert done["X-Solvio-Action"] == "ack"
    run.refresh_from_db()
    assert run.state == "complete" and not run.transfer
    assert code_runs.result(run).files[0].content().startswith(b"name,value")
    # A lost acknowledgement must not start the program again or change the result.
    assert pool.poll(key, "complete", b"other", **pool.ready)["X-Solvio-Action"] == "ack"
    assert pool.poll(**pool.ready)["X-Solvio-Action"] == "idle"
    run.refresh_from_db()
    assert run.state == "complete" and CodeRun.objects.count() == 1


def test_only_workers_that_opted_in_receive_programs(pool):
    run = pool.run()
    parts = dict(HTTP_X_SOLVIO_PARTS="1")
    other = dict(parts, HTTP_X_SOLVIO_CODE="sha256:" + "d" * 64)
    for headers in (parts, other, dict(HTTP_X_SOLVIO_CODE=IMAGE)):
        assert pool.poll(**headers)["X-Solvio-Action"] == "idle"
    pool.policy.pop("code_images")
    pool.cfg.write_text(json.dumps(pool.policy))
    assert pool.poll(**pool.ready)["X-Solvio-Action"] == "idle"
    run.refresh_from_db()
    assert run.state == "queued"
    with pytest.raises(PolicyError):
        pool.run()


def test_program_images_are_separate_and_leave_other_runs_alone(pool):
    before = Pool(load(pool.cfg)).environment()
    pool.policy["code_images"].append("sha256:" + "d" * 64)
    pool.cfg.write_text(json.dumps(pool.policy))
    assert Pool(load(pool.cfg)).environment() == before
    pool.policy["code_images"].append(pool.image)
    pool.cfg.write_text(json.dumps(pool.policy))
    with pytest.raises(PolicyError):
        load(pool.cfg)


def test_submission_checks_the_person_files_and_limits(pool):
    lab = pool.shared.lab
    member = pool.shared.member

    def send(user=pool.user, language="python", program="print(1)", files=None, **k):
        return code_runs.submit(user, lab, language, program, files or {}, **k)

    for bad in (
        dict(language="bash"),
        dict(program=" "),
        dict(program="x" * 200_001),
        dict(seconds=5),
        dict(seconds=4000),
        dict(files={"private.csv": b"not approved"}),
        dict(files={"../dose.csv": DATA}),
        dict(files={".hidden": DATA}),
    ):
        with pytest.raises(PolicyError):
            send(**bad)
    member.role = "reader"
    member.save()
    with pytest.raises(PolicyError):
        send()
    assert not CodeRun.objects.exists()


def test_access_is_checked_again_before_and_during_delivery(pool, monkeypatch):
    from solvio import worker_pool

    monkeypatch.setattr(worker_pool, "PART", 32)
    first, second = pool.run(), pool.run()
    member = pool.shared.member
    offer = pool.poll(**pool.ready)
    assert offer["X-Solvio-Action"] == "part" and len(offer.content) == 32
    member.role = "reader"
    member.save()
    stop = pool.poll(**pool.ready)
    assert (stop["X-Solvio-Action"], stop["X-Solvio-Kind"]) == ("cancel", "code")
    assert pool.poll(offer["X-Solvio-Key"], "cancelled", **pool.ready)["X-Solvio-Action"] == "ack"
    assert pool.poll(**pool.ready)["X-Solvio-Action"] == "idle"
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.state, second.state) == ("cancelled", "failed")
    assert not first.transfer and not second.transfer


def test_stopping_a_queued_and_a_running_program(pool):
    queued = code_runs.cancel(pool.run())
    assert queued.state == "cancelled" and not queued.transfer
    run = pool.run()
    key = pool.poll(**pool.ready)["X-Solvio-Key"]
    pool.poll(key, "running", **pool.ready)
    assert code_runs.cancel(run).state == "running"
    assert pool.poll(key, "running", **pool.ready)["X-Solvio-Action"] == "cancel"
    pool.poll(key, "cancelled", **pool.ready)
    run.refresh_from_db()
    assert run.state == "cancelled" and not ComputeAgent.objects.get().code_run_id


@pytest.mark.parametrize(
    "changes",
    [
        dict(request="0" * 64),
        dict(run="0" * 32),
        dict(exit=1),
        dict(reason="verified"),
        dict(stdout="x" * 20_001),
        dict(extra=True),
        dict(files=[dict(name="../a.csv", size=0, sha256=hashlib.sha256().hexdigest(), data="")]),
        dict(files=[dict(name="a.csv", size=1, sha256=hashlib.sha256().hexdigest(), data="")]),
        dict(files=[dict(name="a", size=0, sha256=hashlib.sha256().hexdigest(), data="")] * 2),
        dict(files=[dict(name="a.csv", size=0, sha256=hashlib.sha256().hexdigest(), data="%")]),
    ],
)
def test_malformed_replies_never_become_results(pool, changes):
    run = pool.run()
    key = pool.poll(**pool.ready)["X-Solvio-Key"]
    run.refresh_from_db()
    pool.poll(key, "complete", answer(run, **changes), **pool.ready)
    run.refresh_from_db()
    assert run.state == "failed" and not run.output


@pytest.mark.parametrize("reason", ["error", "timeout", "memory", "log_limit"])
def test_failed_programs_keep_their_logs(pool, reason):
    run = pool.run()
    key = pool.poll(**pool.ready)["X-Solvio-Key"]
    run.refresh_from_db()
    reply = answer(run, exit=None if reason != "error" else 1, reason=reason, stderr="line 3")
    pool.poll(key, "complete", reply, **pool.ready)
    run.refresh_from_db()
    assert run.state == "failed" and run.note == code_runs.REASONS[reason]
    assert code_runs.result(run).stderr == "line 3"


def test_oversized_reply_is_refused(pool, monkeypatch):
    monkeypatch.setattr(code_runs, "MAX_REPLY", 100)
    run = pool.run()
    key = pool.poll(**pool.ready)["X-Solvio-Key"]
    run.refresh_from_db()
    assert pool.poll(key, "complete", answer(run), **pool.ready).status_code == 413


def test_worker_holds_one_job_of_either_kind(pool):
    code = pool.run()
    pool.poll(**pool.ready)
    numeric = submit(pool.shared)
    compute_service.cycle()
    numeric.refresh_from_db()
    assert not numeric.dispatched
    agent = ComputeAgent.objects.get()
    assert agent.code_run_id == code.pk and not agent.run_id
    with pytest.raises(IntegrityError), transaction.atomic():
        ComputeAgent.objects.update(run=numeric)


def test_run_closes_when_its_worker_never_returns(pool):
    run = pool.run(seconds=60)
    pool.poll(**pool.ready)
    compute_service.cycle()
    run.refresh_from_db()
    assert run.state == "running"
    ComputeAgent.objects.update(seen=timezone.now() - timedelta(minutes=17))
    compute_service.cycle()
    run.refresh_from_db()
    agent = ComputeAgent.objects.get()
    assert run.state == "failed" and "not started again" in run.note
    assert not agent.code_run_id and not run.transfer


def test_command_submits_and_saves_files(pool, tmp_path, capsys):
    program, data = tmp_path / "fit.py", tmp_path / "dose.csv"
    program.write_text("print(1)")
    data.write_bytes(DATA)
    call_command(
        "code_run", "submit", user=pool.user.username, program=program, input=[data], seconds=30
    )
    run = CodeRun.objects.get()
    assert str(run.pk) in capsys.readouterr().out
    key = pool.poll(**pool.ready)["X-Solvio-Key"]
    run.refresh_from_db()
    pool.poll(key, "complete", answer(run), **pool.ready)
    call_command("code_run", "show", str(run.pk), output=tmp_path / "result")
    assert (tmp_path / "result/table.csv").read_bytes().startswith(b"name,value")
    with pytest.raises(CommandError):
        call_command("code_run", "show", "nonsense")


def test_enrollment_writes_limits_only_for_an_approved_image(pool, tmp_path):
    options = dict(server="https://example.org", image=pool.image)
    call_command(
        "compute_agent",
        "register",
        name="second",
        output=tmp_path / "two.json",
        code_image=IMAGE,
        **options,
    )
    body = json.loads((tmp_path / "two.json").read_text())
    assert body["code"] == dict(image=IMAGE, cpus=4, memoryMB=8192, seconds=600)
    with pytest.raises(CommandError):
        call_command(
            "compute_agent",
            "register",
            name="third",
            output=tmp_path / "three.json",
            code_image="sha256:" + "d" * 64,
            **options,
        )


def test_collector_returns_only_plain_files_from_the_output_folder(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    (tmp_path / "secret").write_text("host")
    (out / "good.csv").write_text("a,b")
    (out / "link.csv").symlink_to(tmp_path / "secret")
    os.link(tmp_path / "secret", out / "hard.csv")
    os.mkfifo(out / "pipe")
    (out / "folder").mkdir()
    (out / ".hidden").write_text("x")
    (out / "bad name.csv").write_text("x")
    with open(out / "sparse.bin", "wb") as f:
        f.truncate(10**12)
    files, rejected = sandbox.collect(str(out))
    assert [f["name"] for f in files] == ["good.csv"]
    assert {r["name"]: r["why"] for r in rejected} == {
        "link.csv": "type",
        "hard.csv": "type",
        "pipe": "type",
        "folder": "type",
        ".hidden": "name",
        "bad name.csv": "name",
        "sparse.bin": "size",
    }
    monkeypatch.setattr(sandbox, "MAX_FILES", 2)
    for i in range(5):
        (out / f"many{i}.txt").write_text("x")
    files, rejected = sandbox.collect(str(out))
    assert len(files) == 2 and len(rejected) == 2
    (tmp_path / "elsewhere").symlink_to(out)
    assert sandbox.collect(str(tmp_path / "elsewhere")) == ([], [dict(name="out", why="missing")])


def test_limits_agree_between_the_container_and_the_server():
    assert (sandbox.MAX_FILES, sandbox.MAX_BYTES) == (code_runs.MAX_FILES, code_runs.MAX_BYTES)
    # Base64 grows by a third. Escaped logs grow by up to six bytes per character.
    largest = sandbox.MAX_BYTES * 4 / 3 + 2 * sandbox.TAIL * 6 + 20_000
    assert largest < code_runs.MAX_REPLY < 64 * 1024**2
