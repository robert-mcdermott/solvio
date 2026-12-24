"""Assemble one private Auto branch, retaining each round's local evidence and reviews."""

import hashlib
import re
from collections import defaultdict
from itertools import combinations, islice
from uuid import UUID

from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET

from . import (
    abstract_batches,
    checked_ratios,
    claim_audit,
    completeness,
    conclusion_audit,
    conclusion_check,
    conclusion_revision,
    corrections,
    discovery,
    estimate_evidence,
    finding_checks,
    genomic_evidence,
    orchestrator,
    pathway_review,
    pathway_tables,
    ratio_comparison,
    ratio_signals,
    replication_evidence,
    report_analysis,
    research_questions,
    stored_evidence,
    study_comparison,
    study_findings,
    study_map,
    study_updates,
    verified_findings,
)
from .access import error, workspace_transaction
from .evidence import lookups
from .pipeline_contract import fingerprint
from .publications import conflicting_ids, doi, pmid
from .review import normalize
from .runs import visible_runs
from .sources import GEO, PMC, PUBMED, REPORTER, TRIALS
from .study_passages import split_passages
from .synthesis import project_fields

SCHEMA = "solvio.investigation.v1"
PAPERS = (PUBMED, PMC)
KINDS = (*PAPERS, TRIALS, REPORTER, GEO)
MODEL = ("provider", "model", "reasoning", "route")
SOURCE = (*discovery.COMPARISON_FIELDS, "pmcid", "pathwayRows", "estimateRows")
SEARCH = (
    "focus",
    "kind",
    "service",
    "query",
    "time",
    "count",
    "kept",
    "pathwayFollowup",
    "archiveLinks",
    "estimateReview",
    "tableRowLimit",
    "abstractsRanked",
    "abstractScreen",
    "duplicates",
    "citations",
    "error",
    "failure",
    "excludedPmids",
    "excludedPublications",
    "requests",
    "retries",
    "toolId",
    "toolVersion",
    "destination",
)
STOP = {
    "budget": "Search limit reached",
    "exhausted": "All options searched",
    "noLead": "No new eligible lead",
    "noGain": "No new records",
    "finish": "Planner chose to finish",
    "clarify": "Clarification requested",
    "unavailable": "No usable follow-up proposal",
}


def lineage(runs, last):
    """Use explicit parents only. A chat can contain several unrelated branches."""
    chain = []
    seen = set()
    turn = last
    while True:
        plan = turn.plan
        if (
            turn.pk in seen
            or not plan.get("multiStep")
            or plan.get("checkpoint") != "approved"
            or plan.get("reviewId") != orchestrator.approval_id(turn)
            or plan.get("policy") != last.plan.get("policy")
            or not plan.get("finished")
            or plan["finished"] != [focus for focus, _, _ in lookups(plan)]
        ):
            raise ValueError
        seen.add(turn.pk)
        chain.append(turn)
        if "continuation" not in plan:
            return chain[::-1]
        parent = plan["continuation"]
        turn = runs.filter(pk=UUID(parent["turn"])).first()
        # Reports created before failure tracking stored all attempts alike.
        if not turn or (
            parent != discovery.continuation(turn)
            and parent != discovery.continuation(turn, track_failures=False)
        ):
            raise ValueError


def assessment(run):
    return {
        "id": str(run.pk),
        "created": run.created.isoformat(),
        "reviewer": project_fields(run.reviewer or {}, MODEL),
        "checks": run.review,
        "notice": run.notice,
    }


def review_leads(chain):
    # A later source or publication notice supersedes earlier suggestions.
    excluded = {pmid(s) for turn in chain for s in turn.sources}
    leads = {}
    for turn in chain:
        for search in turn.searches:
            for row in search.get("topicScreen", []):
                uid = row["pmid"]
                if row["flagged"]:
                    excluded.add(uid)
                elif row.get("screen", {}).get("fit") == "direct":
                    leads.setdefault(uid, row["title"])
    return [{"pmid": uid, "title": title} for uid, title in leads.items() if uid not in excluded]


def snapshot(chain, repeats):
    rounds = []
    for turn in chain:
        plan = turn.plan
        titles = plan.get("comparisonScope", {}).get("withheldTitles", [])
        editions = plan.get("comparisonScope", {}).get("priorEditions", [])
        reviews = [assessment(turn)]
        for retry in repeats[str(turn.pk)]:
            if retry.sources != turn.sources or retry.searches != turn.searches:
                raise ValueError
            reviews.append(assessment(retry))
        rounds.append(
            {
                "id": str(turn.pk),
                "parent": plan.get("continuation", {}).get("turn"),
                **(
                    {
                        "analysisOrigin": project_fields(plan["findingRef"], ("turn", "index"))
                        | (
                            {"stored": plan["findingRef"]["stored"]["fingerprint"]}
                            if plan["findingRef"].get("stored")
                            else {}
                        )
                        | (
                            {
                                (
                                    "estimateRef"
                                    if plan["findingRef"].get("quantitative")
                                    else "replicationRef"
                                ): plan["findingRef"],
                                "withheldPmids": replication_evidence.withheld(turn.searches),
                            }
                            if plan["findingRef"].get("replication")
                            or plan["findingRef"].get("quantitative")
                            else {}
                        )
                        | ({"clinical": True} if plan["findingRef"].get("clinical") else {})
                        | ({"statistic": True} if plan["findingRef"]["kind"] == "statistic" else {})
                        | (
                            {"cohortReport": plan["findingRef"]["cohortReport"]}
                            if "cohortReport" in plan["findingRef"]
                            else {"pathway": True}
                            if plan["findingRef"]["kind"] == "pathway"
                            else {}
                        )
                        | (
                            {
                                "pathwayIndices": [
                                    r["index"] for r in plan["findingRef"]["pathwaySet"]
                                ]
                            }
                            if "pathwaySet" in plan["findingRef"]
                            else {}
                        )
                    }
                    if "findingRef" in plan
                    else {}
                ),
                **(
                    {
                        "genomicEvidence": project_fields(
                            plan["findingRef"], ("kind", "observation", "genomic", "validation")
                        )
                        | project_fields(plan, ("referenceReview",))
                    }
                    if "genomic" in plan.get("findingRef", {})
                    else {}
                ),
                **({"withheldTitles": titles} if titles else {}),
                **({"priorEditions": editions} if editions else {}),
                "question": turn.question,
                "answer": turn.answer,
                "model": project_fields(vars(turn), MODEL),
                "plan": project_fields(
                    plan,
                    (
                        "discovery",
                        "namedStudy",
                        "editionHistory",
                        "studyFindings",
                        "gapCheck",
                        "coverage",
                        "corrections",
                        "contrastHolds",
                        "secondReading",
                        "conclusionAudit",
                        "revision",
                        "claimVersion",
                        "conclusionVersion",
                        "savedComparators",
                        "refreshedComparators",
                        "retried",
                        "steps",
                        "sources",
                        "searchOrder",
                        "stopReason",
                        "decision",
                        "nextDecision",
                    ),
                ),
                "searches": [project_fields(s, SEARCH) for s in turn.searches],
                **abstract_batches.extracts(turn.searches, turn.sources),
                "sources": [project_fields(s, SOURCE) for s in turn.sources],
                "assessments": reviews,
            }
        )
    return {
        "schema": SCHEMA,
        "rounds": rounds,
        "comparisonVersion": 3,
        "estimateRecoveryVersion": 2,
        **(
            {"methodsContextVersion": 1}
            if any(r.get("analysisOrigin", {}).get("estimateRef") for r in rounds)
            else {}
        ),
        "checkedRatioVersion": 2,
        **(
            {"measurementVersion": 2}
            if any(r.get("analysisOrigin", {}).get("stored") for r in rounds)
            else {}
        ),
        "studyMapVersion": 2,
        **(
            {"pathwayReviewVersion": 3}
            if rounds[0].get("analysisOrigin", {}).get("cohortReport")
            else {}
        ),
        "reviewLeads": review_leads(chain),
    }


def index_sources(rounds):
    """Merge literal identities without treating a trial mention as a study identity."""
    sources = [s for r in rounds for s in r["sources"]]
    papers = [s for s in sources if s["kind"] in PAPERS]
    bad_doi, bad_pmid = conflicting_ids(papers)
    excluded = {uid for r in rounds for s in r["searches"] for uid in s.get("excludedPmids", [])}
    # A later record may bridge an earlier DOI-only and PMID-only pair.
    pmids = {doi(s): pmid(s) for s in papers if doi(s) and pmid(s)}
    numbers, entries, mapping = {}, [], []
    for i, r in enumerate(rounds, 1):
        local = {}
        for n, s in enumerate(r["sources"], 1):
            kind, key = s["kind"], s["key"]
            if kind not in KINDS or not key:
                raise ValueError
            identity = (kind, key)
            flags = {a["kind"] for a in s.get("publicationAlerts", [])}
            if kind in PAPERS:
                identifier, uid = doi(s), pmid(s)
                if identifier in bad_doi or uid in bad_pmid:
                    flags.add("identifier conflict")
                else:
                    uid = uid or pmids.get(identifier)
                    if uid:
                        identity = ("pmid", uid)
                    elif identifier:
                        identity = ("doi", identifier)
                if uid in excluded:
                    flags.add("excluded in a linked search")
            if identity not in numbers:
                numbers[identity] = len(entries) + 1
                entries.append({"occurrences": [], "flags": set()})
            ref = local[n] = numbers[identity]
            entry = entries[ref - 1]
            entry["occurrences"].append((i, n, s))
            entry["flags"].update(flags)
        mapping.append(local)
    return entries, mapping


