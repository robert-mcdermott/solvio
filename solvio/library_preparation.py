"""Review and materialize conservative corrections on immutable library inputs."""

import csv
import hashlib
import json
import re
from collections import Counter
from io import TextIOWrapper
from tempfile import TemporaryFile

from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST
from pydantic import BaseModel, ConfigDict, Field

from . import library_storage as storage
from . import research_files as files
from .access import FileInspection, body, error, limited
from .models import LibraryVersion

LIMIT = 16 << 20
ID = re.compile(r"(?:(?:subject|patient|participant|person)[ _.:-]?)?id", re.I)
TIME = re.compile(r"(?:visit[ _.-]?)?(?:id|day|week|month|year|number)s?|visit|timepoint", re.I)
NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)
BINARY = {"true": "1", "false": "0", "yes": "1", "no": "0", "1": "1", "0": "0"}
MISSING = {"na", "n/a", "nan", "null", "."}
SENTINELS = {"-999", "-9999", "-99999"}


class Preparation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    source: FileInspection
    review: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    apply: list[int] = Field(default_factory=list, max_length=12)


def records(stream, delimiter):
    stream.seek(0)
    text = TextIOWrapper(stream, encoding="utf-8-sig", newline="")
    try:
        reader = csv.reader(text, delimiter=delimiter, strict=True)
        names = next(reader, [])
        if (
            not 1 <= len(names) <= 100
            or len({n.casefold() for n in names}) != len(names)
            or any(not n or len(n) > 100 or not n.isprintable() or n != n.strip() for n in names)
        ):
            raise ValueError
        yield names
        for n, row in enumerate(reader, 1):
            if (
                n > 100000
                or n * len(names) > 2000000
                or len(row) != len(names)
                or any("\x00" in v for v in row)
            ):
                raise ValueError
            yield row
    finally:
        text.detach()


def propose(stream, delimiter):
    rows = records(stream, delimiter)
    names = next(rows)
    subjects = [i for i, c in enumerate(names) if ID.fullmatch(c)]
    times = [i for i, c in enumerate(names) if TIME.fullmatch(c) and i not in subjects]
    keys = subjects + times if len(subjects) == 1 and len(times) <= 1 else []
    counts = [Counter() for _ in names]
    seen, redundant = {}, set()
    conflicts = set()
    total = 0
    for total, row in enumerate(rows, 1):
        if keys and all(row[i].strip() and row[i].strip().casefold() not in MISSING for i in keys):
            key = tuple(row[i] for i in keys)
            fingerprint = hashlib.sha256(json.dumps(row, ensure_ascii=False).encode()).digest()
            if key in seen:
                if seen[key] == fingerprint:
                    redundant.add(total)
                else:
                    conflicts.add(key)
            else:
                seen[key] = fingerprint
        for i, cell in enumerate(row):
            v = cell.strip().casefold()
            if not v:
                continue
            stats = counts[i]
            if v in MISSING:
                stats["missing"] += 1
            elif v in BINARY:
                stats["binary"] += 1
                stats["logical"] += int(v not in ("0", "1"))
                stats["ones"] += int(BINARY[v])
            elif v in SENTINELS:
                stats[v] += 1
            elif NUMBER.fullmatch(v):
                stats["number"] += 1
                stats["negative"] += int(v.startswith("-"))
            else:
                stats["text"] += 1
    if not total:
        raise ValueError
    rules = []
    if redundant and not conflicts:
        rules.append(dict(kind="duplicates", column=None, count=len(redundant)))
    for i, (name, stats) in enumerate(zip(names, counts, strict=True)):
        if (
            i in subjects + times
            or re.search(r"(?:id|key|code|identifier)$", name, re.I)
            or stats["text"]
        ):
            continue

        def offer(kind, count, column=i):
            if count:
                rules.append(dict(kind=kind, column=column, count=count))

        if stats["logical"]:
            if (
                not stats["number"]
                and not any(stats[s] for s in SENTINELS)
                and 0 < stats["ones"] < stats["binary"]
            ):
                offer("binary", stats["logical"])
        elif stats["number"] + stats["binary"]:
            offer("missing", stats["missing"])
            # A possible code is a question for the researcher, never an inferred deletion.
            if not stats["negative"] and stats["number"] + stats["binary"] >= 12:
                for token in sorted(SENTINELS):
                    offer(token, stats[token])
    return dict(columns=names, rows=total, conflicts=len(conflicts), rules=rules), redundant


