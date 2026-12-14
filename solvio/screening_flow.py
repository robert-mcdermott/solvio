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


def summary(items, exclusions, conflicts=()):
    """Resolutions count screened entries. Exclusions and holds count distinct PMIDs."""
    resolved = Counter()
    for item in items:
        for uid, first in item.first["choices"].items():
            second = item.second["choices"][uid]
            if "Defer" in (first, second):
                resolved["deferred"] += 1
            elif first != second:
                resolved["inclusion" if "Include" in (first, second) else "reason"] += 1

    excluded = Counter()
    for reasons in exclusions:
        if len(reasons) != 1:
            label = "Different reasons across screenings"
        else:
            reason = next(iter(reasons))
            label = reason if reason in EXCLUSIONS else "Unspecified"
        excluded[label] += 1

    held = Counter()
    for conflict in conflicts:
        if conflict["decisions"] and conflict["texts"]:
            held["both"] += 1
        else:
            held["decision" if conflict["decisions"] else "text"] += 1
    return {"resolutions": dict(resolved), "exclusions": dict(excluded), "holds": dict(held)}
