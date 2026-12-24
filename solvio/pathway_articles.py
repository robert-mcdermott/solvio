"""Read matching Methods and Results from a bounded set of already selected papers."""

import asyncio
import re
from datetime import UTC, datetime
from xml.etree.ElementTree import ParseError

import httpx
from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

from . import estimate_tables, pathway_review, pathway_tables, study_map
from .ncbi import NCBI
from .publications import doi, pmid
from .search_http import EUROPE, PublicSearch, linked_route
from .sources import PMC, PUBMED, TOOLS, record
from .tool_registry import validate_result

LIMIT = 2


def valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"PMC[1-9][0-9]{0,10}", value))


def disclosure(available):
    if available.get(PUBMED) != NCBI or available.get(PMC) != EUROPE:
        raise ValueError("Archive access is unavailable")
    policy = linked_route(PUBMED, NCBI).disclosure(PUBMED)
    return dict(
        service=NCBI,
        destination=policy["destination"],
        limit=LIMIT,
        tableRowLimit=pathway_tables.LIMIT,
        toolId=TOOLS[PMC].id,
        toolVersion=TOOLS[PMC].version,
        requestLimit=1,
        timeoutSeconds=15,
    )


def candidates(brief, sources):
    """Prioritize the disputed pathways, then papers with explicit process mentions."""
    priorities = sorted(
        pathway_review.context(brief),
        key=lambda row: (not row["mixedSigns"], len(set(row["passesByCohort"])) == 1),
    )
    ranked = []
    for n, source in enumerate(sources, 1):
        if (
            source.get("kind") != PUBMED
            or source.get("publicationAlerts")
            or not pmid(source)
            or not valid_id(source.get("pmcid"))
        ):
            continue
        # A retained GSEA abstract may name its pathways only in a table.
        if re.search(r"\b(?:GSEA|gene[- ]set enrichment analysis)\b", source["excerpt"], re.I):
            ranked.append((True, len(priorities), n))
        for rank, topic in enumerate(priorities):
            pattern = pathway_review.phrase(topic["pathway"])
            passages = [s for s in study_map.BOUNDARY.split(source["excerpt"]) if pattern.search(s)]
            if passages:
                marker = all(pathway_review.gene_mention(pattern, s) for s in passages)
                ranked.append((marker, rank, n))
    selected = {}
    for _, _, n in sorted(ranked):
        uid = sources[n - 1]["pmcid"]
        if sum(s.get("pmcid") == uid for s in sources) == 1:
            selected[uid] = n
        if len(selected) == LIMIT:
            break
    return selected


def sections(article, patterns, budget=3500):
    """Only complete body sentences. Never use citations, captions or adjacent table cells."""
    methods, results = [], []

    def walk(section, inherited=None):
        title = (section.get("sec-type") or section.findtext("title") or "").strip().casefold()
        kind = inherited
        if re.fullmatch(
            r"(?:materials? (?:and|&) )?methods?|patients and methods|methodology", title
        ):
            kind = "methods"
        elif title in ("results", "findings"):
            kind = "results"
        elif re.search(
            r"discussion|conclusion|background|introduction|references|supplement", title
        ):
            return
        if kind:
            for paragraph in section.findall("p"):
                # Flattening subscripts, exponents or formulae can turn a valid
                # measurement into an entirely different printed value.
                if any(
                    node.tag
                    not in {
                        "p",
                        "italic",
                        "bold",
                        "underline",
                        "ext-link",
                        "xref",
                        "named-content",
                        "sc",
                        "monospace",
                    }
                    for node in paragraph.iter()
                ):
                    continue
                if any(
                    node.get("ref-type") == "bibr" and (node.text or "").strip().isdigit()
                    for node in paragraph.iter("xref")
                ):
                    continue
                text = " ".join("".join(paragraph.itertext()).split())
                for sentence in study_map.BOUNDARY.split(text):
                    if not 20 <= len(sentence) <= 480 or not sentence.endswith("."):
                        continue
                    if kind == "methods":
                        if pathway_review.cues(
                            sentence, pathway_review.POPULATIONS
                        ) or pathway_review.cues(sentence, pathway_review.DESIGNS):
                            methods.append(sentence)
                    elif any(p.search(sentence) for p in patterns):
                        results.append(sentence)
        for sub in section.findall("sec"):
            walk(sub, kind)

    for section in article.findall("body/sec"):
        walk(section)
    if not results:
        return ""
    # A figure number alone is a weak cue. Prioritize measures and ordered contrasts.
    results = sorted(
        dict.fromkeys(results),
        key=lambda s: (
            not re.search(r"\b(?:NES|FDR|confidence interval|CI|enrichment score)\b", s, re.I),
            not pathway_review.GROUPS.search(s),
            not re.search(r"\d", s),
        ),
    )
    text = "METHODS: " + " ".join(dict.fromkeys(methods[:2])) + " " if methods else ""
    for prefix in (text, ""):
        kept = []
        for sentence in results[:5]:
            if len(prefix + "RESULTS: " + " ".join([*kept, sentence])) <= budget:
                kept.append(sentence)
        if kept:
            return prefix + "RESULTS: " + " ".join(kept)
    return ""


