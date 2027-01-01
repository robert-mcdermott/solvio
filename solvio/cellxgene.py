"""Read single-cell datasets from CELLxGENE Discover and list their donors.

The list of all datasets says which diseases, tissues and cell types each one has, but not which
donor has which disease. That is written in the table of cells inside the data file. Solvio reads
only this table, which takes a few megabytes of a file that can have many gigabytes.

The cells of one donor are alike, so a donor counts once in a comparison. The samples table of such
a study therefore has one row for each donor, or for each sample if a donor gave several.
"""

import asyncio
import json
import math
import re
from array import array
from collections import Counter
from time import monotonic
from urllib.parse import urlsplit

import httpx

from . import geo_files, hdf5
from .geo_records import BLANK, MAX_CELL, MAX_TEXT, Unusable
from .outbound import AccessChanged, before_request, services
from .sources import CELLS

LIST = "https://api.cellxgene.cziscience.com/curation/v1/"
FILES = "https://datasets.cellxgene.cziscience.com/"
HOSTS = {urlsplit(LIST).netloc, urlsplit(FILES).netloc}
MAX_LIST = 80 << 20
BLOCK = 1 << 18
# What reading the table of cells may take of one file.
MAX_READ = 160 << 20
SECONDS = 50
MAX_ROWS = 10_000
MAX_FACTS = 120
DONOR = "donor_id"
CELL_COUNT = "number of cells"
# Facts of the collection's own rules, in the order in which they are shown.
RULED = (
    *("disease", "sex", "development_stage", "self_reported_ethnicity", "tissue", "tissue_type"),
    *("organism", "assay", "suspension_type"),
)
# These tell the samples of a donor apart. The others are written together if they differ.
APART = ("disease", "tissue", "development_stage")
SAMPLE = re.compile(
    r"(bio)?(sample|specimen|biopsy)[ _.-]?(id|name|uuid|label)?|orig[ _.]?ident", re.I
)
NOT_FACTS = re.compile(
    r"_index|index|observation_joinid|.*ontology_term_id|is_primary_data|cell_type|.*(uuid|guid|barcode).*",
    re.I,
)
_next_request = 0.0


async def send(client, url, *, method="GET", headers=None, seconds=30):
    """Ask for the list or a file. The caller closes the response."""
    global _next_request
    request = httpx.Request(
        method,
        url,
        headers={"User-Agent": geo_files.AGENT, "Accept-Encoding": "identity", **(headers or {})},
        extensions={"timeout": httpx.Timeout(seconds, connect=10).as_dict()},
    )
    parts = urlsplit(str(request.url))
    if parts.scheme != "https" or parts.netloc not in HOSTS or services().get(CELLS) != CELLS:
        raise AccessChanged
    await before_request(request)
    while (delay := _next_request - monotonic()) > 0:
        await asyncio.sleep(delay)
    _next_request = monotonic() + 0.05
    return await client.send(request, stream=True, auth=None, follow_redirects=False)


async def answer(client, path):
    """A part of the list. The service can take over a minute. The caller limits the time."""
    response = await send(client, LIST + path, headers={"Accept-Encoding": "gzip"}, seconds=180)
    try:
        response.raise_for_status()
        raw = bytearray()
        async for chunk in response.aiter_bytes():
            raw += chunk
            if len(raw) > MAX_LIST:
                raise Unusable("record")
    finally:
        await response.aclose()
    try:
        return await asyncio.to_thread(json.loads, bytes(raw))
    except ValueError:
        raise Unusable("record") from None


def words(values):
    return [v["label"] if isinstance(v, dict) else str(v) for v in values or []]


def plain(text, most):
    return " ".join(str(text or "").replace("\0", "").split())[:most]


async def read_list(client):
    """Every public dataset with what the collection says about it."""
    datasets, collections = await asyncio.gather(
        answer(client, "datasets"), answer(client, "collections?visibility=PUBLIC")
    )
    said = {c["collection_id"]: plain(c.get("description"), 1500) for c in collections}
    return [e for d in datasets if (e := entry(d, said.get(d.get("collection_id"), "")))]


def entry(d, description):
    """One dataset of the list, with only what is used later."""
    file = next((a for a in d.get("assets") or [] if a.get("filetype") == "H5AD"), None)
    if not file or not str(file.get("url")).startswith(FILES) or d.get("tombstone"):
        return None
    label = plain(d.get("collection_doi_label"), 200)
    years = re.findall(r"\b(?:19|20)\d\d\b", label) or [str(d.get("published_at") or "")[:4]]
    return {
        "key": d["dataset_id"],
        "title": plain(d.get("title"), 300).rstrip(" ."),
        "group": plain(d.get("collection_name"), 300),
        "group_id": d.get("collection_id"),
        "text": description,
        "paper": label,
        "doi": plain(d.get("collection_doi"), 160),
        "year": years[-1],
        "released": str(d.get("published_at") or "")[:10],
        "updated": str(d.get("revised_at") or d.get("published_at") or "")[:10],
        "cells": d.get("cell_count") or 0,
        "donors": len([x for x in d.get("donor_id") or [] if x not in ("na", "unknown", "pooled")]),
        "url": file["url"],
        "size": file.get("filesize") or 0,
        # Whether these cells are the first copy, or were taken from another dataset.
        "first": sorted(map(bool, d.get("is_primary_data") or [True])),
        **{
            name: words(d.get(name))
            for name in ("disease", "tissue", "assay", "organism", "sex", "development_stage")
        },
        "cell_type": words(d.get("cell_type"))[:80],
    }


