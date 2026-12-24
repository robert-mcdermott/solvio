"""Propose bounded, source-linked sensitivity checks. Never execute text from a paper."""

import re

from . import estimate_evidence as estimates
from . import study_comparability as studies
from .publications import pmid
from .replication_evidence import withheld
from .statistical_support import normalize

# Multipliers to a common base within a dimension. No substance-specific
# conversions (e.g. mass to molar concentration) or offsets.
UNITS = {
    "g": ("mass", 1),
    "kg": ("mass", 1000),
    "mg": ("mass", 0.001),
    "mg/dl": ("concentration", 10),
    "g/l": ("concentration", 1000),
    "mg/l": ("concentration", 1),
    "g/dl": ("concentration", 10000),
    "mmol/l": ("molar", 1),
    "μmol/l": ("molar", 0.001),
    "cm": ("length", 10),
    "mm": ("length", 1),
    "mmhg": ("pressure", 1),
    "years": ("years", 1),
    "days": ("days", 1),
    "points": ("score", 1),
}


def scale(local, printed):
    if len(local) != 1 or len(printed) != 1:
        return
    unit = studies.unit_key(local[0])
    target = re.fullmatch(r"(?:per )?(?:(\d{1,3})[ -])?(.+)", printed[0])
    if not target or unit not in UNITS:
        return
    other = studies.unit_key(target[2])
    if other not in UNITS or UNITS[unit][0] != UNITS[other][0]:
        return
    step = int(target[1] or 1)
    if not step or (step != 1 and not printed[0].startswith("per ")):
        return
    factor = UNITS[unit][1] / (step * UNITS[other][1])
    if factor != 1:
        return dict(factor=factor, original=local[0], target=printed[0])


def age_band(sentences):
    bands = []
    for s in sentences:
        for match in re.finditer(r"\baged (\d{1,3})(?:\s*[-–]\s*| to )(\d{1,3}) years\b", s, re.I):
            if re.search(
                r"\b(?:except|excluded|outside|not|without|versus|vs|compared)\b", s, re.I
            ):
                return
            low, high = map(int, match.groups())
            if 0 < low < high <= 120:
                bands.append((low, high))
    if len(set(bands)) == 1:
        low, high = bands[0]
        return dict(low=low, high=high)


def alternatives(profile, item, terms):
    checks = item["checks"]
    holds = set(checks["holds"])
    if holds & {"multiple models", "ambiguous study context", "reference contrast"}:
        return {}
    sentences = [item["passage"], *checks["quotes"]]
    changes = {}
    if "adjustment" in holds:
        names = checks["adjusters"]
        if item["adjustment"] == "Crude":
            changes["adjust"] = []
        elif 0 < len(names) <= 4 and all(
            re.fullmatch(r"[a-z][a-z0-9 -]{0,49}", name) for name in names
        ):
            changes["adjust"] = names
    if band := age_band(sentences):
        changes["age"] = band
    # Never translate a gender identity, numeric code or composition percentage
    # into a participant-level sex restriction.
    sex = re.match(
        r"^(?:results?: )?(?:in|among) (female|male) participants, ", item["passage"], re.I
    )
    if sex:
        changes["sex"] = sex[1].lower()
    x = terms[0]
    exposure, outcome = profile["units"]
    if not profile["contrast"]:
        # A threshold creates a different contrast. Require an explicit
        # definition with an operator, value and the original measurement unit.
        definitions = checks["definitions"]
        if (
            len(exposure) == len(definitions) == 1
            and (
                m := re.fullmatch(
                    rf"(?:{re.escape(x)} )?(>=|≥|>)\s*(\d{{1,5}}(?:\.\d{{1,4}})?)\s+({studies.UNIT})",
                    definitions[0],
                    re.I,
                )
            )
            and studies.unit_key(m[3]) == studies.unit_key(exposure[0])
        ):
            changes["threshold"] = dict(value=float(m[2]), inclusive=m[1] != ">", unit=exposure[0])
        elif not definitions and (change := scale(exposure, checks["units"][0])):
            changes["exposureScale"] = change
    if (
        item["measure"] == "beta"
        and not any(v.startswith("per ") for v in checks["units"][1])
        and (change := scale(outcome, checks["units"][1]))
    ):
        changes["outcomeScale"] = change
    return changes


def propose(ref, sources, searches):
    """Freeze the first three testable disagreements before looking at local rows."""
    fit = ref["quantitative"]
    profile = fit.get("studyProfile")
    terms = ref["publicTerms"]
    if (
        not profile
        or fit["measure"] not in ("beta", *estimates.RATIOS)
        or fit.get("checkContrast")
        or fit.get("groups")
        or [normalize(t) for t in terms]
        != [normalize(studies.without_unit(t)) for t in fit["terms"]]
    ):
        return []
    null = 1 if fit["measure"] in estimates.RATIOS else 0
    direction = estimates.side(fit["bounds"], null)
    if not direction:
        # An exploratory comparison need not start with a significant coefficient.
        probe = estimates.baseline_probe(ref, sources, withheld(searches))
        return [probe] if probe else []
    proposals = []
    for item in estimates.compare(ref, terms, sources, withheld(searches)):
        text = item["passage"]
        if (
            item["measure"] != fit["measure"]
            or bool(fit.get("longitudinal")) != bool(item.get("trend"))
            or item["qualified"]
            or estimates.side(item["bounds"], null) != -direction
            or item.get("contrastWarning")
            or item.get("inconsistent")
            or re.search(
                r"\b(?:vs|versus|compared|opposite|inverse coding|decrease in|reduction in|subgroups?|stratified|summary|pooled)\b",
                text,
                re.I,
            )
        ):
            continue
        changes = alternatives(profile, item, terms)
        if fit.get("longitudinal"):
            changes = {k: v for k, v in changes.items() if k in {"age", "sex"}}
            if (
                re.match(
                    r"^(?:results?: )?(?:among|in) participants with (?:all visits completed|complete visits|complete follow-up), ",
                    text,
                    re.I,
                )
                and not item["checks"]["holds"]
                and item["adjustment"] != "Adjusted"
            ):
                changes["completeVisits"] = True
        elif fit["measure"] == "hazard ratio":
            changes = {k: v for k, v in changes.items() if k in {"age", "sex", "adjust"}}
        if not changes:
            continue
        n = item["source"]
        proposals.append(
            dict(
                source=n,
                pmid=pmid(sources[n - 1]),
                passage=text,
                context=item["checks"]["quotes"],
                changes=changes,
                published=dict(
                    estimate=item["estimate"], lower=item["bounds"][0], upper=item["bounds"][1]
                ),
            )
        )
        if len(proposals) == 3:
            break
    if not proposals and (probe := estimates.baseline_probe(ref, sources, withheld(searches))):
        return [probe]
    return proposals
