"""PDFs of papers in the library: read each version once and keep its text beside the file.

A PDF is opened in a process of its own, because a damaged file could stop or slow the program
that reads it. Two short-lived processes do the work: Node with the library that also shows the
pages in the browser, and Python for turning placed words into numbered passages. Both have limits
on time and memory, no network and none of Solvio's settings. The text goes nowhere else until
someone asks a question about the paper. It is deleted together with the file.
"""

import asyncio
import json
import logging
import os
import re
import shutil
import sys
from datetime import timedelta
from pathlib import Path
from time import monotonic

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import close_old_connections
from django.db.models import F, Max, Q
from django.utils import timezone

from . import library_storage as storage
from .article_text import squeeze
from .code_runs import supported
from .evidence import publication
from .models import LibraryPaper, LibraryVersion
from .outbound import AccessChanged, run_access
from .pdf_text import VERSION, NotReadable
from .publications import doi as valid_doi
from .search_http import PublicSearch
from .search_policy import search_access
from .sources import PUBMED

log = logging.getLogger(__name__)

SUFFIX = ".pdf"
MiB = 1024**2
MAX_FILE = 100 * MiB
MAX_PAGES = 400
# Each of the two processes. A usual paper takes one to three seconds.
SECONDS = 60
MAX_MEMORY = 1536 * MiB
MAX_OUTPUT = 150 * MiB
# How long one reading may take in all before another worker tries again.
LEASE = timedelta(minutes=4)
TRIES = 3
# Notices such as a retraction can appear later, so ask again before a question uses old ones.
NOTICES = timedelta(days=30)
# After PubMed didn't answer, questions don't wait for it again before this time is over.
PAUSE = timedelta(minutes=15)

PROBLEMS = {
    "scan": "Solvio found no text in this PDF. It may be a scan, with only pictures of its pages. Add "
    "a copy with text, for example from the journal, or run text recognition (OCR) on it first.",
    "locked": "This PDF is protected with a password. Save a copy without one and add it again.",
    "damaged": "Solvio can’t open this PDF. The file may be damaged. Download it again and add it "
    "as a new version.",
    "long": f"This PDF is too long to read whole. Solvio reads up to {MAX_PAGES} pages. Save the "
    "pages that you need as a smaller PDF.",
    "large": f"This PDF is larger than {MAX_FILE // MiB} MiB. Save a smaller copy and add it.",
    "slow": "Reading this PDF took too long. Save it again as a new PDF, for example by printing "
    "it to a file, and add that copy.",
    "heavy": "This PDF needs too much memory to read. Save it again as a new PDF, for example by "
    "printing it to a file, and add that copy.",
    "setup": "This server can’t read PDFs yet. Ask your administrator to install Node.js 22.12 "
    "or newer.",
    "storage": "The stored file is unavailable. Try again later.",
}
# These can pass, so they are tried again.
PASSING = ("slow", "heavy", "storage")

ROOT = Path(__file__).resolve().parent.parent
# Node follows links before it checks what it may read.
READER = Path(__file__).resolve().with_name("pdf_reader.mjs")


def is_pdf(name):
    return name.lower().endswith(SUFFIX)


# Reading one file


def library():
    """The folder of pdf.js: from the packages, or from a built interface without them."""
    built = sorted((settings.DIST / "assets").glob("pdf-*"), reverse=True)
    for folder in (ROOT / "frontend" / "node_modules" / "pdfjs-dist", *built):
        if (folder / "legacy" / "build" / "pdf.min.mjs").is_file():
            return folder.resolve()
    raise NotReadable("setup")


_node = {}


