"""Describe checked point estimates without inferring a common estimand."""

import re
from collections import defaultdict
from decimal import Decimal

from .estimate_recovery import interval
from .publications import doi, pmid
from .ratio_signals import OUTCOME
from .sources import PMC, PUBMED
from .statistical_support import effects, normalize
from .study_comparison import overlap_keys
from .study_findings import result_candidate
from .study_passages import split_passages

LIMITS = (
    "Grouped by reported outcome label. Check definitions, reference groups, populations, "
    "overlap and follow-up before comparing. Differences in interval coverage alone cannot "
    "establish different effects. No pooling or test of between-study differences was performed."
)


# Match only explicit endpoint names in the reviewed statement. Even a
# shared label cannot guarantee identical definitions across publications.
ENDPOINT = re.compile(
    OUTCOME.pattern + r"|\b(deaths? from any cause|overall mortality|all[- ]cause death|"
    r"death from cardiovascular causes|primary (?:composite |cardiovascular )?(?:outcome|endpoint)|"
    r"disease[- ]free survival|hospitali[sz]ation)\b",
    re.I,
)


def endpoint(claim):
    labels = set()
    for match in ENDPOINT.finditer(claim):
        name = match.group().casefold().replace("-", " ")
        if name in (
            "overall mortality",
            "death from any cause",
            "deaths from any cause",
            "all cause death",
        ):
            name = "all cause mortality"
        if name == "death from cardiovascular causes":
            name = "cardiovascular mortality"
        labels.add(name)
    return labels.pop() if len(labels) == 1 else None


def checked(rows, checks, sources, plan):
    """Require one cited publication, an accepted statement and an extracted result."""
    selected = defaultdict(set)
    for paper in (plan.get("studyFindings") or {}).get("papers", []):
        selected[paper["source"]].update(paper["results"])
    reading = plan.get("secondReading") or {}
    if not selected or reading.get("status") == "disagree":
        return
    conflicts = {c["source"] for c in checks if c["verdict"] == "conflict"}
    for position, row in enumerate(rows, 1):
        if (
            (position == 1 and reading.get("holdLead"))
            or row["status"] != "support"
            or len(row["citations"]) != 1
        ):
            continue
        (citation,) = row["citations"]
        n = citation["source"]
        if n not in selected or n in conflicts:
            continue
        source = sources[n - 1]
        if source["kind"] not in (PUBMED, PMC) or source.get("publicationAlerts"):
            continue
        check = checks[citation["review"]]
        if any(
            check.get(k)
            for k in ("quantityChecks", "interpretationChecks", "candidateQuote", "siteContext")
        ):
            continue
        result = interval(row["claim"], qualified=True)
        label = endpoint(row["claim"])
        if not result or not label:
            continue
        (measure, point), (level, low, high) = result
        if (
            measure not in ("hazard ratio", "risk ratio", "odds ratio")
            or level != 95
            or not 0 < low < point < high
            or low.adjusted() < -12
            or high.adjusted() > 12
        ):
            continue
        parts = check.get("passages") or [check.get("quote")]
        matches = [
            text
            for text in split_passages(source["excerpt"], comparisons=True)
            if text in selected[n]
            and " ".join(text.split()) in parts
            and result_candidate(text)
            and text.endswith((".", "!", "?"))
            and not text.endswith("...")
            and endpoint(text) == label
            and list(effects(normalize(text), qualified=True)) == [result]
        ]
        if len(matches) == 1:
            yield dict(
                source=n,
                statement=position,
                measure=measure,
                endpoint=label,
                point=str(point),
                low=str(low),
                high=str(high),
                text=matches[0],
            )


def compatible(low, high):
    """Describe only the printed range. The event and reference arm determine benefit."""
    if high < 1:
        return "below 1 throughout"
    if low > 1:
        return "above 1 throughout"
    if high == 1:
        return "below 1 up to and including 1"
    if low == 1:
        return "from 1 up to values above 1"
    return "below, at and above 1"


def explain_ranges(group):
    """Annotate already checked rows without changing the saved source statements."""
    rows = group["items"]
    ranges = []
    for row in rows:
        row["range"] = compatible(Decimal(row["low"]), Decimal(row["high"]))
    if min(Decimal(r["point"]) for r in rows) < 1 < max(Decimal(r["point"]) for r in rows):
        ranges.append("Opposite point estimates alone do not show conflicting effects.")
    if any(Decimal(r["low"]) <= 1 <= Decimal(r["high"]) for r in rows):
        ranges.append(
            "An interval containing 1 is compatible with no difference. It cannot establish equivalence on its own."
        )
    if ranges:
        group["summary"] += " " + " ".join(ranges)


def comparisons(items, records, *, explain=False):
    """One unambiguous result per publication. Suppress possible duplicates."""
    grouped = defaultdict(dict)
    for item in items:
        key = (item["measure"], item["endpoint"], item["source"])
        bounds = tuple(Decimal(item[k]) for k in ("point", "low", "high"))
        grouped[key].setdefault(bounds, item)
    identifiers = defaultdict(set)
    for ref, record in records.items():
        if record.get("kind") not in (PMC, PUBMED):
            continue
        keys = overlap_keys(record)
        if record.get("key") and pmid(record):
            keys.add(("PMID", pmid(record)))
        if doi(record):
            keys.add(("DOI", doi(record)))
        for key in keys:
            identifiers[key].add(ref)
    overlaps = {ref for refs in identifiers.values() if len(refs) > 1 for ref in refs}
    groups = defaultdict(list)
    for (measure, label, ref), estimates in grouped.items():
        if len(estimates) == 1 and ref not in overlaps:
            groups[measure, label].extend(estimates.values())
    for (measure, label), rows in groups.items():
        if len(rows) < 2:
            continue
        points = [Decimal(r["point"]) for r in rows]
        if min(points) < 1 < max(points):
            summary = "Point estimates fall on opposite sides of 1."
        elif max(points) < 1:
            summary = "All displayed point estimates fall below 1."
        elif min(points) > 1:
            summary = "All displayed point estimates exceed 1."
        else:
            summary = "At least one displayed point estimate equals 1."
        includes = sum(Decimal(r["low"]) <= 1 <= Decimal(r["high"]) for r in rows)
        summary += f" Intervals including 1 (the null value) · {includes} of {len(rows)}."
        group = dict(measure=measure, endpoint=label, items=rows, summary=summary, limits=LIMITS)
        if explain:
            group["items"] = [dict(row) for row in rows]
            explain_ranges(group)
        yield group
