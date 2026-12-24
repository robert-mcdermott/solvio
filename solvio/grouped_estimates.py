"""Conservative, passage-local bindings for grouped results in citation review.

These checks receive normalized prose. They can explain a labelled estimate or
veto an unsafe pairing. They never assign a citation verdict or pool passages.
"""

import re
from decimal import Decimal

NUMBER = r"\d+(?:\.\d+)?"
RANGE = rf"{NUMBER}(?: (?:to|or) {NUMBER}|[-–]{NUMBER})"
CATEGORY = rf"(?:less than {NUMBER}|{RANGE}|{NUMBER} or more|{NUMBER})"
HR = r"(?:hazards? ratios|hrs)"
ITEM = re.compile(
    rf"(?P<point>{NUMBER}) \((?:(?P<level>{NUMBER})% (?:ci|confidence interval),? )?"
    rf"(?P<lo>{NUMBER})(?: to |[-–])(?P<hi>{NUMBER})\)"
)
ORDINALS = ("first", "second", "third", "fourth")
QUARTILE = re.compile(r"\b(?:quartiles?|quarters?|q[1-4])\b")
REFERENCE = re.compile(r"1(?:\.0+)? \((?:reference|referent)\)")
CATEGORIES = re.compile(
    rf"\b{HR} for (?:drinking |consuming )?(?P<groups>[a-z0-9,. –-]{{3,180}}?) "
    r"(?P<unit>cups|servings|drinks) per day were "
)
MULTIPLE = re.compile(rf"\b({RANGE}) times (?:the )?(?:recommended )?minimum\b")
GROUP_CHECK = (
    "Check the exposure category and reference group against the same estimate and interval."
)


def diagnostic_percent(claim, passage):
    """Bind a shared trailing percentage only within an ordered threshold series."""
    point = re.search(rf"\b({NUMBER}) [μµ]g/g\b", claim, re.I)
    if not point:
        return passage
    match = re.search(
        r"\bcut-off values of ([\d, .and]+) [μµ]g(?:/g| haemoglobin per g faeces)\b"
        r"[^;]{0,120}?\bwas ([^;]{1,180}?) per cent respectively\b",
        passage,
        re.I,
    )
    if not match:
        return passage
    group = r"\b(?:high|low)-risk\b"
    metric = r"\b(?:sensitivity|specificity|positive predictive value|negative predictive value)\b"
    population = passage[: match.end()]
    if suffix := re.match(
        r" for those with (?:high|low)-risk symptoms", passage[match.end() :], re.I
    ):
        population += suffix[0]
    for pattern, region in ((group, population), (metric, passage[: match.start(2)])):
        labels = re.findall(pattern, claim.lower())
        if len(labels) != 1 or labels != re.findall(pattern, region.lower()):
            return passage
    thresholds = re.split(r", (?:and )?| and ", match[1])
    values = re.split(r", (?:and )?| and ", re.sub(r" \([^()]*\)", "", match[2]))
    if (
        len(values) != len(thresholds)
        or len(set(thresholds)) != len(values)
        or any(not re.fullmatch(NUMBER, s) for s in thresholds + values)
        or point[1] not in thresholds
    ):
        return passage
    target = values[thresholds.index(point[1])]
    if not re.search(r"(?<![\d.])" + re.escape(target) + "%", claim):
        return passage
    offsets = list(re.finditer(r"(?<![\d.])" + re.escape(target) + r"(?![\d.])", match[2]))
    if len(offsets) != 1:
        return passage
    end = match.start(2) + offsets[0].end()
    return passage[:end] + "%" + passage[end:]


def series(text, *, quarters=False):
    """Parse a complete list. Never zip a partial list or inherit a missing CI level."""
    rows = []
    while len(rows) < 12 and (match := ITEM.match(text)):
        point, lo, hi = (Decimal(match[k]) for k in ("point", "lo", "hi"))
        if not 0 < lo <= point <= hi:
            return []
        level = Decimal(match["level"]) if match["level"] else None
        if level is not None and not 0 < level < 100:
            return []
        text = text[match.end() :]
        if label := re.match(r" in the (first|second|third|fourth) quarter(?: \([a-z ]+\))?", text):
            if len(rows) >= 3 or label[1] != ORDINALS[len(rows) + 1]:
                return []
            text = text[label.end() :]
        if bool(label) != quarters:
            return []
        rows.append((("hazard ratio", point), (level, lo, hi) if level else None))
        if end := re.match(r"(?:, respectively)?(?: \(p[^()]*\))?\.?$", text):
            if not (label or "respectively" in end[0]):
                return []
            return rows
        delimiter = re.match(r", (?:and )?| and ", text)
        if not delimiter:
            return []
        text = text[delimiter.end() :]
    return []


