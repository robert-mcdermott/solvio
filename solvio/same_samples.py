"""Samples that two saved public studies have in common.

A finding that is repeated on the same people only repeats itself. A lab often adds people to an
earlier study and deposits everything again, so one sample can have two numbers in GEO. The numbers
are compared first and then the values: which genes are high and low in one sample is nearly the same
in both tables, however each was scaled, and it differs between people.
"""

import csv
import gzip
import io
import logging
import math
import zlib
from contextlib import contextmanager
from functools import lru_cache
from statistics import median

from . import geo_records as geo
from . import library_storage as storage
from .models import LibraryVersion, PublicDataset

log = logging.getLogger(__name__)

# Larger tables take too long to read while someone waits.
MOST_PACKED = 150 * 1024 * 1024
# Values that are compared, and the rows that differ most between samples.
CELLS = 4_000_000
TELLING = 2_000
# Fewer rows in both tables can't tell people apart.
FEWEST = 500
# How far the best match is ahead of the second best, for both samples. In 29 pairs of studies from
# different labs, a single pair of samples came this far. See docs/accuracy.md.
AHEAD = 0.15
# With this many sure matches, the two studies share people. A match that is as close as those then
# counts too, although another sample of the same person or day may be close behind it.
SURE = 3


@contextmanager
def opened(version):
    """A stored table as text, read once from start to end."""
    with storage.open_source(version) as stream:
        raw = gzip.GzipFile(fileobj=stream) if version.file.name.endswith(".gz") else stream
        with io.TextIOWrapper(raw, encoding="utf-8", newline="") as text:
            yield text


def head(line):
    """The names of a table's columns: what a row is, and its samples."""
    cells = next(csv.reader([line]))
    return cells[0], [c for c in cells[1:] if c != "gene"]


def chosen(version, share):
    """A part of a table by the names of its rows, so that two tables give the same rows."""
    limit, rows = int(share * 2**32), {}
    with opened(version) as text:
        kind, samples = head(text.readline())
        for line in text:
            name = line[: line.find(",")]
            if zlib.crc32(name.encode()) < limit:
                rows[name] = line
    return kind, samples, rows


def numbers(line, count):
    """The values of a row, or None if one is blank."""
    try:
        found = [float(c) for c in line.rstrip("\r\n").rsplit(",", count)[1:]]
    except ValueError:
        return None
    return found if len(found) == count and all(map(math.isfinite, found)) else None


def profiles(table):
    """Each row as the place of a gene in every sample, compared with the typical sample.

    The place among the genes of a sample stays the same if its values are scaled or logged.
    """
    places = []
    for sample in zip(*table, strict=True):
        place = [0.0] * len(sample)
        for n, i in enumerate(sorted(range(len(sample)), key=sample.__getitem__)):
            place[i] = float(n)
        places.append(place)
    rows, spread = [], []
    for row in zip(*places, strict=True):
        middle = median(row)
        rows.append([v - middle for v in row])
        mean = sum(rows[-1]) / len(row)
        spread.append(math.sqrt(sum((v - mean) ** 2 for v in rows[-1]) / len(row)))
    return rows, spread


def even(rows):
    """Each sample with a mean of 0 and a length of 1, so that a product is a correlation."""
    found = []
    for sample in zip(*rows, strict=True):
        mean = sum(sample) / len(sample)
        off = [v - mean for v in sample]
        found.append([v / (math.hypot(*off) or 1) for v in off])
    return found


def matches(alike):
    """Pairs of samples that are each other's best match and clearly ahead, as (first, second).

    alike has a row for each second sample with its correlation to every first one.
    """
    across, found = [list(c) for c in zip(*alike, strict=True)], []

    def lead(values, at):
        return values[at] - max((v for i, v in enumerate(values) if i != at), default=-1)

    for j, row in enumerate(alike):
        i = max(range(len(row)), key=row.__getitem__)
        if max(across[i]) == row[i]:
            found.append((min(lead(row, i), lead(across[i], j)), row[i], i, j))
    sure = [f for f in found if f[0] >= AHEAD]
    if len(sure) >= SURE:
        least = min(f[1] for f in sure)
        sure = [f for f in found if f[0] >= AHEAD or f[1] >= least]
    return [(i, j) for _, _, i, j in sure]


