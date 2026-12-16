"""Conservative checks against one saved observation and retained text only."""

import re
from decimal import Decimal

from .statistical_support import effects, normalize, probabilities
from .study_passages import split_passages

RS = re.compile(r"\brs[1-9][0-9]{0,11}\b", re.I)
# Selection details are rendered by Association.select, never model-generated.
SAVED = re.compile(r" · effect allele ([ACGT]) vs ([ACGT]) · (OR|beta) ([^ ]+) · ")
PAIR = re.compile(r"\b([ACGT])\s+(?i:vs\.?|versus)\s+([ACGT])\b")
LINK = re.compile(
    r"\b(?:replicat\w*|confirm\w*|reproduc\w*|contradict\w*|corroborat\w*|"
    r"concordan\w*|discordan\w*|same direction|opposite direction|"
    r"(?:dis)?agree\w* with|consistent with|align\w* with|conflict\w* with)\b",
    re.I,
)
UPLOAD = re.compile(
    r"\b(?:upload\w*|our|your|selected|saved|input|user[ -]supplied|researcher[ -]supplied)\b", re.I
)


def identifier(ref):
    label = ref["observation"]["label"]
    if ref["kind"] == "association" and RS.fullmatch(label):
        return re.compile(r"\b" + re.escape(label) + r"\b", re.I)
    if ref["kind"] in ("volcano", "proteomics") and re.fullmatch(
        r"(?=[\w.-]*[A-Za-z])[A-Za-z0-9][A-Za-z0-9._-]{1,63}", label
    ):
        return re.compile(r"(?<![\w-])" + re.escape(label) + r"(?![\w-]|\.\w)")
    return None


def direction(detail, passage):
    """Check printed signs only. Never flip strands, swap alleles or infer replication."""
    saved = SAVED.search(detail)
    if not saved:
        return "The saved result lacks a single-base allele pair or an effect estimate."
    ea, other, measure, value = saved.groups()
    if len(RS.findall(passage)) != 1:
        return "Multiple variant mentions. Check which result belongs to the selection."
    if {ea, other} in ({"A", "T"}, {"G", "C"}):
        return "Strand-ambiguous allele pair. Check harmonization manually."
    pairs = PAIR.findall(passage)
    estimates = list(effects(normalize(passage)))
    if len(pairs) != 1 or len(estimates) != 1 or ";" in passage:
        return (
            "Need one explicit allele contrast (e.g. A vs C) and one effect in the same sentence."
        )
    if pairs[0] != (ea, other):
        return "Alleles or their order differ. No automated reversal."
    (kind, point), _ = estimates[0]
    if kind != ("odds ratio" if measure == "OR" else "beta"):
        return "Effect measures differ. Check the analysis scale."
    null = 1 if measure == "OR" else 0
    observed = Decimal(value)
    if observed == null or point == null or (measure == "OR" and point <= 0):
        return "No comparable direction. Check the estimates."
    sign = "Same" if (point > null) == (observed > null) else "Opposite"
    return f"{sign} side of the null ({measure} {null}) for the printed allele order. Check coding and uncertainty."


def comparisons(ref, records):
    pattern = identifier(ref)
    if not pattern:
        return []
    checks = []
    for n, record in enumerate(records, 1):
        matches = [s for s in split_passages(record["excerpt"]) if pattern.search(s)]
        if not matches and not pattern.search(record["title"]):
            continue
        reason = "Identifier appears only in the title."
        passage = matches[0] if matches else ""
        if record.get("publicationAlerts"):
            reason = "Publication alert. Review the original record."
        elif matches and ref["kind"] == "association":
            candidates = [s for s in matches if next(effects(normalize(s)), None)]
            if len(candidates) > 1:
                reason = (
                    "Multiple passages with estimates. Check endpoints and populations separately."
                )
            else:
                passage = next(iter(candidates), passage)
                reason = direction(ref["observation"]["detail"], passage)
        elif matches:
            reason = "Label match only. Check analyte identity, assay, contrast and units."
        if len(passage) > 600:
            reason = "Long passage. Inspect the source for context."
            passage = ""
        checks.append(dict(source=n, reason=reason, passage=passage))
    return checks


def attribution(claim, passages):
    """An estimate, its allele order and a p-value must stay with their variant."""
    statement = normalize(claim)
    estimates = [e for e, _ in effects(statement)]
    tests = list(probabilities(statement))
    pairs = PAIR.findall(claim)
    if not (estimates or tests or pairs):
        if any(len(RS.findall(s)) > 1 for s in passages):
            return "Several variants are mentioned together. Check attribution to the selected variant."
        return None
    for s in passages:
        if len(RS.findall(s)) != 1:
            continue
        text = normalize(s)
        if estimates and (len(estimates) != 1 or [e for e, _ in effects(text)] != estimates):
            continue
        if tests and (len(tests) != 1 or list(probabilities(text)) != tests):
            continue
        if pairs and (len(pairs) != 1 or PAIR.findall(s) != pairs):
            continue
        return None
    return "Check attribution. The selected variant and claimed statistics or allele order could not be matched unambiguously in one sentence."


def verify(ref, rows):
    """Only downgrade verdicts. Contextual findings about other entities are allowed."""
    pattern = identifier(ref)
    for row in rows:
        quote = row["quote"] or row.get("candidateQuote")
        if not quote:
            continue
        claim = row["claim"]
        notes = []
        named = pattern and pattern.search(claim)
        if UPLOAD.search(claim) and (LINK.search(claim) or named):
            notes.append(
                "A paper alone cannot establish agreement or disagreement with an uploaded finding. Check the endpoint, population and contrast."
            )
        implicit_effect = (
            ref["kind"] == "association"
            and not RS.search(claim)
            and (
                next(effects(normalize(claim)), None) or next(probabilities(normalize(claim)), None)
            )
        )
        if pattern and (named or implicit_effect or UPLOAD.search(claim)):
            passages = [
                s
                for part in row.get("passages", [quote])
                for s in split_passages(part)
                if pattern.search(s)
            ]
            if not passages:
                notes.append("The proposed passage lacks the exact selected identifier.")
            elif ref["kind"] == "association" and (reason := attribution(claim, passages)):
                notes.append(reason)
        if notes:
            row.setdefault("interpretationChecks", []).extend(notes)
            row.update(verdict="unclear", candidateQuote=quote, quote="")
