"""What a GEO study says about itself: its samples, what was recorded for them, and its files.

Everything here works on text that has already arrived. Nothing is fetched and no model is asked.
The words of the authors stay as they are. Their order and their groups are not interpreted.
"""

import csv
import math
import re
from collections import Counter

STUDY = re.compile(r"GSE[1-9][0-9]{0,8}")
SAMPLE = re.compile(r"GSM[1-9][0-9]{0,9}")
PLATFORM = re.compile(r"GPL[1-9][0-9]{0,8}")
FILES = "https://ftp.ncbi.nlm.nih.gov/geo/"
PAGE = "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc="
HUMAN_GENES = FILES + "rnaseq_counts/annot/Human.GRCh38.p13.annot.tsv.gz"
TABLE = b"!series_matrix_table_begin"

MAX_SAMPLES = 10_000
MAX_FACTS = 400
MAX_TEXT = 6000
MAX_CELL = 2000
# Kinds of studies whose values are amounts of RNA.
EXPRESSION = re.compile(r"(?:expression|non-coding rna) profiling", re.I)
# The columns of the samples table before the recorded facts.
FIXED = ("sample", "title", "source", "organism", "platform", "description")
BLANK = {
    *("", "-", "--", ".", "na", "n/a", "nan", "null", "none", "missing", "unknown"),
    *("not available", "not applicable", "not collected", "not determined", "not reported"),
}

PROBLEMS = {
    "missing": "GEO has no public study with this number. It may be private until its paper appears.",
    "kind": "This isn’t a gene expression study. Solvio can save gene expression only.",
    "cells": "These are single cells. Solvio can’t save single-cell studies from GEO yet.",
    "raw": "GEO has only raw files for this study, and no table of values.",
    "layout": "The authors’ own files don’t match the samples in the record, so Solvio can’t tell "
    "which value belongs to which sample.",
    "empty": "The record of this study lists no samples.",
    "many": f"This study has more than {MAX_SAMPLES:,} samples.",
    "large": "The values of this study are larger than this server allows.",
    "record": "Solvio can’t read the record of this study.",
    "away": "NCBI didn’t answer. Try again later.",
}


class Unusable(ValueError):
    """A study that can't be used. The message is a key of PROBLEMS."""


def stem(accession):
    """The folder of a number on NCBI's server, such as GSE18nnn for GSE18732."""
    return re.sub(r"\d{1,3}$", "nnn", accession)


def matrix_folder(accession):
    return f"{FILES}series/{stem(accession)}/{accession}/matrix/"


def author_folder(accession):
    return f"{FILES}series/{stem(accession)}/{accession}/suppl/"


def counts_file(accession):
    name = f"{accession}_raw_counts_GRCh38.p13_NCBI.tsv.gz"
    return f"{FILES}rnaseq_counts/{stem(accession)}/{name}"


def gene_lists(platform):
    """Where the genes of a chip are listed: by NCBI, or in the maker's own table."""
    base = f"{FILES}platforms/{stem(platform)}/{platform}/"
    return base + f"annot/{platform}.annot.gz", base + f"soft/{platform}_family.soft.gz"


ENTRY = re.compile(
    r'<a href="([A-Za-z0-9][^"/?<>]{0,250})">[^<]*</a>\s+(\d{4}-\d\d-\d\d \d\d:\d\d)\s+([\d.]+[KMGT]?)'
)
UNITS = {"K": 2**10, "M": 2**20, "G": 2**30, "T": 2**40}


def listed(page):
    """The files in a folder of NCBI's server, with their approximate size and date."""
    files = []
    for name, changed, size in ENTRY.findall(page):
        number = float(size.rstrip("KMGT"))
        files.append(
            {
                "name": name.replace("%20", " ").replace("%2B", "+"),
                "size": round(number * UNITS.get(size[-1], 1)),
                "changed": changed,
            }
        )
    return files


def matrix_files(accession, files):
    """The files with the record and the values, one for each chip or sequencer."""
    name = re.compile(re.escape(accession) + r"(?:-(GPL\d+))?_series_matrix(?:-\d+)?\.txt\.gz")
    return [f for f in files if name.fullmatch(f["name"])]


# Reading a record


def unquoted(cell):
    cell = cell.replace("\0", "").strip()
    if len(cell) > 1 and cell[0] == cell[-1] == '"':
        cell = cell[1:-1]
    return " ".join(cell.split())


