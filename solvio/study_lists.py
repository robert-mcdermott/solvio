"""The lists of all studies in cBioPortal and CELLxGENE, kept here and searched here.

Both services publish the list of everything they hold. Solvio fetches it when somebody first looks
for such a study and again after a week. A search then runs on this server, so the words of a
question are not sent to them. Later they receive only the number of a study that is opened.
"""

import asyncio
import logging
import re
from datetime import timedelta
from functools import lru_cache
from time import monotonic

import httpx
from asgiref.sync import sync_to_async
from django.db import DatabaseError, close_old_connections
from django.db.models import Q
from django.utils import timezone

from . import cbioportal, cellxgene
from .gene_symbols import is_public
from .geo_records import Unusable
from .models import StudyList
from .outbound import AccessChanged, run_access, services
from .sources import CBIO, CELLS, record
from .study_kinds import kind_of, page
from .tool_registry import validate_result

log = logging.getLogger(__name__)

FRESH = timedelta(days=7)
# A list that nobody used for this long isn't fetched again.
USED = timedelta(days=30)
AGAIN = timedelta(hours=1)
LEASE = timedelta(minutes=5)
SECONDS = 75
# Nobody waits for the background, so it has more patience with a slow service.
PATIENCE = 240
# After a list couldn't be fetched, nobody waits for that service again for this many seconds.
PAUSE = 60
LISTED = (CBIO, CELLS)
AWAY = (httpx.HTTPError, TimeoutError, OSError, Unusable)
_held = {}
_locks = {}
_away = {}


async def fetch(kind, client):
    if kind == CELLS:
        return [e for e in await cellxgene.read_list(client) if kind_of(e["key"])]
    rows = await cbioportal.patiently(client, "studies?projection=DETAILED&pageSize=100000")
    recorded = await cbioportal.recorded(client)
    return [
        {
            "key": r["studyId"],
            "title": cbioportal.plain(r.get("name"), 300),
            "text": cbioportal.plain(r.get("description"), 1500),
            "type": (r.get("cancerType") or {}).get("name") or "",
            "year": cbioportal.year(r),
            "paper": cbioportal.plain(r.get("citation"), 200),
            "samples": r.get("allSampleCount") or 0,
            "kinds": cbioportal.measured(r, []),
            **recorded.get(r["studyId"], {}),
        }
        for r in rows
        # A name of another form can't be opened, because it doesn't say whose study it is.
        if r.get("publicStudy") and kind_of(r["studyId"])
    ]


def stored(kind):
    """The list as it was fetched last, or None."""
    about = StudyList.objects.filter(pk=kind).values("fetched", "used").first()
    if not about or not about["fetched"]:
        return None
    now = timezone.now()
    if about["used"] < now - timedelta(hours=12):
        StudyList.objects.filter(pk=kind).update(used=now)
    if _held.get(kind, (None,))[0] != about["fetched"]:
        content = StudyList.objects.filter(pk=kind).values_list("content", flat=True).first()
        _held[kind] = (about["fetched"], {e["key"]: e for e in content or []})
    return _held[kind]


def store(kind, entries):
    now = timezone.now()
    try:
        StudyList.objects.update_or_create(
            pk=kind, defaults=dict(content=entries, fetched=now, used=now, claimed=None, tried=now)
        )
    except DatabaseError as exc:
        log.warning("The list of a collection was not stored (%s)", type(exc).__name__)
    _held[kind] = (now, {e["key"]: e for e in entries})
    _away.pop(kind, None)
    return _held[kind]


def wanted(kind):
    """Somebody asked for a list that didn't come in time. The worker fetches it next."""
    now = timezone.now()
    try:
        StudyList.objects.update_or_create(pk=kind, defaults=dict(used=now, tried=now - 2 * AGAIN))
    except DatabaseError as exc:
        log.warning("The list of a collection was not asked for (%s)", type(exc).__name__)