def category(value):
    return re.sub(r"[-–]", " to ", value)


def quartile_effect(claim, text):
    if not QUARTILE.search(claim) or not re.search(rf"\b{HR}\b", text):
        return None
    head, sep, remaining = text.partition(" were ")
    if not sep or not REFERENCE.match(remaining):
        return None
    tail = REFERENCE.sub("", remaining, count=1)
    if not (
        ("quartile" in head and tail.startswith(", ")) or tail.startswith(" in the first quarter")
    ):
        return None
    # Keep ordinal terms beside the grouping noun. An author’s "first finding"
    # or a "second visit" is not a quartile label.
    cleaned = re.sub(r" \((?:least|most) [a-z-]+\)", "", claim)
    labels = re.findall(
        r"\bq[1-4]\b|\b(?:first|second|third|fourth|lowest|highest)"
        r"(?= (?:quarter|quartile|vs\.? |versus |compared with |relative to ))",
        cleaned,
    )
    labels = [dict(lowest="first", highest="fourth").get(v, v) for v in labels]
    labels = [ORDINALS[int(v[1]) - 1] if v.startswith("q") else v for v in labels]
    if not labels or labels[0] == "first" or labels[1:] not in ([], ["first"]):
        return None
    if tail.startswith(" in") and not re.match(r" in the first quarter(?: \([a-z ]+\))?, ", tail):
        return None
    rows = series(tail.partition(", ")[2], quarters=tail.startswith(" in"))
    if len(rows) == 3:
        return rows[ORDINALS.index(labels[0]) - 1]
    return None


def daily_effect(claim, text):
    head = CATEGORIES.search(text)
    if not head or not text.endswith("respectively."):
        return None
    labels = re.split(r", (?:and )?| and ", head["groups"])
    if len(set(labels)) != len(labels) or not all(re.fullmatch(CATEGORY, v) for v in labels):
        return None
    unit = head["unit"][:-1]
    requested = re.findall(rf"\b({CATEGORY}) {unit}s?(?: per day|/day| daily)\b", claim)
    if len(requested) != 1:
        return None
    if comparison := re.search(r"\b(?:vs\.?|versus|compared (?:with|to)|relative to) (.+)", claim):
        if not re.match(r"(?:none\b|no |non[- ])", comparison[1]):
            return None
        if not re.search(r"\b(?:non[- ]|no |none\b)", text[: head.start()]):
            return None
    rows = series(text[head.end() :])
    if len(rows) != len(labels):
        return None
    lookup = dict(zip(map(category, labels), rows, strict=True))
    if len(lookup) == len(rows):
        return lookup.get(category(requested[0]))
    return None


# A compact component list can name the measure once. Only inherit it across
# a contiguous, complete list of explicitly named endpoints with printed CIs.
COMPONENT_HEAD = re.compile(r"\b(hazard ratio|risk ratio|odds ratio) for ")
COMPONENT_LABEL = re.compile(r"([a-z][a-z-]*(?: [a-z][a-z-]*){0,8}?) (?:was )?(?=\d)")
OTHER_MEASURE = re.compile(
    r"\b(?:ratio|hr|rr|or|rate|difference|incidence|percentage|mean|median|adjusted|unadjusted)\b"
)


def component_series(text):
    head = COMPONENT_HEAD.search(text)
    if not head:
        return {}
    remaining = text[head.end() :]
    rows = {}
    while len(rows) < 16:
        label = COMPONENT_LABEL.match(remaining)
        if not label or OTHER_MEASURE.search(label[1]) or label[1] in rows:
            return {}
        item = ITEM.match(remaining, label.end())
        if not item or not item["level"]:
            return {}
        point, level, low, high = map(Decimal, item.groups())
        if not (0 < level < 100 and 0 < low < point < high):
            return {}
        rows[label[1]] = ((head[1], point), (level, low, high))
        remaining = remaining[item.end() :]
        if remaining in ("", "."):
            return rows if len(rows) > 1 else {}
        delimiter = re.match(r", (?:and )?| and ", remaining)
        if not delimiter:
            return {}
        remaining = remaining[delimiter.end() :]
    return {}


def component_effect(claim, text):
    rows = component_series(text)
    if not rows:
        return None
    matches = [
        value for label, value in rows.items() if re.search(r"\b" + re.escape(label) + r"\b", claim)
    ]
    if len(matches) == 1:
        return matches[0]
    return None


def grouped_effects(claim, parts):
    """Only credit an unambiguous index with its own printed confidence level."""
    candidates = [
        result
        for text in parts
        for result in (
            quartile_effect(claim, text),
            daily_effect(claim, text),
            component_effect(claim, text),
        )
        if result
    ]
    return set(candidates) if len(candidates) == 1 and candidates[0][1] else set()