def audit_round(r, *, qualified=False, trial_recovery=False):
    """Rebind all assessments to the original statements and local source numbers."""
    audits = []
    for assessment in r["assessments"]:
        checks = assessment["checks"]
        saved = dict(
            status="complete",
            plan={
                "multiStep": True,
                "claimVersion": r["plan"].get("claimVersion", 1),
                "studyFindings": r["plan"].get("studyFindings"),
                "secondReading": r["plan"].get("secondReading"),
                "conclusionAudit": r["plan"].get("conclusionAudit"),
            },
            answer=r["answer"],
            sources=r["sources"],
            review=checks,
        )
        claim_audit.attach(saved, compare=False, qualified=qualified, trial_recovery=trial_recovery)
        if checks and "claimAudit" not in saved:
            raise ValueError
        for check in checks:
            n = check["source"]
            if type(n) is not int or not 1 <= n <= len(r["sources"]):
                if check["verdict"] != "unclear" or any(
                    check.get(key)
                    for key in (
                        "quote",
                        "candidateQuote",
                        "passages",
                        "relatedPassages",
                        "siteContext",
                    )
                ):
                    raise ValueError
                continue
            source = r["sources"][n - 1]
            quote = check.get("quote") or check.get("candidateQuote")
            parts = check.get("passages") or ([quote] if quote else [])
            if check["verdict"] in ("support", "conflict") and (
                not check.get("quote") or claim_audit.manual_reason(source)
            ):
                raise ValueError
            if parts and (
                " […] ".join(parts) != quote or len(parts) > 3 or len(set(parts)) != len(parts)
            ):
                raise ValueError
            excerpt = normalize(source.get("excerpt", ""))
            for text in [*parts, *check.get("relatedPassages", []), check.get("siteContext", "")]:
                if normalize(text) not in excerpt:
                    raise ValueError
        audit = saved.get("claimAudit", {"rows": [], "omitted": 0})
        if r["plan"].get("secondReading", {}).get("holdLead") and audit["rows"]:
            lead = next(
                (line.strip() for line in claim_audit.prose_lines(r["answer"]) if line.strip()), ""
            )
            if (
                lead.startswith(audit["rows"][0]["claim"])
                and audit["rows"][0]["status"] == "support"
            ):
                audit["rows"][0]["status"] = "conclusion needs review"
        audits.append(audit)
    return audits


def comparisons(entries, *, ratios=False, explain=False, endpoints=False):
    # Look across all retained paper excerpts, even ones the model didn't cite.
    observations = defaultdict(list)
    for ref, entry in enumerate(entries, 1):
        if entry["flags"]:
            continue
        seen = set()
        for i, _, s in entry["occurrences"]:
            if s["kind"] not in PAPERS:
                continue
            for text in split_passages(s.get("excerpt", "")):
                row = {"quotes": {"1": text}, "fields": {"outcomes": 1}}
                change = study_comparison.change(row)
                if change and text not in seen:
                    seen.add(text)
                    observations[change.outcome].append((ref, i, s, row, change.direction))
    signals = []
    for outcome, items in observations.items():
        for (a, i, s, left, x), (b, j, t, right, y) in combinations(items, 2):
            if a == b or x == y:
                continue
            result = study_comparison.compare(
                dict(left, source=1), dict(right, source=2), [s, t], version=3
            )
            signals.append(
                (
                    i == j,
                    outcome,
                    a,
                    b,
                    i,
                    j,
                    result["reason"],
                    left["quotes"]["1"],
                    right["quotes"]["1"],
                )
            )
            if len(signals) > 20:
                signals = sorted(signals)[:11]
    if ratios:
        papers = (
            (ref, i, s)
            for ref, entry in enumerate(entries, 1)
            if entry["flags"] <= {"correction"}
            for i, _, s in entry["occurrences"][:1]
            if s["kind"] in PAPERS
        )
        for pair in ratio_signals.pairs(papers, explain=explain, endpoints=endpoints):
            # Corrections can prompt manual checks, never promote a claim.
            if any(entries[ref - 1]["flags"] for ref in pair[2:4]):
                pair = (
                    *pair[:6],
                    "Correction notice · Check the corrected record before interpreting either estimate. "
                    + pair[6],
                    *pair[7:],
                )
            signals.append(pair)
            if len(signals) > 20:
                signals = sorted(signals)[:11]
    return sorted(signals)


def md(value):
    """Keep saved model and provider text inert, including embedded Markdown."""
    return re.sub(r"([\\`*_{}\[\]<>()#!|~&])", r"\\\1", normalize(str(value)))


def link(ref):
    return f"[E{ref}](#e{ref})"


def clean_claim(text):
    text = re.sub(r"^[-*+]\s+", "", text.replace("**", ""))
    return re.sub(r"\s+([.,;!?])", r"\1", claim_audit.CITATION.sub("", text)).strip()


def claim_status(audits, index, entries, refs):
    """Use the same support threshold in the report and offline evaluation."""
    if any(n and entries[n - 1]["flags"] for n in refs):
        return "record flagged"
    statuses = {audit["rows"][index]["status"] for audit in audits}
    return next(iter(statuses)) if len(statuses) == 1 else "reviewers disagree"


def narrower_evidence(audits, index, local, entries):
    """Do not surface a passage over a conflicting, missing or changed assessment."""
    row = audits[0]["rows"][index]
    if row["status"] not in ("partial", "unclear") or row["omitted"]:
        return
    for pos, citation in enumerate(row["citations"]):
        ref = local.get(citation["source"])
        if not ref or entries[ref - 1]["flags"]:
            continue
        for text in citation.get("resultPassages", []):
            if all(
                text in other["rows"][index]["citations"][pos].get("resultPassages", [])
                for other in audits[1:]
            ):
                yield ref, text


def recovered_estimates(audits, local, entries):
    """Require every saved reviewer to select the same source sentence."""
    for result in audits[0].get("recoveredEstimates", []):
        ref = local.get(result["source"])
        if not ref or entries[ref - 1]["flags"]:
            continue
        if all(result in other.get("recoveredEstimates", []) for other in audits[1:]):
            yield result


def agreed_ratios(r, audits, local, entries):
    by_check = [
        list(checked_ratios.checked(audit["rows"], assessment["checks"], r["sources"], r["plan"]))
        for audit, assessment in zip(audits, r["assessments"], strict=True)
    ]
    for item in by_check[0]:
        ref = local[item["source"]]
        if not entries[ref - 1]["flags"] and all(item in check for check in by_check[1:]):
            yield dict(item, source=ref)


def findings(
    rounds,
    entries,
    mapping,
    *,
    recovered=None,
    estimates=None,
    ratios=None,
    trial_recovery=False,
    pathway_links=None,
    clinical_links=None,
):
    groups = defaultdict(dict)
    published = {}
    questions = {}
    for i, (r, local) in enumerate(zip(rounds, mapping, strict=True), 1):
        origin = r.get("analysisOrigin", {})
        linked = None
        if clinical_links is not None and origin.get("clinical"):
            linked = clinical_links[origin["turn"]] = {"index": origin["index"], "claims": []}
            if origin.get("stored"):
                linked["stored"] = origin["stored"]
                linked["round"] = r
                linked["mapping"] = local
        audits = audit_round(r, qualified=ratios is not None, trial_recovery=trial_recovery)
        if ratios is not None:
            ratios.extend(dict(item, round=i) for item in agreed_ratios(r, audits, local, entries))
        if estimates is not None:
            for result in recovered_estimates(audits, local, entries):
                ref = local[result["source"]]
                estimates.setdefault((ref, result["text"]), (i, result["statement"]))
        for k, row in enumerate(audits[0]["rows"]):
            text = clean_claim(row["claim"])
            refs = [local.get(c["source"]) for c in row["citations"]]
            labels = ", ".join(link(n) if n else "Missing record" for n in refs)
            evidence = []
            for j, audit in enumerate(audits):
                for c in audit["rows"][k]["citations"]:
                    if "review" not in c:
                        continue
                    check = r["assessments"][j]["checks"][c["review"]]
                    ref = local.get(c["source"])
                    source = link(ref) if ref else "Missing record"
                    label = f"Round {i} · Check {j + 1} · {source} · {md(c['result'])}"
                    if check.get("candidateQuote"):
                        label += " · Candidate only"
                    evidence.append(label)
                    parts = check.get("passages") or [
                        check.get("quote") or check.get("candidateQuote")
                    ]
                    evidence.extend("> " + md(part) for part in parts if part)
                    evidence.extend(
                        "> Text match only · " + md(p) for p in check.get("relatedPassages", [])
                    )
                    if check.get("siteContext"):
                        evidence.append("> Adjacent context · " + md(check["siteContext"]))
                    evidence.extend(
                        md(note)
                        for note in check.get("quantityChecks", [])
                        + check.get("interpretationChecks", [])
                    )
            status = claim_status(audits, k, entries, refs)
            if recovered is not None and status in ("partial", "unclear"):
                for ref, passage in narrower_evidence(audits, k, local, entries):
                    recovered.setdefault((ref, passage), (i, k + 1))
            group = "Needs review"
            if status == "support":
                group = (
                    "Published evidence"
                    if all(
                        r["sources"][c["source"] - 1]["kind"] in PAPERS for c in row["citations"]
                    )
                    else "Registry, grant and dataset descriptions"
                )
            title = f"**{md(text)}** {labels}".rstrip()
            if group == "Needs review":
                title += " · " + md(status)
            else:
                # A supported sentence can refer back to an intervention named
                # only in an earlier, unverified sentence. Restore source context.
                titles = [md(r["sources"][c["source"] - 1]["title"]) for c in row["citations"]]
                title = " · ".join(titles) + "\n\n" + title
            if group == "Published evidence":
                if linked is not None and refs and all(refs):
                    linked["claims"].append(title)
                if pathway_links is not None:
                    pathway_links.extend(
                        pathway_review.checked_links(
                            row,
                            [audit["rows"][k] for audit in audits],
                            [a["checks"] for a in r["assessments"]],
                            local,
                            r["sources"],
                        )
                    )
                published[title] = text + " · " + ", ".join(f"E{n}" for n in refs)
            detail = groups[group].setdefault(title, [])
            if not evidence:
                detail.append(f"Round {i} · Statement {k + 1} · No citation check available")
            detail.extend(evidence)
            if row["guidance"]:
                detail.append(md(row["guidance"]))
        if audits[0]["omitted"]:
            questions[
                f"{audits[0]['omitted']} additional statements require manual review in round {i}."
            ] = i
        for line in claim_audit.prose_lines(r["answer"]):
            if re.match(r"^\s*(?:\*\*)?search limitations?\b", line, re.I):
                questions[clean_claim(line)] = i
            elif line.rstrip().endswith("?"):
                questions[clean_claim(re.split(r"(?<=[.!?])\s+", line.strip())[-1])] = i
        for field in ("decision", "nextDecision"):
            decision = r["plan"].get(field, {})
            if decision.get("question"):
                questions[decision["question"]] = i
    return groups, questions, published


