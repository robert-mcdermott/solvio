"""Compare literal quantities in a claim and its verified source span.

Only raise a review question. Never convert units, calculate rates, or use a
number from a different passage to rescue a proposed support verdict.
"""

import re
from collections import defaultdict

NUMBER = re.compile(
    r"(?<![\w.])(?P<value>[+\-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+))"
    r"(?!\d|\.\d)"
)
TIME_BEFORE = re.compile(r"\b(day|week|month|year)s?[\s-]+$")
TIME_AFTER = re.compile(r"^[\s-]+(day|week|month|year)s?\b")
PERCENT = re.compile(r"^\s*(?:%|percent\b|per cent\b)")
PERCENT_POINTS = re.compile(r"^\s*(?:percentage|percent|%)[ -]+points?\b")
PEOPLE = r"(?:(?:participants|adults|patients|people|subjects)\s+)?"
ROLES = {
    "enrolled": (
        re.compile(r"\b(?:enrolled|randomi[sz]ed|recruited)\s+$"),
        re.compile(rf"^\s+{PEOPLE}(?:were\s+)?(?:enrolled|randomi[sz]ed|recruited)\b"),
    ),
    "analyzed": (
        re.compile(r"\b(?:analy[sz]ed|analysis included)\s+$"),
        re.compile(
            rf"^\s+{PEOPLE}(?:(?:were\s+)?analy[sz]ed|(?:provided|had) paired (?:scores|data)|"
            r"were included in the analysis)\b"
        ),
    ),
}


def clean(text):
    # In compact percentage ranges the ASCII hyphen is a separator, not
    # a negative sign. Preserve a second sign and explicit Unicode minus.
    text = re.sub(r"(?<=\d%)-(?=[+\-−]?\d+(?:\.\d+)?%)", " to ", text)
    text = text.lower().replace("−", "-").replace("**", "")
    text = re.sub(r"^\s*\d+[.)]\s+", "", text)
    text = re.sub(r"\[\d{1,8}\]", "", text)
    return re.sub(r"\b(?:record|study)\s+#?\d{1,2}\b", "", text)


def context(before, after):
    if PERCENT_POINTS.match(after):
        return "percentage points"
    if PERCENT.match(after):
        return "percent"
    if unit := TIME_BEFORE.search(before) or TIME_AFTER.match(after):
        return unit[1] + "s"
    if re.match(r"^[\s-]+points?\b", after):
        return "points"
    for role, (prefix, suffix) in ROLES.items():
        if prefix.search(before) or suffix.match(after):
            return role
    return ""


DIRECTION = re.compile(r"\b(fell|declined|decreased|dropped|rose|increased|grew)(?: by)?\s+$")


def changes(text):
    found = defaultdict(set)
    text = clean(text)
    for match in NUMBER.finditer(text):
        if verb := DIRECTION.search(text[: match.start()]):
            direction = "increase" if verb[1] in ("rose", "increased", "grew") else "decrease"
            found[match["value"]].add(direction)
    return found


def quantities(text):
    text = clean(text)
    found = defaultdict(set)
    for match in NUMBER.finditer(text):
        before, after = text[: match.start()], text[match.end() :]
        value = match["value"]
        found[value].add(context(before, after))
    return found


# Require a named subject and an explicit change, never infer a pairing from
# the order of numbers (e.g. "fatigue and pain fell by 4 and 2, respectively").
CLAUSE = re.compile(r"(?:[;:]|[,.](?!\d)|\b(?:while|but|whereas)\b)\s*(?:and )?")
OUTCOME = re.compile(r"(?:the )?([a-z][a-z-]*(?: [a-z][a-z-]*){0,4}) ")


def outcome_values(text):
    """Keep ambiguous labels visible so they can be excluded from comparison."""
    found = defaultdict(set)
    for clause in CLAUSE.split(" ".join(clean(text).split())):
        start = 0
        for number in NUMBER.finditer(clause):
            prefix = clause[start : number.start()]
            if start:
                prefix = prefix.partition(" and ")[2]
            start = number.end()
            verb = DIRECTION.search(prefix)
            if not verb or " and " in prefix:
                continue
            label = OUTCOME.fullmatch(prefix[: verb.start()])
            if not label:
                continue
            unit = context("", clause[number.end() :])
            if unit in {"points", "percent", "percentage points"}:
                found[label[1]].add((number["value"], unit))
    return found


