from types import SimpleNamespace

import pytest

from solvio import finding_checks, review

DETAIL = "GRCh37 · 1:123 · p 0.003 · rank 1 of 2 · effect allele A vs C · OR 1.4 · n 200"
REF = dict(kind="association", observation=dict(label="rs123", detail=DETAIL))


@pytest.mark.parametrize(
    ("passage", "reason"),
    [
        ("For rs123 (A vs C), OR=1.31.", "Same side"),
        ("For rs123 (A vs C), odds ratio was 0.90.", "Opposite side"),
        ("For rs123 (A vs C), OR=1.0.", "No comparable"),
        ("For rs123 (C vs A), OR=1.5.", "Alleles or their order"),
        ("For rs123 (A versus C), β=0.12.", "Effect measures differ"),
        ("For rs123 (A vs C), OR=1.2 and OR=1.7.", "Need one"),
        ("For rs123 and rs456 (A vs C), OR=1.2.", "Multiple variant"),
        ("The study evaluated rs123. For rs456 (A vs C), OR=1.2.", "Need one"),
        ("For rs123 (A vs C), OR=1.2. For rs123 (A vs C), OR=0.5.", "Multiple passages"),
    ],
)
def test_one_estimate_one_pair_one_variant(passage, reason):
    (check,) = finding_checks.comparisons(REF, [dict(title="Genetics", excerpt=passage)])
    assert check["reason"].startswith(reason)
    assert check["passage"] in passage


def test_require_measurements_and_avoid_ambiguous_strands():
    text = "For rs123 (A vs C), beta = −0.3."
    assert "Opposite side" in finding_checks.direction(DETAIL.replace("OR", "beta"), text)
    assert "Strand-ambiguous" in finding_checks.direction(DETAIL.replace("vs C", "vs T"), text)
    assert "lacks" in finding_checks.direction("estimate unavailable", text)


def test_alerts_substrings_and_title_only_records():
    records = [
        dict(title="rs1234", excerpt="This mentions xrs123."),
        dict(title="rs123", excerpt="No information."),
        dict(title="", excerpt="rs123 A vs C, OR=1.3.", publicationAlerts=["Correction"]),
    ]
    a, b = finding_checks.comparisons(REF, records)
    assert a["source"] == 2 and not a["passage"] and "title" in a["reason"]
    assert b["source"] == 3 and "alert" in b["reason"]


@pytest.mark.parametrize("verdict", ["conflict", "support"])
async def test_review_requires_identifier_in_passage_even_with_matching_title(monkeypatch, verdict):
    async def reviewer(*args, **kwargs):
        yield '{"0":{"' + verdict + '":1}}'

    monkeypatch.setattr(review, "generate", reviewer)
    quote = "A neighboring variant was associated with the outcome."
    turn = SimpleNamespace(
        answer="The paper linked rs123 to the outcome [1].",
        sources=[dict(title="rs123", kind="PubMed", excerpt=quote)],
        plan=dict(findingRef=REF, orchestrated=True, multiStep=True),
    )
    (row,), warning = await review.assess(turn, None)
    assert row["verdict"] == "unclear" and row["candidateQuote"] == quote and not row["quote"]
    assert "exact selected identifier" in str(row["interpretationChecks"])
    assert "citation review" in warning


@pytest.mark.parametrize(
    "claim", ["The OR was 1.31.", "For rs123, p = 0.04.", "For rs123 A vs C, OR=1.31."]
)
def test_estimate_and_alleles_cannot_come_from_separate_sentences(claim):
    row = dict(
        claim=claim,
        quote="For rs123 (A vs C), p = 0.6. For rs456, OR=1.31 and p=0.04.",
        verdict="support",
    )
    finding_checks.verify(REF, [row])
    assert row["verdict"] == "unclear"


