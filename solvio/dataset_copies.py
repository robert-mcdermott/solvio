"""Save a public study to Files: a table of its samples and a table of its values.

The worker does this in the background. It copies the files from NCBI to a working folder,
continues there after an interruption, lets a separate program check and convert the values, and
adds both tables in one step. A study is therefore never half saved. The access of the person who
asked is checked before each request and again when the tables are added.

A tumor study from cBioPortal has the clinical facts of its samples and the measurements of chosen
genes. A dataset from CELLxGENE has its original file and a table of its donors.
"""

import asyncio
import csv
import errno
import gzip
import hashlib
import io
import json
import logging
import shutil
import sys
import tempfile
import threading
import uuid
import zlib
from datetime import timedelta
from pathlib import Path
from time import monotonic

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, close_old_connections, transaction
from django.db.models import F, Q
from django.http import Http404, HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from . import cbioportal, cellxgene, geo_files, geo_records, study_kinds, study_lists
from . import library_storage as storage
from . import research_files as files
from .access import body, error
from .code_files import MAX_INPUT
from .code_runs import supported
from .dataset_records import collections, keep, permitted, read_study
from .geo_records import PROBLEMS, Unusable
from .library_metadata import column_names
from .models import DatasetCopy, LibraryFile, LibraryVersion, PublicDataset
from .outbound import AccessChanged, run_access
from .pdf_files import limited
from .pdf_text import NotReadable
from .sources import CBIO, CELLS
from .study_kinds import kind_of

log = logging.getLogger(__name__)

KIND = "dataset"
FOLDER = "Public data"
GiB = 1024**3
LEASE = timedelta(minutes=3)
# When a service doesn't answer, a copy waits for the end of its lease and goes on by itself.
TRIES = 6
MAX_WAITING = 10
SHOWN = timedelta(days=1)
# How long the files of a failed copy wait for another try.
LEFTOVERS = timedelta(days=2)
CONVERT_SECONDS = 45 * 60
CONVERT_MEMORY = 3 * GiB
# A packed table of numbers is about a third of the plain one.
UNPACKED = 12

STATED = {
    "damaged": "The file at NCBI is damaged, so Solvio can’t use it.",
    "short": "The table at NCBI ends too early, so some values are missing. Nothing was saved.",
    "words": "The table of values holds words where numbers belong, so Solvio can’t use it.",
    "empty": "The table of this study holds no values.",
    "samples": PROBLEMS["layout"],
    "slow": "Checking this study took too long.",
    "heavy": "This study needs more memory than the server has.",
    "disk": files.NO_ROOM,
    "storage": "The storage for files is unavailable. Try again later.",
    "access": "You can no longer add files here.",
    "setup": "Something went wrong while saving. The log of the server says more.",
    "killed": "Saving this study stopped Solvio’s worker several times, so Solvio gave up. The server "
    "may have too little memory for it.",
}


CHANGED = "These files changed meanwhile. Try again."


class Refused(Exception):
    """Why a copy can't be saved, in words for the person who asked."""


class Gone(Exception):
    """The copy was canceled, or another worker has it."""


def reason(key, accession):
    if key in STATED:
        return STATED[key]
    return study_kinds.said(accession, key) if key in PROBLEMS or key in OWN else STATED["setup"]


# Problems that only one collection has.
OWN = {key for words in study_kinds.SAID.values() for key in words}


# The person who asked


def requester(row):
    """A request of the person who asked, so that every later step checks their access again."""
    user = User.objects.filter(pk=row.uploader, is_active=True).first()
    if not user:
        raise PermissionDenied
    request = HttpRequest()
    request.user = user
    lab = row.lab_id or (row.project.lab_id if row.project_id else None)
    if lab:
        request.META["HTTP_X_SOLVIO_LAB"] = str(lab)
    return request, files.space_of(row)


def still_allowed(row):
    if not DatasetCopy.objects.filter(pk=row.pk, claimed=row.claimed).exists():
        return False
    try:
        with transaction.atomic():
            request, space = requester(row)
            lab = files.authorize(request, write=True)
            files.locate(request, lab, space)
            return permitted(request.user, lab, row.accession)
    except (Http404, PermissionDenied):
        return False