def split(line):
    key, _, rest = line.partition("\t")
    return key.strip(), [unquoted(c) for c in rest.rstrip("\r\n").split("\t")]


def date(text):
    """An ISO date from one such as 'Jul 23 2012', or None."""
    found = re.search(r"\b([A-Z][a-z]{2}) (\d\d?),? (\d{4})\b", text or "")
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    if not found or found[1] not in months:
        return None
    return f"{found[3]}-{months.index(found[1]) + 1:02}-{int(found[2]):02}"


def fact(cell):
    """Name and value of one recorded characteristic, such as 'smoking status: current'."""
    name, colon, value = cell.partition(":")
    name = name.strip()
    # A long text before the colon is a sentence.
    if not colon or not name or len(name) > 80:
        return "characteristics", cell.strip()
    return name, value.strip()


def read_matrix(text):
    """The record in the head of a series matrix file, for the samples in this file."""
    series, rows = {}, []
    for line in text.split("\n"):
        if line.startswith("!Series_"):
            key, cells = split(line)
            series.setdefault(key[8:], []).extend(c for c in cells if c)
        elif line.startswith("!Sample_"):
            key, cells = split(line)
            rows.append((key[8:], cells))
        elif line.startswith("!series_matrix_table_begin"):
            break
    accession = (series.get("geo_accession") or [""])[0]
    numbers = next((cells for key, cells in rows if key == "geo_accession"), [])
    if not STUDY.fullmatch(accession):
        raise Unusable("record")
    if not any(numbers):
        raise Unusable("empty")
    if any(not SAMPLE.fullmatch(n) for n in numbers) or len(set(numbers)) != len(numbers):
        raise Unusable("record")
    if len(numbers) > MAX_SAMPLES:
        raise Unusable("many")
    samples = [dict(sample=n, facts={}) for n in numbers]
    for key, cells in rows:
        if key not in USED:
            continue
        if len(cells) != len(samples):
            if len(cells) < len(samples) or any(cells[len(samples) :]):
                # A shifted row would give facts to the wrong people. Long texts can be left out.
                if key in LONG:
                    continue
                raise Unusable("record")
        for sample, cell in zip(samples, cells, strict=False):
            if cell:
                add(sample, key, cell[:MAX_CELL])
    return dict(series=series, samples=samples)


TEXTS = {
    "title": "title",
    "source_name_ch1": "source",
    "organism_ch1": "organism",
    "platform_id": "platform",
    "library_strategy": "strategy",
    "library_source": "library",
    "molecule_ch1": "molecule",
}
LONG = {"description", "treatment_protocol_ch1", "growth_protocol_ch1", "relation"}
USED = {*TEXTS, *LONG, "characteristics_ch1", "characteristics_ch2", "source_name_ch2"}
USED |= {"data_row_count"}


def add(sample, key, cell):
    if key == "characteristics_ch1":
        note(sample["facts"], *fact(cell))
    elif key == "characteristics_ch2":
        name, value = fact(cell)
        note(sample["facts"], name + SECOND, value)
    elif key == "source_name_ch2":
        note(sample["facts"], "source" + SECOND, cell)
    elif key in ("treatment_protocol_ch1", "growth_protocol_ch1"):
        note(sample["facts"], key.removesuffix("_ch1").replace("_", " "), cell)
    elif key == "description":
        sample["description"] = join(sample.get("description"), cell)
    elif key == "relation":
        # A sample can be used again under a second number.
        if found := re.match(r"Reanaly[sz]\w+ (?:of|by):? *(GSM\d+)", cell):
            sample.setdefault("same", []).append(found[1])
    elif key == "data_row_count":
        sample["rows"] = int(cell) if cell.isdigit() else 0
    elif key in TEXTS:
        sample[TEXTS[key]] = cell


def join(old, new):
    if not old or old == new:
        return new
    return (old + "; " + new)[: 2 * MAX_CELL] if new not in old.split("; ") else old


def note(facts, name, value):
    # The same fact can be written with other capitals for some samples.
    known = next((k for k in facts if k.casefold() == name.casefold()), name)
    facts[known] = join(facts.get(known), value)


SECOND = " (second color)"
TOGETHER = ("characteristics", "characteristics" + SECOND)


