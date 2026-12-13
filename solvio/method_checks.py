"""Version 2 outcome review prompts. Use only selections from a single abstract."""

import re

# Only compare one explicit participant count per passage. Numbers near units,
# ranges, arm-specific counts and percentages are poor denominator candidates.
PEOPLE = r"(?:participants|patients|adults|people|subjects|survivors)"
COUNT = re.compile(
    rf"\b([1-9][0-9]{{0,6}})\s+(?:{PEOPLE}|(?:were )?(?:enrolled|randomi[sz]ed))\b", re.I
)
TIME = re.compile(
    r"\b(?:(week|month|day)s?\s+([1-9][0-9]{0,2})|([1-9][0-9]{0,2})[ -](week|month|day)s?)\b",
    re.I,
)
COMPLETION = re.compile(
    r"\b(?:survey|questionnaire)\s+(?:return|completion|response)\b"
    r"|\b(?:returned|completed)\s+(?:a |the |their )?(?:questionnaire|survey)\b",
    re.I,
)
PLAN = re.compile(
    r"\b(?:will (?:be |assess|measure|compare|evaluate)|aims? to|plan(?:ned)? to|"
    r"(?:primary|planned|prespecified) (?:outcome|endpoint))\b",
    re.I,
)


def participant_count(text):
    # Leave ambiguous counts to a person. Never infer the denominator from a rate.
    stripped = TIME.sub(" ", text)
    if len(re.findall(r"\d+", stripped)) != 1 or re.search(
        r"[%<>±≈~]|(?:\d[.,–—-]|[.,–—-]\d)|\b(?:per|arm|approximately|about|target|"
        r"planned|expected|will|each|at least|up to|fewer than|more than)\b",
        stripped,
        re.I,
    ):
        return None
    match = COUNT.search(stripped)
    return int(match[1]) if match else None


def visit(text):
    # A list or range can share a single unit, as in "weeks 4 and 12".
    if re.search(
        r"\d\s*(?:[/–—-]|and|or|to)\s*\d|\b(?:weeks|months|days)\s+\d+\s*,\s*\d",
        text,
        re.I,
    ):
        return None
    matches = TIME.findall(text.lower())
    if len(matches) == 1:
        unit, n, m, other = matches[0]
        return unit or other, int(n or m)
    return None


def outcome_checks(fields, quotes):
    """Raise questions, never change the proposed passages or certify an outcome."""
    checks = []

    def ask(code, question, *keys):
        checks.append({"code": code, "question": question, "fields": list(keys)})

    def text(key):
        return quotes.get(str(fields[key]), "")

    result = text("outcomes")
    if not result:
        if text("planned"):
            ask(
                "planned_only",
                "Is a result available for the planned endpoint? Only the plan has a selected passage.",
                "planned",
                "outcomes",
            )
        return checks

    if PLAN.search(result) or fields["planned"] == fields["outcomes"]:
        ask(
            "endpoint",
            "Does the proposed result describe an observation, a planned endpoint, or both?",
            "planned",
            "outcomes",
        )

    analyzed = text("analyzed")
    enrolled = text("enrolled")
    if not analyzed:
        ask(
            "denominator",
            "How many participants contributed to this result? No analysis denominator passage was selected.",
            "analyzed",
            "outcomes",
        )
    elif not enrolled:
        ask(
            "enrollment",
            "Which population was eligible for analysis? No enrollment passage was selected.",
            "enrolled",
            "analyzed",
        )
    elif fields["analyzed"] == fields["enrolled"]:
        ask(
            "shared_count",
            "Does this one passage establish both enrollment and the number analyzed for this outcome?",
            "enrolled",
            "analyzed",
        )
    else:
        start, used = participant_count(enrolled), participant_count(analyzed)
        if start is not None and used is not None and start != used:
            if used > start:
                ask(
                    "larger_count",
                    "Why is the selected analysis count larger than enrollment? Check the groups and units being counted.",
                    "enrolled",
                    "analyzed",
                )
            else:
                ask(
                    "different_counts",
                    "Who contributed to the analysis? Check eligibility and follow-up before attributing the count difference to attrition.",
                    "enrolled",
                    "analyzed",
                )

    if not text("missing"):
        ask(
            "missing_method",
            "How were missing observations handled? No method passage was selected.",
            "missing",
            "outcomes",
        )

    if COMPLETION.search(analyzed) or COMPLETION.search(result):
        ask(
            "completion",
            "Does the estimate describe survey completion or a change in scores? Check which participants belong in the denominator.",
            "analyzed",
            "outcomes",
        )

    first, second = visit(analyzed), visit(result)
    if first and second and first[0] == second[0] and first[1] != second[1]:
        ask(
            "visit",
            "Do the analysis count and observed result refer to the same visit? The selected passages name different time points.",
            "analyzed",
            "outcomes",
        )
    return checks
