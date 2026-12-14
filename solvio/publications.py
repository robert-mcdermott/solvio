"""Interpret only provider-supplied publication types and linked records."""

import re
from collections import defaultdict

PMID = re.compile(r"[1-9][0-9]{0,10}")
EXCLUDE = {
    "retractionin",
    "retractionof",
    "retractedandrepublishedin",
    "erratumfor",
    "expressionofconcernfor",
}
ALERTS = {
    "erratumin": "correction",
    "expressionofconcernin": "concern",
    "correctedandrepublishedin": "replacement",
    "updatein": "update",
    "correctedandrepublishedfrom": "revised",
    "retractedandrepublishedfrom": "revised",
}


def publication_alerts(row):
    """None excludes withdrawn articles and editorial notices. [] means no known alert."""
    alerts, reason = publication_screen(row)
    return None if reason else alerts


def publication_screen(row):
    """Share the exclusion rule between discovery and the inventory audit."""
    types = {t.casefold() for t in row.get("pubTypeList", {}).get("pubType", [])}
    if any("retract" in t for t in types):
        return [], "Retraction or retracted publication"
    if types & {"published erratum", "expression of concern", "correction", "erratum"}:
        return [], "Correction or concern notice"
    alerts = []
    for link in row.get("commentCorrectionList", {}).get("commentCorrection", []):
        relation = "".join(link["type"].casefold().split())
        if relation in EXCLUDE:
            return [], (
                "Retraction or retracted publication"
                if relation.startswith("retract")
                else "Correction or concern notice"
            )
        if kind := ALERTS.get(relation):
            item = {"kind": kind}
            uid = link.get("id")
            if (
                link.get("source") == "MED"
                and isinstance(uid, str)
                and PMID.fullmatch(uid)
                and uid != row.get("pmid")
            ):
                item["pmid"] = uid
            if len(alerts) < 8 and item not in alerts:
                alerts.append(item)
    if "corrected and republished article" in types and not any(
        a["kind"] == "revised" for a in alerts
    ):
        alerts.append({"kind": "revised"})
    return alerts, ""


def pmid(record):
    uid = record.get("pmid") or (record["key"][5:] if record["key"].startswith("PMID ") else "")
    return uid if PMID.fullmatch(uid) else ""


def doi(record):
    value = re.sub(
        r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)",
        "",
        (record.get("doi") or "").strip().casefold(),
    )
    return value if re.fullmatch(r"10\.[0-9]{4,9}/\S+", value) and not value.endswith("…") else ""


def conflicting_ids(records):
    """Find ambiguous matches before merging any records, independent of search order."""
    by_doi, by_pmid = defaultdict(set), defaultdict(set)
    for record in records:
        identifier, uid = doi(record), pmid(record)
        if identifier and uid:
            by_doi[identifier].add(uid)
            by_pmid[uid].add(identifier)
    return (
        {key for key, values in by_doi.items() if len(values) > 1},
        {key for key, values in by_pmid.items() if len(values) > 1},
    )


def add_alerts(record, alerts):
    merged = list(record.get("publicationAlerts", []))
    for alert in alerts:
        if alert not in merged:
            merged.append(alert)
    if len(merged) > 9:
        merged.sort(key=lambda item: item["kind"] not in {"identifier_conflict", "concern"})
        merged = merged[:9]
    return {**record, "publicationAlerts": merged} if merged else record