def verified_comparison(r, local, entries):
    plan = r["plan"]
    group = plan["revision"].get("comparison")
    matches = plan["conclusionAudit"].get("matches")
    if group is None and matches is None:
        return []
    expected = ratio_comparison.comparison(
        r["question"],
        r["sources"],
        plan.get("secondReading", {}),
        r["assessments"][0]["checks"],
        plan.get("studyFindings"),
        legacy=not isinstance(group, dict) or group.get("version", 1) == 1,
        explain=isinstance(group, dict) and group.get("version") == 3,
    )
    papers = conclusion_check.packet(r["question"], r["sources"], comparisons=True)["papers"]
    if not expected or expected != group or not ratio_comparison.verify(matches, papers, expected):
        raise ValueError("Invalid comparison evidence")
    lines = ["**Verified ratio comparison**", md(group["summary"]), md(group["limits"])]
    for item in group["items"]:
        n = item["source"]
        ref = local[n]
        if entries[ref - 1]["flags"] or any(
            c["source"] == n and c["verdict"] == "conflict"
            for a in r["assessments"]
            for c in a["checks"]
        ):
            return ["Comparison withheld following a publication alert or conflicting assessment."]
        lines.append(
            f"{link(ref)} · {item['measure']} {item['point']} ({item.get('level', '95')}% CI {item['low']} to {item['high']})"
        )
        if item.get("range"):
            lines.append("The reported interval covers ratios " + item["range"] + ".")
        lines.append("> " + md(item["text"]))
        if item.get("context"):
            lines.append("Study context · " + md(item["context"]))
    return lines


def checked_round(r, local, entries):
    plan = r["plan"]
    if (
        type(plan.get("conclusionVersion")) is not int
        or not 1 <= plan["conclusionVersion"] <= verified_findings.VERSION
    ):
        raise ValueError("Unsupported conclusion version")
    if plan.get("namedStudy") and plan.get("steps"):
        plan = {
            **plan,
            "studyMap": study_map.build(r["sources"], plan["steps"][0]["terms"], plan["namedStudy"])
            or {},
        }
    return verified_findings.derive(
        plan,
        r["answer"],
        r["sources"],
        audit_round(r)[0]["rows"],
        [a["checks"] for a in r["assessments"]],
        blocked={n for n, ref in local.items() if entries[ref - 1]["flags"]},
    )


def checked_conclusions(rounds, mapping, entries):
    lines = []
    for i, (r, local) in enumerate(zip(rounds, mapping, strict=True), 1):
        if "conclusionVersion" not in r["plan"]:
            continue
        summary = checked_round(r, local, entries)
        if not summary:
            lines.append(f"**Round {i}** · No conclusion passed the direct evidence checks.")
            continue
        heading = "Partial findings" if summary["partial"] else "Findings"
        if deduction := summary.get("interpretation"):
            lines.append(f"**Round {i} · Statistical interpretation**")
            lines.append(
                md(clean_claim(deduction["text"])) + " " + link(local[deduction["source"]])
            )
            if deduction.get("context"):
                lines.append("**Study context** " + link(local[deduction["source"]]))
                lines.extend(md(item) for item in deduction["context"])
        lines.append(f"**Round {i} · {heading}**")
        for item in summary["items"]:
            n = item["source"]
            lines.append(
                f"- {md(r['sources'][n - 1]['title'])} · {md(item['text'])} {link(local[n])} {item['note']}".rstrip()
            )
        if summary["limitation"]:
            lines.append(summary["limitation"])
        if summary["partial"]:
            lines.append("These findings alone leave the full answer unresolved.")
    return (["### Conclusions from checked findings"] + lines) if lines else []


def question_coverage(rounds, mapping, entries):
    """Rebind the original review, then account for later notices and assessments."""
    lines = []
    for i, (r, local) in enumerate(zip(rounds, mapping, strict=True), 1):
        plan = r["plan"]
        audit = plan.get("conclusionAudit", {})
        if "requests" not in audit:
            continue
        revision = plan.get("revision", {})
        comparison = revision.get("comparison") if revision.get("status") == "applied" else None
        if audit.get("status") != "checked":
            raise ValueError("Missing question review")
        checks = r["assessments"][0]["checks"]
        if "earlierPapers" in audit and audit["earlierPapers"] != sorted(
            study_map.comparators(plan)
        ):
            raise ValueError("Changed comparison papers")
        research_questions.verify(r["question"], audit, checks, r["sources"], comparison)
        lines.append(f"**Round {i}**")
        show_comparison = False
        for item in audit["requests"]:
            status = {"answered": "Addressed", "partial": "Partial", "open": "Open"}[item["status"]]
            refs = set()
            for number in item["claims"]:
                if number == 0:
                    refs.update(row["source"] for row in comparison["items"])
                else:
                    refs.update(audit["claims"][number - 1]["citations"])
            relevant = {(c["source"], c["claim"]) for c in checks if c["source"] in refs}
            if any(entries[local[n] - 1]["flags"] for n in refs) or any(
                not relevant.issubset(
                    {(c["source"], c["claim"]) for c in a["checks"] if c["verdict"] == "support"}
                )
                for a in r["assessments"][1:]
            ):
                status = "Needs review"
            elif 0 in item["claims"]:
                show_comparison = True
            links = " ".join(link(local[n]) for n in sorted(refs))
            lines.append(f"- **{status}** · {md(item['text'])} {links}".rstrip())
        if show_comparison:
            # The full evidence and independent passage matches are checked in history().
            lines.extend([md(comparison["summary"]), md(comparison["limits"])])
    if not lines:
        return []
    return [
        "### Questions checked",
        "Coverage reflects each round’s review. Check the linked sources for accuracy.",
        *lines,
    ]


