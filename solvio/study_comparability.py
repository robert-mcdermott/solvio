"""Conservative, source-local checks for a saved estimate. Never form search terms here."""

import re

from .study_passages import split_passages

UNIT = (
    r"(?:mg/dl|mmol/l|µmol/l|μmol/l|umol/l|mg/l|ng/ml|µg/ml|μg/ml|g/dl|g/l|"
    r"kg/m(?:²|2)|mm\s?hg|µg/m(?:³|3)|μg/m(?:³|3)|pack[- ]years?|cigarettes/day|"
    r"kilograms?|grams?|milligrams?|kg|mg|g|cm|mm|ml|liters?|litres?|years?|months?|days?|hours?|points?|%)"
)
SCALE = rf"(?:per\s+)?(?:\d+(?:\.\d+)?[ -]+)?{UNIT}(?![\w/])"
SCOPE = re.compile(
    r"\b(?:centenarians?|older adults|young adults|adults?|children|infants?|neonates?|adolescents?|"
    r"men|women|pregnant women|postmenopausal women|males?|females?|"
    r"outpatients?|inpatients?|healthy volunteers|patients with [\w-]+(?: disease| cancer| bacteremia)?(?: receiving [\w-]+)?|patients receiving [\w-]+(?: for [\w-]+)?|"
    r"(?:aged?|ages) \d{1,3}(?:[-–]|\s+to\s+)\d{1,3})\b",
    re.I,
)
MODIFIER = (
    r"fasting|postprandial|random|current|former|ever|never|occasional|daily|heavy|passive|active|maternal|"
    r"abdominal|central|self[- ]reported|baseline|cumulative|lifetime|recent|past|high|low|log[- ]transformed"
)
UNSAFE = re.compile(r"\[\d+\]|\{\{|\]\(|https?://|…")
ADJUST = re.compile(r"\b(?:adjust(?:ed|ing|ment)|controll(?:ed|ing)|corrected) for\b", re.I)


def regression_factors(fig):
    """Recognize the saved model layout, keeping sensitivity fits out of the covariates."""
    labels = [r.label for r in fig.intervals]
    if fig.comparison:
        return [c.name for c in fig.comparison.candidates]
    if fig.pool or (fig.odds and labels[0] == fig.exposure):
        return labels[1:]
    if labels[0] == "Unadjusted":
        return []
    if labels[:3] == ["Adjusted", "Unadjusted", "Adjusted · HC3"]:
        return [
            s[5:] for s in labels[3:] if s.startswith("Omit ") and s != "Omit highest Cook’s D"
        ] or None
    return None


def clean(text):
    return " ".join(text.replace("_", " ").split())


def values(matches):
    return list(dict.fromkeys(clean(s).casefold() for s in matches))


def unit_key(unit):
    s = re.sub(r"^(?:per )?(?:1 )?", "", unit.casefold()).replace("µ", "μ")
    return re.sub(
        r"\b(kilograms?|milligrams?|grams?|litres?|liters?)\b",
        lambda m: {"k": "kg", "m": "mg", "g": "g", "l": "l"}[m[1][0]],
        s,
    )


def without_unit(term):
    return re.sub(rf"\s+(?:\({SCALE}\)|{SCALE})$", "", term, flags=re.I)


def scales(text, term):
    # Require adjacency. Do not assign a unit from a dose, CI or another variable.
    name = rf"(?<!\w){re.escape(without_unit(term))}(?!\w)"
    after = rf"{name}(?:\s+(?:was |is )?(?:measured |recorded |reported |expressed )?in\s+|\s*\(\s*|\s+)(?P<unit>{SCALE})"
    before = rf"\b(?P<unit>per (?:\d+(?:\.\d+)?[ -]+)?{UNIT})(?: increase)? (?:in |of ){name}"
    return values(
        m["unit"] for pattern in (after, before) for m in re.finditer(pattern, text, re.I)
    )


def exposure(text, term):
    name = re.escape(without_unit(term))
    pattern = rf"\b(?:(?:{MODIFIER})[ -]){{1,3}}{name}(?!\w)"
    definitions = re.findall(
        rf"(?:(?<!\w){name},? (?:was |is )?defined|defined {name}) as ((?:[^,.;:()?!]|\.(?=\d)){{2,70}})(?=[,;:()?!]|\.(?!\d)|$)",
        text,
        re.I,
    )
    # Avoid counting the same modifier twice inside a longer definition.
    reversed_or_changed = re.findall(
        rf"\b(?:cessation|absence|duration|frequency|intensity|history|initiation|discontinuation|withdrawal|change|increase|decrease) (?:of|in) {name}(?!\w)",
        text,
        re.I,
    )
    return values(definitions or [*reversed_or_changed, *re.findall(pattern, text, re.I)])


