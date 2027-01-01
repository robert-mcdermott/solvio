"""Turn the values of a GEO study into one plain table. Runs as a program of its own.

It reads files that were copied from NCBI and writes one compressed CSV file: a row for each probe
or gene and a column for each sample. The digits stay exactly as they are. Every value is checked
to be a number or a blank, and every sample to have values. The gene names come from a list of
NCBI or of the chip's maker. Rows are read one by one, so a large study needs little memory.
"""

import csv
import errno
import gzip
import hashlib
import io
import json
import math
import os
import re
import sys
import zlib

CHUNK = 1 << 20
MAX_LINE = 1 << 27
MAX_ROWS = 5_000_000
MAX_GENES = 3_000_000
# The share of its probes that a list of genes has to name.
FEW = 0.05
NUMBERS = re.compile(rb"[-+0-9.eE]*(?:\t[-+0-9.eE]*)*")
MISSING = {b"", b"na", b"n/a", b"nan", b"-nan", b"null", b"none", b"#n/a", b"-", b"--"}
START, END = b"!series_matrix_table_begin", b"!series_matrix_table_end"
ENSEMBL = re.compile(r"ENSG\d{11}")
GENE_LIST_START, GENE_LIST_END = b"!platform_table_begin", b"!platform_table_end"


class Damaged(ValueError):
    pass


def lines(path, *, most, cut=False):
    """The lines of a plain or packed file. A packed one must be whole unless cut is set."""
    with open(path, "rb") as source:
        packed = source.read(2) == b"\x1f\x8b"
        source.seek(0)
        reader = zlib.decompressobj(31) if packed else None
        rest, total = b"", 0
        while data := source.read(CHUNK):
            while data:
                if not packed:
                    text, data = data, b""
                else:
                    if reader.eof:
                        # Several packed files can follow each other in one.
                        reader = zlib.decompressobj(31)
                    try:
                        text = reader.decompress(data, 8 * CHUNK)
                    except zlib.error:
                        raise Damaged("damaged") from None
                    data = reader.unconsumed_tail or reader.unused_data
                    if reader.eof and not data.strip(b"\0"):
                        data = b""
                total += len(text)
                if total > most:
                    raise Damaged("large")
                parts = (rest + text).split(b"\n")
                rest = parts.pop()
                if len(rest) > MAX_LINE:
                    raise Damaged("damaged")
                yield from parts
        if packed and not cut and not reader.eof:
            raise Damaged("short")
        if rest:
            yield rest


def clean(cell):
    cell = cell.strip()
    return cell[1:-1].strip() if len(cell) > 1 and cell[:1] == cell[-1:] == b'"' else cell


def text(cell):
    return clean(cell).decode("utf-8", "replace")


# Gene names


def symbols(cell):
    """One or several gene symbols of a probe, in one form."""
    found = [s.strip() for s in re.split(r"\s*(?:///|//|[|;,])\s*", cell)]
    return "; ".join(dict.fromkeys(s for s in found if s and s != "---" and " " not in s))


def assigned(cell):
    """Symbols from a column such as 'NR_046018 // DDX11L1 // DEAD/H box helicase ...'."""
    found = [part.split(" // ") for part in cell.split(" /// ")]
    return "; ".join(dict.fromkeys(p[1].strip() for p in found if len(p) > 2 and p[1] != "---"))


DESCRIBED = re.compile(
    r"\(([A-Za-z0-9][A-Za-z0-9.-]{0,20})\), "
    r"(?:mRNA|transcript variant|(?:long |small |anti)?\w*-?coding RNA|microRNA|ncRNA|\w+ RNA)"
)


def described(cell):
    return "; ".join(dict.fromkeys(DESCRIBED.findall(cell)))


def key(label):
    return re.sub(r"[^a-z0-9]", "", label.casefold())


