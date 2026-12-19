"""Score public two-round replays offline. A separate Anthropic reading is opt-in."""

import argparse
import asyncio
import json
import os
import re
from decimal import Decimal
from pathlib import Path

QUESTIONS = Path(__file__).with_name("followup_questions.json")
KEY = QUESTIONS.with_name("followup_references.json")
SUITES = {
    "followup": (QUESTIONS, KEY),
    "findings": (
        QUESTIONS.with_name("finding_questions.json"),
        QUESTIONS.with_name("finding_references.json"),
    ),
    "update": (
        QUESTIONS.with_name("update_questions.json"),
        QUESTIONS.with_name("update_references.json"),
    ),
    "design": (
        QUESTIONS.with_name("design_questions.json"),
        QUESTIONS.with_name("design_references.json"),
    ),
    "open": (
        QUESTIONS.with_name("open_investigation_questions.json"),
        QUESTIONS.with_name("open_investigation_references.json"),
    ),
    "public": (
        QUESTIONS.with_name("public_investigation_questions.json"),
        QUESTIONS.with_name("public_investigation_references.json"),
    ),
    "cohort": (
        QUESTIONS.with_name("cohort_questions.json"),
        QUESTIONS.with_name("cohort_references.json"),
    ),
    "interpretation": (
        QUESTIONS.with_name("interpretation_questions.json"),
        QUESTIONS.with_name("interpretation_references.json"),
    ),
}
# Separate from Solvio's evidence verifier. Only measure transcription of explicit HRs.
NUMBER = r"(\d*\.\d+|\d+)(?!\w|\.\d)"
INTERVAL = re.compile(
    r"\b(?:HR|hazard ratio)\b(?: was| of)?[\s,:=]*"
    + NUMBER
    + r"[\s;,(\[]*(?:"
    + NUMBER
    + r"\s*%)?\s*(?:CI\b|confidence interval\b(?: \[CI\])?)"
    + r"[\s,:=(\[]*"
    + NUMBER
    + r"\s*(?:to|[-–—,])\s*"
    + NUMBER,
    re.I,
)


def estimates(text):
    return {
        tuple(Decimal(v) if v else None for v in m.groups())
        for m in INTERVAL.finditer(text.replace("**", ""))
    }


def searches(r, targets):
    """Do not credit a carried paper or a duplicate as a follow-up discovery."""
    from solvio.publications import pmid

    first, later = set(), set()
    for i, trace in enumerate(r["searches"]):
        if trace.get("failure"):
            continue
        for n in trace["citations"]:
            source = r["sources"][n - 1]
            if pmid(source) in targets and not source.get("publicationAlerts"):
                (later if i else first).add(pmid(source))
    return {
        "initial": sorted(first),
        "additional": sorted(later - first),
        "followups": len(r["searches"]) - 1,
        "failures": [s["failure"] for s in r["searches"] if s.get("failure")],
    }


def inspect(r, targets, key, entries, local):
    from solvio import investigation_report as report
    from solvio.publications import pmid

    audits = report.audit_round(r)
    expected = {uid: estimates(key[uid]["effect"]) for uid in targets}
    if any(len(values) != 1 for values in expected.values()):
        raise ValueError("Expected one reference interval per paper.")
    cited, accepted, wrong_level = set(), set(), set()
    numbers = set()
    for i, row in enumerate(audits[0]["rows"]):
        refs = [c["source"] for c in row["citations"]]
        numbers.update(refs)
        if row["omitted"] or len(refs) != 1 or refs[0] not in local:
            continue
        n = refs[0]
        source = r["sources"][n - 1]
        uid = pmid(source)
        if uid not in targets or source.get("publicationAlerts"):
            continue
        actual = estimates(row["claim"])
        point, level, lo, hi = next(iter(expected[uid]))
        if any((p, low, high) == (point, lo, hi) and c != level for p, c, low, high in actual):
            wrong_level.add(uid)
        if actual == expected[uid]:
            cited.add(uid)
            if report.claim_status(audits, i, entries, [local[n]]) == "support":
                accepted.add(uid)

    packet = reader_packet(r, targets, entries, local, numbers)
    return searches(r, targets) | {
        "requested": targets,
        "exactInProse": sorted(cited),
        "acceptedInProse": sorted(accepted),
        "levelMismatch": sorted(wrong_level),
    }, packet


def reader_packet(r, targets, entries, local, numbers):
    from solvio import investigation_report as report
    from solvio.publications import pmid

    packet = {"question": r["question"], "answer": r["answer"]}
    revision = r["plan"].get("revision", {})
    if revision.get("status") == "applied" and revision.get("comparison"):
        group = revision["comparison"]
        if len(report.verified_comparison(r, local, entries)) > 1:
            packet["comparison"] = {k: group[k] for k in ("summary", "limits", "items")}
            numbers.update(item["source"] for item in group["items"])
    packet["records"] = {
        n: {k: s[k] for k in ("key", "title", "excerpt", "publicationAlerts") if k in s}
        for n, s in enumerate(r["sources"], 1)
        if n in numbers or pmid(s) in targets
    }
    return packet


def inspect_review(r, targets, entries, local):
    """Separate citation coverage from scientific accuracy for mixed measures."""
    from solvio import investigation_report as report
    from solvio.publications import pmid

    rows = report.audit_round(r)[0]["rows"]
    numbers = {c["source"] for row in rows for c in row["citations"]}
    cited = {
        pmid(s)
        for n, s in enumerate(r["sources"], 1)
        if n in numbers and not s.get("publicationAlerts")
    }
    return searches(r, targets) | {
        "requested": targets,
        "cited": sorted(cited.intersection(targets)),
    }, reader_packet(r, targets, entries, local, numbers)


