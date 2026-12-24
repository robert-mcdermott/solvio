"""Independent inference checks and review of targeted component repairs."""

from types import SimpleNamespace

import pytest

from benchmarks import design_challenge as bench
from solvio import conclusion_audit, grouped_estimates
from solvio import conclusion_revision as cr
from solvio import inference_review as ir
from solvio import statistical_interpretation as si
from solvio.statistical_support import statistical_checks

TEXT = (
    "The hazard ratio for stroke was 0.73 (95% CI, 0.50 to 0.94), "
    "heart failure 0.73 (95% CI, 0.49 to 1.10), and death 0.94 (95% CI, 0.62 to 1.37)."
)
RESULT = "- Heart failure, intensive vs standard: hazard ratio 0.73 (95% CI 0.49 to 1.10). [1]"
OPENING = "**Heart failure was lower, but the estimate is imprecise.**"
DRAFT = OPENING + "\n\n" + RESULT


@pytest.mark.parametrize(
    "line, expected",
    [
        (DRAFT, ir.DIRECTION),
        ("Intervals do not overlap, so imprecision does not explain the gap.", ir.PRECISION),
        ("Sensitivity equals the positive predictive value.", ir.PREDICTION),
        ("Sensitivity was low. A negative result reliably excludes cancer.", ir.PREDICTION),
        ("Sensitivity is not positive predictive value.", None),
        ("A negative result may miss cases. Sensitivity alone does not give post-test risk.", None),
        ("Intervals overlap, so we cannot exclude chance.", None),
        ("Heart failure was numerically lower.\n" + RESULT, None),
        ("Stroke was lower.\n" + RESULT, None),
        ("The point estimate was lower.\n" + RESULT, None),
        (DRAFT.replace("1.10", "0.98"), None),
        ("Heart failure was lower.\n" + RESULT + "\n" + RESULT.replace("1.10", "0.87"), None),
        ("Heart failure was lower.\n" + RESULT.replace("[1]", ""), None),
        ("~~~\nSensitivity equals PPV.\n~~~", None),
    ],
)
def test_wording_checks(line, expected):
    assert ir.concerns(line) == ([expected] if expected else [])


def test_specific_guidance():
    assert ir.DIAGNOSTIC in ir.guidance("Does this screening test have high sensitivity?", [])
    assert ir.DIAGNOSTIC not in ir.guidance("Do a sensitivity analysis.", [])
    assert ir.TRIAL in ir.guidance("Compare them.", [{"type": "Randomized Controlled Trial"}])
    assert ir.OBSERVATIONAL in ir.guidance("Compare them.", [{"excerpt": "observational cohort"}])


@pytest.mark.parametrize(
    "change",
    [
        ("heart failure", "stroke"),
        ("heart failure", "adjusted hazard ratio for heart failure"),
        ("95% ci, 0.49", "ci, 0.49"),
        ("0.49", "0.90"),
        ("95% ci, 0.49", "140% ci, 0.49"),
        (", and death", ". Death"),
        ("and death", "odds ratio for death"),
    ],
)
def test_no_inheritance_across_ambiguous_lists(change):
    assert not grouped_estimates.component_series(TEXT.lower().replace(*change))


def test_shared_measure_needs_unique_endpoint_not_matching_point_alone():
    assert not statistical_checks(RESULT, [TEXT])
    for bad in ("Stroke", "Stroke or heart failure", "Composite", "Death"):
        assert statistical_checks(RESULT.replace("Heart failure", bad), [TEXT])
    assert statistical_checks(RESULT.replace("0.49 to 1.10", "0.50 to 0.94"), [TEXT])
    assert statistical_checks(RESULT.replace("hazard ratio", "risk ratio"), [TEXT])
    assert statistical_checks(RESULT, [TEXT, TEXT.replace("death", "readmission")])
    assert statistical_checks(RESULT, TEXT.split(", heart"))


def setup_turn():
    source = bench.publication(dict(pmid="123", title="Randomized trial", abstractText=TEXT))
    reading = dict(
        passages=[dict(text=TEXT, source=1, result=True)], direction="open", caution="precision"
    )
    checks = [dict(claim=RESULT, source=1, quote=TEXT, verdict="support")]
    audit = dict(
        status="checked",
        checks=dict.fromkeys(conclusion_audit.FIELDS, "pass"),
        missed=[],
        inferenceVersion=1,
    )
    plan = dict(
        conclusionAudit=audit,
        queries=[dict(claimChecks=True)],
        claimVersion=3,
        verifyDiscovery=True,
        secondReading={"status": "inspect"},
    )
    audit["issues"] = conclusion_audit.summary(audit, plan, DRAFT, [source], checks)
    turn = SimpleNamespace(
        question="Was heart failure lower?",
        plan=plan,
        sources=[source],
        review=checks,
        answer=DRAFT,
        reviewer={"reasoning": "default"},
        reasoning="default",
        notice="",
    )
    return turn, reading


