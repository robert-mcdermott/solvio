"""Context and numerical checks for a single cited trial, with no inferred estimands."""

import re
from decimal import Decimal

from .statistical_support import INTERVAL, normalize, trial_effects

# Do not match a generic rate, hazard or relative risk as a rate ratio.
POINT = re.compile(
    r"\b(rate ratio|efficacy)(?: for [\w -]{1,60} versus [\w -]{1,40})?"
    r"(?: was| of)?[, :=]+([+-]?\d+(?:\.\d+)?)(%?)(?![\w%]|\.\d)"
)
COUNTS = re.compile(r"\b([1-9]\d*) of ([1-9]\d*) (?:patients )?\((\d+(?:\.\d+)?)%\)")
RR = re.compile(r"\brelative risk, (\d+\.\d{2})(?=[;)])")


def estimates(text):
    text = normalize(text)
    for m in POINT.finditer(text):
        if (m[1] == "efficacy") != bool(m[3]):
            continue
        bounds = INTERVAL.match(text, m.end())
        yield (m[1], Decimal(m[2]), tuple(map(Decimal, bounds.groups())) if bounds else None)


def mismatched(claim, parts):
    """A percentage effect and its limits must come from the same result."""
    expected = set(estimates(claim))
    if not expected:
        return False
    observed = {e for part in parts for e in estimates(part)}
    return any(
        not any(
            a == name and b == point and (limits is None or c == limits) for a, b, c in observed
        )
        for name, point, limits in expected
    )


def count_note(text, claim):
    """Compare a printed RR with explicit arm counts. Never substitute or infer adjustment."""
    text = normalize(text)
    ratios = list(RR.finditer(text))
    counts = list(COUNTS.finditer(text))
    if (
        len(ratios) != 1
        or len(counts) != 2
        or "as compared with" not in text[counts[0].end() : counts[1].start()]
        or ratios[0].start() < counts[1].end()
        or re.search(r"[.!?] ", text[counts[0].start() : ratios[0].start()])
    ):
        return ""
    reported = Decimal(ratios[0][1])
    qualified = re.sub(
        r"\brelative risk (?:with|for) [\w -]{1,48} versus [\w -]{1,48} was ",
        "relative risk ",
        normalize(claim),
    )
    if not any(
        effect == ("risk ratio", reported) and ci
        for effect, ci in trial_effects(text) & trial_effects(qualified)
    ):
        return ""
    risks = []
    for match in counts:
        n, total, percent = match.groups()
        risk = Decimal(n) / Decimal(total)
        if risk > 1 or abs(100 * risk - Decimal(percent)) > Decimal("0.05"):
            return ""
        risks.append(risk)
    crude = risks[0] / risks[1]
    if abs(crude - reported) <= Decimal("0.005") or (crude - 1) * (reported - 1) <= 0:
        return ""
    return (
        f"The paper reports a relative risk of {reported}. The unadjusted ratio from the "
        f"two reported event counts and denominators is about {crude:.2f}. "
        "Check the estimation method before comparing these values."
    )


def context(papers, facts):
    """Select only verbatim trial design text and separately label any arithmetic."""
    parts = papers[1]
    start = parts.get(1, "")
    if not start.startswith("METHODS: ") or not re.search(r"\brandomly assigned\b", start, re.I):
        return []
    notes = []
    # Keep the enrollment criteria attached to the actual population. Avoid
    # clipping sentences, including negative eligibility criteria.
    if 20 <= len(start) <= 420 and start.endswith("."):
        notes.append(start.removeprefix("METHODS: "))
    endpoint = parts.get(2, "")
    if (
        notes
        and len(endpoint) <= 280
        and endpoint.endswith(".")
        and re.match(r"The primary (?:efficacy )?(?:outcome|end ?point) was ", endpoint, re.I)
        and re.search(r"\b(?:total number|subsequent|recurrent|first and)\b", endpoint, re.I)
    ):
        notes.append(endpoint)
    for fact in facts:
        if (note := count_note(fact["evidence"], fact["claim"])) and note not in notes:
            notes.append(note)
    return notes
