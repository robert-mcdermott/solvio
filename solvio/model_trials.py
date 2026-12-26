"""Registered adjusted-model decisions, also run offline by the exported replay."""

import hashlib
import json
import math

LIMIT = 10


def shift(a, b, binary):
    """Triage, not a significance test. Compare coefficients on the fitted scale."""
    x, y = (math.log(v) if binary else v for v in (a[2], b[2]))
    return abs(x - y) > 1e-10 and abs(x - y) >= 0.2 * max(abs(x), abs(y))


def next_test(candidates, steps, results):
    """Only use completed R results, never unverified browser predictions."""
    if len(steps) != len(results) or len(results) < 2:
        raise ValueError("Incomplete verification round")
    binary = steps[0]["selection"]["transforms"][0] == "category"
    fits = {}
    for s, r in zip(steps, results, strict=True):
        fits.setdefault(s.get("test", "adjusted"), {})[s["cohort"]] = r["output"]["series"]
    base = fits["adjusted"]
    remaining = sorted(key for key in candidates if key not in fits)
    if "crude" in remaining:
        return "crude"
    moved = "crude" in fits and any(
        shift(base[c][0], row[0], binary) for c, row in fits["crude"].items()
    )
    # Distinguish selection of complete records from changes to the covariates.
    if "available" in remaining:
        return "available"
    if "impute" in remaining:
        return "impute"
    if moved:
        for key in remaining:
            if key.startswith("omit"):
                return key
    # Examine interaction first when the adjusted estimates disagree on sign.
    null = int(binary)
    disagree = (base["A"][0][2] - null) * (base["B"][0][2] - null) < 0
    for key in ("interaction", "curve") if disagree else ("curve", "interaction"):
        if key in remaining:
            return key
    if "joint" in remaining and all(key in fits for key in ("interaction", "curve")):
        if any(
            low > null or high < null
            for key in ("curve", "interaction")
            for rows in fits[key].values()
            for _, _, _, low, high in rows[1:]
        ):
            return "joint"


def projection(primary, original, test, fit, number):
    """All secondary inputs come from the original observed pairs, in file order."""
    rows = json.loads(original)
    spec = primary["selection"]
    columns = list(range(len(spec["columns"])))
    if test not in ("available", "impute"):
        rows = [row for row in rows if None not in row]
    if test in ("crude", "available"):
        columns = [0, 1]
    if test.startswith("omit"):
        columns.remove(int(test[4:]))

    def keep(items):
        return [items[i] for i in columns]

    labels, coding = keep(primary["labels"]), keep(primary["coding"])
    transforms = keep(spec["transforms"])
    indices = keep(spec["columns"])
    rows = [keep(row) for row in rows]
    if test == "joint":
        total = 0.0
        for row in rows:
            total += row[1]
        mean = total / len(rows)
        for row in rows:
            dx = row[1] - mean
            row.append(dx * dx)
        labels.append("Centered " + labels[1] + "²")
        coding.append([])
        transforms.append("raw")
        # This is a derived design matrix. Indices refer to this projection.
        indices = list(range(len(labels)))
    data = json.dumps(rows, separators=(",", ":"), allow_nan=False)
    selection = dict(
        spec,
        **fit,
        columns=indices,
        transforms=transforms,
        included=len(rows),
        excluded=spec["excluded"] + spec["included"] - len(rows),
    )
    child = dict(
        primary,
        selection=selection,
        labels=labels,
        coding=coding,
        parent=0 if primary["cohort"] == "A" else 1,
        test=test,
        round=number,
        sha256=hashlib.sha256(data.encode()).hexdigest(),
    )
    return child, data


def jobs(candidates, steps, inputs, results):
    test = next_test(candidates, steps, results)
    if not test:
        return []
    number = steps[-1].get("round", 0) + 1
    if number > LIMIT:
        raise ValueError("Too many adjusted rounds")
    return [
        projection(steps[k], inputs[k], test, fit, number)
        for k, fit in enumerate(candidates[test])
        if fit
    ]


def verify(candidates, steps, inputs, results, *, complete):
    """Rebuild each branch using only preceding results, including the stopping decision."""
    if len(steps) != len(inputs) or len(steps) < 2 or len(results) > len(steps):
        raise ValueError("Invalid investigation length")
    cursor = 2
    while cursor < len(steps):
        following = jobs(candidates, steps[:cursor], inputs[:cursor], results[:cursor])
        if not following or following != list(
            zip(
                steps[cursor : cursor + len(following)],
                inputs[cursor : cursor + len(following)],
                strict=True,
            )
        ):
            raise ValueError("Different adjusted investigation")
        cursor += len(following)
    if complete and jobs(candidates, steps, inputs, results):
        raise ValueError("Missing adjusted investigation")
