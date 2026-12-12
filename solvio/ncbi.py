"""Shared E-utilities transport and PubMed XML extraction."""

import asyncio
import json
import re
from time import monotonic
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from django.conf import settings

from .outbound import services

NCBI = "NCBI"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
_next_request = 0.0


async def pace():
    # One event loop per worker. Recheck after waking so a stalled loop can't
    # release multiple queued requests at the same time.
    global _next_request
    while (delay := _next_request - monotonic()) > 0:
        await asyncio.sleep(delay)
    _next_request = monotonic() + 0.38


async def fetch(client, db, action, **params):
    if NCBI not in services().values():
        raise ValueError("NCBI disabled")
    xml = action == "efetch"
    params.update(db=db, tool="solvio", retmode="xml" if xml else "json")
    if settings.NCBI_EMAIL:
        params["email"] = settings.NCBI_EMAIL
    await pace()
    async with client.stream("GET", f"{EUTILS}/{action}.fcgi", params=params) as response:
        response.raise_for_status()
        raw = bytearray()
        async for chunk in response.aiter_bytes():
            raw.extend(chunk)
            if len(raw) > 5_000_000:
                raise ValueError("Oversized NCBI response")
        if xml:
            return bytes(raw)
        return json.loads(raw)


def text(node):
    return "".join(node.itertext()).strip() if node is not None else ""


def author(node):
    return node.findtext("CollectiveName") or " ".join(
        filter(None, [node.findtext("LastName"), node.findtext("Initials")])
    )


def articles(raw, ids):
    try:
        root = fromstring(raw)
    except (ParseError, DefusedXmlException) as exc:
        raise ValueError("Invalid PubMed response") from exc
    if root.tag != "PubmedArticleSet" or root.find(".//ERROR") is not None:
        raise ValueError("Unexpected PubMed response")
    rows = {}
    for entry in root.findall("PubmedArticle"):
        citation = entry.find("MedlineCitation")
        if citation is None or (pmid := citation.findtext("PMID")) not in ids:
            continue
        article = citation.find("Article")
        if article is None or any(
            link.get("RefType") in {"RetractionOf", "RetractionIn"}
            for link in citation.findall("CommentsCorrectionsList/CommentsCorrections")
        ):
            continue
        sections = []
        for section in article.findall("Abstract/AbstractText"):
            if value := text(section):
                label = section.get("Label")
                sections.append(f"{label}: {value}" if label else value)
        date = "Journal/JournalIssue/PubDate/"
        year = article.findtext(date + "Year") or article.findtext("ArticleDate/Year")
        if not year:
            match = re.search(r"\b[0-9]{4}\b", article.findtext(date + "MedlineDate", ""))
            year = match[0] if match else ""
        journal = citation.findtext("MedlineJournalInfo/MedlineTA") or article.findtext(
            "Journal/Title"
        )
        rows[pmid] = {
            "pmid": pmid,
            "title": text(article.find("ArticleTitle")),
            "abstractText": " ".join(sections),
            "authorString": ", ".join(
                filter(None, map(author, article.findall("AuthorList/Author")))
            ),
            "pubYear": year,
            "journalInfo": {"journal": {"title": journal}},
            "doi": entry.findtext("PubmedData/ArticleIdList/ArticleId[@IdType='doi']")
            or article.findtext("ELocationID[@EIdType='doi']"),
            "pubTypeList": {
                "pubType": [text(n) for n in article.findall("PublicationTypeList/PublicationType")]
            },
        }
    # EFetch response order is not a ranking.
    return [rows[uid] for uid in ids if uid in rows]


async def pubmed(client, query, limit):
    result = await fetch(client, "pubmed", "esearch", term=query, sort="relevance", retmax=limit)
    found = result["esearchresult"]
    count = int(found["count"])
    if not count:
        return 0, []
    ids = list(
        dict.fromkeys(
            uid for uid in found["idlist"][:limit] if re.fullmatch(r"[1-9][0-9]{0,10}", uid)
        )
    )
    if not ids:
        raise ValueError("No valid PubMed identifiers")
    raw = await fetch(client, "pubmed", "efetch", id=",".join(ids))
    return count, articles(raw, ids)
