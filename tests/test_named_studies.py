from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync

from solvio import (
    discovery,
    evidence,
    investigation_report,
    named_studies,
    orchestrator,
    ratio_signals,
)
from solvio.ncbi import NCBI
from solvio.sources import PUBMED

QUESTION = "What did the 2018 SAMPLE randomized trial report for blood pressure?"
LIMITS = {"priority": "conflicts", "review": False, "limit": 3}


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
