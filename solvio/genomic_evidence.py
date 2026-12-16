"""Local, versioned genomic context for a single researcher-approved selection."""

import gzip
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from .sources import PUBMED

ASSETS = Path(__file__).resolve().parents[1] / "frontend/src/references"
LIMIT = 40
GUIDANCE = """
The local annotationContext is positional context, not a citation. The uploaded
rsID and coordinates are user-supplied. Only referenceCheck, when present,
describes external validation. If annotationContext is absent, withhold all
positional interpretation. Never treat a coordinate check as verification of an effect. Explain which
papers actually mention the selected variant and trait. Check whether a passage
also discusses an overlapping gene or pathway. Keep these connections separate
from direct evidence for the association. Report unresolved links explicitly.
Never infer mechanism, activation, causal genes or replication from co-mentions.
"""


@lru_cache(maxsize=3)
def reference(key):
    if key not in ("GRCh37", "GRCh38", "pathways"):
        raise ValueError
    manifest = json.loads((ASSETS / "manifest.json").read_text())[key]
    raw = gzip.decompress((ASSETS / f"{key}.bin").read_bytes())
    if hashlib.sha256(raw).hexdigest() != manifest["sha256"]:
        raise ValueError("Reference checksum mismatch")
    rows = [line.split("\t") for line in raw.decode().splitlines()]
    if key == "pathways":
        entries = [(name, stable, frozenset(members)) for name, stable, *members in rows]
    else:
        entries = [
            (symbol, chrom, int(start), int(end))
            for symbol, chrom, start, end, build in rows[1:]
            if build == key
        ]
    if len(entries) != manifest["count"]:
        raise ValueError
    return manifest, entries


def annotate(figure, index):
    if figure.get("kind") != "association":
        raise ValueError
    variant = figure["variants"][index]
    if not re.fullmatch(r"rs[1-9][0-9]{0,11}", variant["name"], re.I):
        raise ValueError
    build = figure["build"]
    chrom = {23: "X", 24: "Y"}.get(variant["chr"], str(variant["chr"]))
    bp = variant["bp"]
    genome, spans = reference(build)
    pathways, sets = reference("pathways")
    genes = sorted(g for g, c, start, end in spans if c == chrom and start <= bp <= end)
    matches = []
    for label, stable, members in sets:
        if overlap := members.intersection(genes):
            matches.append(
                {"id": stable, "name": label.split(" · ", 1)[1], "genes": sorted(overlap)}
            )
    matches.sort(key=lambda row: row["id"])
    return {
        "build": build,
        "map": genome,
        "library": pathways,
        "genes": genes,
        "total": len(matches),
        "pathways": matches[:LIMIT],
    }


def links(ref, records):
    """Literal excerpt matches only. Never promote these into citation verdicts."""
    context = ref["genomic"]
    symbols = context["genes"]
    variant = re.compile(r"\b" + re.escape(ref["observation"]["label"]) + r"\b", re.I)
    genes = {g: re.compile(r"(?<![\w-])" + re.escape(g) + r"(?![\w-])") for g in symbols}
    sets = {
        p["id"]: re.compile(
            r"(?<!\w)(?:" + re.escape(p["id"]) + "|" + re.escape(p["name"]) + r")(?!\w)", re.I
        )
        for p in context["pathways"]
    }
    for n, record in enumerate(records, 1):
        if record["kind"] != PUBMED or record.get("publicationAlerts"):
            continue
        text = record["excerpt"]
        ids = [key for key, pattern in sets.items() if pattern.search(text)]
        names = [gene for gene, pattern in genes.items() if pattern.search(text)]
        direct = bool(variant.search(text))
        if direct or ids or names:
            yield {"source": n, "variant": direct, "genes": names, "pathways": ids}
