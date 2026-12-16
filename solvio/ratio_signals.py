"""Conservative leads for human comparison of explicitly labelled point estimates."""

import re
from itertools import combinations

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


def pairs(records):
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
            if x == y:
                continue
            measures = m if m == n else m + " vs " + n + " (different measures)"
            reason = f"Point estimates on opposite sides of 1 · {measures}. Check reference groups, timing, design and intervals. Direction alone cannot establish a conflict."
            yield (i == j, outcome, a, b, i, j, reason, text, quote)