def gather(samples, names):
    """Put names that hold a detail of one person, such as their number, back into the text.

    Otherwise a study with "Patient 12 grade: 3" would get a column for each person.
    """
    held = Counter(name for s in samples for name in s["facts"])
    lone = {name for name, n in held.items() if n == 1}
    if len(lone) < max(5, len(samples) / 4):
        return
    for sample in samples:
        for name in [n for n in sample["facts"] if n in lone and n not in TOGETHER]:
            value = sample["facts"].pop(name)
            second = name.endswith(SECOND)
            text = f"{name.removesuffix(SECOND)}: {value}"
            place = TOGETHER[second]
            note(sample["facts"], names.setdefault(place, place), text)


def combine(accession, parts):
    """One record from the heads of all matrix files of a study."""
    first = parts[0]["series"]
    if any((p["series"].get("geo_accession") or [""])[0] != accession for p in parts):
        raise Unusable("record")
    names, samples, seen = {}, [], set()
    for part in parts:
        for sample in part["samples"]:
            if sample["sample"] in seen:
                continue
            seen.add(sample["sample"])
            facts = {}
            for name, value in sample["facts"].items():
                known = names.setdefault(name.casefold(), name)
                facts[known] = join(facts.get(known), value)
            samples.append({**sample, "facts": facts})
    if len(samples) > MAX_SAMPLES:
        raise Unusable("many")
    protocols = ("treatment protocol", "growth protocol")
    for name in protocols:
        # A text that is the same for everyone describes the study and not a sample.
        if len({s["facts"].get(name) for s in samples}) == 1:
            for s in samples:
                s["facts"].pop(name, None)
    gather(samples, names)
    held = {name for s in samples for name in s["facts"]}
    kept = [n for n in names.values() if n in held][:MAX_FACTS]
    linked = first.get("relation", [])

    def said(key):
        return " ".join(first.get(key, []))[:MAX_TEXT]

    return {
        "accession": accession,
        "title": said("title")[:500],
        "summary": said("summary"),
        "design": said("overall_design"),
        "kinds": list(dict.fromkeys(first.get("type", [])))[:10],
        "released": date(said("status")),
        "updated": date(said("last_update_date")),
        "pubmed": [p for p in dict.fromkeys(first.get("pubmed_id", [])) if p.isdigit()][:10],
        "holds": re.findall(r"SuperSeries of: (GSE\d+)", "\n".join(linked))[:50],
        "partOf": re.findall(r"SubSeries of: (GSE\d+)", "\n".join(linked))[:10],
        "facts": kept,
        "samples": samples,
    }


OWN = ("sample", "title", "source", "organism", "platform", "description")
OWN += ("strategy", "library", "molecule", "rows", "same")


def pack(record):
    """The same record in a form that repeats no names, to keep it."""
    names = record["facts"]
    lines = [
        [[s.get(k) for k in OWN], [s["facts"].get(n) for n in names]] for s in record["samples"]
    ]
    return {**record, "samples": lines}


def unpack(record):
    samples = []
    for own, facts in record["samples"]:
        sample = {k: v for k, v in zip(OWN, own, strict=True) if v is not None}
        named = zip(record["facts"], facts, strict=True)
        samples.append({**sample, "facts": {k: v for k, v in named if v is not None}})
    return {**record, "samples": samples}


def groups(record):
    """The samples of each chip or sequencer, in the order of the record."""
    found = {}
    for sample in record["samples"]:
        found.setdefault(sample.get("platform", ""), []).append(sample)
    return found


def is_expression(record):
    return any(EXPRESSION.search(kind) for kind in record["kinds"])


def measures_dna(samples):
    """Whether a chip of a mixed study measured DNA, such as methylation."""
    return all("dna" in s.get("molecule", "").casefold().split() for s in samples)


def single_cells(record, files=()):
    """Whether the samples are single cells, or each holds many of them."""
    said = [s.get("library", "").casefold() for s in record["samples"]]
    if sum("single cell" in s or "single nuc" in s for s in said) > len(said) / 2:
        return True
    return any(
        re.search(r"barcodes\.tsv|\.h5(?:ad)?(?:\.gz)?$|\.mtx", f["name"], re.I) for f in files
    )


# Tables


def columns(record, samples=None):
    """The columns of the samples table: name in the table and how to read it from a sample."""
    samples = samples or record["samples"]
    # Other collections have only facts.
    fixed = [n for n in FIXED if n != "description"] if "collection" not in record else FIXED[:1]
    used = set(fixed)
    found = [(name, name, None) for name in fixed]
    if any(s.get("description") for s in samples):
        used.add("description")
        found.append(("description", "description", None))
    for name in record["facts"]:
        if not any(name in s["facts"] for s in samples):
            continue
        label, n = name, 1
        while label.casefold() in used:
            n += 1
            label = f"{name} ({n})"
        used.add(label.casefold())
        found.append((label, None, name))
    return found


