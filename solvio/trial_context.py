"""Separate explicitly documented study context from endpoint measurements."""

import re

from . import statistical_support as stats

# These labels must be confirmed in the cited record. Remove only the
# identifier from numeric checking, never the numbers in the result itself.
ACCESSION = re.compile(r"\b(?:PMID\s*:?\s*(?P<pmid>[0-9]{1,11})|(?P<nct>NCT[0-9]{8}))\b", re.I)
ACRONYM = re.compile(r"(?<![\w-])(?=[A-Z][a-z-]*[A-Z])[A-Z][A-Za-z-]{2,30}[ -][0-9]{1,4}\b")
REVIEW_LABEL = re.compile(
    r"(?:(?<=\()|(?<=\bthe )|^)(?P<before>(?:19|20)\d{2}) "
    r"(?P<series>(?:cochrane |systematic )?)review\b"
    r"|\b(?P<kind>(?:cochrane |systematic )?)review \((?P<after>(?:19|20)\d{2})\)",
    re.I,
)


def review_label(text, source):
    """Check a review edition against publication metadata, never a date in the abstract."""
    detail = source.get("detail") or ""
    year = re.search(r" · ((?:19|20)\d{2})$", detail)
    if not year or not (label := REVIEW_LABEL.search(text)):
        return text, []
    if re.search(r"\b(?:protocol|editorial|comment|erratum)\b", source.get("title", ""), re.I):
        return text, []
    cochrane = detail.lower().startswith(
        ("cochrane database syst rev · ", "cochrane database of systematic reviews · ")
    )
    kind = (label["series"] or label["kind"] or "").strip().lower()
    if kind == "cochrane" and not cochrane:
        return text, [
            "Check the attribution. The cited journal does not identify a Cochrane review."
        ]
    if not cochrane and not re.search(
        r"\bsystematic review\b",
        (source.get("type") or "") + " " + (source.get("title") or ""),
        re.I,
    ):
        return text, []
    field = "before" if label["before"] else "after"
    if label[field] != year[1]:
        return text, ["Check the attribution. The review year differs from the cited publication."]
    start, end = label.span(field)
    return text[:start] + text[end:], []


def identifiers(text, source):
    """Return numeric-check text and any unresolved explicit record references."""
    issues = []
    excerpt = " ".join((source.get("excerpt") or "").split())
    title = source.get("title") or ""

    # A biochemical class can have a number in its name. Require that
    # class in this source and leave any dose and outcome untouched.
    for family in ("3", "6", "9"):
        pattern = rf"\b(?:omega|ω|n)[-‐‑–]{family}\b(?!\.\d|%)(?= (?:fatty acids?|PUFAs?|supplements?|supplementation)\b)"
        if re.search(pattern, title + " " + excerpt, re.I):
            text = re.sub(pattern, "fatty-acid class", text, flags=re.I)

    # A parenthetical first-author citation can include the publication
    # year. Do not discard years used as dates or population descriptors.
    authors = source.get("authors")
    if isinstance(authors, str) and (
        first := re.fullmatch(r"([A-Z][\w'-]{2,}) [A-Z]+", authors.split(",")[0])
    ):
        year = re.search(r" · ((?:19|20)\d{2})$", source.get("detail") or "")
        if year:
            text = re.sub(
                r"\(" + re.escape(first[1]) + r"(?: et al\.,?)? " + year[1] + r"(?=[,)])",
                "(" + first[1],
                text,
            )

    def accession(m):
        if m["pmid"]:
            ok = (source.get("pmid") or (source.get("key") or "").removeprefix("PMID ")) == m[
                "pmid"
            ]
        else:
            ok = bool(re.search(r"\b" + m["nct"].upper() + r"\b", excerpt))
        if not ok:
            issues.append("Check the study identifier. It does not match the cited record.")
        return "identifier"

    def acronym(m):
        label = m[0]
        if f"({label})" in title or re.search(
            r"(?<![\w-])" + re.escape(label) + r" ClinicalTrials\.gov number, NCT[0-9]{8}\b",
            excerpt,
        ):
            # Do not mistake doses, units or follow-up after the acronym for its number.
            if not re.match(
                r"\s*(?:%|mg\b|mcg\b|g\b|days?\b|weeks?\b|months?\b|years?\b|points?\b|\.\d)",
                m.string[m.end() :],
                re.I,
            ):
                return "trial"
        return label

    return ACRONYM.sub(acronym, ACCESSION.sub(accession, text)), list(dict.fromkeys(issues))