def profile(terms, factors, question, contrast):
    # Never read the topic request as a description of the local cohort.
    statements = [
        s
        for s in split_passages(question.strip(), comparisons=True)
        if not UNSAFE.search(s)
        and "?" not in s
        and re.match(
            r"^(?:(?:our|my) (?:study|cohort|sample|analysis|population) (?:includes?|included|comprised|consisted of|enrolled|was restricted to|measured|defined)|"
            r"(?:we|I) (?:measured|recorded|defined|enrolled|included|studied))\b",
            s,
            re.I,
        )
    ]
    scope = values(
        v
        for s in statements
        if re.search(
            r"\b(?:includes?|included|comprised|consisted|enrolled|restricted|studied)\b", s, re.I
        )
        for v in population(s)
    )
    context = " ".join(statements)
    return dict(
        factors=factors,
        contrast=contrast,
        population=scope,
        definition=exposure(context, terms[0]),
        units=[scales(t + ". " + context, t) for t in terms],
    )


def local_description(p):
    factors = p["factors"]
    details = [
        "adjustment unknown"
        if factors is None
        else "adjusted for " + ", ".join(factors)
        if factors
        else "unadjusted"
    ]
    if p["contrast"]:
        details.append(p["contrast"])
    if p["population"]:
        details.append("reported population · " + ", ".join(p["population"]))
    if p["definition"]:
        details.append("reported exposure · " + ", ".join(p["definition"]))
    for role, units in zip(("exposure", "outcome"), p["units"], strict=True):
        if units:
            details.append(role + " · " + ", ".join(units))
    return " · ".join(details)


def adjustment(text):
    adj = bool(
        re.search(
            r"\b(?:adjusted|adjusting for|multivariable|multivariate|aOR|aHR|aRR)\b", text, re.I
        )
    )
    crude = bool(re.search(r"\b(?:crude|unadjusted|univariable)\b", text, re.I))
    if adj == crude:
        return "Adjustment unclear"
    return "Adjusted" if adj else "Crude"


def adjustment_names(passage, term):
    hits = list(ADJUST.finditer(passage))
    if not hits or re.search(r"\b(?:not|without|except|unadjusted|crude)\b", passage, re.I):
        return []
    tail = passage[hits[0].end() :].strip()
    if "additional adjustment" in passage.lower():
        return []
    if len(hits) > 1:
        # Later sensitivity analyses do not describe the printed CI.
        if "95" not in passage[: hits[0].start()] or ", and this " not in tail:
            return []
        tail = tail.split(", and this ")[0]
    # Only read an explicit list ending at the exposure clause or punctuation.
    tail = re.split(rf",\s*(?:the )?{re.escape(term)}\b|[.;:()]", tail, maxsplit=1, flags=re.I)[0]
    if len(tail) > 110 or re.search(
        r"\b(?:associated|was|were|including|other|etc|variables|covariates|factors|among|with|but|in|for|or)\b",
        tail,
        re.I,
    ):
        return []
    items = re.split(r",\s*(?:and )?|\s+and\s+", tail.rstrip(","), flags=re.I)
    if all(re.fullmatch(r"[\w-]+(?: [\w-]+){0,3}", item) for item in items):
        return values(items)
    return []


def population(text):
    # Composition percentages do not establish that an analysis was restricted to a group.
    return values(
        m[0]
        for m in SCOPE.finditer(text)
        if not re.search(
            r"(?:%|percent|proportion of|proportion who were)\s*(?:were |of )?$",
            text[: m.start()],
            re.I,
        )
    )


def methods(excerpt, terms):
    for s in split_passages(excerpt, comparisons=True):
        if (
            not 8 <= len(s) <= 425
            or UNSAFE.search(s)
            or re.search(
                r"\b(?:previous|prior|earlier|other studies|expected|planned|excluded|not|might|would|could|results|conclusions?|95\s*%)\b",
                s,
                re.I,
            )
        ):
            continue
        if re.search(
            r"\b(?:subjects: |participants: |methods: |cohort of \d+|we (?:included|recruited|enrolled|studied|measured|defined)|were (?:enrolled|recruited|included)|(?:cohort|study|sample) (?:included|comprised|consisted of))\b",
            s,
            re.I,
        ) or any(
            re.search(rf"(?<!\w){re.escape(t)} (?:was|is) (?:measured|recorded|defined)\b", s, re.I)
            for t in terms
        ):
            yield s