def named(entry):
    """What to call a dataset. Many are only "All cells", so the collection says of what."""
    title, group = entry["title"] or entry["key"], entry["group"]
    if len(title.split()) > 4 or not group or group.casefold() in title.casefold():
        return title
    return f"{title} · {group}"


# The table of cells


class Remote:
    """Parts of a file on the server, fetched in blocks from a thread that reads the table."""

    def __init__(self, client, url, loop):
        self.client, self.url, self.loop = client, url, loop
        self.blocks, self.read, self.stopped = {}, 0, False
        self.until = monotonic() + SECONDS

    def __call__(self, at, size):
        first, last = at // BLOCK, (at + size - 1) // BLOCK
        waiting = [i for i in range(first, last + 1) if i not in self.blocks]
        while waiting:
            n = next((n for n, i in enumerate(waiting) if i != waiting[0] + n), len(waiting))
            self.take(waiting[0], waiting[n - 1])
            waiting = waiting[n:]
        data = b"".join(self.blocks[i] for i in range(first, last + 1))
        return data[at - first * BLOCK :][:size]

    def take(self, first, last):
        if self.stopped or monotonic() > self.until:
            raise TimeoutError
        data = asyncio.run_coroutine_threadsafe(self.part(first, last), self.loop).result(40)
        self.read += len(data)
        if self.read > MAX_READ:
            raise hdf5.Unknown("Too much to read")
        for i in range(first, last + 1):
            self.blocks[i] = data[(i - first) * BLOCK : (i - first + 1) * BLOCK]

    @geo_files.patient
    async def part(self, first, last):
        headers = {"Range": f"bytes={first * BLOCK}-{(last + 1) * BLOCK - 1}"}
        response = await send(self.client, self.url, headers=headers)
        try:
            response.raise_for_status()
            if response.status_code != 206:
                raise Unusable("record")
            raw = bytearray()
            async for chunk in response.aiter_raw():
                raw += chunk
                if len(raw) > (last - first + 1) * BLOCK:
                    raise Unusable("record")
            return bytes(raw)
        finally:
            await response.aclose()


class Labels:
    """One column of the table of cells: a code for each cell, and what each code says."""

    def __init__(self, node):
        self.node = node
        if node.parts is not None:
            if "categories" not in node.parts:
                raise hdf5.Unknown("Another kind of column")
            self.names = node["categories"].texts() if texts(node["categories"]) else None
            self.codes = node["codes"]
            if self.names is None:
                self.names = [figure(n) for n in node["categories"].numbers()]
        else:
            self.names, self.codes = None, node

    def at(self, first=False):
        return self.codes.numbers(first)

    def said(self, code, whole=False):
        """The text of a code. None for a cell without a value, or with “unknown” unless whole."""
        if self.names is not None:
            text = self.names[code] if 0 <= code < len(self.names) else None
        elif self.codes.type[0] == "bool":
            text = str(bool(code))
        else:
            text = figure(code)
        text = " ".join(text.split())[:MAX_CELL] if text else None
        return None if text is None or not whole and text.casefold() in BLANK else text


def texts(node):
    return node.type[0] in ("text", "letters")


def figure(value):
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return f"{value:.7g}"
    return str(value)


def together(units, codes, column, heads=None):
    """What each unit has in this column, or None if some unit has several values.

    heads has the position of the first cell of each unit. Most columns can be judged by them.
    """
    if heads:
        own = [codes[i] for i in heads]
        if array(codes.typecode, map(own.__getitem__, units)) == codes:
            return {n: text for n, code in enumerate(own) if (text := column.said(code))}
        step = len(codes) // 20_000 + 1
        if together(units[::step], codes[::step], column) is None:
            return None
    found = {}
    for unit, code in set(zip(units, codes, strict=True)):
        if (text := column.said(code)) is None:
            continue
        if found.setdefault(unit, text) != text:
            return None
    return found


