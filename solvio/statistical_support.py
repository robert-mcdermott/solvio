"""Check explicit statistical labels before accepting a proposed support verdict.

Bind intervals only when printed next to an estimate in the same passage.
Never infer significance from an interval or assign a conflict verdict here.
"""

import re
from decimal import Decimal

VALUE = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d{1,4})?(?!\w|\.\d)"
TEST = re.compile(
    r"\b(?:(?P<adjusted>(?:fdr|bh|bonferroni)[ -]adjusted|adjusted|corrected)\s+)?"
    r"p(?:[ -]?value)?\s*(?P<op><=|>=|[<>:=]|was\b|of\b)\s*(?P<num>" + VALUE + r")"
)
MEASURES = {
    "hr": "hazard ratio",
    "rr": "risk ratio",
    "relative risk": "risk ratio",
    "β": "beta",
    "md": "mean difference",
}
EFFECT = re.compile(
    r"\b(?P<kind>hazard ratio|odds ratio|relative risk|risk ratio|mean difference|"
    r"hr|rr|beta|β|md)\b(?: was| of)?\s*[,=:]?\s*(?P<point>" + VALUE + r")"
)
INTERVAL = re.compile(
    r"[\s,;(\[]*(?P<level>\d{1,2}(?:\.\d+)?)\s*(?:%|percent)\s*"
    r"(?:ci|confidence interval)\b[\s,:=(\[]*(?P<lo>" + VALUE + r")"
    r"\s*(?:to|through|[-–—,])\s*(?P<hi>" + VALUE + r")"
)
POSITIVE = re.compile(
    r"\b(?:statistically significant|reached statistical significance|achieved statistical significance)\b"
)
NEGATIVE = re.compile(
    r"\b(?:not (?:statistically )?significant|no (?:statistically )?significant|"
    r"non[- ]?significant|did not (?:reach|achieve) statistical significance)\b"
)


def decimal_notation(text):
    # Some journals use a centred decimal point. Preserve units and spaced products.
    return re.sub(r"(?<=\d)·(?=\d)", ".", text)


def normalize(text):
    text = decimal_notation(text)
    text = re.sub(r"\*([pP])\*", r"\1", text.replace("**", ""))
    # Preserve the measure when abstracts repeat it in abbreviated form.
    text = re.sub(r"\b(relative risk|risk ratio)\s*\[RR\]", r"\1", text, flags=re.I)
    text = re.sub(r"\bhazard ratio\s*\[HR\]", "hazard ratio", text, flags=re.I)
    text = re.sub(r"\bconfidence interval\s*\[CI\]", "confidence interval", text, flags=re.I)
    text = re.sub(r"\bOR\b(?=\s*(?:was |of |[,=:]?\s*[.\d]))", "odds ratio", text)
    return " ".join(text.lower().replace("−", "-").replace("≤", "<=").replace("≥", ">=").split())


def probability_notation(text):
    """Canonicalize .05 and 0.05 only for a labeled probability, never a measurement."""
    return re.sub(
        r"(?<!\w)(\*{0,2}p\*{0,2}(?:[ -]?value)?\s*(?:<=|>=|[≤≥<>:=]|was\b|of\b)\s*)\.(?=\d)",
        r"\g<1>0.",
        text,
        flags=re.I,
    )


QUALIFIED_RATIO = re.compile(
    r"\b(hazard ratio|risk ratio|odds ratio|relative risk) (?:with|for) (?:the )?"
    r"(?:intensive|standard) (?:treatment|control|therapy)(?=\s*[,=:]?\s*\d)"
)


def effects(text, *, qualified=False):
    # Preserve the original parser for saved report versions. Keep all
    # treatment qualifiers in the source and in the actual citation review.
    if qualified:
        text = QUALIFIED_RATIO.sub(r"\1", text)
    for m in EFFECT.finditer(text):
        kind = m["kind"]
        ci = INTERVAL.match(text, m.end())
        yield (
            (MEASURES.get(kind, kind), Decimal(m["point"])),
            tuple(map(Decimal, ci.groups())) if ci else None,
        )


# Explicit comparison labels may intervene between a measure and its number.
# Keep this grammar out of frozen report parsers. It checks numeric binding only.
COMPARISON_RATIO = re.compile(
    r"\b(hazard ratio|risk ratio|odds ratio|relative risk) (?:with|for) (?:the )?"
    r"(?:intensive|standard)(?: (?:treatment|control|therapy))? (?:versus|vs\.?) "
    r"(?:the )?(?:intensive|standard) (?:treatment|control|therapy)(?= (?:was )?\d|[,=:]\s*\d)"
)


def comparison_effects(text):
    return effects(COMPARISON_RATIO.sub(r"\1", text), qualified=True)


def probabilities(text):
    for m in TEST.finditer(text):
        op = "=" if m["op"] in (":", "was", "of") else m["op"]
        label = (m["adjusted"] or "").replace("-", " ").split()
        adjustment = label[0] if len(label) > 1 else "adjusted" if label else "raw"
        yield op, Decimal(m["num"]), adjustment


def statistical_checks(claim, parts):
    claim = normalize(claim)
    parts = [normalize(s) for s in parts]
    notes = []
    results = {entry for part in parts for entry in comparison_effects(part)}
    for effect, interval in comparison_effects(claim):
        if not any(pair == effect for pair, _ in results):
            notes.append(
                "Check the effect measure. The selected text does not pair that estimate with the same statistical measure."
            )
        elif interval and (effect, interval) not in results:
            notes.append(
                "Check the confidence interval. The same estimate, level and bounds must appear together in one passage."
            )
    observed = {test for part in parts for test in probabilities(part)}
    for op, num, adjusted in probabilities(claim):
        if not any(
            (op, num) == (bound, value)
            and (adjusted == label or (adjusted == "adjusted" and label != "raw"))
            for bound, value, label in observed
        ):
            notes.append(
                "Check the p-value. Verify the inequality, value and multiple-testing adjustment against the selected passage."
            )
    if (
        POSITIVE.search(claim)
        and not NEGATIVE.search(claim)
        and any(NEGATIVE.search(part) for part in parts)
        and not any(POSITIVE.search(part) and not NEGATIVE.search(part) for part in parts)
    ):
        notes.append("Check significance. The selected text describes a nonsignificant result.")
    return list(dict.fromkeys(notes))