# Working files


def workplace():
    """The folder for unfinished copies: beside the files, or in the server's temporary folder."""
    if not settings.LIBRARY_BUCKET:
        return storage.root() / "solvio" / "copies"
    return Path(tempfile.gettempdir()) / "solvio-copies"


def clean_up():
    """Remove what canceled and abandoned copies left behind."""
    place = workplace()
    if not place.is_dir() or not supported():
        return
    active = DatasetCopy.objects.filter(
        Q(state="waiting") | Q(state="failed", finished__gt=timezone.now() - LEFTOVERS)
    )
    known = {str(pk) for pk in active.values_list("pk", flat=True)}
    for folder in place.iterdir():
        if folder.name not in known:
            shutil.rmtree(folder, ignore_errors=True)


# One copy


class Progress:
    """Tells how far a copy is, and holds the claim on it."""

    def __init__(self, row):
        self.row, self.last, self.before = row, 0.0, 0

    async def __call__(self, got, size=None):
        if monotonic() - self.last > 1:
            await self.say(done=self.before + got)

    async def say(self, **fields):
        self.last = monotonic()
        if not await sync_to_async(extend)(self.row, fields):
            raise Gone


def extend(row, fields):
    now = timezone.now()
    mine = DatasetCopy.objects.filter(pk=row.pk, claimed=row.claimed, state="waiting")
    if not mine.update(claimed=now, **fields):
        return False
    row.claimed = now
    return True


async def held(work, progress):
    """Do the work of a copy while its claim is kept, however long a single step takes."""
    task = asyncio.ensure_future(work)
    try:
        while not (await asyncio.wait({task}, timeout=20))[0]:
            await progress.say()
        return task.result()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def place_of(row):
    """Where a copy goes, as research_files.locate says it."""
    ids = {k: getattr(row, k + "_id") for k in ("owner", "project", "lab")}
    return {k: v for k, v in ids.items() if v}


def crowded(place, folder, accession, size):
    """Whether a study surely won't fit. It is better to hear that before hours of copying."""
    here = LibraryFile.objects.filter(**place, folder=folder, deleted=None)
    if here.filter(versions__origin__accession=accession).exists():
        # Only what changed needs space.
        return False
    # Only a file that stays as it is has a known size. Another table takes about as much as its source.
    needed = size if kind_of(accession).name == CELLS else size // 3
    return files.in_use(place) + needed > files.limit(place)


async def make(row, client, progress):
    """Copy, check and convert a study. Returns the tables to save."""
    kind = kind_of(row.accession).name
    record = await read_study(client, row.accession)
    await sync_to_async(keep)(row.accession, record)
    if record["problem"]:
        raise Unusable(record["problem"])
    if kind == CBIO:
        return await tumors(row, client, record, progress)
    tables = record["tables"]
    total = sum(t["size"] for t in tables)
    await progress.say(title=record["title"][:500], stage="copying", size=total)
    place = workplace() / str(row.pk)
    place.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(t["size"] > settings.DATASET_MAX_COPY for t in tables):
        raise Unusable("large")
    if (1.2 if kind == CELLS else 3) * total > await asyncio.to_thread(room, place):
        raise Unusable("disk")
    if await sync_to_async(crowded)(place_of(row), row.folder, row.accession, total):
        raise Refused(files.NO_SPACE)
    if kind == CELLS:
        return await cells(client, record, place, progress)
    made = []
    for n, table in enumerate(tables):
        folder = place / str(n)
        folder.mkdir(mode=0o700, exist_ok=True)
        about = await geo_files.copy(
            client,
            table["url"],
            folder / "values",
            most=settings.DATASET_MAX_COPY,
            progress=progress,
        )
        progress.before += about["done"]
        await progress.say(stage="genes", done=progress.before)
        lists = await geo_files.copy_genes(client, record, table, folder, last=row.tries >= TRIES)
        await progress.say(stage="checking")
        facts = await convert(table, folder, lists)
        made += await asyncio.to_thread(described, record, table, folder, about, lists, facts)
    await progress.say(stage="saving")
    return record, made


