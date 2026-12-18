"""Replay paired direction changes with the same excerpts in each arm."""

import os
from pathlib import Path

import django

from benchmarks import evidence_first as ef
from benchmarks import model_comparison as comparison

SCORES = Path(__file__).with_name("conclusion_scope_scores.json")


def fresh_cases(shared, per_class=10):
    data = ef.qa.read(ef.ROOT / "pqal.json")
    exclude = set(shared) | set(comparison.ergo_cases())
    fresh, labels = ef.qa.sample({k: v for k, v in data.items() if k not in exclude}, per_class)
    return {k: (q + ef.SHORT, p, t) for k, (q, p, t) in fresh.items()}, labels


def changes(labels, before, after):
    if labels.keys() != before.keys() or labels.keys() != after.keys():
        raise ValueError("Missing or unexpected answers")
    summary = {}
    for name, answers in (("before", before), ("after", after)):
        rows = {k: (labels[k], v) for k, v in answers.items()}
        if any(v not in (*ef.qa.LABELS, "failed", "unparsed") for v in answers.values()):
            raise ValueError("Unknown prediction")
        summary[name] = comparison.by_label(rows) | {
            "correct": sum(x == y for x, y in rows.values()),
            "reversed": sum({x, y} == {"yes", "no"} for x, y in rows.values()),
            "unanswered": sum(y not in ef.qa.LABELS for _, y in rows.values()),
        }
    summary["gained"] = sum(before[k] != y == after[k] for k, y in labels.items())
    summary["lost"] = sum(before[k] == y != after[k] for k, y in labels.items())
    return summary


def replay(corpus, labels, gold, baseline, revised):
    if any(baseline[k] != revised[k] for k in ef.META):
        raise ValueError("Different input or model settings")
    for run in (baseline, revised):
        comparison.compare(corpus, labels, gold, run)
    if any(baseline["cases"][k]["results"] != revised["cases"][k]["results"] for k in corpus):
        raise ValueError("Different result selections")
    return {
        name: changes(
            {k: labels[k] for k in keys},
            {k: baseline["cases"][k]["after"] for k in keys},
            {k: revised["cases"][k]["after"] for k in keys},
        )
        for name, keys in (("PubMedQA", labels.keys() - gold.keys()), ("SciFact", gold))
    }


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    django.setup()
    corpus, labels, gold = ef.cases()
    records = ef.qa.read(SCORES)
    baseline = ef.qa.read(Path(__file__).with_name("ergo_extraction_scores.json"))
    for variant in ("first", "investigation"):
        print(variant, replay(corpus, labels, gold, baseline, records[variant]))
        print("Evidence check", comparison.compare(corpus, labels, gold, records[variant]))
    fresh, expected = fresh_cases(corpus)
    confirmation, held_out = fresh_cases(corpus.keys() | fresh.keys(), per_class=8)
    if records["confirmation"]["guidance"] != records["research"]["scopeGuidance"]:
        raise ValueError("Confirmation used different guidance")
    check_chat(baseline, records["research"], fresh, expected, ("after", "scopeCheck"))
    check_chat(baseline, records["confirmation"], confirmation, held_out, ("final",))
    last, targets = fresh_cases(corpus.keys() | fresh.keys() | confirmation.keys(), per_class=8)
    investigation = records["investigationConfirmation"]
    if investigation["guidance"] != records["investigation"]["guidance"]:
        raise ValueError("Investigation confirmation used different guidance")
    check_chat(baseline, investigation, last, targets, ("investigation",))


def check_chat(baseline, chat, fresh, expected, arms):
    if (
        chat["inputs"] != ef.fingerprint(fresh)
        or chat["cases"].keys() != fresh.keys()
        or any(chat[k] != baseline[k] for k in ("model", "provider", "effort"))
    ):
        raise ValueError("Changed research questions")
    before = {k: row["before"] for k, row in chat["cases"].items()}
    for arm in arms:
        print(
            "Paired",
            arm,
            changes(expected, before, {k: row[arm] for k, row in chat["cases"].items()}),
        )


if __name__ == "__main__":
    main()
