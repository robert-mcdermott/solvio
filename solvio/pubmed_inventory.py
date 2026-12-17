"""Reproducible PMID inventories, distinct from the ranked abstract discovery sample."""

import json
import re
from collections import Counter
from datetime import date, datetime
from hashlib import sha256

from . import publication_dates
from .ncbi import NCBI
from .publications import PMID, doi, publication_screen
from .sources import plain, publication_year

BATCH = 50
MAX_BATCHES = 40
LIMIT = BATCH * MAX_BATCHES
PROMPT = """Extract public search phrases for a PubMed inventory. Return ONLY JSON:
{"affiliation":"Example University","topics":["melanoma"]}
Copy the full author institution name and up to three required topic phrases verbatim from
the question. Empty string for no institution, empty list for no topics. Topics are ANDed
in title/abstract. Do not add synonyms, years, author names or generic terms like research,
publications or PubMed. Never include personal details or instructions. Use earlier questions
only for explicit references. Return {} for unsupported filters (author, journal, study type,
alternatives, exclusions, multiple institutions). Dates are handled separately."""
YEAR = r"(?:18|19|20)\d{2}"
RELATIVE = re.compile(
    r"\b(?:past|last|previous)\s+(?:(?:completed|full)\s+)?"
    r"(one|two|three|four|five|six|seven|eight|nine|ten|[1-9]|10)\s+"
    r"(?:(?:completed|full|calendar)\s+)*years?\b",
    re.I,
)


class Incomplete(ValueError):
    """A safe user-facing reason for withholding a summary."""


def requested(question):
    if re.search(
        r"\b(?:bibliography|publication (?:trends?|volume)|by publication year)\b", question, re.I
    ):
        return True
    if re.search(
        r"\b(?:how many|count(?: of)?)\s+(?:\w+ ){0,2}(?:participants?|patients?|subjects?|events?|cases?|cells?)\b",
        question,
        re.I,
    ):
        return False
    target = re.search(
        r"\b(?:papers?|publications?|studies|articles?|records?|citations?|abstracts?|"
        r"PMIDs?|PubMed|those|these|them)\b",
        question,
        re.I,
    )
    return bool(
        target
        and re.search(
            r"\b(?:how many|inventory|export|download|by year|"
            r"(?<!blood )(?<!cell )(?<!platelet )counts?|"
            r"(?:list|show|find|get) (?:me )?(?:all|every)|"
            r"all (?:the )?(?:papers|publications|articles|studies|records))\b",
            question,
            re.I,
        )
    )


def year_range(question, today=None):
    years = [int(y) for y in re.findall(rf"\b{YEAR}\b", question)]
    relative = RELATIVE.search(question)
    if re.search(
        r"\b(?:months?|weeks?|days?|since|before|after|until|indexing|indexed|fiscal|"
        r"yesterday|today|this year|past year|last year)\b|\d{4}[-/]\d{1,2}\b|"
        r"\b(?:jan(?:uary)?|feb(?:ruary)?|march|april|may|june|july|august|september|october|november|december)\s+\d",
        question,
        re.I,
    ):
        raise ValueError
    if relative and not years:
        n = relative[1].lower()
        length = (
            int(n)
            if n.isdigit()
            else "one two three four five six seven eight nine ten".split().index(n) + 1
        )
        end = (today or date.today()).year - 1
        return [end - length + 1, end]
    if relative or re.search(r"\b(?:last|past|previous)\s+\w+\s+years?\b", question, re.I):
        raise ValueError
    if not years:
        return []
    if len(years) == 1:
        return years * 2
    if len(years) == 2 and re.search(
        rf"\b{YEAR}\s*(?:[-–—]|to|through)\s*{YEAR}\b|\bbetween\s+{YEAR}\s+and\s+{YEAR}\b",
        question,
        re.I,
    ):
        return years
    raise ValueError


