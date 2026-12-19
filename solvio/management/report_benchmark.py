"""Offline evaluation of linked Auto reports. Scores never feed the planner."""

import json
import re

from django.conf import settings

from solvio import investigation_report as report
from solvio.cohort_reviews import digest
from solvio.publications import pmid
from solvio.sources import PUBMED
from solvio.tool_registry import unique_object

from .commands.replay_investigation import verified_replay
from .investigations import rate
from .public_trials import read_review

FIXTURE = settings.ROOT / "benchmarks/report_questions.json"
LIMITS = {"priority": "conflicts", "limit": 3, "review": False}


def load_cases(manifest=None, selected=None):
    """Validate a complete question set before constructing paths or contacting a model."""
    cases = json.loads((manifest or FIXTURE).read_bytes(), object_pairs_hook=unique_object)
    if not isinstance(cases, list) or not 1 <= len(cases) <= 50:
        raise ValueError("Expected 1–50 investigations.")
    names = {"attempts", "manifest"}
    for case in cases:
        if not isinstance(case, dict) or set(case) != {"id", "questions", "references", "opposite"}:
            raise ValueError("Invalid case fields.")
        key, questions, papers = case["id"], case["questions"], case["references"]
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", key)
            or key in names
            or not isinstance(questions, list)
            or not 2 <= len(questions) <= 3
            or not all(
                isinstance(q, str) and 0 < len(q.strip()) <= 2000 and q == q.strip()
                for q in questions
            )
            or len(set(questions)) != len(questions)
            or not isinstance(papers, list)
            or len(papers) != len(questions)
            or not all(isinstance(p, str) and re.fullmatch(r"[1-9][0-9]{0,10}", p) for p in papers)
            or len(set(papers)) != len(papers)
            or type(case["opposite"]) is not bool
        ):
            raise ValueError("Invalid case.")
        names.add(key)
    if selected:
        cases = [case for case in cases if case["id"] == selected]
        if not cases:
            raise ValueError("Unknown case.")
    return cases


