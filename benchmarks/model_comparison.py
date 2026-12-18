"""Replay evidence selection and answer direction on the same 60 public cases."""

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


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    django.setup()
    corpus, labels, gold = ef.cases()
    runs = ef.qa.read(ef.SCORES)
    runs.append(ef.qa.read(Path(__file__).with_name("opus_extraction_scores.json")))
    for run in runs:
        totals = compare(corpus, labels, gold, run)
        print(run["model"], run["protocol"], totals)


if __name__ == "__main__":
    main()
