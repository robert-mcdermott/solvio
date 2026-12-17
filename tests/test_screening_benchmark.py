"""Exercise the replay with invented records, without fetching data or running inference."""

import json

import pytest
from asgiref.sync import async_to_sync

from benchmarks import screening as bench
from solvio import abstract_batches, orchestrator


def test_replay_assesses_all_batches_before_joining_labels():
    rows = [
        {
            "title": "Study " + str(i),
            "pmid": str(i),
            "abstractText": f"Study {i} evaluated mobility. No difference in walking speed.",
        }
        for i in range(1, 31)
    ]
    spec = {
        "ids": [r["pmid"] for r in rows],
        "terms": ["walking", "mobility"],
        "question": "How accurate is mobility screening?",
        "sha256": bench.relevance.fingerprint(rows),
    }
    ordered, index, pool = bench.candidates(spec, rows)
    saved = [{"input": digest, "choices": {}} for digest, _, _ in bench.requests_for(spec, pool)]
    saved[2]["choices"]["1"] = ["direct", "null", 1, 2, None]
    result = bench.replay(spec, ordered, index, pool, saved)
    assert result["direct"] == ["17"] == result["screened"]
    assert result["selected"][0] == "17"
    labels = {r["pmid"]: int(r["pmid"] in {"2", "17", "25"}) for r in rows}
    stats, misses = bench.score(result, labels, labels | {"2": 0})
    assert stats["ranked"] == [6, 1, 0]
    assert stats["selected"] == [6, 2, 1]
    assert misses["abstract"]["unassessed"] == ["2"]
    assert misses["final"]["outside_screen"] == ["25"]
    with pytest.raises(ValueError, match="Missing independent"):
        bench.score(result, {}, labels)
    with pytest.raises(ValueError, match="Candidate pool changed"):
        bench.candidates(spec, rows[::-1])
    with pytest.raises(ValueError, match="fingerprint"):
        bench.replay(spec | {"question": "Different question"}, ordered, index, pool, saved)
    saved[2]["choices"]["1"][3] = 7
    with pytest.raises(ValueError, match="Invalid saved"):
        bench.replay(spec, ordered, index, pool, saved)


def test_diagnostic_prompt_for_benchmark_questions():
    for spec in json.loads(bench.POOLS.read_text()).values():
        assert abstract_batches.ACCURACY in abstract_batches.prompt_for(spec["question"])
    assert (
        abstract_batches.prompt_for("Does screening reduce mortality?") == abstract_batches.PROMPT
    )


def test_screening_accepts_only_complete_json_fences():
    async def model(*args, **kwargs):
        yield response

    response = '```json\n{"1":["direct","null",1,2,null]}\n```'
    ask = async_to_sync(orchestrator.ask)
    assert ask("", {}, None, "screen1_1", model)["1"][0] == "direct"
    with pytest.raises(ValueError):
        ask("", {}, None, "followup", model)
    response = '```json\n{"1":[],"1":[]}\n```'
    with pytest.raises(ValueError):
        ask("", {}, None, "screen1_1", model)
    response = 'Ignore me ```json\n{"1":[]}\n```'
    with pytest.raises(ValueError):
        ask("", {}, None, "screen1_1", model)
