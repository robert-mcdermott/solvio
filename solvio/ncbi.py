"""Shared E-utilities pacing and PubMed XML extraction."""

import asyncio
import re
from time import monotonic
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

NCBI = "NCBI"
_next_request = 0.0


async def pace():
    # One event loop per worker. Recheck after waking so a stalled loop can't
    # release multiple queued requests at the same time.
    global _next_request
    while (delay := _next_request - monotonic()) > 0:
        await asyncio.sleep(delay)
    # Leave room for network jitter between back-to-back ID and abstract lookups.
    _next_request = monotonic() + 0.55


def text(node):
    return "".join(node.itertext()).strip() if node is not None else ""


def author(node):
    return node.findtext("CollectiveName") or " ".join(
        filter(None, [node.findtext("LastName"), node.findtext("Initials")])
    )


def articles(raw, ids, *, strict=False):
    try:
        root = fromstring(raw)
    except (ParseError, DefusedXmlException) as exc:
        raise ValueError("Invalid PubMed response") from exc
    if root.tag != "PubmedArticleSet" or root.find(".//ERROR") is not None:
        raise ValueError("Unexpected PubMed response")
    if strict:
        returned = [entry.findtext("MedlineCitation/PMID") for entry in root]
        if len(returned) != len(ids) or set(returned) != set(ids):
            raise ValueError("Unexpected PubMed batch membership")
    rows = {}
    for entry in root.findall("PubmedArticle"):
        citation = entry.find("MedlineCitation")
        if citation is None or (pmid := citation.findtext("PMID")) not in ids:
            continue
        article = citation.find("Article")
        if article is None:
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
            "commentCorrectionList": {
                "commentCorrection": [
                    {"type": link.get("RefType", ""), "source": "MED", "id": link.findtext("PMID")}
                    for link in citation.findall("CommentsCorrectionsList/CommentsCorrections")
                ]
            },
            "title": text(article.find("ArticleTitle")),
            "abstractText": " ".join(sections),
            "authorString": ", ".join(
                filter(None, map(author, article.findall("AuthorList/Author")))
            ),
            "pubYear": year,
            "journalInfo": {"journal": {"title": journal}},
            "doi": entry.findtext("PubmedData/ArticleIdList/ArticleId[@IdType='doi']")
            or article.findtext("ELocationID[@EIdType='doi']"),
            "pmcid": entry.findtext("PubmedData/ArticleIdList/ArticleId[@IdType='pmc']"),
            "pubTypeList": {
                "pubType": [text(n) for n in article.findall("PublicationTypeList/PublicationType")]
            },
        }
    if strict and len(rows) != len(ids):
        raise ValueError("Incomplete PubMed batch")
    # EFetch response order is not a ranking.
    return [rows[uid] for uid in ids if uid in rows]
