"""Group a multi-step answer's saved citation checks without sending more evidence."""

import re
from uuid import UUID

from pydantic import BaseModel, Field, StrictInt

from . import (
    estimate_recovery,
    finding_checks,
    finding_evidence,
    genomic_evidence,
    pathway_review,
    published_points,
)
from .cohort_reviews import digest
from .interpretation import PROTOCOL_CHANGE
from .sources import PMC, PUBMED, TRIALS, WEB

LIMIT = 8
DISPLAY_LIMIT = 32
CLAIM_LENGTH = 600
CITATION = re.compile(r"\[([0-9]{1,8})\](?!\()")
# Flag likely uncited findings, leaving headings, questions and most commentary alone.
FINDING = re.compile(
    r"\b(?:\d+(?:[.,]\d+)?|reported|showed|found|demonstrated|confirmed|established|"
    r"proved|enrolled|included|randomi[sz]ed|improved|reduced|decreased|increased|"
    r"declined|rose|fell|differed|failed|changed|switched|prevented|caused|associated|"
    r"was|were|effective|ineffective|superior|equivalent|significant|"
    r"improves?|reduces?|increases?|causes?|prevents?|proves?|confirms?)\b",
    re.I,
)


def prose_lines(answer):
    """Match the chat renderer's exclusion of code and Markdown link destinations."""
    fence = ""
    for line in answer.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence:
            if marker and marker[1].startswith(fence) and line.strip() == marker[1]:
                fence = ""
        elif marker:
            fence = marker[1]
        else:
            yield re.sub(r"`+[^`]*`+", "", line)


def statements(answer, *, version=3):
    # Preserve the original sentence boundaries for saved citation positions and replays.
    boundary = r"(?<=[.?!])\s+(?=[A-Z*0-9])"
    if version in (2, 3):
        boundary = r"(?i:(?<!\bvs\.))" + boundary
    for line in prose_lines(answer):
        if version == 3:
            # Keep trailing references with the sentence they follow. A subsequent
            # sentence must supply its own sources, even within one bullet.
            line = re.sub(
                r'([.?!][”"’*]*(?:\s*\[\d{1,8}\](?!\())+)\s+(?=[A-Z*0-9])',
                r"\1\n",
                line,
            )
        for part in re.split(boundary + r"|\n", line):
            text = part.strip()
            if not text:
                continue
            refs = list(dict.fromkeys(map(int, CITATION.findall(text))))
            if refs:
                yield text, refs
            elif not text.startswith("#") and not text.endswith(("?", ":")):
                prose = re.sub(r"^[-+*]?\s*(?:\d+[.)](?:\s+|$))?", "", text.replace("**", ""))
                prose = re.sub(r"\[[0-9]+\]\([^)]*\)", "", prose)
                if prose and (FINDING.search(prose) or PROTOCOL_CHANGE.search(prose.lower())):
                    yield text, []


def reviewable(text):
    return len(text) <= CLAIM_LENGTH and bool(re.search(r"\w", CITATION.sub("", text)))


def pairs(answer, *, version=3):
    return [
        {"claim": text, "source": source}
        for text, refs in statements(answer, version=version)
        if refs and reviewable(text)
        for source in refs
    ]


def manual_reason(record):
    if not record:
        return "missing"
    if record.get("publicationAlerts"):
        return "alert"
    if record.get("kind") == WEB:
        return "web"
    if not record.get("excerpt"):
        return "empty"
    return None


def status(citations, omitted):
    if not citations:
        return "uncited"
    results = {c["result"] for c in citations}
    if "conflict" in results:
        return "mixed" if "support" in results else "conflict"
    if "support" in results:
        return "support" if len(results) == 1 and not omitted else "partial"
    return "unclear" if "unclear" in results else "unchecked"


def guidance(result, text, citations, sources):
    if result == "mixed":
        return "Compare the populations, measures and visit dates before treating these reports as contradictory."
    if result == "uncited":
        return "Find a source for this statement before relying on it."
    if result == "partial":
        return "At least one citation lacks clear support. Check which part of the statement each source addresses."
    if result == "unclear":
        if PROTOCOL_CHANGE.search(text.lower()) and any(
            1 <= c["source"] <= len(sources) and sources[c["source"] - 1]["kind"] == TRIALS
            for c in citations
        ):
            return "Check the registration history and dated protocol. A saved entry alone cannot establish an outcome change."
        return (
            "The review could not establish support or a direct conflict. Inspect the full source."
        )
    return ""


