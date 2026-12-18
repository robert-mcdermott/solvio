"""Replay the shared 60 cases and separately summarize earlier PubMedQA blocks."""

import argparse
import json
import os
from pathlib import Path

import django

from benchmarks import evidence_first as ef
from solvio.providers import interrupted


def compact(corpus, run):
    """Retain extraction-only predictions without an invented baseline or answer text."""
    if (
        run.get("extract") is not True
        or run["inputs"] != ef.fingerprint(corpus)
        or run["cases"].keys() != corpus.keys()
    ):
        raise ValueError("Expected an extraction run on the complete question set")
    rows = {}
    for key, case in corpus.items():
        result = run["cases"][key]
        answer = result["answer"]
        failed = result.get("error") or not answer.strip() or interrupted(answer)
        rows[key] = {
            "after": "failed" if failed else ef.qa.verdict(answer),
            "results": ef.result_ids(case, result.get("findings")),
            "hash": ef.fingerprint(answer),
        }
    return {k: run[k] for k in (*ef.META, "protocol")} | {"cases": rows}


def shared_runs():
    runs = ef.qa.read(ef.SCORES)
    for name in ("opus", "ergo"):
        runs.append(ef.qa.read(Path(__file__).with_name(f"{name}_extraction_scores.json")))
    return runs


def compare(corpus, labels, gold, run):
    if run["inputs"] != ef.fingerprint(corpus) or run["cases"].keys() != corpus.keys():
        raise ValueError("Different question set")
    totals = dict(complete=0, pubmed=0, scifact=0, valid=0, rationale=0, both=0, reversed=0)
    for key, case in corpus.items():
        row = run["cases"][key]
        answer = row["after"]
        if answer not in (*ef.qa.LABELS, "unparsed", "failed"):
            raise ValueError("Unknown label")
        correct = answer == labels[key]
        totals["complete"] += answer in ef.qa.LABELS
        totals["scifact" if key in gold else "pubmed"] += correct
        totals["reversed"] += {answer, labels[key]} == {"yes", "no"}
        ids = row["results"]
        if ids is None:
            continue
        results = ef.selected_results(case, ids)
        totals["valid"] += 1
        if key in gold and ef.rationale_match(results, gold[key]):
            totals["rationale"] += 1
            totals["both"] += correct
    return totals


def ergo_cases():
    """Keep one original answer per question, excluding reruns and review topics."""
    blocks = ef.qa.read(Path(__file__).with_name("conclusion_scores.json"))
    readings = ef.qa.read(Path(__file__).with_name("blind_scores.json"))
    answers = {}
    for run in (
        blocks["development"],
        blocks["held_out"],
        readings["fresh"]["answers"]["ergo"]["initial"],
        readings["confirmation"]["answers"]["ergo"]["default"],
    ):
        batch = {k: (r["expected"], r["predicted"]) for k, r in run["audit"].items() if k.isdigit()}
        if run["model"] != "ergo:cloud" or len(batch) != 18 or answers.keys() & batch.keys():
            raise ValueError("Expected four disjoint Ergo blocks")
        answers.update(batch)
    return answers


def by_label(rows):
    return {
        label: (
            sum(y == x == label for y, x in rows.values()),
            sum(y == label for y, x in rows.values()),
        )
        for label in ("yes", "no", "maybe")
    } | {"maybeOnDefinite": sum(y in ("yes", "no") and x == "maybe" for y, x in rows.values())}


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    django.setup()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compact", type=Path, help="Print compact scores for one extraction run")
    args = parser.parse_args()
    corpus, labels, gold = ef.cases()
    if args.compact:
        print(json.dumps(compact(corpus, ef.qa.read(args.compact)), indent=2))
        return
    runs = shared_runs()
    for run in runs:
        totals = compare(corpus, labels, gold, run)
        print(run["model"], run["protocol"], totals)
    earlier = ergo_cases()
    if earlier.keys() & corpus.keys():
        raise ValueError("Unexpected overlap with the earlier Ergo runs")
    print("Earlier PubMedQA blocks, separate questions and prompts")
    print("ergo:cloud", by_label(earlier))
    print("Shared PubMedQA questions by reference label")
    for run in runs:
        answers = {k: (labels[k], v["after"]) for k, v in run["cases"].items() if k not in gold}
        print(run["model"], run["protocol"], by_label(answers))


if __name__ == "__main__":
    main()
