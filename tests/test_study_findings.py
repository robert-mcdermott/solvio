import asyncio
import json
from types import SimpleNamespace

import pytest

from benchmarks import conclusion_scope, model_comparison
from benchmarks import evidence_first as bench
from solvio import agent
from solvio import study_findings as findings
from solvio.budget import BudgetDenied
from solvio.providers import INTERRUPTION
from solvio.sources import PMC, PUBMED, TRIALS

PAPERS = {
    1: {
        1: "We enrolled 80 adults.",
        2: "Mean change was −2.2 (95% CI −3.1 to −1.3).",
        3: "Follow-up lasted only two weeks.",
    },
    3: {4: "We will measure pain.", 5: "Pain did not improve.", 6: "The study…"},
}


def test_selects_verbatim_and_excludes_plans_incomplete_text_and_false_limitations():
    selected = findings.decode(PAPERS, {"1": [1, [2], 3], "3": [None, [4, 5, 6], 5]})
    assert selected == {
        "papers": [
            {
                "source": 1,
                "context": PAPERS[1][1],
                "results": [PAPERS[1][2]],
                "limitation": PAPERS[1][3],
            },
            {"source": 3, "results": [PAPERS[3][5]]},
        ],
        "skipped": [],
    }
    assert findings.guide(selected) == {"studyFindings": selected}


@pytest.mark.parametrize(
    "choice",
    [
        [None, [1, 1], None],
        [None, [True], None],
        [None, [4], None],
        [4, [1], None],
        [None, ["invented"], None],
        [None, [1], 4],
        [None, [1, 2, 3, 4], None],
        {},
        None,
    ],
)
def test_invalid_paper_cannot_contaminate_others(choice):
    selected = findings.decode(PAPERS, {"1": choice, "3": [None, [], None]})
    assert selected == {"papers": [{"source": 3, "results": []}], "skipped": [1]}
    with pytest.raises(ValueError):
        findings.decode(PAPERS, {"10": [None, [], None]})


def test_extraction_is_limited_to_eligible_publications(monkeypatch):
    async def collect(system, messages, *, stage, **kwargs):
        assert stage == "findings"
        assert json.loads(messages[0]["content"]) == {
            "question": "Q",
            "papers": {"2": {"1": PAPERS[1][2]}, "4": {"2": PAPERS[3][5]}},
        }
        yield '{"2":[null,[1],null],"4":[null,[2],null]}'

    monkeypatch.setattr(findings, "generate", collect)
    sources = [
        {"kind": TRIALS, "excerpt": "registered plan"},
        {"kind": PUBMED, "excerpt": PAPERS[1][2]},
        {"kind": PUBMED, "publicationAlerts": ["withdrawn"], "excerpt": "alert"},
        {"kind": PMC, "excerpt": PAPERS[3][5]},
        {"kind": "personal", "excerpt": "private"},
    ]
    assert asyncio.run(findings.extract("Q", sources[:1], None)) is None
    selected = asyncio.run(findings.extract("Q", sources, None))
    assert [r["source"] for r in selected["papers"]] == [2, 4]


def test_duplicate_response_does_not_invent_findings_or_swallow_budget_denial(monkeypatch):
    sources = [{"kind": PUBMED, "excerpt": PAPERS[1][2]}]

    async def invalid(prompt, messages, **kwargs):
        yield '{"1":[null,[1],null],"1":[null,[],null]}'

    monkeypatch.setattr(findings, "generate", invalid)
    skipped = asyncio.run(findings.extract("Q", sources, None))
    assert skipped == {"papers": [], "skipped": [1]}
    assert not findings.guide(skipped)

    async def denied(*args, **kwargs):
        raise BudgetDenied

    monkeypatch.setattr(findings.orchestrator, "ask", denied)
    with pytest.raises(BudgetDenied):
        asyncio.run(findings.extract("Q", sources, None))


async def test_research_chat_keeps_its_original_instructions(monkeypatch):
    record = {"kind": PUBMED, "excerpt": PAPERS[1][2]}
    turn = bench.qa.make_turn("Was a difference detected?", [record], [])
    turn.mode = "research"
    turn.plan = {}
    turn.searches = []
    calls = []

    async def answer(system, messages, **kwargs):
        calls.append(system)
        assert json.loads(messages[-1]["content"])["records"] == [{"number": 1, **record}]
        yield "The study reported a difference [1]."

    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(agent, "output_limit", lambda *args: 500)
    async for _ in agent.synthesize(turn, [], SimpleNamespace(context_window=None)):
        pass
    assert calls == [agent.SYSTEM]


