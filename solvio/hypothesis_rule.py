"""Reconstruct a bounded investigation from its approved original inputs and decisions."""

import hashlib
import json

if __package__:
    from . import experiment_rule as base
else:  # standalone replay package
    import experiment_rule as base

LIMIT = 3
PROMPT = (
    base.PROMPT
    + """
This is a sequential investigation of competing explanations. Each option is a hypothesis
that the indicated change will reverse at least one original contrast or slope, against the
alternative that direction persists. Prior outcomes are verified on the original observations.
After a reversal, discriminate high versus low extremes with separate checks. upper_cap
limits only high outcomes, lower_cap only low outcomes. upper_range excludes only extreme
high predictor values, lower_range only low values. Test the other side when available to
distinguish one-sided from joint sensitivity. If a trend holds after one check, consider
a different explanation (outcome extremes versus predictor range). Stop at 0 if none helps.
All steps start from the original inputs. Never optimize for a desired result.
Return exactly one JSON object, e.g. {"choice":1}. No explanation, no markdown."""
)


def assessment(step, primary, result):
    column = 0 if step["selection"]["method"] == "groups" else 3
    directions = []
    for a, b in zip(primary["output"]["metrics"], result["output"]["metrics"], strict=True):
        x, y = a[column], b[column]
        if min(abs(x), abs(y)) <= 1e-12:
            directions.append("unresolved")
        else:
            directions.append("reversed" if (x < 0) != (y < 0) else "retained")
    return (
        "reversed"
        if "reversed" in directions
        else "unresolved"
        if "unresolved" in directions
        else "retained"
    )


def one_side(step, rows, parent, kind):
    upper = kind.startswith("upper")
    if kind.endswith("_range"):
        lo, hi = base.bounds(x for _, x in rows)
        interval = (min(x for _, x in rows), hi) if upper else (lo, max(x for _, x in rows))
        return base.derive(step, rows, parent, kind, interval)
    capped = base.derive(step, rows, parent, "cap")
    if not capped:
        return
    child, data = capped
    limit = min if upper else max
    changed = [[limit(y, v), x] for (y, x), (v, _) in zip(rows, json.loads(data), strict=True)]
    if changed == rows:
        return
    payload = json.dumps(changed, separators=(",", ":"), allow_nan=False)
    if len(payload) > 240000:
        return
    return dict(child, follow=kind, sha256=hashlib.sha256(payload.encode()).hexdigest()), payload


def menu(steps, inputs, results):
    """Lock the analysis after the first choice. Derive each alternative from its parent."""
    start = next((i for i, s in enumerate(steps) if s.get("experiment")), len(steps))
    options, jobs = base.menu(steps[:start], inputs[:start], results[:start])
    if start == len(steps):
        return options, jobs
    prior = []
    parents = []
    for i in range(start, len(steps)):
        step = steps[i]
        k = step["parent"]
        if step["round"] == 1:
            parents.append(k)
        if len(prior) < step["round"]:
            prior.append(dict(test=step["follow"], outcomes=[]))
        prior[-1]["outcomes"].append(assessment(step, results[k], results[i]))
    if len(prior) >= LIMIT:
        return [], []
    tried = {v["test"] for v in prior}
    seen = {(s.get("parent", i), s["sha256"]) for i, s in enumerate(steps)}
    next_options, next_jobs = [], []

    def offer(opt, group):
        if any(not j or (j[0]["parent"], j[0]["sha256"]) in seen for j in group):
            return
        next_options.append(dict(opt, prior=prior))
        next_jobs.append(group)
        seen.update((s["parent"], s["sha256"]) for s, _ in group)

    for option, group in zip(options, jobs, strict=True):
        if [s["parent"] for s, _ in group] != parents:
            continue
        kind = option["test"]
        if kind not in tried:
            offer(option, group)
        elif kind in ("cap", "interior") and any(
            v["test"] == kind and "reversed" in v["outcomes"] for v in prior
        ):
            for side in ("upper", "lower"):
                name = side + ("_cap" if kind == "cap" else "_range")
                if name not in tried:
                    offer(
                        dict(option, test=name),
                        [one_side(steps[k], json.loads(inputs[k]), k, name) for k in parents],
                    )
    return next_options, next_jobs


def select(options, jobs, decision, number):
    choice = decision["choice"]
    status = decision["status"]
    if (
        decision["options"] != options
        or type(choice) is not int
        or not 0 <= choice <= len(jobs)
        or (status == "selected") != bool(choice)
        or status
        not in ("selected", "stop", "unavailable", "ineligible", "interrupted", "policy", "invalid")
        or (status == "ineligible") != (not options)
    ):
        raise ValueError("Different investigation round")
    if not choice:
        return []
    return [(dict(s, round=number), payload) for s, payload in jobs[choice - 1]]


def reconstruct(steps, inputs, results, start, rounds, *, complete):
    """Recompute each menu without access to later results, including after a restart."""
    if len(rounds) > LIMIT:
        raise ValueError("Too many rounds")
    cursor = start
    expected = []
    stopped = False
    for number, decision in enumerate(rounds, 1):
        if stopped or cursor > len(results):
            raise ValueError("Premature investigation round")
        options, jobs = menu(steps[:cursor], inputs[:cursor], results[:cursor])
        chosen = select(options, jobs, decision, number)
        if chosen != list(
            zip(
                steps[cursor : cursor + len(chosen)],
                inputs[cursor : cursor + len(chosen)],
                strict=True,
            )
        ):
            raise ValueError("Different experiment inputs")
        stopped = not chosen
        expected.extend(chosen)
        cursor += len(chosen)
    if cursor != len(steps) or complete and not (stopped or len(rounds) == LIMIT):
        raise ValueError("Missing investigation round")
    return expected
