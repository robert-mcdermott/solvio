"""Review and materialize conservative corrections on immutable library inputs."""

import base64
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
from django.views.decorators.http import require_GET, require_POST
from pydantic import BaseModel, ConfigDict, Field

from . import library_storage as storage
from . import research_files as files
from .access import FileInspection, body, error, limited
from .models import LibraryVersion
from .preparation_rules import NUMBER, InvalidRule, parse_dictionary, validate, violations

LIMIT = 16 << 20
ID = re.compile(r"(?:(?:subject|patient|participant|person)[ _.:-]?)?id", re.I)
TIME = re.compile(r"(?:visit[ _.-]?)?(?:id|day|week|month|year|number)s?|visit|timepoint", re.I)
BINARY = {"true": "1", "false": "0", "yes": "1", "no": "0", "1": "1", "0": "0"}
MISSING = {"na", "n/a", "nan", "null", "."}
SENTINELS = {"-999", "-9999", "-99999"}


class Preparation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    source: FileInspection
    dictionary: FileInspection | None = None
    recipe: FileInspection | None = None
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
        if not text.closed:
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


ENGINE = "solvio-preparation-2"


def inspect_table(stream, delimiter, study, recipe):
    if study:
        names = next(records(stream, delimiter))
        checks = validate(records(stream, delimiter), study)
        rules = []
        for result in checks["fields"]:
            field = result["field"]
            if (
                ID.fullmatch(field)
                or TIME.fullmatch(field)
                or re.search(r"(?:id|key|code|identifier)$", field, re.I)
            ):
                continue
            for kind in ("blank", "encode"):
                if count := result.get(kind):
                    rules.append(dict(kind=kind, column=names.index(field), count=count))
        preview = dict(
            columns=names,
            rows=checks["rows"],
            rules=rules,
            conflicts=0,
            study=study,
            validation=checks,
            violations=violations(checks),
        )
        redundant = set()
    else:
        preview, redundant = propose(stream, delimiter)
    if recipe:
        names = preview["columns"]
        if sorted(names) != sorted(recipe["columns"]):
            raise InvalidRule(
                "The headings changed. Review the new table separately before preparing it."
            )
        candidates = {
            (r["kind"], names[r["column"]] if r["column"] is not None else None): r
            for r in preview["rules"]
        }
        replay = []
        for step in recipe["steps"]:
            field, kind = step["field"], step["kind"]
            r = candidates.get((kind, field))
            if not r:
                if not study:
                    raise InvalidRule(
                        "A saved correction is no longer proposed for this table. Review it separately."
                    )
                r = dict(kind=kind, column=names.index(field), count=0)
            replay.append(r)
        preview["rules"] = replay
    if study:
        # A known label is repairable only if the reviewed set can encode it.
        available = {
            preview["columns"][r["column"]] for r in preview["rules"] if r["kind"] == "encode"
        }
        preview["violations"] += sum(
            f.get("encode", 0) for f in checks["fields"] if f["field"] not in available
        )
    return preview, redundant