def begun(record, table, **more):
    """Where the tables of a study came from, for every collection."""
    accession = record["accession"]
    return {
        "kind": KIND,
        "accession": accession,
        "collection": kind_of(accession).name,
        "title": record["title"],
        "url": study_kinds.page(accession),
        "pubmed": record["pubmed"],
        "released": record["released"],
        "paper": record.get("paper", ""),
        "doi": record.get("doi", ""),
        "platform": "",
        "source": table["source"],
        "from": table["url"],
        "changed": None,
        "read": timezone.now().date().isoformat(),
        "count": len(record["samples"]),
        "lacking": 0,
        **more,
    }


def written(path, rows, *, packed=False):
    """Write a table. The same rows always give the same bytes, so nothing is saved twice."""
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows(rows)
    data = text.getvalue().encode()
    path.write_bytes(gzip.compress(data, 6, mtime=0) if packed else data)
    return sized(path)


async def tumors(row, client, record, progress):
    """The clinical facts of a tumor study with what was measured for the chosen genes."""
    await progress.say(title=record["title"][:500], stage="genes", done=0, size=0)
    # Somebody else may have saved this study with other genes since this copy was asked for.
    wanted = together(
        await sync_to_async(saved_genes)(place_of(row), row.folder, row.accession), row.genes
    )
    if len(wanted) > cbioportal.MAX_GENES:
        raise Refused(TOO_MANY_GENES)
    genes, unknown = await cbioportal.genes_named(client, wanted)

    async def tell(done, steps):
        await progress.say(done=done, size=steps)

    found, looked = await cbioportal.values(client, record, genes, tell)
    await progress.say(stage="checking")
    full = cbioportal.with_genes(record, genes, found, looked)
    place = workplace() / str(row.pk)
    place.mkdir(mode=0o700, parents=True, exist_ok=True)
    stem, use = study_kinds.stem(record), record["tables"][0]["use"]
    named = {
        "chosen": [g["name"] for g in genes],
        "unknown": unknown,
        # The study looked at other genes only. Saving it again wouldn't help.
        "unmeasured": cbioportal.unmeasured(genes, found, looked),
    }
    origin = begun(record, record["tables"][0], **named)
    origin["measured"] = {what: p["name"] for what, p in use.items() if what in found}
    file = await asyncio.to_thread(
        written, place / "samples.csv", geo_records.rows(full, full["samples"])
    )
    if file["size"] > MAX_INPUT:
        raise Refused(
            "With so many genes, this study is too large for a question. Choose fewer genes."
        )
    clinical = f"Tumor samples of {record['title']}"
    made = [
        {
            **file,
            "name": stem + "_samples.csv",
            "description": (clinical + (f", with {', '.join(named['chosen'])}" if genes else ""))[
                :400
            ],
            "origin": {
                **origin,
                "table": "samples",
                "samples": [s["sample"] for s in full["samples"]],
            },
        }
    ]
    if rows := cbioportal.expression(full, genes, found):
        numbers = [float(v) for r in rows[1:] for v in r[2:] if v != ""]
        about = {
            "rows": len(rows) - 1,
            "first": "gene_id",
            "named": len(rows) - 1,
            "blank": sum(v == "" for r in rows[1:] for v in r[2:]),
            "low": min(numbers),
            "high": max(numbers),
            "whole": all(n.is_integer() for n in numbers),
            # Some values are listed as z-scores but aren’t. Real ones lie on both sides of zero.
            "scaled": bool(use["expression"].get("scaled")) and min(numbers) < 0,
        }
        made.append(
            {
                **await asyncio.to_thread(written, place / "values.csv.gz", rows, packed=True),
                "name": stem + "_values.csv.gz",
                "description": f"Expression of {len(rows) - 1} genes in {len(rows[0]) - 2:,} "
                f"samples of {record['title']}"[:400],
                "origin": {**origin, "table": "values", "genes": None, **about},
            }
        )
    record["unknown"] = unknown
    await progress.say(stage="saving")
    return record, made