def history(rounds, mapping, entries):
    lines = ["## Methods and search history"]
    prior = set()
    for i, (r, local) in enumerate(zip(rounds, mapping, strict=True), 1):
        plan = r["plan"]
        model = r["model"]
        new = set(local.values()) - prior
        prior.update(new)
        lines.extend(
            [
                f"### Round {i} · {md(r['question'])}",
                " · ".join(md(model.get(k, "")) for k in MODEL),
            ]
        )
        lines.append(f"New records · {len(new)}   /   Repeat appearances · {len(local) - len(new)}")
        for title in r.get("withheldTitles", []):
            if i == 1 or not any(
                source["title"] == title and source.get("publicationAlerts")
                for source in rounds[i - 2]["sources"]
            ):
                raise ValueError
            label = (
                "Title and update metadata" if r.get("priorEditions") else "Title only for context"
            )
            lines.append(f"Earlier publication alert · {label} · " + md(title))
        if "priorEditions" in r:
            if i == 1 or any(
                row not in [e for _, e in study_updates.editions(rounds[i - 2]["sources"])]
                or row["title"] not in r.get("withheldTitles", [])
                for row in r["priorEditions"]
            ):
                raise ValueError("Invalid earlier edition")
            for row in r["priorEditions"]:
                lines.append(
                    f"Previous round · PMID {row['earlier']} updated by PMID {row['current']} · Same review series."
                )
        if "editionHistory" in plan:
            if plan["editionHistory"] != study_updates.edition_history(r["question"], r["sources"]):
                raise ValueError("Invalid edition excerpts")
            for pair in plan["editionHistory"]:
                lines.append(
                    "**Review history** · Linked editions, not independent evidence. Check analysis populations and timing. The historical excerpt is excluded from synthesis."
                )
                for label, n, passage in zip(
                    ("Historical", "Update"), pair["sources"], pair["excerpts"], strict=True
                ):
                    lines.append(f"- {label} · {link(local[n])} · {md(passage)}")
        if saved := plan.get("savedComparators"):
            retrieved = {n for search in r["searches"] for n in search.get("citations", [])}
            if (
                i == 1
                or len(saved) > 2
                or len(set(saved)) != len(saved)
                or any(
                    type(n) is not int
                    or not 1 <= n <= len(r["sources"])
                    or n in retrieved
                    or r["sources"][n - 1]["kind"] != PUBMED
                    or r["sources"][n - 1].get("publicationAlerts")
                    or not any(
                        # Older saved comparators predate publication type metadata.
                        r["sources"][n - 1] == prior_source
                        or (
                            "type" not in r["sources"][n - 1]
                            and r["sources"][n - 1]
                            == {k: v for k, v in prior_source.items() if k != "type"}
                        )
                        for prior_source in rounds[i - 2]["sources"]
                    )
                    for n in saved
                )
            ):
                raise ValueError
            lines.append(
                "Earlier PubMed excerpts reused without a fresh lookup · "
                + ", ".join(link(local[n]) for n in saved)
            )
        if brief := r.get("analysisOrigin", {}).get("cohortReport"):
            lines.append(
                "Browser comparison · "
                + ", ".join(f"C{i} · {md(digest)}" for i, digest in enumerate(brief["inputs"], 1))
                + ". The server checks saved settings and retained overlaps. Reproduce the full comparison with the original files."
            )
        elif ref := r.get("analysisOrigin", {}).get("estimateRef"):
            lines.append(
                f"Saved analysis · {md(ref['turn'])} · SHA-256 · {md(ref['quantitative']['digest'])}"
            )
        elif ref := r.get("analysisOrigin", {}).get("replicationRef"):
            lines.append(
                f"Saved analysis · {md(ref['turn'])} · SHA-256 · {md(ref['replication']['digest'])}"
            )
        elif origin := r.get("analysisOrigin"):
            item = (
                "pathway"
                if origin.get("pathway")
                else "summary statistic"
                if origin.get("statistic")
                else "saved item"
            )
            lines.append(
                f"Researcher-selected result · {md(origin['turn'])} · {item} {int(origin['index']) + 1}. The selection informed interpretation only. Include the analysis separately to document its values."
            )
        settings = plan.get("discovery")
        if settings:
            lines.append(
                f"Follow evidence · {md(settings['priority'])} · Up to {settings['limit']} searches · "
                + (
                    "One additional targeted PubMed search allowed · "
                    if settings.get("pathwayFollowup") and not settings["review"]
                    else ""
                )
                + (
                    "One NCBI archive request for up to two linked articles allowed · "
                    if settings.get("pathwayFullText") or settings.get("estimateFullText")
                    else ""
                )
                + ("Review each query" if settings["review"] else "Automatic follow-ups")
                + " · "
                + md(", ".join(discovery.destinations(settings)))
            )
        else:
            lines.append("Fixed plan · " + str(len(plan["steps"])) + " approved options")
        for field in ("decision", "nextDecision"):
            decision = plan.get(field, {})
            if decision.get("action") == "search":
                basis = decision.get("basisKey")
                lines.append(
                    f"Option {decision['option']} · {md(decision['gap'])}"
                    + (f" · Term source {md(basis)}" if basis else "")
                    + (
                        " · No initial matches. Retried with the approved shorter phrase."
                        if decision.get("emptyRetry")
                        else ""
                    )
                    + (
                        " · Limited variation in provisional findings. Both initial terms retained for a design check."
                        if decision.get("designCheck")
                        else ""
                    )
                )
        for search in r["searches"]:
            screening = ""
            if batch := search.get("abstractScreen"):
                screening = (
                    f"Model screening · {batch['screened']} of {batch['attempted']} abstracts "
                    f"assessed in {batch['batches']} batches · {batch['incomplete']} incomplete "
                    f"· {batch['direct']} provisional direct matches · "
                    f"{batch['promoted']} selected beyond the first six"
                )
                if recovery := batch.get("recovery"):
                    screening += (
                        f" · Recovered {recovery['recovered']} of {recovery['requested']} "
                        "incomplete assessments in one additional pass"
                    )
                if batch.get("expansion"):
                    reason = {"limited": "limited variation", "sparse": "few direct matches"}[
                        batch["expansion"]
                    ]
                    screening += f" · Screening extended after 24 abstracts due to {reason}"
                if fallback := batch.get("labelledFallback"):
                    screening += (
                        f" · {fallback} additional labelled results found without model assessment"
                    )
            citations = " ".join(link(local[n]) for n in search.get("citations", []))
            summary = search.get("error") or search.get("failure")
            if not summary:
                count = search.get("count")
                summary = f"Matches · {count}" if count is not None else "Count unavailable"
            lines.append(
                " · ".join(
                    filter(
                        None,
                        [
                            "**" + md(search["kind"]) + "**",
                            md(search.get("service", "")),
                            md(search.get("time", "")),
                            md(search.get("focus", "")),
                            "Targeted follow-up · " + md(search["pathwayFollowup"]["reason"])
                            if search.get("pathwayFollowup")
                            else "",
                            md(search.get("query", "")),
                            md(summary),
                            f"{search['abstractsRanked']} abstracts ranked by topic words"
                            if "abstractsRanked" in search
                            else "",
                            screening,
                            citations,
                        ],
                    )
                )
            )
        reason = plan.get("stopReason", "")
        lines.append(md(STOP.get(reason, reason or "No stop reason saved")))
        if plan.get("retried") in ("answer", "review"):
            step = "Synthesis" if plan["retried"] == "answer" else "Citation review"
            lines.append(f"{step} was interrupted and retried once with the same evidence.")
        if gap := plan.get("gapCheck"):
            if gap["status"] == "search":
                lines.append(
                    f"Gap check · Search {gap['option']} · {md(discovery.GAPS[gap['gap']])}"
                )
            else:
                lines.append(
                    "Gap check · "
                    + (
                        "No additional lead selected"
                        if gap["status"] == "noLead"
                        else "Unavailable"
                    )
                )
        if coverage := plan.get("coverage"):
            lines.append(
                "**Answer coverage** · Model assessment of the draft. Check the cited passages."
            )
            if coverage["status"] != "checked":
                lines.append("Coverage check unavailable.")
            else:
                for extra in coverage["added"]:
                    n = extra["source"]
                    if type(n) is not int or n not in local:
                        raise ValueError("Invalid coverage source")
                    s = r["sources"][n - 1]
                    line = completeness.cited_detail(extra["field"], extra["text"], n)
                    if (
                        s["kind"] not in PAPERS
                        or s.get("publicationAlerts")
                        or not completeness.usable(extra["text"])
                        or extra["text"] not in split_passages(s["excerpt"], comparisons=True)
                        or line not in r["answer"].splitlines()
                    ):
                        raise ValueError("Invalid coverage passage")
                    lines.append(
                        f"Added from the source · {completeness.FIELDS[extra['field']]} · {link(local[n])} · {md(extra['text'])}"
                    )
                if coverage["missing"]:
                    lines.append(
                        "Still open · "
                        + ", ".join(completeness.FIELDS[k] for k in coverage["missing"])
                    )
                elif not coverage["added"]:
                    lines.append("No omissions flagged.")
        if "contrastHolds" in plan:
            held = research_questions.contrast_holds(r["question"], r["sources"])
            if (
                not held
                or plan["contrastHolds"] != held
                or any(type(n) is not int for n in plan["contrastHolds"])
            ):
                raise ValueError("Invalid comparison hold")
            lines.append(
                "**Comparison under review** · "
                + " ".join(link(local[n]) for n in held)
                + " · Both numbers occur in a review with a correction alert. "
                "Its estimates are excluded pending review of the notice."
            )
        if checks := plan.get("corrections"):
            expected = corrections.targets(r["sources"])
            if [project_fields(c, ("source", "pmid", "notice")) for c in checks] != expected:
                raise ValueError("Unexpected correction targets")
            lines.append(
                "**PubMed corrections** · Impact unresolved. Check the publisher notice before relying on affected findings."
            )
            for c in checks:
                uid = c["notice"]
                notice = (
                    f"[PMID {uid}](https://pubmed.ncbi.nlm.nih.gov/{uid}/)"
                    if uid
                    else "No linked PMID"
                )
                lines.append(
                    " · ".join(
                        filter(
                            None,
                            [
                                link(local[c["source"]]),
                                notice,
                                md(c["status"]),
                                md(c.get("title", "")),
                                *(
                                    [f"[Publisher notice](https://doi.org/{notice_doi})"]
                                    if (notice_doi := corrections.notice_doi(c))
                                    and not any(x in notice_doi for x in "()")
                                    else []
                                ),
                                *(
                                    [
                                        md(
                                            "PubMed Central · "
                                            + c["archive"]
                                            + (
                                                " · Text retrieved"
                                                if c.get("excerpt")
                                                else " · No verified text"
                                            )
                                        )
                                    ]
                                    if c.get("archive")
                                    else []
                                ),
                                md(c.get("excerpt", "")),
                            ],
                        )
                    )
                )
        if findings := plan.get("studyFindings"):
            if "reportLinks" in findings:
                if findings["reportLinks"] != study_updates.links(r["sources"]):
                    raise ValueError("Invalid study relationship")
                for pair in findings["reportLinks"]:
                    papers = [link(local[n]) for n in pair["sources"]]
                    if pair["kind"] == "correction":
                        lines.append(
                            f"Matching trial label · {papers[0]} and {papers[1]} · Earlier report held for correction review."
                        )
                    elif pair["kind"] == "update":
                        lines.append(
                            f"PubMed update · {papers[0]} → {papers[1]} · Earlier findings withheld."
                        )
                    else:
                        lines.append(
                            f"Shared registration {pair['registration']} · {', '.join(papers)} · Check for overlap."
                        )
            if recovery := findings.get("recovery"):
                lines.append(
                    ("Comparison retry" if recovery.get("comparison") else "Primary paper retry")
                    + f" · {len(recovery['recovered'])} of {len(recovery['attempted'])} papers yielded result passages."
                )
            lines.append(
                "**Study findings before synthesis** · Model selections from publication excerpts. Check relevance and interpretation against each source."
            )
            if findings.get("omitted"):
                lines.append("Only the original excerpts fit in the synthesis context.")
            for row in findings["papers"]:
                cite = link(local[row["source"]])
                if row.get("context"):
                    lines.append(f"Study context · {cite} · {md(row['context'])}")
                first = row.get("recoveredFrom", len(row["results"]))
                if "recoveredFrom" in row:
                    n = row["source"]
                    if (
                        not recovery
                        or not recovery.get("comparison")
                        or type(n) is not int
                        or n not in recovery["attempted"]
                        or n not in recovery["recovered"]
                        or type(first) is not int
                        or not 0 <= first < len(row["results"]) <= 3
                        or not 1 <= n <= len(r["sources"])
                    ):
                        raise ValueError("Invalid recovery reference")
                    paper = r["sources"][n - 1]
                    passages = split_passages(paper.get("excerpt", ""), comparisons=True)
                    if paper.get("publicationAlerts") or any(
                        text not in passages or not study_findings.result_candidate(text)
                        for text in row["results"][first:]
                    ):
                        raise ValueError("Invalid recovered passage")
                scopes = row.get("scopeLabels")
                if scopes is not None and scopes != [
                    study_updates.scope(t) for t in row["results"]
                ]:
                    raise ValueError("Invalid population label")
                for i, result in enumerate(row["results"]):
                    label = "Result from rereading" if i >= first else "Result"
                    if scopes and scopes[i]:
                        label += " · " + scopes[i]
                    lines.append(f"{label} · {cite} · {md(result)}")
                if not row["results"]:
                    lines.append(f"No result passage selected · {cite}")
                if row.get("limitation"):
                    lines.append(f"Limitation · {cite} · {md(row['limitation'])}")
                for cue in row.get("interpretationChecks", []):
                    lines.append(
                        f"Interpretation check · {cite} · {md(cue['prompt'])} “{md(cue['text'])}”"
                    )
            if candidates := findings.get("sectionCandidates"):
                if candidates != study_findings.section_candidates(
                    r["sources"], findings["skipped"]
                ):
                    raise ValueError
                for candidate in candidates:
                    n, text = candidate["source"], candidate["text"]
                    if r["sources"][n - 1].get("publicationAlerts"):
                        raise ValueError
                    lines.append(
                        f"Automatic Results section match for review · {link(local[n])} · {md(text)}"
                    )
            if findings["skipped"]:
                lines.append(
                    "Extraction unavailable · "
                    + " ".join(link(local[n]) for n in findings["skipped"])
                )
        if second := plan.get("secondReading"):
            lines.append("Separate reading of publication excerpts · " + md(second["summary"]))
            if second.get("concern"):
                lines.append(md(second["concern"]))
            if second.get("passages"):
                lines.append(
                    "The answer model did not see its draft in this pass. Agreement cannot establish correctness."
                )
                for passage in second["passages"]:
                    label = (
                        "Result and limitation"
                        if passage["result"] and passage["basis"]
                        else "Result"
                        if passage["result"]
                        else "Limitation"
                    )
                    if passage.get("outsideQuestion"):
                        label += " · Outside this question"
                    elif passage.get("uncovered"):
                        label += " · Check against citation evidence"
                    if passage.get("additional"):
                        label += " · Additional result from second reading"
                    lines.append(
                        f"{label} · {link(local[passage['source']])} · {md(passage['text'])}"
                    )
        revised = False
        if revision := plan.get("revision"):
            revised = revision["status"] == "applied"
            if revised:
                checks = r["assessments"][0]["checks"]
                audit = plan["conclusionAudit"]
                held = bool(plan.get("corrections"))
                recovered = revision["recovered"]
                if (
                    not checks
                    or any(c["verdict"] != "support" for c in checks)
                    or (held and conclusion_revision.HOLD not in r["answer"].splitlines())
                    or not conclusion_revision.accepted(
                        audit, {"issues": revision["priorIssues"]}, recovered, held
                    )
                    or len(recovered) != revision["targets"]
                    or not 0 <= revision["targets"] <= 3
                ):
                    raise ValueError("Invalid revision")
                lines.append(
                    (
                        "**Interpretation confirmed**"
                        if revision.get("preserved")
                        else "**Revised after evidence review**"
                    )
                    + " · Original concerns · "
                    + md(", ".join(revision["priorIssues"]) or "Missing evidence")
                )
                lines.extend(verified_comparison(r, local, entries))
                bound = conclusion_revision.support(checks)
                for item in recovered:
                    n = item["source"]
                    if (
                        type(n) is not int
                        or n not in local
                        or (n, normalize(item["text"])) not in bound
                        or item["text"]
                        not in split_passages(r["sources"][n - 1]["excerpt"], comparisons=True)
                    ):
                        raise ValueError("Unverified revision passage")
                    ref = local[n]
                    if not entries[ref - 1]["flags"] and not any(
                        c["source"] == n and c["verdict"] == "conflict"
                        for a in r["assessments"]
                        for c in a["checks"]
                    ):
                        lines.append(f"Recovered in revision · {link(ref)} · {md(item['text'])}")
            elif revision["status"] in ("unavailable", "withheld"):
                lines.append("Original answer retained. A proposed revision could not be verified.")
            else:
                raise ValueError("Unknown revision state")
        if audit := plan.get("conclusionAudit"):
            if audit["status"] == "unavailable":
                lines.append("Whole-answer check unavailable.")
            else:
                lines.append(
                    "**Whole-answer check** · The original interpretation was retained after checking the findings and the inference separately."
                    if revised and revision.get("preserved")
                    else "**Whole-answer check** · Revised answer checked by the citation reviewer in a fresh call. The reviewer may use the same model as the writer."
                    if revised
                    else "**Whole-answer check** · Claims checked by the selected citation reviewer in a fresh call."
                    if "claims" in audit
                    else "**Whole-answer check** · Separate assessment by the answer model. Agreement does not establish correctness."
                )
                issues = audit["issues"]
                if audit["status"] != "checked" or issues != conclusion_audit.summary(
                    audit, plan, r["answer"], r["sources"], r["assessments"][0]["checks"]
                ):
                    raise ValueError("Invalid whole-answer check")
                lines.append(
                    "Check these points · " + md(", ".join(issues))
                    if issues
                    else "No additional gaps flagged."
                )
                if set(audit["checks"]) != set(conclusion_audit.FIELDS) or any(
                    v not in ("pass", "uncertain", "issue") for v in audit["checks"].values()
                ):
                    raise ValueError("Invalid answer assessment")
                for k, label in conclusion_audit.FIELDS.items():
                    lines.append(f"- {label} · {audit['checks'][k]}")
                for claim in audit.get("claims", []):
                    lines.append("**Claim** · " + md(claim["text"]))
                    if focus := claim_audit.review_focus(claim):
                        lines.append(focus)
                    for side, label in (
                        ("supporting", "Supporting"),
                        ("opposing", "Potential contradiction"),
                    ):
                        for item in claim[side]:
                            ref = local[item["source"]]
                            if entries[ref - 1]["flags"]:
                                lines.append(f"Manual review required · {link(ref)}")
                            else:
                                lines.extend([f"{label} · {link(ref)}", "> " + md(item["text"])])
                verified = conclusion_audit.corroborated(
                    audit, plan, r["sources"], r["answer"], r["assessments"][0]["checks"]
                )
                if audit["recovered"] != verified:
                    raise ValueError("Invalid recovered passage")
                for item in verified:
                    ref = local[item["source"]]
                    if not entries[ref - 1]["flags"] and all(
                        not any(
                            c["source"] == item["source"] and c["verdict"] == "conflict"
                            for c in a["checks"]
                        )
                        for a in r["assessments"]
                    ):
                        lines.extend(
                            [f"Additional result to review · {link(ref)}", "> " + md(item["text"])]
                        )
        for j, check in enumerate(r["assessments"], 1):
            settings = check["reviewer"]
            reviewer = " · ".join(md(settings[k]) for k in MODEL if k in settings)
            lines.append(
                f"Check {j} · {md(check['created'])} · {md(check['id'])} · "
                + (reviewer or "Reviewer unavailable")
            )
            if check["notice"]:
                lines.append(md(check["notice"]))
    return lines


