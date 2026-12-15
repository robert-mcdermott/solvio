"""Test the disposable Slurm harness without starting an engine or submitting work."""

import json
import re
import sqlite3
import subprocess
from contextlib import closing

import pytest

from deploy.nextflow import rehearse
from deploy.slurm import cluster, submission


def workflow():
    def task(stage, job, status="COMPLETED"):
        return {
            "process": stage,
            "native_id": str(job),
            "status": status,
            "exit": "42" if status == "FAILED" else "0",
        }

    first = {
        "PROJECT": task("PROJECT", 2),
        "ESTIMATE": task("ESTIMATE", 3),
        "HISTOGRAM": task("HISTOGRAM", 4, "FAILED"),
    }
    resume = {stage: entry | {"status": "CACHED"} for stage, entry in first.items()}
    resume["HISTOGRAM"] = task("HISTOGRAM", 5)
    return {"first": first, "resume": resume}


@pytest.mark.parametrize(
    "stage,job", [("PROJECT", "6"), ("ESTIMATE", "9"), ("HISTOGRAM", "4"), ("HISTOGRAM", "x")]
)
def test_cached_jobs_keep_their_ids_and_only_the_plot_is_resubmitted(stage, job):
    report = workflow()
    report["resume"][stage]["native_id"] = job
    with pytest.raises(ValueError):
        cluster.jobs_for(report)


@pytest.mark.parametrize("problem", [None, "extra", "exit", "node", "state", "identity"])
def test_scheduler_records_must_match_every_trace(monkeypatch, problem):
    def command(*args):
        if args[0] == "squeue":
            return ""
        if args[-1] == "jobs":
            return "JobId=1 JobId=2 JobId=3 JobId=4 JobId=5" + (
                " JobId=6" if problem == "extra" else ""
            )
        job = args[-1]
        state = "FAILED" if job == "4" and problem != "state" else "COMPLETED"
        code = "42" if job == "4" and problem != "exit" else "0"
        node = "other" if problem == "node" else "solvio"
        if problem == "identity":
            job = "999"
        return f"JobId={job} Partition=test JobState={state} NodeList={node} ExitCode={code}:0"

    monkeypatch.setattr(cluster, "command", command)
    cancel = [{"JobId": "1"}]
    if problem:
        with pytest.raises((RuntimeError, ValueError)):
            cluster.verify_jobs(workflow(), cancel)
    else:
        records = cluster.verify_jobs(workflow(), cancel)
        assert [r["JobId"] for r in records] == ["2", "3", "4", "5"]
        assert [r["Stage"] for r in records] == ["PROJECT", "ESTIMATE", "HISTOGRAM", "HISTOGRAM"]


