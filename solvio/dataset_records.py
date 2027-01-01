"""Records of public studies: read once, kept for everyone, and shown to those who may ask.

A record says who was measured and what was noted about them. It holds no values and nothing about
the people who looked at it. The collection receives the number of the study, and never a question.
"""

import asyncio
import logging
from datetime import timedelta
from time import monotonic

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import DatabaseError, close_old_connections, transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from . import cbioportal, cellxgene, geo_files, geo_records, study_lists
from .access import allowed, error, is_guest, limited, scope
from .geo_records import Unusable
from .models import PublicDataset
from .search_policy import search_access
from .sources import CBIO, CELLS
from .study_kinds import available, folder, kind_of, page, said

log = logging.getLogger(__name__)

FRESH = timedelta(days=30)
# A study that could not be read may be public soon, and a service may answer again in a moment.
AGAIN = timedelta(hours=1)
SOON = timedelta(seconds=15)
LEASE = timedelta(minutes=5)
SECONDS = 60
PRIVATE = {"Cache-Control": "private, no-store"}
# How many new studies one person may look up in a minute, and how many may wait for the worker.
LOOKUPS = 30
WAITING = 200
# Rows of the samples table that the interface gets at once.
SHOWN = 200


def collections(user, lab):
    """The collections that this person may ask in this workspace."""
    if not user.is_authenticated or not allowed(user) or is_guest(user):
        return []
    return available(search_access(lab).services)


def permitted(user, lab, accession):
    kind = kind_of(accession)
    return bool(kind) and kind.name in collections(user, lab)


async def read_study(client, accession):
    """The record of a study from its collection."""
    kind = kind_of(accession).name
    if kind == CELLS:
        # The list says where the file is. The first one takes the service half a minute.
        about = await study_lists.entry(CELLS, client, accession)
        async with asyncio.timeout(SECONDS):
            return await cellxgene.read_study(client, about)
    async with asyncio.timeout(SECONDS):
        if kind == CBIO:
            return await cbioportal.read_study(client, accession)
        return await geo_files.read_study(client, accession)


def current(row):
    """Whether a row holds a usable answer that needs no new reading."""
    if not row or not row.fetched:
        return False
    lasts = {"": FRESH, "away": SOON}.get(row.problem, AGAIN)
    return row.fetched > timezone.now() - lasts


def touch(row):
    now = timezone.now()
    if row.used < now - timedelta(hours=12):
        PublicDataset.objects.filter(pk=row.pk).update(used=now)


def keep(accession, record=None, problem=""):
    """Store what was read. A failed reading doesn't replace an earlier record."""
    now = timezone.now()
    found = dict(asked=None, claimed=None, fetched=now, used=now, problem=problem)
    if record is not None:
        found["content"] = geo_records.pack(record)
    try:
        with transaction.atomic():
            PublicDataset.objects.update_or_create(pk=accession, defaults=found)
    except (DatabaseError, ValueError) as exc:
        log.warning("A public study was read but not stored (%s)", type(exc).__name__)
        # Whoever waits for it hears that it failed.
        waiting = PublicDataset.objects.filter(pk=accession)
        waiting.update(asked=None, claimed=None, fetched=now, problem="record")


def stored(accession):
    row = PublicDataset.objects.filter(pk=accession).first()
    if not current(row):
        return None
    touch(row)
    if row.problem:
        raise Unusable(row.problem)
    return geo_records.unpack(row.content)


async def obtain(client, accession):
    """The record of a study, from the last days or from its collection."""
    if record := await sync_to_async(stored)(accession):
        return record
    try:
        record = await read_study(client, accession)
    except Unusable as exc:
        await sync_to_async(keep)(accession, problem=str(exc))
        raise
    except geo_files.AWAY as exc:
        log.info("A public study was unavailable (%s)", type(exc).__name__)
        raise Unusable("away") from None
    await sync_to_async(keep)(accession, record)
    return record


# Studies that a person looks up by their number. The worker reads them.


def claim():
    close_old_connections()
    now = timezone.now()
    due = PublicDataset.objects.filter(
        Q(claimed=None) | Q(claimed__lt=now - LEASE), asked__isnull=False
    )
    row = due.order_by("asked").defer("content").first()
    taken = row and PublicDataset.objects.filter(pk=row.pk, claimed=row.claimed).update(claimed=now)
    return row.pk if taken else None


