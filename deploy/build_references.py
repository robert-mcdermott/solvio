"""Recreate Solvio's versioned offline, human gene-level reference files."""

import gzip
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "output/references"
OUTPUT = ROOT / "frontend/src/references"
SOURCES = {
    "genes19.gz": "9909e8123a40eca090c3f8e501633f7cc65cd6c4adb83b95009745eca3564d70",
    "genes47.gz": "df11938c66d2b39f8ebbdb5f1720919321f9cf9d58f02b019753f6a24ca3db24",
    "pathways.zip": "6056fcd95dc8f09740c8bb64c2765bea1386ce91b9b19cd10bcd45d30451805c",
}


def genes(build, version):
    lengths = json.loads((ROOT / "solvio/chromosome_lengths.json").read_text())[build]
    candidates = []
    with gzip.open(INPUT / f"genes{version}.gz", "rt") as data:
        for line in data:
            if line.startswith("#"):
                continue
            chromosome, _, feature, start, end, _, _, _, attributes = line.rstrip().split("\t")
            if feature != "gene" or not re.fullmatch(r"chr(?:[1-9]|1\d|2[0-2]|X|Y)", chromosome):
                continue
            fields = dict(re.findall(r'(\w+) "([^"]+)"', attributes))
            symbol = fields["gene_name"]
            if fields["gene_type"] != "protein_coding" or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", symbol
            ):
                continue
            chrom = chromosome[3:]
            if (
                not 1
                <= int(start)
                <= int(end)
                <= lengths[int({"X": "23", "Y": "24"}.get(chrom, chrom)) - 1]
            ):
                raise ValueError((symbol, build))
            candidates.append((symbol, chrom, start, end, build))
    counts = Counter(row[0] for row in candidates)
    # Avoid assigning an ambiguous symbol to an arbitrary locus.
    return [row for row in candidates if counts[row[0]] == 1]


def pathways(symbols):
    with ZipFile(INPUT / "pathways.zip") as archive:
        rows = archive.read("ReactomePathways.gmt").decode().splitlines()
    for row in rows:
        name, stable, *members = row.split("\t")
        ids = sorted(symbols.intersection(members))
        if ids and re.fullmatch(r"R-HSA-\d+", stable):
            yield (stable + " · " + name, stable, *ids)


def write(key, release, rows, header=""):
    raw = (header + "".join("\t".join(row) + "\n" for row in rows)).encode()
    (OUTPUT / f"{key}.bin").write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    return {"source": release, "count": len(rows), "sha256": hashlib.sha256(raw).hexdigest()}


def main():
    for name, digest in SOURCES.items():
        with (INPUT / name).open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != digest:
                raise ValueError(f"Unexpected input for {name}")
    OUTPUT.mkdir(exist_ok=True)
    symbols = set()
    manifest = {}
    for build, version in (("GRCh37", 19), ("GRCh38", 47)):
        rows = genes(build, version)
        symbols.update(row[0] for row in rows)
        manifest[build] = write(
            build, f"GENCODE v{version}", rows, "gene\tchromosome\tstart\tend\tbuild\n"
        )
    manifest["pathways"] = write("pathways", "Reactome v98", list(pathways(symbols)))
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
