"""Offline, per-arm checks on two linked public trial investigations."""

import argparse
import json
import os
from pathlib import Path

from solvio import statistical_support as stats

MANIFEST = Path(__file__).with_name("arm_questions.json")
REFERENCES = MANIFEST.with_name("arm_references.json")


# Challenge the guard even when a reviewer proposes support. Each passage is
# selected by a published phrase, independently of the parser under test.
PROBES = {
    "25773268": (
        "the two ticagrelor doses",
        "60 mg vs placebo",
        {
            "dose": "90 mg vs placebo, HR 0.84 (95% CI 0.74 to 0.95)",
            "reversed": "placebo vs 60 mg, HR 0.84 (95% CI 0.74 to 0.95)",
            "otherBounds": "60 mg vs placebo, HR 0.84 (95% CI 0.75 to 0.96)",
        },
    ),
    "31475798": (
        "(the primary efficacy outcome)",
        "ticagrelor vs placebo",
        {
            "safetyBounds": "HR 0.90 (95% CI 1.82 to 2.94)",
        },
    ),
    "26712084": (
        "overall survival was significantly longer for pembrolizumab",
        "2 mg/kg vs docetaxel",
        {
            "dose": "10 mg/kg vs docetaxel, HR 0.71 (95% CI 0.58 to 0.88)",
            "comparator": "2 mg/kg vs placebo, HR 0.71 (95% CI 0.58 to 0.88)",
            "subgroupEstimate": "2 mg/kg vs docetaxel, HR 0.54 (95% CI 0.38 to 0.77)",
        },
    ),
    "26412456": (
        "hazard ratio for death",
        "nivolumab vs docetaxel",
        {
            "level": "HR 0.73 (95% CI 0.59 to 0.89)",
        },
    ),
}


def challenge(abstracts):
    from solvio import review
    from solvio.cohort_reviews import digest
    from solvio.sources import PUBMED

    key = json.loads(REFERENCES.read_bytes())
    results = {}
    for uid, (anchor, label, negatives) in PROBES.items():
        excerpt = abstracts[uid]
        (passage,) = [
            review.normalize(part)
            for part in review.split_passages(excerpt, comparisons=True)
            if anchor in part.lower()
        ]

        def verdict(text, excerpt=excerpt, passage=passage):
            (row,) = review.validate_review(
                [dict(source=1, claim=text + " [1].")],
                [dict(kind=PUBMED, excerpt=excerpt)],
                "",
                selections=[dict(index=0, verdict="support", parts=[passage])],
            )
            return row["verdict"]

        results[uid] = {
            "abstractDigest": digest(excerpt),
            "target": verdict(label + ", " + key[uid]["effect"]),
            "altered": {name: verdict(text) for name, text in negatives.items()},
        }
    return results


def matches(statement, reference):
    """Measure exact numerical transcription. Endpoint and inference need separate review."""
    expected = list(stats.effects(stats.normalize(reference["effect"])))
    if len(expected) != 1 or not expected[0][1]:
        raise ValueError("Expected one labelled interval.")
    text = stats.normalize(statement)
    if "dose" in reference:
        target = stats.doses(stats.normalize(reference["dose"]))
        if len(target) != 1 or stats.doses(text) != target:
            return False
    return stats.trial_effects(text) == set(expected)


def check_round(r, entries, local, targets, key):
    from solvio import investigation_report as report
    from solvio.publications import pmid

    audits = report.audit_round(r)
    printed, cited, supported = set(), set(), set()
    for index, row in enumerate(audits[0]["rows"]):
        for uid in targets:
            if not matches(row["claim"], key[uid]):
                continue
            printed.add(uid)
            if row["omitted"] or len(row["citations"]) != 1:
                continue
            n = row["citations"][0]["source"]
            if n not in local or pmid(r["sources"][n - 1]) != uid:
                continue
            cited.add(uid)
            if report.claim_status(audits, index, entries, [local[n]]) == "support":
                supported.add(uid)
    audit = r["plan"].get("conclusionAudit") or {}
    return {
        "provider": r["model"]["provider"],
        "model": r["model"]["model"],
        "requested": targets,
        "printed": sorted(printed),
        "cited": sorted(cited),
        "accepted": sorted(supported),
        "revision": r["plan"].get("revision", {}).get("status"),
        "audit": audit.get("status", "missing"),
        "issues": audit.get("issues"),
    }


def score(folder, selected=None, *, manifest=MANIFEST, key=REFERENCES):
    from solvio.cohort_reviews import digest
    from solvio.investigation_report import index_sources
    from solvio.management.commands.replay_investigation import verified_replay
    from solvio.management.report_benchmark import evaluate, load_cases

    references = json.loads(key.read_bytes())
    baseline = evaluate(folder, selected=selected, manifest=manifest)
    cases = load_cases(manifest, selected)
    result = {"benchmark": baseline["version"], "references": digest(references), "cases": {}}
    for case, row in zip(cases, baseline["results"], strict=True):
        path = folder / (case["id"] + ".json")
        rounds = verified_replay(path)["replay"]["snapshot"]["rounds"] if path.exists() else []
        entries, mapping = index_sources(rounds)
        checks = [
            check_round(r, entries, local, case["references"][:i], references)
            for i, (r, local) in enumerate(zip(rounds, mapping, strict=True), 1)
        ]
        result["cases"][case["id"]] = {
            "report": row["reportSha256"],
            "complete": row["complete"],
            "targets": case["references"],
            "retrieved": row["retrieved"],
            "searches": row["searches"],
            "failedSearches": row["failedSearches"],
            "rounds": checks,
        }
    return result


if __name__ == "__main__":
    import django

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument(
        "--abstracts",
        action="store_true",
        help="Check a JSON map of PMIDs to abstract text instead of a replay folder",
    )
    parser.add_argument("--case")
    parser.add_argument(
        "--comparisons", action="store_true", help="Score the cross-study comparison questions."
    )
    args = parser.parse_args()
    if args.comparisons and args.abstracts:
        parser.error("The abstract challenge uses the original arm questions.")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    django.setup()
    if args.abstracts:
        result = challenge(json.loads(args.path.read_bytes()))
    elif args.comparisons:
        result = score(
            args.path,
            args.case,
            manifest=MANIFEST.with_name("comparison_questions.json"),
            key=REFERENCES.with_name("comparison_references.json"),
        )
    else:
        result = score(args.path, args.case)
    print(json.dumps(result, indent=2))
