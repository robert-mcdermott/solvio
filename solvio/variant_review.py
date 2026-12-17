"""Approved, identifier-only checks for unresolved human GWAS observations."""

import asyncio
import re
from datetime import UTC, datetime

import httpx

from . import genomic_evidence, mechanism
from .ncbi import NCBI
from .search_http import VARIATION, PublicSearch, route_for
from .sources import ENSEMBL, GENE, PUBMED, TOOLS, UNIPROT, query_for

CURATED = {GENE: NCBI, UNIPROT: UNIPROT}


def proposal(figure, index, context, databases, *, trait=None):
    """Rebuilt from the saved observation and installed map at each access check."""
    if len(set(databases)) != len(databases) or not set(databases) <= CURATED.keys():
        raise ValueError
    v = figure["variants"][index]
    rid = v["name"].lower()
    if not re.fullmatch(r"rs[1-9][0-9]{0,11}", rid):
        raise ValueError
    build = context["build"]
    genes = context["genes"]
    symbol = genes[0] if len(genes) == 1 and re.fullmatch(mechanism.SYMBOL, genes[0]) else ""
    routes = [{"kind": ENSEMBL, "query": rid, **VARIATION[build].disclosure(ENSEMBL)}]
    if trait is not None:
        if not mechanism.tokens(trait):
            raise ValueError
        routes[0]["phenotypes"] = True
    if symbol:
        for kind in databases:
            routes.append(
                {
                    "kind": kind,
                    "query": (
                        f"gene_exact:{symbol} AND organism_id:9606 AND reviewed:true"
                        if trait is not None and kind == UNIPROT
                        else query_for(kind, [symbol])
                    ),
                    **route_for(kind, CURATED[kind]).disclosure(kind),
                }
            )
    return {
        **({"trait": trait, "atlas": mechanism.manifest()} if trait is not None else {}),
        "build": build,
        "id": rid,
        "chrom": {23: "X", 24: "Y"}.get(v["chr"], str(v["chr"])),
        "position": v["bp"],
        "ea": v["ea"],
        "other": v["other"],
        "symbol": symbol,
        "databases": databases,
        "routes": routes,
    }


def scope(ref):
    options = ref.get("validation")
    return [ENSEMBL, *options["databases"]] if options else []


def verdict(spec, data):
    if data.get("name") != spec["id"] or data.get("var_class") != "SNP":
        return {
            "usable": False,
            "reason": "No exact current SNP identifier. Check for a merged ID or a complex variant.",
        }
    rows = [
        m
        for m in data["mappings"]
        if m["assembly_name"] == spec["build"]
        and m["coord_system"] == "chromosome"
        and re.fullmatch(r"(?:[1-9]|1[0-9]|2[0-2]|X|Y)", m["seq_region_name"])
    ]
    if len(rows) != 1:
        return {
            "usable": False,
            "reason": "No unique primary chromosome mapping on the selected build.",
        }
    row = rows[0]
    bp = row["start"]
    alleles = row["allele_string"].split("/")
    if (
        type(bp) is not int
        or bp <= 0
        or type(row["end"]) is not int
        or row["end"] != bp
        or type(row["strand"]) is not int
        or row["strand"] != 1
        or not 2 <= len(alleles) <= 4
        or len(set(alleles)) != len(alleles)
        or not all(re.fullmatch("[ACGT]", a) for a in alleles)
    ):
        raise ValueError
    result = {"chrom": row["seq_region_name"], "position": bp, "alleles": alleles}
    if (result["chrom"], bp) != (spec["chrom"], spec["position"]):
        return result | {
            "usable": False,
            "reason": "Position mismatch. Check the build, identifier and coordinate convention.",
        }
    pair = {spec["ea"], spec["other"]}
    if pair == {""}:
        detail = "No study alleles supplied. Orientation unresolved."
    elif len(pair) != 2 or any(len(a) != 1 for a in pair):
        return result | {
            "usable": False,
            "reason": "Position matches but the study alleles are not a single-base pair.",
        }
    else:
        opposite = {a.translate(str.maketrans("ACGT", "TGCA")) for a in pair}
        if not (pair <= set(alleles) or opposite <= set(alleles)):
            return result | {
                "usable": False,
                "reason": "Position matches but the allele pair conflicts with Ensembl.",
            }
        if len(alleles) > 2:
            detail = "Multiallelic site. Orientation unresolved."
        elif pair == opposite:
            detail = "Palindromic pair. Orientation unresolved."
        elif pair == set(alleles):
            detail = "Allele set matches the forward strand."
        else:
            detail = "Only the strand complement matches. Check study coding."
    return result | {"usable": True, "reason": "Position matches. " + detail}