def rows(record, samples, extra=None):
    """The samples table. Extra is one more column: its name and a value for each sample number."""
    wanted = columns(record, samples)
    yield [label for label, _, _ in wanted] + ([extra[0]] if extra else [])
    for s in samples:
        row = [s["facts"].get(name, "") if name else s.get(key, "") for _, key, name in wanted]
        yield row + ([extra[1][s["sample"]]] if extra else [])


# What the record says, in short


# A minus before a number or after a name is a part of the value, as in day -7 and CD4-.
PARTS = re.compile(r"[^\W_]+|[#+<>=≥≤]|(?<![^\W_])-(?=\d)|(?<=[^\W_])-(?![\w-])|(?<=\d)\.(?=\d)")


def alike(text):
    """A name or value for comparing, because models change spaces, dashes and underscores."""
    return " ".join(PARTS.findall(re.sub("[−–]", "-", text.casefold())))


def blanks(values):
    """What stands for a blank in a column. Among words, “none” is an answer, such as no treatment."""
    words = [v for v in values if v and v.casefold() not in BLANK]
    return BLANK - {"none"} if any(number(v) is None for v in words) else BLANK


def number(text):
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def pattern(text):
    """A title without its numbers. Many authors write the group of a sample into its title."""
    return re.sub(r"\d+", "#", text)


