"""Bound the comparison to individually supported, source-matched results."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from benchmarks import conclusion_readers
from solvio import claim_audit, discovery, study_findings
from solvio import investigation_report as report
from solvio.sources import PUBMED

FIRST = "Overall survival hazard ratio with intensive treatment, 1.11 (95% confidence interval [CI], 1.02 to 1.22)."
SECOND = "Overall survival hazard ratio was 0.92 (95% CI 0.81 to 1.10)."


def paper(n, excerpt):
    return dict(
        kind=PUBMED,
        key=f"PMID {n}",
        title=f"Article {n}",
        excerpt=excerpt,
        type="Randomized Controlled Trial",
    )


def turn():
    sources = [paper(1, FIRST), paper(2, SECOND)]
    plan = dict(
        multiStep=True,
        claimVersion=3,
        studyFindings=dict(
            papers=[dict(source=1, results=[FIRST]), dict(source=2, results=[SECOND])]
        ),
    )
    answer = "Overall survival HR was 1.11 (95% CI 1.02 to 1.22) [1].\nOverall survival HR was 0.92 (95% CI 0.81 to 1.10) [2]."
    review = [
        dict(c, verdict="support", quote=s["excerpt"])
        for c, s in zip(claim_audit.pairs(answer), sources, strict=True)
    ]
    return dict(status="complete", sources=sources, answer=answer, plan=plan, review=review)


def test_includes_independent_ratios_with_explicit_labels():
    run = turn()
    claim_audit.attach(run)
    (group,) = run["claimAudit"]["ratioComparisons"]
    assert group["measure"] == "hazard ratio"
    assert group["items"][0]["text"] == FIRST
    assert [row["range"] for row in group["items"]] == [
        "above 1 throughout",
        "below, at and above 1",
    ]
    assert "Opposite point estimates alone" in group["summary"]
    assert "opposite sides" in group["summary"] and "1 of 2" in group["summary"]
    assert not conclusion_readers.measures("hazard ratio for 12 patients was 0.80")
    assert not conclusion_readers.measures("hazard ratio with treatment after 0.80")


@pytest.mark.parametrize(
    "failure",
    [
        "different CI",
        "point",
        "alert",
        "overlap",
        "claim",
        "level",
        "quote",
        "clipped",
        "missing",
        "lead",
        "warning",
        "conflict",
        "different measure",
    ],
)
def test_blocks_unverified_or_noncomparable_estimates(failure):
    run = turn()
    check = run["review"][1]
    if failure in ("different CI", "point", "level", "different measure"):
        original, replacement = {
            "different CI": ("0.81", "0.80"),
            "point": ("0.92", "0.93"),
            "level": ("95%", "90%"),
            "different measure": ("HR", "RR"),
        }[failure]
        run["answer"] = run["answer"].replace(
            check["claim"], check["claim"].replace(original, replacement)
        )
        check["claim"] = check["claim"].replace(original, replacement)
    elif failure == "alert":
        run["sources"][1]["publicationAlerts"] = [dict(kind="correction")]
    elif failure == "overlap":
        for s in run["sources"]:
            s["doi"] = "10.1234/same"
    elif failure == "claim":
        check["verdict"] = "unclear"
    elif failure == "quote":
        check["quote"] = FIRST
    elif failure == "clipped":
        run["sources"][1]["excerpt"] = "Planned: " + SECOND
    elif failure == "missing":
        run["plan"]["studyFindings"]["papers"].pop()
    elif failure == "lead":
        run["plan"]["secondReading"] = dict(holdLead=True, status="inspect", passages=[])
    elif failure == "warning":
        check["interpretationChecks"] = ["Verify"]
    else:
        check["verdict"] = "conflict"
    claim_audit.attach(run)
    assert "ratioComparisons" not in run["claimAudit"]


def test_third_round_reuses_only_cited_extractions_and_respects_exclusions():
    prior = SimpleNamespace(
        sources=[paper(n, FIRST) for n in range(1, 5)],
        searches=[{"citations": [1, 2]}],
        review=[{"source": n} for n in (2, 1, 3)],
        plan={
            "savedComparators": [3, 4],
            "studyFindings": {"papers": [dict(source=n, results=[FIRST]) for n in range(1, 5)]},
        },
    )

    def keys():
        return [s["key"] for s in discovery.comparison_scope(prior)["papers"]]

    assert keys() == ["PMID 2", "PMID 3"]
    prior.searches[0]["excludedPmids"] = ["3"]
    assert keys() == ["PMID 2", "PMID 1"]
    prior.searches[0].clear()
    prior.plan["studyFindings"]["papers"][2]["results"] = []
    assert not keys()


@pytest.mark.asyncio
async def test_recovery_retains_space_for_approved_comparator(monkeypatch):
    async def answer(prompt, data, *args, **kwargs):
        assert list(data["papers"]) == [1, 4]
        return {}

    monkeypatch.setattr(study_findings.orchestrator, "ask", answer)
    result = {"skipped": [1, 2, 3, 4], "papers": []}
    sources = [paper(n, FIRST) for n in range(1, 5)]
    await study_findings.recover("Compare", sources, None, result, comparators=[sources[-1]])
    assert result["recovery"]["attempted"] == [1, 4]


def test_report_requires_consensus_and_remaps_round_local_sources():
    run = turn()
    checks = run["review"]
    r = dict(run, assessments=[dict(checks=checks), dict(checks=deepcopy(checks))])

    def rows():
        return list(
            report.agreed_ratios(
                r, report.audit_round(r), {1: 2, 2: 1}, [{"flags": set()}, {"flags": set()}]
            )
        )

    assert [item["source"] for item in rows()] == [2, 1]
    checks[0]["verdict"] = "unclear"
    assert [item["source"] for item in rows()] == [1]


def test_final_answer_must_cite_every_primary_interval():
    values = dict.fromkeys(("1", "2", "3"), True)
    reviews = [dict.fromkeys(conclusion_readers.AXES, "pass")] * 2
    assert conclusion_readers.score(values, reviews, final=values)["passed"]
    assert not conclusion_readers.score(values, reviews, final={"1": True})["passed"]
    assert not conclusion_readers.score(values, reviews, final={**values, "3": False})["passed"]


def test_outcomes_cannot_be_combined_by_measure_alone():
    run = turn()
    check = run["review"][1]
    run["answer"] = run["answer"].replace(
        check["claim"], check["claim"].replace("Overall survival", "All-cause mortality")
    )
    check["claim"] = check["claim"].replace("Overall survival", "All-cause mortality")
    claim_audit.attach(run)
    assert "ratioComparisons" not in run["claimAudit"]


def test_investigate_death_counts_with_a_compound_endpoint_sentence():
    from solvio import ratio_signals

    a = "In total 22 participants in one group died, compared with 16 participants in the other (HR 1.25, 95% CI 1.01 to 1.59)."
    b = "There were no differences in stroke (HR 1.05, 95% CI 0.88 to 1.41) or death from any cause (hazard ratio with intensive control, 0.90, 95% CI 0.73 to 1.17)."
    records = [(1, 1, paper(1, a)), (2, 2, paper(2, b))]
    assert not list(ratio_signals.pairs(records))
    (signal,) = ratio_signals.pairs(records, endpoints=True)
    assert signal[-2:] == (a, b)
    assert "0.90" in signal[6] and "1.05" not in signal[6]
    assert "Verify cause" in signal[6]
    for wrong in [
        b + " " + b,
        b.replace("any cause", "stroke"),
        b.replace("95%", "90%"),
        "Planned " + b,
    ]:
        assert not ratio_signals.death_lead(wrong)


def test_qualified_estimate_recovery_is_versioned_and_does_not_promote_the_draft():
    run = turn()
    check = run["review"][0]
    check.update(verdict="unclear", quote="", candidateQuote=FIRST)
    run["plan"]["secondReading"] = dict(
        status="inspect", passages=[dict(source=1, text=FIRST, result=True)]
    )
    r = dict(run, assessments=[dict(checks=run["review"])])
    assert not report.audit_round(r)[0].get("recoveredEstimates")
    current = report.audit_round(r, qualified=True)[0]
    assert current["recoveredEstimates"][0]["text"] == FIRST
    assert current["rows"][0]["status"] == "unclear"
    assert not current.get("ratioComparisons")
