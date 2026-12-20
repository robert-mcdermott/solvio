"""Publications may supply text, never screening instructions or new citations."""

import pytest

from solvio import abstract_batches as batches
from solvio import evidence, topic_screen
from solvio.sources import PUBMED


def papers():
    return [
        {
            "kind": PUBMED,
            "key": f"PMID {i}",
            "title": f"Sleep study {i}",
            "excerpt": f"We enrolled group {i}. Sleep improved in group {i}. Follow-up was short.",
        }
        for i in range(1, 51)
    ]


def test_references_and_labels_are_validated_within_one_paper():
    rows = papers()[:7]
    rows[4]["excerpt"] = "We will assess sleep after treatment."
    docs = batches.documents(rows)
    rated = batches.checked(
        {
            "1": ["direct", "mixed", 1, 2, 3],
            "2": ["direct", "difference", True, 2, None],
            "3": ["direct", "difference", None, 4, None],
            "4": ["direct", "difference", 1, "invented", None],
            "5": ["direct", "difference", None, 1, None],
            "6": ["direct", "surprising", None, 2, None],
        },
        docs,
    )
    assert rated[0] == dict(
        fit="direct",
        signal="mixed",
        method="We enrolled group 1.",
        result="Sleep improved in group 1.",
        limit="Follow-up was short.",
    )
    assert rated[1:4] == [None] * 3
    assert rated[4] == dict(fit="uncertain", signal="unclear")
    assert rated[5:] == [None, None]
    with pytest.raises(ValueError):
        batches.checked({"8": []}, docs)


def test_screen_excludes_alerts_repeats_and_checks_overlap():
    rows = papers()
    rows[0]["publicationAlerts"] = [{"kind": "correction"}]
    pool = batches.prepare([rows[3], *rows], {"PMID 2"}, {"3"})
    assert pool == rows[3:27]
    pool[0]["excerpt"] += " NCT12345678"
    pool[15]["excerpt"] += " NCT12345678"
    ratings = {r["key"][5:]: dict(fit="direct", signal="difference") for r in pool}
    ratings["19"]["signal"] = ratings["20"]["signal"] = "mixed"
    assert [r["key"] for r in batches.shortlist(pool, ratings, pool[:6])] == [
        "PMID 4",
        "PMID 20",
        "PMID 5",
        "PMID 6",
        "PMID 7",
        "PMID 8",
    ]


def test_fallback_and_later_publication_warning():
    rows, index = topic_screen.rank(papers(), ["sleep"])
    original = rows[:6]
    trace = dict(kind=PUBMED, count=50, topicScreen=index, _pool=rows[:24], _batches=[None, None])
    with pytest.raises(ValueError):
        evidence.combine([([trace], original)])
    assert batches.finish(trace, original) == original
    traces, sources, notice = evidence.combine([([trace], original)])
    assert "incomplete in 2 batches" in notice
    assert traces[0]["abstractScreen"]["screened"] == 0
    index[0]["screen"] = dict(fit="direct", signal="mixed")
    sources[0]["publicationAlerts"] = [{"kind": "correction"}]
    topic_screen.finalize(traces, sources, set())
    assert "screen" not in index[0]
    assert batches.guide(traces)["abstractScreen"][0]["records"] == {}


async def test_provider_failure_preserves_prior_batch_without_inventing_evidence():
    from solvio.providers import ProviderError

    async def unavailable(*args, **kwargs):
        raise ProviderError("Output limit")

    rows, index = topic_screen.rank(papers(), ["sleep"])
    failed = await batches.screen(rows[8:16], "Does sleep improve?", None, "screen1_2", unavailable)
    assert failed is None
    good = batches.checked(
        {str(i): ["direct", "higher", 1, 2, None] for i in range(1, 9)},
        batches.documents(rows[:8]),
    )
    trace = dict(kind=PUBMED, count=50, topicScreen=index, _pool=rows[:16], _batches=[good, failed])
    selected = batches.finish(trace, rows[:6])
    assert trace["abstractScreen"]["incomplete"] == 1
    assert trace["abstractScreen"]["screened"] == 8
    traces, sources, _ = evidence.combine([([trace], selected)])
    saved = batches.extracts(traces, sources)["screeningPassages"]
    assert len(saved) == 6 and "PMID 7" not in saved
    assert saved["PMID 1"]["result"] == "Sleep improved in group 1."
    assert "screen" not in index[8]


