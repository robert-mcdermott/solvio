"""Build a local gene-level HPA 26.0 RNA matrix for matching GENCODE IDs and symbols."""

import gzip
import hashlib
import json
import math
import re
from zipfile import ZipFile

from build_references import INPUT, ROOT, SOURCES

SHA256 = "cdedaeaf3cdfc89e22b3891ea24ae2afabc0afd26d8883076121a363608450b6"


def identities(version):
    path = INPUT / f"genes{version}.gz"
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != SOURCES[path.name]:
            raise ValueError(path)
    result = {}
    with gzip.open(path, "rt") as data:
        for line in data:
            if "\tgene\t" not in line or line.startswith("#"):
                continue
            chrom, _, feature, *_, attrs = line.split("\t")
            if feature != "gene" or not re.fullmatch(r"chr(?:[1-9]|1\d|2[0-2]|X|Y)", chrom):
                continue
            fields = dict(re.findall(r'(\w+) "([^"]+)"', attrs))
            if fields["gene_type"] == "protein_coding":
                result.setdefault(fields["gene_name"], set()).add(fields["gene_id"].split(".")[0])
    return result


def main():
    with ZipFile(INPUT / "tissue.zip") as archive:
        raw = archive.read("rna_tissue_consensus.tsv")
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("Unexpected Human Protein Atlas release")
    builds = {"37": identities(19), "38": identities(47)}
    rows = {}
    tissues = set()
    for line in raw.decode().splitlines()[1:]:
        gene, symbol, tissue, value = line.split("\t")
        if (
            not re.fullmatch(r"ENSG[0-9]{11}", gene)
            or not math.isfinite(float(value))
            or float(value) < 0
        ):
            raise ValueError(line)
        row = rows.setdefault((gene, symbol), {})
        if tissue in row:
            raise ValueError("Duplicate tissue measurement")
        row[tissue] = value
        tissues.add(tissue)
    names = sorted(tissues)
    if len(names) != 51:
        raise ValueError(len(names))
    output = ["\t".join(names)]
    for (gene, symbol), profile in sorted(rows.items()):
        keys = [b for b, ids in builds.items() if ids.get(symbol) == {gene}]
        if keys and len(profile) == len(names):
            output.append(
                "\t".join([symbol, gene, ",".join(keys), *(profile[name] for name in names)])
            )
    content = ("\n".join(output) + "\n").encode()
    dest = ROOT / "solvio" / "references"
    dest.mkdir(exist_ok=True)
    (dest / "tissues.bin").write_bytes(gzip.compress(content, mtime=0))
    manifest = {
        "source": "Human Protein Atlas 26.0",
        "sha256": hashlib.sha256(content).hexdigest(),
        "profiles": len(output) - 1,
        "tissues": len(names),
    }
    (dest / "tissues.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(manifest)


if __name__ == "__main__":
    main()