def parse(raw, selected, sources, brief, *, terms=None):
    root = fromstring(raw)
    if root.tag != "pmc-articleset" or len(root) > len(selected):
        raise ValueError("Unexpected archive batch")
    patterns = (
        [re.compile(r"(?<!\w)" + re.escape(t) + r"(?!\w)", re.I) for t in terms]
        if terms
        else [pathway_review.phrase(t["pathway"]) for t in pathway_review.context(brief)]
    )
    tables = estimate_tables if terms else pathway_tables
    found = {}
    for article in root.findall("article"):
        if article.get("article-type") != "research-article":
            continue
        ids = article.findall("front/article-meta/article-id")
        archives = {
            "PMC" + (el.text or "").removeprefix("PMC")
            for el in ids
            if el.get("pub-id-type") in ("pmc", "pmcid")
        }
        if len(archives) != 1 or not archives <= selected.keys():
            continue
        uid = archives.pop()
        if uid in found:
            raise ValueError("Duplicate article")
        original = sources[selected[uid] - 1]
        if [el.text for el in ids if el.get("pub-id-type") == "pmid"] != [pmid(original)]:
            continue
        dois = [doi({"doi": el.text}) for el in ids if el.get("pub-id-type") == "doi"]
        if dois and (len(dois) != 1 or not dois[0] or (doi(original) and doi(original) != dois[0])):
            continue
        rows = []
        table_text = ""
        for row in tables.collect(article, terms or patterns):
            line = tables.line(row)
            candidate = table_text + " " + line + "." if table_text else tables.MARKER + line + "."
            if len(candidate) > 2400:
                break
            rows.append(row)
            table_text = candidate
        prose = sections(article, patterns, 3500 - len(table_text) - bool(table_text))
        text = " ".join(filter(None, [prose, table_text]))
        if not text:
            continue
        item = record(
            PMC,
            uid,
            f"https://pmc.ncbi.nlm.nih.gov/articles/{uid}/",
            original["title"],
            text,
            "Full-text excerpts · " + original["key"],
            original.get("authors"),
            original.get("doi"),
            "Article excerpt",
            year=original.get("publicationYear"),
        )
        # Avoid clipping passages or silently changing scientific notation.
        if item["excerpt"] == text:
            found[uid] = dict(item, pmid=pmid(original), service=NCBI)
            if rows:
                found[uid]["estimateRows" if terms else "pathwayRows"] = rows
    return [found[uid] for uid in selected if uid in found]


async def read(selected, sources, brief, policy):
    if not selected or selected != candidates(brief, sources) or len(selected) > LIMIT:
        raise ValueError("Invalid article selection")
    return await read_selected(selected, sources, policy, brief=brief)


async def read_selected(selected, sources, policy, *, brief=None, terms=None):
    if (
        not selected
        or len(selected) > LIMIT
        or not all(
            valid_id(uid)
            and sources[n - 1].get("pmcid") == uid
            and sources[n - 1]["kind"] == PUBMED
            and not sources[n - 1].get("publicationAlerts")
            for uid, n in selected.items()
        )
    ):
        raise ValueError("Invalid linked paper")
    query = ",".join(selected)
    trace = dict(
        kind=PMC,
        query=query,
        focus="Linked full text",
        time=datetime.now(UTC).isoformat(),
        archiveLinks=[],
        citations=[],
        count=None,
        kept=0,
        **policy,
    )
    papers = []
    async with httpx.AsyncClient(timeout=policy["timeoutSeconds"]) as client:
        lookup = PublicSearch(client, PUBMED, NCBI, query, linked=True)
        try:
            async with asyncio.timeout(policy["timeoutSeconds"]):
                raw = await lookup.archive_xml()
            papers = parse(raw, selected, sources, brief, terms=terms)
            validate_result(PMC, NCBI, len(papers), papers)
            trace.update(count=len(papers), kept=len(papers))
            for i, paper in enumerate(papers, len(sources) + 1):
                trace["archiveLinks"].append(dict(abstract=selected[paper["key"]], article=i))
                trace["citations"].append(i)
        except (
            ValueError,
            ParseError,
            DefusedXmlException,
            RecursionError,
            TimeoutError,
            httpx.HTTPError,
        ):
            trace.update(failure="unavailable", error="Could not verify full text")
            papers = []
        trace["requests"] = lookup.requests
    return trace, papers