# Methods may define eligibility while results report an effect. Accept
# just one explicit criterion with the same variable, comparator and units.
OP = r"(?P<op>at least|at most|>=|<=|≥|≤|>|<)\s*"
MARKER = re.compile(
    r"(?<![\w-])(?P<name>[A-Z][A-Z0-9-]{1,15}) (?:expression )?(?:on |in )?"
    + OP
    + r"(?P<value>\d{1,3}(?:\.\d+)?)%(?![ -]*(?:points?|ci)\b)"
    r"(?: of (?:the )?(?P<cells>tumou?r|immune|positive) cells)?"
)
AGE = re.compile(r"\b(?P<name>aged?)\s+" + OP + r"(?P<value>\d{1,3}) years?\b", re.I)
ENROLLMENT = re.compile(
    r"\b(?:enrolled|eligible|included|recruited|randomi[sz]ed|randomly assigned)\b", re.I
)
RESTRICTED = re.compile(
    r"\b(?:subgroups?|subsets?|excluded|ineligible|post[- ]hoc|exploratory|stratified by|"
    r"only among|interaction|without|not|except)\b",
    re.I,
)
OPERATORS = {"at least": ">=", "≥": ">=", "at most": "<=", "≤": "<="}

# A paper can define the groups once and report their effects separately.
# Require the same named stratum, threshold, comparison operator and unit.
STRATUM = re.compile(r"\b(high|low)[ -](?:[a-z]+ )?dose\b", re.I)
CUTOFF = re.compile(
    STRATUM.pattern + r"\s*\(" + OP + r"(?P<value>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>(?:(?:million|billion) )?(?:mg|mcg|g|iu|cfus?)(?:/| per )(?:day|week))\)",
    re.I,
)


def dose_result(statement, parts):
    """Bind a separate definition to exactly one group-specific estimate."""
    if len(parts) != 2 or len(STRATUM.findall(statement)) != 1:
        return None
    claim = CUTOFF.search(statement)
    if not claim:
        return None

    def key(match):
        op = match["op"].lower()
        unit = match["unit"].lower().replace("cfus", "cfu").replace(" per ", "/")
        return match[1].lower(), OPERATORS.get(op, op), match["value"], unit

    definitions, result = parts
    matches = list(CUTOFF.finditer(definitions))
    by_group = {key(m)[0]: key(m)[1:] for m in matches}
    if (
        len(matches) != 2
        or set(by_group) != {"high", "low"}
        or by_group["high"][1:] != by_group["low"][1:]
        or (by_group["high"][0], by_group["low"][0]) not in {(">=", "<"), (">", "<=")}
        or key(claim) not in {key(m) for m in matches}
        or stats.trial_effects(stats.normalize(definitions))
        or [s.lower() for s in STRATUM.findall(result)] != [claim[1].lower()]
        or CUTOFF.search(result)
    ):
        return None
    effects = list(stats.comparison_effects(stats.normalize(statement)))
    if (
        len(effects) != 1
        or not effects[0][1]
        or effects != list(stats.comparison_effects(stats.normalize(result)))
    ):
        return None
    return statement[: claim.start()] + statement[claim.end() :], [result]


def criterion(text):
    matches = [*MARKER.finditer(text), *AGE.finditer(text)]
    if len(matches) != 1:
        return None
    m = matches[0]
    if m.re == MARKER and not (m["cells"] or "expression" in m[0]):
        return None
    op = m["op"].lower()
    name = "age" if m.re == AGE else m["name"]
    cells = (m.groupdict().get("cells") or "").replace("tumour", "tumor")
    return (name, OPERATORS.get(op, op), m["value"], cells), m.span()


def result_statement(statement, parts):
    """Isolate a result only if a selected enrollment passage verifies its qualifier."""
    if bound := dose_result(statement, parts):
        return bound
    if len(parts) < 2 or RESTRICTED.search(statement):
        return statement, parts
    claim = criterion(statement)
    if not claim:
        return statement, parts
    (name, op, value, cells), (start, end) = claim
    effects = stats.trial_effects(stats.normalize(statement))
    if len(effects) != 1 or not next(iter(effects))[1]:
        return statement, parts
    contexts = []
    for part in parts:
        if not ENROLLMENT.search(part) or RESTRICTED.search(part):
            continue
        if item := criterion(part):
            if stats.trial_effects(stats.normalize(part)):
                return statement, parts
            contexts.append(item[0])
    if (
        len(contexts) != 1
        or contexts[0][:3] != (name, op, value)
        or (cells and contexts[0][3] != cells)
    ):
        return statement, parts
    # The estimate, interval, comparator, dose and visit must still travel
    # together. A subgroup estimate cannot answer a whole-population claim.
    results = [p for p in parts if effects <= stats.trial_effects(stats.normalize(p))]
    if len(results) != 1 or RESTRICTED.search(results[0]) or criterion(results[0]):
        return statement, parts
    return statement[:start] + " eligibility " + statement[end:], results
