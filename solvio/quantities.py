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


def reported_numbers(text):
    return {
        value + ("%" if role == "percent" else "")
        for value, roles in quantities(text).items()
        for role in roles
    }


# Restrict this to integer part-to-total expressions. A slash could be a
# calendar date, ratio, or measurement unit.
PART_OF = re.compile(r"(?<![\w.,])(\d+)\s+(?:out\s+)?of\s+(\d+)(?![\w%]|\.\d|,\d)")


def quantity_checks(claim, quote):
    """Describe the first few distinct mismatches in reading order."""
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