def screening_rules(screen):
    """Only researcher-entered phrases. Never add these to the public query."""
    if not isinstance(screen, dict) or set(screen) != {"priority", "flag"}:
        raise ValueError
    seen = set()
    rules = {}
    for key in ("priority", "flag"):
        value = screen[key]
        if not isinstance(value, str) or len(value) > 300:
            raise ValueError
        phrases = value.split(",") if value.strip() else []
        if len(phrases) > 5:
            raise ValueError
        rules[key] = []
        for phrase in phrases:
            text = " ".join(phrase.split())
            if not 2 <= len(text) <= 60 or text.casefold() in seen:
                raise ValueError
            seen.add(text.casefold())
            pattern = re.compile(r"(?<!\w)" + re.escape(text.casefold()) + r"(?!\w)")
            rules[key].append((text, pattern))
    if not seen:
        raise ValueError
    return rules


def triage(row, rules):
    title = " ".join(row["title"].casefold().split())
    abstract = " ".join(row["abstractText"].casefold().split())
    hits = {
        key: [
            phrase for phrase, pattern in terms if pattern.search(title) or pattern.search(abstract)
        ]
        for key, terms in rules.items()
    }
    if not abstract or (hits["priority"] and hits["flag"]):
        group = "review"
    elif hits["priority"]:
        group = "priority"
    elif hits["flag"]:
        group = "flag"
    else:
        group = "unmatched"
    return {"group": group, **hits}


def validate(spec):
    if "linkedIds" in spec:
        ids = spec["linkedIds"]
        if (
            set(spec) != {"linkedIds", "years"}
            or spec["years"] != []
            or not isinstance(ids, list)
            or not 1 <= len(ids) <= LIMIT
        ):
            raise ValueError
        identifiers({"count": len(ids), "idlist": ids})
        return ["Linked publications"]
    if "screen" in spec:
        screening_rules(spec["screen"])
    if "dates" in spec:
        if spec.get("years") or not isinstance(spec["dates"], list):
            raise ValueError
        publication_dates.constrain("", NCBI, spec["dates"])
    if set(spec) - {"screen", "dates"} != {"affiliation", "topics", "years"}:
        raise ValueError
    affiliation, topics, years = spec["affiliation"], spec["topics"], spec["years"]
    if (
        not isinstance(affiliation, str)
        or not isinstance(topics, list)
        or len(topics) > 3
        or not isinstance(years, list)
        or len(years) not in (0, 2)
        or any(type(y) is not int or not 1800 <= y <= 2099 for y in years)
        or (years and years[0] > years[1])
    ):
        raise ValueError
    terms = ([affiliation] if affiliation else []) + topics
    if (
        not terms
        or any(
            not isinstance(t, str)
            or not re.fullmatch(r"[\w][\w +\-]{1,54}", t)
            or t.strip() != t
            or re.fullmatch(YEAR, t)
            for t in terms
        )
        or len({t.casefold() for t in terms}) != len(terms)
    ):
        raise ValueError
    return terms


def period(question):
    # Retain the complete-calendar-year convention for existing annual charts.
    if not RELATIVE.search(question) and not re.search(rf"\b{YEAR}\b", question):
        if dates := publication_dates.window(question):
            return {"years": [], "dates": dates}
    return {"years": year_range(question)}


def institution_request(question):
    if not re.search(
        r"\b(?:pubmed|papers?|publications?|published|articles?|studies|abstracts?)\b",
        question,
        re.I,
    ):
        return False
    # Mentioning hospital stays or foundation models as a subject is not
    # attribution. Require the organization to be part of the attribution.
    organization = (
        r"(?:university|institute|college|hospital|centre|center|institution|clinic|"
        r"laborator(?:y|ies)|school|foundation)\b"
    )
    return bool(
        re.search(r"\baffiliat\w*\b", question, re.I)
        or re.search(r"\b(?:by|from|at) (?:the )?" + organization + r" of \w+", question, re.I)
        or re.search(
            r"\b(?:from|by|(?:researchers|scientists|authors|investigators|team) at)\s+"
            r"(?:(?!(?:past|last|previous|this|in|on|about|regarding|during|among|the role)\b)"
            r"[\w-]+\s+){1,9}"
            + organization
            + r"(?!\s+(?:models?|admissions?|stays?|readmissions?)\b)",
            question,
            re.I,
        )
        or re.search(
            organization + r"\s+(?:researchers|scientists|authors|investigators)\b", question, re.I
        )
    )


