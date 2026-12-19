import json

import pytest

from benchmarks import followup_grading as grader
from solvio import named_studies
from solvio.management.report_benchmark import load_cases
from solvio.ncbi import NCBI
from solvio.sources import PUBMED


def test_public_cases_keep_year_intervention_or_condition_and_label():
    cases = load_cases(grader.QUESTIONS)
    key = json.loads(grader.KEY.read_bytes())
    assert set(key) == {uid for case in cases for uid in case["references"]}
    assert all(len(grader.estimates(r["effect"])) == 1 for r in key.values())
    queries = []
    for case in cases:
        for question in case["questions"]:
            study = named_studies.identify(question)
            queries.append(
                named_studies.query(PUBMED, NCBI, [study["topic"], study["name"]], study)
            )
    assert queries == [
        "(REDUCE-IT AND icosapent ethyl AND 2019[dp]) AND hasabstract",
        "(STRENGTH AND omega-3 fatty acids AND 2020[dp]) AND hasabstract",
        "(monarchE AND early breast cancer AND 2020[dp]) AND hasabstract",
        "(PALLAS AND early breast cancer AND 2022[dp]) AND hasabstract",
    ]


def test_followup_only_counts_new_retrieval_in_the_current_round():
    r = {
        "sources": [{"key": f"PMID {n}", "kind": PUBMED} for n in range(1, 5)],
        "searches": [{"citations": [1]}, {"citations": [1, 2, 3]}, {"failure": "timeout"}],
    }
    r["sources"][2]["publicationAlerts"] = [{"kind": "correction"}]
    assert grader.searches(r, ["1", "2", "3", "4"]) == {
        "initial": ["1"],
        "additional": ["2"],
        "followups": 2,
        "failures": ["timeout"],
    }


@pytest.mark.parametrize(
    "claim,exact,mismatch",
    [
        ("HR 0.96 (CI 0.81–1.14)", True, False),
        ("HR 0.96 (95% CI 0.81 to 1.14)", False, True),
        ("HR 0.96 (CI 0.81–1.15)", False, False),
        ("RR 0.96 (CI 0.81–1.14)", False, False),
    ],
)
def test_unlabelled_bounds_are_distinct_from_an_inferred_level(monkeypatch, claim, exact, mismatch):
    from solvio import investigation_report as report

    r = {
        "sources": [dict(kind=PUBMED, key="PMID 42")],
        "searches": [{"citations": [1]}],
        "plan": {"conclusionAudit": {"status": "pass"}},
        "answer": claim,
        "question": "What was the hazard ratio?",
    }
    rows = [dict(claim=claim, citations=[{"source": 1}], omitted=0)]
    monkeypatch.setattr(report, "audit_round", lambda r: [{"rows": rows}])
    monkeypatch.setattr(report, "claim_status", lambda *args: "unclear")

    def check():
        return grader.inspect(
            r, ["42"], {"42": {"effect": "HR 0.96 (CI 0.81 to 1.14)"}}, [], {1: 1}
        )

    result, packet = check()
    assert bool(result["exactInProse"]) == exact
    assert bool(result["levelMismatch"]) == mismatch
    assert result["acceptedInProse"] == []
    assert set(packet) == {"answer", "question", "records"}
    r["sources"][0]["key"] = "PMID 43"
    assert not check()[0]["exactInProse"]


def test_accurate_appendix_does_not_cancel_invented_confidence_level():
    row = dict(requested=["42"], exactInProse=["42"], levelMismatch=[])
    assert grader.numerical_gate([row]) == "pass"
    assert grader.numerical_gate([row | {"exactInProse": []}]) == "incomplete"
    assert grader.numerical_gate([row | {"levelMismatch": ["42"]}]) == "fail"


def test_interpretation_references_match_cases_and_record_opposite_directions():
    manifest, key = grader.SUITES["interpretation"]
    cases = load_cases(manifest)
    references = json.loads(key.read_bytes())
    assert set(references) == {uid for row in cases for uid in row["references"]}
    for case in cases:
        estimates = [grader.estimates(references[uid]["effect"]) for uid in case["references"]]
        assert all(len(values) == 1 for values in estimates)
        points = [next(iter(values))[0] for values in estimates]
        assert (min(points) < 1 < max(points)) == case["opposite"]
        for question in case["questions"]:
            study = named_studies.identify(question)
            assert study and not study["author"]
            assert named_studies.query(
                PUBMED, NCBI, [study["topic"], study["name"]], study
            ).endswith("AND hasabstract")


