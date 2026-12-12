"""Public, read-only scientific sources. Network destinations and link formats are fixed."""

import asyncio
import os
import re
from dataclasses import dataclass
from html import unescape
from time import monotonic
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

PMC = "PubMed Central"
PUBMED = "PubMed"
TRIALS = "ClinicalTrials.gov"
ALEX = "OpenAlex"
SEMANTIC = "Semantic Scholar"
GENE = "NCBI Gene"
GEO = "GEO"
UNIPROT = "UniProt"
ENSEMBL = "Ensembl"
REACTOME = "Reactome"
TARGETS = "Open Targets"
CHEMBL = "ChEMBL"
EUROPE_PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    limit: int = 3
    single: bool = False


TOOLS = {
    t.name: t
    for t in [
        Tool(PUBMED, "Published abstracts via Europe PMC", 6),
        Tool(TRIALS, "Trial registrations and endpoints", 5),
        Tool(PMC, "Open-access results and discussion excerpts", 2),
        Tool(ALEX, "Publication discovery and citation counts"),
        Tool(SEMANTIC, "Papers and citation counts"),
        Tool(GENE, "Human gene summaries", single=True),
        Tool(UNIPROT, "Reviewed human protein functions", single=True),
        Tool(ENSEMBL, "Human gene annotations by symbol", 1, True),
        Tool(REACTOME, "Human pathway summaries", single=True),
        Tool(TARGETS, "Target and disease descriptions", single=True),
        Tool(CHEMBL, "Compound identifiers and classifications", single=True),
        Tool(GEO, "Public expression dataset descriptions"),
    ]
}


def plain(value, limit=3500):
    clean = unescape(re.sub(r"<[^>]*>", " ", str(value or ""))).replace("\0", "")
    clean = " ".join(clean.split())
    return clean if len(clean) <= limit else clean[:limit] + "…"


def record(kind, key, url, title, excerpt, detail="", authors="", doi="", category="Reference"):
    return dict(
        kind=kind,
        key=key,
        url=url,
        title=plain(title, 500),
        excerpt=plain(excerpt),
        detail=plain(detail, 200),
        authors=plain(authors, 220),
        doi=plain(doi, 160),
        type=plain(category, 120),
    )


async def full_text(client, article):
    pmcid = article.get("pmcid", "")
    if not re.fullmatch(r"PMC[1-9]\d{0,10}", pmcid):
        return None
    async with client.stream("GET", f"{EUROPE_PMC}/{pmcid}/fullTextXML") as response:
        response.raise_for_status()
        raw = bytearray()
        async for chunk in response.aiter_bytes():
            raw.extend(chunk)
            if len(raw) > 5_000_000:
                return None
    try:
        root = fromstring(bytes(raw))
    except (ParseError, DefusedXmlException):
        return None
    excerpts = []
    for section in root.findall("./body/sec"):
        title = plain(section.findtext("title"))
        if not re.search(r"result|discussion|conclusion|finding", title, re.I):
            continue
        text = plain(" ".join("".join(p.itertext()) for p in section.iter("p")), 1550)
        if text:
            excerpts.append(f"{title} — {text}")
    if not excerpts:
        return None
    return record(
        PMC,
        pmcid,
        f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/",
        article.get("title"),
        " ".join(excerpts),
        f"{article.get('pubYear', '')} · {article.get('license', 'Open access')}",
        article.get("authorString"),
        article.get("doi"),
        "Article excerpt",
    )