async def poll():
    """Read one study that someone waits for."""
    if not (accession := await sync_to_async(claim)()):
        return
    problem, record = "away", None
    try:
        async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
            record = await read_study(client, accession)
            problem = ""
    except Unusable as exc:
        problem = str(exc)
    except asyncio.CancelledError:
        await asyncio.shield(sync_to_async(released)(accession))
        raise
    except Exception as exc:
        log.warning("A public study could not be read (%s)", type(exc).__name__)
    await sync_to_async(keep)(accession, record, problem)


def released(accession):
    PublicDataset.objects.filter(pk=accession).update(claimed=None)


_cleaned = 0.0


def purge():
    """Remove records that nobody used for 30 days. Looks at most once an hour."""
    global _cleaned
    if _cleaned and monotonic() - _cleaned < 3600:
        return
    _cleaned = monotonic()
    try:
        PublicDataset.objects.filter(used__lt=timezone.now() - FRESH).delete()
    except DatabaseError as exc:
        log.warning("Public study records were not cleaned (%s)", type(exc).__name__)


# What the interface shows


def described(record, most=SHOWN):
    """A record for the interface, with the first rows of its samples table."""
    tables = record["tables"]
    lines = list(geo_records.rows(record, record["samples"][:most]))
    shown = {
        k: record[k]
        for k in ("accession", "title", "summary", "design", "kinds", "released", "updated")
    }
    return {
        **shown,
        "pubmed": record["pubmed"],
        "url": page(record["accession"]),
        "collection": kind_of(record["accession"]).name,
        "unit": kind_of(record["accession"]).unit,
        "folder": folder(record),
        "organisms": record.get("organisms")
        or sorted({s["organism"] for s in record["samples"] if s.get("organism")})[:5],
        "platforms": [p for p in geo_records.groups(record) if p][:20],
        "count": len(record["samples"]),
        "facts": geo_records.outline(record, labels=8, facts=400),
        "columns": lines[0],
        "rows": lines[1:],
        "problem": said(record["accession"], record["problem"]),
        **{
            k: record[k]
            for k in ("paper", "year", "doi", "group", "cells", "donors")
            if record.get(k)
        },
        # A dataset can consist of cells that are all in another one, too.
        **({"copy": True} if record.get("first") == [False] else {}),
        **({"cellTypes": record["cell_types"]} if record.get("cell_types") else {}),
        **({"often": record["often"][:40]} if "often" in record else {}),
        **({"measured": measured(tables[0]["use"])} if tables and "use" in tables[0] else {}),
        "tables": [
            {
                "source": t["source"],
                "platform": t["platform"],
                "samples": len(t["samples"]),
                "lacking": len(t["lacking"]),
                "size": t["size"],
                "name": t.get("name", ""),
            }
            for t in tables
        ],
        "without": len(record.get("without", [])),
        "size": sum(t["size"] for t in tables),
        "tooLarge": any(t["size"] > settings.DATASET_MAX_COPY for t in tables),
    }


def measured(use):
    """The measurements of a tumor study that can be saved for chosen genes, by their names there."""
    return {
        what: {"name": p["name"], "about": p["said"], "scaled": bool(p.get("scaled"))}
        for what, p in use.items()
    }


@require_GET
def show(request, accession):
    """The record of a study. If it isn't here yet, the worker reads it and the browser asks again."""
    if not (kind := kind_of(accession)):
        raise Http404
    with transaction.atomic():
        lab = scope(request)
        if not permitted(request.user, lab, accession):
            return error(f"{kind.name} isn’t available in this workspace.", 403)
        row = PublicDataset.objects.filter(pk=accession).first()
        if not current(row) and not (row and row.asked):
            waiting = PublicDataset.objects.filter(asked__isnull=False).count()
            if limited(request, "dataset-records", LOOKUPS) or waiting >= WAITING:
                return error("Too many studies are being looked up. Wait a minute.", 429)
            now = timezone.now()
            PublicDataset.objects.get_or_create(pk=accession, defaults=dict(asked=now, used=now))
            PublicDataset.objects.filter(pk=accession, asked=None).update(asked=now, used=now)
    if not row or row.content is None:
        if not current(row):
            return JsonResponse({"state": "reading"}, headers=PRIVATE)
        why = said(accession, row.problem)
        return JsonResponse({"state": "failed", "problem": why}, headers=PRIVATE)
    # An older record stays useful while the collection is asked again.
    touch(row)
    record = geo_records.unpack(row.content)
    study = described(record, None if request.GET.get("rows") == "all" else SHOWN)
    return JsonResponse({"state": "ready", "read": row.fetched, "study": study}, headers=PRIVATE)