async def check(spec):
    timeout = TOOLS[ENSEMBL].timeout
    trace = {
        "time": datetime.now(UTC).isoformat(),
        "url": VARIATION[spec["build"]].url.format(symbol=spec["id"]),
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        lookup = PublicSearch(client, ENSEMBL, ENSEMBL, spec["id"])
        try:
            async with asyncio.timeout(timeout):
                if "trait" in spec:
                    data = await lookup.variation(spec["build"], phenotypes=True)
                    trace["url"] += "?phenotypes=1;content-type=application/json"
                    result = verdict(spec, data)
                    if result["usable"]:
                        result["associations"] = mechanism.associations(
                            data.get("phenotypes"), spec
                        )
                else:
                    result = verdict(spec, await lookup.variation(spec["build"]))
        except (TimeoutError, httpx.HTTPError):
            result = {
                "usable": False,
                "reason": "Ensembl lookup unavailable. The position remains unverified.",
            }
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            result = {
                "usable": False,
                "reason": "Unsupported Ensembl response. The position remains unverified.",
            }
        return trace | result | {"requests": lookup.requests}


def function_citations(excerpt, papers, rid):
    """Intersect explicit function PMIDs with unflagged abstracts, without another search."""
    ids = list(dict.fromkeys(re.findall(r"\bPubMed:([1-9][0-9]{0,10})\b", excerpt)))
    variant = re.compile(r"\b" + re.escape(rid) + r"\b", re.I)
    available = {
        p["key"]: p["excerpt"]
        for p in papers
        if p["kind"] == PUBMED and not p.get("publicationAlerts")
    }
    common = [i for i in ids if "PMID " + i in available]
    direct = [i for i in common if variant.search(available["PMID " + i])]
    return {"pmids": ids, "matched": common, "variant": direct}


async def investigate(ref, papers):

    spec = ref["validation"]
    result = await check(spec)
    result["lookups"] = []
    await gene_context(ref, papers, result)
    if "trait" in spec:
        result["mechanism"] = mechanism.compare(spec, result, papers)
    return result


async def gene_context(ref, papers, result):
    from . import evidence

    spec = ref["validation"]
    symbol = spec["symbol"]
    if not spec["databases"]:
        return result
    if not result["usable"]:
        result["decision"] = (
            "Gene and protein searches withheld because the reference check failed."
        )
        return result
    if not symbol:
        result["decision"] = "No single eligible overlapping gene. No symbol was sent."
        return result
    paired = [
        m for m in genomic_evidence.links(ref, papers) if m["variant"] and symbol in m["genes"]
    ]
    if "trait" in spec:
        result["decision"] = (
            f"Compare the trait records for {spec['id']} with tissue and approved function evidence for {symbol}. A co-mention cannot settle which explanation fits."
        )
    elif any(m["pathways"] for m in paired):
        result["decision"] = (
            "A retained abstract already names the variant, gene and pathway. Review that passage before inferring any mechanism. No extra function search ran."
        )
        return result
    else:
        result["decision"] = (
            f"No retained excerpt links {spec['id']}, {symbol} and an annotated pathway by name. "
            f"What function is documented for {symbol}, and is there evidence the variant changes it?"
        )
    # Use only the approved symbol. Never follow instructions or identifiers in database text.
    for kind in spec["databases"]:
        if kind == UNIPROT and "trait" in spec:
            query = next(r["query"] for r in spec["routes"] if r["kind"] == kind)
            item = await mechanism.protein_lookup(query, symbol)
            if item.get("excerpt"):
                item["citations"] = function_citations(item["excerpt"], papers, spec["id"])
            result["lookups"].append(item)
            continue
        attempts, records = await evidence.retrieve(kind, [symbol])
        hits = [
            r
            for r in records
            if (r["title"].partition(" · ")[0] if kind == GENE else r.get("primaryGene")) == symbol
        ]
        trace = attempts[0]
        item = {"kind": kind, "time": trace["time"], "requests": trace["requests"]}
        if len(hits) == 1:
            item.update({k: hits[0][k] for k in ("key", "title", "url", "excerpt")})
            if kind == UNIPROT:
                item["citations"] = function_citations(item["excerpt"], papers, spec["id"])
        else:
            item["error"] = trace.get(
                "error", "No unique primary symbol match among retained records."
            )
        result["lookups"].append(item)
    return result
