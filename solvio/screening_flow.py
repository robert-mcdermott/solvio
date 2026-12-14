"""Aggregate final decisions without copying ballots or non-selected PMIDs into chat."""

from collections import Counter

# Keep the order used by saved screenings and PostgreSQL approval checks.
EXCLUSIONS = [
    "Population",
    "Intervention or exposure",
    "Comparator",
    "Outcome",
    "Study design",
    "Follow-up period",
    "Duplicate cohort",
    "Insufficient detail",
    "Five-study limit",
    "Other",
]


def resolution_kind(item, uid):
    first, second = item.first["choices"][uid], item.second["choices"][uid]
    if "Defer" in (first, second):
        return "deferred"
    if first != second:
        return "inclusion" if "Include" in (first, second) else "reason"
    return None


def exclusion_label(reasons):
    if len(reasons) != 1:
        return "Different reasons across screenings"
    reason = next(iter(reasons))
    return reason if reason in EXCLUSIONS else "Unspecified"


def hold_kind(conflict):
    if conflict["decisions"] and conflict["texts"]:
        return "both"
    return "decision" if conflict["decisions"] else "text"


def summary(items, exclusions, conflicts=()):
    """Resolutions count screened entries. Exclusions and holds count distinct PMIDs."""
    resolved = Counter(
        kind
        for item in items
        for uid in item.first["choices"]
        if (kind := resolution_kind(item, uid))
    )
    excluded = Counter(map(exclusion_label, exclusions))
    held = Counter(map(hold_kind, conflicts))
    return {"resolutions": dict(resolved), "exclusions": dict(excluded), "holds": dict(held)}


def audit(items, rounds, groups, excluded, conflicts=()):
    """Project-only detail. Follow the preview order even when the database returns another."""
    holds = {c["pmid"]: hold_kind(c) for c in conflicts}
    papers = []
    for uid, occurrences in groups.items():
        entries = [
            {
                "round": n,
                "title": paper.get("title", ""),
                "choice": "Include" if choice == "Include" else exclusion_label({choice}),
                "resolution": resolution_kind(items[n - 1], uid),
            }
            for n, paper, choice in occurrences
        ]
        papers.append(
            {
                "pmid": uid,
                "entries": entries,
                "excluded": exclusion_label(excluded[uid]) if uid in excluded else None,
                "hold": holds.get(uid),
            }
        )
    return {
        "rounds": [{"id": r["id"], "finalized": r["finalized"]} for r in rounds],
        "papers": papers,
    }