def test_local_challenge_survives_positive_reader_and_preserves_old_replays():
    turn, reading = setup_turn()
    audit = turn.plan["conclusionAudit"]
    assert ir.DIRECTION in audit["issues"]
    legacy = {k: v for k, v in audit.items() if k != "inferenceVersion"}
    assert ir.DIRECTION not in conclusion_audit.summary(
        legacy, turn.plan, DRAFT, turn.sources, turn.review
    )
    data = cr.packet(turn, reading)
    assert data["inferenceChecks"] == [ir.DIRECTION]
    assert "includes 1" in si.propose(data, reading, turn.review)["text"]
    assert si.propose(data, dict(passages=[]), turn.review) is None
    assert (
        si.propose(data, dict(passages=[dict(text=TEXT, result=True, source=2)]), turn.review)
        is None
    )
    for field in ("held", "missed", "contrary", "additionalDetails", "reattributed"):
        assert si.propose(dict(data, **{field: [1]}), reading, turn.review) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "refuse",
    [
        None,
        "citation",
        "answer",
        "reasoning",
        "missing",
        "changed",
        "opposing",
        "omission",
        "malformed",
    ],
)
async def test_correction_keeps_supported_claims_and_requires_two_reviews(monkeypatch, refuse):
    turn, reading = setup_turn()
    calls = []

    async def assess(trial, route, revision):
        calls.append("citation")
        assert revision and RESULT in trial.answer and OPENING not in trial.answer
        assert trial.answer == RESULT
        checked = dict(turn.review[0])
        if refuse == "citation":
            checked["verdict"] = "unclear"
        if refuse == "changed":
            checked["quote"] = TEXT.replace("1.10", "1.11")
        return [checked], ""

    async def ask(prompt, data, route, purpose, generate, **kwargs):
        calls.append("answer")
        assert purpose == "revisionCheck"
        assert "includes 1" in data["statisticalInterpretation"]
        assert data["answer"] == RESULT
        assert data["claimCitations"] == {"1": [1]}
        assert "reasoningCheck" in prompt
        raw = dict.fromkeys(conclusion_audit.FIELDS, "pass")
        raw["challenge"] = "The interval permits either direction."
        if refuse == "answer":
            raw["interpretation"] = "issue"
        if refuse != "missing":
            raw["reasoningCheck"] = "uncertain" if refuse == "reasoning" else "pass"
        return dict(
            raw,
            missed=(
                [[1, 1, "Missing outcome"]]
                if refuse == "omission"
                else [[1, 1]]
                if refuse == "malformed"
                else []
            ),
            evidence={"1": [[], [[1, 1]]] if refuse == "opposing" else [[[1, 1]], []]},
            **({"responses": {"1": ["answered", [1]]}} if "requests" in data else {}),
        )

    monkeypatch.setattr(cr.review, "assess", assess)
    monkeypatch.setattr("solvio.catalog.reviewer_route", lambda _: object())
    monkeypatch.setattr(cr.orchestrator, "ask", ask)
    async for step in cr.revise(turn, None, reading, lambda _: None, ""):
        assert step.answer == DRAFT
    assert calls == (["citation"] if refuse in ("citation", "changed") else ["citation", "answer"])
    if refuse == "reasoning":
        assert "Statistical interpretation unresolved" in turn.plan["revision"]["issues"]
    if refuse:
        assert turn.plan["revision"]["status"] in ("withheld", "unavailable")
        assert (
            turn.answer == DRAFT and "statisticalInterpretation" not in turn.plan["conclusionAudit"]
        )
    else:
        assert turn.plan["revision"]["status"] == "applied"
        assert turn.answer == RESULT
        assert turn.plan["conclusionAudit"]["statisticalInterpretation"]["basis"] == [1]