SYMBOL = ("genesymbol", "symbol", "genesymbols", "ilmngene", "genesym", "hugosymbol", "hgncsymbol")
ENTREZ = ("entrezgeneid", "entrezgene", "entrezid", "geneid", "entrez", "locuslinkid", "gene")
ENSEMBLS = ("ensemblgeneid", "ensemblid", "ensembl", "ensemblgene", "ensg")


def human_genes(path):
    """NCBI's list of human genes: symbols by NCBI number and by Ensembl number."""
    entrez, ensembl = {}, {}
    if path:
        rows = lines(path, most=1 << 30)
        head = [text(c) for c in next(rows, b"").split(b"\t")]
        try:
            number, symbol, other = (head.index(n) for n in ("GeneID", "Symbol", "EnsemblGeneID"))
        except ValueError:
            raise Damaged("genes") from None
        for row in rows:
            cells = row.split(b"\t")
            if len(cells) > max(number, symbol, other):
                name = text(cells[symbol])
                entrez[text(cells[number])] = name
                if found := text(cells[other]):
                    ensembl.setdefault(found, name)
    return entrez, ensembl


def chip_genes(path, entrez, ensembl):
    """The genes of each probe from the list of a chip, and the column that names them."""
    rows = lines(path, most=4 << 30, cut=True)
    for row in rows:
        if row.startswith(GENE_LIST_START):
            break
    head = [text(c) for c in next(rows, b"").split(b"\t")]
    keys = [key(h) for h in head]
    if not keys or keys[0] != "id":
        return {}, ""
    ways = [(n, symbols) for name in SYMBOL for n, k in enumerate(keys) if k == name]
    ways += [(n, assigned) for n, k in enumerate(keys) if k == "geneassignment"]
    ways += [(n, by_number(entrez)) for name in ENTREZ for n, k in enumerate(keys) if k == name]
    ways += [(n, by_ensembl(ensembl)) for name in ENSEMBLS for n, k in enumerate(keys) if k == name]
    ways += [
        (n, described)
        for n, k in enumerate(keys)
        if k in ("mrnaassignment", "spotid", "spotid1", "description")
    ]
    # “Gene” is the number of a gene in one list and its symbol in another.
    ways += [(n, by_symbol(entrez)) for n, k in enumerate(keys) if k in ("gene", "geneid")]
    # Yeast and other small genomes name a gene by its reading frame.
    ways += [(n, symbols) for n, k in enumerate(keys) if k == "orf"]
    found = [{} for _ in ways]
    probes = 0
    for count, row in enumerate(rows):
        if row.startswith(GENE_LIST_END) or count > MAX_GENES:
            break
        cells = row.split(b"\t")
        name = text(cells[0])
        probes += 1
        for (n, read), names in zip(ways, found, strict=True):
            if n < len(cells) and cells[n] and (gene := read(text(cells[n]))):
                names[name] = gene
    if not found:
        return {}, ""
    # The first way that names nearly as many probes as the best one.
    best = max(map(len, found))
    if best < FEW * probes:
        # A few names that a text happens to hold would look like a complete list.
        return {}, ""
    chosen = next(i for i, names in enumerate(found) if len(names) >= 0.8 * best)
    return found[chosen], head[ways[chosen][0]] if best else ""


def by_number(entrez):
    def read(cell):
        if re.search(r"[^\d\s/|;,.-]", cell):
            # The digits of TP53 are no gene number.
            return ""
        found = [entrez.get(n) for n in re.split(r"\D+", cell) if n]
        return "; ".join(dict.fromkeys(filter(None, found)))

    return read


def by_symbol(entrez):
    known = set(entrez.values())

    def read(cell):
        found = [s for s in symbols(cell).split("; ") if s in known or not known]
        return "; ".join(s for s in found if re.search(r"[^\W\d]", s))

    return read


def by_ensembl(ensembl):
    def read(cell):
        return "; ".join(dict.fromkeys(filter(None, map(ensembl.get, ENSEMBL.findall(cell)))))

    return read


