"""Public, read-only research sources with fixed network destinations."""

import re
from dataclasses import dataclass
from html import unescape
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

from .gene_symbols import is_gene
from .ncbi import NCBI
from .outbound import services

REPORTER = "NIH RePORTER"
WEB = "Web search"
PMC = "PubMed Central"
# A PDF of the researcher that PubMed doesn't know.
FILE = "File"
PUBMED = "PubMed"
TRIALS = "ClinicalTrials.gov"
ALEX = "OpenAlex"
SEMANTIC = "Semantic Scholar"
GENE = "NCBI Gene"
GEO = "GEO"
CBIO = "cBioPortal"
CELLS = "CELLxGENE"
# Collections of studies whose data can be saved to Files and analysed again.
STUDIES = (GEO, CBIO, CELLS)
UNIPROT = "UniProt"
ENSEMBL = "Ensembl"
REACTOME = "Reactome"
TARGETS = "Open Targets"
CHEMBL = "ChEMBL"


@dataclass(frozen=True)
class Tool:
    id: str
    name: str
    description: str
    limit: int = 3
    single: bool = False
    version: int = 1
    timeout: int = 25


TOOLS = {
    t.name: t
    for t in [
        Tool("search_pubmed", PUBMED, "Published abstracts", 6, version=6),
        Tool(
            "search_trials",
            TRIALS,
            "Trial registrations, endpoints and registry counts",
            5,
            version=3,
        ),
        Tool("search_pmc", PMC, "Open-access results and discussion excerpts", 2, version=2),
        Tool("search_web", WEB, "Current web snippets", 5, timeout=15),
        Tool(
            "search_nih_reporter",
            REPORTER,
            "Funding topics or exact recipient portfolios",
            5,
            version=3,
        ),
        Tool("search_openalex", ALEX, "Publication discovery and citation counts"),
        Tool("search_semantic_scholar", SEMANTIC, "Papers and citation counts"),
        Tool("search_gene", GENE, "Human gene summaries", single=True),
        Tool("search_uniprot", UNIPROT, "Reviewed human protein functions", single=True, version=2),
        Tool(
            "search_ensembl",
            ENSEMBL,
            "Human gene annotations and coordinates by symbol",
            1,
            True,
            version=2,
        ),
        Tool("search_reactome", REACTOME, "Human pathway summaries", single=True),
        Tool("search_open_targets", TARGETS, "Target and disease descriptions", single=True),
        Tool("search_chembl", CHEMBL, "Compound identifiers and classifications", single=True),
        Tool("search_geo", GEO, "Public expression dataset descriptions", 6, version=2),
        Tool(
            "search_cbioportal",
            CBIO,
            "Tumor studies with mutations, expression and often survival",
            6,
            timeout=90,
        ),
        Tool("search_cellxgene", CELLS, "Single-cell datasets with their donors", 6, timeout=90),
    ]
}


# Provider excerpts mix markup and literal comparisons. A P<0.05 must never
# consume the rest of a results paragraph up to the next heading.
_MARKUP = re.compile(r"</?[a-zA-Z][\w:.-]*(?:\s[^<>]*)?/?>|<!--.*?-->", re.S)


def plain(value, limit=3500):
    clean = unescape(_MARKUP.sub(" ", str(value or ""))).replace("\0", "")
    clean = " ".join(clean.split())
    return clean if len(clean) <= limit else clean[:limit] + "…"


def publication_year(value):
    """Only use the provider's publication date field, never surrounding display text."""
    year = str(value).strip()
    return int(year) if re.fullmatch(r"(?:1[0-9]|20)[0-9]{2}", year) else None


