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
            dict(source=1, context="We enrolled 100 patients.", results=[texts[0]]),
            dict(source=2, context="We enrolled 999 patients.", results=[texts[1]]),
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
    case["findings"]["papers"][0]["results"] = [text]
    assert ratio_comparison.comparison(**case) is None


def test_three_study_comparison_requires_every_passage_and_preserves_late_alert():
    from solvio import investigation_report, ratio_comparison

    case = comparison_case()
    text = "The primary outcome had HR 1.00 (95% CI 0.93 to 1.07)."
    case["sources"].append(dict(case["sources"][0], key="PMID 3", excerpt=text))
    case["findings"]["papers"].append(dict(source=3, results=[text]))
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


def test_distinct_confidence_levels_survive_review_and_report():
    from solvio import investigation_report, ratio_comparison

    case = comparison_case()
    text = case["reading"]["passages"][0]["text"].replace("95%", "96%")
    case["reading"]["passages"][0]["text"] = text
    case["sources"][0]["excerpt"] = text
    case["checks"][0].update(quote=text, claim=text[:-1] + " [1].")
    case["findings"]["papers"][0]["results"] = [text]
    group = ratio_comparison.comparison(**case)
    assert [item["level"] for item in group["items"]] == ["96", "95"]
    assert "Confidence levels differ" in group["limits"]
    r = dict(
        question=case["question"],
        sources=case["sources"],
        assessments=[dict(checks=case["checks"])],
        plan=dict(
            secondReading=case["reading"],
            studyFindings=case["findings"],
            revision=dict(comparison=group),
            conclusionAudit=dict(matches=[[1, 1], [2, 3]]),
        ),
    )

    def render():
        return investigation_report.verified_comparison(
            r, {1: 1, 2: 2}, [dict(flags=[]), dict(flags=[])]
        )

    assert "0.82 (96% CI 0.70 to 0.94)" in " ".join(render())
    group["items"][0]["level"] = "95"
    with pytest.raises(ValueError):
        render()
    case["checks"][0]["claim"] = case["checks"][0]["claim"].replace("96%", "95%")
    assert ratio_comparison.comparison(**case) is None


def test_primary_result_keeps_its_own_bounds_even_when_two_estimates_match():
    from solvio import ratio_comparison

    case = comparison_case()
    text = "The primary end point (HR 0.82, 95% CI 0.70 to 0.94) and the key secondary end point (HR 0.82, 95% CI 0.76 to 0.99) were assessed."
    case["reading"]["passages"][0]["text"] = text
    case["sources"][0]["excerpt"] = text
    case["checks"][0]["quote"] = text
    case["findings"]["papers"][0]["results"] = [text]
    assert ratio_comparison.comparison(**case)["items"][0]["low"] == "0.70"
    case["checks"][0]["claim"] = "Primary endpoint HR 0.82 (95% CI 0.76 to 0.99) [1]."
    assert ratio_comparison.comparison(**case) is None


def incomplete():
    case = comparison_case()
    first, second = case["checks"]
    draft = first["claim"] + "\n\nThe other study established equivalence [2]."
    turn = SimpleNamespace(
        answer=draft,
        question=case["question"],
        sources=case["sources"],
        review=[first, dict(second, verdict="unclear", claim=draft.splitlines()[-1], quote="")],
        plan=dict(
            studyFindings=case["findings"],
            savedComparators=[1],
            conclusionAudit=dict(issues=["Incomplete citation support"]),
            namedStudy={"name": "Trial"},
        ),
        reviewer={"reasoning": "default"},
        reasoning="default",
    )
    reading = case["reading"] | dict(direction="open", caution="none")
    return turn, reading