def test_shortlist_reserves_opposite_direction_and_null_result():
    rows = papers()[:24]
    ratings = {r["key"][5:]: dict(fit="direct", signal="higher") for r in rows}
    ratings["20"]["signal"] = "lower"
    ratings["22"]["signal"] = "null"
    ratings["23"]["signal"] = "mixed"
    ratings["21"] = dict(fit="unrelated", signal="null")
    assert [r["key"] for r in batches.shortlist(rows, ratings, rows[:6])] == [
        "PMID 1",
        "PMID 20",
        "PMID 22",
        "PMID 23",
        "PMID 2",
        "PMID 3",
    ]


def test_failed_batch_can_recover_one_labelled_result_without_a_model_rating():
    rows = papers()[:16]
    result = "Sleep duration did not differ between groups."
    rows[13]["excerpt"] = "METHODS: Adults participated. RESULTS: " + result
    rows[14]["excerpt"] = "BACKGROUND: Sleep did not improve. METHODS: A survey."
    rows[15]["excerpt"] = "RESULTS: Sleep did not improve with the intervention."
    ranked, index = topic_screen.rank(rows, ["sleep"])
    good = batches.checked(
        {str(i): ["direct", "higher", 1, 2, None] for i in range(1, 9)},
        batches.documents(ranked[:8]),
    )
    trace = dict(kind=PUBMED, count=16, topicScreen=index, _pool=ranked, _batches=[good, None])
    chosen = batches.finish(trace, ranked[:6], "Does sleep improve?")
    assert chosen[1]["key"] == "PMID 14"
    assert "PMID 16" not in [r["key"] for r in chosen]
    assert trace["abstractScreen"]["screened"] == 8
    assert trace["abstractScreen"]["labelledFallback"] == 2
    assert index[13]["sectionResult"] == result
    assert "screen" not in index[13]
    assert "sectionResult" not in index[14]


def test_limits_need_a_distinct_caution_passage():
    rows = papers()[:3]
    rows[0]["excerpt"] += " Sleep was better after treatment."
    rows[1]["excerpt"] = "We enrolled participants. Follow-up was short."
    rows[2]["excerpt"] += " Small sample size limits interpretation."
    choices = {str(i): ["direct", "unclear", 1, 2, ref] for i, ref in enumerate([4, 2, 4], 1)}
    results = batches.checked(choices, batches.documents(rows))
    assert "limit" not in results[0] and "limit" not in results[1]
    assert results[2]["limit"] == "Small sample size limits interpretation."


def test_requested_pooling_and_exposure_comparison_move_before_screening_only():
    rows = papers()
    rows[36]["title"] = "Sleep and walking, a meta-analysis"
    rows[40]["title"] = "Activity and sleep, a pooled analysis"
    rows[40]["excerpt"] = "Sleep among adults walking 10 000 versus 3000 steps per day."
    question = "What do pooled analyses find for 10,000 versus 3,000 steps per day?"
    trace = dict(_pool=rows[:24], _reserve=rows[24:48], _batches=[])
    batches.prioritize_reviews(trace, "Which individual cohort studies report sleep?")
    assert trace["_pool"] == rows[:24]
    batches.prioritize_reviews(trace, question)
    assert trace["_pool"][:3] == [rows[40], rows[36], rows[0]]
    assert sorted(r["key"] for r in trace["_pool"] + trace["_reserve"]) == sorted(
        r["key"] for r in rows[:48]
    )
    trace["_batches"].append(None)
    batches.prioritize_reviews(trace, "What do meta-analyses find about walking?")
    assert trace["_pool"][0] == rows[40]


