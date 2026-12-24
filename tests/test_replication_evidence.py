from types import SimpleNamespace

from solvio import replication_evidence as literature
from solvio.sources import PUBMED

POSITIVE = "Calibration improved after updating the risk model in a new cohort."
NULL = "Calibration was similar in both validation cohorts."


def paper(n, text, **extra):
    return dict(kind=PUBMED, key=f"PMID {n}", title="Risk prediction", excerpt=text, **extra)


def test_context_is_source_bound_and_includes_null_findings():
    records = [
        paper(1, POSITIVE),
        paper(2, NULL),
        paper(3, "Case mix differed between the two external samples."),
    ]
    ref = {
        "replication": {
            "hypotheses": [
                dict(kind="calibration", status="Inconclusive", note="Calibration check."),
                dict(kind="missing", status="Unavailable", note="Small sample."),
            ],
            "methods": "Independent validation.",
        },
        "observation": {"detail": "A locked analysis."},
    }
    assert literature.next_kind(ref, records, set()) == "missing"
    assert literature.next_kind(ref, records, {"missing"}) == "calibration"
    turn = SimpleNamespace(plan={"findingRef": ref}, sources=records, searches=[])
    text = literature.answer(turn, {"PMID 1": {"result": "Invented calibration improved."}})
    assert POSITIVE in text and NULL in text and "Invented" not in text
    assert "[1]" in text and "[2]" in text and "Literature only" in text
    assert "Missing measurements · Unavailable" in text and "remains open" in text
    assert "Inconclusive in D" in text


def test_passages_reject_flagged_conflicting_unrelated_and_speculative_records():
    records = [
        paper(1, POSITIVE, publicationAlerts=[dict(kind="concern")]),
        paper(2, POSITIVE, doi="10.1234/abc"),
        paper(3, NULL, doi="10.1234/abc"),
        paper(4, "Calibration might have improved with more training data."),
        paper(5, "Calibration was assessed during model training."),
        paper(6, POSITIVE),
        paper(7, NULL),
        paper(8, "Calibration improved following the update [123]."),
        paper(9, POSITIVE),
    ]
    records[-1]["title"] = "Technical study"
    records[-1]["excerpt"] = "Calibration improved after updating the laboratory equipment."
    excluded = literature.withheld(
        [
            dict(
                excludedPmids=["6"],
                topicScreen=[dict(pmid="7", flagged=False, screen={"fit": "unrelated"})],
            )
        ]
    )
    assert not any(literature.passages(records, {}, excluded).values())
