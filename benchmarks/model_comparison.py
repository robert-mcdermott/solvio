"""Replay the shared 60 cases and separately summarize earlier PubMedQA blocks."""

import os
from pathlib import Path

import django

from benchmarks import evidence_first as ef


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
    corpus, labels, gold = ef.cases()
    runs = ef.qa.read(ef.SCORES)
    runs.append(ef.qa.read(Path(__file__).with_name("opus_extraction_scores.json")))
    for run in runs:
        totals = compare(corpus, labels, gold, run)
        print(run["model"], run["protocol"], totals)
    earlier = ergo_cases()
    if earlier.keys() & corpus.keys():
        raise ValueError("Unexpected overlap with the earlier Ergo runs")
    print("PubMedQA only. Separate questions and prompts for Ergo.")
    print("ergo:cloud", by_label(earlier))
    for run in runs:
        answers = {k: (labels[k], v["after"]) for k, v in run["cases"].items() if k not in gold}
        print(run["model"], run["protocol"], by_label(answers))


if __name__ == "__main__":
    main()
