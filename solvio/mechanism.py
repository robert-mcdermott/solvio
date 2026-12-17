"""Evidence scope and competing explanations for one approved public human rsID."""

import asyncio
import gzip
import hashlib
import json
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import httpx

from .search_http import PublicSearch
from .sources import PUBMED, TOOLS, UNIPROT, annotation, plain

ROOT = Path(__file__).with_name("references")


@lru_cache(maxsize=1)
def manifest():
    return json.loads((ROOT / "tissues.json").read_text())


CATALOG = "NHGRI-EBI GWAS catalog"
SYMBOL = r"[A-Za-z][A-Za-z0-9-]{0,44}"


@lru_cache(maxsize=1)
def atlas():
    info = manifest()
    raw = gzip.decompress((ROOT / "tissues.bin").read_bytes())
    if hashlib.sha256(raw).hexdigest() != info["sha256"]:
        raise ValueError("Tissue reference checksum mismatch")
    header, *lines = raw.decode().splitlines()
    tissues = header.split("\t")
    if len(tissues) != info["tissues"] or len(lines) != info["profiles"]:
        raise ValueError
    index = {}
    for line in lines:
        symbol, gene, builds, values = line.split("\t", 3)
        for build in builds.split(","):
            index[("GRCh" + build, symbol)] = gene, values
    return tissues, index


def expression(spec):
    try:
        tissues, index = atlas()
        key = spec["build"], spec["symbol"]
        if key not in index:
            return {"error": "No complete tissue profile with the same gene ID and symbol."}
        gene, values = index[key]
        rows = [
            {"name": t, "ntpm": float(v)} for t, v in zip(tissues, values.split("\t"), strict=True)
        ]
        rows.sort(key=lambda r: (-r["ntpm"], r["name"]))
        return {
            "gene": gene,
            "rows": rows,
            "citation": f"Human Protein Atlas · https://v26.proteinatlas.org/{gene}/tissue · Uhlén et al. (2015), PMID 25613900 · https://creativecommons.org/licenses/by/4.0/",
        }
    except (OSError, EOFError, ValueError):
        return {"error": "The local tissue reference could not be verified."}


def tokens(text):
    return re.findall(r"[^\W_]+", text.casefold())


def associations(data, spec):
    """Only single-variant Catalog records. Label matching is deliberately lexical."""
    if not isinstance(data, list):
        return {"error": "Ensembl returned no usable phenotype list."}
    topic = tokens(spec["trait"])
    rows = {}
    for row in data:
        if (
            not isinstance(row, dict)
            or row.get("source") != CATALOG
            or row.get("variants") != spec["id"]
        ):
            continue
        label = row.get("trait")
        study = row.get("study")
        if (
            not isinstance(label, str)
            or not 1 <= len(label) <= 240
            or not isinstance(study, str)
            or not re.fullmatch(r"PMID:[1-9][0-9]{0,10}", study)
        ):
            continue
        label = plain(label)
        words = tokens(label)
        if not words:
            continue
        level = (
            "exact"
            if topic == words
            else "partial"
            if topic and set(topic) <= set(words)
            else "other"
        )
        pmid = study[5:]
        p = row.get("pvalue")
        if (
            type(p) not in (int, float, str)
            or len(str(p)) > 32
            or not re.fullmatch(r"\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", str(p))
            or not 0 < float(p) <= 1
        ):
            continue
        rows[(level, label.casefold(), pmid, str(p))] = {
            "trait": label,
            "match": level,
            "pmid": pmid,
            "p": str(p),
        }
    ordered = sorted(
        rows.values(),
        key=lambda r: (
            ("exact", "partial", "other").index(r["match"]),
            r["trait"].casefold(),
            int(r["pmid"]),
            r["p"],
        ),
    )
    return {"total": len(ordered), "rows": ordered[:12]}