def outline(record, *, labels=12, facts=60):
    """Each recorded fact with its values and how many samples have them.

    Where several rows belong to one donor, donors are counted. One with two values counts for both.
    """
    samples, shown = record["samples"], []
    donors = [s["facts"].get(record["counted"]) for s in samples] if "counted" in record else None
    for name in ["source", *record["facts"]]:
        values = [
            s.get("source", "") if name == "source" else s["facts"].get(name) for s in samples
        ]
        if donors:
            values = [v for _, v in dict.fromkeys(zip(donors, values, strict=True))]
        blank = BLANK if name == "source" else blanks(values)
        present = [v for v in values if v is not None and v.casefold() not in blank]
        if not present:
            continue
        counts = Counter(present)
        numbers = [n for v in present if (n := number(v)) is not None]
        entry = {"name": name, "known": len(present)}
        if len(counts) > 6 and len(numbers) >= 0.9 * len(present):
            entry["range"] = [min(numbers), max(numbers)]
            if len(numbers) < len(present):
                entry["words"] = len(present) - len(numbers)
        elif len(counts) > labels and len(counts) > 0.8 * len(present):
            entry["different"] = len(counts)
            entry["example"] = present[0][:80]
        else:
            entry["values"] = [[v[:80], n] for v, n in counts.most_common(labels)]
            if len(counts) > labels:
                entry["more"] = len(counts) - labels
        shown.append(entry)
    for name in ("title", "description"):
        counts = Counter(pattern(s[name])[:80] for s in samples if s.get(name))
        if 1 < len(counts) <= max(labels, len(samples) // 3):
            entry = {"name": name, "pattern": True, "known": sum(counts.values())}
            entry["values"] = [[v, n] for v, n in counts.most_common(labels)]
            if len(counts) > labels:
                entry["more"] = len(counts) - labels
            shown.append(entry)
    return shown[:facts]


def shared(one, other):
    """The samples that two studies have in common, by their number in GEO."""
    first = {s["sample"] for s in one} | {n for s in one for n in s.get("same", ())}
    return [s["sample"] for s in other if first & {s["sample"], *s.get("same", ())}]


# The authors' own files


AUTHOR = re.compile(r"\.(?:txt|tsv|csv|tab)(?:\.gz)?$", re.I)
NOT_VALUES = re.compile(
    r"filelist|read_?me|metadata|clinical|phenotype|sample_?(?:info|sheet|char)|"
    r"(?<![a-z])(?:de|dif)f?_?(?:genes?|express)|barcodes|features",
    re.I,
)
# What such a name says about the kind of values. Counts can be used for every later analysis, so
# they come before scaled values.
WORDS = ("count", "raw"), ("tpm", "fpkm", "rpkm", "cpm"), ("norm", "express", "matrix")


def author_tables(files):
    """Files that may hold the values of all samples, the likeliest first."""

    def kind(name):
        return next((i for i, w in enumerate(WORDS) if any(x in name for x in w)), len(WORDS))

    def order(file):
        name = file["name"].casefold()
        rank = kind(name)
        if rank == 0 and "norm" in name:
            rank = 1
        # One row for each gene is what the other tables have too.
        parts = any(word in name for word in ("transcript", "isoform", "exon", "junction"))
        return parts, rank, -file["size"]

    def holds(name):
        # A table of counts can have annotated genes. Other files with such a name have genes only.
        only_genes = "annot" in name and kind(name) == len(WORDS)
        return AUTHOR.search(name) and not NOT_VALUES.search(name) and not only_genes

    return sorted((f for f in files if holds(f["name"].casefold())), key=order)


def plain(text):
    return re.sub(r"[^a-z0-9]+", "", text.casefold())


def cells_of(line, delimiter):
    """The cells of one line of a simple table. Quotes may hold the delimiter."""
    line = line.rstrip("\r\n")
    if '"' not in line:
        return line.split(delimiter)
    return next(csv.reader([line], delimiter=delimiter), [])


def layout(head, samples):
    """How a table of the authors matches the samples of the record, or None.

    head has the first lines. Every sample needs exactly one column, found by its number, its
    title or another text that differs for every sample.
    """
    lines = head.replace("\r\n", "\n").replace("\r", "\n").split("\n")[:3]
    if len(lines) < 3 or not lines[0].strip():
        return None
    delimiter = max("\t,;", key=lines[1].count)
    top, row, next_row = (cells_of(x, delimiter) for x in lines)
    if len(row) == len(top) + 1:
        if not row[-1].strip() and not next_row[-1].strip():
            # Each row ends with a delimiter, and the top line doesn't.
            found = matched(top, samples)
            if found and min(found) > 0:
                return columns_of(top, found, delimiter, ended=True)
        # Written by R, which leaves out the name of the first column.
        top = ["", *top]
    if len(row) != len(top):
        return None
    found = matched(top, samples)
    return columns_of(top, found, delimiter) if found else None


def columns_of(top, found, delimiter, *, ended=False):
    others = [i for i in range(len(top)) if i not in found]
    return dict(
        delimiter=delimiter,
        columns=found,
        labels=[top[i].strip() for i in others],
        others=others,
        ended=ended,
    )


def matched(top, samples):
    """The column of each sample, or None. A sample may have one column only."""
    if len(top) <= len(samples):
        return None
    names, kept = [plain(c) for c in top], None
    for sure, keys in identities(samples):
        at = [i for i, name in enumerate(names) if name in keys]
        found = {keys[names[i]]: i for i in at}
        if len(at) != len(samples) or len(found) != len(samples):
            continue
        columns = [found[s["sample"]] for s in samples]
        if sure:
            return columns
        if kept and kept != columns:
            # Such as “1” for the first title and for the third patient. Nobody can tell.
            return None
        kept = columns
    return kept


def identities(samples):
    """Texts that name each sample of a study, as {text: sample number}.

    The number of a sample and its whole title are made for this, so they come first and are sure.
    """
    names = {name for s in samples for name in s["facts"]}
    texts = [
        lambda s: s["sample"],
        lambda s: s.get("title", ""),
        lambda s: s.get("description", ""),
        *(lambda s, n=n: s["facts"].get(n, "") for n in sorted(names)),
    ]
    for n, text in enumerate(texts):
        keys = {plain(text(s)): s["sample"] for s in samples}
        if len(keys) == len(samples) and all(keys):
            yield n < 2, keys
            # R puts an X before a name that starts with a digit.
            if any(k[0].isdigit() for k in keys):
                yield n < 2, {("x" + k if k[0].isdigit() else k): v for k, v in keys.items()}
    # A title often holds the name of the column between other words.
    parts = [re.split(r"[\s,;:()\[\]|]+", s.get("title", "")) for s in samples]
    parts += [re.split(r"[\s,;:()\[\]|]+", s.get("description", "")) for s in samples]
    for words in (parts[: len(samples)], parts[len(samples) :]):
        for position in (0, -1):
            keys = {
                plain(w[position]): s["sample"] for w, s in zip(words, samples, strict=True) if w
            }
            if len(keys) == len(samples) and all(keys):
                yield False, keys
