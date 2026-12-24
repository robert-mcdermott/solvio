"""Exercise the investigation writer and optional independent checks on fixed PubMed records."""

import argparse
import asyncio
import json
import os
import re
from pathlib import Path
from unittest.mock import patch

from defusedxml.ElementTree import fromstring

from benchmarks import review_concordance as rc
from solvio import inference_review, ncbi
from solvio.catalog import reviewer_snapshot, routes
from solvio.evidence import publication
from solvio.meter import Meter

ROOT = Path("output/validation/design-challenge")


# Post-hoc checks of transcription, not grades of interpretation. Use strings
# so a truncated confidence bound cannot be mistaken for the printed result.
TARGETS = {
    "sitting": ["1.78 1.36 2.31", "1.52 1.18 1.96"],
    "vitamins": ["1.04 1.02 1.07", "1.04 0.99 1.08"],
    "blood": ["83.1 72.2 90.3", "13.2 11.3 15.3", "89.6 88.8 90.3"],
    "stool": ["93.0 83.0 98.1", "48.4 44.2 52.5", "88.5 87.7 89.2", "90.4 89.5 91.2"],
    "mobility": ["0.82 0.69 0.98", "0.72 0.57 0.91", "1.08 0.98 1.20"],
    "pressure": ["0.74 0.60 0.92", "0.72 0.39 1.32"],
}


def matches(target, text):
    point, low, high = map(re.escape, target.split())
    return bool(
        re.search(
            rf"(?<![\d.\-−]){point}%?(?: for [A-Za-z -]{{1,45}})?[\s,;(\[]+95% (?:CI|confidence interval(?: \[CI\])?)[,:;]? "
            rf"{low}%?\s*(?:-|–|to)\s*{high}(?!\d)",
            text,
            re.I,
        )
    )


def score(name, item, result):
    if (
        result["inputs"] != rc.digest(item)
        or not result["models"]
        or set(result["models"]) != {rc.WRITER}
    ):
        raise ValueError("Changed input or responder")
    expected = TARGETS[name]
    if any(not matches(target, item["records"][0]["excerpt"]) for target in expected):
        raise ValueError(f"Source has changed for {name}")
    answer = result["answer"]
    citations = [s for s, refs in rc.claim_audit.statements(answer) if refs == [1]]
    results = dict(
        answer=rc.digest(answer),
        calls=len(result["models"]),
        cited=sum(any(matches(t, s) for s in citations) for t in expected),
        expected=len(expected),
        concerns=inference_review.concerns(answer),
    )
    if "initialChecks" in result:
        results.update(repair_score(item, result))
    return results


def repair_score(item, result):
    """Compare supported source/statement pairs and replay the researcher's view."""
    from types import SimpleNamespace

    from solvio import agent, claim_audit, investigation_report, verified_findings

    revision = result.get("revision") or {}
    metrics = dict(revision=revision.get("status", "unchanged"), original=result["original"])
    if metrics["revision"] != "applied":
        if rc.digest(result["answer"]) != result["original"]:
            raise ValueError("Unapproved change")
        return metrics
    plan = dict(
        multiStep=True,
        claimVersion=3,
        conclusionVersion=verified_findings.VERSION,
        verifyDiscovery=True,
        revision=revision,
        secondReading=result["reading"],
        conclusionAudit=result["finalAudit"],
    )
    checks = result["citations"]
    original = [
        (r["source"], r["claim"]) for r in result["initialChecks"] if r["verdict"] == "support"
    ]
    fresh = [(r["source"], r["claim"]) for r in checks]
    row = dict(
        plan=plan,
        answer=result["answer"],
        sources=item["records"],
        review=checks,
        status="complete",
    )
    chat = dict(row)
    claim_audit.attach(chat)
    lead = chat.get("checkedConclusion", {})
    if proposal := plan["conclusionAudit"].get("statisticalInterpretation"):
        report = investigation_report.checked_round(
            dict(row, assessments=[dict(checks=checks)]), {1: 1}, [dict(flags=[])]
        )
        if (
            original != fresh
            or result["answer"] != "\n\n".join(claim for _, claim in original)
            or any(c["verdict"] != "support" for c in checks)
            or report != lead
            or lead.get("interpretation", {}).get("text") != proposal["text"]
            or proposal["text"] not in agent.prior_answer(SimpleNamespace(**row), item["records"])
        ):
            raise ValueError("Changed facts or inconsistent interpretation")
        metrics.update(
            interpretation=rc.digest(proposal["text"]),
            preserved=len(original),
            partial=lead["partial"],
            displayed=len(lead["items"]),
        )
    return metrics