@lru_cache(maxsize=64)
def by_values(first, now):
    """Samples of one saved table that are in another too, as pairs of numbers. None if unknown.

    first and now are the IDs of the two versions, which never change.
    """
    found = LibraryVersion.objects.select_related("file").in_bulk([first, now])
    if len(found) < 2 or any(v.size > MOST_PACKED for v in found.values()):
        return None
    one, two = found[first], found[now]
    count = sum((v.origin or {}).get("count") or 0 for v in (one, two))
    rows = max((v.origin or {}).get("rows") or 0 for v in (one, two))
    share = min(1, CELLS / (count * rows)) if count and rows else 1
    kind, old, a = chosen(one, share)
    other, new, b = chosen(two, share)
    if kind != other or min(len(old), len(new)) < 3:
        return None
    pairs = [
        (x, y)
        for name in sorted(a.keys() & b.keys())
        if (x := numbers(a[name], len(old))) and (y := numbers(b[name], len(new)))
    ]
    if len(pairs) < FEWEST:
        return None
    before, spread = profiles([x for x, _ in pairs])
    after, spread_now = profiles([y for _, y in pairs])
    order = sorted(range(len(pairs)), key=lambda i: -spread[i] * spread_now[i])[:TELLING]
    first_ones, second_ones = even([before[i] for i in order]), even([after[i] for i in order])
    alike = [[math.sumprod(x, y) for x in first_ones] for y in second_ones]
    return tuple((old[i], new[j]) for i, j in matches(alike))


def of_study(version):
    origin = version.origin or {}
    return origin if origin.get("kind") == "dataset" else None


def recorded(accession):
    """The samples of a study in its record in GEO, as far as Solvio has read it."""
    stored = PublicDataset.objects.filter(pk=accession).exclude(content=None).first()
    return geo.unpack(stored.content)["samples"] if stored else []


def listed(version):
    """The samples of a saved table, with other numbers that GEO knows for them."""
    origin = of_study(version)
    known = {s["sample"]: s for s in recorded(origin["accession"])}
    return [known.get(n, {"sample": n}) for n in origin.get("samples", ())]


def between(first, now, named=()):
    """Samples of a study that are also in earlier data, by their numbers in the new study.

    first are the saved tables behind the earlier result, and now has the new ones, as {"samples": …,
    "values": …}. named are the studies that the earlier result used. Their tables may have been
    deleted since, and then their records say which samples they had. Says which samples were found by
    number, which by their values, whether values could be compared, and of which studies nothing is
    left.
    """
    studies = [v for v in first if of_study(v)]
    samples = listed(now["samples"])
    before = {}
    for version in studies:
        before.setdefault(of_study(version)["accession"], []).extend(listed(version))
    for accession in named:
        before[accession] = before.get(accession) or recorded(accession)
    old = [s for own in before.values() for s in own]
    missing = sorted(accession for accession, own in before.items() if not own)
    same = set(geo.shared(old, samples))
    alike, compared = set(), False
    if values := now.get("values"):
        known = {s["sample"] for s in samples}
        for version in studies:
            if of_study(version)["table"] != "values":
                continue
            try:
                found = by_values(version.pk, values.pk)
            except (*storage.ERRORS, EOFError, UnicodeDecodeError, zlib.error) as exc:
                log.warning("Two studies were not compared by value (%s)", type(exc).__name__)
                continue
            if found is not None:
                compared = True
                alike |= {n for _, n in found} & known
    return {
        "numbers": sorted(same),
        "values": sorted(alike - same),
        "compared": compared,
        **({"missing": missing} if missing else {}),
    }
