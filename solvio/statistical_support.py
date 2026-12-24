"""Check explicit statistical labels before accepting a proposed support verdict.

Bind intervals only when printed next to an estimate in the same passage.
Never infer significance from an interval or assign a conflict verdict here.
"""

import re
from decimal import Decimal

from . import grouped_estimates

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
BOUNDS = (
    r"(?:ci|confidence interval)\b[\s,:=(\[]*(?P<lo>" + VALUE + r")"
    r"\s*(?:to|through|[-–—,])\s*(?P<hi>" + VALUE + r")"
)
INTERVAL = re.compile(r"[\s,;(\[]*(?P<level>\d{1,2}(?:\.\d+)?)\s*(?:%|percent)\s*" + BOUNDS)
UNSPECIFIED = re.compile(r"[\s,;(\[]*" + BOUNDS)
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


# Keep these readers separate from the historical comparison/replay grammar.
# Bind only explicit dose labels, never the position of a number in a list.
DOSE = re.compile(r"(?<![\w.+-])(\d+(?:\.\d+)?)[ -]?(mg|mcg|µg|μg|g|iu)(/kg|/m2|/m²)?\b(?!/kg|/m)")
RATIO = r"hazard ratio|relative risk|risk ratio|odds ratio|hr|rr"
FOR_ARM = re.compile(
    rf"\b(?P<kind>{RATIO}) for (?P<label>[^,;()\[\]]{{1,80}}?)(?:,|(?<= death)) (?P<point>{VALUE})"
)
COMPARATOR = re.compile(r"\b(?:versus|vs\.?|compared (?:with|to)) (?:the )?([a-z][a-z-]*)\b")
BEFORE_RATIO = re.compile(
    rf"{DOSE.pattern} (?:versus|vs\.?) (?P<control>[a-z][a-z-]*) \((?=(?:{RATIO})\b)"
)
GROUP_RESULT = re.compile(rf"(?P<point>{VALUE}) in the (?P<label>{DOSE.pattern}) (?:group|arm)")
GROUP_HEAD = re.compile(
    r"\b(?P<kind>relative risk|risk ratio|hazard ratio|odds ratio)s\b[^.;:]{0,110}? were "
)
NEXT_GROUP = re.compile(r"\)?(?:,? and |, )")


def dose_units(text):
    """Keep weight-based and fixed doses distinct, including in prose."""
    return re.sub(r"(?<=[0-9 ])(mg|mcg|µg|μg|g|iu)(?: per | */ *)(?:kg|kilogram)\b", r"\1/kg", text)


def doses(text):
    return {(Decimal(n), unit, scale) for n, unit, scale in DOSE.findall(dose_units(text))}


def arm_effects(text):
    """Yield (dose, comparator, labelled estimate with interval) from a normalized passage."""
    text = dose_units(text)
    for match in FOR_ARM.finditer(text):
        label = match["label"]
        if label not in {"death", "disease progression or death"} and not re.fullmatch(
            rf"{DOSE.pattern}(?: of [a-z][a-z-]*)? (?:vs\.?|versus) placebo", label
        ):
            continue
        dose = next(iter(doses(label)), None)
        value = match["kind"] + " " + text[match.start("point") :]
        if result := next(effects(value), None):
            yield dose, "placebo" if dose else None, result
    for match in BEFORE_RATIO.finditer(text):
        value = text[match.end() :]
        if EFFECT.match(value) and (result := next(effects(value), None)):
            yield next(iter(doses(match[0]))), match["control"], result
    for head in GROUP_HEAD.finditer(text):
        start = head.end()
        while match := GROUP_RESULT.match(text, start):
            interval = INTERVAL.match(text, match.end())
            if not interval:
                break
            kind = head["kind"]
            estimate = (MEASURES.get(kind, kind), Decimal(match["point"]))
            yield (
                next(iter(doses(match["label"]))),
                "placebo" if "placebo" in head[0] else None,
                (estimate, tuple(map(Decimal, interval.groups()))),
            )
            tail = NEXT_GROUP.match(text, interval.end())
            if not tail:
                break
            start = tail.end()


def trial_effects(text):
    """An interval match alone does not validate its arm or endpoint."""
    return set(comparison_effects(text)) | {result for _, _, result in arm_effects(text)}