def outcome_checks(claim, quote):
    """Flag a value explicitly assigned to a different outcome in this passage."""
    observed = outcome_values(quote)
    if len(observed) < 2:
        return []
    questions = []
    for label, values in outcome_values(claim).items():
        expected = observed.get(label, set())
        if len(values) != 1 or len(expected) != 1 or values == expected:
            continue
        ((value, unit),) = values
        ((original, original_unit),) = expected
        if unit != original_unit:
            continue
        if any(other == values for other in observed.values()):
            questions.append(
                f"Check the outcome. For {label}, the claim gives {value} {unit} "
                f"and the quotation gives {original} {unit}."
            )
    return questions


# Require explicit arm labels on both values. Never pair by order or by
# inference from unlabeled intervals, ranges or "respectively".
ARM = r"in (?:the )?(?P<arm>[a-z][a-z0-9-]*(?: [a-z0-9-]+){0,2}) (?:arm|group)"
DURATION = r"(?<![\w.+-])(?P<value>\d+(?:\.\d+)?) (?P<unit>day|week|month|year)s?\b"
ARM_DURATIONS = (
    re.compile(rf"{DURATION}(?: \(\d+% ci, [^()]{{1,80}}\))? {ARM}\b"),
    re.compile(rf"\b{ARM} (?:was|is) {DURATION}"),
)


def arm_durations(text):
    found = defaultdict(set)
    text = " ".join(clean(text).split())
    for pattern in ARM_DURATIONS:
        for match in pattern.finditer(text):
            arm = match["arm"].replace("-", " ")
            found[arm].add((match["value"], match["unit"]))
    return found


RANDOMIZED = r"(?:randomi[sz]ed|randomly (?:assigned|allocated))"
ELIGIBLE_SUBSET = re.compile(
    r"\bof (?:the )?(?P<eligible>\d+) eligible (?:patients|participants|subjects)\b"
    r"[^,.;]{0,70}, (?P<assigned>\d+)\b(?: \([\d.]+%\))?"
    rf"(?: had [^,.;]{{1,80}} and)? were {RANDOMIZED}\b"
)
ALLOCATION = re.compile(
    rf"\b(?:random allocation involved |(?:we |the trial ){RANDOMIZED} )(?P<count>\d+)\b"
    rf"|\b(?P<people>\d+) (?:patients|participants|subjects) were {RANDOMIZED}\b"
)
SUBJECTS = r"(?:men|women|patients|participants|subjects|people|adults|individuals)"
# Only raise a question for an explicit total and an apparent single-arm claim.
# A passage that itself assigns that count directly to a treatment is ambiguous.
MULTIPLE = r"(?:one of|1 of|either|two|three|four|[2-9])\b"
TOTAL_RANDOMIZED = re.compile(
    rf"\ba total of (\d+) {SUBJECTS}\b[^.;]{{0,160}}? were {RANDOMIZED}\b"
    rf"(?! to (?!{MULTIPLE}))"
)
ARM_ASSIGNMENT = re.compile(
    rf"\b(?:{RANDOMIZED} (\d+) {SUBJECTS}|(\d+) {SUBJECTS} were {RANDOMIZED}) to "
    rf"(?!{MULTIPLE})([^.;]+)"
)


def attribution_checks(claim, quote):
    questions = []
    totals = set(TOTAL_RANDOMIZED.findall(clean(quote)))
    for match in ARM_ASSIGNMENT.finditer(clean(claim)):
        count = match[1] or match[2]
        if count in totals and not re.search(
            r"\b(?:and|or|versus|vs|groups|arms|conditions|treatments|either)\b",
            match[3].partition(",")[0],
        ):
            questions.append(
                f"Check the denominator. The passage reports {count} randomized in total. "
                "How many were assigned to this arm?"
            )
            break
    observed = arm_durations(quote)
    if len(observed) > 1:
        for label, values in arm_durations(claim).items():
            original = observed.get(label)
            if len(values) != 1 or not original or len(original) != 1 or values == original:
                continue
            ((value, unit),) = values
            ((expected, original_unit),) = original
            if unit == original_unit and values in observed.values():
                questions.append(
                    f"Check the group. For {label}, the claim gives {value} {unit}s "
                    f"and the quotation gives {expected} {unit}s."
                )
    subsets = list(ELIGIBLE_SUBSET.finditer(" ".join(clean(quote).split())))
    if len(subsets) == 1:
        eligible, assigned = subsets[0].groups()
        counts = {m["count"] or m["people"] for m in ALLOCATION.finditer(clean(claim))}
        if (
            counts == {eligible}
            and int(assigned) < int(eligible)
            and not re.search(r"\b(?:not|whether|if|only some)\b", clean(claim))
        ):
            questions.append(
                f"Check the denominator. The quotation lists {eligible} eligible and "
                f"{assigned} randomly assigned. Which count does the claim describe?"
            )
    return questions


