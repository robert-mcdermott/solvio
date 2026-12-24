"""Reproducible deductions from reviewed results, kept outside the study's claims."""

import re
from decimal import Decimal

from . import claim_audit, estimate_recovery, inference_review

# Keep the confidence level and both endpoints bound to the printed point.
PERCENT = re.compile(
    r"(?<![\w.+−-])(\d+(?:\.\d+)?)%\s*\(95% (?:CI|confidence interval(?: \[CI\])?),? "
    r"(\d+(?:\.\d+)?)%\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)%\)",
    re.I,
)
SENSITIVITY = re.compile(r"\bsensitivity\b", re.I)
OTHER = re.compile(
    r"\b(?:specificity|predictive value|accuracy|prevalence|imputed|modeled|estimated change)\b",
    re.I,
)


def component(rows, index, composite):
    row = rows[index]
    effect = estimate_recovery.interval(row["claim"], trial=True)
    if not effect or not effect[1][1] < 1 < effect[1][2]:
        return
    label = inference_review.component_label(row["claim"], effect, row["evidence"])
    if not label:
        return
    kind = effect[0][0]
    text = (
        f"For {label}, the study did not establish a difference. "
        f"The {kind} interval includes 1 and allows both a decrease and an increase."
    )
    basis = [index + 1]
    if composite:
        matches = [
            i
            for i, r in rows.items()
            if re.search(r"\bcomposite (?:primary )?(?:outcome|endpoint)\b", r["claim"], re.I)
        ]
        if len(matches) != 1 or matches[0] == index:
            return
        i = matches[0]
        primary = rows[i]
        ratio = estimate_recovery.interval(primary["claim"], trial=True)
        if (
            not ratio
            or ratio[0][0] != kind
            or ratio != estimate_recovery.interval(primary["evidence"], trial=True)
            or ratio[1][1] <= 1 <= ratio[1][2]
        ):
            return
        side = "below" if ratio[1][2] < 1 else "above"
        text += f" The {kind} interval for the composite outcome lies entirely {side} 1."
        basis.append(i + 1)
    return text, basis


def sensitivity(rows):
    """Only compare two explicitly labelled sensitivities in one observed result."""
    measured = [(i, r) for i, r in rows.items() if SENSITIVITY.search(r["claim"])]
    if len({r["evidence"] for i, r in measured}) != 1:
        return
    evidence = measured[0][1]["evidence"]
    if OTHER.search(evidence) or "%" in PERCENT.sub("", evidence):
        return
    printed = list(PERCENT.finditer(evidence))
    if len(printed) != 2:
        return
    a, b = printed
    if not re.search(r"\bsensitivity (?:was|of) $", evidence[: a.start()], re.I):
        return
    label = r" for ([A-Za-z][A-Za-z -]{0,48})"
    first = re.fullmatch(label + r" and ", evidence[a.end() : b.start()])
    second = re.fullmatch(label + r"\.", evidence[b.end() :])
    if not first or not second or first[1].casefold() == second[1].casefold():
        return
    estimates = {}
    for i, row in measured:
        claim = row["claim"]
        values = PERCENT.findall(claim)
        if len(values) != 1 or OTHER.search(claim) or values[0] not in (a.groups(), b.groups()):
            return
        # Reject an explicit assignment to the opposite printed group, even
        # when the reviewer accepted both sets of numbers.
        other = second[1] if values[0] == a.groups() else first[1]
        if re.search(rf"\b{re.escape(other)}\b", claim, re.I):
            return
        point, low, high = map(Decimal, values[0])
        if not 0 <= low < point < high < 100:
            return
        estimates.setdefault(point, i + 1)
    if len(estimates) != 2:
        return
    x, y = Decimal(a[1]), Decimal(b[1])
    greater, lesser = (first[1], second[1]) if x > y else (second[1], first[1])
    widths = [Decimal(match[3]) - Decimal(match[2]) for match in printed]
    wider, narrower = (first[1], second[1]) if widths[0] > widths[1] else (second[1], first[1])
    precision = (
        f"The wider interval for {wider} indicates less precision on this scale than for {narrower}. "
        if widths[0] != widths[1]
        else ""
    )
    text = (
        "A negative result does not rule out disease with certainty. "
        f"Observed sensitivity was {abs(x - y)} percentage points higher for {greater} than for {lesser}. "
        f"{precision}"
        f"Subtracting each reported sensitivity from 100% gives estimated false-negative "
        f"rates of {100 - x}% for {first[1]} and {100 - y}% for {second[1]} among affected cases. "
        "The probability of disease after a negative result depends on prevalence "
        "and on sensitivity and specificity for the same target condition. "
        "The two sensitivities describe different case groups. Specificity depends on which "
        "group counts as negative, so these estimates are not interchangeable. "
        "Separate confidence intervals alone cannot explain why detection rates differ."
    )
    return text, [estimates[x], estimates[y]]