def evaluate_case(case, path):
    rounds, checksum, snapshot = [], None, {}
    if path.exists():
        replay = verified_replay(path)["replay"]
        snapshot = replay["snapshot"]
        rounds, checksum = snapshot["rounds"], replay["sha256"]
        if (
            snapshot["schema"] != report.SCHEMA
            or [r["question"] for r in rounds] != case["questions"][: len(rounds)]
            or len({r["id"] for r in rounds}) != len(rounds)
            or any(
                r["plan"].get("discovery") != LIMITS
                or not 1 <= len(r["searches"]) <= LIMITS["limit"]
                or any(s["kind"] != PUBMED for s in r["searches"] + r["sources"])
                for r in rounds
            )
        ):
            raise ValueError("Replay does not match the benchmark questions or search scope.")
    targets = set(case["references"])
    entries, mapping = report.index_sources(rounds)
    identifiers = {
        i: {pmid(s) for _, _, s in entry["occurrences"]} - {""}
        for i, entry in enumerate(entries, 1)
    }
    retrieved = targets & set().union(*identifiers.values())
    cited, published = set(), set()
    claims, promoted = {}, {}
    references = valid = uncited = omitted = 0
    for number, (r, local) in enumerate(zip(rounds, mapping, strict=True), 1):
        audits = report.audit_round(r)
        omitted += audits[0]["omitted"]
        for index, row in enumerate(audits[0]["rows"]):
            refs = [local.get(c["source"]) for c in row["citations"]]
            if not refs:
                uncited += 1
                continue
            references += len(refs) + row["omitted"]
            valid += sum(ref is not None for ref in refs)
            key = f"r{number}-s{index + 1}"
            promoted[key] = report.claim_status(audits, index, entries, refs) == "support"
            sources = []
            for citation, ref in zip(row["citations"], refs, strict=True):
                if not ref:
                    sources.append(None)
                    continue
                cited.update(identifiers[ref])
                if promoted[key]:
                    published.update(identifiers[ref])
                source = r["sources"][citation["source"] - 1]
                sources.append({k: source.get(k, "") for k in ("key", "title", "excerpt")})
            claims[key] = {
                "statement": row["claim"],
                "citations": sources,
                "omitted": row["omitted"],
            }
    # Only compare pairs actually shown by the report, never inferred from a co-citation.
    pair = any(
        bool(
            identifiers[a] & targets
            and identifiers[b] & targets
            and (identifiers[a] & targets).isdisjoint(identifiers[b] & targets)
        )
        for _, _, a, b, *_ in report.comparisons(
            entries,
            ratios=snapshot.get("comparisonVersion", 1) >= 2,
            explain=snapshot.get("comparisonVersion") == 3,
            endpoints=bool(snapshot.get("checkedRatioVersion")),
        )[:10]
    )
    searches = [s for r in rounds for s in r["searches"]]
    complete = len(rounds) == len(case["questions"])
    result = {
        "case": case["id"],
        "reportSha256": checksum,
        "complete": complete,
        "rounds": len(rounds),
        "searches": len(searches),
        "failedSearches": sum(bool(s.get("error") or s.get("failure")) for s in searches),
        "records": len(entries),
        "repeats": sum(len(e["occurrences"]) - 1 for e in entries),
        "references": sorted(targets),
        "retrieved": sorted(retrieved),
        "cited": sorted(targets & cited),
        "inFindings": sorted(targets & published),
        "missedInSearch": sorted(targets - retrieved),
        "notCited": sorted(retrieved - cited),
        # A review held before drafting can never appear in the citation audit.
        "correctionHolds": sorted(
            targets
            & {
                pmid(r["sources"][n - 1])
                for r in rounds
                for n in r["plan"].get("contrastHolds", [])
            }
        ),
        "heldForReview": sorted((targets & cited) - published),
        "numericWarnings": sum(
            bool(check.get("quantityChecks"))
            for r in rounds
            for assessment in r["assessments"]
            for check in assessment["checks"]
        ),
        "citationLinks": rate(valid, references),
        "uncited": uncited,
        "omittedStatements": omitted,
        "citedStatements": len(claims),
        "acceptedStatements": sum(promoted.values()),
        "expectedOpposition": case["opposite"],
        "oppositionSignal": pair if retrieved == targets else None,
    }
    evidence = {
        "questions": case["questions"],
        "referencePMIDs": case["references"],
        "claims": claims,
        "findings": [key for key, kept in promoted.items() if kept],
    }
    return result, evidence, promoted, sum(bool(r["sources"]) for r in rounds)


def blind_claims(version, material, decisions):
    # Stable opaque keys allow offline scoring without putting the lookup table in the packet.
    evidence, labels = {}, {}
    for case, row in material.items():
        for item, claim in row["claims"].items():
            key = digest([version, case, item])[:20]
            if key in evidence:
                raise ValueError("Duplicate review item.")
            evidence[key] = claim
            labels[key] = {"claim": decisions[case][item]}
    if not evidence:
        raise ValueError("No cited claims to review.")
    keys = sorted(evidence)
    return {
        "version": version,
        "instructions": (
            "Review each statement independently against the supplied excerpts only. "
            "Mark support if every material detail is supported, all citations contribute "
            "and none are missing or omitted. Check outcomes, comparison groups, quantities, "
            "units, timing and uncertainty. Otherwise mark flag. Use skip if unable to judge. "
            "Edit only reviewer (a pseudonymous code) and answers."
        ),
        "reviewer": "",
        "evidence": {key: evidence[key] for key in keys},
        "answers": {key: {"claim": None} for key in keys},
    }, labels