def transform(stream, delimiter, output, changes, redundant):
    rows = records(stream, delimiter)
    text = TextIOWrapper(output, encoding="utf-8", newline="")
    try:
        writer = csv.writer(text, delimiter=delimiter)
        writer.writerow(next(rows))
        drop = any(c["kind"] == "duplicates" for c in changes)
        for n, row in enumerate(rows, 1):
            if drop and n in redundant:
                continue
            for rule in changes:
                i, kind = rule["column"], rule["kind"]
                if i is None:
                    continue
                v = row[i].strip().casefold()
                if kind == "binary" and v in BINARY and v not in ("1", "0"):
                    row[i] = BINARY[v]
                elif (kind == "missing" and v in MISSING) or (kind in SENTINELS and v == kind):
                    row[i] = ""
            writer.writerow(row)
    finally:
        text.detach()


@require_POST
def prepare(request, pk):
    try:
        spec = Preparation.model_validate(body(request))
    except ValueError:
        return error("Select a library version and review its proposed changes.")
    pin = spec.source
    if str(pk) != pin.id or not pin.name.lower().endswith((".csv", ".tsv")):
        return error("Choose a CSV or TSV version.")
    if limited(request, "prepare-table", 24):
        return error("Wait a minute before preparing another file.", 429)

    def current():
        lab = files.authorize(request, write=True)
        return get_object_or_404(
            LibraryVersion.objects.select_related("file"),
            pk=pk,
            number=pin.number,
            sha256=pin.sha256,
            file__in=files.accessible(request, lab),
            file__name=pin.name,
            store=storage.store_id(),
        )

    with transaction.atomic():
        original = current()
    if original.size > LIMIT:
        return error("Choose a table up to 16 MiB for reviewed preparation.", 413)
    delimiter = "," if pin.name.lower().endswith(".csv") else "\t"
    try:
        with storage.verified_copy(original) as stream, TemporaryFile() as out:
            preview, redundant = propose(stream, delimiter)
            review = hashlib.sha256(
                json.dumps(
                    ["prepare-v1", pin.model_dump(), str(original.file.project_id), preview],
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            if not spec.apply and not spec.review:
                with transaction.atomic():
                    current()
                return JsonResponse(dict(**preview, review=review), headers=files.PRIVATE)
            selected = sorted(set(spec.apply))
            if (
                review != spec.review
                or not selected
                or len(selected) != len(spec.apply)
                or selected[0] < 0
                or selected[-1] >= len(preview["rules"])
            ):
                return error("The corrections changed. Review the source version again.", 409)
            rules = [preview["rules"][i] for i in selected]
            transform(stream, delimiter, out, rules, redundant)
            size = out.tell()
            out.seek(0)
            sha = hashlib.file_digest(out, "sha256").hexdigest()
            out.seek(0)
            base, ext = pin.name.rsplit(".", 1)
            name = f"{base[:85]}-clean-v{pin.number}-{sha[:10]}.{ext}"
            version = LibraryVersion(
                uploader=request.user.pk,
                size=size,
                sha256=sha,
                suffix="." + ext.lower(),
                store=storage.store_id(),
            )
            steps = ", ".join(
                "deduplicate" if r["column"] is None else f"{r['kind']}@{r['column'] + 1}"
                for r in rules
            )
            description = f"Prepared from {pin.name} v{pin.number} · SHA-256 {pin.sha256} · Rules by column (1-based) {steps}"
            return files.publish_file(
                request,
                original.file.project_id,
                name,
                None,
                version,
                out,
                validate=current,
                description=description,
            )
    except storage.ERRORS:
        return error("Could not verify the original file. No copy saved.", 503)
    except (ValueError, csv.Error):
        return error(
            "Use UTF-8, unique headings, consistent rows, up to 100 columns, 100,000 rows and two million cells."
        )
