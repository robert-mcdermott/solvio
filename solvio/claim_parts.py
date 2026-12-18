"""Bind each part of a scientific statement to evidence on either side."""

import re

from . import claim_audit, study_findings

BASE_PROMPT = """
Also review each numbered claim in claims in the context of its original sentence.
Search ALL papers for counterevidence, including uncited papers. Add a required JSON
field "evidence" keyed by every claim ID. Each value is [supporting, opposing].
Each side lists up to two [paper number, passage ID] pairs. Use [] for no match.
Example: "evidence":{"1":[[[1,3]],[[2,8]]],"2":[[],[]]}.
Select only complete observed result sentences that directly support or contradict
that specific part, respecting negation, population, comparator, outcome, time and
direction. Distinguish any association from an increase. An association cannot
establish cause. Different populations or endpoints, lack of data and a difference
in statistical significance alone are NOT opposing evidence. A null result can
contradict a claim that the study detected a benefit, but cannot prove equivalence.
Check general conclusions across studies. For a statement explicitly about one
study, only results for that study can confirm or contradict what it reported.
Do not copy prose or supply your own claim text."""

PROMPT = (
    BASE_PROMPT
    + """
Opposing means an incompatible observed finding, not a reason for caution.
If the study leaves both a claim and its opposite possible, return [[],[]].
For instance an imprecise null result neither supports nor contradicts equivalence.
An observational association by itself neither confirms nor refutes causation.
Flag such overreach under interpretation."""
)

# Leave ranges, lists of outcomes and joint comparisons intact. The reviewer
# sees the full answer as well as each clause, including shared subjects.
PREDICATE = (
    r"\b(?:increased|decreased|improved|reduced|prevented|caused|predicted|did|was|were|"
    r"declined|worsened|rose|fell|changed|differed|showed|found|had|lowered|raised|"
    r"remained|failed|demonstrated|established)\b"
)
VERB = re.compile(PREDICATE, re.I)
BOUNDARY = re.compile(
    r";\s+|,?\s+(?:but|whereas|yet)\s+|,?\s+(and)\s+(?=(?:[\w-]+\s+){0,4}" + PREDICATE + ")",
    re.I,
)
LIMIT = 12
SIDES = ("supporting", "opposing")


def clauses(text):
    # Keep statistical qualifiers (e.g. estimates and intervals) with their outcome.
    start = 0
    for match in BOUNDARY.finditer(text):
        prefix = text[start : match.start()]
        if prefix.count("(") != prefix.count(")") or prefix.count("[") != prefix.count("]"):
            continue
        if match[1] and not VERB.search(prefix):
            continue  # e.g. "Fatigue and sleep improved" shares a single predicate.
        yield prefix.strip()
        start = match.end()
    yield text[start:].strip()


def complete_result(text):
    return (
        isinstance(text, str)
        and study_findings.result_candidate(text)
        and text.endswith((".", "?", "!"))
        and not text.endswith("...")
    )


def split(answer, version):
    items = []
    for statement, refs in claim_audit.statements(answer, version=version):
        text = claim_audit.CITATION.sub("", statement).strip().removeprefix("- ").strip()
        text = re.sub(r"\s+([,.!?;])", r"\1", text)
        if len(statement) > claim_audit.CLAIM_LENGTH:
            return []
        for part in clauses(text):
            if not re.search(r"\w", part):
                continue
            if len(items) == LIMIT:
                return []  # Never present a partial decomposition as complete.
            items.append(dict(statement=statement, text=part, citations=refs))
    return items


def request(items):
    return {str(i): item["text"] for i, item in enumerate(items, 1)}


def bind(items, raw, papers):
    if not items or not isinstance(raw, dict) or raw.keys() != request(items).keys():
        raise ValueError("Missing claim checks")
    rows = []
    for i, item in enumerate(items, 1):
        selection = raw[str(i)]
        if not isinstance(selection, list) or len(selection) != 2:
            raise ValueError("Expected both sides")
        row = dict(item)
        used = set()
        for side, refs in zip(SIDES, selection, strict=True):
            if not isinstance(refs, list) or len(refs) > 2:
                raise ValueError("Invalid evidence count")
            row[side] = []
            for ref in refs:
                if (
                    not isinstance(ref, list)
                    or len(ref) != 2
                    or any(type(n) is not int for n in ref)
                ):
                    raise ValueError("Invalid evidence ID")
                n, k = ref
                text = papers.get(n, {}).get(k)
                if not complete_result(text) or (n, text) in used:
                    raise ValueError("Invalid or repeated result passage")
                used.add((n, text))
                row[side].append(dict(source=n, passage=k, text=text))
        rows.append(row)
    return rows


def verify(rows, answer, version, papers):
    """Rebuild saved clauses and quotations from the answer and original papers."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= LIMIT:
        raise ValueError("Invalid claim checks")
    try:
        raw = {
            str(i): [[[p["source"], p["passage"]] for p in row[side]] for side in SIDES]
            for i, row in enumerate(rows, 1)
        }
    except (KeyError, TypeError) as exc:
        raise ValueError("Invalid saved passage") from exc
    if rows != bind(split(answer, version), raw, papers):
        raise ValueError("Changed claim evidence")