async def entries(kind, client):
    """The studies of a collection by their number, from the last week or fetched now."""
    if found := await sync_to_async(stored)(kind):
        return found[1]
    loop = asyncio.get_running_loop()
    if _locks.get(kind, (None,))[0] is not loop:
        _locks[kind] = (loop, asyncio.Lock())
    async with _locks[kind][1]:
        if found := await sync_to_async(stored)(kind):
            return found[1]
        until, problem = _away.get(kind, (0, None))
        if monotonic() < until:
            # Whoever waited for the lock doesn't wait for the same silence once more.
            raise problem("The service didn't answer a moment ago")
        try:
            async with asyncio.timeout(SECONDS):
                listed = await fetch(kind, client)
        except TimeoutError:
            _away[kind] = (monotonic() + PAUSE, TimeoutError)
            await sync_to_async(wanted)(kind)
            raise
        except httpx.HTTPError as exc:
            late = isinstance(exc, httpx.TimeoutException)
            _away[kind] = (monotonic() + PAUSE, TimeoutError if late else httpx.TransportError)
            await sync_to_async(wanted)(kind)
            raise
        if not listed:
            raise Unusable("record")
        return (await sync_to_async(store)(kind, listed))[1]


async def entry(kind, client, accession):
    found = (await entries(kind, client)).get(accession)
    if not found:
        raise Unusable("missing")
    return found


# Keeping a used list fresh


def claim():
    """A list that is missing or older than a week, and still in use."""
    close_old_connections()
    now = timezone.now()
    due = StudyList.objects.filter(
        Q(claimed=None) | Q(claimed__lt=now - LEASE),
        Q(fetched=None) | Q(fetched__lt=now - FRESH),
        used__gt=now - USED,
        tried__lt=now - AGAIN,
    )
    row = due.defer("content").first()
    taken = row and StudyList.objects.filter(pk=row.pk, claimed=row.claimed).update(
        claimed=now, tried=now
    )
    return row.pk if taken else None


async def poll():
    """Fetch one list. An old one stays in use until the new one is here."""
    kind = await sync_to_async(claim)()
    if not kind or services().get(kind) != kind:
        return

    async def fine():
        return True

    async def nothing(stage):
        raise AccessChanged

    try:
        with run_access({kind: kind}, frozenset(), fine, nothing):
            async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
                async with asyncio.timeout(PATIENCE):
                    listed = await fetch(kind, client)
        before = await sync_to_async(stored)(kind)
        # A list that lost most of its studies is a fault of the service and no news.
        if not listed or before and len(listed) < len(before[1]) / 2:
            log.warning("The new list of a collection is much shorter, so it was not used")
            return
        await sync_to_async(store)(kind, listed)
    except AWAY as exc:
        log.info("The list of a collection was not renewed (%s)", type(exc).__name__)


# Searching


# Words that mean the same in the names of studies. The first of each line stands for all.
SAME = """
cancer carcinoma tumor tumour adenocarcinoma neoplasm malignancy cancers carcinomas tumors tumours
kidney renal nephron
lung pulmonary respiratory airway airways bronchial bronchus trachea
liver hepatic hepatocellular
colorectal colon rectal rectum colonic bowel intestine intestinal ileum
stomach gastric
breast mammary
brain cerebral cerebrum cortex cortical neocortex
glioma glioblastoma gbm astrocytoma oligodendroglioma
skin cutaneous dermal epidermis dermis
prostate prostatic
ovary ovarian
uterus uterine endometrial endometrium
cervix cervical
pancreas pancreatic islet islets
bladder urothelial
thyroid
blood pbmc hematopoietic haematopoietic hematologic
leukemia leukaemia
lymphoma lymphomas
heart cardiac myocardial myocardium cardiomyopathy ventricle
muscle muscular
fat adipose adipocyte adipocytes
esophagus esophageal oesophagus oesophageal esophagogastric
eye retina retinal
bone skeletal
nerve neuronal neuron neurons
fibrosis fibrotic
diabetes diabetic
healthy normal control
smoking smoker smokers cigarette
aging ageing old
mouse murine mus
human homo
"""
MEANT = {w: line.split()[0] for line in SAME.strip().splitlines() for w in line.split()}
# Every tumor study has these, or no study says them.
USUAL = {
    *("data", "dataset", "datasets", "study", "studies", "public", "cohort", "patients", "patient"),
    *(
        "sequencing",
        "genomic",
        "genomics",
        "expression",
        "gene",
        "genes",
        "cell",
        "cells",
        "single",
    ),
    *(
        "single-cell",
        "scrna",
        "rna",
        "seq",
        "rna-seq",
        "survival",
        "overall",
        "mutation",
        "mutations",
    ),
    *("mutated", "mutant", "samples", "sample", "and", "or", "of", "in", "the", "with", "for", "a"),
}


