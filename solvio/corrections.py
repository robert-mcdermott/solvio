"""Read linked publication notices separately from evidence used for claims."""

import asyncio

import httpx

from .ncbi import NCBI
from .publications import PMID, pmid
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


async def check(items):
    ids = list(dict.fromkeys(t["notice"] for t in items if t["notice"]))
    rows = {}
    if ids:
        try:
            async with asyncio.timeout(10), httpx.AsyncClient(timeout=8) as client:
                lookup = PublicSearch(client, PUBMED, NCBI, ",".join(ids), linked=True)
                rows = {r["pmid"]: r for r in await lookup.correction_records()}
        except (httpx.HTTPError, TimeoutError, ValueError):
            pass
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
        checks.append(
            item
            | {
                "status": "excerpt" if excerpt else "metadata",
                "title": plain(row["title"], 300),
                "excerpt": excerpt,
            }
        )
    return checks