async def cells(client, record, place, progress):
    """The original file of a single-cell dataset, with a table of its donors."""
    (table,) = record["tables"]
    copied = await geo_files.copy(
        client,
        table["url"],
        place / "cells.h5ad",
        most=settings.DATASET_MAX_COPY,
        progress=progress,
        send=cellxgene.send,
    )
    await progress.say(stage="checking")
    with (place / "cells.h5ad").open("rb") as source:
        if source.read(8) != b"\x89HDF\r\n\x1a\n" or copied["done"] != table["size"]:
            raise Unusable("record")
    file = await asyncio.to_thread(sized, place / "cells.h5ad")
    donors = [s["facts"].get(cellxgene.DONOR) for s in record["samples"]]
    donors = list(dict.fromkeys(d for d in donors if d))
    stem = study_kinds.stem(record)
    # “Sample” gets another name in the table, because its first column is called “sample”.
    called = {name: label for label, _, name in geo_records.columns(record)}
    origin = begun(
        record,
        table,
        changed=copied.get("changed"),
        keys=table["keys"],
        columns=[called.get(k, k) for k in table["keys"]],
        group=record["group"],
        cells=record["cells"],
        donors=len(donors),
    )
    rows = await asyncio.to_thread(
        written, place / "samples.csv", geo_records.rows(record, record["samples"])
    )
    await progress.say(stage="saving")
    return record, [
        {
            **rows,
            "name": stem + "_samples.csv",
            "description": f"Donors of {record['title']}"[:400],
            "origin": {**origin, "table": "samples", "samples": donors},
        },
        {
            **file,
            "name": stem + "_cells.h5ad",
            "description": f"{record['cells']:,} cells of {len(donors):,} donors. {record['title']}"[
                :400
            ],
            "origin": {**origin, "table": "values", "genes": None, "rows": record["cells"]},
        },
    ]


def room(place):
    if not settings.LIBRARY_BUCKET:
        return storage.free_space()
    return shutil.disk_usage(place).free - GiB


async def convert(table, folder, lists):
    """Let a separate program without Solvio's settings read the values and check them."""
    task = {
        "kind": table["source"],
        "values": str(folder / "values"),
        "samples": table["samples"],
        "layout": table.get("layout"),
        "genes": lists.get("genes"),
        "human": lists.get("human"),
        "out": str(folder / "values.csv.gz"),
        "most": UNPACKED * settings.DATASET_MAX_COPY,
    }
    said = await limited(
        [sys.executable, "-E", "-s", "-m", "solvio.geo_tables"],
        json.dumps(task).encode(),
        seconds=CONVERT_SECONDS,
        most=CONVERT_MEMORY,
    )
    facts = json.loads(said)
    if "error" in facts:
        raise Unusable(facts["error"])
    if facts["rows"] < table.get("rows", 0):
        # The record says how many rows the table has.
        raise Unusable("short")
    return facts


