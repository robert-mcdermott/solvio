"""Keep expansion inside the approved search and model budgets."""

import pytest

from benchmarks import conclusions, relevance, term_recall
from solvio import abstract_batches, evidence, ncbi, terminology, topic_screen
from solvio.sources import PUBMED, query_for


def test_variants_apply_only_to_whole_reviewed_concepts():
    terms = ["MRI", "older adults", "lung cancer"]
    search = terminology.expand(terms)
    assert search == [
        '(MRI OR "magnetic resonance imaging")',
        '(older adults OR "older people" OR "elderly")',
        "lung cancer",
    ]
    assert terminology.expand(["MRI contrast", "gene expression", "not MRI"]) == [
        "MRI contrast",
        "gene expression",
        "not MRI",
    ]
    assert "OR" not in query_for(PUBMED, terms, service=ncbi.NCBI)
    assert "GWAS" in terminology.expand(["genome-wide association study"])[0]
    assert "scRNA-seq" in terminology.expand(["single-cell RNA sequencing"])[0]


async def test_publication_preview_matches_dispatch_and_preserves_retry_and_dates(
    settings, monkeypatch
):
    settings.SEARCH_SERVICES = {PUBMED: ncbi.NCBI}
    terms = ["older adults", "MRI", "imaging"]
    plan = dict(
        topicScreen=True,
        terms=terms,
        sources=[PUBMED],
        publicationDates=["2024-06-01", "2025-06-01"],
        optionalTerm="imaging",
    )
    (preview,) = evidence.preview_search(plan, settings.SEARCH_SERVICES)
    seen = []

    async def run(self):
        seen.append(self.query)
        return 0, []

    monkeypatch.setattr(evidence.PublicSearch, "run", run)
    _ = [batch async for batch in evidence.collect(plan, {})]
    assert seen == [preview["query"], preview["retry"]]
    assert all(
        '"elderly"' in q
        and '"magnetic resonance imaging"' in q
        and q.endswith("2024/06/01:2025/06/01[dp]")
        for q in seen
    )
    assert " AND imaging)" not in seen[1]


def test_synonym_screen_keeps_literal_evidence_and_discloses_matches():
    rows = [
        dict(key="PMID 1", title="Unrelated", excerpt="A discussion about sleep."),
        dict(key="PMID 2", title="Sleep in elderly participants", excerpt="Measures."),
        dict(key="PMID 3", title="Other findings", excerpt="Study of sleep in older people."),
    ]
    terms = ["sleep", "older people"]
    _, ranked = topic_screen.rank(rows, terms, synonyms=True, prefer_literal=True)
    assert [r["pmid"] for r in ranked] == ["3", "2", "1"]
    assert ranked[1]["matchedVariants"] == ["elderly"]
    assert "matchedVariants" not in ranked[0]
    ranked[1]["citation"] = 2
    assert topic_screen.coverage({"topicScreen": [ranked[1]], "citations": [2]})[
        "termVariants"
    ] == {2: ["elderly"]}
    assert topic_screen.rank(rows, terms, synonyms=True)[1][0]["pmid"] == "2"


def test_adaptive_screening_stops_for_failures_or_diverse_results():
    direct = dict(fit="direct", signal="higher")
    context = dict(fit="context", signal="unclear")
    batch = [direct] * 8
    other = [context] * 8
    check = abstract_batches.expansion
    assert check([None, other, None]) is None
    assert check([batch, other]) is None
    assert check([batch, batch, batch]) is None
    assert check([other, other, other]) == "sparse"
    assert check([batch, other, other]) == "limited"
    assert check([batch, other, other, batch, batch]) == "limited"
    assert check([batch, [direct | dict(signal="null")] + other[1:], other]) is None
    assert check([batch, [direct | dict(signal="mixed")] + other[1:], other]) is None


def test_live_recall_keeps_unjudged_papers_separate():
    spec = {"terms": ["older adults", "test"]}
    results = {
        k: dict(query=q, count=2, ids=["12", "13"]) for k, q in term_recall.queries(spec).items()
    }
    assert term_recall.compare(spec, results, {"12": 1}, {"12": 0})["original"] == [2, 1, 1, 0]
    results["expanded"]["ids"] = ["12", "12"]
    with pytest.raises(ValueError):
        term_recall.compare(spec, results, {"12": 1}, {"12": 0})


def test_blind_case_sets_exclude_answers_and_score_errors():
    data = {
        str(n + 1): dict(
            QUESTION="Research question?",
            CONTEXTS=["Study excerpt."],
            LONG_ANSWER="HIDDEN",
            final_decision=label,
        )
        for n, label in enumerate(conclusions.LABELS * 2)
    }
    corpus, labels = conclusions.sample(data, 1)
    other, _ = conclusions.sample(data, 1, held_out=True)
    assert corpus.keys().isdisjoint(other)
    assert "HIDDEN" not in str(corpus)
    answers = {
        k: {"yes": "- **Yes** — observed [1]", "no": "", "maybe": "Not clear [2]"}[label]
        for k, label in labels.items()
    }
    run = dict(inputs=relevance.fingerprint(corpus), answers=answers)
    matrix, audit, packet = conclusions.evaluate(corpus, labels, run)
    assert matrix["yes"]["yes"] == matrix["no"]["failed"] == matrix["maybe"]["unparsed"] == 1
    assert sum(r["validReferences"] for r in audit.values()) == 1
    assert "expected" not in str(packet)
    saved = dict(inputs=run["inputs"], matrix=matrix, audit=audit)
    assert conclusions.replay(corpus, labels, saved) == (matrix, audit)
    audit[next(iter(labels))]["expected"] = "changed"
    with pytest.raises(ValueError, match="reference decision"):
        conclusions.replay(corpus, labels, saved)
    with pytest.raises(ValueError):
        conclusions.evaluate(other, labels, run)


def test_literal_audit_distinguishes_reported_from_calculated_percentages():
    papers = [
        {"excerpt": "Sensitivity was 0.71 in the study and participation was 53%."},
        {"excerpt": "In another cohort, 29% were missed."},
    ]
    answer = "“Sensitivity was 0.71 in the study” implies 29% missed with 53% participation [1]."
    result = conclusions.evidence_checks(answer, papers)
    assert result["validReferences"]
    assert result["exactQuotes"] == result["quotes"] == 1
    assert result["matchedPercentages"] == 1 and result["percentages"] == 2
    assert not conclusions.evidence_checks(answer.replace("[1]", "[3]"), papers)["validReferences"]