def test_hidden_conclusions_and_alerts():
    xml = b"""<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID>
    <Article><ArticleTitle>Example</ArticleTitle><Abstract>
    <AbstractText Label="METHODS AND RESULTS">Observed only.</AbstractText>
    <AbstractText Label="CONCLUSIONS">Do not send.</AbstractText>
    </Abstract></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"""
    case = {"example": dict(pmid="123", question="What happened?")}
    records = bench.corpus(xml, case)["example"]["records"]
    assert records[0]["excerpt"] == "METHODS AND RESULTS: Observed only."
    with pytest.raises(ValueError):
        bench.corpus(xml.replace(b"METHODS AND RESULTS", b"BACKGROUND"), case)
    with pytest.raises(ValueError):
        bench.corpus(
            xml.replace(
                b"</Article>",
                b"<PublicationTypeList><PublicationType>Retracted Publication</PublicationType></PublicationTypeList></Article>",
            ),
            case,
        )


def test_anchored_checks_reject_uncited_and_cross_sentence_estimates():
    item = {
        "records": [{"excerpt": "HR 0.74 (95% CI 0.60 to 0.92) and 0.72 (95% CI 0.39 to 1.32)."}]
    }
    response = dict(
        models=[bench.rc.WRITER],
        inputs=bench.rc.digest(item),
        answer="HR 0.74 (95% CI 0.60 to 0.92) [1]. HR 0.72 (95% CI 0.39 to 1.32).",
    )
    assert bench.score("pressure", item, response)["cited"] == 1
    for change in ("0.741", "-0.74", "0.74. Reported separately"):
        assert not bench.score(
            "pressure", item, dict(response, answer=response["answer"].replace("0.74", change))
        )["cited"]
    with pytest.raises(ValueError):
        bench.score("pressure", item, dict(response, inputs="wrong"))


def test_composite_interpretation_requires_second_reader_and_exact_interval():
    turn, reading = setup_turn()
    data = cr.packet(turn, reading)
    quote = "The primary outcome hazard ratio was 0.71 (95% CI 0.55 to 0.93)."
    data["question"] = "Was the composite improved?"
    data["papers"][1][2] = quote
    data["supported"].append(
        dict(
            source=1, claim="Composite endpoint HR 0.71 (95% CI 0.55 to 0.93) [1].", evidence=quote
        )
    )
    assert si.propose(data, reading, turn.review) is None
    turn.review.append(
        dict(
            claim=data["supported"][-1]["claim"],
            source=1,
            verdict="support",
            quote="Design. […] " + quote,
            passages=["Design.", quote],
        )
    )
    reading["passages"].append(dict(result=True, source=1, text=quote))
    assert "entirely below" in si.propose(data, reading, turn.review)["text"]
    data["supported"][-1]["claim"] = data["supported"][-1]["claim"].replace("0.55", "0.56")
    assert si.propose(data, reading, turn.review) is None


def test_notice_names_only_the_independently_matched_component():
    turn, reading = setup_turn()
    assert ir.notices(turn) == [ir.DIRECTION]
    turn.plan["secondReading"] = reading
    assert "heart failure, the hazard ratio was 0.73 (95% CI 0.49 to 1.10)" in ir.notices(turn)[0]
    turn.sources[0]["publicationAlerts"] = ["correction"]
    assert ir.notices(turn) == [ir.DIRECTION]
    turn.sources[0]["publicationAlerts"] = []
    turn.review[0]["verdict"] = "unclear"
    assert ir.notices(turn) == [ir.DIRECTION]


def screen():
    printed = "Test sensitivity was 72.1% (95% CI, 70%-81%) for group B and 92.4% (95% CI, 85%-95%) for group A."
    claims = [
        "- Sensitivity in group A was 92.4% (95% CI, 85%-95%) [1].",
        "- Sensitivity in group B was 72.1% (95% CI, 70%-81%) [1].",
    ]
    data = dict(
        question="Can a negative result rule out disease?",
        papers={1: {1: printed}},
        supported=[dict(claim=c, source=1, evidence=printed) for c in claims],
        inferenceChecks=[ir.PREDICTION],
    )
    checks = [dict(source=1, claim=c, quote=printed, verdict="support") for c in claims]
    return data, dict(passages=[dict(source=1, text=printed, result=True)]), checks


def test_diagnostic_basis_tracks_the_observed_labels_not_claim_order():
    data, reading, checks = screen()
    result = si.propose(data, reading, checks)
    assert "27.9% for group B and 7.6% for group A among affected cases" in result["text"]
    assert "20.3 percentage points higher for group A than for group B" in result["text"]
    assert "wider interval for group B" in result["text"]
    assert "prevalence" in result["text"]
    assert result["basis"] == [2, 1]
    assert si.matches(result, checks, data["papers"], reading)
    assert not si.matches(result, checks[::-1], data["papers"], reading)
    for key, val in (("text", "Disease ruled out"), ("basis", [1]), ("source", 2), ("version", 2)):
        assert not si.matches(dict(result, **{key: val}), checks, data["papers"], reading)
    for change in (dict(verdict="conflict"), dict(quote="Other."), dict(source=2)):
        assert not si.propose(data, reading, [checks[0], dict(checks[1], **change)])
    assert not si.propose(dict(data, inferenceChecks=[]), reading, checks)