def interactions(protein):
    """Keep only explicit same-organism partners of this exact protein."""
    pairs = {}
    for comment in protein.get("comments", []):
        if comment.get("commentType") != "INTERACTION":
            continue
        for row in comment.get("interactions", []):
            if not isinstance(row, dict) or row.get("organismDiffer") is not False:
                continue
            first, second = row.get("interactantOne"), row.get("interactantTwo")
            if (
                not isinstance(first, dict)
                or not isinstance(second, dict)
                or first.get("uniProtKBAccession") != protein["primaryAccession"]
            ):
                continue
            acc = second.get("uniProtKBAccession")
            symbol = second.get("geneName")
            n = row.get("numberOfExperiments")
            if (
                isinstance(acc, str)
                and re.fullmatch("[A-Z0-9]{6,10}", acc)
                and acc != protein["primaryAccession"]
                and isinstance(symbol, str)
                and re.fullmatch(SYMBOL, symbol)
                and type(n) is int
                and n > 0
            ):
                pairs[(symbol, acc)] = max(n, pairs.get((symbol, acc), 0))
    ordered = sorted(pairs, key=lambda k: (-pairs[k], k))
    return {
        "total": len(pairs),
        "rows": [
            {"symbol": s, "accession": a, "experiments": pairs[(s, a)]} for s, a in ordered[:12]
        ],
    }


async def protein_lookup(query, symbol):
    """Use the same approved UniProt request for function and interaction fields."""
    timeout = TOOLS[UNIPROT].timeout
    item = {"kind": UNIPROT, "time": datetime.now(UTC).isoformat()}
    async with httpx.AsyncClient(timeout=timeout) as client:
        lookup = PublicSearch(client, UNIPROT, UNIPROT, query)
        try:
            async with asyncio.timeout(timeout):
                response = await lookup.protein_context()
            hits = []
            for row in response["results"][: lookup.limit]:
                if (
                    row["organism"]["taxonId"] != 9606
                    or row["entryType"] != "UniProtKB reviewed (Swiss-Prot)"
                ):
                    continue
                _, entries = annotation(UNIPROT, {"results": [row]}, 1)
                if entries and entries[0].get("primaryGene") == symbol:
                    hits.append((row, entries[0]))
            if len(hits) != 1:
                item["error"] = (
                    "No unique reviewed human primary symbol match among retained records."
                )
            else:
                row, entry = hits[0]
                item.update({k: entry[k] for k in ("key", "title", "url", "excerpt")})
                item["interactions"] = interactions(row)
        except (TimeoutError, httpx.HTTPError):
            item["error"] = "UniProt unavailable."
        except (TypeError, ValueError, KeyError, IndexError, AttributeError, RecursionError):
            item["error"] = "Unsupported UniProt response."
    return item | {"requests": lookup.requests}


def passages(abstracts, spec, pattern, *, require_gene=False):
    """Literal same-sentence leads are neither verdicts nor cause to promote a grade."""
    rid = re.compile(r"\b" + re.escape(spec["id"]) + r"\b", re.I)
    gene = re.compile(r"(?<![\w-])" + re.escape(spec["symbol"]) + r"(?![\w-])")
    terms = re.compile(pattern, re.I)
    phrase = " " + " ".join(tokens(spec["trait"])) + " "
    leads = []
    for key, text in abstracts.items():
        if not re.fullmatch(r"PMID [1-9][0-9]{0,10}", key):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            if (
                len(sentence) > 600
                or not rid.search(sentence)
                or not terms.search(sentence)
                or (require_gene and not gene.search(sentence))
            ):
                continue
            leads.append(
                {
                    "pmid": key[5:],
                    "passage": sentence,
                    "traitMention": phrase in " " + " ".join(tokens(text)) + " ",
                }
            )
            break
    # Prefer the requested endpoint, preserving retrieval order within each group.
    return sorted(leads, key=lambda lead: not lead["traitMention"])[:2]