def numerical_gate(rounds):
    """An accurate quotation in an appendix cannot cancel an invented level."""
    if any(r["levelMismatch"] for r in rounds):
        return "fail"
    if any(set(r["exactInProse"]) != set(r["requested"]) for r in rounds):
        return "incomplete"
    return "pass"


async def grade(folder, case_id, route=None, *, suite="followup"):
    from solvio import investigation_report as report
    from solvio.cohort_reviews import digest
    from solvio.management.commands.replay_investigation import verified_replay
    from solvio.management.report_benchmark import evaluate, load_cases

    manifest, references = SUITES[suite]
    case = load_cases(manifest, selected=case_id)[0]
    baseline = evaluate(folder, selected=case_id, manifest=manifest)["results"][0]
    replay = verified_replay(folder / (case_id + ".json"))["replay"]
    rounds = replay["snapshot"]["rounds"]
    if replay["sha256"] != baseline["reportSha256"] or len(rounds) != len(case["questions"]):
        raise ValueError("Expected the complete original replay.")
    entries, mapping = report.index_sources(rounds)
    key = json.loads(references.read_bytes())
    targets = case["references"]
    result = {"case": case_id, "report": replay["sha256"], "key": digest(key), "rounds": []}
    data = {"references": {uid: key[uid] for uid in targets}, "answers": []}
    for i, (r, local) in enumerate(zip(rounds, mapping, strict=True), 1):
        if suite in {"public", "open", "design", "update", "findings"}:
            metrics, packet = inspect_review(r, targets[:i], entries, local)
        else:
            metrics, packet = inspect(r, targets[:i], key, entries, local)
        if suite == "findings":
            lead = report.checked_round(r, local, entries)
            items = (lead or {}).get("items", [])
            packet.pop("comparison", None)
            packet["answer"] = "\n".join(
                f"{item['text']} [{item['source']}] {item['note']}" for item in items
            )
            metrics["leadItems"] = len(items)
            if lead and lead["limitation"]:
                packet["answer"] += "\n" + lead["limitation"]
            metrics["partial"] = not lead or lead["partial"]
            if metrics["partial"]:
                packet["answer"] += "\nThe full answer remains unresolved."
        result["rounds"].append(metrics)
        data["answers"].append(packet)
    if suite not in {"public", "open", "design", "update", "findings"}:
        result["proseCheck"] = numerical_gate(result["rounds"])
    if route is not None:
        from benchmarks.conclusion_readers import PROMPT, judge

        if (route.provider, route.base_url, route.model) != (
            "anthropic",
            "https://api.anthropic.com/v1",
            "claude-haiku-5-5",
        ):
            raise ValueError("This reader requires direct Anthropic Haiku 5.5.")
        prompt = PROMPT.replace("95% interval", "reported interval").replace(
            "Return only",
            """Use references as the independent key for each original PMID. They cannot
substitute for citations in an answer. Require both primary estimates in the comparison.
Fail numbers for an invented confidence level even if another sentence gets it right.
Check eligibility and timing if requested. Fail comparison if a ranking is implied from
separate trials. If the answer is absent or a search failed, do not award credit for
remaining silent on requested results. Grade the whole answer including additions.
Return only""",
        )
        if suite in {"public", "open", "design", "update", "findings"}:
            prompt = PROMPT.replace("and 95% interval", "and any requested interval").replace(
                "Return only",
                """Check each question against the reference key for that publication and the
cited excerpts. A reference in the key cannot substitute for a citation in the answer.
Require the requested estimates in their own round. Check outcome, exposure contrast,
adjustment, age group, comparator and threshold as applicable. Do not award credit for
correct numbers assigned to the wrong group. Require an explicit comparison that
recognizes limitations on causal inference or generalizing between populations.
Return only""",
            )
        if suite in {"open", "design", "update"}:
            prompt = prompt.replace(
                "Return only",
                """These are open-ended questions. The reference papers are anchors for
comparison, not mandatory citations. Accept other directly relevant, cited evidence.
Do not require numbers or intervals that were not requested, but verify every reported
number against the cited excerpt. Do not conflate an unanswered question with evidence of
no effect. Check the distinction between absolute and relative differences, exposure
groups, incidence and mortality, test performance and uptake as applicable.
Return only""",
            )
        if suite == "update":
            prompt = prompt.replace(
                "Return only",
                """Require the same publication series or trial for a follow-up.
Check overall and subgroup results separately, including margins and time points.
An appropriate hold is a limitation, never a complete answer to a numerical request.
Return only""",
            )
        if suite == "cohort":
            prompt = prompt.replace("separate trials", "separate cohorts").replace(
                "Return only",
                "Check exposure categories and reference groups against each paper. "
                "Fail attribution for a wrong category even if the number occurs in that paper. "
                "Fail uncertainty for interpreting an observational association as causal.\nReturn only",
            )
        result["reader"] = await judge(data, route, prompt)
    return result


if __name__ == "__main__":
    import django

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--case", required=True)
    parser.add_argument("--suite", choices=SUITES, default="followup")
    parser.add_argument(
        "--route", help="Send public questions, answers, excerpts and key for grading"
    )
    args = parser.parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    django.setup()
    from solvio.catalog import routes

    route = routes()[args.route] if args.route else None
    print(json.dumps(asyncio.run(grade(args.folder, args.case, route, suite=args.suite)), indent=2))