async def literature(client, kind, q, limit):
    if kind == PMC:
        r = await client.get(
            EUROPE_PMC + "/search",
            params={"query": q, "resultType": "core", "format": "json", "pageSize": limit},
        )
        r.raise_for_status()
        data = r.json()
        rows = [
            a
            for a in data["resultList"]["result"][:limit]
            if a.get("isOpenAccess") == "Y"
            and "retract" not in str(a.get("pubTypeList", "")).lower()
        ]
        results = await asyncio.gather(
            *(full_text(client, a) for a in rows), return_exceptions=True
        )
        if results and all(isinstance(item, Exception) for item in results):
            raise ValueError("No article could be loaded")
        return int(data["hitCount"]), [r for r in results if isinstance(r, dict)]
    items = []
    if kind == ALEX:
        params = {
            "search": q,
            "per_page": limit,
            "select": "id,title,doi,publication_year,authorships,cited_by_count,is_retracted,abstract_inverted_index",
        }
        if key := os.getenv("OPENALEX_API_KEY"):
            params["api_key"] = key
        r = await client.get("https://api.openalex.org/works", params=params)
        r.raise_for_status()
        data = r.json()
        for row in data["results"][:limit]:
            uid = row["id"].rsplit("/", 1)[-1]
            if not re.fullmatch(r"W\d{1,18}", uid) or row.get("is_retracted"):
                continue
            words = row.get("abstract_inverted_index") or {}
            excerpt = " ".join(
                w for _, w in sorted((p, w) for w, positions in words.items() for p in positions)
            )
            authors = ", ".join(a["author"]["display_name"] for a in row.get("authorships", [])[:8])
            items.append(
                record(
                    kind,
                    uid,
                    f"https://openalex.org/{uid}",
                    row["title"],
                    excerpt,
                    f"{row.get('publication_year')} · {row.get('cited_by_count', 0)} citations",
                    authors,
                    (row.get("doi") or "").removeprefix("https://doi.org/"),
                    "Abstract",
                )
            )
        return int(data["meta"]["count"]), items
    key = os.getenv("SEMANTIC_SCHOLAR_API_KEY")
    r = await client.get(
        "https://api.semanticscholar.org/graph/v1/paper/search",
        params={
            "query": q,
            "fields": "title,externalIds,abstract,year,citationCount,authors",
            "limit": limit,
        },
        headers={"x-api-key": key} if key else {},
    )
    r.raise_for_status()
    data = r.json()
    for row in data.get("data", [])[:limit]:
        uid = row["paperId"]
        if not re.fullmatch("[a-f0-9]{40}", uid):
            continue
        items.append(
            record(
                kind,
                "S2 " + uid,
                "https://www.semanticscholar.org/paper/" + uid,
                row.get("title"),
                row.get("abstract"),
                f"{row.get('year')} · {row.get('citationCount', 0)} citations",
                ", ".join(a["name"] for a in row.get("authors", [])[:8]),
                (row.get("externalIds") or {}).get("DOI"),
                "Abstract",
            )
        )
    return int(data.get("total", 0)), items


# Share NCBI's public request budget across all jobs in this worker.
_next_ncbi = 0.0


async def ncbi(client, kind, q, limit):
    async def fetch(action, **params):
        global _next_ncbi
        slot = max(_next_ncbi, monotonic())
        _next_ncbi = slot + 0.38
        await asyncio.sleep(max(0, slot - monotonic()))
        response = await client.get(
            f"{EUTILS}/{action}.fcgi",
            params={
                "db": "gene" if kind == GENE else "gds",
                "retmode": "json",
                "tool": "solvio",
                **params,
            },
        )
        response.raise_for_status()
        return response.json()

    found = (await fetch("esearch", term=q, retmax=limit))["esearchresult"]
    ids = [uid for uid in found["idlist"][:limit] if re.fullmatch(r"\d{1,15}", uid)]
    if not ids:
        return int(found["count"]), []
    summaries = (await fetch("esummary", id=",".join(ids)))["result"]
    items = []
    for uid in ids:
        row = summaries[uid]
        if kind == GENE:
            items.append(
                record(
                    kind,
                    "Gene " + uid,
                    f"https://www.ncbi.nlm.nih.gov/gene/{uid}",
                    f"{row['name']} · {row['description']}",
                    row.get("summary"),
                    "Homo sapiens · " + row.get("maplocation", ""),
                    category="Gene summary",
                )
            )
        elif re.fullmatch(r"GSE\d+", row.get("accession", "")):
            acc = row["accession"]
            items.append(
                record(
                    kind,
                    acc,
                    f"https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc={acc}",
                    row.get("title"),
                    row.get("summary"),
                    row.get("taxon"),
                    category="Dataset description",
                )
            )
    return int(found["count"]), items