def test_cancellation_must_reach_a_terminal_state(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    calls = []
    states = iter(["PENDING", "RUNNING", "CANCELLED"])

    def command(*args):
        calls.append(args)
        if args[0] == "sbatch":
            return "7"
        if args[:2] == ("scontrol", "release"):
            (tmp_path / "started").touch()
        if "show" in args:
            return f"JobId=7 Partition=test JobState={next(states)} NodeList=solvio ExitCode=0:0"
        return ""

    monkeypatch.setattr(cluster, "command", command)
    assert [s["JobState"] for s in cluster.cancel_probe()] == ["PENDING", "RUNNING", "CANCELLED"]
    assert calls[-3:] == [
        ("scancel", "7"),
        ("scontrol", "-o", "show", "job", "7"),
        ("squeue", "-h"),
    ]


@pytest.mark.parametrize("slurm", [True, False])
def test_private_test_network_cleanup_even_when_container_fails(monkeypatch, slurm):
    actions = []

    def action(args, **kwargs):
        actions.append(args)
        if args[1] == "run":
            raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(subprocess, "run", action)
    monkeypatch.setattr(subprocess, "check_output", action)
    with pytest.raises(subprocess.CalledProcessError):
        rehearse.execute(["podman"], "a" * 64, slurm=slurm)
    if slurm:
        create, run, remove = actions
        assert create[1:-1] == ["network", "create", "--internal", "--disable-dns"]
        assert create[-1].startswith("solvio-rehearsal-")
        assert remove == ["podman", "network", "rm", create[-1]]
        assert "--network=" + create[-1] in run
    else:
        (run,) = actions
        assert "--network=none" in run
    assert {"--user=65532:65532", "--cap-drop=ALL", "--read-only", "--memory=512m"} <= set(run)
    assert not any(x.startswith(("--privileged", "--publish", "--volume")) for x in run)


def scheduler_row(run, state="PENDING", job=2):
    return (
        f"JobId={job} JobName=sv-{run}-1 Partition=test UserId=researcher(65532) "
        f"WorkDir=/work/task JobState={state} Reason=JobHeldUser"
    )


def test_new_submitter_recovers_before_release_and_does_not_repeat_submission(
    tmp_path, monkeypatch
):
    journal = tmp_path / "tasks.sqlite3"
    run = submission.initialize(journal)
    calls = []

    def scheduler(*args):
        calls.append(args)
        saved = submission.receipts(journal)[0]
        if args[0].endswith("sbatch"):
            assert saved["job"] is None
            assert f"--job-name=sv-{run}-1" in args and "--hold" in args
            return "2"
        if args[1] == "release":
            assert saved["job"] == "2" and saved["recovered"] == "PENDING"
            return ""
        state = "PENDING" if saved["job"] is None else "RUNNING"
        return scheduler_row(run, state)

    monkeypatch.setattr(submission, "command", scheduler)
    with closing(sqlite3.connect(journal)) as db, pytest.raises(SystemExit) as interrupted:
        submission.submit(db, "/work/task", "original")
    assert interrupted.value.code == 75 and submission.receipts(journal)[0]["job"] is None
    with closing(sqlite3.connect(journal)) as db:
        assert submission.submit(db, "/work/task", "original", recovering=True) == "2"
        assert submission.submit(db, "/work/task", "original") == "2"
        with pytest.raises(ValueError, match="changed"):
            submission.submit(db, "/work/task", "changed")
    assert [args[1] for args in calls] == ["--parsable", "-o", "release", "-o"]
    assert submission.receipts(journal)[0]["recovered"] == "PENDING"


@pytest.mark.parametrize(
    "failure", ["missing", "ambiguous", "owner", "directory", "partition", "run", "reused"]
)
def test_unknown_scheduler_outcome_never_requeues_or_releases(failure, tmp_path, monkeypatch):
    journal = tmp_path / "tasks.sqlite3"
    run = submission.initialize(journal)
    row = scheduler_row(run)
    output = {
        "missing": "",
        "ambiguous": row + "\n" + scheduler_row(run, job=3),
        "owner": row.replace("65532", "123"),
        "directory": row.replace("/work/task", "/work/other"),
        "partition": row.replace("test", "other"),
        "run": row.replace(run, "foreign"),
        "reused": scheduler_row(run, job=3),
    }[failure]

    def scheduler(*args):
        assert args == ("scontrol", "-o", "show", "jobs")
        return output

    monkeypatch.setattr(submission, "command", scheduler)
    with closing(sqlite3.connect(journal)) as db:
        with pytest.raises(ValueError, match="Missing original"):
            submission.submit(db, "/work/task", "script", recovering=True)
        prior = "2" if failure == "reused" else None
        with db:
            db.execute(
                "INSERT INTO tasks(directory,script,job) VALUES('/work/task','script',?)", (prior,)
            )
        with pytest.raises(ValueError):
            submission.submit(db, "/work/task", "script")
        assert submission.receipts(journal)[0]["job"] == prior


@pytest.fixture
def held_projection(tmp_path, monkeypatch):
    journal = tmp_path / "tasks.sqlite3"
    assert submission.held_task(journal) is None
    run = submission.initialize(journal, defer_release=True)
    assert submission.held_task(journal) is None
    script = tmp_path / ".command.run"
    script.write_bytes(b"synthetic task")
    directory = str(tmp_path)
    monkeypatch.setattr(submission, "TASK_DIR", re.compile(re.escape(directory)))
    row = scheduler_row(run).replace("/work/task", directory)

    def scheduler(*args):
        assert args == ("scontrol", "-o", "show", "jobs")
        return row

    monkeypatch.setattr(submission, "command", scheduler)
    digest = rehearse.sha(script.read_bytes())
    with closing(sqlite3.connect(journal)) as db:
        with db:
            db.execute("INSERT INTO tasks(directory,script) VALUES(?,?)", (directory, digest))
        assert submission.held_task(journal) is None
        assert submission.submit(db, directory, digest, recovering=True) == "2"
    checkpoint = submission.held_task(journal)
    assert checkpoint == {"runId": run, "task": submission.receipts(journal)[0]}
    return journal, checkpoint, row


@pytest.mark.parametrize("lost_reply", [False, True])
def test_replacement_releases_at_most_once(held_projection, monkeypatch, lost_reply):
    journal, saved, row = held_projection
    releases = []

    def scheduler(*args):
        if args == ("scontrol", "-o", "show", "jobs"):
            return row
        releases.append(args)
        if lost_reply:
            raise TimeoutError

    monkeypatch.setattr(submission, "command", scheduler)
    if lost_reply:
        with pytest.raises(TimeoutError):
            submission.reconnect(saved, journal)
    else:
        submission.reconnect(saved, journal)
    with pytest.raises(ValueError, match="No release pending"):
        submission.reconnect(saved, journal)
    assert releases == [("scontrol", "release", "2")]


@pytest.mark.parametrize(
    "change",
    [
        "owner",
        "partition",
        "directory",
        "job",
        "state",
        "reason",
        "duplicate",
        "script",
        "checkpoint",
        "run",
        "extra",
        "missing",
    ],
)
def test_reconnect_requires_same_held_job_and_unchanged_script(
    held_projection, monkeypatch, change
):
    journal, saved, row = held_projection
    result = {
        "owner": row.replace("65532", "123"),
        "partition": row.replace("Partition=test", "Partition=other"),
        "directory": row.replace("WorkDir=", "WorkDir=/other"),
        "job": row.replace("JobId=2", "JobId=5"),
        "state": row.replace("PENDING", "RUNNING"),
        "reason": row.replace("JobHeldUser", "JobHeldAdmin"),
        "duplicate": row + "\n" + row,
        "missing": "",
    }.get(change, row)

    def scheduler(*args):
        assert args == ("scontrol", "-o", "show", "jobs")
        return result

    monkeypatch.setattr(submission, "command", scheduler)
    if change == "script":
        (journal.parent / ".command.run").write_bytes(b"other script")
    elif change == "checkpoint":
        saved["task"]["job"] = "17"
    elif change == "run":
        saved["runId"] = "a" * 32
    elif change == "extra":
        with closing(sqlite3.connect(journal)) as db, db:
            db.execute("INSERT INTO tasks(directory,script) VALUES('other','script')")
    with pytest.raises(ValueError):
        submission.reconnect(saved, journal)


@pytest.mark.parametrize("problem", [None, "exit", "replaced", "trace", "timeout"])
def test_host_handoff_and_detached_container_cleanup(monkeypatch, problem):
    container = "c" * 64
    report = workflow()
    task = {"job": "2", "directory": "/work/test"}
    checkpoint = json.dumps({"runId": "original", "task": task}).encode()
    report["scheduler"] = {"runId": "original", "receipts": [task]}
    report["first"]["PROJECT"]["workdir"] = task["directory"]
    actions = []

    def engine(args, **kwargs):
        actions.append(args)
        if args[1] == "run":
            assert "--detach" in args and "--interactive" not in args
            assert args[-2:] == ["a" * 64, "supervise"]
            return container
        if args[1] == "exec":
            assert args[2:4] == ["--interactive", container]
            if args[-1] == "observe":
                kwargs["stdout"].write(checkpoint)
                return subprocess.CompletedProcess(args, 0 if problem == "exit" else 75)
            assert args[-1] == "reconnect" and kwargs["input"] == checkpoint
            if problem == "timeout":
                raise subprocess.TimeoutExpired(args, 95)
            if problem == "replaced":
                report["scheduler"]["runId"] = "another"
            if problem == "trace":
                report["first"]["PROJECT"]["native_id"] = "7"
            return json.dumps(report)

    monkeypatch.setattr(subprocess, "run", engine)
    monkeypatch.setattr(subprocess, "check_output", engine)
    if problem:
        error = {"timeout": subprocess.TimeoutExpired, "exit": RuntimeError}.get(
            problem, ValueError
        )
        with pytest.raises(error):
            rehearse.execute(["podman"], "a" * 64, slurm=True, reconnect=True)
    else:
        result = rehearse.execute(["podman"], "a" * 64, slurm=True, reconnect=True)
        assert result["scheduler"]["reconnect"] == {
            "job": "2",
            "observerExit": 75,
            "checkpointSha256": rehearse.sha(checkpoint),
        }
    assert actions[-2] == ["podman", "rm", "--force", "--ignore", container]
    assert actions[-1] == ["podman", "network", "rm", actions[0][-1]]
    assert len([a for a in actions if a[1] == "exec"]) == (1 if problem == "exit" else 2)