@lru_cache(maxsize=60_000)
def stems(text):
    """The words of a text in one form."""
    found = []
    for word in re.findall(r"[a-z0-9]+", text.casefold()):
        plain = MEANT.get(word) or MEANT.get(word.removesuffix("s"))
        found.append(plain or (word.removesuffix("s") if len(word) > 3 else word))
    return tuple(found)


def places(entry, kind):
    """The texts of an entry, from the one that says most about it to the one that says least."""
    if kind == CELLS:
        about = " ".join([*entry["disease"], *entry["tissue"]])
        more = " ".join([*entry["cell_type"], *entry["assay"], *entry["organism"], entry["paper"]])
        return [f"{entry['title']} {about}", entry["group"], more, entry["text"]]
    # “TCGA” and “METABRIC” are part of a name.
    return [f"{entry['title']} {entry['type']}", entry["paper"], entry["key"], entry["text"]]


WEIGHTS = (6, 4, 2, 1)


def closeness(entry, kind, wanted):
    """How well an entry matches the terms. The first term names the subject and counts most."""
    texts = [set(stems(t)) for t in places(entry, kind)]
    line = f" {' '.join(stems(places(entry, kind)[0]))} "
    score = 0
    for n, words in enumerate(wanted):
        found = 0
        for word in words:
            found += next((w for w, t in zip(WEIGHTS, texts, strict=True) if word in t), 0)
        # “Pulmonary fibrosis” is more than a lung and some other fibrosis.
        found += 3 * len(words) * (len(words) > 1 and f" {' '.join(words)} " in line)
        score += found / len(words) * (1 if n else 2)
    return score


SURVIVAL = re.compile(r"\b(?:surviv\w*|death|mortality|prognos\w*|outcomes?)\b", re.I)
COURSE = re.compile(
    r"\b(?:recurr\w*|relaps\w*|progress\w*|disease[- ]free|event[- ]free|prognos\w*|outcomes?)\b",
    re.I,
)


def suited(entry, terms, wanted):
    """How well the recorded facts of a tumor study fit. This counts beside its subject."""
    follow, asked = entry.get("follow", ()), " ".join(terms)
    score = 0
    if SURVIVAL.search(asked) and "overall survival" in follow:
        score += 3
    elif COURSE.search(asked) and "recurrence or progression" in follow:
        score += 3
    names = set(stems(" ".join(entry.get("facts", ()))))
    # The first term names the cancer. The others may name a fact, such as smoking or grade.
    return score + sum(2 for words in wanted[1:] if words and names.issuperset(words))


def size_of(entry, kind):
    return entry["donors"] if kind == CELLS else entry["samples"]


def telling(kind, terms):
    """The words of each term that tell entries apart."""
    # Every study of tumors is about cancer, so the word says nothing there.
    usual = USUAL | {"cancer"} if kind == CBIO else USUAL
    return [[w for w in stems(t) if w not in usual] for t in terms]


def only_genes(kind, terms):
    """Whether no term names a subject, such as a kind of cancer, a tissue or a kind of cell."""
    return all(not w or is_public(t) for t, w in zip(terms, telling(kind, terms), strict=True))


def in_general(terms):
    """Whether the terms ask for tumors of any kind."""
    return any("cancer" in stems(t) for t in terms)


