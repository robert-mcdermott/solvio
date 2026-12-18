"""Describe printed ratios without pooling studies or inferring treatment differences."""

import re

from . import checked_ratios, ratio_signals, statistical_support
from .sources import PMC, PUBMED
from .study_passages import split_passages

RATIOS = {"hazard ratio", "risk ratio", "odds ratio"}
REQUEST = re.compile(
    r"\b(?:compare|comparison|conflict|disagree\w*|differ(?:ent|ence\w*)?|rank|contrast|across|directions?|consistent|rule out)\b",
    re.I,
)
INTERVAL_REQUEST = re.compile(
    r"\b(?:confidence intervals?|CIs?|hazard ratios?|risk ratios?|odds ratios?|HRs?|RRs?)\b", re.I
)


def measures(text):
    return list(statistical_support.comparison_effects(statistical_support.normalize(text)))


def single(text):
    found = measures(text)
    if len(found) != 1:
        return None
    (kind, point), bounds = found[0]
    if (
        kind in RATIOS
        and bounds
        and bounds[0] == 95
        and 0 < bounds[1] < point < bounds[2]
        and bounds[1].adjusted() >= -12
        and bounds[2].adjusted() <= 12
    ):
        return found[0]
    return None


def bound(check, text):
    return check["verdict"] == "support" and any(
        " ".join(q.split()) == " ".join(text.split())
        for q in check.get("passages") or [check["quote"]]
    )


def includes_estimate(checks, source, text):
    """A citation to a passage alone does not mean the answer gave its interval."""
    effect = single(text)
    if not effect:
        return False
    return any(
        c["source"] == source and bound(c, text) and effect in measures(c["claim"]) for c in checks
    )


def comparison(question, sources, reading, checks, findings):
    """Require a unique ratio per paper, confirmed by both readers, with no shared IDs."""
    if not REQUEST.search(question):
        return None
    selected = [
        (p["source"], p["text"])
        for p in reading.get("passages", [])
        if p["result"] and measures(p["text"])
    ]
    if not 2 <= len(selected) <= 3:
        return None
    selected_context = {
        row["source"]: row.get("context") for row in (findings or {}).get("papers", [])
    }
    labels = set()
    rows = []
    for n, text in selected:
        if type(n) is not int or not 1 <= n <= len(sources):
            return None
        source = sources[n - 1]
        parts = split_passages(source.get("excerpt", ""), comparisons=True)
        if (
            source.get("kind") not in (PUBMED, PMC)
            or source.get("publicationAlerts")
            or text not in parts
        ):
            return None
        # A paper may give several endpoints in a sentence. The reviewed claim
        # must identify exactly one of those labelled estimates and its interval.
        claims = [c for c in checks if c["source"] == n and measures(c["claim"])]
        if not claims or not all(bound(c, text) for c in claims):
            return None
        distinct = {single(c["claim"]) for c in claims}
        if len(distinct) != 1:
            return None
        effect = distinct.pop()
        if not effect or measures(text).count(effect) != 1:
            return None
        (kind, point), (_, low, high) = effect
        if rows and rows[0]["measure"] != kind:
            return None
        claim_labels = {checked_ratios.endpoint(c["claim"]) for c in claims} - {None}
        if len(claim_labels) > 1:
            return None
        label = next(iter(claim_labels), None)
        actual = checked_ratios.endpoint(text)
        hit = ratio_signals.death_lead(text)
        if hit and (hit[0], hit[3], hit[4]) == (kind, point, (95, low, high)):
            # A parenthesis immediately after the death endpoint disambiguates a
            # list of estimates. Death counts alone do not establish cause.
            actual = (
                "all cause mortality"
                if re.search(
                    r"\b(?:deaths? (?:from|due to) any cause|all[- ]cause mortality)\s*\(",
                    text,
                    re.I,
                )
                else "deaths"
            )
        elif len(measures(text)) != 1:
            # Never transfer another endpoint's interval to the requested result.
            return None
        if (
            actual
            and label
            and actual != label
            and {actual, label} != {"deaths", "all cause mortality"}
        ):
            return None
        labels.add(actual or label)
        context = selected_context.get(n)
        if not (
            context in parts
            and context != text
            and len(context) <= 500
            and re.search(
                r"\b(?:randomi[sz]\w*|assigned|enrolled|participants?|patients?)\b", context, re.I
            )
        ):
            context = None
        rows.append(
            dict(
                source=n,
                measure=kind,
                point=str(point),
                low=str(low),
                high=str(high),
                includes=low <= 1 <= high,
                text=text,
                context=context,
            )
        )
    if labels == {"all cause mortality", "deaths"}:
        label = "Deaths (check cause definitions)"
    elif len(labels) == 1 and None not in labels:
        label = labels.pop()
    elif len(labels - {None}) > 1:
        return None
    else:
        label = "Reported outcomes (check definitions)"
    for row in rows:
        row["endpoint"] = label
    records = {r["source"]: sources[r["source"] - 1] for r in rows}
    if len(records) != len(rows):
        return None
    group = next(checked_ratios.comparisons(rows, records), None)
    if not group or len(group["items"]) != len(rows):
        return None
    if all(r["includes"] for r in rows):
        precision = "The intervals include the null. They do not establish equivalence or rule out smaller effects within their bounds."
    elif any(r["includes"] for r in rows):
        precision = (
            "Different significance results alone cannot establish a difference between studies."
        )
    else:
        precision = "Excluding the null does not establish how the effects compare across studies."
    group["summary"] += " " + precision
    group["limits"] = (
        "The estimates alone cannot rank treatments. The studies may differ in endpoints, populations, targets and follow-up. No pooling or test of between-study differences was performed."
    )
    return group


def verify(matches, papers, result):
    """Rebind the final reader's independently selected passage IDs to exact evidence."""
    expected = {row["source"]: row["text"] for row in result["items"]}
    if not isinstance(matches, list) or len(matches) != len(expected):
        return False
    for pair in matches:
        if not isinstance(pair, list) or len(pair) != 2 or any(type(i) is not int for i in pair):
            return False
        n, ref = pair
        if n not in expected or papers.get(n, {}).get(ref) != expected[n]:
            return False
        del expected[n]
    return not expected