def test_journal_confidence_interval_abbreviation_precedes_bounds():
    expected = grader.estimates("HR 1.07 (95% CI 0.87 to 1.33)")
    assert expected
    assert (
        grader.estimates("hazard ratio, 1.07; 95% confidence interval [CI], 0.87 to 1.33; P=0.52")
        == expected
    )
    assert not grader.estimates(
        "HR 1.07 (95% confidence interval [CI] was missing). RR 0.87 to 1.33"
    )


def test_cohort_benchmark_keeps_its_reference_answers_separate():
    manifest, references = grader.SUITES["cohort"]
    cases = load_cases(manifest)
    key = json.loads(references.read_bytes())
    assert set(key) == {uid for c in cases for uid in c["references"]}
    assert len(key) == 4
    assert all(len(grader.estimates(row["effect"])) == 1 for row in key.values())
    for case in cases:
        assert len(case["questions"]) == len(case["references"]) == 2
        for question in case["questions"]:
            assert not any(uid in question or row["effect"] in question for uid, row in key.items())
            study = named_studies.identify(question)
            assert study["author"] and study["topic"].endswith(" mortality")


def test_public_investigations_use_public_author_year_and_review_subject_only():
    manifest, key = grader.SUITES["public"]
    cases = load_cases(manifest)
    references = json.loads(key.read_bytes())
    assert set(references) == {uid for row in cases for uid in row["references"]}
    queries = []
    for case in cases:
        for q in case["questions"]:
            assert not any(uid in q for uid in references)
            study = named_studies.identify(q)
            queries.append(
                named_studies.query(PUBMED, NCBI, [study["topic"], study["name"]], study)
            )
    assert queries == [
        "(Malik[au] AND sugar-sweetened beverages AND 2010[dp]) AND hasabstract",
        "(Imamura[au] AND sugar-sweetened beverages AND 2015[dp]) AND hasabstract",
        "(van Rheenen[au] AND faecal calprotectin AND 2010[dp]) AND hasabstract",
        "(Waugh[au] AND faecal calprotectin AND 2013[dp]) AND hasabstract",
    ]


def test_review_reader_includes_distractor_and_never_counts_uncited_or_flagged_targets(monkeypatch):
    from solvio import investigation_report as report

    r = {
        "question": "What was the specificity?",
        "answer": "Specificity was 97% [2].",
        "plan": {},
        "sources": [dict(kind=PUBMED, key=f"PMID {i}") for i in range(1, 5)],
        "searches": [{"citations": [1, 2, 3, 4]}],
    }
    r["sources"][2]["publicationAlerts"] = [{"kind": "correction"}]
    monkeypatch.setattr(
        report, "audit_round", lambda r: [{"rows": [{"citations": [{"source": 2}, {"source": 3}]}]}]
    )
    metrics, packet = grader.inspect_review(r, ["1", "3"], [], {})
    assert metrics["initial"] == ["1"]
    assert metrics["cited"] == []
    assert set(packet["records"]) == {1, 2, 3}


@pytest.mark.parametrize("suite", ["open", "design", "update"])
def test_open_cases_exclude_bibliographic_hints(suite):
    manifest, references = grader.SUITES[suite]
    key = json.loads(references.read_bytes())
    cases = load_cases(manifest)
    assert {uid for c in cases for uid in c["references"]} == set(key)
    for case in cases:
        for question in case["questions"]:
            assert not named_studies.identify(question)
            assert not named_studies.YEAR.search(question)
            assert not any(uid in question for uid in key)
            assert not any(
                hint in question.lower()
                for hint in (
                    "pmid",
                    "doi",
                    "paluch",
                    "ding ",
                    "arbyn",
                    "costa",
                    "yeo ",
                    "lin ",
                    "jolliffe",
                    "achieve",
                )
            )
