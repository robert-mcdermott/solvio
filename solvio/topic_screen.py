"""Rank a bounded PubMed pool before sending evidence to the answer model."""

import re

from .publications import add_alerts, conflicting_ids, doi, pmid

LIMIT = 48
# Preserve trailing plus signs in markers. Do not stem biomedical terms.
_WORD = re.compile(r"\w+\+*")
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_GLUE = {"a", "an", "the", "and", "for", "with", "in", "of", "to", "on"}


def words(text):
    return set(_WORD.findall(text.casefold())) - _GLUE


def rank(records, terms, prior=()):
    """Stable ties retain provider order. Keep the index separate from excerpt selection."""
    concepts = [words(term) for term in terms]
    required = set().union(*concepts)
    conflicting_dois, conflicting_pmids = conflicting_ids(records)
    ranked = []
    for index, record in enumerate(records, 1):
        uid = pmid(record)
        if doi(record) in conflicting_dois or uid in conflicting_pmids:
            record = add_alerts(record, [{"kind": "identifier_conflict"}])
        title = words(record["title"])
        available = title | words(record["excerpt"])
        missing = [i for i, group in enumerate(concepts) if not group or not group <= available]
        if missing:
            match = "partial"
        elif required <= title:
            match = "title"
        elif any(required <= words(s) for s in _SENTENCE.split(record["excerpt"])):
            match = "sentence"
        else:
            match = "distributed"
        flagged = bool(record.get("publicationAlerts"))
        # One concept with several words must not overwhelm the others.
        order = (
            flagged,
            match == "partial",
            record["key"] in prior,
            ("title", "sentence", "distributed", "partial").index(match),
            len(missing),
            -sum(len(c & available) / max(1, len(c)) for c in concepts),
            -sum(bool(c) and c <= title for c in concepts),
        )
        row = {
            "pmid": uid,
            "title": record["title"],
            "year": record.get("publicationYear"),
            "type": record.get("type", ""),
            "match": match,
            "missing": [terms[i] for i in missing],
            "flagged": flagged,
            **({"publicationAlerts": record["publicationAlerts"]} if flagged else {}),
            "rank": index,
            "repeat": record["key"] in prior,
        }
        ranked.append((order, row, record))
    ranked.sort(key=lambda entry: entry[0])
    return [record for _, _, record in ranked], [row for _, row, _ in ranked]


def finalize(traces, sources, excluded):
    """Resolve overlapping attempts after global exclusion and citation numbering."""
    numbers = {pmid(s): i for i, s in enumerate(sources, 1)}
    flagged = {pmid(s) for s in sources if s.get("publicationAlerts")}
    flagged.update(
        row["pmid"] for t in traces for row in t.get("topicScreen", []) if row["flagged"]
    )
    for trace in traces:
        if "topicScreen" not in trace:
            continue
        group = trace["topicScreen"]
        group[:] = [row for row in group if row["pmid"] not in excluded]
        trace["abstractsRanked"] = len(group)
        for row in group:
            row["flagged"] = row["pmid"] in flagged
            if row["flagged"]:
                row.pop("screen", None)
                row.pop("sectionResult", None)
            row["citation"] = numbers.get(row["pmid"])
        if trace.get("expandedWithout"):
            trace["partialTextMatches"] = [
                row["citation"]
                for row in group
                if row["match"] == "partial" and row["citation"] in trace["additionalRecords"]
            ]


def coverage(trace):
    """Only describe records in this attempt's citation namespace to the answer model."""
    rows = trace.get("topicScreen", [])
    if not rows:
        return {}
    return {
        "abstractsRanked": len(rows),
        "termOverlap": {
            row["citation"]: row["match"] for row in rows if row["citation"] in trace["citations"]
        },
    }
