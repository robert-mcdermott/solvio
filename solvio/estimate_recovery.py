"""Recover a study's own result without transferring support to a broader claim."""

import re

from . import statistical_support as stats
from .statistical_support import effects, normalize
from .study_passages import split_passages


def interval(text, *, qualified=False, trial=False):
    """Require one unambiguous labelled estimate with an adjacent two-sided interval."""
    normalized = normalize(text)
    matches = list(effects(normalized, qualified=qualified))
    if trial:
        # Preserve duplicate detection and reject mixtures of labelled results.
        parsed = stats.trial_effects(normalized)
        if (
            len(parsed) != 1
            or len(list(stats.comparison_effects(normalized))) > 1
            or len(list(stats.arm_effects(normalized))) > 1
        ):
            return None
        matches = list(parsed)
    if len(matches) != 1 or matches[0][1] is None:
        return None
    (kind, point), (level, low, high) = matches[0]
    if not 0 < level < 100 or not low <= point <= high:
        return None
    if kind in {"risk ratio", "hazard ratio", "odds ratio"} and low < 0:
        return None
    return matches[0]


def same_arm(claim, text, context, source):
    """Never use a dose on another arm to recover a match on the ratio alone."""
    claim, result = stats.dose_units(normalize(claim)), stats.dose_units(normalize(text))
    doses = stats.doses(claim)
    if not doses or stats.doses(result):
        return doses <= stats.doses(result) and not stats.arm_mismatch(claim, [result])
    # For a named single-dose treatment the selected methods sentence can
    # identify the arm. Only the complete results sentence is returned.
    if not context or context not in split_passages(source["excerpt"], comparisons=True):
        return False
    methods = stats.dose_units(normalize(context))
    groups = re.findall(r"\b([a-z]{4,}) (?:arm|group)\b", result)
    comparators = stats.COMPARATOR.findall(claim)
    if not re.search(r"\b(?:assigned|randomized|randomised)\b", methods):
        return False
    match = re.search(r"\b([a-z]{4,}) (" + stats.DOSE.pattern + r")", claim)
    if not match or len(doses) != 1:
        return False
    # Methods and results must explicitly name the same two arms in
    # order. Repeated doses or a missing comparator leave this unresolved.
    assignments = list(
        re.finditer(r"\b([a-z]{4,}) (?:at a dose of )?(" + stats.DOSE.pattern + r")", methods)
    )
    return (
        len(assignments) == len(list(stats.DOSE.finditer(methods))) == 2
        and len(set(groups)) == len(groups) == 2
        and groups == [item[1] for item in assignments]
        and groups[0] == match[1]
        and comparators == groups[1:]
        and stats.doses(assignments[0][2]) == doses
        and not re.search(r"\b(?:not|except|without|subgroup|excluded)\b", methods)
    )


def recover(rows, reading, reviews, *, qualified=False, trial=None):
    """Use the overlap of extraction, claim review and a draft-blind reading.

    resultPassages has already been rebound to the full, unflagged source
    sentence. Never use the draft as the wording of a recovered finding.
    """
    if reading.get("status") not in {"inspect", "agree", "unresolved"}:
        return []
    context = {}
    if trial:
        context = {
            row["source"]: row.get("context")
            for row in (trial["plan"].get("studyFindings") or {}).get("papers", [])
        }

    def parse(text):
        return interval(text, qualified=qualified, trial=bool(trial))

    blind = {(p["source"], p["text"]) for p in reading["passages"] if p["result"]}
    conflicts = {c["source"] for c in reviews if c["verdict"] == "conflict"}
    seen = {
        (c["source"], parse(row["claim"]))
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
        estimate = parse(row["claim"])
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
                if (source, text) in blind
                and parse(text) == estimate
                and (
                    not trial
                    or same_arm(
                        row["claim"], text, context.get(source), trial["sources"][source - 1]
                    )
                )
            ]
            if len(matches) != 1:
                continue
            found.append({"statement": n, "source": source, "text": matches[0]})
            seen.add((source, estimate))
    return found
