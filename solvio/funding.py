"""Recipient-level RePORTER queries and deterministic summaries of complete result sets."""

import re
from datetime import date

from . import reporter

PAGE_SIZE = 500
MAX_PAGES = 8
LIMIT = PAGE_SIZE * MAX_PAGES
NAME = re.compile(r"[\w][\w +\-]{2,54}")
INSTITUTION = re.compile(
    r"\b(university|college|institute|hospital|center|centre|school|foundation|clinic|laboratory|laboratories)\b",
    re.I,
)
PERIOD = re.compile(
    r"\b(?:past|last|previous)\s+(one|two|three|four|five|[1-5])\s+(?:completed\s+)?(?:fiscal\s+)?years?\b",
    re.I,
)
FIELDS = """ApplId ProjectNum CoreProjectNum ProjectTitle FiscalYear Organization AwardAmount
SubprojectId ContactPiName ProjectStartDate ProjectEndDate ActivityCode FundingMechanism IsActive""".split()


class Incomplete(ValueError):
    """A safe explanation of why an institutional result could not be calculated."""


# Resolve common whole-recipient questions without asking a model to
# infer an institution or to invent a second search term.
RECIPIENT = re.compile(
    r"(?:ok,? )?(?:please )?(?:(?:can|could) you )?"
    r"(?:(?:what|which|(?:how|who) many|list|show|find|graph|chart|plot|create) (?:are |does |me )?)?"
    r"(?:a (?:(?:count|funding amount|total|and) )*(?:graph|chart|plot) of )?(?:all )?(?:the )?"
    r"(?:(?:active|current|ongoing) )?(?:nih )?(?:research )?(?:grants|awards|funding) "
    r"(?:(?:that|does|are there at|are at|at|for|to|held by) )?(?:the )?(?P<name>[\w][\w \-]{1,53}?)"
    r"(?: (?:currently )?(?:has|holds?|have|received)(?: had)?)?"
    r"(?: (?:over |in |for )?(?:the )?" + PERIOD.pattern + r")?[?.!]?",
    re.I,
)


def direct_recipient(question):
    match = RECIPIENT.fullmatch(" ".join(question.split()))
    if not match:
        return None
    name = match["name"]
    if re.search(
        r"\b(?:grants?|awards?|funding|at|for|in|on|has|have|does|and|or|with|from|"
        r"except|without|current|currently|active|all|only|by|to|my|our|your|private|researchers?)\b|\d",
        name,
        re.I,
    ) or not NAME.fullmatch(name):
        return None
    # A present-tense inventory question implies active awards. Never drop
    # historical or topical filters to force a complete count.
    count = re.search(r"\b(?:how|who) many\b", question, re.I)
    if not INSTITUTION.fullmatch(name.split()[-1]):
        if not (count or re.search(r"\b(?:does|holds?|active|currently)\b", question, re.I)):
            return None
        if re.search(
            r"\b(?:study|studying|related|since|during|past|last|over|before|after|excluding|received|between|about|sponsored|awarded|focused|supporting|among|covering|including|historical|years?|today|now)\b",
            name,
            re.I,
        ):
            return None
        if not (2 <= len(name.split()) <= 4 or (name.isupper() and len(name) >= 3)):
            return None
        if not re.search(r"\b(?:does|holds?|has|have|at|held by)\b", question, re.I):
            return None
        period = PERIOD.search(question)
        if period and re.search(r"\b(?:active|current|currently|ongoing)\b", question, re.I):
            return None
        if not period and re.search(r"\b(?:received|had)\b", question, re.I):
            return None
        return {
            "recipient": name,
            "years": _completed_years(period[1], date.today()) if period else [],
            "resolve": True,
        }
    result = scope(question, [], [name])
    if (
        not result
        and (count or re.search(r"\b(?:has|have|holds?)\b", question, re.I))
        and not re.search(r"\b(?:years?|received|had)\b", question, re.I)
    ):
        return {"recipient": name, "years": []}
    return result


def _completed_years(length, today):
    n = (
        int(length)
        if length.isdigit()
        else "one two three four five".split().index(length.lower()) + 1
    )
    end = today.year if today.month >= 10 else today.year - 1
    return list(range(end - n + 1, end + 1))


