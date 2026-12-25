"""Bind adaptive decisions and replay artifacts to the approved numerical pipeline."""

import json
from pathlib import Path

from . import sensitivity_rule
from .generated_contract import AdjustedResult, AdjustedSettings, ExploreResult, ExploreSettings
from .visit_contract import digest

RULE = Path(sensitivity_rule.__file__).read_text()
POLICY = {"rule": "deviation-v1", "sha256": digest(RULE), "cutoff": sensitivity_rule.CUTOFF}


def check_step(step, payload, output):
    """Build the only allowed derived input. Reuse the exact primary program."""
    rows = json.loads(payload)
    decision = sensitivity_rule.decide(step["selection"]["method"], rows, output)
    if decision["status"] != "refit":
        return decision, None
    del rows[decision["row"] - 1]
    data = json.dumps(rows, separators=(",", ":"), allow_nan=False)
    settings = step["selection"].copy()
    settings["included"] -= 1
    settings["excluded"] += 1
    ExploreSettings.model_validate(settings).rows(data)
    return decision, (dict(step, selection=settings, sha256=digest(data)), data)


def checkpoint(run, result):
    """Append the decision, derived projection and verified result in the same transaction."""
    index = len(run.results)
    step = run.plan["steps"][index]
    if "adaptive" in run.plan and "parent" not in step:
        if run.plan["adaptive"] != POLICY:
            raise ValueError("The approved rule changed")
        decision, follow = check_step(step, run.inputs[index], result["output"])
        result["decision"] = decision
        if follow:
            child, data = follow
            run.plan["steps"].append(dict(child, parent=index))
            run.inputs.append(data)
    run.results.append(result)


def source_digest(run, index):
    step = run.plan["steps"][index]
    if "comparison" not in run.plan:
        if "cohort" in step:
            raise ValueError
        return run.source.sha256
    primary = step.get("parent", index)
    if primary not in (0, 1) or step.get("cohort") != ("A", "B")[primary]:
        raise ValueError
    return run.comparison_source.sha256 if primary else run.source.sha256


def selection(step):
    kind = AdjustedSettings if step["selection"]["method"] == "adjusted" else ExploreSettings
    return kind.model_validate(step["selection"])


def validated_output(spec, data, rows):
    kind = AdjustedResult if isinstance(spec, AdjustedSettings) else ExploreResult
    return kind.model_validate(data).verify(spec, rows)


def verified_program(run, index):
    step, payload = run.plan["steps"][index], run.inputs[index]
    spec = selection(step)
    if (
        digest(payload) != step["sha256"]
        or spec.table != source_digest(run, index)
        or not spec.verify_r
    ):
        raise ValueError
    validated_output(spec, run.results[index]["output"], spec.rows(payload))
    return spec.program()


def verify_branch(run, index):
    """Recheck a pending refit against its primary checkpoint after restarts."""
    steps = run.plan["steps"]
    if steps[index]["selection"]["table"] != source_digest(run, index):
        raise ValueError
    if run.plan.get("adaptive", POLICY) != POLICY:
        raise ValueError
    if "parent" not in steps[index]:
        return
    parent = steps[index]["parent"]
    if not 0 <= parent < index or "parent" in steps[parent] or "adaptive" not in run.plan:
        raise ValueError
    primary, payload = steps[parent], run.inputs[parent]
    result = run.results[parent]
    verified_program(run, parent)
    decision, follow = check_step(primary, payload, result["output"])
    if not follow or decision != result["decision"]:
        raise ValueError
    child, data = follow
    if dict(child, parent=parent) != steps[index] or data != run.inputs[index]:
        raise ValueError


def replay_sources(run):
    if run.state != "complete" or run.plan.get("adaptive", POLICY) != POLICY:
        raise ValueError
    steps = run.plan["steps"]
    if not steps or not len(steps) == len(run.inputs) == len(run.results):
        raise ValueError
    expected = []
    scripts = []
    for index, (step, payload, result) in enumerate(
        zip(steps, run.inputs, run.results, strict=True)
    ):
        scripts.append(verified_program(run, index))
        if "parent" in step:
            if not expected or expected.pop(0) != (step, payload):
                raise ValueError
        elif "adaptive" in run.plan:
            decision, follow = check_step(step, payload, result["output"])
            if decision != result["decision"]:
                raise ValueError
            if follow:
                child, data = follow
                expected.append((dict(child, parent=index), data))
    if expected:
        raise ValueError
    # Preserve float precision and omit private chat and user identifiers.
    manifest = dict(
        source=run.source.sha256,
        version=run.source.number,
        environment=run.plan["environment"],
        adaptive=run.plan.get("adaptive"),
        steps=steps,
        results=run.results,
    )
    if "comparison" in run.plan:
        manifest["comparison"] = dict(
            source=run.comparison_source.sha256, version=run.comparison_source.number
        )
    return dict(
        programs=scripts,
        rule=RULE if "adaptive" in run.plan else None,
        manifest=json.dumps(manifest, allow_nan=False, indent=2),
        replay=Path(__file__).with_name("compute_replay.py").read_text(),
    )