def score_reviews(template, decisions, reviews):
    (a, left), (b, right) = [read_review(path, template) for path in reviews]
    if a == b:
        raise ValueError("Use two distinct reviewer codes.")
    skipped, disagreements = [], []
    accepted, withheld, comparisons = [], [], []
    for case, items in left.items():
        for key, label in items.items():
            other = right[case][key]
            if "skip" in (label, other):
                skipped.append([case, key])
            elif label != other:
                disagreements.append([case, key])
            elif key == "comparison":
                comparisons.append(label == "support")
            elif decisions[case][key]:
                accepted.append(label == "support")
            else:
                withheld.append(label == "support")
    agreed = len(comparisons) + len(accepted) + len(withheld)
    return {
        "agreement": rate(agreed, agreed + len(disagreements)),
        "jointlyRated": rate(
            agreed + len(disagreements), agreed + len(disagreements) + len(skipped)
        ),
        "flaggedAccepted": rate(accepted.count(False), len(accepted)),
        "supportedRecovered": rate(sum(accepted), sum(accepted) + sum(withheld)),
        "supportedAccepted": rate(sum(accepted), len(accepted)),
        "supportedWithheld": rate(sum(withheld), len(withheld)),
        "comparisonAdequate": rate(sum(comparisons), len(comparisons)),
        "skipped": skipped,
        "disagreements": disagreements,
    }


def evaluate(folder, selected=None, packet=False, reviews=None, *, blind=False, manifest=None):
    cases = load_cases(manifest, selected)
    marker = folder / "manifest.json"
    if manifest or marker.exists():
        if json.loads(marker.read_bytes(), object_pairs_hook=unique_object) != {
            "sha256": digest(cases)
        }:
            raise ValueError("The question set changed since the run.")
    if not folder.is_dir():
        raise ValueError("Choose a known case and an existing replay directory.")
    results, material, decisions = [], {}, {}
    evidence_rounds = {}
    for case in cases:
        key = case["id"]
        row, evidence, promoted, evidence_rounds[key] = evaluate_case(
            case, folder / (key + ".json")
        )
        results.append(row)
        if row["rounds"]:
            material[key], decisions[key] = evidence, promoted
    version = digest([cases, results, material])
    template = {
        "version": version,
        "instructions": (
            "Review independently. Edit only reviewer (a pseudonymous code) and answers. "
            "For each claim, select support only if all material details are supported by its cited "
            "excerpts together, each citation contributes and no citations are missing. Otherwise flag. "
            "For comparison, consult all reference PMIDs. Select support only if the listed findings "
            "accurately give all requested outcomes and estimates, convey uncertainty, and distinguish "
            "opposite directions from differences in significance, populations or study designs. "
            "Flag an absent or inadequate comparison. Enter skip if unable to judge."
        ),
        "reviewer": "",
        "evidence": material,
        "answers": {key: dict.fromkeys([*items, "comparison"]) for key, items in decisions.items()},
    }
    if packet or reviews:
        if not material:
            raise ValueError("No reports to review.")
        if blind:
            template, decisions = blind_claims(version, material, decisions)
        if packet:
            return template

    def coverage(key):
        return rate(sum(len(r[key]) for r in results), sum(len(r["references"]) for r in results))

    def signal(opposite):
        rows = [
            r["oppositionSignal"]
            for r in results
            if r["expectedOpposition"] == opposite and r["oppositionSignal"] is not None
        ]
        return rate(sum(rows), len(rows))

    summary = {
        "completed": rate(sum(r["complete"] for r in results), len(results)),
        "roundsWithEvidence": rate(
            sum(evidence_rounds.values()), sum(len(c["questions"]) for c in cases)
        ),
        (
            "bothRoundsWithEvidence"
            if all(len(c["questions"]) == 2 for c in cases)
            else "allRoundsWithEvidence"
        ): rate(sum(evidence_rounds[c["id"]] == len(c["questions"]) for c in cases), len(cases)),
        "retrieved": coverage("retrieved"),
        "cited": coverage("cited"),
        "inFindings": coverage("inFindings"),
        "citationLinks": rate(
            *(sum(r["citationLinks"][k] for r in results) for k in ("hits", "total"))
        ),
        "oppositionDetected": signal(True),
        "falseOpposition": signal(False),
        "failedSearches": sum(r["failedSearches"] for r in results),
    }
    return {
        "version": version,
        "fixtureSha256": digest(cases),
        "summary": summary,
        "results": results,
        "independent": score_reviews(template, decisions, reviews) if reviews else None,
    }
