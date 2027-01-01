"""Read and copy public GEO files from NCBI's file server. Nothing but a GEO number is sent.

Only this one server is asked, by its fixed address. It is meant for programs, unlike GEO's web
pages. An interrupted copy continues where it stopped, if the file hasn't changed since.
"""

import asyncio
import errno
import json
import os
import re
import zlib
from functools import wraps
from time import monotonic
from urllib.parse import quote, urlsplit

import httpx

from . import geo_records as geo
from .geo_records import Unusable
from .ncbi import NCBI
from .outbound import AccessChanged, before_request, services
from .sources import GEO

AGENT = "Solvio/0.2"
HOST = "ftp.ncbi.nlm.nih.gov"
MiB = 1024**2
# The head of a record with thousands of samples has some megabytes.
MAX_HEAD = 80 * MiB
MAX_PAGE = 4 * MiB
MAX_MATRICES = 40
AUTHOR_FILES = 6
TOGETHER = 3
TRIES = 5
WAIT = 2
AWAY = (httpx.HTTPError, TimeoutError, OSError)
_next_request = 0.0


async def pace():
    """Four requests per second at most, for everyone who uses this server."""
    global _next_request
    while (delay := _next_request - monotonic()) > 0:
        await asyncio.sleep(delay)
    _next_request = monotonic() + 0.25


async def send(client, url, *, method="GET", headers=None):
    """Ask for one file. The caller closes the response."""
    request = httpx.Request(
        method,
        url,
        headers={"User-Agent": AGENT, "Accept-Encoding": "identity", **(headers or {})},
        extensions={"timeout": httpx.Timeout(30, connect=10).as_dict()},
    )
    parts = urlsplit(str(request.url))
    if (parts.scheme, parts.netloc) != ("https", HOST) or services().get(GEO) != NCBI:
        raise AccessChanged
    await before_request(request)
    await pace()
    return await client.send(request, stream=True, auth=None, follow_redirects=False)


def busy(exc):
    """Whether the server may give this file a little later."""
    return exc.response.status_code >= 500 or exc.response.status_code == 429


def patient(read):
    """Read a small file again after a lost connection. Copies of large ones continue instead."""

    @wraps(read)
    async def reading(*args, **kwargs):
        for tries in range(1, 4):
            try:
                return await read(*args, **kwargs)
            except AWAY as exc:
                known = isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500
                if known or tries == 3:
                    raise
            await asyncio.sleep(WAIT**tries / 2)

    return reading


@patient
async def folder(client, url):
    """The files in a folder, or None if it doesn't exist."""
    response = await send(client, url)
    try:
        if response.status_code == 404:
            return None
        response.raise_for_status()
        raw = bytearray()
        async for chunk in response.aiter_raw():
            raw += chunk
            if len(raw) > MAX_PAGE:
                raise Unusable("record")
        return geo.listed(raw.decode("utf-8", "replace"))
    finally:
        await response.aclose()


@patient
async def size_of(client, url):
    """The exact size of a file, or None if it doesn't exist."""
    response = await send(client, url, method="HEAD")
    await response.aclose()
    if response.status_code == 404:
        return None
    response.raise_for_status()
    size = response.headers.get("content-length", "")
    return int(size) if size.isdigit() else None


@patient
async def head(client, url, *, until=None, enough=None):
    """The first part of a file as text, up to a mark or a number of lines."""
    response = await send(client, url)
    try:
        response.raise_for_status()
        reader = None
        first, raw = True, bytearray()
        async for chunk in response.aiter_raw():
            if first:
                first = False
                reader = zlib.decompressobj(31) if chunk[:2] == b"\x1f\x8b" else None
            before = max(0, len(raw) - 64)
            while chunk:
                raw += reader.decompress(chunk, 4 * MiB) if reader else chunk
                chunk = reader.unconsumed_tail if reader else b""
                if len(raw) > MAX_HEAD:
                    raise Unusable("record")
            if until and raw.find(until, before) >= 0:
                break
            if enough and raw.count(b"\n") >= enough:
                break
        return raw.decode("utf-8", "replace")
    except zlib.error:
        raise Unusable("record") from None
    finally:
        await response.aclose()


