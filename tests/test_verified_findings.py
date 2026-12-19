"""A verified conclusion must survive reconstruction from the saved examination trail."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from solvio import (
    agent,
    claim_audit,
    claim_parts,
    conclusion_check,
    investigation_report,
    terminology,
)
from solvio.sources import PUBMED
from solvio.verified_findings import comparison_limit, interval_note

RESULT = "The mortality hazard ratio was 0.94 (95% CI 0.80 to 1.10)."
OTHER = "The intervention improved sleep."


def trial(text=RESULT, *, result=RESULT):
    answer = text[:-1] + " [1]."
    source = dict(kind=PUBMED, title="Trial", key="PMID 22", excerpt=result + " " + OTHER)
    papers = conclusion_check.packet("", [source], comparisons=True)["papers"]
    parts = claim_parts.split(answer, 3)
    evidence = {str(i): [[[1, i]], []] for i in range(1, len(parts) + 1)}
    claims = claim_parts.bind(parts, evidence, papers)
    plan = dict(
        multiStep=True,
        claimVersion=3,
        conclusionVersion=2,
        conclusionAudit=dict(status="checked", claims=claims, issues=[], passageAgreement=True),
        studyFindings=dict(papers=[dict(source=1, results=[result])]),
        secondReading=dict(status="inspect", passages=[dict(source=1, text=result, result=True)]),
    )
    check = dict(claim=answer, source=1, verdict="support", quote=result)
    return dict(
        answer=answer, plan=plan, sources=[source], assessments=[dict(id="one", checks=[check])]
    )


def lead(r, flags=()):
    return investigation_report.checked_round(r, {1: 1}, [dict(flags=flags)])


def test_chat_and_report_recompute_same_conclusion_without_display_annotations():
    r = trial()
    expected = lead(r)
    turn = dict(**deepcopy(r), status="complete", review=r["assessments"][0]["checks"])
    claim_audit.attach(turn)
    assert turn["checkedConclusion"] == expected
    assert not expected["partial"]
    assert "includes 1" in expected["items"][0]["note"]
    assert expected["items"][0]["text"] == RESULT
    assert interval_note(RESULT, [RESULT.replace("1.10", "1.20")]) == ""
    assert not lead(r, ["correction"])
    r["assessments"].append(deepcopy(r["assessments"][0]))
    r["assessments"][-1]["checks"][0].update(verdict="unclear", quote="")
    assert not lead(r)


def test_dont_promote_a_compound_claim_on_one_checked_passage():
    r = trial(RESULT[:-1] + " and improved sleep.")
    assert len(r["plan"]["conclusionAudit"]["claims"]) == 2
    assert not lead(r)
    r["assessments"][0]["checks"][0].update(
        quote=RESULT + " […] " + OTHER, passages=[RESULT, OTHER]
    )
    assert not lead(r)
    r["plan"]["studyFindings"]["papers"][0]["results"].append(OTHER)
    assert lead(r)["items"][0]["claims"] == [1, 2]


def test_withhold_on_opposition_changed_evidence_or_missing_agreement():
    r = trial()
    r["plan"]["secondReading"]["status"] = "disagree"
    assert not lead(r)
    r["plan"]["secondReading"]["status"] = "inspect"
    r["plan"]["secondReading"]["holdLead"] = True
    assert not lead(r)
    r["plan"]["secondReading"]["holdLead"] = False
    part = r["plan"]["conclusionAudit"]["claims"][0]
    part["opposing"] = [dict(source=1, passage=2, text=OTHER)]
    assert not lead(r)
    part["supporting"][0]["text"] = OTHER
    with pytest.raises(ValueError, match="Changed claim evidence"):
        lead(r)


def test_recover_only_source_sentence_while_question_stays_open():
    r = trial("Over 15 years, the mortality hazard ratio was 0.94 (95% CI 0.80 to 1.10).")
    check = r["assessments"][0]["checks"][0]
    check.update(verdict="unclear", quote="", candidateQuote=RESULT, quantityChecks=["Check 15"])
    r["plan"]["conclusionAudit"]["requests"] = [
        dict(text="At 15 years?", status="answered", claims=[1])
    ]
    summary = lead(r)
    assert summary["partial"] and summary["gaps"] == ["At 15 years?"]
    assert RESULT in summary["items"][0]["text"] and "15" not in str(summary["items"])
    assert check["verdict"] == "unclear"
    prior = SimpleNamespace(**r, review=[check])
    assert RESULT not in agent.prior_answer(prior, [])
    context = agent.prior_answer(prior, r["sources"])
    assert RESULT in context and "15 years" not in context and "withheld" in context
    r["plan"]["conclusionVersion"] = 1
    assert not lead(r)
    r["plan"]["conclusionVersion"] = 2
    r["plan"]["secondReading"]["passages"] = []
    assert not lead(r)
    del r["plan"]["conclusionVersion"]
    assert not investigation_report.checked_conclusions([r], [{1: 1}], [])


def test_limit_comparison_only_for_different_measures_across_papers():
    first = dict(source=1, text=RESULT)
    second = dict(source=2, text="At ten years the relative rate was 0.80.")
    assert "directly" in comparison_limit([first, second])
    assert comparison_limit([first, dict(second, source=1)]) == ""
    assert comparison_limit([first, dict(first, source=2)]) == ""


def test_preserve_collective_study_name_in_screened_queries_only():
    assert terminology.expand(["Diabetes Prevention Program", "metformin"]) == [
        '"Diabetes Prevention Program"',
        "metformin",
    ]
    assert terminology.expand(["mortality cohort study"]) == ["mortality cohort study"]


def test_extension_keeps_original_name_and_one_followup_time_only():
    from solvio.discovery import followup_seed

    name = "Example Health Study"
    title = name + " Outcomes Study"
    parent = {"searches": [{"kind": PUBMED, "terms": [name, "walking speed"]}]}
    q = f"Compare the ten-year follow-up in the {title} with the original. At 10 years?"
    seed = followup_seed(q, parent)
    terms = seed["steps"][0]["terms"]
    assert terminology.expand(terms) == [f'"{title}"', '(ten-year OR "10-year")']
    assert not followup_seed(q + " At 15 years?", parent)
    assert not followup_seed(q.replace(name, "Other Trial"), parent)
    assert not followup_seed(q.replace("follow-up", "effects"), parent)
    parent["searches"].append(dict(kind=PUBMED, terms=terms))
    assert not followup_seed(q, parent)


@pytest.mark.parametrize("label", ["RR", "relative rate [RR]"])
@pytest.mark.parametrize("level", ["95% CI ", ""])
def test_only_quote_matching_bracketed_results(label, level):
    passage = f"Mortality was lower ({label} 0·82 [{level}0·71-0·97])."
    for estimate, valid in [
        ("RR 0.82 (95% CI 0.71 to 0.97)", True),
        ("HR 0.82 (95% CI 0.71 to 0.97)", False),
        ("RR 0.84 (95% CI 0.71 to 0.97)", False),
        ("RR 0.82 (95% CI 0.71 to 0.98)", False),
    ]:
        r = trial(f"Mortality at 20 years, {estimate}.", result=passage)
        r["plan"]["conclusionVersion"] = 3
        check = r["assessments"][0]["checks"][0]
        check.update(
            verdict="unclear", quote="", candidateQuote=passage, quantityChecks=["Check interval"]
        )
        if not valid:
            assert not lead(r)
            continue
        summary = lead(r)
        assert summary["partial"]
        item = summary["items"][0]
        assert passage in item["text"] and "20 years" not in item["text"]
        assert ("without a confidence level" in item["note"]) == (not level)
        assert ("95%" in item["text"]) == bool(level)
        check["interpretationChecks"] = ["Check direction"]
        assert not lead(r)


def test_retain_corrected_followup_for_notice_review_without_using_it_as_evidence():
    from solvio import abstract_batches, corrections, topic_screen

    title = "Example Health Study Outcomes Trial"
    papers = [
        dict(kind=PUBMED, title=f"Other analysis {n}", key=f"PMID {n}", excerpt=RESULT)
        for n in range(1, 7)
    ]
    paper = dict(
        kind=PUBMED,
        title=f"10-year follow-up in the {title}",
        key="PMID 7",
        excerpt=RESULT,
        publicationAlerts=[dict(kind="correction")],
    )
    papers.append(paper)
    ranked, info = topic_screen.rank(papers, [title, "ten-year"], synonyms=True)
    assert paper not in ranked[:6]
    held = abstract_batches.held_study(ranked, info, [])
    chosen = abstract_batches.keep_hold(ranked[:6], held)
    assert len(chosen) == 6 and chosen[-1] == paper
    assert corrections.targets(chosen) == [dict(source=6, pmid="7", notice="")]
    assert 6 not in conclusion_check.packet("", chosen)["papers"]
    assert not abstract_batches.held_study(ranked, info, ["7"])
    paper["publicationAlerts"][0]["kind"] = "identifier_conflict"
    assert not abstract_batches.held_study(ranked, info, [])
