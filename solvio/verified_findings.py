"""Build the lead of an investigation from individually checked results only."""

import re
from collections import defaultdict
from decimal import Decimal

from . import (
    claim_audit,
    claim_parts,
    conclusion_check,
    estimate_recovery,
    research_questions,
    statistical_interpretation,
    statistical_support,
    study_map,
)
from .sources import PMC, PUBMED

VERSION = 3

# A journal can define RR as a relative rate and omit the confidence level
# on subsequent intervals. Preserve its label and punctuation in the result.
RR_BOUNDS = re.compile(
    r"\b(?:relative rate \[rr\]|rr)\s+(\d+\.\d+)\s*\["
    r"(?:(\d{1,2})% ci )?(\d+\.\d+)\s*[-–—]\s*(\d+\.\d+)\]"
)


def reported_intervals(rows, reviews, reading, recovered):
    """Return the source's bracketed result only. Never fill an omitted level."""
    blind = {(p["source"], p["text"]) for p in reading["passages"] if p["result"]}
    seen = {item["statement"] for item in recovered}
    for i, row in enumerate(rows, 1):
        if (
            i in seen
            or (i == 1 and reading.get("holdLead"))
            or row["status"] != "unclear"
            or row["omitted"]
            or len(row["citations"]) != 1
        ):
            continue
        citation = row["citations"][0]
        passages = citation.get("resultPassages", [])
        if len(passages) != 1 or (citation["source"], passages[0]) not in blind:
            continue
        check = reviews[citation["review"]]
        if check.get("interpretationChecks") or check.get("siteContext"):
            continue
        expected = estimate_recovery.interval(row["claim"], trial=True)
        if (
            not expected
            or expected[0][0] != "risk ratio"
            or not re.search(r"\bRR\s+\d", row["claim"])
        ):
            continue
        text = passages[0]
        matches = RR_BOUNDS.findall(statistical_support.normalize(text))
        if len(matches) != 1:
            continue
        point, level, low, high = matches[0]
        if (Decimal(point), Decimal(low), Decimal(high)) != (expected[0][1], *expected[1][1:]):
            continue
        if level and Decimal(level) != expected[1][0]:
            continue
        if not estimate_recovery.same_arm(row["claim"], text, None, {}):
            continue
        yield dict(statement=i, source=citation["source"], text=text, missingLevel=not level)


def interval_note(statement, passages):
    """Interpret only a single ratio with exactly the same bounds in the cited result."""
    estimate = estimate_recovery.interval(statement, trial=True)
    if not estimate or estimate[0][0] not in {"risk ratio", "hazard ratio", "odds ratio"}:
        return ""
    if not any(estimate_recovery.interval(text, trial=True) == estimate for text in passages):
        return ""
    _, low, high = estimate[1]
    if low <= 1 <= high:
        return (
            "The interval includes 1. It allows no difference and does not establish equivalence."
        )
    side = "below" if high < 1 else "above"
    return f"The reported ratio interval lies entirely {side} 1."


def recovered_items(rows, assessments, plan, sources, excluded):
    """Rescue the matching result sentence without certifying the original claim."""
    if len(assessments) != 1:
        return
    recovered = estimate_recovery.recover(
        rows,
        plan["secondReading"],
        assessments[0],
        qualified=True,
        trial={"sources": sources, "plan": plan},
    )
    if plan["conclusionVersion"] >= 3:
        recovered.extend(reported_intervals(rows, assessments[0], plan["secondReading"], recovered))
    for match in recovered:
        n, text = match["source"], match["text"]
        row = rows[match["statement"] - 1]
        if (
            n in excluded
            or len(row["citations"]) != 1
            or study_map.background_only(sources[n - 1], text)
        ):
            continue
        parts = [p for p in plan["conclusionAudit"]["claims"] if p["statement"] == row["claim"]]
        if any(p["opposing"] for p in parts) or not any(
            q["source"] == n and q["text"] == text for p in parts for q in p["supporting"]
        ):
            continue
        note = (
            "The study sentence gives the bounds without a confidence level."
            if match.get("missingLevel")
            else interval_note(text, [text])
        )
        yield dict(
            match,
            text=f"From the study · “{text}”",
            claims=[],
            note=("Only this estimate was recovered. " + note).strip(),
        )


def comparison_limit(items):
    """Different reported measures rule out a simple head-to-head comparison."""
    measures = {}
    for item in items:
        names = set(
            re.findall(
                r"\b(?:hazard ratio|odds ratio|risk ratio|relative rate)\b", item["text"].lower()
            )
        )
        if len(names) == 1 and re.search(r"\d", item["text"]):
            measures.setdefault(names.pop(), set()).add(item["source"])
    if len(measures) == 2 and len(set.union(*measures.values())) >= 2:
        left, right = measures
        return (
            f"The studies report different measures ({left} and {right}). "
            "Do not compare the estimates directly. Check the populations and follow-up periods before drawing a conclusion."
        )
    return ""