@pytest.mark.parametrize(
    "change", ["none", "extraction", "blind", "source", "conflict", "held", "different request"]
)
def test_reconstruction_needs_both_original_results(change):
    turn, reading = incomplete()
    data = revision.packet(turn, reading)
    if change == "extraction":
        turn.plan["studyFindings"]["papers"][1]["results"] = []
    elif change == "blind":
        reading["passages"].pop()
    elif change == "source":
        data["missed"][0]["source"] = 1
    elif change == "conflict":
        turn.review[-1]["verdict"] = "conflict"
    elif change == "held":
        data["held"] = [2]
    elif change == "different request":
        turn.question += " Compare safety too."
    text = revision.reconstruct(turn, data, reading)
    if change == "none":
        assert text == turn.review[0]["claim"] + "\n\n“" + reading["passages"][1]["text"] + "” [2]"
    else:
        assert text is None


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["support", "unclear", "unmatched", "issue"])
async def test_reconstruction_never_publishes_before_both_fresh_reviews(monkeypatch, outcome):
    turn, reading = incomplete()
    original = turn.answer
    calls = []

    async def assess(trial, route, revision):
        calls.append("citation")
        assert revision and trial.answer != original
        return [
            turn.review[0],
            dict(
                source=2,
                quote=reading["passages"][1]["text"],
                claim=trial.answer.splitlines()[-1],
                verdict="unclear" if outcome == "unclear" else "support",
            ),
        ], ""

    async def audit(trial, route, revision, comparison):
        calls.append("answer")
        assert revision and comparison["version"] == 3
        if outcome == "unmatched":
            return dict(status="unmatched")
        return dict(
            status="checked",
            checks={"coverage": "pass"},
            missed=[],
            matches=[[1, 2], [2, 4]],
            issues=["coverage"] if outcome == "issue" else [],
        )

    monkeypatch.setattr(revision.review, "assess", assess)
    monkeypatch.setattr(revision.conclusion_audit, "audit", audit)
    async for step in revision.revise(turn, None, reading, lambda _: None, ""):
        assert step.answer == original
    assert calls == (["citation"] if outcome == "unclear" else ["citation", "answer"])
    assert (turn.answer != original) == (outcome == "support")
    assert turn.plan["revision"]["exact"]


def test_repaired_survival_comparison_preserves_specific_arm_and_other_holds():
    turn, reading = incomplete()
    turn.question = (
        "Compare overall survival hazard ratios and confidence intervals with the 2 mg/kg arm."
    )
    a = "Overall survival was longer in group A (hazard ratio for death, 0.80, 96% CI 0.70 to 0.90)."
    b = "Overall survival improved for example 2 mg/kg versus control (hazard ratio 0.82, 95% CI 0.71 to 0.93) and for example 4 mg/kg versus control (0.75, 0.68 to 0.94, P<0.001)."
    for i, text in enumerate((a, b)):
        reading["passages"][i]["text"] = text
        turn.plan["studyFindings"]["papers"][i]["results"] = [text]
        turn.sources[i]["excerpt"] = text
    turn.review = []
    data = revision.packet(turn, reading)
    data["held"] = [3]
    candidate = revision.reconstruct(turn, data, reading)
    assert "2 mg/kg" in candidate and "96% CI" in candidate and "4 mg/kg" not in candidate
    assert candidate.endswith(revision.HOLD)
    turn.question = turn.question.replace("2 mg/kg", "4 mg/kg")
    assert revision.reconstruct(turn, data, reading) is None


def test_rebuild_preserves_definitions_and_limits_without_guessing_when_ambiguous():
    from solvio import ratio_comparison

    case = comparison_case()
    definitions = [
        "The primary outcome was a composite of relapse or hospitalization.",
        "The primary end point was a composite of relapse or death.",
    ]
    for source, definition in zip(case["sources"], definitions, strict=True):
        source["excerpt"] += " " + definition
    group = ratio_comparison.comparison(**case)
    assert [item["context"] for item in group["items"]] == definitions
    data = revision.conclusion_check.packet(case["question"], case["sources"], comparisons=True)
    data.update(held=[], additionalDetails=[], supported=[])
    draft = revision.comparison_draft(["Original [1]."], data, group)
    for n, definition in enumerate(definitions, 1):
        assert f"“{definition}” [{n}]" in draft
    data["papers"][1][12] = definitions[1]
    assert revision.comparison_draft(["Original [1]."], data, group) == "Original [1]."
    assert not ratio_comparison.composite_definition([definitions[1].replace("death", "[2]")])


def test_legacy_estimate_report_still_replays_without_a_level_or_extraction():
    from solvio import investigation_report, ratio_comparison

    case = comparison_case()
    case["findings"] = None
    group = ratio_comparison.comparison(**case, legacy=True)
    assert "level" not in group["items"][0]
    assert ratio_comparison.comparison(**case) is None
    r = dict(
        plan=dict(
            secondReading=case["reading"],
            revision=dict(comparison=group),
            conclusionAudit=dict(matches=[[1, 2], [2, 4]]),
        ),
        question=case["question"],
        sources=case["sources"],
        assessments=[dict(checks=case["checks"])],
    )
    lines = investigation_report.verified_comparison(
        r, {1: 1, 2: 2}, [dict(flags=[]), dict(flags=[])]
    )
    assert "0.82 (95% CI 0.70 to 0.94)" in " ".join(lines)


