"""Read linked publication notices separately from evidence used for claims."""

import asyncio
import re
from xml.etree.ElementTree import ParseError

import httpx
from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

from .ncbi import NCBI
from .publications import PMID, doi, pmid
from .search_http import PublicSearch
from .sources import PUBMED, plain


def targets(sources):
    result = []
    for n, source in enumerate(sources, 1):
        alerts = source.get("publicationAlerts", [])
        if (
            source.get("kind") != PUBMED
            or not alerts
            or any(a["kind"] == "identifier_conflict" for a in alerts)
        ):
            continue
        uid = pmid({"key": "", **source})
        if not uid:
            continue
        for alert in alerts:
            if alert["kind"] != "correction":
                continue
            notice = alert.get("pmid", "")
            if not isinstance(notice, str) or not PMID.fullmatch(notice) or notice == uid:
                notice = ""
            item = {"source": n, "pmid": uid, "notice": notice}
            if item not in result:
                result.append(item)
    return sorted(result, key=lambda t: not t["notice"])[:3]


def notice_doi(row):
    value = doi(row)
    return (
        value
        if re.fullmatch(r"10\.\d{4,9}/[a-z0-9._/;():+-]{1,180}", value) and ".." not in value
        else ""
    )


def notice_texts(raw, expected):
    """Check both identifiers in the notice itself, never its reference list."""
    root = fromstring(raw)
    if root.tag != "pmc-articleset" or len(root) > len(expected):
        raise ValueError("Invalid correction batch")
    texts = {}
    for article in root.findall("article"):
        if article.get("article-type") not in {"correction", "erratum"}:
            continue
        ids = article.findall("./front/article-meta/article-id")
        pubmed = [e.text for e in ids if e.get("pub-id-type") == "pmid"]
        archive = {
            (e.text or "").removeprefix("PMC")
            for e in ids
            if e.get("pub-id-type") in ("pmc", "pmcid")
        }
        if len(pubmed) != 1 or pubmed[0] not in expected:
            continue
        notice = pubmed[0]
        if notice in texts or archive != {expected[notice][3:]}:
            raise ValueError("Notice identifiers disagree")
        texts[notice] = plain(
            " ".join("".join(p.itertext()) for p in article.findall("./body//p")), 1500
        )
    return texts


async def open_notices(expected):
    ids = ",".join(dict.fromkeys(expected.values()))
    try:
        async with asyncio.timeout(10), httpx.AsyncClient(timeout=8) as client:
            raw = await PublicSearch(client, PUBMED, NCBI, ids, linked=True).correction_xml()
            return notice_texts(raw, expected)
    except (httpx.HTTPError, TimeoutError, ValueError, ParseError, DefusedXmlException):
        return {}


async def check(items, *, archive=False):
    ids = list(dict.fromkeys(t["notice"] for t in items if t["notice"]))
    rows = {}
    if ids:
        try:
            async with asyncio.timeout(10), httpx.AsyncClient(timeout=8) as client:
                lookup = PublicSearch(client, PUBMED, NCBI, ",".join(ids), linked=True)
                rows = {r["pmid"]: r for r in await lookup.correction_records()}
        except (httpx.HTTPError, TimeoutError, ValueError):
            pass
    # The XML service exposes open full text. Request only IDs from the
    # reciprocal notice record, never a URL embedded in a publication.
    archive_ids = {}
    if archive:
        for item in items:
            row = rows.get(item["notice"])
            if (
                not row
                or row.get("abstractText")
                or not re.fullmatch(r"PMC[1-9][0-9]{0,10}", row.get("pmcid") or "")
            ):
                continue
            if {"type": "ErratumFor", "source": "MED", "id": item["pmid"]} in row[
                "commentCorrectionList"
            ]["commentCorrection"]:
                archive_ids[item["notice"]] = row["pmcid"]
    archive_text = await open_notices(archive_ids) if archive_ids else {}
    checks = []
    for item in items:
        row = rows.get(item["notice"])
        if not row:
            checks.append(item | {"status": "unavailable" if item["notice"] else "unlinked"})
            continue
        links = row["commentCorrectionList"]["commentCorrection"]
        if {"type": "ErratumFor", "source": "MED", "id": item["pmid"]} not in links:
            checks.append(item | {"status": "unverified"})
            continue
        excerpt = plain(row["abstractText"], 900)
        detail = {}
        if identifier := notice_doi(row):
            detail["doi"] = identifier
        if item["notice"] in archive_ids:
            detail["archive"] = archive_ids[item["notice"]]
            excerpt = archive_text.get(item["notice"], "")
        checks.append(
            item
            | detail
            | {
                "status": "excerpt" if excerpt else "metadata",
                "title": plain(row["title"], 300),
                "excerpt": excerpt,
            }
        )
    return checks
