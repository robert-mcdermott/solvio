"""Run only inside the private synthetic Slurm rehearsal container."""

import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

STATES = {"COMPLETED", "FAILED", "CANCELLED", "TIMEOUT", "NODE_FAIL"}


def command(*args):
    return subprocess.check_output(args, text=True, timeout=10).strip()


def wait_for(probe, description, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = probe()
        if value:
            return value
        time.sleep(0.3)
    raise TimeoutError(f"Timed out waiting for {description}")


@contextmanager
def daemon(*args):
    with (
        Path(args[0] + ".log").open("w+") as log,
        subprocess.Popen(args, stdout=log, stderr=log) as process,
    ):
        try:
            yield process
        except Exception:
            log.seek(0)
            print(log.read()[-1600:], file=sys.stderr)
            raise
        finally:
            process.terminate()
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()


@contextmanager
def cluster():
    if os.getuid() != 65532 or Path.cwd() != Path("/work"):
        raise RuntimeError("Requires a disposable test container")
    routes = Path("/proc/net/route").read_text().splitlines()[1:]
    if any(row.split()[1] == "00000000" for row in routes):
        raise RuntimeError("Refusing to start on a network with a default route")
    for name in ("auth", "controller", "node"):
        Path(name).mkdir(mode=0o711 if name == "auth" else 0o700)
    with Path("auth/key").open("xb") as key:
        os.fchmod(key.fileno(), 0o600)
        key.write(os.urandom(128))
    with ExitStack() as stack:

        def start(*args, ready):
            service = stack.enter_context(daemon(*args))

            def check():
                if service.poll() is not None:
                    raise RuntimeError(f"{args[0]} exited during startup")
                return ready()

            wait_for(check, args[0])

        start(
            "munged",
            "--foreground",
            "--key-file=/work/auth/key",
            "--seed-file=/work/auth/seed",
            "--pid-file=/work/auth/pid",
            "--socket=/work/auth/munge.socket.2",
            ready=Path("auth/munge.socket.2").is_socket,
        )
        start(
            "slurmctld",
            "-D",
            ready=lambda: (
                Path("controller/ctld.pid").is_file() and "is UP" in command("scontrol", "ping")
            ),
        )
        start(
            "slurmd",
            "-D",
            "-N",
            "solvio",
            ready=lambda: command("sinfo", "-h", "-o", "%T") == "idle",
        )
        yield


def status(job_id):
    record = command("scontrol", "-o", "show", "job", job_id)
    fields = dict(field.split("=", 1) for field in record.split() if "=" in field)
    if fields.get("JobId") != job_id or fields.get("Partition") != "test":
        raise ValueError("Unexpected Slurm job identity")
    return {k: fields[k] for k in ("JobId", "JobState", "ExitCode", "NodeList", "Partition")}


def wait_state(job_id, expected):
    def probe():
        record = status(job_id)
        state = record["JobState"]
        if state == expected:
            return record
        if state in STATES:
            raise RuntimeError(f"Unexpected scheduler result: {record}")
        return None

    return wait_for(probe, f"job {job_id} to become {expected}")


def cancel_probe():
    job = command(
        "sbatch",
        "--parsable",
        "--job-name=cancel-test",
        "--hold",
        "--wrap=touch /work/started && sleep 60",
    )
    if not job.isdecimal():
        raise ValueError("Expected a Slurm job ID")
    pending = wait_state(job, "PENDING")
    command("scontrol", "release", job)
    running = wait_state(job, "RUNNING")
    wait_for(Path("started").exists, "test task to start")
    command("scancel", job)
    cancelled = wait_state(job, "CANCELLED")
    wait_for(lambda: not command("squeue", "-h"), "empty queue")
    return [pending, running, cancelled]


def jobs_for(report):
    first, resumed = report["first"], report["resume"]
    for stage in ("PROJECT", "ESTIMATE"):
        if first[stage]["native_id"] != resumed[stage]["native_id"]:
            raise ValueError(f"Cached step changed scheduler ID: {stage}")
    tasks = [first[name] for name in ("PROJECT", "ESTIMATE", "HISTOGRAM")]
    tasks.append(resumed["HISTOGRAM"])
    ids = [task["native_id"] for task in tasks]
    if len(set(ids)) != 4 or not all(i.isdecimal() for i in ids):
        raise ValueError("Expected four distinct Slurm job IDs")
    return tasks


def verify_jobs(report, cancellation):
    records = []
    for task in jobs_for(report):
        record = wait_state(task["native_id"], task["status"])
        if record["ExitCode"] != task["exit"] + ":0" or record["NodeList"] != "solvio":
            raise ValueError(f"Trace and Slurm disagree: {record}")
        records.append(record | {"Stage": task["process"]})
    wait_for(lambda: not command("squeue", "-h"), "workflow to drain")
    # This disposable controller retains every job throughout the test.
    expected = {row["JobId"] for row in records} | {cancellation[0]["JobId"]}
    actual = {
        field.removeprefix("JobId=")
        for field in command("scontrol", "-o", "show", "jobs").split()
        if field.startswith("JobId=")
    }
    if len(expected) != 5 or expected != actual:
        raise ValueError("Unexpected job count or untracked submission")
    return records


def container_usage(root=Path("/sys/fs/cgroup")):
    """Sample the disposable scheduler cgroup only, never host-wide counters."""
    try:
        if int((root / "memory.max").read_text()) != 512 * 2**20:
            return None
        quota, period = (root / "cpu.max").read_text().split()
        if int(quota) != int(period) or int(period) <= 0:
            return None
        counters = dict(line.split() for line in (root / "cpu.stat").read_text().splitlines())
        cpu = int(counters["usage_usec"])
        peak = int((root / "memory.peak").read_text())
        if 0 < cpu <= 130_000_000 and 0 < peak <= 512 * 2**20:
            return {"cpu_ms": (cpu + 999) // 1000, "peak_mib": (peak + 2**20 - 1) // 2**20}
    except (KeyError, ValueError, OSError):
        pass
    return None


def run(*, defer_release=False):
    import check
    import submission

    shutil.copyfile("/rehearsal/slurm.config", "nextflow.config")
    with cluster():
        cancellation = cancel_probe()
        run_id = submission.initialize(defer_release=defer_release)
        os.environ["PATH"] = "/rehearsal/bin:" + os.environ["PATH"]
        report = check.run()
        receipts = submission.receipts()
        if (
            len(receipts) != 4
            or receipts[0]["recovered"] != "PENDING"
            or [(r["job"], r["directory"]) for r in receipts]
            != [(task["native_id"], task["workdir"]) for task in jobs_for(report)]
        ):
            raise ValueError("Submission journal disagrees with Nextflow")
        records = verify_jobs(report, cancellation)
        report["scheduler"] = {
            "runId": run_id,
            "receipts": receipts,
            "version": command("sinfo", "--version"),
            "cancellation": cancellation,
            "jobs": records,
        }
        return report


def supervise():
    """Keep the scheduler and Nextflow alive across the two short-lived observers."""
    try:
        result = run(defer_release=True)
        Path("pending.json").write_text(json.dumps(result))
        Path("pending.json").rename("result.json")
    except Exception as exc:
        Path("failure").write_text(str(exc)[-1600:])
        raise
    finally:
        # The host removes this private container after collecting the result.
        time.sleep(120)


def observe(mode):
    import submission

    def ready():
        if Path("failure").exists():
            raise RuntimeError(Path("failure").read_text())
        if mode == "observe":
            return submission.held_task()
        return Path("result.json").is_file()

    if mode == "observe":
        print(json.dumps(wait_for(ready, "first held job", timeout=55)), flush=True)
        # Stop after recording the identity, before permitting the task to run.
        raise SystemExit(75)
    submission.reconnect(json.load(sys.stdin))
    wait_for(ready, "verified Slurm report", timeout=90)
    print(Path("result.json").read_text())


if __name__ == "__main__":
    if len(sys.argv) == 1:
        report = run()
        if usage := container_usage():
            report["usage"] = usage
        print(json.dumps(report))
    elif sys.argv[1:] == ["supervise"]:
        supervise()
    elif sys.argv[1:] in (["observe"], ["reconnect"]):
        observe(sys.argv[1])
    else:
        raise ValueError("Unknown rehearsal mode")