def test_replace_mixed_comparison_only_with_the_same_verified_definition():
    from solvio import ratio_comparison

    case = comparison_case()
    definitions = [
        "The primary outcome was a composite of relapse or hospitalization.",
        "The primary end point was a composite of relapse or death.",
    ]
    for source, definition in zip(case["sources"], definitions, strict=True):
        source["excerpt"] += " " + definition
    group = ratio_comparison.comparison(**case)
    data = revision.conclusion_check.packet(case["question"], case["sources"], comparisons=True)
    claim = "The first trial included hospitalization [1], so the two endpoints differ."
    data.update(
        held=[],
        additionalDetails=[],
        supported=[dict(source=1, claim=claim, evidence=definitions[0])],
    )
    candidate = revision.comparison_draft([claim], data, group)
    assert candidate == f"“{definitions[0]}” [1]\n\n“{definitions[1]}” [2]"
    old = [dict(source=1, claim=claim, quote=definitions[0], verdict="support")]
    new = [dict(old[0], claim=candidate.splitlines()[0])]
    assert not revision.retained(old, new)
    assert revision.retained(old, new, comparison=True)
    assert not revision.retained(old, [dict(new[0], source=2)], comparison=True)
    assert not revision.retained(old, [dict(new[0], quote=definitions[1])], comparison=True)
    data["papers"][2] = {}
    assert revision.comparison_draft([claim], data, group) == claim


@pytest.mark.parametrize(
    "low,point,high,description",
    [
        ("0.70", "0.8", "0.99", "below 1 throughout"),
        ("0.80", "0.9", "1.00", "below 1 up to and including 1"),
        ("0.80", "1.0", "1.01", "below, at and above 1"),
        ("1.00", "1.1", "1.20", "from 1 up to values above 1"),
        ("1.01", "1.1", "1.20", "above 1 throughout"),
    ],
)
def test_arithmetic_guidance_is_bound_to_an_exact_unflagged_result(low, point, high, description):
    from solvio.ratio_comparison import interval_guide

    case = comparison_case()
    paper = case["findings"]["papers"][0]
    record = case["sources"][0]
    sentence = f"The primary outcome was recorded (HR {point}, 95% CI {low} to {high})."
    record["excerpt"] = sentence
    paper["results"] = [sentence]
    guide = interval_guide(case["findings"], [record])
    assert guide == [
        dict(
            source=1,
            result=1,
            point=point,
            measure="hazard ratio",
            level="95",
            low=low,
            high=high,
            range=description,
        )
    ]
    for variant in [
        dict(publicationAlerts=[{"kind": "correction"}]),
        dict(excerpt="Other text."),
        dict(kind="Web"),
    ]:
        assert not interval_guide(case["findings"], [record | variant])
    for text in [
        sentence.replace("95% ", ""),
        sentence[:-1] + " and RR 0.81 (95% CI 0.70 to 0.91).",
        sentence.replace("HR", "mean difference"),
    ]:
        paper["results"] = [text]
        assert not interval_guide(case["findings"], [record | dict(excerpt=text)])


@pytest.mark.parametrize("explain", [True, False])
def test_comparison_replays_prior_version_and_checks_new_range_wording(explain):
    from solvio import investigation_report, ratio_comparison

    case = comparison_case()
    group = ratio_comparison.comparison(**case, explain=explain)
    assert group["version"] == (3 if explain else 2)
    r = dict(
        plan=dict(
            secondReading=case["reading"],
            studyFindings=case["findings"],
            revision=dict(comparison=group),
            conclusionAudit=dict(matches=[[1, 2], [2, 4]]),
        ),
        question=case["question"],
        sources=case["sources"],
        assessments=[dict(checks=case["checks"])],
    )

    def report():
        return " ".join(
            investigation_report.verified_comparison(
                r, {1: 2, 2: 1}, [dict(flags=[]), dict(flags=[])]
            )
        )

    assert ("below, at and above 1" in report()) == explain
    assert ("Opposite point estimates alone" in report()) == explain
    group["items"][0]["range"] = "above 1 throughout"
    with pytest.raises(ValueError):
        report()