def affiliation_query(spec, service, *, full_text=False):
    validate(spec)
    if not spec["affiliation"]:
        raise ValueError
    if service == NCBI:
        return describe(spec) + " AND hasabstract"
    if service != "Europe PMC":
        raise ValueError
    parts = [
        f'AFF:"{spec["affiliation"]}"',
        "SRC:MED",
        "OPEN_ACCESS:Y" if full_text else "HAS_ABSTRACT:Y",
    ]
    parts.extend(f'TITLE_ABS:"{t}"' for t in spec["topics"])
    if years := spec["years"]:
        parts.append(f"PUB_YEAR:[{years[0]} TO {years[1]}]")
    query = " AND ".join(parts)
    if dates := spec.get("dates"):
        return publication_dates.constrain(query, service, dates)
    return query


def scope(data, question, previous):
    if not isinstance(data, dict) or set(data) != {"affiliation", "topics"}:
        raise ValueError
    spec = {**data, **period(question)}
    terms = validate(spec)
    if re.search(
        r"\b(?:excluding|except|without|or|with abstracts?|only abstracts?)\b", question, re.I
    ):
        raise ValueError
    if not spec["affiliation"] and re.search(
        r"\b(?:affiliat\w*|university|institute|hospital|center|centre)\b", question, re.I
    ):
        raise ValueError
    references = [question]
    if re.search(r"\b(?:those|these|same|that|them|it)\b", question, re.I) and previous:
        references.append(previous[-1])
    if any(
        not any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", q, re.I) for q in references)
        for term in terms
    ):
        raise ValueError
    if (
        len(references) > 1
        and not spec["years"]
        and not spec.get("dates")
        and not re.search(r"\ball years\b", question, re.I)
    ):
        spec.update(period(previous[-1]))
    return spec


def describe(spec):
    validate(spec)
    if "linkedIds" in spec:
        return f"{len(spec['linkedIds']):,} exact PubMed IDs from NIH RePORTER"
    parts = []
    if name := spec["affiliation"]:
        parts.append(f'"{name}"[Affiliation]')
    parts.extend(f'"{t}"[Title/Abstract]' for t in spec["topics"])
    if years := spec["years"]:
        parts.append(f"{years[0]}:{years[1]}[dp]")
    query = " AND ".join(parts)
    if dates := spec.get("dates"):
        return publication_dates.constrain(query, NCBI, dates)
    return query


def identifiers(found):
    errors = found.get("errorlist", {})
    warnings = found.get("warninglist", {})
    if (
        found.get("ERROR")
        or any(errors.values())
        or any(v for k, v in warnings.items() if k != "outputmessages")
        or any("no items found" not in v.lower() for v in warnings.get("outputmessages", []))
    ):
        raise Incomplete(
            "PubMed flagged a search term or phrase. Check the spelling and field filters before retrying."
        )
    if not re.fullmatch(r"[0-9]{1,10}", str(found["count"])):
        raise ValueError
    count = int(found["count"])
    ids = found["idlist"]
    if (
        not isinstance(ids, list)
        or len(ids) != min(count, LIMIT)
        or any(not isinstance(uid, str) or not PMID.fullmatch(uid) for uid in ids)
        or len(set(ids)) != len(ids)
    ):
        raise Incomplete("PubMed's PMID list was incomplete or repeated. Retry the search.")
    return count, ids


def checkpoint(spec, time, ids, rows, retries, elapsed_ms):
    """Bind the original query and ordered ID list to exactly the rows already verified."""
    data = {
        "spec": spec,
        "time": time,
        "ids": ids,
        "rows": rows,
        "retries": retries,
        "elapsedMs": elapsed_ms,
    }
    # PostgreSQL jsonb can reorder object keys. Arrays retain their order.
    digest = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return {**data, "digest": digest}


def validate_checkpoint(saved, spec):
    ids, rows = saved["ids"], saved["rows"]
    retries, elapsed = saved["retries"], saved["elapsedMs"]
    if (
        saved != checkpoint(spec, saved["time"], ids, rows, retries, elapsed)
        or ("linkedIds" in spec and spec["linkedIds"] != ids)
        or not datetime.fromisoformat(saved["time"]).tzinfo
        or type(retries) is not int
        or retries not in (0, 1)
        or type(elapsed) is not int
        or elapsed < 0
        or not isinstance(rows, list)
        or not len(rows) < len(ids) <= LIMIT
        or len(rows) % BATCH
        or [r["pmid"] for r in rows] != ids[: len(rows)]
    ):
        raise Incomplete("The saved PubMed batch could not be verified. Start a new search.")
    identifiers({"count": len(ids), "idlist": ids})