@pytest.mark.parametrize(
    "old,new",
    [
        ("group B", "group A"),
        ("sensitivity", "specificity"),
        ("70%", "78%"),
        ("85%", "84%"),
        ("92.4%", "92.5%"),
        ("95%) for", "100%) for"),
        ("and", "or"),
    ],
)
def test_no_derivation_on_ambiguous_groups_or_changed_estimates(old, new):
    data, reading, checks = screen()
    changed = data["papers"][1][1].replace(old, new)
    data["papers"][1][1] = reading["passages"][0]["text"] = changed
    for c in checks:
        c["quote"] = changed
    assert si.propose(data, reading, checks) is None


def test_reject_swapped_labels_even_after_positive_citation_review():
    data, reading, checks = screen()
    checks[1]["claim"] = data["supported"][1]["claim"] = checks[1]["claim"].replace(
        "group B", "group A"
    )
    assert not si.propose(data, reading, checks)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lead",
    [
        "The estimate was lower.",
        "Heart failure was numerically lower.",
        "The direction remains uncertain.",
    ],
)
async def test_no_rewrite_of_qualified_headlines(lead):
    turn, reading = setup_turn()
    turn.answer = lead + "\n\n" + RESULT
    turn.plan["conclusionAudit"]["issues"] = []
    assert ir.concerns(turn.answer) == []
    async for _ in cr.revise(
        turn, None, reading, lambda _: pytest.fail("Unexpected correction"), ""
    ):
        pytest.fail("Changed a qualified answer")
    assert "revision" not in turn.plan


def test_separate_interpretation_replays_in_chat_report_and_follow_up():
    from solvio import agent, claim_audit, claim_parts, investigation_report

    turn, reading = setup_turn()
    proposal = si.propose(cr.packet(turn, reading), reading, turn.review)
    plan = turn.plan
    plan.update(
        multiStep=True,
        conclusionVersion=3,
        revision=dict(status="applied"),
        secondReading=dict(reading, status="inspect"),
    )
    audit = plan["conclusionAudit"]
    audit.update(
        issues=[],
        passageAgreement=True,
        statisticalInterpretation=proposal,
        reasoningCheck="pass",
        claims=claim_parts.bind(
            claim_parts.split(RESULT, 3), {"1": [[[1, 1]], []]}, {1: {1: TEXT}}
        ),
    )
    r = dict(answer=RESULT, plan=plan, sources=turn.sources, assessments=[dict(checks=turn.review)])

    def display():
        chat = dict(**r, status="complete", review=turn.review)
        claim_audit.attach(chat)
        return chat.get("checkedConclusion", {}).get("interpretation")

    assert display()["text"] == proposal["text"]
    report = investigation_report.checked_conclusions([r], [{1: 1}], [dict(flags=[])])
    assert any("includes 1" in x and "[E1]" in x for x in report)
    assert not investigation_report.checked_round(r, {1: 1}, [dict(flags=["correction"])])
    turn.answer = RESULT
    assert proposal["text"] in agent.prior_answer(turn, turn.sources)
    old, _ = setup_turn()
    old.plan.update(
        multiStep=True,
        conclusionVersion=3,
        revision=dict(status="withheld"),
        secondReading=dict(reading, status="inspect"),
    )
    parts = claim_parts.split(DRAFT, 3)
    old.plan["conclusionAudit"]["claims"] = claim_parts.bind(
        parts,
        {
            str(i): [[[1, 1]], []] if c["statement"] == RESULT else [[], []]
            for i, c in enumerate(parts, 1)
        },
        {1: {1: TEXT}},
    )
    context = agent.prior_answer(old, old.sources)
    assert ir.DIRECTION in context and OPENING not in context and proposal["text"] not in context
    for key, value in (("issues", ["coverage"]), ("reasoningCheck", "uncertain")):
        original = audit[key]
        audit[key] = value
        assert not display()
        audit[key] = original
    proposal["text"] = "Unreviewed change"
    with pytest.raises(ValueError, match="Changed statistical interpretation"):
        display()