def citation_case():
    turn, reading = incomplete()
    turn.question = "What did the study find?"
    first = turn.review[0]
    claim = first["claim"].replace("[1]", "[1] [2]")
    turn.answer = claim
    turn.review = [
        dict(first, claim=claim),
        dict(source=2, claim=claim, verdict="unclear", quote=""),
    ]
    reading["passages"].pop()
    turn.plan["conclusionAudit"]["claims"] = [
        dict(
            statement=claim,
            text=first["quote"],
            citations=[1, 2],
            supporting=[dict(source=1, passage=2, text=first["quote"])],
            opposing=[],
        )
    ]
    return turn, reading


def test_lock_all_supported_citations_once_and_budget_each_pair():
    turn, reading = citation_case()
    turn.review[1].update(verdict="support", quote="The second paper also reported an outcome.")
    data = revision.packet(turn, reading)
    assert data["limit"] == revision.claim_audit.LIMIT - 2
    candidate = revision.candidate(dict(statements=[[2, "The estimate was imprecise."]]), data)
    assert candidate == turn.answer + "\n\nThe estimate was imprecise [2]."
    assert not revision.retained(turn.review, [turn.review[0]])
    turn.review.pop()
    assert revision.packet(turn, reading) is None


@pytest.mark.parametrize(
    "problem", ["conflict", "alert", "other paper", "opposing", "joint", "omitted"]
)
def test_unsupported_reference_is_never_removed_from_ambiguous_claims(problem):
    turn, reading = citation_case()
    row = turn.plan["conclusionAudit"]["claims"][0]
    if problem == "conflict":
        turn.review[1]["verdict"] = "conflict"
    elif problem == "alert":
        turn.sources[1]["publicationAlerts"] = ["correction"]
    elif problem == "other paper":
        row["supporting"][0]["source"] = 2
    elif problem == "opposing":
        row["opposing"] = row["supporting"]
    elif problem == "joint":
        row["statement"] = turn.answer = "Both studies found " + turn.answer
        for c in turn.review:
            c["claim"] = turn.answer
    else:
        row["supporting"] = []
    assert revision.packet(turn, reading) is None


def partial_case():
    turn, reading = citation_case()
    row = turn.plan["conclusionAudit"]["claims"][0]
    text = row["supporting"][0]["text"]
    turn.answer = "The primary outcome was less frequent and this proved causality [1]."
    row.update(statement=turn.answer, citations=[1], text="The primary outcome was less frequent")
    turn.plan["conclusionAudit"]["claims"].append(
        dict(row, text="this proved causality.", supporting=[])
    )
    turn.review = [
        dict(source=1, claim=turn.answer, verdict="unclear", quote="", candidateQuote=text)
    ]
    return turn, reading


@pytest.mark.parametrize("change", ["quote", "reader", "correction", "open question", "conflict"])
def test_narrowing_requires_matching_passages_and_no_unresolved_requests(change):
    turn, reading = partial_case()
    data = revision.packet(turn, reading)
    assert data["supportedParts"][0]["passage"] == 2
    if change == "quote":
        turn.review[0]["candidateQuote"] = "Different result."
    elif change == "reader":
        reading["passages"][0]["result"] = False
    elif change == "correction":
        data["held"] = [1]
    elif change == "open question":
        data["openRequests"] = {"2": "Explain causation"}
    else:
        turn.review[0]["verdict"] = "conflict"
    assert revision.narrow_partial(turn, data, reading) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [citation_case, partial_case])
@pytest.mark.parametrize("failure", [None, "citation", "wrong evidence", "audit"])
async def test_citation_and_clause_repairs_require_both_new_reviews(monkeypatch, case, failure):
    turn, reading = case()
    original = turn.answer
    passage = reading["passages"][0]["text"]
    expected = original.replace(" [2]", "") if case == citation_case else f"“{passage}” [1]"
    calls = []

    async def assess(trial, route, revision):
        calls.append("citation")
        assert revision and trial.answer == expected
        return [
            dict(
                source=1,
                claim=expected,
                quote=passage,
                verdict="unclear" if failure == "citation" else "support",
            )
        ], ""

    async def audit(trial, route, revision, comparison):
        calls.append("answer")
        assert revision and trial.answer == expected
        row = turn.plan["conclusionAudit"]["claims"][0]
        evidence = dict(row["supporting"][0], source=2 if failure == "wrong evidence" else 1)
        return dict(
            status="checked",
            checks={"coverage": "pass"},
            missed=[],
            claims=[dict(row, statement=expected, supporting=[evidence])],
            issues=["Incomplete citation support"] if failure == "audit" else [],
        )

    monkeypatch.setattr(revision.review, "assess", assess)
    monkeypatch.setattr(revision.conclusion_audit, "audit", audit)
    async for step in revision.revise(turn, None, reading, lambda _: None, ""):
        assert step.answer == original
    assert calls == (["citation"] if failure == "citation" else ["citation", "answer"])
    assert turn.answer == (original if failure else expected)
    assert turn.plan["revision"]["status"] == ("withheld" if failure else "applied")


