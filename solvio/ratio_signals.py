"""Conservative leads for human comparison of explicitly labelled point estimates."""

import re
from itertools import combinations

from .statistical_support import effects, normalize
from .study_comparison import overlap_keys
from .study_passages import split_passages

OUTCOME = re.compile(
    r"\b(coronary heart disease|CHD|all[- ]cause mortality|cardiovascular mortality|"
    r"overall survival|progression[- ]free survival|myocardial infarction|ischemic stroke)\b",
    re.I,
)
MEASURE = r"(?i:hazard ratio|risk ratio|relative risk|odds ratio)|HR|RR|OR"
VALUE = r"([0-9]{1,3}\.\d+)(?![\d%a-zA-Z–-])"
RATIO = re.compile(r"\b(" + MEASURE + r")\b(?: was| of)?\s*[,=:]?\s*" + VALUE)
TABLE = re.compile(r"(?i:hazard ratios)\b[^:]{0,110}:\s*([^,;]+),\s*" + VALUE)
NAMES = {
    "hr": "hazard ratio",
    "rr": "risk ratio",
    "relative risk": "risk ratio",
    "or": "odds ratio",
}


def estimates(excerpt):
    expanded = re.search(r"coronary heart disease\s*\(CHD\)", excerpt, re.I)
    found = {}
    for text in split_passages(excerpt):
        if len(text) > 1200 or re.search(
            r"\b(?:hypothetical|assumed|expected|powered|detect|target|planned|simulated|not|no)\b",
            re.split(r"\b(?:as )?compared (?:with|to)\b", text, maxsplit=1, flags=re.I)[0],
            re.I,
        ):
            continue
        # A list of estimates can only bind the first estimate to the first
        # named endpoint. Never carry a label across a list separator.
        table = TABLE.search(text)
        if table:
            if not OUTCOME.fullmatch(table[1]):
                continue
            endpoint, measure, value = table[1], "hazard ratio", table[2]
        else:
            outcomes = list(OUTCOME.finditer(text))
            matches = list(RATIO.finditer(text))
            if len(outcomes) != 1 or not matches:
                continue
            first = matches[0]
            if (
                outcomes[0].start() > first.start()
                or ";" in text[outcomes[0].end() : first.start()]
            ):
                continue
            if len(matches) > 1 and any(
                (float(m[2]) - 1) * (float(first[2]) - 1) <= 0 or m[1] != first[1]
                for m in matches[1:]
            ):
                continue
            endpoint, measure, value = outcomes[0][0], first[1].lower(), first[2]
        outcome = endpoint.lower().replace("-", " ")
        if outcome == "chd":
            if not expanded:
                continue
            outcome = "coronary heart disease"
        measure = NAMES.get(measure, measure)
        item = (measure, float(value) > 1, text)
        if float(value) in (0, 1) or (outcome in found and found[outcome] != item):
            found[outcome] = None
        else:
            found[outcome] = item
    return {key: item for key, item in found.items() if item}


def interval_side(measure, above, text):
    """Only interpret a single, adjacent, internally consistent 95% interval."""
    estimates = list(effects(normalize(text)))
    if len(estimates) != 1 or TABLE.search(text):
        return None
    (name, point), bounds = estimates[0]
    if name != measure or not bounds or bounds[0] != 95 or (point > 1) != above:
        return None
    _, low, high = bounds
    if not 0 < low < point < high:
        return None
    return "includes" if low <= 1 <= high else "excludes"


def reconcile(left, right):
    m, n = left[0], right[0]
    if m != n:
        return (
            "The effect measures differ. Check which event, exposure and reference group "
            "each estimate describes before comparing directions."
        )
    a, b = interval_side(*left), interval_side(*right)
    if not a or not b:
        return (
            "At least one matching 95% interval could not be isolated. "
            "Check the precision and reference groups in both reports."
        )
    if a != b:
        return (
            f"The first 95% interval {a} 1 and the second {b} 1. "
            "This difference alone does not show that the effects differ."
        )
    if a == "includes":
        return (
            "Both 95% intervals include 1. Both estimates remain compatible with "
            "the null and neither establishes equivalence."
        )
    return (
        "Both 95% intervals exclude 1 in opposite directions. Verify comparator order, "
        "population and follow-up before considering a genuine disagreement."
    )


def pairs(records, *, explain=False, precision_only=False):
    candidates = []
    for ref, round_id, source in records:
        hits = estimates(source.get("excerpt", ""))
        if hits:
            candidates.append((ref, round_id, overlap_keys(source), hits))
    for (a, i, keys, left), (b, j, other, right) in combinations(candidates, 2):
        if a == b or keys & other:
            continue
        for outcome in sorted(left.keys() & right.keys()):
            m, x, text = left[outcome]
            n, y, quote = right[outcome]
            if precision_only:
                if (
                    x == y
                    and m == n
                    and {interval_side(*left[outcome]), interval_side(*right[outcome])}
                    == {"includes", "excludes"}
                ):
                    reason = (
                        f"Point estimates on the same side of 1 · {m}. "
                        + reconcile(left[outcome], right[outcome])
                        + " Check reference groups, populations and timing."
                    )
                    yield (i == j, outcome, a, b, i, j, reason, text, quote)
                continue
            if x == y:
                continue
            measures = m if m == n else m + " vs " + n + " (different measures)"
            reason = f"Point estimates on opposite sides of 1 · {measures}. Check reference groups, timing, design and intervals. Direction alone cannot establish a conflict."
            if explain:
                reason = (
                    f"Point estimates on opposite sides of 1 · {measures}. "
                    + reconcile(left[outcome], right[outcome])
                    + " Solvio did not test for between-study differences."
                )
            yield (i == j, outcome, a, b, i, j, reason, text, quote)
