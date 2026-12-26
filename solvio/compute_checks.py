"""Bind adaptive decisions and replay artifacts to the approved numerical pipeline."""

import hmac
import json
from pathlib import Path

from django.core.signing import Signer

from deploy.analysis import r_check

from . import (
    experiment_rule,
    followup_rule,
    hypothesis_rule,
    model_forecast,
    model_trials,
    sensitivity_rule,
    single_trials,
    storage_regression,
    storage_trials,
)
from .generated_contract import AdjustedResult, AdjustedSettings, ExploreResult, ExploreSettings
from .project_survival import SurvivalResult, SurvivalSettings
from .visit_contract import digest

FORECAST = Path(model_forecast.__file__).read_text()
FORECAST_RULE = digest(FORECAST)
MODELS = Path(model_trials.__file__).read_text()
MODEL_RULE = digest(MODELS)
SINGLE = Path(single_trials.__file__).read_text()
SINGLE_RULE = digest(SINGLE)
STORAGE = Path(storage_regression.__file__).read_text()
STORAGE_RULE = digest(STORAGE)
STORAGE_TRIALS = Path(storage_trials.__file__).read_text()
STORAGE_TRIAL_RULE = digest(STORAGE_TRIALS)
HYPOTHESES = Path(hypothesis_rule.__file__).read_text()
ITERATION = dict(sha256=digest(HYPOTHESES), limit=hypothesis_rule.LIMIT)
EXPERIMENT = Path(experiment_rule.__file__).read_text()
EXPERIMENT_SHA = digest(EXPERIMENT)
PLANNER = Path(followup_rule.__file__).read_text()
FOLLOWUP = {"rule": "conflicts-v1", "sha256": digest(PLANNER)}
RULE = Path(sensitivity_rule.__file__).read_text()
POLICY = {"rule": "deviation-v1", "sha256": digest(RULE), "cutoff": sensitivity_rule.CUTOFF}


def check_step(step, payload, output):
    """Build a case-deletion input with the exact primary program."""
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
    if step.get("follow") == "ranks":
        parent = step["parent"]
        followup_rule.verify_rank(
            json.loads(run.inputs[parent]), run.results[parent]["finding"]["pair"], result["output"]
        )
    if uses_trials(run):
        run.plan["decide"] = True
    elif "single" in run.plan:
        child = single_trials.following(
            run.plan["single"], run.plan["steps"], run.inputs, [*run.results, result]
        )
        if child:
            step, payload = child
            selection(step).rows(payload)
            run.plan["steps"].append(step)
            run.inputs.append(payload)
    run.results.append(result)
    if uses_trials(run):
        seal_trials(run)
    if "sequence" in run.plan and len(run.results) == len(run.inputs):
        for child, payload in model_trials.jobs(
            run.plan["sequence"]["candidates"], run.plan["steps"], run.inputs, run.results
        ):
            selection(child).rows(payload)
            run.plan["steps"].append(child)
            run.inputs.append(payload)
        if len(run.results) == len(run.inputs):
            run.plan["predictions"] = model_forecast.protocol(run.plan, run.results)
    if "validation" in run.plan and len(run.results) == len(run.inputs):
        test = run.plan["validation"]
        test["findings"] = model_forecast.evaluate(test["protocol"], run.results)
        model_forecast.verify(run.plan, run.inputs, run.results)
    if "planner" in run.plan and "follow" not in step and len(run.results) == len(run.inputs):
        decisions, jobs = followup_rule.plan(run.plan["steps"], run.inputs, run.results)
        for k, decision in decisions.items():
            run.results[k]["finding"] = decision
        for child, data in jobs:
            selection(child).rows(data)
            run.plan["steps"].append(child)
            run.inputs.append(data)


def verify_round(run):
    """A restart or export must reconstruct the whole round, including skipped checks."""
    steps = run.plan["steps"]
    if run.plan.get("planner") != FOLLOWUP or run.plan.get("adaptive") != POLICY:
        raise ValueError("Unrecognized planner")
    end = next((i for i, s in enumerate(steps) if "follow" in s), len(steps))
    prior = steps[:end]
    if not prior or len(run.results) < end or len(run.inputs) != len(steps):
        raise ValueError
    expected = []
    for k, step in enumerate(prior):
        verified_program(run, k)
        if "parent" in step:
            if not expected or expected.pop(0) != (step, run.inputs[k]):
                raise ValueError
        else:
            decision, follow = check_step(step, run.inputs[k], run.results[k]["output"])
            if decision != run.results[k]["decision"]:
                raise ValueError
            if follow:
                child, data = follow
                expected.append((dict(child, parent=k), data))
    decisions, jobs = followup_rule.plan(prior, run.inputs[:end], run.results[:end])
    if "experiment" in run.plan:
        if run.plan["experiment"]["sha256"] != EXPERIMENT_SHA:
            raise ValueError("Experiment rule changed")
        if "iteration" in run.plan:
            if run.plan["iteration"] != ITERATION or "trial" in run.plan:
                raise ValueError("Investigation changed")
            boundary = end + len(jobs)
            for k in range(end, len(run.results)):
                verified_program(run, k)
            jobs.extend(
                hypothesis_rule.reconstruct(
                    steps,
                    run.inputs,
                    run.results,
                    boundary,
                    run.plan["rounds"],
                    complete=run.state == "complete",
                )
            )
        elif "trial" in run.plan:
            boundary = end + len(jobs)
            for k in range(end, boundary):
                verified_program(run, k)
            jobs.extend(
                experiment_rule.reconstruct(
                    steps[:boundary],
                    run.inputs[:boundary],
                    run.results[:boundary],
                    run.plan["trial"],
                )
            )
    if expected or jobs != list(zip(steps[end:], run.inputs[end:], strict=True)):
        raise ValueError("Follow-up jobs changed")
    if any(run.results[k]["finding"] != v for k, v in decisions.items()):
        raise ValueError("Investigation decision changed")