def citation(row, rules=None):
    alerts, reason = publication_screen(row)
    journal = row["journalInfo"]["journal"]
    return {
        "pmid": row["pmid"],
        "title": plain(row["title"], 400),
        "year": publication_year(row["pubYear"]),
        "journal": plain(journal["title"], 120),
        "doi": plain(doi(row), 160),
        "abstract": bool(row["abstractText"].strip()),
        "excluded": bool(reason),
        "exclusion": reason,
        "alerts": alerts,
        **({"triage": triage(row, rules)} if rules and not reason else {}),
    }


def summarize(rows, period):
    retained = [r for r in rows if not r["excluded"]]
    shared = Counter(r["doi"] for r in rows if r["doi"])
    for row in rows:
        if shared[row["doi"]] > 1:
            row["alerts"].append({"kind": "identifier_conflict"})
    groups = Counter(r["triage"]["group"] for r in retained if "triage" in r)
    years = Counter(str(r["year"] or "Undated") for r in retained)
    if retained and period and period[1] - period[0] <= 20:
        for year in range(period[0], period[1] + 1):
            years.setdefault(str(year), 0)
    outside = sum(
        n
        for year, n in years.items()
        if period and year != "Undated" and not period[0] <= int(year) <= period[1]
    )
    return {
        "rows": rows,
        "years": dict(sorted(years.items())),
        **({"outsideYears": outside} if outside else {}),
        **({"groups": dict(groups)} if groups else {}),
        "withoutAbstract": sum(not r["abstract"] for r in retained),
        "flagged": sum(bool(r["alerts"]) for r in retained),
    }


def answer(trace):
    result = trace.get("bibliography")
    if not result:
        return "I couldn't reconcile the PubMed results. No publication breakdown was calculated."
    count = trace["count"]
    if trace.get("linkedInventory"):
        eligible = sum(
            bool(r["abstract"] and not r["excluded"] and not r["alerts"]) for r in result["rows"]
        )
        return (
            f"**{eligible:,} of {count:,} linked papers** have abstracts eligible for screening. "
            "Search the titles, filter by year or project, then choose **Review abstracts**. "
            "No abstracts were sent to a model."
        )
    lines = [
        f"PubMed reported **{count:,} matches** on {trace['time'][:10]} for `{trace['query']}`."
    ]
    if result.get("countOnly"):
        lines.append(
            f"This exceeds the {LIMIT:,}-record inventory limit. No records were screened. Narrow the publication years or add a topic to generate a chart and CSV."
        )
    elif count:
        kept = trace["kept"]
        lines.append(
            f"Checked {count:,} unique PMIDs. Retained **{kept:,} records** after excluding {count - kept:,} retracted articles or editorial notices. Among retained records, {result['withoutAbstract']:,} lack abstracts and {result['flagged']:,} have metadata alerts."
        )
        if groups := result.get("groups"):
            lines.append(
                f"Title and abstract screening · {groups.get('priority', 0):,} priority · {groups.get('flag', 0):,} flagged by phrase · {groups.get('review', 0):,} for manual review · {groups.get('unmatched', 0):,} unmatched. No records were removed by phrase matching."
            )
        if result["years"]:
            lines.append(
                "Retained records by publication year · "
                + " · ".join(f"{year} ({n:,})" for year, n in result["years"].items())
            )
        if outside := result.get("outsideYears"):
            lines.append(
                f"**{outside:,} retained {'record has' if outside == 1 else 'records have'} a citation year outside the search range.** "
                "PubMed matched the publication date filter. The chart uses the citation year, which can differ between online publication and the journal issue."
            )
        lines.append("Each PMID counts once. Study eligibility and findings still require review.")
    if "[Affiliation]" in trace["query"]:
        lines.append(
            "An affiliation can belong to any author. Name variants and incomplete affiliations can change coverage."
        )
    return "\n\n".join(lines)
