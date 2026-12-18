"""Recover a study's own result without transferring support to a broader claim."""

from .statistical_support import effects, normalize


def interval(text, *, qualified=False):
    """Require one unambiguous labelled estimate with an adjacent two-sided interval."""
    matches = list(effects(normalize(text), qualified=qualified))
    if len(matches) != 1 or matches[0][1] is None:
        return None
    (kind, point), (level, low, high) = matches[0]
    if not 0 < level < 100 or not low <= point <= high:
        return None
    if kind in {"risk ratio", "hazard ratio", "odds ratio"} and low < 0:
        return None
    return matches[0]


def recover(rows, reading, reviews, *, qualified=False):
    """Use the overlap of extraction, claim review and a draft-blind reading.

    resultPassages has already been rebound to the full, unflagged source
    sentence. Never use the draft as the wording of a recovered finding.
    """
    if reading.get("status") not in {"inspect", "agree", "unresolved"}:
        return []
    blind = {(p["source"], p["text"]) for p in reading["passages"] if p["result"]}
    conflicts = {c["source"] for c in reviews if c["verdict"] == "conflict"}
    seen = {
        (c["source"], interval(row["claim"], qualified=qualified))
        for row in rows
        if row["status"] == "support"
        for c in row["citations"]
    }
    found = []
    for n, row in enumerate(rows, 1):
        if row["status"] not in {"unclear", "partial"} or row["omitted"]:
            continue
        if n == 1 and reading.get("holdLead"):
            continue
        estimate = interval(row["claim"], qualified=qualified)
        if not estimate:
            continue
        for c in row["citations"]:
            source = c["source"]
            if source in conflicts or (source, estimate) in seen or not c.get("resultPassages"):
                continue
            check = reviews[c["review"]]
            if check.get("interpretationChecks") or check.get("siteContext"):
                continue
            matches = [
                text
                for text in c["resultPassages"]
                if (source, text) in blind and interval(text, qualified=qualified) == estimate
            ]
            if len(matches) != 1:
                continue
            found.append({"statement": n, "source": source, "text": matches[0]})
            seen.add((source, estimate))
    return found