def source_digest(run, index):
    step = run.plan["steps"][index]
    if "comparison" not in run.plan:
        if "cohort" in step and "single" not in run.plan:
            raise ValueError
        return run.source.sha256
    primary = step.get("parent", index)
    if primary not in (0, 1) or step.get("cohort") != ("A", "B")[primary]:
        raise ValueError
    return run.comparison_source.sha256 if primary else run.source.sha256


def selection(step):
    if step["selection"]["method"] == "survival":
        return SurvivalSettings.model_validate(step["selection"])
    kind = AdjustedSettings if step["selection"]["method"] == "adjusted" else ExploreSettings
    return kind.model_validate(step["selection"])


def validated_output(spec, data, rows):
    if isinstance(spec, SurvivalSettings):
        return SurvivalResult.model_validate(data).verify(spec, rows)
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


def verify_models(run):
    sequence = run.plan["sequence"]
    steps = run.plan["steps"]
    if (
        sequence["sha256"] != MODEL_RULE
        or not run.plan.get("adjusted")
        or "planner" in run.plan
        or any(
            s.get("test") or "parent" in s or s.get("cohort") != "AB"[k]
            for k, s in enumerate(steps[:2])
        )
    ):
        raise ValueError("Adjusted investigation changed")
    for k in range(len(run.results)):
        verified_program(run, k)
    model_trials.verify(
        sequence["candidates"], steps, run.inputs, run.results, complete=run.state == "complete"
    )


def check_validation(run):
    test = run.plan["validation"]
    parent = run.discovery_run
    if not parent or parent.state != "complete" or test["rule"] != FORECAST_RULE:
        raise ValueError("Discovery unavailable")
    verify_models(parent)
    protocol = model_forecast.protocol(parent.plan, parent.results)
    if (
        parent.plan.get("heldout") != str(run.source_id)
        or run.plan["version"] != str(run.source_id)
        or run.plan["source"] != run.source.sha256
        or protocol != test["protocol"]
        or protocol != parent.plan.get("predictions")
        or test["digest"] != model_forecast.fingerprint(protocol)
    ):
        raise ValueError("Different discovery results")
    jobs = [None, *model_forecast.followups(protocol)]
    if [s.get("test") for s in run.plan["steps"]] != jobs or len(run.inputs) != len(jobs):
        raise ValueError("Different validation steps")
    for step in run.plan["steps"]:
        expected = [0] if step.get("test") == "crude" else model_forecast.terms(protocol)
        if selection(step).terms != expected:
            raise ValueError("Different validation terms")
    for k in range(len(run.results)):
        verified_program(run, k)
    if run.state == "complete":
        model_forecast.verify(run.plan, run.inputs, run.results)


def uses_trials(run):
    return run.plan.get("single", {}).get("rule") == STORAGE_TRIAL_RULE


def trial_signature(run):
    # Sign the exact selected numeric inputs, rules and completed results. This
    # keeps queue polling independent of the cost of refitting previous models.
    parts = [
        str(run.pk),
        str(run.source_id),
        run.plan["storage"],
        run.plan["single"],
        run.plan["steps"],
        run.results,
        run.plan.get("decide", False),
        [digest(data) for data in run.inputs],
    ]
    return Signer(salt="solvio.stored-trials.v1").signature(
        json.dumps(parts, allow_nan=False, sort_keys=True, separators=(",", ":"))
    )


def seal_trials(run):
    run.plan["checkpoint"] = trial_signature(run)


def prepare_trial(run):
    verify_single(run, complete=False)
    child, skipped = storage_trials.following(
        run.plan["steps"][0], run.inputs[0], run.plan["steps"], run.results
    )
    if child:
        step, payload = child
        spec = step["selection"]
        spec["script"] = digest(
            r_check.adjusted_program(
                spec["transforms"][0] == "category",
                [int(r[0]) for r in spec["reference"]],
                spec["seed"],
            )
        )
        selection(step).rows(payload)
    return run.plan["checkpoint"], child, skipped