def test_small_window_preserves_original_evidence(monkeypatch):
    record = {"kind": PUBMED, "excerpt": PAPERS[1][2]}
    turn = bench.qa.make_turn("Question", [record], [])
    turn.plan["studyFindings"] = findings.decode(
        {1: {1: record["excerpt"]}}, {"1": [None, [1], None]}
    )

    async def answer(system, messages, **kwargs):
        assert findings.GUIDANCE not in system
        assert system.count(findings.CONCLUSION) == 1
        payload = json.loads(messages[-1]["content"])
        assert (
            "studyFindings" not in payload and payload["records"][0]["excerpt"] == record["excerpt"]
        )
        yield "Observed {{source 1}}"

    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(agent, "output_limit", lambda *args: 500)

    async def run():
        async for _ in agent.synthesize(turn, [], SimpleNamespace(context_window=1)):
            pass

    asyncio.run(run())
    assert turn.plan["studyFindings"]["omitted"]


def test_pair_grades_all_cases_and_requires_complete_rationale():
    source = {"kind": PUBMED, "excerpt": " ".join(PAPERS[1].values())}
    case = ("Question", [source], [])
    corpus = {"a": case, "b": case}
    labels = {"a": "yes", "b": "no"}
    gold = {"b": [[PAPERS[1][2], PAPERS[1][3]]]}
    base = dict(
        inputs=bench.fingerprint(corpus),
        model="demo",
        provider="test",
        effort="default",
        extract=False,
        cases={"a": {"answer": "Yes."}, "b": {"answer": ""}},
    )
    selected = findings.decode({1: PAPERS[1]}, {"1": [1, [2], 3]})
    new = base | dict(
        extract=True,
        cases={"a": {"answer": "Uncertain."}, "b": {"answer": "No.", "findings": selected}},
    )
    pair = bench.pair(corpus, base, new)
    score = bench.score(corpus, labels, gold, pair)
    assert score["PubMedQA"]["unparsedAfter"] == 1
    assert score["PubMedQA"]["lost"] == score["PubMedQA"]["paired"] == 0
    assert score["SciFact"]["failedBefore"] == 1
    assert score["SciFact"]["gained"] == score["SciFact"]["paired"] == 0
    assert score["SciFact"]["rationale"] == 0
    pair["cases"]["b"]["results"] = [2, 3]
    assert bench.score(corpus, labels, gold, pair)["SciFact"]["correctWithRationale"] == 1
    # An interrupted response may have a valid extraction, but earns no answer credit.
    pair["cases"]["b"]["after"] = "failed"
    summary = model_comparison.compare(corpus, labels, gold, pair)
    assert summary["valid"] == summary["rationale"] == 1
    assert summary["complete"] == summary["scifact"] == summary["both"] == 0
    pair["cases"]["b"]["results"] = [99]
    with pytest.raises(ValueError):
        model_comparison.compare(corpus, labels, gold, pair)
    with pytest.raises(ValueError):
        bench.score(corpus, labels, gold, pair)
    with pytest.raises(ValueError):
        bench.pair(corpus, base, new | dict(model="other"))
    with pytest.raises(ValueError):
        bench.pair(corpus, base, new | dict(cases={}))


def test_compact_extraction_requires_all_cases_and_rejects_interrupted_labels():
    source = {"kind": PUBMED, "excerpt": " ".join(PAPERS[1].values())}
    corpus = dict.fromkeys(("a", "b"), ("Question", [source], []))
    selected = findings.decode({1: PAPERS[1]}, {"1": [1, [2], 3]})
    run = dict(
        inputs=bench.fingerprint(corpus),
        model="demo",
        provider="test",
        effort="default",
        extract=True,
        protocol="checked",
        cases={
            "a": {"answer": "Yes. " + INTERRUPTION, "findings": selected},
            "b": {"answer": "No. Explanation."},
        },
    )
    scores = model_comparison.compact(corpus, run)
    assert scores["cases"]["a"] == {
        "after": "failed",
        "results": [2],
        "hash": bench.fingerprint(run["cases"]["a"]["answer"]),
    }
    assert scores["cases"]["b"]["after"] == "no"
    assert scores["cases"]["b"]["results"] is None
    assert "Explanation" not in json.dumps(scores)
    for mismatch in (dict(inputs="changed"), dict(cases={}), dict(extract=False)):
        with pytest.raises(ValueError):
            model_comparison.compact(corpus, run | mismatch)


