"""Closed NumPy program grammar for synthetic XYZ plots. No execution in this module."""

import re

# Avoid Python's general expression parser. Every token, variable and call is fixed
# except bounded decimal literals, distribution choices and prior-axis references.
NUMBER = r"-?(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,8})?"
AXIS = re.compile(
    rf"([xyz]) *= *(?:({NUMBER}) *\* *([xy]) *\+ *)?"
    rf"rng\.(uniform|normal)\( *({NUMBER}) *, *({NUMBER}) *, *(?:size *= *)?n *\)"
)


def validate(code: str):
    if len(code) > 1000 or not code.isascii() or re.search(r"[^ -~\n]", code):
        raise ValueError("Use plain Python lines, up to 1,000 characters.")
    lines = [line.rstrip() for line in code.split("\n") if line.strip()]
    if (
        len(lines) != 7
        or lines[0] != "import numpy as np"
        or not re.fullmatch(r"points *= *np\.column_stack\(\(x, *y, *z\)\)", lines[-1])
    ):
        raise ValueError("Keep the NumPy import, count, generator, three axes and column stack.")
    count = re.fullmatch(r"n *= *([1-9][0-9]{0,3})", lines[1])
    seed = re.fullmatch(
        r"rng *= *np\.random\.default_rng\((?:seed *= *)?(0|[1-9][0-9]{0,9})\)", lines[2]
    )
    if not count or not 2 <= int(count[1]) <= 2000 or not seed or int(seed[1]) >= 2**32:
        raise ValueError("Choose 2 to 2,000 points and an integer seed from 0 to 4294967295.")
    for axis, source in zip("xyz", lines[3:6], strict=True):
        m = AXIS.fullmatch(source)
        if not m or m[1] != axis or (m[3] and m[3] >= axis):
            raise ValueError(
                f"Use {axis} = rng.uniform(0, 1, n) or rng.normal(0, 1, n). Only earlier axes may be added with a numeric multiplier."
            )
        if m[2] and abs(float(m[2])) > 100:
            raise ValueError("Keep axis multipliers between -100 and 100.")
        if float(m[6]) <= (float(m[5]) if m[4] == "uniform" else 0):
            raise ValueError(
                "Uniform bounds must increase. Normal standard deviations must be positive."
            )
    return int(count[1]), int(seed[1])