def scope(question, previous, terms, today=None):
    """Only accept a single named recipient from the user's words, never model-invented filters."""
    if not terms:
        return None
    followup = re.search(
        r"\b(?:more|count|graph|chart|plot|how many|how much|breakdown)\b", question, re.I
    )
    prompts = [question] + (list(reversed(previous)) if followup else [])
    names = [term for term in terms if INSTITUTION.search(term) and NAME.fullmatch(term)]
    if len(names) != 1:
        return None
    name = names[0]
    context = next((p for p in prompts if name.casefold() in p.casefold()), "")
    if not context or not re.search(r"\b(grants?|awards?|funding|projects?)\b", context, re.I):
        return None
    # Never discard a topical constraint that the researcher actually supplied.
    request_text = (context + " " + question).casefold().replace(name.casefold(), "")
    if any(t != name and t.casefold() in request_text for t in terms):
        return None
    if len(terms) > 1 and not re.search(
        r"\b(?:all (?:the )?|active |current )(?:grants|awards|projects)\b", context, re.I
    ):
        return None
    when = question
    if context != question and not re.search(r"\b(?:years?|active|current|FY\d{4})\b", when, re.I):
        when = context
    if re.search(r"\b(?:calendar|FY\s*\d{2,4}|(?:19|20)\d\d)\b", when, re.I):
        return None
    match = PERIOD.search(when)
    active = re.search(r"\b(?:active|current|currently|ongoing)\b", when, re.I)
    if match and not active:
        return {"recipient": name, "years": _completed_years(match[1], today or date.today())}
    if active and not re.search(r"\byears?\b", when, re.I):
        return {"recipient": name, "years": []}
    return None


def followup(question, prior, resolved=None):
    """Change the period only when the last verified portfolio supplies the recipient."""
    match = re.fullmatch(
        r"(?:please )?(?:graph|plot|chart|show|count|break down) "
        r"(?:(?:me|those|these|them|the|grants|awards|funding|counts?|and|amounts?|over|for|in) )*"
        r"(?:the )?" + PERIOD.pattern + r"[?.!]?",
        " ".join(question.split()),
        re.I,
    )
    if not match:
        return None
    validate(prior)
    years = _completed_years(match[1], date.today())
    if prior.get("resolve") and resolved:
        if not NAME.fullmatch(resolved) or not resolved.casefold().startswith(
            prior["recipient"].casefold()
        ):
            return None
        if INSTITUTION.search(resolved):
            return {"recipient": resolved, "years": years}
    return {**prior, "years": years}


def validate(spec):
    name, years = spec["recipient"], spec["years"]
    if (
        set(spec) - {"recipient", "years", "resolve"}
        or ("resolve" in spec and spec["resolve"] is not True)
        or not NAME.fullmatch(name)
        or (not spec.get("resolve") and not INSTITUTION.search(name))
        or not isinstance(years, list)
        or len(years) > 5
        or any(type(y) is not int or not 1985 <= y <= 2099 for y in years)
        or (years and years != list(range(years[0], years[0] + len(years))))
    ):
        raise ValueError("Invalid recipient query")
    return [name]


def describe(spec):
    (name,) = validate(spec)
    years = spec["years"]
    period = "FY " + ", ".join(map(str, years)) if years else "active projects"
    label = "Unique recipient starting with" if spec.get("resolve") else "Exact recipient"
    return f"{label} {name} · {period} · exclude subprojects"


def request(spec, offset):
    describe(spec)
    period = {"fiscal_years": spec["years"]} if spec["years"] else {"include_active_projects": True}
    return {
        "criteria": {
            ("org_names" if spec.get("resolve") else "org_names_exact_match"): [spec["recipient"]],
            "exclude_subprojects": True,
            **period,
        },
        "include_fields": FIELDS,
        "offset": offset,
        "limit": PAGE_SIZE,
        "sort_field": "appl_id",
        "sort_order": "asc",
    }


def page(data, offset, total):
    meta, items = data["meta"], data["results"]
    count = meta["total"]
    if (
        type(count) is not int
        or count < 0
        or not isinstance(items, list)
        or type(meta["offset"]) is not int
    ):
        raise ValueError
    if count > LIMIT:
        raise Incomplete(
            f"RePORTER matched {count:,} records, above the {LIMIT:,} record limit. Try a shorter period."
        )
    if (
        (total is not None and count != total)
        or meta["offset"] != offset
        or len(items) != min(PAGE_SIZE, count - offset)
    ):
        raise Incomplete(
            "The RePORTER result set changed or a page was incomplete. Retry the search."
        )
    return count, items


