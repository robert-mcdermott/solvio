from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync

from solvio import (
    completeness,
    discovery,
    evidence,
    investigation_report,
    named_studies,
    orchestrator,
    ratio_signals,
    study_map,
)
from solvio.ncbi import NCBI
from solvio.sources import PUBMED

QUESTION = "What did the 2018 SAMPLE randomized trial report for blood pressure?"
LIMITS = {"priority": "conflicts", "review": False, "limit": 3}


@pytest.mark.parametrize(
    ("question", "label", "endpoint"),
    [
        (
            "Compare with the 2014 Jones trial in people with prior colorectal adenomas.",
            "Jones[au]",
            "colorectal adenomas",
        ),
        (
            "What did the 2014 Nurses’ Health Study III cohort report for incident lung cancer?",
            "Nurses Health Study III",
            "lung cancer",
        ),
        (
            "Did the 2014 Teachers' Health Study II randomized trial prevent colon polyps?",
            "Teachers Health Study II",
            "colon polyps",
        ),
    ],
)
def test_followup_keeps_study_identity_and_endpoint(question, label, endpoint):
    plan = async_to_sync(orchestrator.propose)(
        question,
        {PUBMED: NCBI},
        None,
        LIMITS,
        {"searches": [{"kind": PUBMED, "terms": ["exercise", "heart failure"]}]},
    )
    search = evidence.preview_search(plan, {PUBMED: NCBI})[0]
    assert search["query"] == f"({label} AND {endpoint} AND 2014[dp]) AND hasabstract"


def test_named_query_preview_matches_only_first_read_and_uses_current_round(monkeypatch):
    available = {PUBMED: NCBI}
    previous = {"searches": [{"kind": PUBMED, "terms": ["ANOTHER", "blood pressure"]}]}
    plan = async_to_sync(orchestrator.propose)(QUESTION, available, None, LIMITS, previous)
    plan.update(adaptive=True, orchestrated=True, searchOrder=[1, 2])
    plan["sources"].append(PUBMED)
    plan["steps"].append(discovery.step(["blood pressure", "exercise"], 2, "methods"))
    preview = evidence.preview_search(plan, available)
    assert preview[0]["query"] == "(SAMPLE AND blood pressure AND 2018[dp]) AND hasabstract"
    assert "2018" not in preview[1]["query"]
    calls = []

    async def fetch(kind, terms, **kwargs):
        calls.append(kwargs)
        return [{"query": "test"}], []

    async def search():
        return [item async for item in evidence.collect(plan, {}, fetch=fetch)]

    assert len(async_to_sync(search)()) == 2
    assert calls == [{"named_study": plan["namedStudy"]}, {}]
    with pytest.raises(ValueError):
        evidence.preview_search(
            dict(plan, namedStudy={**plan["namedStudy"], "name": "OTHER"}), available
        )

    async def fallback(*args, **kwargs):
        return {"terms": ["activity", "exercise"]}

    monkeypatch.setattr(orchestrator, "ask", fallback)
    for services, parent in [
        ({PUBMED: "Europe PMC"}, {}),
        (available, {"searches": [{"kind": PUBMED, "terms": ["SAMPLE", "blood pressure"]}]}),
    ]:
        result = async_to_sync(orchestrator.propose)(QUESTION, services, None, LIMITS, parent)
        assert "namedStudy" not in result and result["steps"][0]["terms"] == [
            "activity",
            "exercise",
        ]


def test_named_retrieval_declines_ambiguous_years_and_preserves_author_filter():
    for text in (
        "Compare the 2000 and 2001 TEST trials of heart failure",
        "In 2000 what improved blood pressure?",
        "2013 AND study on stroke rehabilitation",
        "2015 TEST trial",
    ):
        assert named_studies.identify(text) is None
    assert named_studies.identify("What did Smith et al. (2011) report about overall survival?")[
        "author"
    ]
    assert (
        named_studies.identify("Review the EXAMPLE trial (2016) in heart failure.")["name"]
        == "EXAMPLE"
    )
    study = named_studies.identify(
        "Summarize the 2011 Smith randomized study of stroke rehabilitation."
    )
    assert "Smith[au]" in named_studies.query(
        PUBMED, NCBI, ["stroke rehabilitation", "Smith"], study
    )


def paper(key, excerpt):
    return dict(kind=PUBMED, key=key, title="Sample", excerpt=excerpt)