def ranked(listed, kind, terms):
    """The entries that fit the terms, the best first. Larger ones win between equals."""
    named = {t.strip().casefold() for t in terms}
    if exact := [e for e in listed.values() if e["key"].casefold() in named]:
        return exact
    wanted = telling(kind, terms)
    if kind == CBIO and only_genes(kind, terms):
        # No kind of cancer is named, only genes at most. Large studies answer such a question best.
        if not in_general(terms):
            return []

        def order(e):
            return e["samples"] > cbioportal.MAX_SAMPLES, -suited(e, terms, []), -e["samples"]

        return sorted(listed.values(), key=order)
    wanted = [w for w in wanted if w]
    if not wanted:
        return []
    human = "mouse" not in {w for words in wanted for w in words}
    found = []
    for e in listed.values():
        score = closeness(e, kind, wanted)
        # Without the subject, the other words fit by chance.
        if score < 4:
            continue
        if kind == CELLS:
            # Cells that were taken from another dataset, and other animals, come later.
            score -= 1.5 * (e["first"] == [False])
            score -= 3 * (human and "Homo sapiens" not in e["organism"])
        else:
            score += suited(e, terms, wanted)
        n = size_of(e, kind)
        found.append((score + min(n, 1000) ** 0.5 / 16, n, e))
    found.sort(key=lambda f: (-round(f[0], 2), -f[1], f[2]["key"]))
    return [e for _, _, e in found]


def spread(found, most):
    """The first entries, with at most three from one paper, so that one atlas doesn't fill the list."""
    kept, later, count = [], [], {}
    for e in found:
        group = e.get("group_id") or e["key"]
        count[group] = count.get(group, 0) + 1
        (kept if count[group] <= 3 else later).append(e)
        if len(kept) == most:
            break
    return [*kept, *later][:most]


def source(kind, e):
    """An entry in the form of every other search result."""
    if kind == CELLS:
        facts = [f"{e['donors']:,} donors, {e['cells']:,} cells." if e["donors"] else ""]
        facts += [
            f"Disease: {', '.join(e['disease'][:8])}.",
            f"Tissue: {', '.join(e['tissue'][:8])}.",
        ]
        facts += [f"Method: {', '.join(e['assay'][:4])}.", f"Part of: {e['group']}.", e["text"]]
        detail = " · ".join(filter(None, [e["paper"], ", ".join(e["organism"][:2])]))
    else:
        facts = [f"{e['samples']:,} samples.", *(f"{k}." for k in e["kinds"])]
        if follow := e.get("follow"):
            facts.append(f"Follow-up: {', '.join(follow)}.")
        facts.append(e["text"])
        detail = " · ".join(filter(None, [e["type"], e["paper"]]))
    return record(
        kind,
        e["key"],
        page(e["key"]),
        cellxgene.named(e) if kind == CELLS else e["title"] or e["key"],
        " ".join(filter(None, facts)),
        detail,
        doi=e.get("doi", ""),
        category="Single-cell dataset" if kind == CELLS else "Tumor study",
    )


async def search(kind, terms, trace, most):
    """Search a list on this server. Fills the trace of evidence.search and returns the records."""
    started = monotonic()
    trace.update(limit=most, sort="words in the title, then size", local=True)
    try:
        async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
            listed = await entries(kind, client)
        found = ranked(listed, kind, terms)
        kept = [{**source(kind, e), "service": trace["service"]} for e in spread(found, most)]
        validate_result(kind, trace["service"], len(found), kept, most=most)
        trace.update(count=len(found), kept=len(kept))
        return trace, kept
    except AccessChanged:
        raise
    except TimeoutError:
        trace.update(failure="timeout", error="Timed out")
    except httpx.HTTPError as exc:
        limited = isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429
        trace["failure"] = "rate_limited" if limited else "unavailable"
        trace["error"] = "Rate limited" if limited else "Service unavailable"
    except (Unusable, KeyError, TypeError, ValueError):
        trace.update(failure="invalid_response", error="Unexpected response")
    finally:
        trace["elapsedMs"] = round((monotonic() - started) * 1000)
    return trace, []