def compare(spec, check, papers):
    """Grade evidence for each link, never estimate a probability of causality."""
    rid = spec["id"]
    gene = spec["symbol"]
    result = {"trait": spec["trait"], "grades": [], "hypotheses": []}

    def grade(link, level, basis):
        result["grades"].append({"link": link, "level": level, "basis": basis})

    def hypothesis(title, basis, test, leads=None):
        result["hypotheses"].append(
            {"title": title, "basis": basis, "test": test, "leads": leads or []}
        )

    if not check["usable"]:
        grade("Variant identity", "Withheld", check["reason"])
        return result
    studies = check.pop("associations")
    result["associations"] = studies
    alerts = {r["key"] for r in papers if r.get("publicationAlerts")}
    abstracts = {
        r["key"]: r["excerpt"] for r in papers if r["kind"] == PUBMED and r["key"] not in alerts
    }
    variant = re.compile(r"\b" + re.escape(rid) + r"\b", re.I)
    for row in studies.get("rows", []):
        key = "PMID " + row["pmid"]
        if key in alerts:
            row["alert"] = True
        elif variant.search(abstracts.get(key, "")):
            row["mentioned"] = True
    eligible = [r for r in studies.get("rows", []) if not r.get("alert")]
    exact = [r for r in eligible if r["match"] == "exact"]
    related = [r for r in eligible if r["match"] == "partial"]
    if exact:
        grade(
            "Variant and trait",
            "Catalog record",
            f"{len({r['pmid'] for r in exact})} distinct publication IDs with the exact normalized trait label. Cohort independence and effect coding remain unchecked.",
        )
    elif related:
        grade(
            "Variant and trait",
            "Related label",
            "The search words occur in a longer or reordered trait label. Confirm the phenotype before interpreting it.",
        )
    else:
        grade(
            "Variant and trait",
            "Unresolved",
            studies.get(
                "error",
                "No eligible label match in the displayed records. Synonyms and unindexed studies may be missed.",
            ),
        )
    if not gene:
        grade(
            "Gene assignment",
            "Withheld",
            "No single eligible overlapping symbol. Tissue and interaction hypotheses require a gene assignment.",
        )
        return result
    tissue = expression(spec)
    result["expression"] = tissue
    top = tissue.get("rows", [None])[0]
    if top and top["ntpm"] > 0:
        basis = f"The highest listed consensus RNA value for {gene} is {top['ntpm']:g} nTPM in {top['name']}. Bulk tissue expression cannot establish a variant effect."
        grade("Tissue RNA", "Context only", basis)
        hypothesis(
            f"Expression of {gene} could mediate the association",
            basis,
            "Look for a shared fine-mapped signal in a relevant tissue expression study and a compatible effect allele. Distinct signals would weaken this explanation.",
            passages(
                abstracts, spec, r"\b(?:expression|transcription|eQTLs?|mRNA)\b", require_gene=True
            ),
        )
    else:
        grade(
            "Tissue RNA",
            "Unresolved",
            tissue.get("error", "No positive consensus RNA value in this panel."),
        )
    protein = next((hit for hit in check["lookups"] if hit["kind"] == UNIPROT), None)
    if protein:
        pairs = protein.get("interactions", {}).get("rows", [])
        if pairs:
            for pair in pairs:
                partner = re.compile(r"(?<![\w-])" + re.escape(pair["symbol"]) + r"(?![\w-])")
                pair["pmids"] = [
                    key[5:]
                    for key, text in abstracts.items()
                    if variant.search(text) and partner.search(text)
                ]
            lead = next((pair for pair in pairs if pair["pmids"]), pairs[0])
            basis = f"UniProt lists {gene} and {lead['symbol']} as interaction partners. An interaction record does not show that {rid} changes the interaction."
            grade("Protein interaction", "Context only", basis)
            hypothesis(
                f"A protein interaction involving {gene} could contribute",
                basis,
                "Check published allele-specific protein or interaction evidence in relevant cells. A general interaction without a variant comparison cannot distinguish this explanation.",
                passages(
                    abstracts,
                    spec,
                    r"\b(?:interact(?:s|ion|ions)?|binding|binds)\b",
                    require_gene=True,
                ),
            )
        else:
            grade(
                "Protein interaction",
                "Unresolved",
                protein.get("error", "No eligible same-organism partner in the reviewed entry."),
            )
    else:
        grade("Protein interaction", "Not requested", "UniProt was outside the approved scope.")
    hypothesis(
        "The marker could tag a different causal signal",
        f"Overlap with {gene} is positional. A linked variant or a different gene could explain the reported signal.",
        "Compare ancestry-matched linkage, conditional analyses and credible sets. An independent signal after conditioning would argue against simple tagging.",
        passages(
            abstracts,
            spec,
            r"\b(?:linkage disequilibrium|haplotypes?|fine[- ]mapping|conditional analysis|credible sets?)\b",
        ),
    )
    if not exact:
        hypothesis(
            "The apparent trait link may reflect phenotype differences",
            "The displayed records do not establish an exact trait match.",
            "Check the original outcome definitions and seek independent studies using the same endpoint.",
        )
    return result