@pytest.mark.asyncio
async def test_named_search_does_not_chase_a_background_hypothesis(monkeypatch):
    phrase = "reduced pressure"
    text = "CONTEXT: Earlier studies suggested reduced pressure. RESULTS: No change was seen."
    source = paper("PMID 1", text) | {"title": "SAMPLE trial"}
    seed = discovery.seed({"terms": ["blood pressure", "SAMPLE"]}, {})
    focus = seed["steps"][0]["focus"]
    turn = SimpleNamespace(
        plan=seed
        | {
            "namedStudy": named_studies.identify(QUESTION),
            "discovery": LIMITS,
            "finished": [focus],
        },
        question=QUESTION,
        searches=[{"focus": focus, "citations": [1]}],
        sources=[source],
    )

    async def propose(prompt, payload, *args, **kwargs):
        assert "results" in payload["studyMap"]["papers"][0]["sections"]
        return {"action": "search", "gap": "conflicting", "basis": 1, "concept": phrase}

    monkeypatch.setattr(orchestrator, "ask", propose)
    assert await orchestrator.decide(turn, None, "followup", None) == {"action": "finish"}
    assert await completeness.reconsider(turn, None) is None
    assert turn.plan["gapCheck"] == {"status": "noLead"}
    assert len(turn.plan["steps"]) == len(turn.plan["sources"]) == 1
    assert not study_map.background_only(source | {"title": "Reduced pressure"}, phrase)
    assert not study_map.background_only(paper("other", "We saw reduced pressure."), phrase)
    source["excerpt"] += " One arm showed reduced pressure."
    choice = await completeness.reconsider(turn, None)
    assert choice["concept"] == phrase
    assert turn.plan["steps"][-1]["terms"] == ["blood pressure", phrase]


def test_opposite_estimates_show_passages_overlap_and_correction_boundaries():
    a = paper("a", "The all-cause mortality hazard ratio was 0.81 (95% CI 0.50-1.22).")
    b = paper("b", "The all-cause mortality hazard ratio was 1.11 (95% CI 0.90-1.52).")
    turn = SimpleNamespace(plan={"discovery": LIMITS}, sources=[a, b])
    (signal,) = discovery.comparisons(turn)
    assert signal["signal"] == "context" and signal["passages"] == [a["excerpt"], b["excerpt"]]
    entries = [{"flags": set(), "occurrences": [(i, 1, s)]} for i, s in enumerate([a, b], 1)]
    assert not investigation_report.comparisons(entries)
    assert investigation_report.comparisons(entries, ratios=True)[0][:4] == (
        False,
        "all cause mortality",
        1,
        2,
    )
    entries[0]["flags"].add("correction")
    assert "Correction notice" in investigation_report.comparisons(entries, ratios=True)[0][6]
    entries[0]["flags"].add("identifier conflict")
    assert not investigation_report.comparisons(entries, ratios=True)
    a["doi"] = b["doi"] = "10.1000/example"
    assert not discovery.comparisons(turn)


def test_ratio_scope_and_ambiguity():
    for text in (
        "Mortality HR 1.3.",
        "Overall survival HR 1.00.",
        "Expected overall survival HR 1.40.",
        "Overall survival HR 1.40, progression-free survival HR 0.90.",
        "Overall survival HR 1.40 or HR 0.90.",
        "Hazard ratios were: CHD, 1.20.",
    ):
        assert not ratio_signals.estimates(text)
    assert "coronary heart disease" in ratio_signals.estimates(
        "Coronary heart disease (CHD). Hazard ratios were: CHD, 1.20."
    )


@pytest.mark.parametrize(
    "second,expected",
    [
        ("HR 1.11 (95% CI 0.89-1.32)", "Both 95% intervals include 1"),
        ("HR 1.11 (95% CI 1.01-1.32)", "first 95% interval includes 1 and the second excludes"),
        ("HR 1.11 (90% CI 1.01-1.32)", "could not be isolated"),
        ("HR 1.11 (95% CI 1.21-1.32)", "could not be isolated"),
        ("RR 1.11 (95% CI 1.01-1.32)", "effect measures differ"),
        ("HR 0.65 (95% CI 0.50-0.89)", "same side of 1"),
    ],
)
def test_reconcile_precision_without_asserting_a_conflict(second, expected):
    a = paper("a", "Overall survival HR 0.81 (95% CI 0.50-1.22).")
    b = paper("b", "Overall survival " + second + ".")
    turn = SimpleNamespace(plan={"discovery": LIMITS}, sources=[a, b])
    (signal,) = discovery.comparisons(turn)
    assert expected in signal["reason"]
    assert (signal["signal"] == "precision") == second.startswith("HR 0.")
    if signal["signal"] == "precision":
        assert not list(ratio_signals.pairs([(1, 1, a), (2, 1, b)]))


