"""Opt-in, fixed-paper Haiku evaluation of synthesis and citation attribution."""

import argparse
import asyncio
import json
from pathlib import Path

QUESTIONS = Path(__file__).with_name("grouped_questions.json")
CONTROLS = QUESTIONS.with_name("grouped_controls.json")


def control_answer(rows):
    return "\n\n".join(f"{text[:-1]} [{n}]." for n, _, text in rows)


def score(rows, checks):
    from solvio.claim_audit import pairs

    expected = pairs(control_answer(rows))
    actual = [dict(source=c["source"], claim=c["claim"]) for c in checks]
    if len(expected) != len(rows) or actual != expected:
        raise ValueError("Control claim or source mismatch")
    return {
        "supportedCorrect": sum(
            c["verdict"] == "support" and valid
            for (_, valid, _), c in zip(rows, checks, strict=True)
        ),
        "falseSupport": sum(
            c["verdict"] == "support" and not valid
            for (_, valid, _), c in zip(rows, checks, strict=True)
        ),
        "correct": sum(valid for _, valid, _ in rows),
        "incorrect": sum(not valid for _, valid, _ in rows),
        "verdicts": [c["verdict"] for c in checks],
    }


async def evaluate(route, folder, case_id=None):
    from solvio import agent, review
    from solvio.evidence import retrieve_link
    from solvio.models import Turn
    from solvio.publications import pmid
    from solvio.sources import PUBMED

    if (route.provider, route.base_url, route.model) != (
        "anthropic",
        "https://api.anthropic.com/v1",
        "claude-haiku-5-5",
    ):
        raise ValueError("Select direct Anthropic Haiku 5.5.")
    cases = json.loads(QUESTIONS.read_bytes())
    if case_id:
        cases = [case for case in cases if case["id"] == case_id]
        if not cases:
            raise ValueError("Unknown comparison")
    ids = [uid for case in cases for uid in case["pmids"]]
    _, records = await retrieve_link(PUBMED, ids, strict_ids=True)
    by_id = {pmid(s): s for s in records}
    if set(by_id) != set(ids) or any(
        not s.get("excerpt") or s.get("publicationAlerts") for s in records
    ):
        raise ValueError("Missing abstract or publication alert. Review the source before scoring.")
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "records.json").write_text(json.dumps(records))
    for case in cases:
        name = case["id"]
        sources = [by_id[n] for n in case["pmids"]]
        turn = Turn(
            mode="investigation",
            question=case["question"],
            sources=sources,
            reasoning="default",
            status="complete",
            reviewer=None,
            searches=[
                dict(citations=list(range(1, len(sources) + 1)), focus="Selected publications")
            ],
            plan=dict(
                multiStep=True,
                orchestrated=True,
                adaptive=True,
                discovery=dict(priority="conflicts"),
                queries=[dict(checkCoverage=True)],
            ),
        )
        async for _ in agent.synthesize(turn, [], route):
            pass
        checks, note = await review.assess_citations(turn, route)
        (folder / (name + ".json")).write_text(
            json.dumps(dict(answer=turn.answer, checks=checks, note=note))
        )
        # A separate call sees the control claims but never their labels, or the generated prose.
        rows = json.loads(CONTROLS.read_bytes())[name]
        turn.answer = control_answer(rows)
        probes, warning = await review.assess_citations(turn, route)
        if any(
            s in warning.lower()
            for s in ("failed", "unavailable", "timed out", "skipped", "could not", "interrupted")
        ):
            raise ValueError("Control review unavailable.")
        result = score(rows, probes)
        (folder / (name + "-controls.json")).write_text(
            json.dumps(dict(result=result, checks=probes, note=warning))
        )
        print(name, result, flush=True)


def main():
    import os

    import django

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", required=True)
    parser.add_argument("--case")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    django.setup()
    from solvio.catalog import routes

    asyncio.run(evaluate(routes()[args.route], args.output, args.case))


if __name__ == "__main__":
    main()