class Names:
    """Finds the gene of a row. The way is chosen from the first rows of the table."""

    def __init__(self, spec):
        self.entrez, self.ensembl, self.known, self.column = {}, {}, {}, ""
        # The values are complete without gene names, so a damaged list doesn't stop the study.
        self.trouble = False
        try:
            self.entrez, self.ensembl = human_genes(spec.get("human"))
            if spec.get("genes"):
                self.known, self.column = chip_genes(spec["genes"], self.entrez, self.ensembl)
        except Damaged:
            self.trouble = True
        self.kind = spec["kind"]
        self.way = None

    def choose(self, ids):
        """Pick the list that knows most of these rows. Without one, the next rows decide."""
        everyone = set(self.entrez.values())
        ways = {
            "chip": lambda name: self.known.get(name, ""),
            "ensembl": lambda name: self.by_id(name),
            "same": lambda name: name if name in everyone else "",
        }
        if self.kind == "counts":
            ways = {"number": lambda name: self.entrez.get(name, "")}
        score = {way: sum(1 for name in ids if find(name)) for way, find in ways.items()}
        best = max(score, key=score.get)
        self.way = best if score[best] else None
        self.find = ways[best]

    def by_id(self, name):
        found = ENSEMBL.match(name)
        return self.ensembl.get(found[0], "") if found else ""


# Values


def matrix(spec):
    rows = lines(spec["values"], most=spec["most"])
    for row in rows:
        if row.startswith(START):
            break
    else:
        raise Damaged("damaged")
    head = [text(c) for c in next(rows, b"").rstrip(b"\r").split(b"\t")]
    # Usually "ID_REF", but some studies name their rows in another way, such as "TAG".
    if len(head) < 2:
        raise Damaged("damaged")

    def body():
        for row in rows:
            if row.startswith(END):
                return
            if row.strip():
                yield row.rstrip(b"\r")
        raise Damaged("short")

    return head[1:], simple(body())


def counts(spec):
    rows = lines(spec["values"], most=spec["most"])
    head = [text(c) for c in next(rows, b"").rstrip(b"\r").split(b"\t")]
    if head[:1] != ["GeneID"]:
        raise Damaged("damaged")
    return head[1:], simple(row.rstrip(b"\r") for row in rows if row.strip())


def simple(rows):
    """Each row as its name and the rest of the line, which has the values only."""
    for row in rows:
        name, _, rest = row.partition(b"\t")
        yield text(name), "", rest


def authors(spec):
    """A table of the authors, with the columns that belong to the samples."""
    plan = spec["layout"]
    delimiter = plan["delimiter"].encode()
    wanted, others = plan["columns"], plan["others"]
    width = len(wanted) + len(others)
    rows = lines(spec["values"], most=spec["most"])
    next(rows, None)
    # A column with gene symbols beside the one with the names of the rows.
    symbol = next(
        (i for i, label in zip(others, plan["labels"], strict=True) if key(label) in SYMBOL), None
    )
    first, ended = others[0], plan.get("ended")

    def body():
        for row in rows:
            row = row.rstrip(b"\r")
            if not row.strip():
                continue
            if b'"' in row:
                said = csv.reader(
                    io.StringIO(row.decode("utf-8", "replace")), delimiter=plan["delimiter"]
                )
                cells = [c.encode() for c in next(said, [])]
            else:
                cells = row.split(delimiter)
            if ended and not cells.pop().strip():
                # Nothing follows the delimiter at the end of the row.
                pass
            elif ended:
                raise Damaged("layout")
            if len(cells) != width:
                raise Damaged("layout")
            gene = symbols(text(cells[symbol])) if symbol is not None and symbol != first else ""
            yield text(cells[first]), gene, b"\t".join(cells[i] for i in wanted)

    return spec["samples"], body()


READ = {"matrix": matrix, "counts": counts, "authors": authors}