def transform(stream, delimiter, output, changes, redundant, preview):
    rows = records(stream, delimiter)
    names = next(rows)
    study = preview.get("study", {})
    masks = [bytearray((preview["rows"] + 7) // 8) for _ in changes]
    actions = []
    for rule, mask in zip(changes, masks, strict=True):
        i, kind = rule["column"], rule["kind"]
        if i is None:
            for n in redundant:
                mask[(n - 1) // 8] |= 1 << ((n - 1) % 8)
            continue
        spec = study.get(names[i], {})
        mapping = {label: code for code, label in spec.get("coding", {}).items()}
        actions.append((i, kind, mask, mapping, set(spec.get("missing", []))))
    drop = any(c["kind"] == "duplicates" for c in changes)
    text = TextIOWrapper(output, encoding="utf-8", newline="")
    try:
        writer = csv.writer(text, delimiter=delimiter)
        writer.writerow(names)
        for n, row in enumerate(rows):
            if drop and n + 1 in redundant:
                continue
            for i, kind, mask, mapping, tokens in actions:
                raw = row[i]
                v = raw.strip().casefold()
                if kind == "blank" and raw in tokens:
                    row[i] = ""
                elif kind == "encode" and raw in mapping:
                    row[i] = mapping[raw]
                elif kind == "binary" and v in BINARY and v not in ("1", "0"):
                    row[i] = BINARY[v]
                elif (kind == "missing" and v in MISSING) or (kind in SENTINELS and v == kind):
                    row[i] = ""
                if raw != row[i]:
                    mask[n // 8] |= 1 << (n % 8)
            writer.writerow(row)
    finally:
        text.detach()
    return [
        dict(
            kind=r["kind"],
            field=names[r["column"]] if r["column"] is not None else None,
            matched=r["count"],
            changed=sum(byte.bit_count() for byte in mask),
            rowMask=base64.b64encode(mask).decode("ascii"),
        )
        for r, mask in zip(changes, masks, strict=True)
    ]


def pinned(request, lab, pin):
    return get_object_or_404(
        LibraryVersion.objects.select_related("file"),
        pk=pin.id,
        number=pin.number,
        sha256=pin.sha256,
        file__in=files.accessible(request, lab),
        file__name=pin.name,
        store__in=storage.stores(),
    )


def prepared_version(request, lab, pk):
    return get_object_or_404(
        LibraryVersion, pk=pk, file__in=files.accessible(request, lab), preparation__isnull=False
    )


@require_GET
def audit(request, pk):
    with transaction.atomic():
        version = prepared_version(request, files.authorize(request), pk)
    manifest = version.preparation
    for step in manifest["steps"]:
        mask = base64.b64decode(step.pop("rowMask"))
        step["sourceRows"] = [
            8 * i + j + 1
            for i, byte in enumerate(mask)
            if byte
            for j in range(8)
            if byte & (1 << j)
        ]
    return JsonResponse(
        dict(**manifest, created=version.created, preparedBy=version.uploader),
        headers=files.PRIVATE,
    )


def delimiter_for(pin):
    return "," if pin.name.lower().endswith(".csv") else "\t"


@require_POST
def prepare(request, pk):
    try:
        spec = Preparation.model_validate(body(request))
    except ValueError:
        return error("Select a library version and review its proposed changes.")
    pin = spec.source
    guide = spec.dictionary or spec.recipe
    if str(pk) != pin.id or not pin.name.lower().endswith((".csv", ".tsv")):
        return error("Choose a CSV or TSV version.")
    if spec.dictionary and spec.recipe:
        return error("Choose one dictionary or one saved recipe.")
    if limited(request, "prepare-table", 24):
        return error("Wait a minute before preparing another file.", 429)

    def current():
        lab = files.authorize(request, write=True)
        original = pinned(request, lab, pin)
        other = pinned(request, lab, guide) if guide else None
        if other and (
            files.space_of(other.file) != files.space_of(original.file) or other.pk == original.pk
        ):
            raise InvalidRule("Choose distinct inputs in the same personal or project folder.")
        return original, other

    try:
        with transaction.atomic():
            original, other = current()
        if original.size > LIMIT:
            return error("Choose a table up to 16 MiB for reviewed preparation.", 413)
        study = recipe = dictionary = None
        if spec.dictionary:
            if other.size > 1024**2 or other.suffix not in (".csv", ".tsv"):
                return error("Use a CSV or TSV dictionary up to 1 MiB.")
            with storage.verified_copy(other) as book:
                study = parse_dictionary(records(book, delimiter_for(spec.dictionary)), pin.name)
            dictionary = spec.dictionary.model_dump()
        if spec.recipe:
            recipe = other.preparation
            if not recipe or recipe["engine"] != ENGINE:
                return error("Select a prepared version with a compatible saved recipe.")
            dictionary, study = recipe["dictionary"], recipe["study"]
        delimiter = delimiter_for(pin)
        with storage.verified_copy(original) as stream, TemporaryFile() as out:
            preview, redundant = inspect_table(stream, delimiter, study, recipe)
            review = hashlib.sha256(
                json.dumps(
                    [
                        ENGINE,
                        pin.model_dump(),
                        str(original.file.project_id),
                        preview,
                        dictionary,
                        spec.recipe.model_dump() if spec.recipe else None,
                    ],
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
                or (recipe and len(selected) != len(preview["rules"]))
            ):
                return error("The corrections changed. Review the source version again.", 409)
            rules = [preview["rules"][i] for i in selected]
            if preview.get("violations"):
                return error("Resolve study rule violations before saving a copy.", 409)
            if not any(r["count"] for r in rules):
                return error("No matching changes. No copy saved.", 409)
            steps = transform(stream, delimiter, out, rules, redundant, preview)
            size = out.tell()
            after = validate(records(out, delimiter), study) if study else None
            if after and (violations(after) or any(f.get("encode") for f in after["fields"])):
                return error(
                    "The copy would violate the dictionary. Include all required label conversions.",
                    409,
                )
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
            removed = sum(s["changed"] for s in steps if s["kind"] == "duplicates")
            version.preparation = dict(
                engine=ENGINE,
                source=pin.model_dump(),
                dictionary=dictionary,
                study=study,
                recipe=spec.recipe.model_dump() if spec.recipe else None,
                output=dict(name=name, id=str(version.pk), number=1, sha256=sha),
                review=review,
                columns=preview["columns"],
                rows=preview["rows"],
                outputRows=preview["rows"] - removed,
                steps=steps,
                before=preview.get("validation"),
                after=after,
            )
            summary = ", ".join(
                "deduplicate" if r["column"] is None else f"{r['kind']}@{r['column'] + 1}"
                for r in rules
            )
            description = f"Prepared from {pin.name} v{pin.number} · SHA-256 {pin.sha256} · Rules by column (1-based) {summary}"
            return files.publish_file(
                request,
                files.space_of(original.file),
                name,
                None,
                version,
                out,
                validate=current,
                description=description,
                folder=original.file.folder,
            )
    except storage.ERRORS:
        return error("Could not verify the input files. No copy saved.", 503)
    except InvalidRule as exc:
        return error(str(exc), 409)
    except (ValueError, csv.Error):
        return error(
            "Use UTF-8, unique headings, consistent rows, up to 100 columns, 100,000 rows and two million cells."
        )


@require_POST
def verify(request, pk):
    """Rebuild to temporary storage from pinned bytes and the version's saved rules."""
    if limited(request, "verify-preparation", 12):
        return error("Wait a minute before verifying another file.", 429)

    @transaction.atomic
    def inputs():
        lab = files.authorize(request)
        version = prepared_version(request, lab, pk)
        source = version.preparation["source"]
        # The immutable version may outlive a filename change.
        original = get_object_or_404(
            LibraryVersion,
            pk=source["id"],
            sha256=source["sha256"],
            number=source["number"],
            file__in=files.accessible(request, lab),
            store__in=storage.stores(),
        )
        return original, version

    original, version = inputs()
    manifest = version.preparation
    if manifest["engine"] != ENGINE or version.store not in storage.stores():
        return error("Verification requires the original preparation engine and storage.", 409)
    delimiter = delimiter_for(FileInspection.model_validate(manifest["source"]))
    study = manifest["study"]
    try:
        with storage.verified_copy(original) as stream, TemporaryFile() as out:
            preview, redundant = inspect_table(stream, delimiter, study, manifest)
            steps = transform(stream, delimiter, out, preview["rules"], redundant, preview)
            after = validate(records(out, delimiter), study) if study else None
            out.seek(0)
            sha = hashlib.file_digest(out, "sha256").hexdigest()
            if (
                steps != manifest["steps"]
                or preview.get("validation") != manifest["before"]
                or after != manifest["after"]
                or sha != version.sha256
                or sha != manifest["output"]["sha256"]
                or preview["columns"] != manifest["columns"]
                or preview["rows"] != manifest["rows"]
                or preview["rows"] - sum(s["changed"] for s in steps if s["kind"] == "duplicates")
                != manifest["outputRows"]
            ):
                return error(
                    "Replaying this preparation did not reproduce the audit and output.", 409
                )
        with storage.verified_copy(version):
            pass
        inputs()
        return JsonResponse(dict(sha256=sha), headers=files.PRIVATE)
    except storage.ERRORS:
        return error("Could not verify the original and saved file bytes.", 503)
    except (ValueError, csv.Error):
        return error("The saved rules could not be replayed on the original.", 409)
