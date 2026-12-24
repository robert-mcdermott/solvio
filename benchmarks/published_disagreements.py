"""Replay original NCBI abstracts. Fetch commands and interpretation in investigation-evaluation.md."""

from pathlib import Path

import pytest

from solvio import estimate_evidence as evidence
from solvio import ncbi, study_comparability
from solvio.estimate_reconciliation import propose
from solvio.publications import publication_alerts
from solvio.sources import PUBMED

IDS = "23280227 27423262 8672166 12117397 27283142".split()


@pytest.fixture(scope="module")
def papers():
    path = Path("output/validation/reconciliation-published.xml")
    if not path.exists():
        pytest.skip("Fetch the public EFetch XML first")
    records = ncbi.articles(path.read_bytes(), IDS, strict=True)
    return {
        r["pmid"]: dict(
            key="PMID " + r["pmid"],
            kind=PUBMED,
            title=r["title"],
            excerpt=r["abstractText"],
            publicationAlerts=publication_alerts(r),
            doi=r["doi"],
        )
        for r in records
    }


def review(terms, articles, estimate, bounds):
    # A manually specified comparison anchor. No individual records were reconstructed.
    ref = dict(
        publicTerms=terms,
        observation=dict(analysis="Benchmark anchor", detail=""),
        quantitative=dict(
            terms=terms,
            estimate=estimate,
            bounds=bounds,
            measure="hazard ratio",
            coding=False,
            groups=[],
            notes=[],
            studyProfile=study_comparability.profile(terms, [], "", ""),
        ),
    )
    assert not propose(ref, articles, [])
    assert not evidence.compare(ref, terms, articles, [])
    return evidence.render(ref, articles, {}, [], lambda n: f"[{n}]", str)


def test_bmi_boundaries(papers):
    a, b = papers["23280227"], papers["27423262"]
    assert "0.94 (95% CI, 0.91-0.96) for overweight" in a["excerpt"]
    assert "1.20, 1.18-1.22 for BMI 27.5-<30.0" in b["excerpt"].replace("·", ".")
    assert evidence.side([0.91, 0.96], 1) == -evidence.side([1.18, 1.22], 1)
    report = review(["overweight", "mortality"], [a, b], 0.94, [0.91, 0.96])
    assert report.count("category boundaries and reference group") == 2


def test_hormone_therapy_design_and_correction(papers):
    a, b = papers["8672166"], papers["12117397"]
    assert "relative risk, 0.39" in a["excerpt"]
    assert "CHD, 1.29 (1.02-1.63)" in b["excerpt"]
    assert any(x["kind"] == "correction" for x in a["publicationAlerts"])
    assert list(evidence.eligible([a, b], [])) == [(2, b)]
    report = review(["progestin", "coronary heart disease"], [a, b], 0.8, [0.65, 0.98])
    assert "[2] · Several intervals" in report
    assert "[1]" not in report


def test_exposure_before_and_after_incident_disease(papers):
    article = papers["27283142"]
    assert "1.61;" in article["excerpt"] and "0.57;" in article["excerpt"]
    report = review(["obesity", "mortality"], [article], 1.61, [1.04, 2.49])
    assert "exposure timing before and after disease onset" in report
