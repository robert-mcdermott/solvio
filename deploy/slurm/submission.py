"""Single-user fault injection and submission journal for the synthetic Slurm container."""

import hashlib
import re
import sqlite3
import subprocess
import sys
import uuid
from contextlib import closing
from pathlib import Path

JOURNAL = Path("/work/submissions.sqlite3")
TASK_DIR = re.compile(r"/work/work/[0-9a-f]{2}/[0-9a-f]{30}")


def initialize(path=JOURNAL, *, defer_release=False):
    run = uuid.uuid4().hex
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE workflow (run TEXT PRIMARY KEY, release_mode TEXT NOT NULL)")
        db.execute(
            "INSERT INTO workflow VALUES (?,?)", (run, "deferred" if defer_release else "auto")
        )
        db.execute("""CREATE TABLE tasks (
            attempt INTEGER PRIMARY KEY, directory TEXT NOT NULL UNIQUE,
            script TEXT NOT NULL, job TEXT UNIQUE, recovered TEXT)""")
    return run


def match_job(records, name, directory):
    matches = []
    for row in records.splitlines():
        fields = dict(item.split("=", 1) for item in row.split() if "=" in item)
        if fields.get("JobName") == name:
            matches.append(fields)
    if len(matches) != 1:
        raise ValueError("Unknown submission outcome. Refusing to resubmit.")
    record = matches[0]
    if (
        record.get("Partition") != "test"
        or record.get("WorkDir") != directory
        or record.get("UserId") != "researcher(65532)"
        or not record.get("JobId", "").isdecimal()
    ):
        raise ValueError("Scheduler identity does not match the original task")
    return record["JobId"], record["JobState"], record.get("Reason")


def command(*args):
    return subprocess.check_output(args, text=True, timeout=10).strip()


def submit(db, directory, script, *, recovering=False):
    # Commit the intent before calling Slurm. A racing caller can only look up this attempt.
    with db:
        db.execute("BEGIN IMMEDIATE")
        run, release_mode = db.execute("SELECT run, release_mode FROM workflow").fetchone()
        row = db.execute(
            "SELECT attempt,script,job FROM tasks WHERE directory=?", (directory,)
        ).fetchone()
        if row:
            attempt, saved, job = row
            if saved != script:
                raise ValueError("Task script changed")
        elif recovering:
            raise ValueError("Missing original submission")
        else:
            attempt = db.execute(
                "INSERT INTO tasks(directory,script) VALUES (?,?)", (directory, script)
            ).lastrowid
    name = f"sv-{run}-{attempt}"
    state = reason = None
    if not row:
        args = ["--hold"] if attempt == 1 else []
        job = command(
            "/opt/slurm/bin/sbatch", "--parsable", "--job-name=" + name, *args, ".command.run"
        )
        if not job.isdecimal():
            raise ValueError("Invalid Slurm receipt")
        if attempt == 1:
            # Slurm accepted the job. Discard the reply before committing its ID.
            raise SystemExit(75)
    else:
        found, state, reason = match_job(command("scontrol", "-o", "show", "jobs"), name, directory)
        if job is not None and found != job:
            raise ValueError("Scheduler ID changed")
        job = found
    with db:
        saved = db.execute(
            """UPDATE tasks SET job=?, recovered=CASE WHEN job IS NULL THEN ? ELSE recovered END
            WHERE attempt=? AND (job IS NULL OR job=?)""",
            (job, state, attempt, job),
        )
        if saved.rowcount != 1:
            raise ValueError("Conflicting Slurm receipts")
    if release_mode == "auto" and attempt == 1 and state == "PENDING" and reason == "JobHeldUser":
        command("scontrol", "release", job)
    return job


def task_rows(db):
    db.row_factory = sqlite3.Row
    return [dict(r) for r in db.execute("SELECT * FROM tasks ORDER BY attempt")]


def receipts(path=JOURNAL):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return task_rows(db)


def held_task(path=JOURNAL):
    """Read the live first task without submitting, releasing or changing the journal."""
    if not path.exists():
        return None
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db, db:
        db.execute("BEGIN")
        # The controller can still be initializing the journal.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='tasks'").fetchone():
            return None
        return check_hold(db)


def check_hold(db):
    run, mode = db.execute("SELECT run, release_mode FROM workflow").fetchone()
    if mode != "deferred":
        raise ValueError("No release pending for the replacement observer")
    tasks = task_rows(db)
    if not tasks or tasks[0]["job"] is None:
        return None
    task = tasks[0]
    directory = task["directory"]
    if (
        len(tasks) != 1
        or task["attempt"] != 1
        or task["recovered"] != "PENDING"
        or not TASK_DIR.fullmatch(directory)
    ):
        raise ValueError("Expected one recovered projection task")
    script = Path(directory) / ".command.run"
    if script.is_symlink() or hashlib.sha256(script.read_bytes()).hexdigest() != task["script"]:
        raise ValueError("Task script changed")
    job, state, reason = match_job(
        command("scontrol", "-o", "show", "jobs"), f"sv-{run}-1", directory
    )
    if (job, state, reason) != (task["job"], "PENDING", "JobHeldUser"):
        raise ValueError("Original task is no longer on user hold")
    return {"runId": run, "task": task}


def reconnect(checkpoint, path=JOURNAL):
    # Claim once before releasing. A lost release reply must not trigger a second release.
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = check_hold(db)
        if not current or current != checkpoint:
            raise ValueError("Host checkpoint disagrees with the held task")
        db.execute("UPDATE workflow SET release_mode='claimed' WHERE run=?", (current["runId"],))
    command("scontrol", "release", current["task"]["job"])


if __name__ == "__main__":
    mode, *args = sys.argv[1:]
    directory = str(Path.cwd())
    if not TASK_DIR.fullmatch(directory) or args != [".command.run"]:
        raise ValueError(f"Expected a Nextflow test task, got {directory} {args}")
    script = hashlib.sha256(Path(".command.run").read_bytes()).hexdigest()
    with closing(sqlite3.connect(JOURNAL.as_uri() + "?mode=rw", uri=True)) as db:
        job = submit(db, directory, script, recovering=mode == "recover")
        print("Submitted batch job", job)