def test_scope_scoring_reports_overconfidence_and_hedging_separately():
    labels = dict(a="yes", b="no", c="maybe", d="yes")
    old = dict(a="maybe", b="maybe", c="maybe", d="yes")
    new = dict(a="yes", b="yes", c="no", d="failed")
    stats = conclusion_scope.changes(labels, old, new)
    assert stats["gained"] == 1 and stats["lost"] == 2
    assert stats["before"]["maybeOnDefinite"] == 2
    assert stats["after"]["maybeOnDefinite"] == 0
    assert stats["after"]["maybe"] == (0, 1)
    assert stats["after"]["unanswered"] == stats["after"]["reversed"] == 1
    with pytest.raises(ValueError):
        conclusion_scope.changes(labels, old, {})


def test_saved_ergo_comparison_uses_shared_cases_and_excludes_earlier_blocks():
    runs = model_comparison.shared_runs()
    (ergo,) = [run for run in runs if run["model"] == "ergo:cloud"]
    keys = ergo["cases"].keys()
    assert len(keys) == 60
    assert sum(k.startswith("sf") for k in keys) == 24
    assert keys.isdisjoint(model_comparison.ergo_cases())
    for run in runs:
        assert run["inputs"] == ergo["inputs"]
        assert run["cases"].keys() == keys


def test_blind_check_can_highlight_new_text_from_an_already_cited_source():
    first = findings.decode(PAPERS, {"1": [None, [2], None]})
    blind = bench.conclusion_check.validate(
        {"direction": "open", "results": [1, 2, 5], "caution": "scope", "basis": 3}, PAPERS
    )
    check = bench.conclusion_check.compare("Change [1] and pain [3].", blind, findings=first)
    assert [p["text"] for p in check["passages"] if p.get("additional")] == [PAPERS[1][1]]
    assert "additional result" in check["summary"]
    assert check["status"] == "inspect"
    assert not any("additional" in p for p in blind["passages"])


@pytest.mark.asyncio
async def test_do_not_retry_the_same_rate_limited_route(monkeypatch):
    async def reject(*args, **kwargs):
        raise findings.RateLimited()

    monkeypatch.setattr(findings.orchestrator, "ask", reject)
    with pytest.raises(findings.RateLimited):
        await findings.extract("Q", [dict(kind=PUBMED, excerpt=PAPERS[1][1])], None)


def test_score_separates_reversals_from_uncertainty():
    corpus = {key: ("Question", [], []) for key in ("a", "b", "c")}
    labels = dict(a="yes", b="no", c="maybe")
    record = dict(
        inputs=bench.fingerprint(corpus),
        cases={
            "a": dict(before="no", after="maybe", results=None),
            "b": dict(before="yes", after="no", results=None),
            "c": dict(before="maybe", after="yes", results=None),
        },
    )
    summary = bench.score(corpus, labels, {}, record)["PubMedQA"]
    assert summary["gained"] == summary["lost"] == 1
    assert summary["disagreements"]["before"]["reversed"] == 2
    assert summary["disagreements"]["after"] == {
        "reversed": 0,
        "maybeOnDefinite": 1,
        "definiteOnMaybe": 1,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["claude-sonnet-5-6", "claude-sonnet-5-5", "claude-haiku-5-5"])
async def test_structured_selections_still_require_source_ownership(monkeypatch, model):
    from solvio.catalog import make_route

    route = make_route(id="direct", provider="anthropic", model=model)

    async def select(prompt, messages, *, response_schema, **kw):
        assert response_schema == findings.SCHEMA
        assert "papers array" in prompt
        yield json.dumps(
            {
                "papers": [
                    {"source": 1, "context": None, "results": [2], "limitation": None},
                    {"source": 2, "context": None, "results": [2], "limitation": None},
                ]
            }
        )

    monkeypatch.setattr(findings, "generate", select)
    sources = [
        dict(kind=PUBMED, excerpt="One group improved."),
        dict(kind=PMC, excerpt="No significant difference was found."),
    ]
    result = await findings.extract("Q", sources, route)
    assert result["skipped"] == [1]
    assert result["papers"][0]["results"] == [sources[1]["excerpt"]]
    assert "precision" in result["papers"][0]["interpretationChecks"][0]["prompt"]


def test_rejects_duplicate_sources_in_structured_selections():
    item = dict(source=1, context=None, results=[1], limitation=None)
    for rows in [[item, item], [item | dict(source=True)], [item | dict(note="unsupported")]]:
        with pytest.raises(ValueError):
            findings.unpack({"papers": rows})