async def together(tasks):
    """Results in order, with a few requests at a time."""
    room = asyncio.Semaphore(TOGETHER)

    async def one(task):
        async with room:
            return await task

    running = [asyncio.create_task(one(t)) for t in tasks]
    try:
        return await asyncio.gather(*running)
    finally:
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)


# One study


async def read_study(client, accession):
    """The record of a study with the tables that can be saved, or the reason why none can."""
    if not geo.STUDY.fullmatch(accession):
        raise Unusable("missing")
    base = geo.matrix_folder(accession)
    files = await folder(client, base)
    matrices = geo.matrix_files(accession, files or [])
    if not matrices:
        raise Unusable("missing" if files is None else "record")
    if len(matrices) > MAX_MATRICES:
        raise Unusable("record")
    texts = await together([head(client, base + m["name"], until=geo.TABLE) for m in matrices])
    parts = [geo.read_matrix(text) for text in texts]
    record = geo.combine(accession, parts)
    for matrix, part in zip(matrices, parts, strict=True):
        matrix["samples"] = [s["sample"] for s in part["samples"]]
    record["tables"], record["problem"] = [], ""
    try:
        record["tables"] = await tables(client, record, matrices)
    except Unusable as exc:
        record["problem"] = str(exc)
    return record


async def tables(client, record, matrices):
    """Where the values are: with the record, counted by NCBI, or in one file of the authors."""
    if not geo.is_expression(record):
        raise Unusable("kind")
    known = {s["sample"]: s for s in record["samples"]}
    found, left = [], dict(known)
    for matrix in matrices:
        samples = [known[n] for n in matrix["samples"]]
        if geo.measures_dna(samples):
            for s in samples:
                left.pop(s["sample"], None)
            continue
        if any(s.get("rows") for s in samples):
            found.append(
                {
                    "source": "matrix",
                    "url": geo.matrix_folder(record["accession"]) + quote(matrix["name"]),
                    "platform": samples[0].get("platform", ""),
                    "samples": matrix["samples"],
                    "rows": max(s.get("rows", 0) for s in samples),
                    "lacking": [s["sample"] for s in samples if not s.get("rows")],
                    "size": matrix["size"],
                }
            )
            for s in samples:
                left.pop(s["sample"], None)
    if not found and not left:
        raise Unusable("kind")
    if left:
        rest = list(left.values())
        try:
            found.append(await sequenced(client, record, rest))
        except Unusable:
            if not found:
                raise
            record["without"] = [s["sample"] for s in rest]
    return found


async def sequenced(client, record, samples):
    """The values of samples that have none in the record, as is usual after sequencing."""
    accession = record["accession"]
    names = [s["sample"] for s in samples]
    platforms = list(dict.fromkeys(s.get("platform", "") for s in samples))
    shared = {"platform": platforms[0] if len(platforms) == 1 else "", "samples": names}
    authors = await folder(client, geo.author_folder(accession)) or []
    if geo.single_cells(record, authors):
        raise Unusable("cells")
    if any(s.get("organism") == "Homo sapiens" and s.get("strategy") for s in samples):
        url = geo.counts_file(accession)
        if size := await size_of(client, url):
            top = (await head(client, url, enough=1)).split("\n", 1)[0].split("\t")
            has = set(top[1:])
            if has & set(names) and has <= set(names):
                lacking = [n for n in names if n not in has]
                return {**shared, "source": "counts", "url": url, "size": size, "lacking": lacking}
    candidates = geo.author_tables(authors)
    for file in candidates[:AUTHOR_FILES]:
        url = geo.author_folder(accession) + quote(file["name"])
        try:
            plan = geo.layout(await head(client, url, enough=3), samples)
        except httpx.HTTPStatusError as exc:
            if busy(exc):
                # The table may be fine. Without it, the study would look useless for a month.
                raise
            continue
        except Unusable:
            continue
        if plan:
            found = {"source": "authors", "url": url, "size": file["size"], "lacking": []}
            return {**shared, **found, "name": file["name"], "layout": plan}
    raise Unusable("layout" if candidates else "raw")