def review_focus(part):
    """A reading prompt for a disputed clause, never a new factual assertion."""
    if part["opposing"]:
        if part["supporting"]:
            return (
                "Passages point both ways. Compare populations, reference groups, outcomes "
                "and follow-up before treating the findings as inconsistent."
            )
        return (
            "Check the direction against the original result. Which group had the higher "
            "or lower value, for which outcome and at what time?"
        )
    if part["supporting"]:
        return ""
    text = part["text"].casefold()
    if re.search(r"\b(?:equivalen\w*|non[- ]?inferior\w*|identical|equally effective)\b", text):
        return (
            "Check the prespecified margin and interval. A nonsignificant difference "
            "alone cannot establish equivalence or noninferiority."
        )
    if re.search(
        r"\b(?:caus(?:e[ds]?|al(?:ity|ly)?|ation|ing)|led to|attributable to|drove|responsible for)\b",
        text,
    ):
        return (
            "Which design or analysis supports causation? Report an observed association "
            "separately from a proposed explanation."
        )
    if re.search(
        r"\b(?:ruled? out|no (?:meaningful|important|effect|difference)|exclude[ds]?)\b", text
    ):
        return (
            "Check what the interval still allows. Distinguish an undetected difference "
            "from evidence excluding a meaningful effect."
        )
    return "Direct support is missing. Check whether this specific outcome was measured."


def cohort_discussion(turn, brief, rows):
    """Keep the same checked statements for display, copy and follow-up prompts."""
    findings = []
    links = []
    numbers = {i: i for i in range(1, len(turn["sources"]) + 1)}
    for row in rows:
        if row["status"] != "support" or row["omitted"] or not row["citations"]:
            continue
        if not all(
            turn["sources"][c["source"] - 1]["kind"] in (PUBMED, PMC)
            and not turn["sources"][c["source"] - 1].get("publicationAlerts")
            and "review" in c
            and turn["review"][c["review"]].get("quote")
            for c in row["citations"]
        ):
            continue
        if "comparisons" in brief:
            links.extend(
                pathway_review.checked_links(row, [row], [turn["review"]], numbers, turn["sources"])
            )
        claim = re.sub(r"\s+([.,;!?])", r"\1", CITATION.sub("", row["claim"])).strip()
        findings.append(
            dict(
                claim=re.sub(r"^[-*+]\s+", "", claim), refs=[c["source"] for c in row["citations"]]
            )
        )
    limits = finding_checks.cohort_limits(brief, [f["claim"] for f in findings])
    searches = turn.get("searches", [])
    if any(s.get("failure") or s.get("error") for s in searches):
        limits += " Some searches failed. Check the search history for gaps."
    screens = [s["abstractScreen"] for s in searches if s.get("abstractScreen")]
    if repairs := [s["recovery"] for s in screens if s.get("recovery")]:
        recovered = sum(r["recovered"] for r in repairs)
        requested = sum(r["requested"] for r in repairs)
        limits += f" Solvio recovered {recovered} of {requested} retried assessments."
    if any(s.get("incomplete") for s in screens):
        done = sum(s["screened"] for s in screens)
        total = sum(s["attempted"] for s in screens)
        limits += f" Screening was incomplete. Solvio completed {done} of {total} assessments across searches. Eligible papers may have been missed."
    if (turn.get("plan", {}).get("discovery") or {}).get("pathwayFullText"):
        limits += " " + pathway_review.archive_note(searches)
    result = dict(findings=findings, limits=limits)
    if "comparisons" in brief:
        result["pathways"] = pathway_review.reconcile(
            brief,
            links,
            compare=True,
            quantitative=True,
            articles=pathway_review.linked_context(searches, turn["sources"], numbers),
            followup=pathway_review.followup_scope(searches, turn["sources"], numbers),
        )
        published_points.identify(result["pathways"], turn["sources"])
    return result


