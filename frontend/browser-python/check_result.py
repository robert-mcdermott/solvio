"""Compare a rerun JSON file with the Python results saved in a Solvio package.

Uses only the standard library. No programs or data paths from JSON are executed.
"""

import json
import math
import sys
from pathlib import Path

ESTIMATES = {
    "mean",
    "sampleSD",
    "min",
    "q1",
    "median",
    "q3",
    "max",
    "pearson",
    "spearman",
    "b_minus_a",
    "leftMean",
    "rightMean",
}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def compare(expected, actual, path="result", field="", scale=1):
    """Match counts, membership hashes and labels exactly. Allow numeric roundoff."""
    error = ValueError(f"Mismatch at {path}")
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or actual.keys() != expected.keys():
            raise error
        if "leftMean" in expected and "rightMean" in expected:
            scale = max(abs(expected["leftMean"]), abs(expected["rightMean"]))
        for key, value in expected.items():
            compare(value, actual[key], f"{path}.{key}", key, scale)
    elif isinstance(expected, list):
        if not isinstance(actual, list) or len(expected) != len(actual):
            raise error
        for index, value in enumerate(expected):
            compare(value, actual[index], f"{path}[{index}]")
    elif type(expected) in (int, float):
        if type(actual) not in (int, float) or not all(map(math.isfinite, (expected, actual))):
            raise error
        if field in ESTIMATES:
            absolute = 1e-12 * scale if field in {"pearson", "spearman", "b_minus_a"} else 0
            if abs(expected - actual) > 1e-9 * max(abs(expected), abs(actual)) + absolute:
                raise error
        elif actual != expected:
            raise error
    elif expected != actual:
        raise error


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Supply the JSON output of the standalone Python workflow.")
    try:
        record = read(Path(__file__).with_name("workflow-check.json"))
        if record["version"] not in (
            "solvio.workflow-check.v1",
            "solvio.workflow-comparison-check.v1",
        ):
            raise ValueError("Unsupported check version")
        compare(record["result"], read(Path(sys.argv[1])))
    except (KeyError, OSError, OverflowError, TypeError, ValueError) as exc:
        raise SystemExit(f"Verification failed. {exc}") from None
    print("The rerun matches the saved Python results, including row membership.")


if __name__ == "__main__":
    main()