def test_dont_borrow_across_passages_or_auto_verify_replication():
    passages = ["The authors examined rs123.", "For rs456 the OR was 1.31."]
    bad = dict(
        claim="For rs123 the OR was 1.31.",
        verdict="support",
        quote=" […] ".join(passages),
        passages=passages,
    )
    text = "The authors reported rs123 (A vs C) OR=1.31."
    good = dict(claim=text, verdict="support", quote=text)
    rows = [
        bad,
        good,
        dict(good, claim="This confirms our uploaded finding."),
        dict(good, claim=text.replace("A vs C", "C vs A")),
    ]
    finding_checks.verify(REF, rows)
    assert [r["verdict"] for r in rows] == ["unclear", "support", "unclear", "unclear"]


@pytest.mark.parametrize("kind", ["proteomics", "volcano"])
def test_analyte_identity_is_literal_and_cannot_verify_assay_equivalence(kind):
    ref = dict(kind=kind, observation=dict(label="STAT4", detail=""))
    (check,) = finding_checks.comparisons(
        ref,
        [dict(title="", excerpt="STAT4B increased."), dict(title="", excerpt="STAT4 increased.")],
    )
    assert check["source"] == 2 and "assay" in check["reason"]
    row = dict(
        claim="STAT4 expression increased.", verdict="support", quote="STAT4B was upregulated."
    )
    finding_checks.verify(ref, [row])
    assert row["verdict"] == "unclear"


def test_cohort_discussion_requires_named_passages_and_keeps_uncertainty():
    from solvio import claim_audit

    topics = [dict(label="R-HSA-1 · Glycolysis"), dict(label="R-HSA-2 · Keratinization")]
    brief = dict(topics=topics)
    ref = dict(kind="pathway", observation=topics[0], cohortReport=brief)
    quote = "Glycolysis was measured."
    checks = [
        dict(claim=claim, quote=quote, verdict="support")
        for claim in [
            quote,
            "Keratinization was measured.",
            "Glycolysis explains the cohort differences in our cohorts.",
        ]
    ]
    finding_checks.verify(ref, checks)
    assert [c["verdict"] for c in checks] == ["support", "unclear", "unclear"]
    assert checks[1]["candidateQuote"] == quote and not checks[1]["quote"]
    assert "explicitly name" in checks[1]["interpretationChecks"][0]
    assert "cohort comparison" in checks[2]["interpretationChecks"][0]
    turn = dict(
        review=checks,
        sources=[dict(kind="PubMed")],
        searches=[
            dict(abstractScreen=dict(attempted=53, screened=49, incomplete=4)),
            dict(failure="timeout"),
        ],
    )
    item = dict(claim=quote, status="support", omitted=0, citations=[dict(source=1, review=0)])
    draft = claim_audit.cohort_discussion(turn, brief, [item, dict(item, status="partial")])
    assert draft["findings"] == [dict(claim=quote, refs=[1])]
    assert "Keratinization" in draft["limits"] and "Glycolysis" not in draft["limits"]
    assert "49 of 53 assessments" in draft["limits"] and "searches failed" in draft["limits"]
    turn["sources"][0]["publicationAlerts"] = ["Correction"]
    assert not claim_audit.cohort_discussion(turn, brief, [item])["findings"]


def test_cohort_follow_up_preserves_verified_context_only():
    from solvio import agent

    topic = dict(label="R-HSA-1 · Glycolysis", detail="Mixed signs · 1.")
    brief = dict(topics=[topic], results="Ten shared hits.", discussion="Check the contrast.")
    ref = dict(kind="pathway", observation=topic, cohortReport=brief)
    source = dict(kind="PubMed", title="Study", excerpt="Glycolysis was measured.")
    claim = "Glycolysis was measured [1]."
    prior = SimpleNamespace(
        answer=claim + "\nThis explains all disagreements.",
        sources=[source],
        review=[dict(source=1, claim=claim, verdict="support", quote=source["excerpt"])],
        plan=dict(multiStep=True, findingRef=ref),
    )
    context = agent.prior_answer(prior, [source])
    assert "Ten shared hits." in context and "Check the contrast." in context
    assert "Glycolysis was measured." in context and "explains all" not in context
    assert "was measured" not in agent.prior_answer(prior, [])
    prior.review[0]["verdict"] = "unclear"
    assert "was measured" not in agent.prior_answer(prior, [source])
    assert "unresolved" in agent.prior_answer(prior, [source])