def corpus(xml, manifest, *, extra_sections=()):
    ids = [q["pmid"] for q in manifest.values()]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate trial or study")
    rows = {r["pmid"]: r for r in ncbi.articles(xml, ids, strict=True)}
    included = rc.SECTIONS | set(extra_sections) | {"EXPOSURE", "METHODS AND RESULTS"}
    studies = {}
    for element in fromstring(xml).findall("./PubmedArticle/MedlineCitation"):
        uid = element.findtext("PMID")
        if uid in studies or uid not in ids or rc.publication_alerts(rows[uid]) != []:
            raise ValueError("Duplicate, unexpected or flagged publication")
        sections = [
            (node.get("Label"), ncbi.text(node))
            for node in element.findall("Article/Abstract/AbstractText")
            if node.get("Label") in included
        ]
        labels = {label for label, text in sections if text}
        if "METHODS AND RESULTS" not in labels and ("RESULTS" not in labels or len(labels) < 2):
            raise ValueError("Missing study evidence")
        source = publication(
            dict(rows[uid], abstractText=" ".join(f"{k}: {v}" for k, v in sections))
        )
        if not source or source["excerpt"].endswith("…"):
            raise ValueError("Invalid or truncated evidence")
        studies[uid] = source
    if set(studies) != set(ids):
        raise ValueError("Incomplete corpus")
    return {
        k: dict(question=q["question"], records=[studies[q["pmid"]]]) for k, q in manifest.items()
    }


async def exercise(turn, route):
    from solvio import agent

    async for _ in agent.synthesize(turn, [], route):
        pass
    if not turn.answer.strip():
        raise ValueError("Empty answer")
    return dict(answer=turn.answer)


async def challenge(turn, route, saved, frozen=None):
    """Exercise actual verification and revision on a frozen answer, without a new search."""
    from solvio import conclusion_audit, conclusion_check, conclusion_revision, review

    turn.answer = saved["answer"]
    turn.plan.update(claimVersion=3, queries=[dict(claimChecks=True, reviseConclusion=True)])
    if frozen is not None:
        if (
            frozen["inputs"] != saved["inputs"]
            or frozen["original"] != rc.digest(turn.answer)
            or frozen["answer"] != turn.answer
            or frozen["revision"]["status"] != "withheld"
            or set(frozen["models"]) != {rc.WRITER}
        ):
            raise ValueError("Changed draft or reviewer")
        turn.review, note = frozen["citations"], ""
        reading = frozen["reading"]
        turn.plan["secondReading"] = reading
        audit = frozen["initialAudit"]
        if audit["issues"] != conclusion_audit.summary(
            audit, turn.plan, turn.answer, turn.sources, turn.review
        ):
            raise ValueError("Changed initial assessment")
    else:
        turn.review, note = await review.assess(turn, route)
        reading = await conclusion_check.read(turn.question, turn.sources, route)
        if reading:
            turn.plan["secondReading"] = conclusion_check.compare(turn.answer, reading, turn.review)
        audit = await conclusion_audit.audit(turn, route)
    turn.notice = note
    initial_checks = turn.review
    turn.plan["conclusionAudit"] = audit

    expected = rc.digest([turn.sources, turn.reviewer])

    def authorize(current):
        if rc.digest([current.sources, current.reviewer]) != expected:
            raise ValueError("Changed fixed evidence or reviewer")

    proposal = {}
    ask = conclusion_audit.orchestrator.ask

    async def observe_check(*args, **kwargs):
        raw = await ask(*args, **kwargs)
        if isinstance(raw, dict) and "challenge" in raw:
            proposal["challenge"] = raw["challenge"]
        return raw

    assess = review.assess

    async def observe(candidate, *args, **kwargs):
        proposal["answer"] = candidate.answer
        checks, message = await assess(candidate, *args, **kwargs)
        proposal["checks"] = checks
        return checks, message

    inspect_answer = conclusion_audit.audit

    async def observe_audit(candidate, *args, **kwargs):
        proposal["audit"] = await inspect_answer(candidate, *args, **kwargs)
        return proposal["audit"]

    with (
        patch.object(conclusion_audit.orchestrator, "ask", observe_check),
        patch.object(review, "assess", observe),
        patch.object(conclusion_audit, "audit", observe_audit),
    ):
        async for _ in conclusion_revision.revise(turn, route, reading, authorize, note):
            pass
    return dict(
        proposal=proposal,
        answer=turn.answer,
        original=rc.digest(saved["answer"]),
        initialAudit=audit,
        initialChecks=initial_checks,
        frozen=rc.digest(frozen) if frozen else None,
        revision=turn.plan.get("revision"),
        finalAudit=turn.plan["conclusionAudit"],
        citations=turn.review,
        reading=turn.plan.get("secondReading"),
    )