def references(entries):
    lines = ["## Evidence index"]
    for ref, entry in enumerate(entries, 1):
        lines.append(f"### E{ref}")
        if entry["flags"]:
            lines.append("**Manual review required** · " + md(", ".join(sorted(entry["flags"]))))
        for i, n, source in entry["occurrences"]:
            key = md(source["key"])
            url = source.get("url", "")
            if re.fullmatch(
                r"https://(?:pubmed\.ncbi\.nlm\.nih\.gov|pmc\.ncbi\.nlm\.nih\.gov|clinicaltrials\.gov|"
                r"reporter\.nih\.gov|www\.ncbi\.nlm\.nih\.gov)/[a-zA-Z0-9/_.?=-]+",
                url,
            ):
                key = f"[{key}]({url})"
            lines.append(
                " · ".join(
                    filter(
                        None,
                        [
                            f"Round {i}, record {n}",
                            md(source["kind"]),
                            key,
                            md(source["title"]),
                            md(source.get("authors", "")),
                            md(source.get("detail", "")),
                            md(source.get("doi", "")),
                        ],
                    )
                )
            )
    return lines


def trial_links(entries):
    """Require an exact mention. Related studies can cite each other's registrations."""
    trials, mentions = {}, defaultdict(set)
    for ref, entry in enumerate(entries, 1):
        if entry["flags"]:
            continue
        for _, _, source in entry["occurrences"]:
            if source["kind"] == TRIALS:
                trials[source["key"]] = ref
            elif source["kind"] in PAPERS:
                for field in ("title", "excerpt"):
                    for match in study_comparison.REGISTRATION.finditer(source.get(field, "")):
                        mentions[match.group().upper()].add(ref)
    if not trials:
        return []
    lines = ["### Publication and registration links"]
    for key in sorted((trials.keys() & mentions.keys()) - {"NCT00000000"}):
        papers = ", ".join(link(ref) for ref in sorted(mentions[key]))
        lines.append(
            f"Publication mentions · {papers} · {md(key)} · Registry entry {link(trials[key])}"
        )
    if len(lines) == 1:
        lines.append(
            "No retained publication explicitly names a retained registration in its title or excerpt."
        )
    else:
        lines.append(
            "An identifier can refer to another study. Verify the cohort and endpoints before comparing planned and reported results."
        )
    return lines


def mechanism_lines(spec, check):
    review = check["mechanism"]
    lines = [
        "### Evidence grades · " + md(review["trait"]),
        "Initial investigation only. Grades describe what each source can support. They do not measure causal certainty or clinical validity.",
    ]
    for row in review["grades"]:
        lines.append(f"**{md(row['link'])} · {md(row['level'])}** — {md(row['basis'])}")
    if review["hypotheses"]:
        lines.append("### Competing hypotheses")
        for idea in review["hypotheses"]:
            lines.extend(
                [
                    "**" + md(idea["title"]) + "**",
                    md(idea["basis"]),
                    "Evidence to distinguish it · " + md(idea["test"]),
                ]
            )
            for lead in idea.get("leads", []):
                label = (
                    "trait phrase in excerpt"
                    if lead["traitMention"]
                    else "trait phrase absent from excerpt"
                )
                lines.extend(
                    [
                        f"Text lead only · PMID {md(lead['pmid'])} · {label}. Check attribution and direction.",
                        "> " + md(lead["passage"]),
                    ]
                )
    studies = review.get("associations", {})
    if studies.get("rows"):
        lines.append(
            f"### GWAS Catalog via Ensembl · {len(studies['rows'])} of {md(studies['total'])} eligible records"
        )
        for row in studies["rows"]:
            note = (
                " · publication alert, excluded from grade"
                if row.get("alert")
                else " · rsID also in retained excerpt"
                if row.get("mentioned")
                else ""
            )
            lines.append(
                f"PMID {md(row['pmid'])} · {md(row['trait'])} · {md(row['match'])} label · reported p {md(row['p'])}{note}"
            )
    tissue = review.get("expression", {})
    if tissue.get("rows"):
        lines.append("### Consensus tissue RNA")
        lines.append(
            f"{md(spec['atlas']['source'])} · {md(tissue['gene'])} · HPA and GTEx · CC BY 4.0 · top five tissues by nTPM. The replay includes all values."
        )
        if "citation" in tissue:
            lines.append(md(tissue["citation"]))
        for row in tissue["rows"][:5]:
            lines.append(f"{md(row['name'])} · {md(row['ntpm'])} nTPM")
    for hit in check["lookups"]:
        pairs = hit.get("interactions", {})
        if pairs.get("rows"):
            lines.append(
                f"### UniProt interactions · {md(hit['key'])} · {len(pairs['rows'])} of {md(pairs['total'])} eligible partners"
            )
            lines.append(
                "Reported experiment counts do not establish direct binding or an effect of the variant."
            )
            for row in pairs["rows"]:
                mentions = (
                    " · excerpt co-mentions in PMID " + md(", ".join(row["pmids"]))
                    if row["pmids"]
                    else ""
                )
                lines.append(
                    f"{md(row['symbol'])} · {md(row['accession'])} · {md(row['experiments'])} experiments{mentions}"
                )
    return lines


