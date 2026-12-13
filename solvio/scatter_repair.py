"""One-pass spelling repairs for the closed XYZ grammar. Never execute submitted text."""

import re

from deploy.analysis.scatter import NUMBER, validate

from .visit_contract import digest

DRAW = re.compile(
    rf"(?P<prefix>[xyz] *= *(?:{NUMBER} *\* *[xy] *\+ *)?rng\.)"
    r"(?P<method>random|standard_normal|normal|uniform)\( *(?P<size>size *= *)?n *\)"
)
STACK = re.compile(
    r"points *= *np\.(?:column_stack\( *\[x, *y, *z\] *\)"
    r"|stack\( *\([ ]*x, *y, *z *\), *axis *= *1 *\))"
)


def propose(code):
    if len(code) > 1000 or re.search(r"[^ -~\n]", code):
        return None
    lines = code.split("\n")
    changes = []
    for index, original in enumerate(lines):
        line = original.rstrip()
        if match := DRAW.fullmatch(line):
            method = match["method"]
            # normal(n) and uniform(n) take n as a distribution parameter, not size.
            if method in ("normal", "uniform") and not match["size"]:
                return None
            function = "uniform" if method in ("random", "uniform") else "normal"
            replacement = match["prefix"] + function + "(0, 1, n)"
            reason = (
                "Write the unit interval explicitly."
                if function == "uniform"
                else "Make the zero mean and unit standard deviation explicit."
            )
        elif STACK.fullmatch(line):
            replacement = "points = np.column_stack((x, y, z))"
            reason = "Use the supported column stack, preserving X, Y and Z order."
        else:
            continue
        lines[index] = replacement
        changes.append(
            {"line": index + 1, "before": original, "after": replacement, "reason": reason}
        )
    if not changes:
        return None
    candidate = "\n".join(lines)
    try:
        validate(candidate)
    except ValueError:
        return None
    return {
        "original": digest(code),
        "sha256": digest(candidate),
        "code": candidate,
        "changes": changes,
    }
