"""Test the disposable Slurm harness without starting an engine or submitting work."""

import subprocess

import pytest

from deploy.nextflow import rehearse
from deploy.slurm import cluster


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
