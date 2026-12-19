"""Compare draft writers against the same public evidence, without rerunning retrieval."""

import hashlib
import json
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from benchmarks.conclusion_readers import PROMPT, judge
from solvio import agent, study_map
from solvio.catalog import routes
from solvio.management.commands.replay_investigation import verified_replay
from solvio.management.report_benchmark import evaluate_case, load_cases

QUESTIONS = Path(__file__).with_name("finding_questions.json")
MODELS = ("claude-haiku-5-5", "claude-sonnet-5-5")
RUBRIC = PROMPT.replace("and 95% interval", "and any requested interval").replace(
    "Return only",
    "Require requested results with accurate attribution, timing and group. A reference in the key cannot substitute for a citation. Check comparability and the interpretation of follow-up. Return only",
)


def writer_input(r):
    # A published replay doesn't contain all screening annotations. Exclude
    # them for both models, along with every post-synthesis review and answer.
    plan = {
        key: r["plan"][key]
        for key in (
            "steps",
            "sources",
            "discovery",
            "decision",
            "nextDecision",
            "stopReason",
            "studyFindings",
            "savedComparators",
            "refreshedComparators",
            "corrections",
            "contrastHolds",
            "namedStudy",
            "editionHistory",
        )
        if key in r["plan"]
    }
    plan.update(
        queries=[dict(checkCoverage=True)],
        orchestrated=True,
        adaptive=True,
        multiStep=True,
        verifyDiscovery=True,
        recoverComparisons=True,
        repeated=[],
    )
    if r["parent"]:
        plan.update(
            continuation=True,
            comparisonScope=dict(
                withheldTitles=r.get("withheldTitles", []), priorEditions=r.get("priorEditions", [])
            ),
        )
    traces = [{k: v for k, v in s.items() if k != "abstractScreen"} for s in r["searches"]]
    turn = SimpleNamespace(
        plan=plan,
        question=r["question"],
        answer="",
        mode="investigation",
        sources=r["sources"],
        searches=traces,
        project_context=None,
        attachment=None,
        notice="",
        reasoning="default",
    )
    plan["studyMap"] = study_map.for_turn(turn)
    return turn


@pytest.mark.skipif(not os.getenv("SOLVIO_MATCHED_PUBLIC"), reason="paid public draft comparison")
@pytest.mark.parametrize("case", load_cases(QUESTIONS), ids=lambda case: case["id"])
@pytest.mark.asyncio
async def test_matched_synthesis(case, monkeypatch):
    folder = Path(os.environ["SOLVIO_MATCHED_PUBLIC"]) / case["id"]
    path = folder / (case["id"] + ".json")
    assert evaluate_case(case, path)[0]["complete"]
    replay = verified_replay(path)["replay"]
    rounds = replay["snapshot"]["rounds"]
    base = routes()["default"]
    assert (base.provider, base.model, base.base_url, base.cloud) == (
        "anthropic",
        MODELS[0],
        "https://api.anthropic.com/v1",
        True,
    )
    original = httpx.Response.aiter_lines
    observed = []

    async def lines(response):
        assert response.request.url.host == "api.anthropic.com"
        data = json.loads(response.request.content)
        content = json.dumps([data["system"], data["messages"]], sort_keys=True).encode()
        async for line in original(response):
            if line.startswith("data:") and "message_start" in line:
                event = json.loads(line[5:])
                if event.get("type") == "message_start":
                    observed.append(
                        (event["message"]["model"], hashlib.sha256(content).hexdigest())
                    )
            yield line

    monkeypatch.setattr(httpx.Response, "aiter_lines", lines)
    answers = {}
    for model in MODELS:
        packets = []
        for r in rounds:
            turn = writer_input(r)
            start = len(observed)
            async for _ in agent.synthesize(turn, [], replace(base, model=model)):
                pass
            assert len(observed) == start + 1 and observed[-1][0] == model
            records = {
                n: {k: s[k] for k in ("title", "key", "excerpt", "publicationAlerts") if k in s}
                for n, s in enumerate(turn.sources, 1)
            }
            packets.append(dict(question=turn.question, answer=turn.answer, records=records))
        answers[model] = packets
    hashes = [digest for _, digest in observed]
    assert len(hashes) == 4 and hashes[:2] == hashes[2:]
    key = json.loads(QUESTIONS.with_name("finding_references.json").read_bytes())
    grades = {}
    for model, packets in answers.items():
        data = dict(references={k: key[k] for k in case["references"]}, answers=packets)
        grades[model] = await judge(data, base, RUBRIC)
    print(json.dumps(dict(report=replay["sha256"], prompts=hashes[:2], reader=grades)))