def open_mismatch():
    turn, reading = citation_case()
    turn.plan.pop("namedStudy")
    turn.plan["verifyDiscovery"] = True
    text = reading["passages"][0]["text"]
    turn.answer = text[:-1] + " [2]."
    turn.review = [dict(source=2, claim=turn.answer, verdict="unclear", quote="")]
    row = turn.plan["conclusionAudit"]["claims"][0]
    row.update(statement=turn.answer, citations=[2])
    return turn, reading


@pytest.mark.parametrize(
    "issue", ["duplicate", "alert", "changed", "opposing", "unconfirmed", "missing", "conflict"]
)
def test_open_investigation_declines_ambiguous_citation_move(issue):
    turn, reading = open_mismatch()
    data = revision.packet(turn, reading)
    assert revision.misplaced_reference(turn, data, reading) == (
        turn.answer,
        turn.answer.replace("[2]", "[1]"),
    )
    if issue == "duplicate":
        turn.sources[1]["excerpt"] = turn.sources[0]["excerpt"]
    elif issue == "alert":
        data["held"] = [1]
    elif issue == "changed":
        turn.answer = turn.answer.replace("less", "more")
    elif issue == "opposing":
        row = turn.plan["conclusionAudit"]["claims"][0]
        row["opposing"] = row["supporting"]
    elif issue == "unconfirmed":
        reading["passages"] = []
    elif issue == "missing":
        turn.plan["studyFindings"]["papers"] = []
    else:
        turn.review[0]["verdict"] = "conflict"
    assert revision.misplaced_reference(turn, data, reading) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [None, "citation", "wrong passage", "answer", "quantities", "interpretation", "timeout"],
)
async def test_open_investigation_repairs_only_after_both_checks(monkeypatch, failure):
    turn, reading = open_mismatch()
    original = turn.answer
    corrected = original.replace("[2]", "[1]")
    passage = reading["passages"][0]["text"]
    calls = []

    async def assess(trial, route, revision):
        calls.append("citation")
        assert revision and trial.answer == corrected
        check = dict(source=1, claim=corrected, quote=passage, verdict="support")
        if failure in ("quantities", "interpretation", "timeout", "citation"):
            check.update(verdict="unclear", quote="")
        if failure == "quantities":
            check["quantityChecks"] = ["Internal numerical check"]
        if failure == "interpretation":
            check["interpretationChecks"] = ["Internal wording check"]
        return [check], "Review warning" if failure in (
            "quantities",
            "interpretation",
            "timeout",
        ) else ""

    async def audit(trial, route, revision, comparison):
        calls.append("answer")
        assert revision and trial.answer == corrected
        row = turn.plan["conclusionAudit"]["claims"][0]
        proof = dict(
            row["supporting"][0], text="Unrelated." if failure == "wrong passage" else passage
        )
        return dict(
            status="checked",
            checks={"coverage": "pass"},
            missed=[],
            claims=[dict(row, statement=corrected, citations=[1], supporting=[proof])],
            issues=["Incomplete citation support"] if failure == "answer" else [],
        )

    monkeypatch.setattr(revision.review, "assess", assess)
    monkeypatch.setattr(revision.conclusion_audit, "audit", audit)
    async for step in revision.revise(turn, None, reading, lambda _: None, ""):
        assert step.answer == original
    assert calls == (
        ["citation"]
        if failure in ("citation", "quantities", "interpretation", "timeout")
        else ["citation", "answer"]
    )
    assert turn.answer == (original if failure else corrected)
    state = turn.plan["revision"]
    if failure == "timeout":
        assert state["status"] == "unavailable" and "issues" not in state
        return
    if failure in ("quantities", "interpretation"):
        assert state["issues"] == [
            "Quantities or statistical comparisons"
            if failure == "quantities"
            else "Interpretation beyond the cited evidence"
        ]
    assert turn.plan["revision"]["status"] == ("withheld" if failure else "applied")
