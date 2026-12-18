from types import SimpleNamespace

import pytest

from solvio import conclusion_audit, orchestrator
from solvio import conclusion_revision as revision

RESULT = "Mortality was higher with treatment (hazard ratio, 1.22; 95% CI, 1.01 to 1.46)."
ORIGINAL = "The primary outcome was similar [1]."


def evidence():
    return dict(
        draft=ORIGINAL,
        supported=[dict(source=1, claim=ORIGINAL)],
        papers={2: {4: RESULT}},
        missed=[dict(source=2, text=RESULT)],
        limit=1,
        held=[3],
        additionalDetails=[],
    )


def test_exact_interval_requires_an_intact_supported_answer():
    data = evidence()
    assert revision.exact_repair(data) == f"{ORIGINAL}\n\n“{RESULT}” [2]\n\n{revision.HOLD}"
    data["draft"] += " More claims."
    assert revision.exact_repair(data) is None


@pytest.mark.parametrize(
    "row",
    [
        [3, RESULT],
        [True, RESULT],
        [2, RESULT + " Another result."],
        [2, "See this source [1]."],
        [2, "Visit https://example.org."],
        [2, "Evidence.\nMore evidence."],
    ],
)
def test_candidate_is_a_single_statement_bound_to_eligible_evidence(row):
    with pytest.raises(ValueError):
        revision.candidate({"statements": [row]}, evidence())


def test_previous_support_must_survive_on_same_source():
    before = [dict(claim=ORIGINAL, source=1, verdict="support")]
    assert revision.retained(before, before)
    assert not revision.retained(before, [dict(before[0], source=2)])
    assert not revision.retained(before, [dict(before[0], verdict="unclear")])


@pytest.mark.parametrize("status", ["running", "stopped", "failed"])
def test_hidden_checkpoint_cannot_expose_private_draft(status):
    row = dict(
        status=status,
        answer=ORIGINAL,
        review=[{"claim": ORIGINAL}],
        plan=dict(
            queries=[dict(reviseConclusion=True)],
            synthesisSaved=True,
            secondReading={},
            revision={},
            coverage={},
            conclusionAudit={},
        ),
    )
    conclusion_audit.withhold_draft(row)
    assert not row["answer"] and not row["review"]
    assert set(row["plan"]) == {"queries", "synthesisSaved"}


def test_approval_binds_reviewer_without_discovery():
    turn = SimpleNamespace(
        pk=1,
        question="Compare two studies",
        reviewer={"route": "default"},
        plan=dict(queries=[dict(reviseConclusion=True)], policy="fixed"),
    )
    initial = orchestrator.approval_id(turn)
    turn.reviewer["route"] = "other"
    assert orchestrator.approval_id(turn) != initial


@pytest.mark.parametrize("expression", ["P<0.001", "P > .05", "eGFR below a threshold of <10"])
def test_numeric_comparisons_preserved(expression):
    text = f"The primary analysis reported {expression}."
    assert expression in revision.candidate({"statements": [[2, text]]}, evidence())
    with pytest.raises(ValueError):
        revision.candidate({"statements": [[2, text + "<br> More."]]}, evidence())


def test_selected_passage_alone_does_not_supply_a_requested_interval():
    reading = {"passages": [dict(source=1, result=True, text=RESULT)]}
    plan = dict(studyFindings={"papers": [dict(source=1, results=[RESULT])]}, conclusionAudit={})
    check = dict(claim="Mortality was higher [1].", source=1, verdict="support", quote=RESULT)
    assert revision.leads(plan, reading, [check], "Give the hazard ratio and CI.")
    assert not revision.leads(plan, reading, [check], "Summarize the study.")
    assert not revision.leads(plan, reading, [dict(check, claim=RESULT)], "Give the hazard ratio.")
    assert not revision.leads(
        plan, reading, [dict(check, verdict="conflict")], "Give the hazard ratio."
    )


def comparison_case():
    from solvio.sources import PUBMED

    texts = [
        "The primary outcome was less frequent (HR 0.82, 95% CI 0.70 to 0.94).",
        "The primary outcome was more frequent (HR 1.13, 95% CI 0.91 to 1.42).",
    ]
    sources = [
        dict(kind=PUBMED, key=f"PMID {n}", excerpt=f"We enrolled {n}00 patients. " + text)
        for n, text in enumerate(texts, 1)
    ]
    reading = dict(
        passages=[dict(source=n, result=True, text=text) for n, text in enumerate(texts, 1)]
    )
    checks = [
        dict(source=n, verdict="support", quote=text, claim=text[:-1] + f" [{n}].")
        for n, text in enumerate(texts, 1)
    ]
    findings = dict(
        papers=[
            dict(source=1, context="We enrolled 100 patients."),
            dict(source=2, context="We enrolled 999 patients."),
        ]
    )
    return dict(
        question="Compare the primary outcome hazard ratios.",
        sources=sources,
        reading=reading,
        checks=checks,
        findings=findings,
    )


