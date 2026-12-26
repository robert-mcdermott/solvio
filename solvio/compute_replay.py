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
    if plan.get("storage"):
        checked("storage_regression.py", plan["storage"])
        import storage_regression
    if plan["adaptive"]:
        checked("sensitivity_rule.py", plan["adaptive"]["sha256"])
        from sensitivity_rule import decide

    planner = plan.get("planner")
    if planner:
        checked("followup_rule.py", planner["sha256"])
        import followup_rule
    follow = {}
    inputs, reproduced = [], []
    end = next((i for i, s in enumerate(plan["steps"]) if "follow" in s), len(plan["steps"]))
    for i, (step, result) in enumerate(zip(plan["steps"], plan["results"], strict=True)):
        name = f"step-{i + 1}"
        script = name + ".py"
        spec = step["selection"]
        checked(script, spec["script"])
        data = checked(name + ".json", step["sha256"])
        rows = json.loads(data)
        inputs.append(data.decode())
        source = plan["source"]
        if "comparison" in plan:
            primary = step.get("parent", i)
            if primary not in (0, 1) or step.get("cohort") != ("A", "B")[primary]:
                raise ValueError("Cohort mismatch")
            if primary == 1:
                source = plan["comparison"]["source"]
        if len(rows) != spec["included"] or spec["table"] != source:
            raise ValueError("Unexpected input")
        if i >= end:
            if not planner or "follow" not in step:
                raise ValueError("Unexpected follow-up")
        elif "parent" in step and "sequence" not in plan and "single" not in plan:
            expected, program = follow.pop(step["parent"])
            if rows != expected or spec["script"] != program:
                raise ValueError("Unexpected sensitivity input or program")
        raw = subprocess.check_output([sys.executable, "-I", script], input=data)
        output = json.loads(raw)
        reproduced.append(dict(output=output))
        for key in ("n", "series", "metrics", "r_values"):
            compare(output[key], result["output"][key])
        for key in ("checks", "independent"):
            if spec.get("robust"):
                compare(output[key], result["output"][key])
            elif key in output or key in result["output"]:
                raise ValueError("Unexpected alternative")
        if spec["method"] == "adjusted":
            if plan.get("storage"):
                cols = list(zip(*(r for r in rows if None not in r), strict=True))
                binary = spec["transforms"][0] == "category"
                for reference in spec["reference"]:
                    compare(
                        storage_regression.fit(cols, binary, int(reference[0])), reference, 1e-10
                    )
            for row, reference in zip(output["series"], spec["reference"], strict=True):
                if row[:2] != reference[:2] or any(
                    not math.isclose(x, y, rel_tol=1e-6, abs_tol=1e-10)
                    for x, y in zip(row[2:], reference[2:], strict=True)
                ):
                    raise ValueError("R and reference estimates disagree")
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
    if "validation" in plan:
        checked("model_forecast.py", plan["validation"]["rule"])
        import model_forecast

        model_forecast.verify(plan, inputs, plan["results"])
        # Estimates were compared with tolerance above. Recompute every
        # threshold decision independently without rounding near the null.
        test = plan["validation"]
        outcomes = model_forecast.evaluate(test["protocol"], reproduced)
        if [f["status"] for f in outcomes] != [f["status"] for f in test["findings"]]:
            raise ValueError("Different validation outcome")
    if "single" in plan:
        policy = plan["single"]
        checked("model_trials.py", policy["models"])
        checked("single_trials.py", policy["rule"])
        import single_trials

        single_trials.verify(policy, plan["steps"], inputs, reproduced, complete=True)
    if "sequence" in plan:
        checked("model_trials.py", plan["sequence"]["sha256"])
        import model_trials

        model_trials.verify(
            plan["sequence"]["candidates"], plan["steps"], inputs, reproduced, complete=True
        )
    if follow:
        raise ValueError("Missing follow-up")
    if planner:
        decisions, jobs = followup_rule.plan(plan["steps"][:end], inputs[:end], reproduced[:end])
        if "experiment" in plan:
            checked("experiment_rule.py", plan["experiment"]["sha256"])
            import experiment_rule

            boundary = end + len(jobs)
            for k, decision in decisions.items():
                reproduced[k]["finding"] = decision
                reproduced[k]["decision"] = plan["results"][k]["decision"]
            if "iteration" in plan:
                checked("hypothesis_rule.py", plan["iteration"]["sha256"])
                import hypothesis_rule

                if plan["iteration"]["limit"] != hypothesis_rule.LIMIT:
                    raise ValueError("Different investigation limit")
                jobs.extend(
                    hypothesis_rule.reconstruct(
                        plan["steps"], inputs, reproduced, boundary, plan["rounds"], complete=True
                    )
                )
            else:
                jobs.extend(
                    experiment_rule.reconstruct(
                        plan["steps"][:boundary],
                        inputs[:boundary],
                        reproduced[:boundary],
                        plan["trial"],
                    )
                )
        if jobs != list(zip(plan["steps"][end:], inputs[end:], strict=True)):
            raise ValueError("Different investigation steps")
        for k, decision in decisions.items():
            if plan["results"][k]["finding"] != decision:
                raise ValueError("Different investigation decision")
        for i in range(end, len(inputs)):
            step = plan["steps"][i]
            if step["follow"] == "ranks":
                k = step["parent"]
                followup_rule.verify_rank(
                    json.loads(inputs[k]), decisions[k]["pair"], reproduced[i]["output"]
                )
    print("All steps reproduced")


if __name__ == "__main__":
    main()
