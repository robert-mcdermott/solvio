"""Independent inference checks and review of targeted component repairs."""

from types import SimpleNamespace

import pytest

from benchmarks import design_challenge as bench
from solvio import conclusion_audit, grouped_estimates
from solvio import conclusion_revision as cr
from solvio import inference_review as ir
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
    assert "includes the null" in cr.component_revision(data, reading)
    assert cr.component_revision(data, dict(passages=[])) is None
    assert (
        cr.component_revision(data, dict(passages=[dict(text=TEXT, result=True, source=2)])) is None
    )
    for field in ("held", "missed", "contrary", "additionalDetails", "reattributed"):
        assert cr.component_revision(dict(data, **{field: [1]}), reading) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("refuse", [None, "citation", "answer"])
async def test_correction_keeps_supported_claims_and_requires_two_reviews(monkeypatch, refuse):
    turn, reading = setup_turn()
    calls = []

    async def assess(trial, route, revision):
        calls.append("citation")
        assert revision and RESULT in trial.answer and OPENING not in trial.answer
        return [
            *turn.review,
            dict(
                claim=trial.answer.splitlines()[-1],
                quote=TEXT,
                source=1,
                verdict="unclear" if refuse == "citation" else "support",
            ),
        ], ""

    async def audit(trial, route, revision, comparison):
        calls.append("answer")
        assert revision and comparison is None
        return dict(
            status="checked",
            missed=[],
            checks={"coverage": "pass"},
            issues=["unresolved"] if refuse else [],
        )

    monkeypatch.setattr(cr.review, "assess", assess)
    monkeypatch.setattr(cr.conclusion_audit, "audit", audit)
    async for step in cr.revise(turn, None, reading, lambda _: None, ""):
        assert step.answer == DRAFT
    assert calls == (["citation"] if refuse == "citation" else ["citation", "answer"])
    assert turn.plan["revision"]["status"] == ("withheld" if refuse else "applied")
    assert (turn.answer == DRAFT) == bool(refuse)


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
    assert "entirely below" not in cr.component_revision(data, reading)
    reading["passages"].append(dict(result=True, source=1, text=quote))
    assert "entirely below" in cr.component_revision(data, reading)
    data["supported"][-1]["claim"] = data["supported"][-1]["claim"].replace("0.55", "0.56")
    assert "entirely below" not in cr.component_revision(data, reading)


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