def record(
    kind,
    key,
    url,
    title,
    excerpt,
    detail="",
    authors="",
    doi="",
    category="Reference",
    *,
    year=None,
):
    result = dict(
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
    if kind in (PMC, ALEX, SEMANTIC):
        result["publicationYear"] = publication_year(year)
    return result


def open_article(article):
    """An open-access article that is read whole later. Its abstract stands in until then."""
    pmcid = article["pmcid"]
    journal = article.get("journalInfo", {}).get("journal", {})
    result = record(
        PMC,
        pmcid,
        f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/",
        article.get("title"),
        article.get("abstractText"),
        " · ".join(
            filter(
                None,
                [
                    journal.get("medlineAbbreviation") or journal.get("title"),
                    str(article.get("pubYear") or ""),
                ],
            )
        ),
        article.get("authorString"),
        article.get("doi"),
        "Open-access article",
        year=article.get("pubYear"),
    )
    pmid = str(article.get("pmid", ""))
    if re.fullmatch(r"[1-9][0-9]{0,10}", pmid):
        result["pmid"] = pmid
    return result


def full_text(article, raw):
    pmcid = article["pmcid"]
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
    result = record(
        PMC,
        pmcid,
        f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/",
        article.get("title"),
        " ".join(excerpts),
        f"{article.get('pubYear', '')} · {article.get('license', 'Open access')}",
        article.get("authorString"),
        article.get("doi"),
        "Article excerpt",
        year=article.get("pubYear"),
    )
    pmid = str(article.get("pmid", ""))
    if re.fullmatch(r"[1-9][0-9]{0,10}", pmid):
        result["pmid"] = pmid
    return result


def literature(kind, data, limit):
    items = []
    if kind == ALEX:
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
                    year=row.get("publication_year"),
                )
            )
        return int(data["meta"]["count"]), items
    if kind != SEMANTIC:
        raise ValueError("Unregistered literature source")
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
                year=row.get("year"),
            )
        )
    return int(data.get("total", 0)), items


def without_text(what):
    """Text for a record that exists but describes nothing. Without text it would seem missing."""
    return f"This record exists but has no {what}."


def samples(row):
    """How many samples a GEO series has, or 0 if the record doesn't say."""
    n = str(row.get("n_samples", ""))
    return int(n) if re.fullmatch(r"[0-9]{1,7}", n) else 0


def closeness(row, terms):
    """Sorts GEO series: gene expression, then the terms in the title or summary, then the size."""
    title, text = (f" {row.get(k) or ''}".casefold() for k in ("title", "summary"))
    stems = [[w.removesuffix("s") for w in re.findall(r"\w+", t.casefold())] for t in terms]
    found = [
        2 * all(w in title for w in words) + all(w in title + text for w in words)
        for words in stems
    ]
    usable = "expression profiling" in str(row.get("gdstype", "")).casefold()
    return -usable, -sum(found), -samples(row)


def studies_named(terms):
    """Whether the terms of a GEO search are the numbers of studies."""
    return bool(terms) and all(re.fullmatch(r"GSE\d{1,8}", t, re.I) for t in terms)


def dataset(row):
    """What decides whether a finding can be checked in a GEO series, then its summary."""
    n = samples(row)
    facts = [f"{n:,} sample{'s' if n > 1 else ''}"] if n else []
    facts += [row["gdstype"]] if row.get("gdstype") else []
    if re.fullmatch(r"\d{4}/\d\d/\d\d", str(row.get("pdat", ""))):
        facts.append("Released " + row["pdat"].replace("/", "-"))
    return " ".join(f"{fact}." for fact in facts) + " " + (row.get("summary") or "")


def summaries_for(kind, ids, summaries):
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
                    row.get("summary") or without_text("summary"),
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
                    dataset(row),
                    row.get("taxon"),
                    category="Dataset description",
                )
            )
    return items


def gene_location(row):
    """Keep a build, region and interval together or omit the entire location."""
    assembly, region = row.get("assembly_name"), row.get("seq_region_name")
    start, end, strand = row.get("start"), row.get("end"), row.get("strand")
    if (
        row.get("species") != "homo_sapiens"
        or row.get("object_type") != "Gene"
        or not isinstance(assembly, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}", assembly)
        or not isinstance(region, str)
        or not re.fullmatch(r"(?:[1-9]|1[0-9]|2[0-2]|X|Y|MT)", region)
        or not all(type(n) is int for n in (start, end, strand))
        or not 1 <= start <= end <= 1_000_000_000
        or strand not in (-1, 1)
    ):
        return ""
    return f"Gene span on {assembly}, chromosome {region}, start {start}, end {end}, strand {strand:+d}."