@pytest.mark.parametrize(
    "matches",
    [[[1, 2]], [[1, 2], [1, 2]], [[1, 4], [2, 2]], [[1, 1], [2, 4]], [[True, 2], [2, 4]], None],
)
def test_review_requires_independent_exact_matches_and_replay(matches):
    from solvio import investigation_report, ratio_comparison

    case = comparison_case()
    group = ratio_comparison.comparison(**case)
    assert "opposite sides" in group["summary"]
    assert group["items"][0]["context"] and group["items"][1]["context"] is None
    proof = dict(matches=[[2, 4], [1, 2]])
    plan = dict(
        secondReading=case["reading"],
        studyFindings=case["findings"],
        revision=dict(comparison=group),
        conclusionAudit=proof,
    )
    r = dict(
        plan=plan,
        sources=case["sources"],
        question=case["question"],
        assessments=[dict(checks=case["checks"])],
    )

    def report():
        return investigation_report.verified_comparison(
            r, {1: 1, 2: 2}, [dict(flags=[]), dict(flags=[])]
        )

    assert "opposite sides" in " ".join(report())
    proof["matches"] = matches
    with pytest.raises(ValueError):
        report()
    proof["matches"] = [[2, 4], [1, 2]]
    group["items"][0]["low"] = "0.10"
    with pytest.raises(ValueError):
        report()


@pytest.mark.parametrize(
    "problem", ["wrong_interval", "alert", "duplicate", "outcome", "measure", "multiple", "unclear"]
)
def test_no_derived_contrast_from_unsafe_pairs(problem):
    from solvio import ratio_comparison

    case = comparison_case()
    check = case["checks"][1]
    if problem == "wrong_interval":
        check["claim"] = check["claim"].replace("1.42", "1.43")
    elif problem == "alert":
        case["sources"][0]["publicationAlerts"] = [dict(kind="correction")]
    elif problem == "duplicate":
        case["sources"][1]["key"] = case["sources"][0]["key"]
    elif problem == "outcome":
        check["claim"] = check["claim"].replace("primary outcome", "overall survival")
    elif problem == "measure":
        check["claim"] = check["claim"].replace("HR", "RR")
    elif problem == "multiple":
        check["claim"] += " HR 1.01 (95% CI 0.95 to 1.10)."
    else:
        check["verdict"] = "unclear"
    assert ratio_comparison.comparison(**case) is None


def test_wrong_endpoint_in_multi_result_sentence_blocks_comparison():
    from solvio import ratio_comparison

    case = comparison_case()
    text = (
        "The primary outcome (HR 0.82, 95% CI 0.70 to 0.94) and death from any cause "
        "(HR 1.32, 95% CI 1.03 to 1.60) were assessed."
    )
    case["reading"]["passages"][0]["text"] = text
    case["checks"][0].update(
        quote=text, claim="Death from any cause HR 0.82 (95% CI 0.70 to 0.94) [1]."
    )
    case["sources"][0]["excerpt"] = text
    assert ratio_comparison.comparison(**case) is None


def test_three_study_comparison_requires_every_passage_and_preserves_late_alert():
    from solvio import investigation_report, ratio_comparison

    case = comparison_case()
    text = "The primary outcome had HR 1.00 (95% CI 0.93 to 1.07)."
    case["sources"].append(dict(case["sources"][0], key="PMID 3", excerpt=text))
    case["reading"]["passages"].append(dict(source=3, result=True, text=text))
    case["checks"].append(dict(source=3, verdict="support", quote=text, claim=text[:-1] + " [3]."))
    group = ratio_comparison.comparison(**case)
    assert len(group["items"]) == 3 and "2 of 3" in group["summary"]
    proof = dict(matches=[[1, 2], [2, 4], [3, 5]])
    r = dict(
        question=case["question"],
        sources=case["sources"],
        assessments=[dict(checks=case["checks"])],
        plan=dict(
            secondReading=case["reading"],
            studyFindings=case["findings"],
            revision=dict(comparison=group),
            conclusionAudit=proof,
        ),
    )
    entries = [dict(flags=[]), dict(flags=[]), dict(flags=["correction"])]
    withheld = investigation_report.verified_comparison(r, {1: 1, 2: 2, 3: 3}, entries)
    assert len(withheld) == 1 and "withheld" in withheld[0]
    proof["matches"].pop()
    with pytest.raises(ValueError):
        investigation_report.verified_comparison(r, {1: 1, 2: 2, 3: 3}, entries)