async def node():
    """The Node program and the name that this version gives to its permission setting."""
    program = settings.NODE or shutil.which("node")
    if not program:
        raise NotReadable("setup")
    if program not in _node:
        try:
            process = await asyncio.create_subprocess_exec(
                program,
                "--version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            said, _ = await asyncio.wait_for(process.communicate(), 10)
        except (OSError, TimeoutError):
            raise NotReadable("setup") from None
        found = re.match(rb"v(\d+)\.(\d+)", said)
        version = tuple(map(int, found.groups())) if found else (0, 0)
        if version < (22, 12):
            raise NotReadable("setup")
        _node[program] = "--permission" if version >= (22, 13) else "--experimental-permission"
    return program, _node[program]


def memory(pid):
    """How much memory a process uses now, in bytes. 0 if it has ended."""
    try:
        return int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return 0


async def used_memory(pid):
    if Path("/proc/self/statm").exists():
        return memory(pid)
    process = await asyncio.create_subprocess_exec(
        "ps",
        "-o",
        "rss=",
        "-p",
        str(pid),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    said, _ = await process.communicate()
    return int(said) * 1024 if said.strip().isdigit() else 0


async def limited(command, data, *, seconds=None, most=None):
    """Give data to a program and return what it writes, within limits on time and memory."""
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        cwd=ROOT,
        # No keys, addresses or other settings of Solvio.
        env={"PATH": os.defpath, "LANG": "C.UTF-8", "PYTHONUTF8": "1"},
        start_new_session=True,
    )
    failed = []

    async def feed():
        try:
            process.stdin.write(data)
            await process.stdin.drain()
            process.stdin.close()
        except (BrokenPipeError, ConnectionResetError):
            pass

    async def watch():
        while True:
            await asyncio.sleep(0.4)
            if await used_memory(process.pid) > (most or MAX_MEMORY):
                failed.append("heavy")
                process.kill()
                return

    helpers = [asyncio.create_task(feed()), asyncio.create_task(watch())]
    said = bytearray()
    try:
        async with asyncio.timeout(seconds or SECONDS):
            while part := await process.stdout.read(MiB):
                said += part
                if len(said) > MAX_OUTPUT:
                    raise NotReadable("long")
            await process.wait()
    except TimeoutError:
        raise NotReadable("slow") from None
    finally:
        for task in helpers:
            task.cancel()
        if process.returncode is None:
            process.kill()
        await asyncio.gather(process.wait(), *helpers, return_exceptions=True)
    if failed:
        raise NotReadable(failed[0])
    if process.returncode:
        # The program ran out of memory or was stopped for it, or the file made it fail.
        raise NotReadable("heavy" if process.returncode in (-6, 134, -9, 137) else "damaged")
    return bytes(said)


async def opener(reader=READER):
    """The command that opens a PDF. It may read its own code and nothing else."""
    pdfjs = await asyncio.to_thread(library)
    program, permission = await node()
    return [
        program,
        permission,
        f"--allow-fs-read={pdfjs}",
        f"--allow-fs-read={reader}",
        "--max-old-space-size=1024",
        "--disallow-code-generation-from-strings",
        str(reader),
        str(pdfjs),
        str(MAX_PAGES),
    ]


async def extract(data):
    """The paper in a PDF as numbered passages with their places on the pages."""
    if not data.lstrip()[:1024].startswith(b"%PDF") and b"%PDF-" not in data[:1024]:
        raise NotReadable("damaged")
    raw = await limited(await opener(), data)
    said = await limited([sys.executable, "-E", "-s", "-m", "solvio.pdf_text"], raw)
    try:
        content = json.loads(said)
    except ValueError:
        raise NotReadable("damaged") from None
    if content.get("error"):
        raise NotReadable(content["error"])
    return content


# Keeping the result


def added(version):
    """Queue a new version for reading. The caller holds the transaction that stores it."""
    if version.suffix == SUFFIX and supported():
        LibraryPaper.objects.get_or_create(version=version)


def enroll():
    """Queue PDFs that were added before Solvio could read them. Older versions wait for a question."""
    waiting = (
        LibraryVersion.objects.filter(suffix=SUFFIX, paper=None, file__deleted=None)
        .annotate(newest=Max("file__versions__number"))
        .filter(number=F("newest"))
        .values_list("pk", flat=True)[:500]
    )
    LibraryPaper.objects.bulk_create(
        [LibraryPaper(version_id=pk) for pk in waiting], ignore_conflicts=True
    )


def due():
    """Papers to read: new ones, and those that an earlier program read."""
    free = Q(claimed=None) | Q(claimed__lt=timezone.now() - LEASE)
    older = Q(state="ready", reader__lt=VERSION)
    # A file that was moved to the deleted ones waits until someone restores it.
    kept = Q(version__file__deleted=None)
    return LibraryPaper.objects.filter(free, kept, Q(state="waiting") | older)


def claim(pk=None):
    """Take one paper, so that no other worker reads it at the same time."""
    rows = due().filter(pk=pk) if pk else due().order_by("state", "version__created")
    row = rows.defer("content").select_related("version__file").first()
    if not row:
        return None
    now = timezone.now()
    taken = LibraryPaper.objects.filter(pk=row.pk, claimed=row.claimed).update(
        claimed=now, tries=F("tries") + 1
    )
    if not taken:
        return None
    row.claimed, row.tries = now, row.tries + 1
    return row


def finish(row, **fields):
    """Save a result, unless the file was deleted or another worker took over."""
    mine = LibraryPaper.objects.filter(pk=row.pk, claimed=row.claimed)
    return bool(mine.update(claimed=None, **fields))


def released(row):
    LibraryPaper.objects.filter(pk=row.pk, claimed=row.claimed).update(
        claimed=None, tries=F("tries") - 1
    )


def failed(row, problem):
    away = problem == "storage"
    if away or problem in PASSING and row.tries < TRIES:
        # Leave it waiting. It is due again when this claim ends. Storage that is away says nothing
        # about the file, so that doesn't count as a try.
        LibraryPaper.objects.filter(pk=row.pk, claimed=row.claimed).update(
            problem=problem, tries=0 if away else F("tries")
        )
        return
    if row.state == "ready":
        # The text of the earlier program stays usable.
        finish(row, reader=VERSION)
        return
    finish(row, state="failed", problem=problem, reader=VERSION)


async def read(row):
    """Read a claimed paper and keep what was found."""
    version = row.version
    try:
        if version.size > MAX_FILE:
            raise NotReadable("large")
        try:
            data = await asyncio.to_thread(storage.read, version)
        except storage.ERRORS:
            raise NotReadable("storage") from None
        content = await extract(data)
    except NotReadable as exc:
        await sync_to_async(failed)(row, str(exc))
        return
    except asyncio.CancelledError:
        # The worker stops. Another one can take the paper at once.
        await asyncio.shield(sync_to_async(released)(row))
        raise
    except Exception as exc:
        log.error("A PDF could not be read (%s)", type(exc).__name__)
        await sync_to_async(failed)(row, "damaged")
        return
    fields = dict(
        state="ready",
        problem="",
        reader=VERSION,
        tries=0,
        title=content["title"][:500],
        doi=content["doi"][:200],
        pages=content["pages"],
        content=content,
    )
    if content["doi"] != row.doi:
        fields.update(citation=None, checked=None)
    if await sync_to_async(finish)(row, **fields):
        row.doi, row.title = fields["doi"], fields["title"]
        await look_up(row)


# What PubMed says about it


def place_of(file):
    """The lab whose rules apply to a file, or None for a personal space."""
    return file.project.lab if file.project_id else file.lab


def pubmed_for(row):
    """The approved PubMed service of the file's workspace, if it may be asked without a review."""
    version = (
        LibraryVersion.objects.select_related("file__project__lab", "file__lab")
        .filter(pk=row.pk, file__deleted=None)
        .first()
    )
    if not version:
        return None
    services, review = search_access(place_of(version.file))
    return None if PUBMED in review else services.get(PUBMED)


async def look_up(row):
    """Ask PubMed for the citation and notices of a paper. Only its DOI is sent."""
    identifier = valid_doi({"doi": row.doi})
    if not identifier or not (service := await sync_to_async(pubmed_for)(row)):
        return

    async def guard():
        return await sync_to_async(pubmed_for)(row) == service

    async def no_inference(stage):
        raise AccessChanged

    try:
        with run_access({PUBMED: service}, frozenset(), guard, no_inference):
            async with asyncio.timeout(20), httpx.AsyncClient(timeout=12, trust_env=False) as c:
                found = await PublicSearch(c, PUBMED, service, identifier).article_by_doi()
    except (AccessChanged, ValueError, KeyError, TypeError, TimeoutError, httpx.HTTPError) as exc:
        # The file name and the DOI may be private, so they stay out of the log.
        log.info("Citation of a PDF unavailable (%s)", type(exc).__name__)
        row.checked = timezone.now() - NOTICES + PAUSE
        await sync_to_async(LibraryPaper.objects.filter(pk=row.pk, doi=row.doi).update)(
            checked=row.checked
        )
        return
    was, citation = row.doi, publication(found, flagged=True) if found else None
    if citation and not alike(citation["title"], row.title):
        # Some files name the DOI of another paper, such as the first reference.
        row.doi, citation = "", None
    row.citation, row.checked = citation, timezone.now()
    await sync_to_async(LibraryPaper.objects.filter(pk=row.pk, doi=was).update)(
        doi=row.doi, citation=citation, checked=row.checked
    )


def words_of(title):
    return re.findall(r"\w+", squeeze(title or "").casefold())


def alike(one, other):
    """Whether two titles name the same paper. A title that wasn't found doesn't count against it."""
    a, b = set(words_of(one)), set(words_of(other))
    if len(b) < 4 or len(a) < 3:
        return True
    return len(a & b) >= 0.6 * min(len(a), len(b))


def is_paper(row, title):
    """Whether a PDF with the DOI of a paper is that paper. It could also only cite it."""
    wanted, first = words_of(title), row.title
    if len(words_of(first)) >= 4:
        if len(wanted) >= 3:
            return alike(title, first)
    else:
        # The title wasn't found, so look for it at the beginning of the text.
        content = LibraryPaper.objects.values_list("content", flat=True).get(pk=row.pk) or {}
        first = " ".join(b.get("t", "") for b in content.get("blocks", ())[:30])
    return bool(wanted) and f" {' '.join(wanted)} " in f" {' '.join(words_of(first))} "


async def poll():
    """Read one waiting PDF. The worker calls this again and again."""
    if row := await sync_to_async(next_paper)():
        await read(row)


_enrolled = None


def next_paper():
    global _enrolled
    close_old_connections()
    if not supported():
        return None
    if _enrolled is None:
        # A server that couldn't read PDFs may have been set up since.
        LibraryPaper.objects.filter(state="failed", problem="setup").update(
            state="waiting", problem="", tries=0
        )
    if _enrolled is None or monotonic() - _enrolled > 60:
        _enrolled = monotonic()
        enroll()
    return claim()


async def ready(pk, *, seconds=150):
    """The paper of a version, read now if that hasn't happened yet."""
    end = monotonic() + seconds
    await sync_to_async(LibraryPaper.objects.get_or_create)(version_id=pk)
    while True:
        row = await sync_to_async(
            LibraryPaper.objects.select_related("version__file").filter(pk=pk).first
        )()
        if not row:
            raise NotReadable("storage")
        if row.state == "ready":
            break
        if row.state == "failed":
            raise NotReadable(row.problem)
        if mine := await sync_to_async(claim)(pk):
            await read(mine)
        elif monotonic() > end or row.problem:
            raise NotReadable(row.problem or "slow")
        else:
            await asyncio.sleep(0.7)
    if row.doi and (not row.checked or row.checked < timezone.now() - NOTICES):
        await look_up(row)
    return row


def read_versions(files):
    """What the list of files shows about the newest version of each PDF."""
    newest = [v[0].pk for f in files if (v := f.versions.all()) and v[0].suffix == SUFFIX]
    if not newest or not supported():
        return {}
    rows = LibraryPaper.objects.filter(pk__in=newest).defer("content")
    return {row.pk: described(row) for row in rows}


def described(row):
    """What the interface shows about a PDF."""
    shown = {"state": row.state, "pages": row.pages}
    if row.state == "ready":
        shown.update(title=row.title, doi=row.doi)
        if row.citation:
            shown["citation"] = {
                k: row.citation[k]
                for k in ("title", "authors", "detail", "url", "publicationAlerts")
                if row.citation.get(k)
            }
    elif row.problem:
        shown["problem"] = PROBLEMS.get(row.problem, PROBLEMS["damaged"])
    return shown