def annotation(kind, data, limit):
    items = []
    if kind == ENSEMBL:
        row = data
        uid = row["id"]
        if re.fullmatch(r"ENSG\d+", uid):
            items.append(
                record(
                    kind,
                    uid,
                    "https://www.ensembl.org/Homo_sapiens/Gene/Summary?g=" + uid,
                    row["display_name"],
                    " ".join(filter(None, (gene_location(row), row.get("description")))),
                    row["biotype"],
                    category="Human gene annotation",
                )
            )
    elif kind == UNIPROT:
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
            entry = record(
                kind,
                uid,
                f"https://www.uniprot.org/uniprotkb/{uid}/entry",
                name,
                summary or without_text("description of the protein's function"),
                "Reviewed · Homo sapiens",
                category="Protein function",
            )
            genes = row.get("genes", [])
            if len(genes) == 1:
                symbol = genes[0].get("geneName", {}).get("value", "")
                if re.fullmatch(r"[A-Za-z0-9-]{1,45}", symbol):
                    entry["primaryGene"] = symbol
            items.append(entry)
    elif kind == REACTOME:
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
        data = data["data"]["search"]
        for row in data["hits"][:limit]:
            uid, entity = row["id"], row["entity"]
            if entity in ("target", "disease") and re.fullmatch("[A-Za-z0-9_]+", uid):
                items.append(
                    record(
                        kind,
                        "OT " + uid,
                        f"https://platform.opentargets.org/{entity}/{uid}",
                        row["name"],
                        row.get("description") or without_text("description"),
                        entity,
                        category="Knowledge base",
                    )
                )
        return int(data["total"]), items
    elif kind == CHEMBL:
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


def exact_query(kind, terms):
    """A narrow first query for a lookup, or nothing if the ordinary one is narrow already.

    A registry or dataset search otherwise matches records that mention a word anywhere.
    """
    if kind == TRIALS:
        return " AND ".join(
            f"(AREA[ConditionSearch]({t}) OR AREA[InterventionSearch]({t}))" for t in terms
        )
    if kind == GEO and not studies_named(terms):
        return " AND ".join(f"{t}[Title]" for t in terms) + " AND gse[Entry Type]"
    return ""


def called(name, records):
    """The record that has exactly this name, or all of them if none does."""

    def names(row):
        if row["kind"] == GENE:
            return [row["title"].split(" · ")[0]]
        return [row["title"], row.get("primaryGene", "")]

    same = [r for r in records if name.casefold() in [n.casefold() for n in names(r)]]
    return same[:1] or records


def query_for(kind, terms, *, service=None):
    if kind in (CBIO, CELLS):
        # These words stay here. Solvio searches its own copy of the list.
        return " · ".join(terms)
    if kind == GENE:
        return f"{terms[0]}[Gene Name] AND human[Organism]"
    if kind == GEO and studies_named(terms):
        numbers = " OR ".join(f"{t.upper()}[Accession]" for t in terms)
        return (f"({numbers})" if len(terms) > 1 else numbers) + " AND gse[Entry Type]"
    if kind == GEO:
        return " AND ".join(terms) + " AND gse[Entry Type]"
    if kind == UNIPROT:
        # Words alone rank the relatives of TNF above TNF itself.
        name = f"gene_exact:{terms[0]}" if is_gene(terms[0]) else f"({terms[0]})"
        return f"{name} AND organism_id:9606 AND reviewed:true"
    if kind == PUBMED and (service or services().get(PUBMED)) == NCBI:
        return "(" + " AND ".join(terms) + ") AND hasabstract"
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