def test_named_intervention_search_preserves_year_when_no_endpoint_is_named():
    import json

    from benchmarks.conclusion_readers import RECOVERY, RECOVERY_EXPECTED

    pairs = json.loads(RECOVERY.read_text())
    assert set(RECOVERY_EXPECTED) == {uid for case in pairs for uid in case["references"]}
    prevention = pairs[1]["questions"][1]
    study = named_studies.identify(prevention)
    assert (
        named_studies.query(PUBMED, NCBI, ["aspirin", "ARRIVE"], study)
        == "(ARRIVE AND aspirin AND 2018[dp]) AND hasabstract"
    )
    assert (
        named_studies.identify("Did the 2019 SAMPLE trial of exercise in seniors find an effect?")[
            "topic"
        ]
        == "exercise"
    )
    for question in (
        "The 2019 SAMPLE trial of patients in Europe",
        "The 2019 SAMPLE trial of treatment A",
        "The 2019 SAMPLE trial of exercise in 2015",
    ):
        assert named_studies.identify(question) is None


@pytest.mark.parametrize(
    "label,tail",
    [
        ("EXAMPLE-Preserved", "in heart failure"),
        ("EXAMPLE OUTCOMES", "of exampledrug after discharge"),
        ("EXAMPLE", "of exampledrug, give the hazard ratio"),
    ],
)
def test_compound_trial_names_are_not_authors(label, tail):
    question = f"Compare the 2020 {label} trial {tail}."
    study = named_studies.identify(question)
    assert study["name"] == label and not study["author"]
    topic = "heart failure" if tail.startswith("in ") else "exampledrug"
    assert (
        named_studies.query(PUBMED, NCBI, [topic, label], study)
        == f"({label} AND {topic} AND 2020[dp]) AND hasabstract"
    )
    result = study_map.build(
        [paper("PMID 10", f"{label} trial report."), paper("PMID 20", "Unrelated report.")],
        [topic, label],
        study,
    )
    assert result["missingAcronym"] == [2]
    assert (
        named_studies.identify("The 2020 EXAMPLE OR trial of exampledrug after discharge.") is None
    )


@pytest.mark.parametrize(
    "question,query",
    [
        (
            "What did the 2019 RANDOM trial of fish oil report?",
            "(RANDOM AND fish oil AND 2019[dp]) AND hasabstract",
        ),
        ("The 2019 RANDOM trial of subjects.", None),
        ("The 2019 RANDOM trial of exercise or placebo.", None),
        (
            "The 2019 RANDOM trial of omega-3 fatty acids.",
            "(RANDOM AND omega-3 fatty acids AND 2019[dp]) AND hasabstract",
        ),
        (
            "Compare the 2020 Jones testA trial of plant protein.",
            "(testA AND plant protein AND 2020[dp]) AND hasabstract",
        ),
    ],
)
def test_named_trial_intervention_boundaries(question, query):
    study = named_studies.identify(question)
    if query is None:
        assert study is None
        return
    assert named_studies.query(PUBMED, NCBI, [study["topic"], study["name"]], study) == query
    index = study_map.build(
        [paper("PMID 10", "Another study.")], [study["topic"], study["name"]], study
    )
    assert index["missingAcronym"] == [1]


@pytest.mark.parametrize(
    "patch,blocked",
    [
        ({}, False),
        ({"doi": "10.1234/conflict"}, True),
        ({"publicationAlerts": [{"kind": "correction"}]}, True),
        ({"excerpt": ""}, True),
    ],
)
def test_approved_comparator_found_again_keeps_only_new_text(patch, blocked):
    previous = paper("PMID 12", "Old text.") | {"doi": "10.1234/article"}
    fresh = previous | {"excerpt": "Updated result."} | patch
    turn = SimpleNamespace(
        sources=[paper("PMID 10", "OTHER trial."), fresh, paper("PMID 11", "Unrelated.")],
        searches=[{"citations": [1, 2, 3]}],
        plan={
            "comparisonScope": {"papers": [previous]},
            "namedStudy": {"name": "OTHER"},
            "studyMap": {"missingAcronym": [2, 3]},
            "discovery": LIMITS,
            "repeated": [2],
        },
    )
    discovery.include_comparators(turn)
    assert len(turn.sources) == 3 and "savedComparators" not in turn.plan
    if blocked:
        assert study_map.unrelated(turn.plan) == {2, 3}
        assert 2 not in discovery.records(turn)
    else:
        assert study_map.unrelated(turn.plan) == {3}
        assert discovery.records(turn)[2]["excerpt"] == "Updated result."
    turn.plan.pop("refreshedComparators", None)
    turn.searches[0]["excludedPmids"] = ["12"]
    discovery.include_comparators(turn)
    assert study_map.unrelated(turn.plan) == {2, 3}