def test_alerted_review_reaches_notice_check_without_becoming_support():
    from solvio import claim_audit, conclusion_check, corrections

    pool = papers()[:10]
    flagged = dict(
        pool[-1],
        title="Walking and sleep, a meta-analysis",
        excerpt="Daily walking at 10 000 versus 3000 steps per day.",
        publicationAlerts=[dict(kind="correction", pmid="55")],
    )
    rows, index = topic_screen.rank(pool[:-1] + [flagged], ["walking", "sleep"])
    values = {"10000", "3000"}
    held = batches.held_review(rows, "walking", values, [], [])
    assert held == flagged
    assert not batches.held_review(rows, "walking", {"1000", "3000"}, [], [])
    assert not batches.held_review(rows, "running", values, [], [])
    assert not batches.held_review(rows, "walking", values, [held["key"]], [])
    assert not batches.held_review(rows, "walking", values, [], ["10"])
    assert not batches.held_review(
        [dict(held, publicationAlerts=[{"kind": "identifier_conflict"}])], "walking", values, [], []
    )
    candidates = batches.prepare(rows, [])
    assert flagged not in candidates
    rating = dict(fit="direct", signal="higher", result="Sleep improved.")
    trace = dict(
        kind=PUBMED,
        count=10,
        topicScreen=index,
        _heldReview=held,
        _pool=candidates,
        _batches=[[rating] * 8, [rating]],
    )
    chosen = batches.finish(trace, rows[:6])
    assert "_heldReview" not in trace
    _, sources, notice = evidence.combine([([trace], chosen)])
    assert len(sources) == 6 and sources[-1] == held and "publication alerts" in notice
    assert corrections.targets(sources) == [dict(source=6, pmid="10", notice="55")]
    assert claim_audit.manual_reason(held)
    assert 6 not in conclusion_check.packet("", sources, comparisons=True)["papers"]
    assert "screen" not in index[-1]


def test_primary_trial_wins_ties_with_secondary_reports_but_not_a_negative_screen():
    from copy import deepcopy

    pool = papers()[:8]
    pool[6]["type"] = "Randomized Controlled Trial"
    pool[7]["type"] = "Randomized Controlled Trial"
    pool[7]["title"] = "Long-term follow-up of sleep"
    trace = dict(
        _pool=pool,
        _batches=[[dict(fit="direct", signal="benefit") for _ in pool]],
        topicScreen=[dict(pmid=str(n), rank=9 - n) for n in range(1, 9)],
    )
    prompt = "In the randomized trial what was the primary result?"
    assert batches.finish(deepcopy(trace), pool[:6], prompt)[0]["key"] == "PMID 7"
    assert (
        batches.finish(deepcopy(trace), pool[:6], prompt + " At long-term follow-up?")[0]["key"]
        == "PMID 8"
    )
    trace["_batches"][0][6]["fit"] = "unrelated"
    assert pool[6] not in batches.finish(trace, pool[:6], prompt)


def test_recovery_in_full_six_batch_search_does_not_change_the_expansion_decision():
    pool, index = topic_screen.rank(papers()[:46], ["sleep"])
    valid = dict(fit="context", signal="unclear")
    runs = [[valid] * 8 for _ in range(5)] + [[valid] * 6]
    missing = [3, 16, 42, 45]
    for n in missing:
        runs[n // 8][n % 8] = None
    trace = dict(kind=PUBMED, topicScreen=index, _pool=pool, _batches=runs)
    assert batches.recovery_positions(trace, 6) == []
    assert batches.recovery_positions(trace, 7) == missing
    trace["_recovery"] = {"positions": missing}
    assert not batches.recovery_positions(trace, 7)
    trace["_recovery"]["ratings"] = [
        dict(fit="direct", signal="higher", result=pool[n]["excerpt"]) for n in missing
    ]
    batches.finish(trace, pool[:6])
    summary = trace["abstractScreen"]
    assert summary["screened"] == summary["attempted"] == 46
    assert summary["recovery"] == {"requested": 4, "recovered": 4}
    assert summary["expansion"] == "sparse" and summary["incomplete"] == 0
    assert "_recovery" not in trace
    assert sum(r["screen"].get("recovered", False) for r in index) == 4
    for n in missing:
        assert index[n]["screen"]["result"] == pool[n]["excerpt"]


async def test_recovery_rejects_unknown_ids_and_skips_uncommitted_batches():
    async def bad(*args, **kwargs):
        return {"99": ["direct", "higher", 1, 2, None]}

    failed = await batches.screen(papers()[:8], "Question", None, "screen1_2", bad)
    trace = dict(_batches=[None, failed, failed])
    assert batches.recovery_positions(trace, 7) == list(range(8, 16))
    trace["_recovery"] = {"positions": list(range(8, 16))}
    assert batches.recovery_positions(trace, 7) == []
