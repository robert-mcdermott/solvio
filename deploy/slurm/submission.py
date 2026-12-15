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


def initialize(path=JOURNAL):
    run = uuid.uuid4().hex
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE workflow (run TEXT PRIMARY KEY)")
        db.execute("INSERT INTO workflow VALUES (?)", (run,))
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
        run = db.execute("SELECT run FROM workflow").fetchone()[0]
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
    if attempt == 1 and state == "PENDING" and reason == "JobHeldUser":
        command("scontrol", "release", job)
    return job


def receipts(path=JOURNAL):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute("SELECT * FROM tasks ORDER BY attempt")]


if __name__ == "__main__":
    mode, *args = sys.argv[1:]
    directory = str(Path.cwd())
    if not re.fullmatch(r"/work/work/[0-9a-f]{2}/[0-9a-f]{30}", directory) or args != [
        ".command.run"
    ]:
        raise ValueError(f"Expected a Nextflow test task, got {directory} {args}")
    script = hashlib.sha256(Path(".command.run").read_bytes()).hexdigest()
    with closing(sqlite3.connect(JOURNAL.as_uri() + "?mode=rw", uri=True)) as db:
        print("Submitted batch job", submit(db, directory, script, recovering=mode == "recover"))
