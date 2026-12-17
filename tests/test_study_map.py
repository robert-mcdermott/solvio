from types import SimpleNamespace

import pytest

from benchmarks import relevance
from solvio import discovery, study_map
from solvio.sources import PUBMED, TRIALS


def paper(n, text):
    return {"kind": PUBMED, "key": f"PMID {n}", "excerpt": text}


def test_comparison_keeps_section_boundaries_and_provenance():
    methods = "We enrolled adults with stroke."
    result = "Mobility scores were unchanged at week 6."
    excerpt = f"METHODS: {methods} RESULTS: Participants completed surveys. {result} CONCLUSIONS: More research is needed. LIMITATIONS: Small sample size."
    rows = [
        paper(1, excerpt + " NCT12345678."),
        paper(2, "Registration NCT12345678. No structured results."),
        paper(3, excerpt) | {"publicationAlerts": [{"kind": "concern"}]},
        paper(4, excerpt) | {"kind": TRIALS},
    ]
    index = study_map.build(rows, ["stroke", "mobility"])
    a, b = index["papers"]
    assert a["sections"] == {
        "methods": methods,
        "results": result,
        "limitations": "Small sample size.",
    }
    assert not a["missing"]
    assert b["missing"] == ["stroke", "mobility"] and not b["sections"]
    assert index["possibleOverlap"] == [[1, 2]]
    hints = study_map.guide(index)["studyMap"]
    assert hints["papers"][0]["sections"] == ["methods", "results", "limitations"]
    assert result not in str(hints)


def test_acronym_and_truncation():
    index = study_map.build(
        [
            paper(1, "A sprint performance assessment."),
            paper(2, "RESULTS: An incomplete estimate…") | {"authors": "SPRINT Investigators"},
            paper(3, "SPRINTER study results."),
        ],
        ["blood pressure", "SPRINT"],
        {"name": "SPRINT"},
    )
    assert index["missingAcronym"] == [1, 3]
    assert index["papers"] == [{"number": 2, "missing": ["blood pressure"], "sections": {}}]


def test_relevance_scores_join_only_after_ranking():
    rows = [
        {"pmid": str(i), "title": "Topic" if i == 7 else "Other", "abstractText": "Evidence."}
        for i in range(1, 9)
    ]
    labels = {str(i): int(i == 7) for i in range(1, 9)}
    score, comparison = relevance.score(rows, ["topic"], labels)
    assert score["provider"] == 0 and score["solvio"] == 1 and score["advanced"] == 1
    assert comparison["promoted"] == ["7"] and not comparison["missed"]
    inverted = {k: 1 - v for k, v in labels.items()}
    other, second = relevance.score(rows, ["topic"], inverted)
    assert comparison["ranked"] == second["ranked"]
    assert len(second["falseMatches"]) == 1 and len(second["missed"]) == 2
    assert other["solvio"] == 5
    with pytest.raises(ValueError):
        relevance.score(rows, ["topic"], {"1": 0})
    with pytest.raises(ValueError):
        relevance.score(rows + rows[:1], ["topic"], labels)
    with pytest.raises(ValueError):
        relevance.judgments(b"unexpected revision")


def test_primary_results_preserve_abbreviations_and_comparator():
    result = "The primary outcome occurred in 10% of U.S. adults vs. 8% of controls."
    text = f"RESULTS: Participants reported sleep changes. {result} CONCLUSIONS: We advise replication."
    assert study_map.passages(text, {"sleep"}) == {"results": result}


def test_named_trial_does_not_follow_ordinary_word_matches():
    turn = SimpleNamespace(
        plan={"namedStudy": {"name": "SPRINT"}, "discovery": {}},
        sources=[
            paper(1, "During the final sprint the heart rate increased.") | {"title": "Training"},
            paper(2, "The follow-up was completed.") | {"title": "SPRINT study"},
            paper(3, "SPRINT") | {"title": "Review", "publicationAlerts": [{"kind": "correction"}]},
        ],
    )
    assert list(discovery.records(turn)) == [2]