@pytest.mark.parametrize("author", ["Lee", "Saint-Maurice"])
def test_named_cohort_search_uses_exposure_and_outcome(author):
    question = f"What did the 2020 {author} cohort study of daily steps and all-cause mortality in older adults find?"
    study = named_studies.identify(question)
    assert study == dict(author=True, name=author, year="2020", topic="daily steps mortality")
    assert named_studies.query(PUBMED, NCBI, [study["topic"], author], study) == (
        f"({author}[au] AND daily steps mortality AND 2020[dp]) AND hasabstract"
    )


@pytest.mark.parametrize(
    "question",
    [
        "Compare the 2018 Rice systematic review of asthma with the 2019 Li study.",
        "2018 The meta-analysis of asthma",
        "2019 Smith meta-analysis of asthma or not",
        "2018 Jones pooled analysis of my personal data",
    ],
)
def test_review_avoids_ambiguous_or_private_topics(question):
    assert named_studies.identify(question) is None


def test_held_comparison_qualifies_uncited_absence_claims_only():
    keep = (
        "The retained records report 7,000 versus 2,000 steps. "
        "No retained review reports mortality. "
        "No retained record reports 7,000 versus 2,000 steps [1]."
    )
    turn = SimpleNamespace(
        plan={"contrastHolds": [1]},
        sources=[{}],
        searches=[{"citations": [1]}],
        question="What do pooled analyses report for 7000 versus 2000 steps?",
        answer=(
            "**The retained records do not report a 7,000 versus 2,000 contrast.**\n"
            "Search limitation: No retained record reports the 7000 vs 2000 contrast.\n" + keep
        ),
    )
    fixed = discovery.ground_search_limit(turn)
    assert "The unflagged retained records" in fixed and "No unflagged retained record" in fixed
    assert fixed.endswith(keep)
    turn.plan.clear()
    assert discovery.ground_search_limit(turn) == turn.answer


def test_saved_and_repeated_records_do_not_inflate_followup_yield():
    turn = SimpleNamespace(
        plan={"savedComparators": [5]},
        sources=[{}] * 5,
        searches=[{"citations": [1, 2]}, {"citations": [2, 3, 4, 4]}, {"failure": "timeout"}],
        answer=(
            "Result [1].\n\n**Search limitation:** Abstracts only. The second-round search added no new records, so the comparison rests on these few records. Eligibility remains unclear.\n"
            "Search limitation: The search found no eligible trials [2].\n"
            "**Next question:** Is follow-up available?"
        ),
    )
    assert discovery.search_scope(turn) == {
        "retainedByFirstAppearance": [2, 2, 0],
        "failed": 1,
        "reusedWithoutLookup": 1,
    }
    text = discovery.ground_search_limit(turn)
    turn.answer = "**Limitations:** Only the abstracts of 5 retrieved records were checked. Full text unavailable."
    corrected = discovery.ground_search_limit(turn)
    assert "4 distinct records" in corrected and corrected.endswith("Full text unavailable.")
    turn.answer = "Search limitation: Only three records were retained, and none provides the primary trial's estimate."
    corrected = discovery.ground_search_limit(turn)
    assert "4 distinct records" in corrected
    assert corrected.endswith(
        "None of the available excerpts provides the primary trial's estimate."
    )
    turn.answer = "Search limitation: Three records were retained in the systematic review."
    assert discovery.ground_search_limit(turn) == turn.answer
    turn.answer = "Search limitations: The search found no records for a subgroup."
    assert discovery.ground_search_limit(turn) == turn.answer
    assert "no new records" not in text
    assert (
        "Abstracts only. This round retained 4 distinct records, including 2 first seen in follow-up searches."
        in text
    )
    assert "Search failures · 1." in text
    assert "Earlier records reused without a fresh lookup · 1." in text
    assert text.endswith(
        "Eligibility remains unclear.\nSearch limitation: The search found no eligible trials [2].\n**Next question:** Is follow-up available?"
    )