def reported_numbers(text):
    return {
        value + ("%" if role == "percent" else "")
        for value, roles in quantities(text).items()
        for role in roles
    }


# Restrict this to integer part-to-total expressions. A slash could be a
# calendar date, ratio, or measurement unit.
PART_OF = re.compile(r"(?<![\w.,])(\d+)\s+(?:out\s+)?of\s+(\d+)(?![\w%]|\.\d|,\d)")


# Only ungroup whole participant counts. Commas in a measurement may be decimal
# separators. Keep original strings for display, citation matching and quotations.
GROUPED_COUNT = re.compile(
    r"(?<![\w.,+\-−])([1-9]\d{0,2}(?:,\d{3})+)"
    rf"(?=\s+(?:(?:[a-z-]*risk|eligible|randomi[sz]ed|enrolled)\s+)?{SUBJECTS}\b)",
    re.I,
)


# A second arm often omits "participants" after repeating the denominator.
# Require the same explicit participant count elsewhere and a part with a percent.
REPEATED_COUNT = re.compile(
    r"(?<![\w.,+\-−])\d+\s+(?:out\s+)?of\s+([1-9]\d{0,2}(?:,\d{3})+)"
    r"(?=\s*\(\d+(?:\.\d+)?%\))",
    re.I,
)


def participant_counts(text):
    known = {m[1] for m in GROUPED_COUNT.finditer(text)}
    if known:
        text = REPEATED_COUNT.sub(lambda m: m[0].replace(",", "") if m[1] in known else m[0], text)
    return GROUPED_COUNT.sub(lambda match: match[1].replace(",", ""), text)


def quantity_checks(claim, quote):
    """Describe the first few distinct mismatches in reading order."""
    claim, quote = participant_counts(claim), participant_counts(quote)
    evidence = quantities(quote)
    questions = []
    for value, roles in quantities(claim).items():
        observed = evidence.get(value, set())
        for role in sorted(roles):
            if role in observed:
                continue
            if not observed:
                questions.append(
                    f"Check {value}{'%' if role == 'percent' else ''}. This number is absent from the quotation."
                )
                break
            if role in ROLES:
                other = next((key for key in ROLES if key in observed), None)
                if other:
                    questions.append(
                        f"Check the denominator for {value}. The claim says {role} and the quotation says {other}."
                    )
                elif "percent" in observed or "percentage points" in observed:
                    questions.append(
                        f"Check {value}. The quotation reports a percentage or percentage points, while the claim uses a participant count."
                    )
            elif role or "percent" in observed or "percentage points" in observed:
                expected = role or "a plain number"
                actual = ", ".join(sorted(observed - {""})) or "no matching unit"
                questions.append(
                    f"Check the units for {value}. The claim uses {expected} and the quotation uses {actual}."
                )
    quoted_pairs = set(PART_OF.findall(clean(quote)))
    for part, total in dict.fromkeys(PART_OF.findall(clean(claim))):
        if (part, total) not in quoted_pairs and (total, part) in quoted_pairs:
            questions.append(
                f"Check the denominator. The claim gives {part} of {total} and the quotation gives {total} of {part}."
            )
    questions.extend(outcome_checks(claim, quote))
    questions.extend(attribution_checks(claim, quote))
    observed_changes = changes(quote)
    for value, directions in changes(claim).items():
        if (
            len(directions) == 1
            and len(observed_changes[value]) == 1
            and directions != observed_changes[value]
        ):
            questions.append(
                f"Check the direction of change for {value}. The claim and quotation use opposite directions."
            )
    return questions[:4]
