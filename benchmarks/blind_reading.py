"""Evaluate a second reading on the unused PubMedQA split, without any draft."""

import argparse
import asyncio
import json
import os
from pathlib import Path

from benchmarks import conclusions, relevance
from solvio import conclusion_check as check
from solvio.catalog import routes


def inputs(corpus, prompt=check.PROMPT):
    return relevance.fingerprint(
        [prompt, [check.packet(q, papers) for q, papers, _ in corpus.values()]]
    )


async def blind(corpus, path):
    from django.conf import settings

    route = routes()["default"]
    if not settings.CLOUD_ONLY or not route.cloud:
        raise ValueError("Use a cloud model")
    run = dict(model=route.model, provider=route.provider, inputs=inputs(corpus), readings={})
    if path.exists():
        saved = conclusions.read(path)
        if any(run[k] != saved[k] for k in ("model", "provider", "inputs")):
            raise ValueError("Changed check or corpus. Use a fresh path.")
        run = saved
    for key, (q, papers, _) in corpus.items():
        if key in run["readings"]:
            continue
        result = await check.request(check.packet(q, papers), route)
        run["readings"][key] = result
        path.write_text(json.dumps(run, indent=2) + "\n")
        print(key, "ok" if result and "error" not in result else "unavailable", flush=True)


def resolved(corpus, run):
    # Only offline replay accepts the old prompt. Never resume it with new instructions.
    if (
        run["inputs"] not in (inputs(corpus), inputs(corpus, check.ORIGINAL_PROMPT))
        or run["readings"].keys() != corpus.keys()
    ):
        raise ValueError("Changed passages or incomplete check")
    verified = {}
    for key, (q, papers, _) in corpus.items():
        raw = run["readings"][key]
        if raw in ({"error": "budget"}, {"error": "unavailable"}):
            continue
        reading = check.validate(raw, check.packet(q, papers)["papers"])
        if reading["direction"] in conclusions.LABELS and raw["results"]:
            verified[key] = reading["direction"]
    return verified


def tally(labels, answers, readings):
    """Missing answers and checks remain in their own denominators."""
    if labels.keys() != answers.keys() or not readings.keys() <= labels.keys():
        raise ValueError("Unexpected case IDs")
    valid = {k for k, v in answers.items() if v in conclusions.LABELS}
    correct = {k for k in valid if answers[k] == labels[k]}
    disagreements = {k for k in valid & readings.keys() if answers[k] != readings[k]}
    agreements = (valid & readings.keys()) - disagreements
    return dict(
        total=len(labels),
        answered=len(valid),
        correct=len(correct),
        checked=len(readings),
        checkCorrect=sum(labels[k] == v for k, v in readings.items()),
        disagree=len(disagreements),
        flaggedErrors=len(disagreements - correct),
        agreedErrors=len(agreements - correct),
    )


def replay(corpus, labels, experiment):
    readings = {name: resolved(corpus, run) for name, run in experiment["checks"].items()}
    if len(readings) < 2 or set(readings) != set(experiment["answers"]):
        raise ValueError("Expected paired models")
    if len({(r["provider"], r["model"]) for r in experiment["checks"].values()}) != len(readings):
        raise ValueError("Duplicate model")
    for model, runs in experiment["answers"].items():
        for variant, saved in runs.items():
            if any(saved[k] != experiment["checks"][model][k] for k in ("model", "provider")):
                raise ValueError("Mixed routes")
            _, audit = conclusions.replay(corpus, labels, saved)
            answers = {k: v["predicted"] for k, v in audit.items()}
            for reviewer, independent in readings.items():
                print(model, variant, "checked by", reviewer, tally(labels, answers, independent))


def main():
    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    django.setup()
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--live", type=Path, help="Save blind passage choices from the configured cloud model"
    )
    modes.add_argument("--readings", type=Path, help="Score a saved reading file offline")
    parser.add_argument(
        "--answers", type=Path, help="Compare to a saved synthesis run after reading"
    )
    parser.add_argument("--confirmation", action="store_true")
    args = parser.parse_args()
    corpus, labels = conclusions.cases(
        False, fresh=not args.confirmation, confirmation=args.confirmation
    )
    if args.live:
        asyncio.run(blind(corpus, args.live))
    if args.answers:
        if not (args.live or args.readings):
            parser.error("Specify --live or --readings with --answers")
        reading = conclusions.read(args.live or args.readings)
        independent = resolved(corpus, reading)
        draft = conclusions.read(args.answers)
        _, audit, _ = conclusions.evaluate(corpus, labels, draft)
        answers = {k: row["predicted"] for k, row in audit.items()}
        print(draft["model"], "checked by", reading["model"], tally(labels, answers, independent))
    elif args.readings:
        parser.error("Specify --answers with --readings")
    elif args.live:
        return
    else:
        saved = conclusions.read(Path(__file__).with_name("blind_scores.json"))
        replay(corpus, labels, saved["confirmation" if args.confirmation else "fresh"])


if __name__ == "__main__":
    main()