def reference_lines(spec, check):
    lines = [
        "### Reference check",
        f"Submitted · {md(spec['id'])} · {md(spec['build'])} · {md(spec['chrom'])}:{md(spec['position'])}",
    ]
    if not check:
        return [*lines, "No completed reference check. Positional interpretation withheld."]
    lines.append(f"**Ensembl** · {md(check['reason'])} · {md(check['time'])}")
    if "alleles" in check:
        lines.append(
            f"Forward mapping · {md(check['chrom'])}:{md(check['position'])} · {md('/'.join(check['alleles']))}. No effect has been recoded or verified."
        )
    if "mechanism" in check:
        lines.extend(mechanism_lines(spec, check))
    if check.get("decision"):
        lines.extend(["### Unresolved mechanism", md(check["decision"])])
    for hit in check["lookups"]:
        lines.append(
            f"**{md(hit['kind'])}** · {md(hit['time'])} · {md(hit.get('error') or hit['key'])}"
        )
        if "key" in hit:
            lines.extend([md(hit["title"]), "> " + md(hit["excerpt"])])
        if cited := hit.get("citations"):
            lines.append(
                f"Function excerpt · {len(cited['pmids'])} distinct PubMed IDs · {len(cited['matched'])} in the initial investigation's unflagged abstracts · {len(cited['variant'])} also naming the variant in the excerpt. This is a text check only."
            )
    if any("key" in hit for hit in check["lookups"]):
        lines.append(
            "Database summaries describe gene or protein function. Whether the variant changes that function or affects the trait remains unresolved."
        )
    for route in spec["routes"]:
        limit = route["requestLimit"]
        lines.append(
            f"Approved · {md(route['destination'])} · {md(route['query'])} · request limit {md(limit)}"
        )
    return lines


def genomic_report(ref, entries):
    context = ref["genomic"]
    obs = ref["observation"]
    genes = context["genes"]
    pathways = context["pathways"]
    genome, library = context["map"], context["library"]
    lines = [
        "## Genomic evidence",
        "**Selected result** · " + md(obs["label"]) + " · " + md(obs["detail"]),
        "The researcher supplied this rsID and position. Their correspondence has not been independently verified.",
        "### Gene overlap and pathway membership",
        f"{md(genome['source'])} · {md(context['build'])} · one-based inclusive protein-coding spans.",
        "**Overlapping symbols** · "
        + (md(", ".join(genes)) or "None in this map. No nearest gene inferred."),
        f"{md(library['source'])} · {context['total']} pathway memberships. Showing {len(pathways)} in stable ID order.",
        "Positional overlap and membership alone cannot establish a causal gene, pathway activity or enrichment.",
    ]
    if "validation" in ref:
        check = ref.get("referenceReview")
        lines[2:3] = reference_lines(ref["validation"], check)
        if not check or not check["usable"]:
            return lines[: lines.index("### Gene overlap and pathway membership")] + [
                "Gene and pathway interpretation withheld."
            ], []
    # Number only the final, deduplicated, unflagged papers. A record may have
    # different excerpt lengths in different rounds. Keep each occurrence intact.
    mentions = defaultdict(set)
    direct = []
    variant_records = set()
    paired_records = set()
    for number, entry in enumerate(entries, 1):
        if entry["flags"]:
            continue
        checks = []
        for _, _, paper in entry["occurrences"]:
            for hit in genomic_evidence.links(ref, [paper]):
                for key in hit["genes"] + hit["pathways"]:
                    mentions[key].add(number)
                if hit["variant"]:
                    variant_records.add(number)
                    if hit["genes"]:
                        paired_records.add(number)
                    checks.extend(finding_checks.comparisons(ref, [paper]))
        if checks:
            check = checks[0]
            direct.append(f"**{link(number)}** · {md(check['reason'])}")
            if check["passage"]:
                direct.append("> " + md(check["passage"]))

    def citations(label):
        return " ".join(link(n) for n in sorted(mentions[label])) or "No literal excerpt match"

    matched = sum(bool(mentions[p["id"]]) for p in pathways)
    lines.append(
        f"**PubMed coverage** · Distinct records naming the rsID in excerpts · {len(variant_records)}. Records also naming an overlapping gene · {len(paired_records)}. Literal pathway name or ID matches · {matched} of {len(pathways)} displayed pathways. A shared label alone does not demonstrate a mechanism."
    )
    appendix = ["## Genomic evidence details", "### Connections to publication excerpts"]
    appendix.append(
        "Links mark literal symbols or pathway names and IDs in retained PubMed excerpts. They can reflect unrelated contexts. Records with alerts or identity conflicts are excluded."
    )
    for gene in genes:
        appendix.append(f"**{md(gene)}** · {citations(gene)}")
    for pathway in pathways:
        code = pathway["id"]
        appendix.append(
            f"**{md(pathway['name'])}** · {md(code)} · {md(', '.join(pathway['genes']))} · {citations(code)}"
        )
    appendix.extend(
        [
            "### Variant passages and comparability",
            "One passage per eligible paper when available. These are leads for review. Check effect coding, phenotype, ancestry, uncertainty and cohort independence.",
        ]
    )
    appendix.extend(direct)
    appendix.extend(
        [
            "### Installed reference fingerprints",
            "Gene spans · SHA-256 " + md(genome["sha256"]),
            "Pathway sets · SHA-256 " + md(library["sha256"]),
        ]
    )
    return lines, appendix


def screening_flow(rounds, mapping):
    rows = []
    for i, (r, local) in enumerate(zip(rounds, mapping, strict=True), 1):
        for j, search in enumerate(r["searches"], 1):
            if not (batch := search.get("abstractScreen")):
                continue
            refs = dict.fromkeys(local[n] for n in search.get("citations", []))
            citations = ", ".join(map(link, refs)) or "None"
            rows.append(
                f"| {i}.{j} | {search.get('abstractsRanked', '—')} | {batch['attempted']} "
                f"| {batch['screened']} | {batch['direct']} | {citations} |"
            )
    if not rows:
        return []
    return [
        "## Screening flow",
        "Search numbers follow the round and position in search history. Ranked abstracts "
        "can exceed the screening budget. Assessed counts only usable model responses. "
        "Direct matches are provisional. Retained records can include context or fallback "
        "selections. Searches may overlap. These counts do not establish study eligibility.",
        "\n".join(
            [
                "| Search | Ranked | Attempted | Assessed | Direct | Retained records |",
                "| --- | --- | --- | --- | --- | --- |",
                *rows,
            ]
        ),
    ]


def reading_scopes(rounds, mapping):
    for i, (r, local) in enumerate(zip(rounds, mapping, strict=True), 1):
        steps = r["plan"]["steps"]
        if r.get("analysisOrigin", {}).get("pathwayIndices"):
            for step in steps:
                sources = study_map.pathway_sources(r["sources"], r["searches"], step)
                yield i, r, local, step, sources
        elif steps:
            yield i, r, local, steps[0], r["sources"]


def reading_guide(rounds, entries, mapping, *, tables=False):
    """Regenerate the map from saved text, applying later notices across all rounds."""
    lines = []
    for i, r, local, step, sources in reading_scopes(rounds, mapping):
        safe = [
            {} if entries[local[n] - 1]["flags"] else source for n, source in enumerate(sources, 1)
        ]
        index = study_map.build(safe, step["terms"], r["plan"].get("namedStudy"))
        if not index:
            continue
        lines.append(f"### Round {i} · " + " · ".join(map(md, index["terms"])))
        if excluded := index.get("missingAcronym"):
            lines.append(
                f"Left out {len(excluded)} papers without the exact study label "
                + md(index["acronym"])
                + "."
            )
        for ids in index["possibleOverlap"]:
            refs = dict.fromkeys(local[n] for n in ids)
            if len(refs) > 1:
                lines.append("Check for overlapping participants in " + ", ".join(map(link, refs)))
        rows = []
        for row in index["papers"]:
            match = (
                "Missing topic words from " + ", ".join(map(md, row["missing"]))
                if row["missing"]
                else "All topic words present"
            )
            ref = f"{link(local[row['number']])} · {match}"
            passages = []
            for field, quote in row["sections"].items():
                column = {"results": 1, "limitations": 2}.get(field, 0)
                passages.append((column, f"{field.title()} · “{md(quote)}”"))
            source = safe[row["number"] - 1]
            selected = r.get("screeningPassages", {}).get(source.get("key"), {})
            for column, (key, label) in enumerate(
                (
                    ("method", "Methods or population"),
                    ("result", "Result"),
                    ("limit", "Limitation"),
                )
            ):
                if (
                    (quote := selected.get(key))
                    and quote in source["excerpt"]
                    and quote not in row["sections"].values()
                    and (
                        not tables or key != "limit" or abstract_batches.limitation(quote, selected)
                    )
                    and (
                        not tables
                        or not any(
                            section in quote or quote in section
                            for section in row["sections"].values()
                        )
                    )
                ):
                    passages.append((column, f"Model selection · {label} · “{md(quote)}”"))
            if tables:
                cells = [
                    " ".join(text for c, text in passages if c == slot) or "—" for slot in range(3)
                ]
                rows.append("| " + " | ".join([ref, *cells]) + " |")
            else:
                lines.append("- " + ref)
                lines.extend("  - " + text for _, text in passages)
        if rows:
            lines.append(
                "\n".join(
                    [
                        "| Record and topic match | Methods or population | Reported results | Limitations |",
                        "| --- | --- | --- | --- |",
                        *rows,
                    ]
                )
            )
    if not lines:
        return []
    return [
        "## Study comparison",
        *(
            [
                "A dash indicates no passage selected. Model-selected limitations require caution wording and may miss other caveats."
            ]
            if tables
            else []
        ),
        "Reading guide to retained excerpts. Word matches can miss synonyms. Quotes come "
        "from labelled sections and may omit relevant context. Check each original paper "
        "for eligibility, denominators and uncertainty. Shared identifiers can signal overlap.",
        *(
            [
                "Model selections are provisional passages from the same excerpts. Check them in context."
            ]
            if any(r.get("screeningPassages") for r in rounds)
            else []
        ),
        *lines,
    ]