def application(item, spec):
    org = item["organization"]["org_name"]
    year, uid, amount = item["fiscal_year"], item["appl_id"], item.get("award_amount")
    if (
        org.casefold() != spec["recipient"].casefold()
        or item["subproject_id"] is not None
        or (not spec["years"] and item.get("is_active") is False)
        or type(year) is not int
        or not 1985 <= year <= 2099
        or (spec["years"] and year not in spec["years"])
        or type(uid) is not int
        or not 0 < uid < 10**11
    ):
        raise Incomplete(
            "RePORTER returned records outside the requested scope. Check the recipient name and retry."
        )
    if amount is not None and (type(amount) is not int or not 0 <= amount < 10**12):
        raise ValueError

    def identifier(key):
        value = item[key]
        if not isinstance(value, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9 ./_-]{0,79}", value
        ):
            raise ValueError
        return value

    code = identifier("activity_code")
    mechanism = reporter.field(item, "funding_mechanism", 100)
    if code.startswith(("N0", "OT")) or "contract" in mechanism.lower():
        return None
    return {
        "id": uid,
        "year": year,
        "amount": amount,
        "core": identifier("core_project_num"),
        "number": identifier("project_num"),
        "title": reporter.field(item, "project_title", 300),
        "pi": reporter.field(item, "contact_pi_name", 120),
        "start": reporter.notice_date(item.get("project_start_date")),
        "end": reporter.notice_date(item.get("project_end_date")),
        "activity": code,
    }


def summarize(spec, items):
    if len({item["appl_id"] for item in items}) != len(items):
        raise Incomplete("RePORTER repeated application IDs. Retry before calculating totals.")
    if spec.get("resolve") and items:
        names = {item["organization"]["org_name"] for item in items}
        if len(names) != 1:
            raise Incomplete(
                "Several recipients matched. Provide the full recipient name to count one organization. No totals were combined."
            )
        name = names.pop()
        if (
            not isinstance(name, str)
            or not name.casefold().startswith(spec["recipient"].casefold())
            or not NAME.fullmatch(name)
        ):
            raise Incomplete(
                "RePORTER could not confirm one matching organization. Provide the full recipient name."
            )
        spec = {**spec, "recipient": name}
    rows = [row for item in items if (row := application(item, spec))]
    years = []
    for year in spec["years"]:
        group = [r for r in rows if r["year"] == year]
        missing = sum(r["amount"] is None for r in group)
        years.append(
            {
                "year": year,
                "applications": len(group),
                "projects": len({r["core"] for r in group}),
                "missing": missing,
                "amount": None if missing or not group else sum(r["amount"] for r in group),
            }
        )
    return {
        "recipient": spec["recipient"],
        "years": years,
        "excluded": len(items) - len(rows),
        "projects": len({r["core"] for r in rows}),
        "rows": sorted(rows, key=lambda r: (-r["year"], r["core"], r["id"])),
    }


def answer(trace):
    if "portfolio" not in trace:
        return "I couldn't verify the complete recipient search. No counts or funding totals were calculated."
    result = trace["portfolio"]
    name, years = result["recipient"], result["years"]
    if not trace["count"]:
        return f"NIH RePORTER returned no records for **{name}** under these filters. Check the exact recipient name, including any earlier names."
    period = f"FY {years[0]['year']}–{years[-1]['year']}" if years else "the active project search"
    lines = [
        f"**{name}** · For {period}, NIH RePORTER returned **{result['projects']:,} distinct core projects** across **{len(result['rows']):,} award records** after exclusions.",
        "This covers the exact recipient name in RePORTER. Earlier names, partner awards and funding outside RePORTER are outside this search.",
    ]
    if years:
        for y in years:
            amount = f"${y['amount']:,}" if y["amount"] is not None else "funding unavailable"
            lines.append(
                f"- FY {y['year']} — {y['projects']:,} projects · {amount}"
                if y["applications"]
                else f"- FY {y['year']} — no matching records"
            )
        lines.append(
            "Counts use distinct core project numbers within each federal fiscal year. Amounts sum reported award dollars once per application, including supplements. Years with missing amounts have no total."
        )
    else:
        lines.append(
            "Active projects may have been funded in earlier fiscal years. Their award amounts span different years."
        )
    lines.append(
        f"Subprojects were excluded at source. Removed {result['excluded']:,} contract or Other Transaction records. Cooperative agreements are included."
    )
    return "\n\n".join(lines)