def people(obs):
    """The donors of a table of cells, as (columns that tell the rows apart, rows, cell types)."""
    parts = {k: v for k, v in (obs.parts or {}).items() if not k.startswith("__")}
    if DONOR not in parts:
        raise Unusable("donors")
    donor = Labels(parts[DONOR])
    donors = donor.at()
    keys, columns = [DONOR], [donors]
    units = len(set(donors))
    ruled = {n: Labels(parts[n]) for n in RULED if n in parts}
    held = {n: c.at() for n, c in ruled.items()}
    # A column that names the samples of a donor comes first, because it tells most of them apart.
    named = [n for n in sorted(parts, key=len) if SAMPLE.fullmatch(n)]
    for name in [*named, *(a for a in APART if a in held)]:
        try:
            column = ruled.get(name) or Labels(parts[name])
            codes = held[name] if name in held else column.at()
        except hdf5.Unknown:
            continue
        several = len(set(zip(*columns, codes, strict=True)))
        # A name for nearly every cell is a barcode.
        if units < several <= min(MAX_ROWS, len(donors) / 5) and not (
            name in named and len(keys) > 1
        ):
            keys.append(name)
            columns.append(codes)
            units = several
    if units > MAX_ROWS:
        raise Unusable("many")
    number, unit = {}, array("I")
    for combination in zip(*columns, strict=True):
        unit.append(number.setdefault(combination, len(number)))
    heads = {}
    for n in range(len(number)):
        heads[n] = unit.index(n, heads.get(n - 1, 0))
    heads = list(heads.values())
    rows = [{} for _ in number]
    source = {DONOR: donor, **ruled}
    for combination, n in number.items():
        for name, code in zip(keys, combination, strict=True):
            column = source.get(name) or source.setdefault(name, Labels(parts[name]))
            # A program finds the cells by these words. “Unknown” as a donor is nobody.
            rows[n][name] = column.said(code, whole=name != DONOR) or ""
    order = [DONOR]
    for name, column in ruled.items():
        if name in keys:
            order.append(name)
            continue
        found = together(unit, held[name], column, heads)
        if found is None:
            # Such as two methods for one donor. Both are written down.
            found = {}
            for n, code in sorted(set(zip(unit, held[name], strict=True))):
                if text := column.said(code):
                    found[n] = f"{found[n]}; {text}" if n in found else text
        if found:
            order.append(name)
            for n, text in found.items():
                rows[n][name] = text[:MAX_CELL]
    order += [k for k in keys if k not in order]
    # What the authors added, as long as it describes a donor or sample and not a cell.
    for name in sorted(parts, key=str.casefold):
        if name in order or name in ruled or NOT_FACTS.fullmatch(name) or len(order) >= MAX_FACTS:
            continue
        try:
            column = Labels(parts[name])
            start = column.at(first=True)
            if together(unit[: len(start)], start, column) is None:
                continue
            found = together(unit, column.at(), column, heads)
        except (hdf5.Unknown, KeyError):
            continue
        if found:
            order.append(" ".join(name.split())[:80])
            for n, text in found.items():
                rows[n][order[-1]] = text
    cells = Counter(unit)
    for n, row in enumerate(rows):
        row[CELL_COUNT] = str(cells[n])
    kinds = []
    if "cell_type" in parts:
        column = Labels(parts["cell_type"])
        pairs = Counter(zip(column.at(), donors, strict=True))
        size, who = Counter(), Counter()
        for (code, _), n in pairs.items():
            size[code] += n
            who[code] += 1
        kinds = [[column.said(c) or "unknown", n, who[c]] for c, n in size.most_common(80)]
    return keys, [*order, CELL_COUNT], rows, kinds


def table_of(remote):
    try:
        return people(hdf5.File(remote).root["obs"])
    except Unusable:
        raise
    except (KeyError, ValueError, IndexError):
        # Another layout, or a damaged file.
        raise Unusable("record") from None


async def read_study(client, about):
    """The record of a dataset: its donors with what is known about them.

    about is its entry in the list. If the table of cells can't be read, the record has the words of
    the list without counting donors.
    """
    record = {
        "accession": about["key"],
        "collection": CELLS,
        "title": named(about),
        "summary": about["text"][:MAX_TEXT],
        "design": "",
        "group": about["group"],
        "kinds": about["assay"][:10],
        "organisms": about["organism"][:5],
        "released": about["released"],
        "updated": about["updated"],
        "year": about["year"],
        "paper": about["paper"],
        "doi": about["doi"],
        "pubmed": [],
        "holds": [],
        "partOf": [],
        "cells": about["cells"],
        "donors": about["donors"],
        "first": about["first"],
        # Whose values are counted in a list of facts.
        "counted": DONOR,
        "problem": "",
    }
    remote = Remote(client, about["url"], asyncio.get_running_loop())
    try:
        keys, facts, rows, kinds = await asyncio.to_thread(table_of, remote)
    finally:
        remote.stopped = True
    samples, seen = [], Counter()
    for row in rows:
        name = " | ".join(row[k] or "blank" for k in keys)
        seen[name] += 1
        samples.append({"sample": name, "facts": {k: v for k, v in row.items() if v}})
    if any(n > 1 for n in seen.values()):
        raise Unusable("record")
    samples.sort(key=lambda s: s["sample"])
    return {
        **record,
        "facts": facts,
        "samples": samples,
        "cell_types": kinds,
        "tables": [
            {
                "source": "h5ad",
                "url": about["url"],
                "platform": "",
                "samples": [s["sample"] for s in samples],
                "lacking": [],
                "size": about["size"],
                "keys": keys,
            }
        ],
    }