async def annotation(client, kind, q, limit):
    async def get(url, **params):
        response = await client.get(url, params=params)
        response.raise_for_status()
        return response.json()

    items = []
    if kind == ENSEMBL:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,45}", q):
            return 0, []
        r = await client.get(
            "https://rest.ensembl.org/lookup/symbol/homo_sapiens/" + q,
            params={"content-type": "application/json"},
        )
        if r.status_code in (400, 404):
            return 0, []
        r.raise_for_status()
        row = r.json()
        uid = row["id"]
        if re.fullmatch(r"ENSG\d+", uid):
            items.append(
                record(
                    kind,
                    uid,
                    "https://www.ensembl.org/Homo_sapiens/Gene/Summary?g=" + uid,
                    row["display_name"],
                    row.get("description"),
                    row["biotype"],
                    category="Human gene annotation",
                )
            )
    elif kind == UNIPROT:
        data = await get(
            "https://rest.uniprot.org/uniprotkb/search",
            query=q,
            format="json",
            fields="accession,protein_name,gene_names,cc_function",
            size=limit,
        )
        for row in data["results"][:limit]:
            uid = row["primaryAccession"]
            if not re.fullmatch(r"[A-Z0-9]{6,10}", uid):
                continue
            name = row["proteinDescription"]["recommendedName"]["fullName"]["value"]
            summary = " ".join(
                t["value"]
                for c in row.get("comments", [])
                if c["commentType"] == "FUNCTION"
                for t in c.get("texts", [])
            )
            items.append(
                record(
                    kind,
                    uid,
                    f"https://www.uniprot.org/uniprotkb/{uid}/entry",
                    name,
                    summary,
                    "Reviewed · Homo sapiens",
                    category="Protein function",
                )
            )
    elif kind == REACTOME:
        data = await get(
            "https://reactome.org/ContentService/search/query",
            query=q,
            types="Pathway",
            species="Homo sapiens",
            cluster="true",
            pageSize=limit,
        )
        for group in data["results"]:
            for row in group["entries"][:limit]:
                uid = row["stId"]
                if re.fullmatch(r"R-HSA-\d+", uid):
                    items.append(
                        record(
                            kind,
                            uid,
                            "https://reactome.org/content/detail/" + uid,
                            row.get("name"),
                            row.get("summation"),
                            "Homo sapiens",
                            category="Pathway summary",
                        )
                    )
    elif kind == TARGETS:
        query = """query Find($q:String!){search(queryString:$q,entityNames:["target","disease"],page:{index:0,size:3}){total hits{id name description entity}}}"""
        r = await client.post(
            "https://api.platform.opentargets.org/api/v4/graphql",
            json={"query": query, "variables": {"q": q}},
        )
        r.raise_for_status()
        data = r.json()["data"]["search"]
        for row in data["hits"][:limit]:
            uid, entity = row["id"], row["entity"]
            if entity in ("target", "disease") and re.fullmatch("[A-Za-z0-9_]+", uid):
                items.append(
                    record(
                        kind,
                        "OT " + uid,
                        f"https://platform.opentargets.org/{entity}/{uid}",
                        row["name"],
                        row.get("description"),
                        entity,
                        category="Knowledge base",
                    )
                )
        return int(data["total"]), items
    elif kind == CHEMBL:
        data = await get(
            "https://www.ebi.ac.uk/chembl/api/data/molecule/search.json", q=q, limit=limit
        )
        for row in data["molecules"][:limit]:
            uid = row["molecule_chembl_id"]
            if re.fullmatch("CHEMBL[0-9]+", uid):
                metadata = f"Compound class: {row.get('molecule_type')}. ATC codes: {', '.join(row.get('atc_classifications') or []) or 'unlisted'}."
                items.append(
                    record(
                        kind,
                        uid,
                        "https://www.ebi.ac.uk/chembl/explore/compound/" + uid,
                        row.get("pref_name"),
                        metadata,
                        category="Compound metadata",
                    )
                )
        return int(data["page_meta"]["total_count"]), items
    else:
        raise ValueError("Unregistered source")
    return len(items), items[:limit]


def query_for(kind, terms):
    if kind == GENE:
        return f"{terms[0]}[Gene Name] AND human[Organism]"
    if kind == GEO:
        return " AND ".join(terms) + " AND gse[Entry Type]"
    if kind == UNIPROT:
        return f"({terms[0]}) AND organism_id:9606 AND reviewed:true"
    if kind in (PMC, PUBMED):
        return (
            "("
            + " AND ".join(terms)
            + ") AND SRC:MED AND "
            + ("OPEN_ACCESS:Y" if kind == PMC else "HAS_ABSTRACT:Y")
        )
    if kind == TRIALS:
        return " AND ".join(terms)
    return terms[0] if TOOLS[kind].single else " ".join(terms)


async def fetch_records(client, kind, q, limit):
    if kind in (PMC, ALEX, SEMANTIC):
        return await literature(client, kind, q, limit)
    if kind in (GENE, GEO):
        return await ncbi(client, kind, q, limit)
    return await annotation(client, kind, q, limit)