def gene_lists(record, table):
    """Files that can name the genes of a table, in the order to try them."""
    human = {s.get("organism") for s in record["samples"]} == {"Homo sapiens"}
    lists = [geo.HUMAN_GENES] if human else []
    chips = list(geo.gene_lists(table["platform"])) if table["source"] == "matrix" else []
    return chips, lists


# Copying


def noted(path):
    """What is known about the file that was being copied to this place."""
    try:
        return json.loads(path.with_suffix(".json").read_text())
    except (OSError, ValueError):
        return {}


async def copy(client, url, path, *, most, progress=None, until=None, send=send):
    """Copy a file, or its beginning up to a mark. Continues an earlier copy of the same file."""
    tries = 0
    while True:
        before = path.stat().st_size if path.exists() else 0
        try:
            return await copy_once(
                client, url, path, most=most, progress=progress, until=until, send=send
            )
        except AWAY as exc:
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500:
                raise
            if getattr(exc, "errno", None) == errno.ENOSPC:
                raise
            after = path.stat().st_size if path.exists() else 0
            # A long file may lose its connection many times, as long as it gets further.
            tries = 1 if after > before + 4 * MiB else tries + 1
            if tries >= TRIES:
                raise
            await asyncio.sleep(WAIT**tries)


async def copy_once(client, url, path, *, most, progress, until, send):
    was = noted(path)
    start = path.stat().st_size if path.exists() and was.get("url") == url else 0
    if start and was.get("done") == start:
        return was
    # A mark can only be found by reading from the beginning.
    start = 0 if until else start
    mark = was.get("etag") or was.get("changed")
    headers = {"Range": f"bytes={start}-", "If-Range": mark} if start and mark else {}
    start = start if headers else 0
    response = await send(client, url, headers=headers)
    try:
        if response.status_code == 416 and start == was.get("size"):
            was["done"] = start
            path.with_suffix(".json").write_text(json.dumps(was))
            return was
        response.raise_for_status()
        if response.status_code != 206:
            start = 0
        elif not (response.headers.get("content-range") or "").startswith(f"bytes {start}-"):
            raise httpx.RemoteProtocolError("Unexpected range")
        length = response.headers.get("content-length", "")
        size = start + int(length) if length.isdigit() else None
        if size and size > most and not until:
            raise Unusable("large")
        about = {
            "url": url,
            "size": size,
            "etag": response.headers.get("etag"),
            "changed": response.headers.get("last-modified"),
        }
        path.with_suffix(".json").write_text(json.dumps(about))
        got = start
        reader, tail = (zlib.decompressobj(31) if until else None), b""
        with open(path, "ab" if start else "wb") as out:
            os.chmod(path, 0o600)
            async for chunk in response.aiter_raw():
                out.write(chunk)
                got += len(chunk)
                if got > most:
                    raise Unusable("large")
                if progress:
                    await progress(got, size)
                if reader:
                    text = tail + await asyncio.to_thread(reader.decompress, chunk)
                    if until in text:
                        size = got
                        break
                    tail = text[-len(until) :]
        if size is not None and got != size:
            raise httpx.RemoteProtocolError("The connection ended early")
        about["done"] = got
        path.with_suffix(".json").write_text(json.dumps(about))
        return about
    finally:
        await response.aclose()


async def copy_genes(client, record, table, place, *, last=False):
    """The lists that name the genes of a table. Without them the table keeps its codes.

    While the server is busy, the copy is tried again, unless this is the last try.
    """
    chips, lists = gene_lists(record, table)
    found = {}
    if chips:
        for url, until in zip(chips, (None, b"!platform_table_end"), strict=True):
            path = place / re.sub(r"\W+", "_", url.rsplit("/", 1)[1])
            try:
                await copy(client, url, path, most=400 * MiB, until=until)
            except httpx.HTTPStatusError as exc:
                if busy(exc) and not last:
                    raise
                continue
            except (Unusable, zlib.error):
                continue
            found["genes"], found["list"] = str(path), url
            break
    # NCBI's own list has symbols already. Others may need NCBI's names for their numbers.
    if lists and not found.get("list", "").endswith(".annot.gz"):
        path = place / "human_genes"
        await copy(client, lists[0], path, most=100 * MiB)
        found["human"] = str(path)
    return found
