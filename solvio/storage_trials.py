"""Reproducible, result-directed Python preparation for independent R refits."""

import hashlib
import json
import math

if __package__:
    from .model_trials import projection, shift
    from .storage_regression import fit
else:
    from model_trials import projection, shift
    from storage_regression import fit

MAX_BYTES = 12_000_000


def primary(matrix, binary):
    complete = [row for row in matrix if None not in row]
    if not complete:
        raise ValueError("No complete records")
    return fit(list(zip(*complete, strict=True)), binary)


def menu(first):
    spec = first["selection"]
    width = len(spec["columns"])
    candidates = ["crude"]
    if spec["included"] > spec["reference"][0][1]:
        candidates.append("available")
    if width > 3:
        candidates.extend("omit" + str(j) for j in range(2, width))
    if spec["transforms"][1] == "raw":
        candidates.extend(["curve", "central"])
        if width < 6:
            candidates.append("joint")
    candidates.append("interaction")
    return dict.fromkeys(candidates, True)


def order(first, fits):
    binary = first["selection"]["transforms"][0] == "category"
    yield "crude"
    yield "available"
    moved = "crude" in fits and shift(fits["adjusted"][0], fits["crude"][0], binary)
    if moved:
        for j in range(2, len(first["labels"])):
            yield "omit" + str(j)
    yield "curve"
    yield "interaction"

    def signal(key):
        return any(
            lo > int(binary) or hi < int(binary) for _, _, _, lo, hi in fits.get(key, [])[1:]
        )

    if moved or signal("curve"):
        yield "central"
    if "curve" in fits and "interaction" in fits and (signal("curve") or signal("interaction")):
        yield "joint"


def build(first, original, key, number, fits):
    child, payload = projection(first, original, key, {}, number)
    spec = child["selection"]
    matrix = json.loads(payload)
    if key == "central":
        # Retain boundary ties. This is a different population, not an outlier rule.
        values = sorted(row[1] for row in matrix)
        k = len(values) // 100
        if not k:
            raise ValueError
        low, high = values[k], values[-k - 1]
        matrix = [r for r in matrix if low <= r[1] <= high]
        if len(matrix) == len(values):
            raise ValueError
        child["range"] = [low, high]
        spec["excluded"] += len(values) - len(matrix)
        spec["included"] = len(matrix)
        payload = json.dumps(matrix, separators=(",", ":"), allow_nan=False)
        child["sha256"] = hashlib.sha256(payload.encode()).hexdigest()
    if len(payload) > MAX_BYTES:
        raise OverflowError
    cols = list(zip(*matrix, strict=True))
    binary = spec["transforms"][0] == "category"
    checks = [fit(cols, binary)]
    if key == "curve":
        if len(set(cols[1])) < 5:
            raise ValueError
        checks.append(fit(cols, binary, 1))
    if key in ("interaction", "joint"):
        terms = (
            range(2, len(cols))
            if key == "interaction"
            else [int(row[0]) for row in fits["interaction"][1:]]
        )
        for term in terms:
            try:
                checks.append(fit(cols, binary, term))
            except (ArithmeticError, ValueError):
                continue
        if len(checks) == 1:
            raise ValueError
    spec["reference"] = checks
    return child, payload


def following(first, original, steps, results):
    fits = {
        step.get("test", "adjusted"): r["output"]["series"]
        for step, r in zip(steps, results, strict=True)
    }
    allowed = menu(first)
    skipped = {}
    for key in order(first, fits):
        if key not in allowed or key in fits:
            continue
        try:
            return build(first, original, key, len(steps), fits), skipped
        except OverflowError:
            skipped[key] = "size or numeric range"
        except (ArithmeticError, ValueError):
            skipped[key] = "insufficient variation or model support"
    return None, skipped


def verify(policy, steps, inputs, results, *, complete):
    """Offline replay rebuilds every branch, including decisions to stop."""
    if (
        not complete
        or not len(steps) == len(inputs) == len(results)
        or menu(steps[0]) != policy["candidates"]
    ):
        raise ValueError("Incomplete investigation")
    for i in range(1, len(steps) + 1):
        expected, skipped = following(steps[0], inputs[0], steps[:i], results[:i])
        if i == len(steps):
            if expected or skipped != policy["skipped"]:
                raise ValueError("Different stopping decision")
            return
        if not expected or expected[1] != inputs[i]:
            raise ValueError("Different Python projection")
        child = expected[0]
        spec = child["selection"]
        saved = steps[i]["selection"]
        for a, b in zip(spec["reference"], saved["reference"], strict=True):
            if a[:2] != b[:2] or any(
                not math.isclose(x, y, rel_tol=1e-8, abs_tol=1e-10)
                for x, y in zip(a[2:], b[2:], strict=True)
            ):
                raise ValueError("Different Python estimate")
        spec.update(reference=saved["reference"], script=saved["script"])
        if child != steps[i]:
            raise ValueError("Different model specification")
