"""Portable selection and evaluation of directional checks for a held-out file."""

import hashlib
import json


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def direction(row, null):
    return 1 if row[3] > null else -1 if row[4] < null else 0


def observations(plan, results):
    """Only retain aggregate evidence needed to reconstruct the choice."""
    return [
        [step["cohort"], step.get("test", "adjusted"), result["output"]["series"]]
        for step, result in zip(plan["steps"], results, strict=True)
        if step.get("test") in (None, "crude", "curve", "interaction", "joint", "impute")
    ]


def choose(evidence, binary):
    """Prefer shared curvature over an interaction that might proxy for shape."""
    fits = {(c, key): {int(r[0]): r for r in series} for c, key, series in evidence}
    null = int(binary)

    def shared(test, term):
        pair = [fits.get((c, test), {}).get(term) for c in "AB"]
        if all(pair):
            a, b = pair
            sign = direction(a, null)
            if sign and sign == direction(b, null):
                return dict(test=test, term=term, sign=sign, estimates=[a[2], b[2]])

    primary = shared("adjusted", 0)
    curve = shared("curve", 1)
    hypotheses = [p for p in (primary, curve) if p]
    # Never predict an interaction if allowing curvature removed the signal,
    # or when a quadratic term is itself the prediction to investigate.
    if not curve:
        for term in range(2, 6):
            effect = shared("interaction", term)
            if effect:
                joint = shared("joint", term)
                if joint and effect["sign"] == joint["sign"]:
                    hypotheses.append(effect)
                    break
    # Predict reversal of the point estimates, with a stricter interval check in C.
    if primary and all(
        (fits.get((c, "crude"), {}).get(0, [0, 0, null])[2] - null) * primary["sign"] < 0
        for c in "AB"
    ):
        hypotheses.append(
            dict(
                test="crude",
                term=0,
                sign=-primary["sign"],
                estimates=[fits[c, "crude"][0][2] for c in "AB"],
            )
        )
    return hypotheses


def protocol(plan, results):
    evidence = observations(plan, results)
    base = plan["steps"][0]
    binary = base["selection"]["transforms"][0] == "category"
    return dict(
        evidence=evidence,
        sources=[plan["source"], plan["comparison"]["source"]],
        binary=binary,
        labels=base["labels"],
        coding=base["coding"],
        hypotheses=choose(evidence, binary),
    )


def terms(protocol):
    return sorted({0, *(p["term"] for p in protocol["hypotheses"])})


def followups(protocol):
    return [
        name
        for name, kind in [("crude", "crude"), ("joint", "interaction")]
        if any(h["test"] == kind for h in protocol["hypotheses"])
    ]


def evaluate(protocol, results):
    predictions = choose(protocol["evidence"], protocol["binary"])
    if not predictions or predictions != protocol["hypotheses"]:
        raise ValueError("The predictions changed")
    series = results[0]["output"]["series"]
    follow = followups(protocol)
    if len(results) != 1 + len(follow) or [r[0] for r in series] != terms(protocol):
        raise ValueError("The registered model changed")
    secondary = {name: r["output"]["series"] for name, r in zip(follow, results[1:], strict=True)}
    for name, extra in secondary.items():
        if [r[0] for r in extra] != ([0] if name == "crude" else terms(protocol)) or any(
            r[1] != series[0][1] for r in extra
        ):
            raise ValueError("Different validation subset or terms")
    verified = []
    null = int(protocol["binary"])
    for p in predictions:
        rows = secondary["crude"] if p["test"] == "crude" else series
        row = next(r for r in rows if r[0] == p["term"])
        actual = direction(row, null)
        expected = p["sign"]
        status = "Inconclusive" if not actual else "Recurred" if actual == expected else "Reversed"
        if p["test"] == "interaction":
            combined = secondary["joint"][1]
            if direction(combined, null) != actual:
                status = "Inconclusive"
            p = dict(p, joint=combined)
        if p["test"] == "crude":
            adjusted = direction(series[0], null)
            if not adjusted or not actual:
                status = "Inconclusive"
            elif adjusted != -expected or actual != expected:
                status = "Did not recur"
        verified.append(dict(**p, observed=row, status=status))
    return verified


def verify(plan, inputs, results):
    protocol = plan["validation"]["protocol"]
    if fingerprint(protocol) != plan["validation"]["digest"]:
        raise ValueError("Different discovery evidence")
    base = plan["steps"][0]
    if (
        base["labels"] != protocol["labels"]
        or base["coding"] != protocol["coding"]
        or base["selection"]["table"] in protocol["sources"]
        or (base["selection"]["transforms"][0] == "category") != protocol["binary"]
    ):
        raise ValueError("Different validation model")
    complete = [r for r in json.loads(inputs[0]) if None not in r]
    for name, payload, step in zip(followups(protocol), inputs[1:], plan["steps"][1:], strict=True):
        expected = [r[:2] for r in complete]
        if name == "joint":
            total = 0.0
            for r in complete:
                total += r[1]
            mean = total / len(complete)
            expected = [[*r, (r[1] - mean) * (r[1] - mean)] for r in complete]
        if step["test"] != name or json.loads(payload) != expected:
            raise ValueError("Different validation subset")
    actual = evaluate(protocol, results)
    if actual != plan["validation"]["findings"]:
        raise ValueError("Different validation outcome")
