"""Standalone replay for an extracted Solvio computation. Review scripts before use."""

import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path


def checked(name, sha):
    data = Path(name).read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError(f"Fingerprint mismatch for {name}")
    return data


def compare(actual, expected, tolerance=1e-12):
    if isinstance(expected, list):
        for a, b in zip(actual, expected, strict=True):
            compare(a, b, tolerance)
    elif isinstance(expected, float):
        if not math.isclose(actual, expected, rel_tol=1e-8, abs_tol=tolerance):
            raise ValueError(f"Numerical discrepancy: {actual} vs {expected}")
    elif actual != expected:
        raise ValueError(f"Mismatch: {actual} vs {expected}")


def main():
    plan = json.loads(Path("manifest.json").read_text(encoding="utf-8"))
    if plan["adaptive"]:
        checked("sensitivity_rule.py", plan["adaptive"]["sha256"])
        from sensitivity_rule import decide

    follow = {}
    for i, (step, result) in enumerate(zip(plan["steps"], plan["results"], strict=True)):
        name = f"step-{i + 1}"
        script = name + ".py"
        spec = step["selection"]
        checked(script, spec["script"])
        data = checked(name + ".json", step["sha256"])
        rows = json.loads(data)
        source = plan["source"]
        if "comparison" in plan:
            primary = step.get("parent", i)
            if primary not in (0, 1) or step.get("cohort") != ("A", "B")[primary]:
                raise ValueError("Cohort mismatch")
            if primary == 1:
                source = plan["comparison"]["source"]
        if len(rows) != spec["included"] or spec["table"] != source:
            raise ValueError("Unexpected input")
        if "parent" in step:
            expected, program = follow.pop(step["parent"])
            if rows != expected or spec["script"] != program:
                raise ValueError("Unexpected sensitivity input or program")
        raw = subprocess.check_output([sys.executable, "-I", script], input=data)
        output = json.loads(raw)
        for key in ("n", "series", "metrics", "r_values"):
            compare(output[key], result["output"][key])
        for key in ("checks", "independent"):
            if spec.get("robust"):
                compare(output[key], result["output"][key])
            elif key in output or key in result["output"]:
                raise ValueError("Unexpected alternative")
        if spec["method"] == "groups":
            # Absolute tolerances for estimates would hide changes to small p-values.
            for a, b in zip(output["metrics"], result["output"]["metrics"], strict=True):
                compare(a[3], b[3], 1e-298)
            count = len(output["metrics"])
            compare(output["r_values"][-count:], result["output"]["r_values"][-count:], 1e-298)
        if plan["adaptive"] and "parent" not in step:
            decision = decide(spec["method"], rows, output)
            if decision.keys() != result["decision"].keys():
                raise ValueError("Different follow-up decision")
            for key, value in result["decision"].items():
                compare(decision[key], value)
            if decision["status"] == "refit":
                del rows[decision["row"] - 1]
                follow[i] = rows, spec["script"]
        print(name, "verified")
    if follow:
        raise ValueError("Missing follow-up")
    print("All steps reproduced")


if __name__ == "__main__":
    main()