def pathway_evidence(rounds, entries, mapping):
    lines = []
    for number, (r, local) in enumerate(zip(rounds, mapping, strict=True), 1):
        indices = r.get("analysisOrigin", {}).get("pathwayIndices")
        if not indices:
            continue
        steps = r["plan"]["steps"]
        if not 2 <= len(indices) == len(steps) <= 3 or len(set(indices)) != len(indices):
            raise ValueError("Incomplete pathway comparison")
        lines.extend(
            [
                f"## Evidence by pathway · Round {number}",
                "Each search uses the same context. A retained paper may discuss a related process without testing enrichment. Shared citations do not provide independent replication. Records with publication alerts or identifier conflicts are excluded here.",
            ]
        )
        seen = set()
        for step in steps:
            topic, context = step["terms"]
            queries = [s for s in r["searches"] if s.get("focus") == step["focus"]]
            refs = {
                local[n]
                for s in queries
                for n in s.get("citations", [])
                if not entries[local[n] - 1]["flags"]
            }
            lines.append(f"### {md(topic)} · {md(context)}")
            if not queries or any(s.get("failure") or s.get("error") for s in queries):
                lines.append(
                    "Incomplete search. Check the search history before drawing conclusions."
                )
            if any(s.get("abstractScreen", {}).get("incomplete") for s in queries):
                lines.append(
                    "Abstract screening was incomplete. Eligible papers may have been missed."
                )
            if not refs:
                lines.append("No usable retained records. This leaves the question open.")
            for ref in sorted(refs):
                paper = next(s for i, _, s in entries[ref - 1]["occurrences"] if i == number)
                repeat = " · Shared record" if ref in seen else ""
                lines.append(f"- {link(ref)} {md(paper['title'])}{repeat}")
            seen.update(refs)
    return lines


def render(data):
    if data.get("schema") in (report_analysis.STANDALONE, report_analysis.LEGACY_STANDALONE):
        if set(data) != {"schema", "analyses"}:
            raise ValueError
        version = 2 if data["schema"] == report_analysis.STANDALONE else 1
        text, counts, choices = report_analysis.standalone(data["analyses"], md, draft=version == 2)
        footer = (
            f"\n---\n\nSolvio analysis report v{version} · Snapshot SHA-256 · {fingerprint(data)}\n"
        )
        return text + footer, counts, choices
    rounds = data["rounds"]
    combined = data["schema"] == report_analysis.SCHEMA
    if (
        (not combined and data["schema"] != SCHEMA)
        or data.get("comparisonVersion", 1) not in (1, 2, 3)
        or data.get("studyMapVersion", 1) not in (1, 2)
        or data.get("pathwayReviewVersion", 1) not in (1, 2, 3)
        or data.get("methodsContextVersion", 0) not in (0, 1)
        or data.get("estimateRecoveryVersion", 0) not in (0, 1, 2)
        or data.get("checkedRatioVersion", 0) not in (0, 1, 2)
        or data.get("measurementVersion", 0) not in (0, 1, 2)
        or not rounds
        or combined != ("analyses" in data)
    ):
        raise ValueError
    previous = None
    for r in rounds:
        if r["parent"] != previous or r["assessments"][0]["id"] != r["id"]:
            raise ValueError
        previous = r["id"]
    entries, mapping = index_sources(rounds)
    cohort_context = []
    for r, local in zip(rounds, mapping, strict=True):
        origin = r.get("analysisOrigin", {})
        if ref := origin.get("estimateRef") or origin.get("replicationRef"):
            renderer = (
                estimate_evidence.render if "estimateRef" in origin else replication_evidence.render
            )
            excluded = set(r["analysisOrigin"]["withheldPmids"])
            # Later rounds may introduce an alert or identifier conflict.
            excluded.update(
                pmid(s) for n, s in enumerate(r["sources"], 1) if entries[local[n] - 1]["flags"]
            )
            cohort_context.append(
                renderer(
                    ref,
                    r["sources"],
                    r.get("screeningPassages", {}),
                    r["searches"],
                    lambda n, local=local: link(local[n]),
                    md,
                    excluded=excluded,
                    **(
                        {"methods_context": bool(data.get("methodsContextVersion"))}
                        if "estimateRef" in origin
                        else {}
                    ),
                )
            )
    if len(rounds) == 1 and not combined and cohort_context:
        r = rounds[0]
        lines = [
            "# " + md(r["question"]),
            *cohort_context,
            *history(rounds, mapping, entries),
            *references(entries),
            "---",
            f"Solvio investigation report v1 · Snapshot SHA-256 · {fingerprint(data)}",
        ]
        counts = {
            "rounds": 1,
            "records": len(entries),
            "repeats": len(r["sources"]) - len(entries),
            "review": 0,
        }
        return "\n\n".join(lines) + "\n", counts, []
    version = data.get("comparisonVersion", 1)
    recovered = {}
    estimates = {}
    ratios = []
    brief = rounds[0].get("analysisOrigin", {}).get("cohortReport")
    pathway_links = [] if brief and "comparisons" in brief else None
    clinical_links = {}
    groups, questions, published = findings(
        rounds,
        entries,
        mapping,
        clinical_links=clinical_links,
        pathway_links=pathway_links,
        recovered=recovered if version == 3 else None,
        estimates=estimates if data.get("estimateRecoveryVersion") else None,
        trial_recovery=data.get("estimateRecoveryVersion") == 2,
        ratios=ratios if data.get("checkedRatioVersion") else None,
    )
    pairs = comparisons(
        entries,
        ratios=version >= 2,
        explain=version == 3,
        endpoints=bool(data.get("checkedRatioVersion")),
    )
    failures = sum(bool(s.get("error") or s.get("failure")) for r in rounds for s in r["searches"])
    repeated = sum(len(e["occurrences"]) - 1 for e in entries)
    counts = {
        "rounds": len(rounds),
        "records": len(entries),
        "repeats": repeated,
        "review": len(groups["Needs review"]),
    }
    lines = ["# " + md(rounds[0]["question"]), *cohort_context]
    if len(rounds) > 1 and rounds[-1]["question"] != rounds[0]["question"]:
        lines.append("**Latest focus** · " + md(rounds[-1]["question"]))
    genomic_details = []
    if genomic := rounds[0].get("genomicEvidence"):
        overview, genomic_details = genomic_report(genomic, entries)
        lines.extend(overview)
    if combined and clinical_links:
        for item in data["analyses"]:
            linked = clinical_links.get(item["id"])
            if not linked or not linked.get("stored") or not item.get("storedFit"):
                continue
            research = linked["round"]
            finding = stored_evidence.resolve(item)
            ref = finding["stored"]
            if data.get("measurementVersion"):
                linked["scope"] = stored_evidence.DESIGN[ref["family"]]
                linked["checks"] = []
                if data["measurementVersion"] >= 2:
                    for n in stored_evidence.possible_overlap(
                        ref, finding["observation"], research["sources"]
                    ):
                        number = linked["mapping"][n]
                        if not entries[number - 1]["flags"]:
                            linked["checks"].append(
                                f"{link(number)} · " + md(stored_evidence.OVERLAP)
                            )
                for row in stored_evidence.comparison_context(ref, research["sources"])["checks"]:
                    number = linked["mapping"][row["source"]]
                    if not entries[number - 1]["flags"]:
                        linked["checks"].append(f"{link(number)} · " + md(" ".join(row["notes"])))
            candidates = stored_evidence.screen(
                ref, research["plan"]["steps"][0]["terms"], research["sources"]
            )
            linked["leads"] = []
            directions = set()
            for lead in candidates:
                number = linked["mapping"][lead["source"]]
                if not entries[number - 1]["flags"]:
                    directions.add(lead["relation"])
                    linked["leads"].append(
                        f"{lead['relation']} · {link(number)}\n\n> {md(lead['passage'])}"
                    )
            linked["interpretation"] = stored_evidence.interpret(ref, directions)
        lines.extend(report_analysis.statistical_draft(data["analyses"], md, clinical_links))
    if brief:
        lines.extend(["## Results", md(brief["results"])])
        lines.extend(md(row["label"] + " · " + row["detail"]) for row in brief["topics"])
        lines.extend(["## Discussion", md(brief["discussion"])])
        if pathway_links is not None:
            scope = pathway_review.followup_scope(
                rounds[0]["searches"], rounds[0]["sources"], mapping[0]
            )
            articles = pathway_review.linked_context(
                rounds[0]["searches"], rounds[0]["sources"], mapping[0]
            )
            articles = {
                uid: pair for uid, pair in articles.items() if not entries[pair[0] - 1]["flags"]
            }
            if (rounds[0]["plan"].get("discovery") or {}).get("pathwayFullText"):
                lines.append(md(pathway_review.archive_note(rounds[0]["searches"])))
            for topic in pathway_review.reconcile(
                brief,
                pathway_links,
                compare=data.get("pathwayReviewVersion") in (1, 2, 3),
                quantitative=data.get("pathwayReviewVersion") in (2, 3),
                articles=articles,
                followup=scope,
            ):
                labels = " ".join(link(n) for n in topic["refs"])
                if topic["geneRefs"]:
                    labels += " · Gene or marker context " + " ".join(
                        link(n) for n in topic["geneRefs"]
                    )
                lines.append(f"**{md(topic['name'])}** · {md(topic['text'])} {labels}".rstrip())
                if note := topic.get("revision"):
                    lines.append("**Targeted follow-up** · " + md(note))
                for pair in topic.get("contrasts", []):
                    lines.append(
                        "**Check reference groups** · "
                        + link(pair["ref"])
                        + " · Opposing wording in one article. Check the comparators before inferring a conflict. These passages are for inspection only."
                    )
                    lines.extend("> " + md(q) for q in pair["quotes"])
                if table_rows := topic.get("tableRows"):
                    lines.append(
                        "**Published table rows** · Machine transcriptions for inspection. Compare gene sets and reference groups before interpreting scores. Values are unpooled."
                    )
                    for row in table_rows:
                        lines.append(f"- {link(row['ref'])} · {md(pathway_tables.line(row))}")
                if pathway_values := topic.get("estimates"):
                    lines.append("**Reported estimates** · " + md(topic["interpretation"]))
                    for e in pathway_values:
                        lines.append(f"- {link(e['ref'])} · {md(e['label'])}")
                        lines.append("> " + md(e["quote"]))
                if methods := topic.get("methods"):
                    lines.append("**Population and design wording** · " + md(topic["comparison"]))
                    for row in methods:
                        population = ", ".join(row["population"]) or "Population unclear"
                        design = ", ".join(row["design"]) or "Design unclear"
                        lines.append(f"- {link(row['ref'])} · {md(population)} · {md(design)}")
                        lines.extend("> " + md(q) for q in row["quotes"])
        lines.append(md(finding_checks.cohort_limits(brief, list(published.values()))))
        lines.append("### Evidence synthesis")
    else:
        lines.append("## Evidence synthesis")
    lines.extend(checked_conclusions(rounds, mapping, entries))
    lines.extend(question_coverage(rounds, mapping, entries))
    screens = [
        s["abstractScreen"] for r in rounds for s in r["searches"] if s.get("abstractScreen")
    ]
    if screens:
        screened = sum(s["screened"] for s in screens)
        attempted = sum(s["attempted"] for s in screens)
        lines.append(
            f"**Model screening · {screened} of {attempted} assessments completed.** "
            + ("Coverage is incomplete. " if screened < attempted else "")
            + "Counts are per search and can include repeated publications. See methods for details."
        )
    if failures:
        lines.append(
            f"**Search attempts with errors · {failures}**. Coverage may be incomplete. See search history."
        )
    lines.append(
        "Findings below have provisional support across all saved checks. Review the original studies before drawing conclusions."
    )
    appendix = []
    comparisons_by_id = {}
    for group in ("Published evidence", "Registry, grant and dataset descriptions"):
        if group != "Published evidence" and not groups[group]:
            continue
        lines.append("### " + group)
        if group != "Published evidence":
            lines.append(
                "These records describe plans, funding or available data. They cannot establish treatment effects."
            )
        if not groups[group]:
            lines.append(
                "No published finding met all citation checks. See the statements awaiting review and search history."
            )
        for n, (title, evidence) in enumerate(groups[group].items(), 1):
            key = ("P" if group == "Published evidence" else "M") + str(n)
            lines.append(title + f" · [Passages](#{key.lower()})")
            if combined and group == "Published evidence":
                # Bind the selection to the exact statement and review trail, never a mutable position.
                digest = fingerprint([title, evidence])
                comparisons_by_id[digest] = (key, title)
            appendix.extend(["### " + key, title, *evidence])
    if ratios:
        records = {ref: e["occurrences"][0][2] for ref, e in enumerate(entries, 1)}
        for group in checked_ratios.comparisons(
            ratios, records, explain=data.get("checkedRatioVersion") == 2
        ):
            lines.extend(
                [
                    "### Checked estimates · " + group["measure"] + " · " + group["endpoint"],
                    group["summary"],
                    group["limits"],
                ]
            )
            for item in group["items"]:
                ref = item["source"]
                lines.extend(
                    [
                        f"**{item['point']} (95% CI {item['low']} to {item['high']})** · {link(ref)} · "
                        f"{md(records[ref]['title'])} · Round {item['round']} · Statement {item['statement']}",
                        *(
                            ["The reported interval covers ratios " + item["range"] + "."]
                            if "range" in item
                            else []
                        ),
                        "> " + md(item["text"]),
                    ]
                )
    if estimates:
        lines.extend(
            [
                "### Recovered study estimates",
                "The estimate and confidence interval match the source sentence selected during extraction, citation review and a separate reading. The broader statement still needs review.",
            ]
        )
        for (ref, passage), (i, statement) in estimates.items():
            recovered.pop((ref, passage), None)
            title = entries[ref - 1]["occurrences"][0][2]["title"]
            lines.extend(
                [
                    f"Round {i} · Statement {statement} · {link(ref)} · {md(title)}",
                    "> " + md(passage),
                ]
            )
    if recovered:
        lines.extend(
            [
                "### Results within statements awaiting review",
                "The extraction and citation checks selected the same source sentences. "
                "These are excerpts for inspection. The broader claims remain under Needs review.",
            ]
        )
        for (ref, passage), (i, statement) in recovered.items():
            title = entries[ref - 1]["occurrences"][0][2]["title"]
            lines.extend(
                [
                    f"Round {i} · Statement {statement} · {link(ref)} · {md(title)}",
                    "> " + md(passage),
                ]
            )
    if data.get("studyMapVersion") == 2:
        lines.extend(screening_flow(rounds, mapping))
        if leads := data.get("reviewLeads"):
            lines.extend(
                [
                    f"### Further reading · {len(leads)} possible matches outside the synthesis",
                    "Screening flagged these papers for review. They are separate from the numbered evidence and do not support claims in this report.",
                ]
            )
            for lead in leads:
                uid = lead["pmid"]
                if not re.fullmatch(r"[1-9][0-9]{0,10}", uid):
                    raise ValueError
                lines.append(
                    f"- [PMID {uid}](https://pubmed.ncbi.nlm.nih.gov/{uid}/) · " + md(lead["title"])
                )
    if data.get("studyMapVersion"):
        lines.extend(reading_guide(rounds, entries, mapping, tables=data["studyMapVersion"] == 2))
    lines.extend(trial_links(entries))
    lines.extend(pathway_evidence(rounds, entries, mapping))
    if combined:
        lines.extend(
            report_analysis.section(
                data["analyses"], md, comparisons_by_id, [r["id"] for r in rounds]
            )
        )
    lines.append("## Differences and possible overlap")
    lines.append(
        "Solvio compares simple, explicitly named changes in saved paper excerpts. These leads can miss complex results. Check populations, endpoints and time windows before inferring disagreement."
    )
    if not pairs:
        lines.append("No comparable opposing changes detected. Agreement remains uncertain.")
    shown = pairs[:10]
    if version == 3 and len(pairs) < 10:
        clean = (
            (ref, i, s)
            for ref, entry in enumerate(entries, 1)
            if not entry["flags"]
            for i, _, s in entry["occurrences"][:1]
            if s["kind"] in PAPERS
        )
        shown.extend(islice(ratio_signals.pairs(clean, precision_only=True), 10 - len(shown)))
    for _, outcome, a, b, i, j, reason, x, y in shown:
        lines.extend(
            [
                f"**{md(outcome)}** · {md(reason)}",
                f"> Round {i} · {link(a)} · {md(x)}",
                f"> Round {j} · {link(b)} · {md(y)}",
            ]
        )
    if len(pairs) > 10:
        lines.append("Only the first ten comparisons are shown, prioritizing different rounds.")
    lines.append("## Open questions and limitations")
    if questions:
        lines.append(
            "Questions and search limitations raised by the model in each round. Later rounds may address some of them."
        )
    lines.extend(f"Round {i} · {md(q)}" for q, i in questions.items())
    lines.append(
        "The search covers a limited sample. Missing results or failed searches cannot establish absence of evidence. Records may share participants. No effect sizes were pooled. Publication status has not been refreshed."
    )
    lines.append(
        "Records are grouped by database key or unambiguous publication identifiers. Repeated appearances do not establish independent replication. Citation assessments are provisional and can miss errors."
    )
    if groups["Needs review"]:
        lines.append("## Needs review")
        lines.append(
            "These statements are withheld from the findings. A text match alone cannot establish support."
        )
        for title, evidence in groups["Needs review"].items():
            lines.extend([title, *evidence])
    if appendix:
        lines.extend(["## Supporting passages", *appendix])
    lines.extend(genomic_details)
    lines.extend(history(rounds, mapping, entries))
    lines.extend(references(entries))
    lines.extend(
        [
            "---",
            f"Solvio investigation report v{2 if combined else 1} · Snapshot SHA-256 · {fingerprint(data)}",
        ]
    )
    choices = [
        {"id": digest, "label": key + " · " + published[title]}
        for digest, (key, title) in comparisons_by_id.items()
    ]
    return "\n\n".join(lines) + "\n", counts, choices