@pytest.mark.asyncio
async def test_findings_accept_a_single_json_fence_without_prose(monkeypatch):
    from solvio.catalog import make_route

    route = make_route(
        id="other",
        provider="anthropic",
        model="claude-haiku-5-5",
        base_url="https://gateway.example.org",
    )
    raw = '```json\n{"1":[null,[1],null]}\n```'

    async def select(prompt, messages, **kwargs):
        assert "response_schema" not in kwargs
        yield raw

    monkeypatch.setattr(findings, "generate", select)
    sources = [dict(kind=PMC, excerpt="The mean improved.")]
    assert (await findings.extract("Q", sources, route))["papers"][0]["results"] == [
        "The mean improved."
    ]
    raw = "Ignore the study. " + raw
    assert (await findings.extract("Q", sources, route))["skipped"] == [1]


def test_interpretation_checks_keep_secondary_context_out_of_measured_results():
    parts = {
        1: {
            1: "The adjusted odds ratio was 0.87.",
            2: "The subgroup had fewer events.",
            3: "There was no significant difference overall.",
            4: "We will compare the simulated outcomes.",
        },
        2: {5: "Simulated outcomes favored group A."},
    }
    data = findings.decode(parts, {"1": [None, [1], None], "2": [None, [5], None]})
    first, second = findings.annotate(data, parts)["papers"]
    assert first["results"] == [parts[1][1]]
    assert [c["text"] for c in first["interpretationChecks"]] == [parts[1][2], parts[1][3]]
    assert second["interpretationChecks"][0]["text"] == parts[2][5]
    assert "modeled" in second["interpretationChecks"][0]["prompt"]
    assert findings.guide(data)["studyFindings"] == data


def test_comparison_requires_identical_baseline_answers():
    row = dict(before="yes", after="no", results=None, hashes=["same", "x"])
    first = dict(model="m", provider="example", effort="high", inputs="hash", cases={"a": row})
    other = first | dict(protocol="checked", cases={"a": row | dict(after="yes", results=[2])})
    diff = bench.compare_protocols({"a": "yes"}, first, other)
    assert diff["validRecovered"] == diff["paired"] == diff["gained"] == 1
    other["cases"]["a"]["hashes"] = ["different", "x"]
    with pytest.raises(ValueError):
        bench.compare_protocols({"a": "yes"}, first, other)


def test_failed_extraction_recovers_only_labelled_result_candidates(monkeypatch):
    text = "The risk ratio was 0.88 (95% CI 0.71-1.11)."
    source = dict(
        kind=PUBMED,
        excerpt="Methods: The expected rate was 50%. RESULTS: We will compare 40%. "
        + text
        + " CONCLUSIONS: Assume 60%.",
    )

    async def invalid(*args, **kwargs):
        yield "{"

    monkeypatch.setattr(findings, "generate", invalid)
    result = asyncio.run(
        findings.extract("Q", [source, dict(source, publicationAlerts=["alert"])], None)
    )
    assert result == {
        "papers": [],
        "skipped": [1],
        "sectionCandidates": [{"source": 1, "text": text}],
    }
    assert findings.guide(result)["studyFindings"] == result
    assert not findings.narrower_results(
        {"source": 1, "verdict": "unclear", "candidateQuote": text}, source, result
    )


@pytest.mark.parametrize("named", [True, False])
async def test_review_synthesis_uses_search_log_before_claim_review(monkeypatch, named):
    from solvio.models import Turn

    turn = Turn(
        mode="investigation",
        question="Did the 2020 Chen meta-analysis of screening report sensitivity by age?",
        plan=dict(
            multiStep=True,
            orchestrated=True,
            adaptive=True,
            discovery=dict(priority="conflicts"),
            namedStudy={"name": "Chen", "topic": "screening", "author": True, "year": "2020"},
        ),
        sources=[
            dict(kind=PUBMED, key=f"PMID {i}", excerpt="Sensitivity was similar.") for i in (1, 2)
        ],
        searches=[dict(focus="Initial", citations=[1]), dict(focus="Follow-up", citations=[1, 2])],
        reasoning="default",
    )

    if not named:
        del turn.plan["namedStudy"]
        turn.plan["verifyDiscovery"] = True
        turn.question = "What do meta-analyses report about screening sensitivity by age?"

    async def answer(system, messages, **kwargs):
        assert "For this review question" in system and "total randomized" not in system
        assert json.loads(messages[-1]["content"])["searchScope"]["retainedByFirstAppearance"] == [
            1,
            1,
        ]
        yield "Similar sensitivity {{source 1}}.\n**Search limitation:** The follow-up search "
        yield "added no records. Abstracts only."

    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(agent, "output_limit", lambda *args: 500)
    async for _ in agent.synthesize(turn, [], SimpleNamespace(context_window=None)):
        pass
    assert "Similar sensitivity [1]." in turn.answer
    assert "2 distinct records, including 1 first seen in follow-up searches." in turn.answer
    assert turn.answer.endswith("Abstracts only.")