def verify_single(run, *, complete):
    policy = run.plan["single"]
    if (
        policy["rule"] not in (SINGLE_RULE, STORAGE_TRIAL_RULE)
        or ("storage" in run.plan and run.plan["storage"] != STORAGE_RULE)
        or policy["models"] != MODEL_RULE
        or run.plan["version"] != str(run.source_id)
        or run.plan["source"] != run.source.sha256
        or run.plan["steps"][0]["selection"]["table"] != run.source.sha256
        or not run.plan.get("adjusted")
        or "comparison" in run.plan
        or any(
            k in run.plan for k in ("sequence", "validation", "adaptive", "planner", "experiment")
        )
    ):
        raise ValueError("The approved investigation changed")
    if uses_trials(run):
        if (
            not hmac.compare_digest(run.plan["checkpoint"], trial_signature(run))
            or len(run.inputs) != len(run.plan["steps"])
            or len(run.results)
            != len(run.inputs) - int(not complete and not run.plan.get("decide"))
            or (complete and run.plan.get("decide"))
        ):
            raise ValueError("Changed model checkpoint")
        if not complete:
            return
        return [verified_program(run, i) for i in range(len(run.results))]
    scripts = [verified_program(run, i) for i in range(len(run.results))]
    single_trials.verify(policy, run.plan["steps"], run.inputs, run.results, complete=complete)
    return scripts


def verify_branch(run, index):
    """Recheck a pending refit against its primary checkpoint after restarts."""
    steps = run.plan["steps"]
    if steps[index]["selection"]["table"] != source_digest(run, index):
        raise ValueError
    if "single" in run.plan:
        return verify_single(run, complete=False)
    if "validation" in run.plan:
        return check_validation(run)
    if "sequence" in run.plan:
        return verify_models(run)
    if run.plan.get("adaptive", POLICY) != POLICY:
        raise ValueError
    if "planner" in run.plan and (run.plan["planner"] != FOLLOWUP or "adaptive" not in run.plan):
        raise ValueError("The approved planner changed")
    if "experiment" in run.plan and (
        run.plan["experiment"]["sha256"] != EXPERIMENT_SHA or "planner" not in run.plan
    ):
        raise ValueError("The approved experiment changed")
    if "iteration" in run.plan and (
        "experiment" not in run.plan or run.plan["iteration"] != ITERATION
    ):
        raise ValueError("Investigation changed")
    if "follow" in steps[index]:
        return verify_round(run)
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
    scripts = verify_single(run, complete=True) if "single" in run.plan else []
    if "validation" in run.plan:
        check_validation(run)
    if "sequence" in run.plan:
        verify_models(run)
    if "planner" in run.plan:
        verify_round(run)
    expected = []
    for index, (step, payload, result) in enumerate(
        zip(steps, run.inputs, run.results, strict=True)
    ):
        if "single" not in run.plan:
            scripts.append(verified_program(run, index))
        if "follow" in step:
            if "planner" not in run.plan:
                raise ValueError
            if step["follow"] == "ranks":
                parent = step["parent"]
                followup_rule.verify_rank(
                    json.loads(run.inputs[parent]),
                    run.results[parent]["finding"]["pair"],
                    result["output"],
                )
        elif "planner" in run.plan or "sequence" in run.plan or "single" in run.plan:
            # verify_round checked the entire sequence, including omitted pairs.
            continue
        elif "parent" in step:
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
    if run.plan.get("storage"):
        manifest["storage"] = STORAGE_RULE
        manifest["oversized"] = run.plan.get("oversized", [])
    if "single" in run.plan:
        manifest["single"] = run.plan["single"]
    if "validation" in run.plan:
        manifest["validation"] = run.plan["validation"]
    if "sequence" in run.plan:
        manifest["sequence"] = run.plan["sequence"]
    if "planner" in run.plan:
        manifest["planner"] = run.plan["planner"]
    if "iteration" in run.plan:
        manifest.update(
            experiment=run.plan["experiment"],
            iteration=run.plan["iteration"],
            rounds=run.plan["rounds"],
        )
    elif "experiment" in run.plan:
        manifest.update(experiment=run.plan["experiment"], trial=run.plan["trial"])
    if "comparison" in run.plan:
        manifest["comparison"] = dict(
            source=run.comparison_source.sha256, version=run.comparison_source.number
        )
    return dict(
        programs=scripts,
        forecast=FORECAST if "validation" in run.plan else None,
        models=MODELS if "sequence" in run.plan or "single" in run.plan else None,
        storage=STORAGE if run.plan.get("storage") else None,
        single=STORAGE_TRIALS if uses_trials(run) else SINGLE if "single" in run.plan else None,
        hypotheses=HYPOTHESES if "iteration" in run.plan else None,
        experiment=EXPERIMENT if "experiment" in run.plan else None,
        planner=PLANNER if "planner" in run.plan else None,
        rule=RULE if "adaptive" in run.plan else None,
        manifest=json.dumps(manifest, allow_nan=False, indent=2),
        replay=Path(__file__).with_name("compute_replay.py").read_text(),
    )