def sized(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(storage.CHUNK):
            digest.update(chunk)
    return dict(path=path, size=path.stat().st_size, sha256=digest.hexdigest())


def described(record, table, folder, about, lists, facts):
    """The two files of a table with everything that says where they came from."""
    accession, platform = record["accession"], table["platform"]
    known = {s["sample"]: s for s in record["samples"]}
    # The rows follow the columns of the values: some programs trust that without looking.
    order = {n: i for i, n in enumerate(facts["columns"])}
    numbers = sorted(table["samples"], key=lambda n: order.get(n, len(order)))
    samples = [known[n] for n in numbers]
    lacking = set(facts["lacking"])
    text = io.StringIO()
    extra = {n: "no" if n in lacking else "yes" for n in table["samples"]} if lacking else None
    csv.writer(text, lineterminator="\n").writerows(
        geo_records.rows(record, samples, ("has_values", extra) if extra else None)
    )
    path = folder / "samples.csv"
    path.write_text(text.getvalue(), encoding="utf-8")
    several = len(record["tables"]) > 1
    stem = "_".join([accession, *([platform or f"part{folder.name}"] if several else [])])
    origin = {
        "kind": KIND,
        "accession": accession,
        "title": record["title"],
        "url": geo_records.PAGE + accession,
        "pubmed": record["pubmed"],
        "released": record["released"],
        "platform": platform,
        "source": table["source"],
        "from": table["url"],
        "changed": about.get("changed"),
        "read": timezone.now().date().isoformat(),
        "count": len(samples),
        "lacking": len(lacking),
    }
    kept = ("rows", "first", "blank", "named", "trouble", "low", "high", "whole")
    values = {k: facts[k] for k in kept}
    if facts["infinite"]:
        values["infinite"] = facts["infinite"]
    genes = lists.get("list") if facts["names"] == "chip" else None
    if facts["named"] and not genes and facts["names"]:
        genes = geo_records.HUMAN_GENES if facts["names"] != "same" else None
    row = "probe" if facts["first"] == "probe" else "gene"
    return [
        {
            **sized(path),
            "name": stem + "_samples.csv",
            "description": f"Samples of {accession}: {record['title']}"[:400],
            "origin": {**origin, "table": "samples", "samples": numbers},
        },
        {
            "path": folder / "values.csv.gz",
            "size": facts["size"],
            "sha256": facts["sha256"],
            "name": stem + "_values.csv.gz",
            "description": f"Values of {accession}: {facts['rows']:,} {row}s in "
            f"{len(facts['columns']):,} samples. {record['title']}"[:400],
            "origin": {**origin, "table": "values", "genes": genes, **values},
        },
    ]


# Adding the tables to Files


def refusal(answer):
    return Refused(json.loads(answer.content).get("error") or STATED["setup"])


def versions_of(request, space, row, made):
    """A new version for each table. One that is there already, unchanged, stays as it is."""
    lab = files.authorize(request, write=True)
    place = files.locate(request, lab, space)
    found = []
    chosen = {g.casefold() for g in [*made[0]["origin"].get("chosen", ())]}
    chosen |= {g.casefold() for g in made[0]["origin"].get("unknown", ())}
    if {g.casefold() for g in saved_genes(place, row.folder, row.accession)} - chosen:
        raise Refused("This study was just saved with other genes. Try again to add yours.")
    for item in made:
        name = item["name"]
        same = files.LibraryFile.objects.filter(
            **place, folder=row.folder, name=name, deleted=None
        ).first()
        latest = same.versions.first() if same else None
        if latest and latest.sha256 == item["sha256"]:
            found.append((item, latest, False))
            continue
        if latest and (latest.origin or {}).get("accession") != row.accession:
            raise Refused(
                f"A file named {name} is already in {row.folder}. Rename or move it, then try again."
            )
        version = LibraryVersion(
            pk=item.get("pk") or uuid.uuid4(),
            uploader=row.uploader,
            size=item["size"],
            sha256=item["sha256"],
            suffix="." + name.rsplit(".", 1)[1],
            store=storage.store_id(),
            origin=item["origin"],
            columns=item["columns"],
        )
        answer = files.allocate(
            request,
            space,
            row.folder,
            name,
            str(latest.pk) if latest else None,
            version,
            beside=[other for _, other, new in found if new],
        )
        if isinstance(answer, JsonResponse):
            raise refusal(answer)
        found.append((item, version, True))
    return lab, found


def allocated(row, made):
    """The new versions whose contents have to be stored.

    The copy remembers them, so that nothing stays behind if the worker is killed meanwhile."""
    request, space = requester(row)
    with transaction.atomic():
        _, found = versions_of(request, space, row, made)
        new = [(item, version) for item, version, fresh in found if fresh]
        storing = [dict(pk=str(v.pk), store=v.store, suffix=v.suffix) for _, v in new]
        if not extend(row, {"result": {"storing": storing}}):
            raise Gone
    for item, version in new:
        item["pk"] = version.pk
        if files.full_disk(version, version.size):
            raise Refused(files.NO_ROOM)
    return new


async def stored(item, version):
    """Store the contents of a version. If the worker stops, the transfer ends, too."""
    stop = threading.Event()
    sending = asyncio.ensure_future(
        asyncio.to_thread(storage.store_file, item["path"], version, stop)
    )
    try:
        await asyncio.shield(sending)
    finally:
        stop.set()
        await asyncio.gather(sending, return_exceptions=True)


def entered(row, record, made, storing):
    """Add all tables in one step. Then nothing in storing may be removed any more."""
    request, space = requester(row)
    with transaction.atomic():
        lab, found = versions_of(request, space, row, made)
        for item, version, new in found:
            if new and "pk" not in item:
                # The file was there a moment ago, so its contents were not stored again.
                raise Refused(CHANGED)
            if new:
                if problem := files.enter(request, lab, space, version, item["description"]):
                    raise refusal(problem)
            elif "chosen" in item["origin"]:
                # A gene without any value changes no table, and it must not be asked for again.
                genes = {k: item["origin"][k] for k in ("chosen", "unknown", "unmeasured")}
                version.origin = {**version.origin, **genes}
                version.save(update_fields=["origin"])
        done = DatasetCopy.objects.filter(pk=row.pk, claimed=row.claimed, state="waiting")
        if not done.update(
            state="ready",
            stage="",
            claimed=None,
            problem="",
            finished=timezone.now(),
            result={
                "files": [
                    {"file": str(version.file_id), "name": item["name"], "new": new}
                    for item, version, new in found
                ],
                "without": len(record.get("without", [])),
                "unknown": record.get("unknown", []),
            },
        ):
            raise Gone
    storing.clear()


def unused(row, storing):
    """Remove contents that were stored for a copy and didn't become a file."""
    for about in storing:
        if not LibraryVersion.objects.filter(pk=about["pk"]).exists():
            storage.schedule_removal(LibraryVersion(**{**about, "pk": uuid.UUID(about["pk"])}))
    mine(row).update(result=None)


async def publish(row, record, made):
    """Store the tables and add them in one step. Nothing else waits while the contents travel."""

    def look():
        for item in made:
            with item["path"].open("rb") as stream:
                item["columns"] = column_names(item["name"], stream)

    await asyncio.to_thread(look)
    storing = []
    try:
        for item, version in await sync_to_async(allocated)(row, made):
            storing.append(dict(pk=str(version.pk), store=version.store, suffix=version.suffix))
            await stored(item, version)
        await sync_to_async(entered)(row, record, made, storing)
    finally:
        await asyncio.shield(sync_to_async(unused)(row, storing))


async def run(row):
    async def guard():
        return await sync_to_async(still_allowed)(row)

    async def no_inference(stage):
        raise AccessChanged

    async def fail(text):
        await sync_to_async(failed)(row, text)

    try:
        kind = kind_of(row.accession)
        progress = Progress(row)
        with run_access({kind.name: kind.service}, frozenset(), guard, no_inference):
            async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
                record, made = await held(make(row, client, progress), progress)
        await held(publish(row, record, made), progress)
    except Gone:
        pass
    except asyncio.CancelledError:
        # The worker stops. The next one goes on from here.
        await asyncio.shield(sync_to_async(released)(row))
        raise
    except (AccessChanged, PermissionDenied, Http404):
        await fail(STATED["access"])
    except Refused as exc:
        await fail(str(exc))
    except (Unusable, NotReadable) as exc:
        # A new try fetches the files again, in case something went wrong on the way.
        await asyncio.to_thread(shutil.rmtree, workplace() / str(row.pk), True)
        await fail(reason(str(exc), row.accession))
    except httpx.HTTPStatusError as exc:
        gone = exc.response.status_code < 500 and exc.response.status_code != 429
        await fail(reason("record", row.accession)) if gone else await sync_to_async(later)(row)
    except (httpx.HTTPError, TimeoutError):
        await sync_to_async(later)(row)
    except IntegrityError:
        await fail(CHANGED)
    except (*storage.ERRORS, zlib.error) as exc:
        if getattr(exc, "errno", None) == errno.ENOSPC:
            # The unfinished files would keep the disk full.
            await asyncio.to_thread(shutil.rmtree, workplace() / str(row.pk), True)
            return await fail(STATED["disk"])
        log.warning("A public study could not be stored (%s)", type(exc).__name__)
        await fail(STATED["storage"])
    except Exception:
        log.exception("A public study could not be saved")
        await fail(STATED["setup"])


def mine(row):
    return DatasetCopy.objects.filter(pk=row.pk, claimed=row.claimed, state="waiting")


def failed(row, text):
    mine(row).update(
        state="failed", stage="", claimed=None, problem=text[:400], finished=timezone.now()
    )


def later(row):
    """Leave the copy waiting until its lease ends. What has arrived stays."""
    if row.tries >= TRIES:
        failed(row, reason("away", row.accession))
    else:
        mine(row).update(stage="away")


def released(row):
    mine(row).update(claimed=None, tries=F("tries") - 1)


def claim():
    close_old_connections()
    if not supported():
        return None
    free = Q(claimed=None) | Q(claimed__lt=timezone.now() - LEASE)
    row = (
        DatasetCopy.objects.filter(free, state="waiting")
        .select_related("project")
        .order_by("created")
        .first()
    )
    if not row:
        return None
    now = timezone.now()
    taken = DatasetCopy.objects.filter(pk=row.pk, claimed=row.claimed, state="waiting").update(
        claimed=now, tries=F("tries") + 1
    )
    if not taken:
        return None
    row.claimed, row.tries = now, row.tries + 1
    if row.result:
        unused(row, row.result["storing"])
    if row.tries > TRIES:
        # Each try ended without a word, so the program itself was stopped.
        failed(row, STATED["killed"])
        return None
    return row


_cleaned = 0.0


async def poll():
    """Save one waiting study. The worker calls this again and again."""
    global _cleaned
    if row := await sync_to_async(claim)():
        await run(row)
        _cleaned = 0.0
    if monotonic() - _cleaned > 600 or not _cleaned:
        _cleaned = monotonic()
        await sync_to_async(clean_up)()


# For the interface


def offered(user, lab):
    """What the interface needs to offer public studies, or None where no collection is available."""
    if not (kinds := collections(user, lab)):
        return None
    return {
        "save": supported() and bool(settings.DATASET_MAX_COPY),
        "collections": kinds,
        "mostGenes": cbioportal.MAX_GENES,
    }


def state(row):
    return {
        "id": row.pk,
        "accession": row.accession,
        "title": row.title,
        "project": files.space_of(row),
        "folder": row.folder,
        "state": row.state,
        "stage": row.stage if row.claimed or row.stage == "away" else "",
        "done": row.done,
        "size": row.size,
        "problem": row.problem,
        "result": row.result if row.state == "ready" else None,
        "genes": row.genes,
    }


def saved(request, lab):
    """The public studies that are in the files of this workspace."""
    found = {}
    versions = LibraryVersion.objects.filter(
        origin__kind=KIND, file__in=files.accessible(request, lab)
    ).select_related("file")
    for version in versions.order_by("file__name", "-number"):
        origin, file = version.origin, version.file
        place = found.setdefault(
            (origin["accession"], files.space_of(file), file.folder),
            {
                "accession": origin["accession"],
                "title": origin["title"],
                "project": files.space_of(file),
                "folder": file.folder,
                "count": 0,
                "files": {},
                # The genes of a tumor study that are in its tables, and those that don't exist.
                **({"genes": origin["chosen"]} if "chosen" in origin else {}),
                **({"unknown": origin["unknown"]} if origin.get("unknown") else {}),
            },
        )
        if str(file.pk) not in place["files"]:
            place["files"][str(file.pk)] = {"file": file.pk, "name": file.name}
            place["count"] += origin["count"] if origin["table"] == "samples" else 0
    return [{**place, "files": list(place["files"].values())} for place in found.values()]


def own(request, lab):
    """The copies that this person started in this workspace."""
    recent = Q(finished=None) | Q(finished__gt=timezone.now() - SHOWN)
    return DatasetCopy.objects.filter(
        recent, files.visible(request, lab), uploader=request.user.pk
    ).order_by("created")


def answer(request, lab, **more):
    return JsonResponse(
        {
            "copies": [state(row) for row in own(request, lab)],
            "saved": saved(request, lab),
            **more,
        },
        headers=files.PRIVATE,
    )


def together(old, new):
    """Gene names without repeats, whatever their case. The old ones keep their place."""
    return list({g.strip().casefold(): g.strip() for g in [*old, *new]}.values())


def titled(accession):
    """The title of a dataset from the list of its collection, if that is here."""
    kind = kind_of(accession).name
    listed = study_lists.stored(kind)
    if not (entry := listed and listed[1].get(accession)):
        return ""
    return cellxgene.named(entry) if kind == CELLS else entry["title"]


TOO_MANY_GENES = f"A study can be saved with up to {cbioportal.MAX_GENES} genes."


def saved_genes(place, folder, accession):
    """The genes of a tumor study that is already in this folder."""
    file = LibraryFile.objects.filter(
        **place, folder=folder, name=accession + "_samples.csv", deleted=None
    ).first()
    origin = (file.versions.first().origin or {}) if file else {}
    return origin.get("chosen", []) if origin.get("accession") == accession else []


@require_http_methods(["GET", "POST"])
@transaction.atomic
def copies(request):
    """List the studies that are being saved and those that are in Files, or start a copy."""
    lab = files.authorize(request, write=request.method == "POST")
    if request.method == "GET":
        return answer(request, lab)
    if not (offer := offered(request.user, lab)):
        return error("Public datasets aren’t available in this workspace.", 403)
    if not offer["save"]:
        return error("Public datasets can’t be saved on this server.", 403)
    data = body(request)
    if not (accession := study_kinds.tidy(data.get("accession"))):
        return error("Use the number of a study, such as GSE18732.")
    kind = kind_of(accession).name
    if kind not in offer["collections"]:
        return error(f"{kind} isn’t available in this workspace.", 403)
    genes = data.get("genes") or []
    if (
        not isinstance(genes, list)
        or not all(isinstance(g, str) and cbioportal.SYMBOL.fullmatch(g.strip()) for g in genes)
        or (genes and kind != CBIO)
    ):
        return error("Use gene symbols such as TP53.")
    place = files.locate(request, lab, data.get("project"))
    if place is None:
        return error("Choose lab files or a shared project.")
    known = PublicDataset.objects.filter(pk=accession).exclude(content=None).first()
    if not (folder := data.get("folder")):
        about = known.content if known else {"accession": accession, "title": titled(accession)}
        folder = f"{FOLDER}/{study_kinds.folder(about)}"
    if not files.valid_folder(folder):
        return error(files.FOLDER_NAME)
    if kind == CBIO:
        # Saving a study again adds to its genes.
        genes = together(saved_genes(place, folder, accession), genes)
        if len(genes) > cbioportal.MAX_GENES:
            return error(TOO_MANY_GENES)
    waiting = DatasetCopy.objects.filter(state="waiting", uploader=request.user.pk)
    row = waiting.filter(accession=accession, folder=folder, **place).first()
    if row and set(genes) - set(row.genes):
        # It starts again with all of them.
        DatasetCopy.objects.filter(pk=row.pk).update(
            genes=together(row.genes, genes), claimed=None, tries=0
        )
    if not row:
        if waiting.count() >= MAX_WAITING:
            return error(f"{MAX_WAITING} studies are waiting already. Let one finish first.", 429)
        # A new try takes the place of a failed one and uses what has arrived.
        row = own(request, lab).filter(state="failed", accession=accession, folder=folder).first()
        if row and all(getattr(row, k) == v for k, v in place.items()):
            row.state, row.problem, row.tries, row.finished, row.stage = "waiting", "", 0, None, ""
            row.genes = genes
            row.save()
        else:
            size = sum(t["size"] for t in known.content["tables"]) if known else 0
            if crowded(place, folder, accession, size):
                return error(files.NO_SPACE, 413)
            row = DatasetCopy.objects.create(
                accession=accession,
                folder=folder,
                genes=genes,
                uploader=request.user.pk,
                title=known.content["title"][:500] if known else "",
                size=size,
                **place,
            )
    return answer(request, lab, copy=str(row.pk))


@require_http_methods(["DELETE"])
@transaction.atomic
def cancel(request, pk):
    """Stop a copy, or put away the message about one that ended."""
    lab = files.authorize(request, write=True)
    row = get_object_or_404(own(request, lab), pk=pk)
    left = row.result["storing"] if row.state == "waiting" and row.result else []
    if left and (not row.claimed or row.claimed < timezone.now() - LEASE):
        # A worker that was killed left these. One that still works removes them itself.
        if mine(row).delete()[0]:
            unused(row, left)
    DatasetCopy.objects.filter(pk=pk).delete()
    return answer(request, lab)
