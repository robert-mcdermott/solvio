"""Conditional project checks for one adjusted model. Also shipped with offline replay."""

import hashlib
import json

if __package__:
    from .model_trials import projection, shift
else:
    from model_trials import projection, shift


def fingerprint(step, candidates):
    data = json.dumps([step, candidates], sort_keys=True, allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def following(policy, steps, inputs, results):
    """Choose from preflighted fits only after the preceding result was verified."""
    first = steps[0]
    candidates = policy["candidates"]
    binary = first["selection"]["transforms"][0] == "category"
    fits = {
        step.get("test", "adjusted"): result["output"]["series"]
        for step, result in zip(steps, results, strict=True)
    }
    order = ["crude", "available", "impute"]
    if "crude" in fits and shift(fits["adjusted"][0], fits["crude"][0], binary):
        order.extend(sorted(key for key in candidates if key.startswith("omit")))
    order.extend(["curve", "interaction"])
    if (
        "curve" in fits
        and "interaction" in fits
        and any(
            lo > int(binary) or hi < int(binary)
            for key in ("curve", "interaction")
            for _, _, _, lo, hi in fits[key][1:]
        )
    ):
        order.append("joint")
    for key in order:
        if key in candidates and key not in fits:
            return projection(first, inputs[0], key, candidates[key], len(steps))


def verify(policy, steps, inputs, results, *, complete):
    if (
        not steps
        or len(steps) != len(inputs)
        or len(steps) > 11
        or len(results) != len(steps) - int(not complete)
        or steps[0].get("cohort") != "A"
        or fingerprint(steps[0], policy["candidates"]) != policy["primary"]
        or steps[0]["sha256"] != hashlib.sha256(inputs[0].encode()).hexdigest()
    ):
        raise ValueError("Changed initial projection")
    for i in range(1, len(steps)):
        if following(policy, steps[:i], inputs[:i], results[:i]) != (steps[i], inputs[i]):
            raise ValueError("Changed follow-up or projection")
    if complete and following(policy, steps, inputs, results):
        raise ValueError("Missing follow-up")