def derive(kind, anchor, facts, papers, reading):
    if len(papers) != 1 or not facts or len({r["claim"] for r in facts}) != len(facts):
        return
    source = next(iter(papers))
    if any(r["source"] != source for r in facts):
        return
    results = {
        p["text"]
        for p in reading["passages"]
        if p["source"] == source and p["result"] and p["text"] in papers[source].values()
    }
    rows = {i: r for i, r in enumerate(facts) if r["evidence"] in results}
    if (
        kind == "sensitivity"
        and anchor is None
        and all(i in rows or not SENSITIVITY.search(r["claim"]) for i, r in enumerate(facts))
    ):
        derived = sensitivity(rows)
    elif kind in ("component", "composite") and type(anchor) is int and anchor - 1 in rows:
        derived = component(rows, anchor - 1, kind == "composite")
    else:
        return
    if derived:
        text, basis = derived
        return dict(
            version=1,
            kind=kind,
            anchor=anchor,
            source=source,
            basis=basis,
            text=text,
            fingerprint=claim_audit.digest(facts),
        )


def selected_facts(checks, reading):
    """A matching result can be cited together with a separate methods sentence."""
    selected = {(p["source"], p["text"]) for p in reading["passages"] if p["result"]}
    facts = []
    for c in checks:
        if c["verdict"] != "support":
            continue
        shared = [p for p in c.get("passages") or [c["quote"]] if (c["source"], p) in selected]
        facts.append(
            dict(
                source=c["source"],
                claim=c["claim"],
                evidence=shared[0] if len(shared) == 1 else c["quote"],
            )
        )
    return facts


def propose(data, reading, checks):
    """Only repair a known inference when its observed findings are already present."""
    if any(
        data.get(k) for k in ("missed", "held", "contrary", "reattributed", "additionalDetails")
    ) or any(c["verdict"] == "conflict" for c in data.get("unsupported", [])):
        return
    facts = selected_facts(checks, reading)
    if [r["claim"] for r in facts] != [r["claim"] for r in data["supported"]]:
        return
    issues = data.get("inferenceChecks", [])
    if issues == [inference_review.DIRECTION]:
        lead = inference_review.ambiguous_lead(
            [s.strip() for s in claim_audit.prose_lines(data["draft"]) if s.strip()]
        )
        if not lead:
            return
        anchor = next((i for i, r in enumerate(facts, 1) if r["claim"] == lead[0]), None)
        kind = "composite" if re.search(r"\bcomposite\b", data["question"], re.I) else "component"
    elif (
        inference_review.PREDICTION in issues
        and set(issues) <= {inference_review.PREDICTION, inference_review.PRECISION}
        and inference_review.RULE_OUT.search(data["question"])
    ):
        anchor, kind = None, "sensitivity"
    else:
        return
    return derive(kind, anchor, facts, data["papers"], reading)


def matches(proposal, checks, papers, reading):
    if not proposal or any(c["verdict"] != "support" for c in checks):
        return False
    facts = selected_facts(checks, reading)
    if proposal.get("kind") == "reviewed":
        from . import inference_repair

        return inference_repair.matches(proposal, facts, papers, reading)
    return proposal == derive(proposal.get("kind"), proposal.get("anchor"), facts, papers, reading)