async def live(inputs, out, drafts, freeze, *, authored=None):
    from django.conf import settings

    settings.API_KEY = os.environ["ANTHROPIC_API_KEY"]
    settings.EXTRA_MODELS = {}
    route = routes()["default"]
    if not (
        settings.CLOUD_ONLY
        and route.cloud
        and route.api_key
        and (route.provider, route.model, route.base_url)
        == ("anthropic", rc.WRITER, "https://api.anthropic.com/v1")
    ):
        raise ValueError("Direct cloud Haiku configuration required")
    observe = Meter.observe
    models = []

    def watch(self, event):
        if event.get("type") == "message_start":
            models.append(event["message"]["model"])
        return observe(self, event)

    with patch.object(Meter, "observe", watch):
        for name, item in inputs.items():
            models.clear()
            turn = rc.make_turn(item["question"], item["records"], [])
            turn.reviewer = reviewer_snapshot(route, "default")
            turn.status = "running"
            turn.plan["verifyDiscovery"] = True
            async with asyncio.timeout(360):
                if authored is not None:
                    # These are controlled test inputs. No model generated the draft.
                    result = await challenge(turn, route, {"answer": authored[name]})
                elif drafts:
                    draft = rc.read(drafts / f"{name}.json")
                    if draft["inputs"] != rc.digest(item) or draft["models"] != [rc.WRITER]:
                        raise ValueError("Changed comparison input")
                    frozen = rc.read(freeze / f"{name}.json") if freeze else None
                    result = await challenge(turn, route, draft, frozen)
                else:
                    result = await exercise(turn, route)
            if not models or set(models) != {rc.WRITER}:
                raise ValueError("Unexpected responder")
            result.update(models=models, inputs=rc.digest(item))
            (out / f"{name}.json").write_text(json.dumps(result, indent=2) + "\n")
            print(name, models, flush=True)


def main():
    import django

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", type=Path)
    mode.add_argument("--score", type=Path, help="Check private drafts offline")
    parser.add_argument("--challenge", type=Path, help="Review drafts from an earlier live run")
    parser.add_argument("--only", nargs="+", help="Limit paid requests to named cases")
    parser.add_argument(
        "--freeze",
        type=Path,
        help="Reuse an earlier withheld draft’s initial checks, then rerun correction and both reviews",
    )
    args = parser.parse_args()
    if args.freeze and not args.challenge:
        parser.error("--freeze requires --challenge")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    django.setup()
    manifest = rc.read(rc.HERE / "design_challenge.json")
    inputs = corpus((ROOT / "papers.xml").read_bytes(), manifest)
    if args.only:
        inputs = {k: inputs[k] for k in args.only}
    if args.score:
        if args.challenge:
            parser.error("Use --challenge with --live")
        print(
            json.dumps(
                {k: score(k, v, rc.read(args.score / f"{k}.json")) for k, v in inputs.items()},
                indent=2,
            )
        )
        return
    args.live.mkdir(mode=0o700, exist_ok=False)
    asyncio.run(live(inputs, args.live, args.challenge, args.freeze))


if __name__ == "__main__":
    main()