def attach(turn, *, compare=True, qualified=True, trial_recovery=True):
    """Use positional matches only. Never transfer a verdict to a different statement."""
    if turn["status"] != "complete" or not turn["plan"].get("multiStep"):
        return
    if (brief := turn["plan"].get("findingRef", {}).get("cohortReport")) and not turn["plan"].get(
        "reviewOf"
    ):
        turn["cohortDiscussion"] = cohort_discussion(turn, brief, [])
    if not turn["sources"]:
        return
    if scope := turn["plan"].get("comparisonScope"):
        from .study_updates import edition_status

        if editions := edition_status(scope, turn["sources"]):
            turn["editionStatus"] = editions
    if finding := turn["plan"].get("findingRef"):
        turn["exactVariantMentions"] = finding_evidence.mentions(finding, turn["sources"])
        turn["findingChecks"] = finding_checks.comparisons(finding, turn["sources"])
        if "genomic" in finding and (
            "validation" not in finding or turn["plan"].get("referenceReview", {}).get("usable")
        ):
            turn["genomicLinks"] = list(genomic_evidence.links(finding, turn["sources"]))
    rows, reviews = [], turn["review"]
    original_plan = turn["plan"]
    audit = original_plan.get("conclusionAudit") or {}
    parts = audit.get("claims")
    if parts:
        # Enrich only the display copy. The stored evidence stays replayable.
        turn["plan"] = {
            **turn["plan"],
            "conclusionAudit": {**audit, "claims": [dict(p, focus=review_focus(p)) for p in parts]},
        }
    disputed = {
        part["statement"] for part in parts or () if part["opposing"] or not part["supporting"]
    }
    if audit.get("passageAgreement"):
        from .research_questions import supported

        disputed.update(
            part["statement"]
            for part in parts or ()
            if not supported(part, reviews, turn["sources"], direct=audit.get("directResults"))
        )
    index = 0
    skipped = 0
    for text, refs in statements(turn["answer"], version=turn["plan"].get("claimVersion", 1)):
        eligible = bool(refs) and reviewable(text)
        # Keep every reviewed statement even after a long uncited preamble.
        if len(rows) >= DISPLAY_LIMIT and (not eligible or index >= len(reviews)):
            skipped += 1
            continue
        citations = []
        for number in refs[:LIMIT]:
            source = turn["sources"][number - 1] if 1 <= number <= len(turn["sources"]) else None
            reason = manual_reason(source)
            item = {"source": number}
            if eligible and index < len(reviews):
                review = reviews[index]
                if (text, number) != (review["claim"], review["source"]):
                    # Older parsers may have counted code or truncated a sentence.
                    # Keep the original flat review visible in that case.
                    return
                item["review"] = index
                item["result"] = reason or review["verdict"]
                if (
                    not reason
                    and source["kind"] in (PUBMED, PMC)
                    and turn["plan"].get("studyFindings")
                ):
                    from .study_findings import narrower_results

                    if results := narrower_results(review, source, turn["plan"]["studyFindings"]):
                        item["resultPassages"] = results
            else:
                item["result"] = reason or ("manual" if not eligible else "unchecked")
            citations.append(item)
            if eligible:
                index += 1
        omitted = len(refs) - len(citations)
        result = status(citations, omitted)
        advice = guidance(result, text, citations, turn["sources"])
        if result == "support" and (parts == [] or text in disputed):
            result = "partial"
            advice = "Check the whole-answer review. Evidence for this statement is unresolved."
        rows.append(
            {
                "claim": text[:CLAIM_LENGTH] + ("…" if len(text) > CLAIM_LENGTH else ""),
                "citations": citations,
                "omitted": omitted,
                "status": result,
                "guidance": advice,
            }
        )
        if result != "support" and reviewable(text):
            rows[-1]["selection"] = digest(rows[-1])
    if rows and index >= len(reviews):
        turn["claimAudit"] = {"rows": rows, "omitted": skipped}
        if finding and "cohortReport" in finding and not original_plan.get("reviewOf"):
            turn["cohortDiscussion"] = cohort_discussion(turn, finding["cohortReport"], rows)
        if compare and turn["plan"].get("conclusionVersion"):
            from .verified_findings import derive

            if summary := derive(original_plan, turn["answer"], turn["sources"], rows, [reviews]):
                turn["checkedConclusion"] = summary
        reading = turn["plan"].get("secondReading")
        if reading and (
            matches := estimate_recovery.recover(
                rows, reading, reviews, qualified=qualified, trial=turn if trial_recovery else None
            )
        ):
            turn["claimAudit"]["recoveredEstimates"] = matches
        if compare and turn["plan"].get("studyFindings"):
            from . import checked_ratios

            sources = turn["sources"]
            items = list(checked_ratios.checked(rows, reviews, sources, turn["plan"]))
            if len(items) > 1:
                groups = list(
                    checked_ratios.comparisons(items, dict(enumerate(sources, 1)), explain=True)
                )
                if groups:
                    turn["claimAudit"]["ratioComparisons"] = groups


class Selection(BaseModel):
    model_config = {"extra": "forbid"}
    turn: UUID
    statement: StrictInt = Field(ge=1, le=DISPLAY_LIMIT + LIMIT)
    selection: str = Field(pattern=r"^[a-f0-9]{64}$")
    latest: UUID
    model_version: str = Field(alias="modelVersion", pattern=r"^[a-f0-9]{64}$")


def resolve(thread, ref, policy):
    """Resolve a displayed flag in a locked chat. The client supplies no evidence."""
    latest = thread.turns.order_by("-created", "-pk").values_list("pk", flat=True).first()
    if latest != ref.latest or thread.turns.filter(status__in=("running", "awaiting")).exists():
        return None
    saved = (
        thread.turns.filter(
            pk=ref.turn, project_origin=thread.project_id, status="complete", mode="investigation"
        )
        .values("status", "plan", "answer", "review", "sources")
        .first()
    )
    if (
        not saved
        or saved["plan"].get("policy") != policy
        or saved["plan"].get("checkpoint") != "approved"
    ):
        return None
    attach(saved)
    rows = saved.get("claimAudit", {}).get("rows", [])
    if ref.statement > len(rows):
        return None
    row = rows[ref.statement - 1]
    if row.get("selection") != ref.selection:
        return None
    # Old citation numbers cannot resolve against the follow-up's new sources.
    text = re.sub(r"\s+([.,;!?])", r"\1", CITATION.sub("", row["claim"])).strip()
    return text, {
        "turn": str(ref.turn),
        "statement": ref.statement,
        "status": row["status"],
        "priorKeys": [source["key"] for source in saved["sources"] if source.get("key")],
    }


def repeated(turn):
    prior = set(turn.plan["claimRef"]["priorKeys"])
    return [i for i, record in enumerate(turn.sources, 1) if record.get("key") in prior]