def wrong_multiple(claim, parts, effect, interval, effects):
    """Respect explicitly repeated exposure ranges even when HRs share a sentence."""
    if effect[0] != "hazard ratio" or not MULTIPLE.search(claim):
        return False
    wanted = [category(v) for v in MULTIPLE.findall(claim)]
    matches = []
    supplied = set()
    for part in parts:
        for m in MULTIPLE.finditer(part):
            result = re.match(r" \((?:hr|hazard ratio)\b[^()]+\)", part[m.end() :])
            if not result:
                continue
            reported = list(effects(result[0]))
            if reported:
                supplied.add(category(m[1]))
            if any(e == effect and (not interval or interval == ci) for e, ci in reported):
                matches.append(category(m[1]))
    return bool(supplied) and matches != wanted


METRIC = re.compile(r"\b(sensitivity|specificity)\b")
TEST = re.compile(
    r"\b(fit|fecal immunochemical test|(?:stool )?dna (?:test|testing)|next-generation test)\b"
)
PERCENT = re.compile(rf"\b({NUMBER})%")


# Shared unit after a pair of exposure-specific results. Only a literal pair
# with two labelled effects can lend the second unit to the first exposure.
_COUNT = r"(?<![\w.,+\-−])[1-9]\d{0,2}[ ,\u2009\u202f]?\d{3}"
_STEP_RATIO = r"(?:ahr|(?:adjusted )?(?:hr|hazard ratio))\b\s*[:=]?\s*\d+(?:\.\d+)?[^()]{0,75}"
_STEP_PAIR = re.compile(
    rf"(?P<first>{_COUNT}) \((?P<left>{_STEP_RATIO})\) "
    rf"and (?P<second>{_COUNT}) steps(?:/d(?:ay)?| per day)? "
    rf"\((?P<right>{_STEP_RATIO})\),? respectively\b",
    re.I,
)


def step_counts(text):
    return _STEP_PAIR.sub(lambda m: re.sub(r"\D", "", m["first"]) + m[0][len(m["first"]) :], text)


def wrong_step_result(claim, parts, effects):
    """Veto a ratio copied from the other exposure in a paired result."""
    counts = re.findall(rf"({_COUNT}) steps\b", claim)
    if len(counts) != 1:
        return False
    target = re.sub(r"\D", "", counts[0])
    stated = set(effects(claim))
    for part in parts:
        for pair in _STEP_PAIR.finditer(part):
            for label, own, other in (("first", "left", "right"), ("second", "right", "left")):
                if target != re.sub(r"\D", "", pair[label]):
                    continue
                matching = set(effects(pair[own]))
                alternative = set(effects(pair[other]))
                for effect, bounds in stated:
                    if bounds and (effect, bounds) in alternative - matching:
                        return True
                    if any(e == effect for e, _ in alternative) and all(
                        e != effect for e, _ in matching
                    ):
                        return True
    return False


def assay(text):
    names = {m[0] for m in TEST.finditer(text)}
    if len(names) == 1:
        name = names.pop()
        return (
            "fit"
            if name in {"fit", "fecal immunochemical test"}
            else "dna"
            if "dna" in name
            else name
        )
    return None


def diagnostic_mismatch(claim, parts):
    """Check a single reported percentage against its local metric and test."""
    metrics = METRIC.findall(claim)
    values = PERCENT.findall(re.sub(r"\d+% (?:ci|confidence interval)", "", claim))
    if len(metrics) != 1 or len(values) != 1:
        return False
    target = assay(claim)
    for text in parts:
        for pct in PERCENT.finditer(text):
            if pct[1] != values[0] or re.match(r" (?:ci|confidence interval)", text[pct.end() :]):
                continue
            before = text[: pct.start()]
            labels = METRIC.findall(before)
            if not labels:
                continue
            # Coordinate lists name both metrics before either number. The
            # nearest word alone would silently swap their interpretation.
            paired = re.search(
                rf"\b(sensitivity|specificity) and (sensitivity|specificity) (?:were|of) ({NUMBER})% and ({NUMBER})%,? respectively\b",
                text,
            )
            if paired and paired.start() < pct.start() < paired.end():
                labels = [paired[1] if pct.start() == paired.start(3) else paired[2]]
            direct = re.match(r" with (?:the )?(" + TEST.pattern + ")", text[pct.end() :])
            context = re.match(r"(?:results: )?with (?:the )?(" + TEST.pattern + "),", text)
            name = assay((direct or context)[0]) if direct or context else None
            if labels[-1] != metrics[0] or (
                name and target and (name == "fit") != (target == "fit")
            ):
                return True
    return False
