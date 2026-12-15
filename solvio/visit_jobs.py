"""Single-writer job spool for the loopback pilot. Only the runner opens this file."""

import asyncio
import json
import sqlite3
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from .visit_contract import SOCKET, Hex, Submission, digest

KEEP = 24 * 60 * 60
QUEUE_LIMIT = 8
QUEUE_LIFETIME = 300
HISTOGRAM_PIPELINE = "bootstrap.histogram.v1"
RECOVERABLE = ("failed", "changed", "interrupted", "expired")


def checkpoint_digest(owner, job, output):
    return digest(
        json.dumps(
            [owner, job.profile, job.sha256, job.selection.model_dump(), output], sort_keys=True
        )
    )


def read_checkpoint(owner, job, stored):
    checksum, output = stored.split(":", 1)
    if checkpoint_digest(owner, job, output) != checksum:
        raise ValueError("Invalid stage checkpoint")
    return output


class Queue:
    def __init__(self, runner, path, submission=Submission, alternative=None):
        self.submission = submission
        self.runner = runner
        self.alternative = alternative
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            owner TEXT NOT NULL, key TEXT NOT NULL, fingerprint TEXT NOT NULL,
            created INTEGER NOT NULL, state TEXT NOT NULL, pairs INTEGER NOT NULL,
            selection TEXT NOT NULL, sha256 TEXT NOT NULL, profile TEXT NOT NULL,
            payload TEXT, result TEXT, finished INTEGER, PRIMARY KEY(owner,key))""")
        # Older private spools predate retry tracking. Startup holds the runner lock.
        columns = {row["name"] for row in self.db.execute("PRAGMA table_info(jobs)")}
        for name in ("failure", "retry_of", "retry_key", "stage", "checkpoint"):
            if name not in columns:
                self.db.execute(f"ALTER TABLE jobs ADD COLUMN {name} TEXT")
        self.active = None
        self.wake = asyncio.Event()
        # With the exclusive runner socket, a running row here lost its worker.
        with self.db:
            self.db.execute(
                """UPDATE jobs SET state='interrupted', payload=NULL, finished=?,
                checkpoint=CASE WHEN retry_of IS NULL THEN checkpoint END
                WHERE state='running'""",
                (int(time.time()),),
            )
        self.purge()

    def purge(self):
        now = int(time.time())
        with self.db:
            self.db.execute("DELETE FROM jobs WHERE created<=?", (now - KEEP,))
            self.db.execute(
                """UPDATE jobs SET state='expired', payload=NULL, checkpoint=NULL, finished=?
                WHERE state='queued' AND created<=?""",
                (now, now - QUEUE_LIFETIME),
            )

    def select_runner(self, profile):
        for candidate in (self.runner, self.alternative):
            if candidate is not None and candidate.profile["profile"] == profile:
                return candidate
        raise HTTPException(409)

    def submit(self, owner, job):
        self.purge()
        parent = getattr(job, "retry_of", None)
        # Preserve fingerprints for submissions made before retry support.
        payload = job.model_dump_json(exclude={"retry_of"} if parent is None else set())
        fingerprint = digest(payload)
        prior = self.db.execute(
            "SELECT fingerprint FROM jobs WHERE owner=? AND key=?", (owner, job.key)
        ).fetchone()
        if prior:
            if prior[0] != fingerprint:
                raise HTTPException(409)
            return self.get(owner, job.key)
        selected = self.select_runner(job.profile)
        count, selection = job.metadata()
        if (
            self.db.execute("SELECT count(*) FROM jobs WHERE state='queued'").fetchone()[0]
            >= QUEUE_LIMIT
        ):
            raise HTTPException(429)
        if self.db.execute("SELECT count(*) FROM jobs WHERE owner=?", (owner,)).fetchone()[0] >= 50:
            raise HTTPException(429)
        staged = selected.profile.get("pipeline") == HISTOGRAM_PIPELINE
        profile = json.dumps(selected.profile, sort_keys=True)
        stage = "estimate" if staged else None
        checkpoint = None
        with self.db:
            if (
                staged
                and self.db.execute(
                    """SELECT 1 FROM jobs WHERE owner=? AND sha256=? AND selection=? AND profile=?
                AND state IN ('queued','running')""",
                    (owner, job.sha256, json.dumps(selection), profile),
                ).fetchone()
            ):
                raise HTTPException(409, "duplicate")
            if parent:
                # Claim and enqueue together. Deleting a child never replenishes the parent's retry.
                claimed = self.db.execute(
                    """UPDATE jobs SET retry_key=? WHERE owner=? AND key=?
                    AND state IN (?,?,?,?) AND retry_of IS NULL AND retry_key IS NULL
                    AND sha256=? AND selection=?""",
                    (job.key, owner, parent, *RECOVERABLE, job.sha256, json.dumps(selection)),
                )
                if claimed.rowcount != 1:
                    raise HTTPException(409)
                previous = self.db.execute(
                    "SELECT profile,stage,checkpoint FROM jobs WHERE owner=? AND key=?",
                    (owner, parent),
                ).fetchone()
                if (
                    staged
                    and previous["stage"] == "histogram"
                    and json.loads(previous["profile"])["profile"] == job.profile
                ):
                    checkpoint = previous["checkpoint"]
                    try:
                        if not checkpoint:
                            raise ValueError
                        read_checkpoint(owner, job, checkpoint)
                    except ValueError as exc:
                        raise HTTPException(409) from exc
                    stage = "resume_histogram"
                if previous["checkpoint"]:
                    self.db.execute(
                        "UPDATE jobs SET checkpoint=NULL WHERE owner=? AND key=?", (owner, parent)
                    )
            self.db.execute(
                """INSERT INTO jobs
                (owner,key,fingerprint,created,state,pairs,selection,sha256,profile,payload,retry_of,stage,checkpoint)
                VALUES (?,?,?,?,'queued',?,?,?,?,?,?,?,?)""",
                (
                    owner,
                    job.key,
                    fingerprint,
                    int(time.time()),
                    count,
                    json.dumps(selection),
                    job.sha256,
                    profile,
                    payload,
                    parent,
                    stage,
                    checkpoint,
                ),
            )
        self.wake.set()
        return self.get(owner, job.key)

    @staticmethod
    def summary(row):
        return {
            **{k: row[k] for k in ("key", "state", "pairs", "created", "finished")},
            "expires": row["created"] + KEEP,
            "table": json.loads(row["selection"]).get("table"),
            **({"stage": row["stage"]} if row["stage"] else {}),
        }

    def history(self, owner):
        self.purge()
        return [
            self.summary(r)
            for r in self.db.execute(
                """SELECT key,state,pairs,created,finished,selection,stage FROM jobs WHERE owner=?
            ORDER BY rowid DESC""",
                (owner,),
            )
        ]

    def get(self, owner, key):
        self.purge()
        row = self.db.execute("SELECT * FROM jobs WHERE owner=? AND key=?", (owner, key)).fetchone()
        if not row:
            raise HTTPException(404)
        item = self.summary(row)
        recoverable = row["state"] in RECOVERABLE and "retry_of" in self.submission.model_fields
        if row["retry_of"]:
            item["retryOf"] = row["retry_of"]
        if recoverable:
            item["failure"] = row["failure"] or row["state"]
            item["canRetry"] = not row["retry_of"] and not row["retry_key"]
        if recoverable or row["state"] == "completed":
            item.update(
                profile=json.loads(row["profile"]),
                sha256=row["sha256"],
                selection=json.loads(row["selection"]),
            )
        if row["state"] == "completed":
            item["output"] = json.loads(row["result"])
        return item

    def save_stage(self, identity, job, output):
        checkpoint = checkpoint_digest(identity[0], job, output) + ":" + output
        with self.db:
            saved = self.db.execute(
                """UPDATE jobs SET checkpoint=?, stage='histogram' WHERE owner=? AND key=?
                AND state='running' AND stage='estimate'""",
                (checkpoint, *identity),
            )
            if not saved.rowcount:
                raise asyncio.CancelledError

    def finish(self, identity, state, output=None, *, failure=None):
        with self.db:
            self.db.execute(
                """UPDATE jobs SET state=?,result=?,failure=?,finished=?,payload=NULL,
                checkpoint=CASE WHEN ?='completed' OR retry_of IS NOT NULL THEN NULL ELSE checkpoint END
                WHERE owner=? AND key=? AND state='running'""",
                (state, output, failure, int(time.time()), state, *identity),
            )

    def cancel(self, owner, key):
        item = self.get(owner, key)
        if item["state"] in ("queued", "running"):
            with self.db:
                self.db.execute(
                    """UPDATE jobs SET state='canceled',payload=NULL,checkpoint=NULL,finished=?
                    WHERE owner=? AND key=?""",
                    (int(time.time()), owner, key),
                )
            if self.active and self.active[0] == (owner, key):
                self.active[1].cancel()
        return self.get(owner, key)

    def delete(self, owner, key):
        if self.get(owner, key)["state"] in ("queued", "running"):
            raise HTTPException(409)
        with self.db:
            self.db.execute("DELETE FROM jobs WHERE owner=? AND key=?", (owner, key))
        return {"deleted": True}

    async def process_one(self):
        self.purge()
        row = self.db.execute("""SELECT owner,key,payload,stage,checkpoint,fingerprint FROM jobs WHERE state='queued'
            ORDER BY rowid LIMIT 1""").fetchone()
        if not row:
            return False
        identity = row["owner"], row["key"]
        with self.db:
            self.db.execute("UPDATE jobs SET state='running' WHERE owner=? AND key=?", identity)
        try:
            if not row["payload"] or digest(row["payload"]) != row["fingerprint"]:
                raise ValueError
            job = self.submission.model_validate_json(row["payload"])
            if job.key != identity[1]:
                raise ValueError
            runner = self.select_runner(job.profile)
            kwargs = {}
            if runner.profile.get("pipeline") == HISTOGRAM_PIPELINE:
                if row["stage"] == "resume_histogram":
                    if not row["checkpoint"] or not job.retry_of:
                        raise ValueError
                    kwargs["checkpoint"] = read_checkpoint(identity[0], job, row["checkpoint"])
                elif row["stage"] == "estimate":
                    kwargs["save"] = lambda output: self.save_stage(identity, job, output)
                else:
                    raise ValueError
            elif row["stage"]:
                raise HTTPException(409)
            task = asyncio.create_task(runner.execute(job, **kwargs))
            self.active = (identity, task)
            result = await task
            self.finish(identity, "completed", result.model_dump_json())
        except asyncio.CancelledError:
            self.finish(identity, "interrupted")
            if asyncio.current_task().cancelling():
                raise
        except HTTPException as exc:
            self.finish(identity, "changed" if exc.status_code == 409 else "failed")
        except TimeoutError:
            self.finish(identity, "failed", failure="timeout")
        except (OSError, RuntimeError):
            self.finish(identity, "failed", failure="runner")
        except (ValueError, KeyError):
            self.finish(identity, "failed", failure="validation")
        finally:
            self.active = None
        return True

    async def work(self):
        while True:
            self.wake.clear()
            if not await self.process_one():
                try:
                    await asyncio.wait_for(self.wake.wait(), timeout=30)
                except TimeoutError:
                    pass


SPOOL = SOCKET.with_suffix(".sqlite3")


def service(runner, path=SPOOL, submission=Submission, alternative=None):
    @asynccontextmanager
    async def lifespan(app):
        queue = app.state.queue = Queue(runner, path, submission, alternative)
        worker = asyncio.create_task(queue.work())
        try:
            yield
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            queue.db.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/")
    async def preview():
        return runner.profile

    @app.get("/profiles")
    async def profiles():
        return [r.profile for r in (runner, alternative) if r is not None]

    @app.post("/{owner}", status_code=202)
    async def submit(owner: Hex, job: submission):
        return app.state.queue.submit(owner, job)

    @app.get("/{owner}")
    async def history(owner: Hex):
        return {"jobs": app.state.queue.history(owner)}

    @app.get("/{owner}/{key}")
    async def status(owner: Hex, key: str):
        return app.state.queue.get(owner, key)

    @app.post("/{owner}/{key}")
    async def cancel(owner: Hex, key: str):
        return app.state.queue.cancel(owner, key)

    @app.delete("/{owner}/{key}")
    async def delete(owner: Hex, key: str):
        return app.state.queue.delete(owner, key)

    return app