def arm_mismatch(claim, parts):
    """Reject swapped, missing or ambiguous doses, even when both numbers occur."""
    labels = doses(claim)
    controls = set(COMPARATOR.findall(claim))
    for effect, interval in trial_effects(claim):
        if effect[0] not in {"risk ratio", "hazard ratio", "odds ratio"}:
            continue
        if labels and not any(
            labels <= doses(part)
            and any(
                effect == reported and (not interval or interval == bounds)
                for reported, bounds in trial_effects(part)
            )
            for part in parts
        ):
            return True
        binding = set()
        for part in parts:
            for dose, control, (reported, bounds) in arm_effects(part):
                if dose and reported == effect and (not interval or interval == bounds):
                    binding.add((dose, control))
        if binding:
            if len(binding) != 1:
                return True
            dose, control = next(iter(binding))
            if (
                labels != {dose}
                or (control and controls and controls != {control})
                or re.search(
                    r"\b(?:placebo|"
                    + re.escape(control or "control")
                    + r") (?:vs\.?|versus|compared (?:with|to)) ",
                    claim,
                )
            ):
                return True
        elif labels and any(
            len(doses(part)) > 1 and (effect, interval) in trial_effects(part) for part in parts
        ):
            return True
    return False


def probabilities(text):
    for m in TEST.finditer(text):
        op = "=" if m["op"] in (":", "was", "of") else m["op"]
        label = (m["adjusted"] or "").replace("-", " ").split()
        adjustment = label[0] if len(label) > 1 else "adjusted" if label else "raw"
        yield op, Decimal(m["num"]), adjustment


def unlabelled_bounds(text):
    # Extra citation check only. Preserve frozen report and ratio parsers.
    for match in EFFECT.finditer(QUALIFIED_RATIO.sub(r"\1", text)):
        if bounds := UNSPECIFIED.match(match.string, match.end()):
            kind = match["kind"]
            yield (
                (MEASURES.get(kind, kind), Decimal(match["point"])),
                tuple(map(Decimal, bounds.groups())),
            )


def statistical_checks(claim, parts):
    def adjusted(text):
        # Expand labelled ratios here only. Keep saved report parsers unchanged.
        return re.sub(r"\bahr\b(?= *(?:was |[:,=] *)?[\d.])", "adjusted hr", normalize(text))

    claim = adjusted(claim)
    parts = [adjusted(s) for s in parts]
    notes = []
    if grouped_estimates.wrong_step_result(claim, parts, effects):
        notes.append(grouped_estimates.GROUP_CHECK)
    results = {entry for part in parts for entry in trial_effects(part)}
    if grouped_estimates.diagnostic_mismatch(claim, parts):
        notes.append(
            "Check the diagnostic test and measure. Match sensitivity or specificity to the correct test."
        )
    # Keep a named ordinal contrast in the claim for category matching. Only
    # simplify the measure for the numeric check, never for stored text.
    measure_claim = re.sub(
        r"\b(hr|hazard ratio) for (?:the )?(?:second|third|fourth|first|highest|lowest)"
        r" (?:versus|vs\.?) (?:the )?(?:lowest|first|second|third|fourth) quart(?:ile|er) was ",
        r"\1 ",
        claim,
    )
    # For transitions reported as a list, only accept the explicitly
    # labelled first interval and its exact origin and destination.
    for part in parts:
        first = re.search(
            r"\b(hazard ratio|risk ratio|odds ratio)s were (\d+(?:\.\d+)? \([^()]+\)) "
            r"for (?:the )?(transition from [a-z -]+? to [a-z -]+?) and \d",
            part,
        )
        if first and re.search(r"\b" + re.escape(first[3]) + r"(?=[,.;:]|$)", claim):
            results.update(trial_effects(f"{first[1]} {first[2]}"))
    results.update(grouped_estimates.grouped_effects(claim, parts))
    if claimed := set(unlabelled_bounds(measure_claim)):
        available = {(effect, interval[1:]) for effect, interval in results if interval}
        available.update(pair for part in parts for pair in unlabelled_bounds(part))
        if claimed - available:
            notes.append(
                "Check the confidence interval. Both bounds must accompany the same estimate in one passage."
            )
    if arm_mismatch(claim, parts):
        notes.append(
            "Check the treatment arm. Match the dose, comparator and interval to the same result."
        )
    for effect, interval in sorted(trial_effects(measure_claim), key=str):
        if grouped_estimates.wrong_multiple(claim, parts, effect, interval, effects):
            notes.append(grouped_estimates.GROUP_CHECK)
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