def derive(plan, answer, sources, rows, assessments, *, blocked=()):
    """Recompute from the review trail. Never trust a stored summary or add a model call."""
    audit = plan.get("conclusionAudit") or {}
    if plan.get("conclusionVersion") not in range(1, VERSION + 1) or not assessments:
        return None
    claims = audit.get("claims")
    reading = plan.get("secondReading") or {}
    if (
        not claims
        or audit.get("status") != "checked"
        or reading.get("status") not in {"agree", "inspect", "unresolved"}
    ):
        return None
    papers = conclusion_check.packet("", sources, comparisons=True)["papers"]
    claim_parts.verify(claims, answer, plan["claimVersion"], papers)
    excluded = set(blocked) | study_map.unrelated(plan) | set(plan.get("contrastHolds", []))
    selected = defaultdict(set)
    for paper in (plan.get("studyFindings") or {}).get("papers", []):
        selected[paper["source"]].update(paper["results"])
    for part in reading.get("passages", []):
        if part.get("result"):
            selected[part["source"]].add(part["text"])
    for checks in assessments:
        excluded.update(c["source"] for c in checks if c["verdict"] == "conflict")
    items = []
    for index, row in enumerate(rows, 1):
        if (
            (index == 1 and reading.get("holdLead"))
            or row["status"] != "support"
            or len(row["citations"]) != 1
        ):
            continue
        n = row["citations"][0]["source"]
        if n in excluded or n not in papers or sources[n - 1]["kind"] not in (PUBMED, PMC):
            continue
        statement = row["claim"]
        parts = [(i, part) for i, part in enumerate(claims, 1) if part["statement"] == statement]
        if not parts:
            continue
        common = selected[n].copy()
        for checks in assessments:
            matched = [c for c in checks if c["claim"] == statement and c["source"] == n]
            if len(matched) != 1 or any(
                matched[0].get(k)
                for k in ("candidateQuote", "siteContext", "quantityChecks", "interpretationChecks")
            ):
                common.clear()
                break
            check = matched[0]
            common.intersection_update(check.get("passages") or [check["quote"]])
        # Every clause must have a directly observed result in the same publication.
        passages = []
        for _, part in parts:
            hits = [
                p["text"]
                for p in part["supporting"]
                if p["source"] == n
                and p["text"] in common
                and not study_map.background_only(sources[n - 1], p["text"])
            ]
            if not hits or not all(
                research_questions.supported(part, checks, sources, direct=True)
                for checks in assessments
            ):
                break
            passages.extend(hits)
        else:
            text = (
                claim_audit.CITATION.sub("", statement).strip().removeprefix("- ").replace("**", "")
            )
            text = re.sub(r"\s+([.,!?])", r"\1", text).strip()
            items.append(
                dict(
                    source=n,
                    statement=index,
                    text=text,
                    claims=[i for i, _ in parts],
                    note=interval_note(text, passages),
                )
            )
    if plan["conclusionVersion"] >= 2:
        items.extend(recovered_items(rows, assessments, plan, sources, excluded))
        items.sort(key=lambda item: item["statement"])
    if not items:
        return None
    covered = {i for item in items for i in item["claims"]}
    gaps = [
        r["text"]
        for r in audit.get("requests", [])
        if r["status"] != "answered" or not r["claims"] or not set(r["claims"]) <= covered
    ]
    partial = bool(
        gaps
        or audit.get("issues")
        or len(items) != len(rows)
        or any(not i["claims"] for i in items)
    )
    summary = dict(
        items=items,
        gaps=gaps,
        partial=partial,
        limitation=comparison_limit(items) if plan["conclusionVersion"] >= 2 else "",
    )
    deduction = audit.get("statisticalInterpretation")
    if (
        deduction
        and not gaps
        and not audit.get("issues")
        and not audit.get("missed")
        and audit.get("reasoningCheck") == "pass"
        and (plan.get("revision") or {}).get("status") == "applied"
        and reading.get("status") in {"agree", "inspect"}
        and not excluded
        and not plan.get("corrections")
        and not any(s.get("publicationAlerts") for s in sources)
    ):
        if not statistical_interpretation.matches(deduction, assessments[0], papers, reading):
            raise ValueError("Changed statistical interpretation")
        direct = {i["statement"] for i in items if i["claims"]}
        if set(deduction["basis"]) <= direct:
            summary["interpretation"] = dict(source=deduction["source"], text=deduction["text"])
            if deduction.get("context"):
                summary["interpretation"]["context"] = deduction["context"]
    return summary