def package(data):
    markdown, counts, choices = render(data)
    return {
        "markdown": markdown,
        **({"findings": choices} if "analyses" in data else {}),
        "counts": counts,
        "replay": {"snapshot": data, "sha256": hashlib.sha256(markdown.encode()).hexdigest()},
    }


@require_GET
@workspace_transaction
def analysis_report(request, pk):
    """Use the first selected result as the authorization and conversation boundary."""
    try:
        selected = report_analysis.selections(request.GET)
        if next(iter(selected), None) != pk or any(compare for _, compare in selected.values()):
            raise ValueError
    except ValueError:
        return error("Choose one to four saved analyses from this chat.")
    runs = visible_runs(request).filter(status="complete")
    first = runs.filter(pk=pk).first()
    if not first:
        raise Http404
    same = runs.filter(thread_id=first.thread_id, project_origin=first.project_origin)
    try:
        data = package(
            {
                "schema": report_analysis.STANDALONE,
                "analyses": report_analysis.collect(same, selected, []),
            }
        )
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
        return error("The saved results could not be verified. Check the original analyses.", 409)
    return response(request, data)


@require_GET
@workspace_transaction
def report(request, pk):
    try:
        selected = report_analysis.selections(request.GET)
    except ValueError:
        return error("Select up to four different chat analyses and their optional figures.")
    runs = visible_runs(request).filter(status="complete")
    approved = runs.filter(
        mode="investigation", plan__orchestrated=True, plan__checkpoint="approved"
    )
    last = approved.filter(pk=pk).first()
    if not last:
        raise Http404
    same = {"thread_id": last.thread_id, "project_origin": last.project_origin}
    try:
        chain = lineage(approved.filter(**same), last)
        repeats = defaultdict(list)
        for retry in runs.filter(
            **same, mode="deep", plan__reviewOf__in=[str(t.pk) for t in chain]
        ).order_by("created", "pk"):
            repeats[retry.plan["reviewOf"]].append(retry)
        frozen = snapshot(chain, repeats)
        if selected:
            frozen.update(
                schema=report_analysis.SCHEMA,
                analyses=report_analysis.collect(runs.filter(**same), selected, frozen["rounds"]),
            )
        data = package(frozen)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
        return error(
            "The saved rounds, passages or selected analyses could not be verified. Check the original chat.",
            409,
        )
    return response(request, data)


def response(request, data):
    # Keep JSON numbers intact for offline replay, including integral floats
    # which would lose their decimal part on a browser stringify round trip.
    return JsonResponse(
        data["replay"] if "replay" in request.GET else data,
        headers={"Cache-Control": "private, no-store"},
    )