def assess(profile, terms, item, excerpt="", *, group=None):
    """Explain signal, gaps and explicit incompatibilities. Never upgrade a held result."""
    passage = item["passage"]
    facts = []
    gaps = []
    holds = []
    quotes = []
    x, y = terms
    context = [s for s in methods(excerpt, terms) if s != passage]

    def collect(reader):
        direct = reader(passage)
        if direct:
            return direct
        matches = [(s, vs) for s in context if (vs := reader(s))]
        if not matches:
            return []
        for s, _ in matches[:2]:
            if s not in quotes:
                quotes.append(s)
        if any(vs != matches[0][1] for _, vs in matches[1:]):
            holds.append("ambiguous study context")
            return []
        return matches[0][1]

    def check(label, local, paper, key=str):
        if not paper:
            gaps.append(label.lower())
            return
        fact = label + " · " + ", ".join(paper)
        if not local:
            fact += " (local detail unknown)"
        elif {key(v) for v in local} != {key(v) for v in paper} or (
            label != "Population" and (len(local) != 1 or len(paper) != 1)
        ):
            fact += " (check against " + ", ".join(local) + ")"
            holds.append(label.lower())
        else:
            fact += " (matching wording or scale)"
        facts.append(fact)

    if re.search(
        r"\b(?:combined analysis|summary (?:or|hr|odds ratio|hazard ratio)|pooled estimate|meta-analysis)\b",
        passage,
        re.I,
    ):
        facts.append("A summary estimate can combine populations. Check for overlapping cohorts.")
    if len(ADJUST.findall(passage)) > 1:
        facts.append(
            "Several adjustments are mentioned. Check whether the result changes across models."
        )
        holds.append("multiple models")
    pop = [group] if group else collect(population)
    check("Population", profile["population"], pop)
    definition = collect(lambda s: exposure(s, x))
    check("Exposure definition", profile["definition"], definition)
    if definition and re.search(
        r"\b(?:vs\.?|versus|compared with|compared to)\b", " ".join(definition), re.I
    ):
        holds.append("reference contrast")
    if pop and not profile["population"]:
        holds.append("population scope")
    if definition and not profile["definition"]:
        holds.append("exposure definition")
    units = []
    for label, t, local in zip(
        ("Exposure units", "Outcome units"), (x, y), profile["units"], strict=True
    ):
        paper = collect(lambda s, term=t: scales(s, term))
        units.append(paper)
        if local or paper:
            check(label, local, paper, unit_key)
        elif not (
            label == "Exposure units"
            and profile["contrast"]
            or label == "Outcome units"
            and item["measure"] in ("odds ratio", "hazard ratio")
        ):
            gaps.append(label.lower())
    if re.search(
        r"\b(?:per (?:\d+(?:\.\d+)?[ -]|decrease|increment|unit|quartile|sd|standard deviation)|each \d|log[- ]transformed|quartiles?|tertiles?|highest|lowest|doubling|decrease in|reduction in)\b",
        passage,
        re.I,
    ):
        holds.append("increment or transformation")
        facts.append("Verify the increment, transformation and reference direction.")
    local = profile["factors"]
    status = item.get("adjustment") or adjustment(passage)
    names = adjustment_names(passage, x) if "column" not in item else []
    if not names and "column" not in item and status != "Crude" and not ADJUST.search(passage):
        # Only a statement explicitly covering every model can be applied here.
        scope = [
            (s, cols)
            for s in split_passages(excerpt, comparisons=True)
            if len(s) <= 220
            and not UNSAFE.search(s)
            and re.match(
                r"^(?:methods: )?all (?:multivariable )?models were adjusted for ", s, re.I
            )
            and (status == "Adjusted" or "multivariable" not in s.lower())
            and (cols := adjustment_names(s, x))
        ]
        if len(scope) == 1:
            source, names = scope[0]
            quotes.append(source)
    if local is None:
        gaps.append("local adjustment")
    elif (status == "Crude" and local) or ((names or status == "Adjusted") and not local):
        holds.append("adjustment")
        facts.append("Crude and adjusted models can answer different questions.")
    elif names and local:
        here = set(values(re.sub(r" \([^()]* vs [^()]*\)$", "", s) for s in local))
        there = set(names)
        if here == there:
            facts.append("The named adjustment variables match. Verify their coding.")
        else:
            holds.append("adjustment")
            if here - there:
                facts.append(
                    "Local factors absent from this list · " + ", ".join(sorted(here - there))
                )
            if there - here:
                facts.append("Additional published factors · " + ", ".join(sorted(there - here)))
    elif status != "Crude":
        gaps.append("adjustment variables")
    if names and (not local or set(names) != set(values(local))):
        facts.append("Reported adjustment · " + ", ".join(names))
    return dict(
        adjusters=names,
        definitions=definition,
        units=units,
        facts=facts,
        gaps=gaps,
        holds=list(dict.fromkeys(holds)),
        quotes=quotes,
        adjustment="Adjusted" if names else status,
    )


def describe(checks, escape):
    lines = []
    if checks["facts"]:
        lines.append(" · ".join(escape(f) for f in checks["facts"]))
    if "adjustment" in checks["holds"]:
        lines.append(
            "Compare fits on the same observations with a common, justified adjustment set. Check which variables preceded the exposure."
        )
    if "population" in checks["holds"] or "population scope" in checks["holds"]:
        lines.append(
            "Check eligibility and subgroup coverage before generalizing to the saved cohort."
        )
    if any("units" in h for h in checks["holds"]):
        lines.append(
            "Confirm the measurement protocol and rescale both the estimate and interval before comparing magnitudes."
        )
    if "exposure definition" in checks["holds"]:
        lines.append("Match the exposure window, threshold and reference category first.")
    if checks["gaps"]:
        lines.append("Unverified · " + ", ".join(checks["gaps"]) + ".")
    lines.extend("Study context · “" + escape(q) + "”" for q in checks["quotes"])
    return lines