def numbers(rest, width):
    """The values of a row as text and as numbers. A blank stands for a missing value."""
    cells = rest.split(b"\t")
    if len(cells) != width:
        raise Damaged("damaged")
    if NUMBERS.fullmatch(rest) and all(cells):
        try:
            return rest, list(map(float, cells)), 0
        except ValueError:
            pass
    out, found, blank = [], [], 0
    for cell in cells:
        cell = clean(cell)
        if cell.lower() in MISSING:
            out.append(b"")
            blank += 1
            continue
        try:
            if b"_" in cell:
                raise ValueError
            found.append(float(cell))
        except ValueError:
            raise Damaged("words") from None
        out.append(cell)
    return b"\t".join(out), found, blank


class Counted:
    """Writes to a file and keeps its size and checksum."""

    def __init__(self, path):
        self.file = os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb")
        self.sha, self.size = hashlib.sha256(), 0

    def write(self, data):
        self.sha.update(data)
        self.size += len(data)
        return self.file.write(data)

    def flush(self):
        self.file.flush()


def quoted(value):
    return '"' + value.replace('"', '""') + '"' if re.search(r'[",\r\n]', value) else value


def convert(spec):
    names = Names(spec)
    head, rows = READ[spec["kind"]](spec)
    width, expected = len(head), spec["samples"]
    if len(set(head)) != width or not set(head) <= set(expected) or not head:
        raise Damaged("samples")
    # Columns whose samples have had no value so far.
    empty = set(range(width))
    out = Counted(spec["out"])
    total = blank = named = infinite = 0
    low, high, whole = float("inf"), float("-inf"), True
    waiting = []
    first = "gene_id" if spec["kind"] != "matrix" else "probe"
    # Without a date and a name the same study always gives the same file.
    with gzip.GzipFile("", "wb", 5, out, 0) as packed:
        packed.write((",".join([first, "gene", *head]) + "\n").encode())

        def write(row):
            nonlocal total, blank, named, infinite, low, high, whole
            name, gene, rest = row
            if not name:
                name = f"row {total + 1}"
            gene = gene or names.find(name)
            raw, found, missing = numbers(rest, width)
            if found and not (math.isfinite(min(found)) and math.isfinite(max(found))):
                # R writes the logarithm of zero as -Inf.
                infinite += len(found)
                found = [n for n in found if math.isfinite(n)]
                infinite -= len(found)
            if found:
                low, high = min(low, min(found)), max(high, max(found))
            if whole and (b"." in raw or b"e" in raw or b"E" in raw):
                whole = all(n.is_integer() for n in found)
            if empty:
                cells = raw.split(b"\t")
                empty.difference_update([i for i in empty if cells[i]])
            blank += missing
            named += bool(gene)
            total += 1
            if total > MAX_ROWS:
                raise Damaged("large")
            packed.write(
                f"{quoted(name)},{quoted(gene)},".encode() + raw.replace(b"\t", b",") + b"\n"
            )

        def decide():
            names.choose([r[0] for r in waiting])
            for held in waiting:
                write(held)
            waiting.clear()

        for row in rows:
            if names.way is None:
                # A chip can start with thousands of controls, which no list names.
                waiting.append(row)
                if len(waiting) == 400:
                    decide()
                continue
            write(row)
        if waiting:
            decide()
    out.flush()
    os.fsync(out.file.fileno())
    out.file.close()
    if not total or low > high:
        raise Damaged("empty")
    lacking = [s for s in expected if s not in head] + [head[i] for i in sorted(empty)]
    return {
        "rows": total,
        "first": first,
        "blank": blank,
        "infinite": infinite,
        "named": named,
        "names": names.way or "",
        "column": names.column if names.way == "chip" else "",
        "trouble": names.trouble,
        "low": low,
        "high": high,
        "whole": whole,
        "lacking": lacking,
        "columns": head,
        "size": out.size,
        "sha256": out.sha.hexdigest(),
    }


def main():
    try:
        said = convert(json.load(sys.stdin))
    except Damaged as exc:
        said = {"error": str(exc)}
    except OSError as exc:
        if exc.errno != errno.ENOSPC:
            raise
        said = {"error": "disk"}
    json.dump(said, sys.stdout)


if __name__ == "__main__":
    main()
