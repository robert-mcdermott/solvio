import json
from types import SimpleNamespace

import pytest

from solvio import evidence, review


@pytest.mark.parametrize(
    ("quote", "index", "verdict", "expected"),
    [
        ("The publication included thirty participants.", 0, "support", "support"),
        ("An invented quotation lacking a source.", 0, "support", "unclear"),
        ("The publication included thirty participants.", 1, "support", "unclear"),
        ("The publication included thirty participants.", 0, "conflict", "conflict"),
        ("thirty", 0, "conflict", "unclear"),
        ("The publication included thirty participants.", 0, "suggestion", "unclear"),
    ],
)
def test_quote_matching(quote, index, verdict, expected):
    rows = review.validate_review(
        review.cited_claims("Thirty participants were included [1]."),
        [{"excerpt": "The publication included thirty participants."}],
        json.dumps([dict(index=index, quote=quote, verdict=verdict)]),
    )
    assert rows[0]["verdict"] == expected
    assert bool(rows[0]["quote"]) == (expected != "unclear")


def test_duplicate_and_failed_sources():
    item = dict(doi="10.1111/example", key="one")
    traces, records, warning = evidence.combine(
        [
            ([dict(kind="A", count=1)], [item]),
            ([dict(kind="B", count=1)], [dict(key="two", doi="10.1111/EXAMPLE")]),
            ([dict(kind="C", count=None, error="Rate limited")], []),
        ]
    )
    assert [s["citations"] for s in traces] == [[1], [1], []]
    assert records == [item] and traces[1]["duplicates"] == 1 and "Rate limited" in warning


async def test_explicit_plan(monkeypatch):
    async def fake(*args):
        return ["BRCA1", "breast cancer"], "ClinicalTrials.gov", []

    monkeypatch.setattr(evidence, "plan", fake)
    assert (await evidence.prepare("deep", "example", [], [], None))["sources"] == [
        "PubMed Central",
        "PubMed",
        "ClinicalTrials.gov",
    ]
    assert (await evidence.prepare("research", "example", [], ["Ensembl"], None))["sources"] == [
        "Ensembl"
    ]


async def test_pmc_restricts_excerpts():
    import httpx

    from solvio.sources import PMC

    xml = b"<article><body><sec><title>Methods</title><p>Excluded.</p></sec><sec><title>Results</title><p>Retained.</p></sec></body></article>"

    def mock(req):
        if req.url.path.endswith("/search"):
            return httpx.Response(
                200,
                json={
                    "hitCount": 2,
                    "resultList": {
                        "result": [
                            {"pmcid": "untrusted/url", "isOpenAccess": "Y"},
                            {
                                "pmcid": "PMC1234",
                                "pmid": "234",
                                "pubYear": "2018",
                                "title": "Paper",
                                "isOpenAccess": "Y",
                            },
                        ]
                    },
                },
            )
        assert req.url.path.endswith("/PMC1234/fullTextXML")
        return httpx.Response(200, content=xml)

    async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
        trace, (row,) = await evidence.search(client, PMC, ["example"])
        assert trace["requests"] == 2
    assert row["publicationYear"] == 2018 and row["pmid"] == "234"
    assert row["excerpt"] == "Results — Retained."


async def test_reviewer_rejects_invented_text(monkeypatch):

    async def false_quote(*args, **kwargs):
        yield '[{"index":0,"verdict":"support","quote":"A fabricated passage in a record."}]'

    monkeypatch.setattr(review, "generate", false_quote)
    claims, notice = await review.assess(
        SimpleNamespace(answer="Claim [1]", sources=[{"kind": "study", "excerpt": "Other data"}]),
        SimpleNamespace(levels=[]),
    )
    assert not notice and claims[0]["verdict"] == "unclear" and not claims[0]["quote"]


@pytest.mark.parametrize(
    "claim,quote,reason",
    [
        (
            "We analyzed 120 and enrolled 96.",
            "We enrolled 120 and analyzed 96 participants.",
            "denominator",
        ),
        (
            "96 participants were enrolled.",
            "The final analysis included 96 participants.",
            "denominator",
        ),
        ("Scores fell by 4 points at month 8.", "Scores fell by 4 points at week 8.", "units"),
        (
            "The change was 12 percentage points.",
            "The change was 12 percent from baseline.",
            "units",
        ),
        ("The change was 12%.", "The change was 12 percentage points from baseline.", "units"),
        ("The score increased by 4 points.", "The score fell by 4 points.", "direction"),
        ("The change was −2.5 points.", "The observed change was +2.5 points.", "absent"),
        ("The change was −.5 points.", "The observed change was +.5 points.", "absent"),
        ("We enrolled 96 participants.", "We enrolled 120 participants.", "absent"),
        ("100 of 78 responded.", "We found that 78 out of 100 responded.", "denominator"),
        ("78 of 100 responded.", "We found that 78 out of 100 responded.", None),
        ("At 8 weeks, 80% returned.", "At week 8, 80 percent returned.", None),
        (
            "1. We analyzed **96** participants.",
            "Of 120 enrolled, 96 participants were analyzed.",
            None,
        ),
        (
            "At month 12, 100 participants responded.",
            "At 12 months, 100 participants responded.",
            None,
        ),
        ("The score declined by 4 points.", "The mean score fell by 4 points.", None),
        (
            "The score rose by 4 points.",
            "Scores rose by 4 points and fell by 4 points in another group.",
            None,
        ),
        ("The estimate was −2.5 points.", "The mean estimate was -2.5 points.", None),
        (
            "Median duration in the control group was 6.5 weeks.",
            "Median duration was 6.5 weeks (95% CI, 4 to 7) in the study arm and 4 weeks in the control group.",
            "Check the group",
        ),
        (
            "Duration was 4 weeks in the high dose arm.",
            "Duration was 6 weeks in the high-dose arm and 4 weeks in the control arm.",
            "Check the group",
        ),
        (
            "Duration was 6 weeks in the control group.",
            "Duration was 4 weeks in the control group and 6 weeks in the control group at a later visit.",
            None,
        ),
        (
            "Duration was 6 weeks in the control group.",
            "Duration was 6 weeks in the control group and 4 weeks in the other group.",
            None,
        ),
        (
            "Duration was 6 weeks in the control group.",
            "Duration was 6 weeks and 4 weeks in the two groups, respectively.",
            None,
        ),
        (
            "We randomized 200 participants.",
            "Of 200 eligible participants, 145 were randomly assigned to a study arm.",
            "denominator",
        ),
        (
            "Random allocation involved 200 participants.",
            "Of the 200 eligible participants, 145 (72.5%) had complete data and were randomised.",
            "denominator",
        ),
        (
            "Random allocation involved 145 participants.",
            "Of the 200 eligible participants, 145 were randomly allocated.",
            None,
        ),
        (
            "Not all 200 participants were randomized.",
            "Of the 200 eligible participants, 145 were randomized.",
            None,
        ),
        (
            "This trial randomized 1,240 men to the active drug.",
            "A total of 1240 men from 10 sites were randomized between March and June.",
            "assigned to this arm",
        ),
        (
            "240 women were randomly assigned to usual care.",
            "A total of 240 women were randomly assigned to one of three arms.",
            "assigned to this arm",
        ),
        (
            "The study randomized 240 women to exercise or usual care.",
            "A total of 240 women were randomized to one of two groups.",
            None,
        ),
        (
            "We randomized 120 patients to exercise.",
            "A total of 120 patients were randomized to exercise.",
            None,
        ),
        ("Record 1 reports a change.", "The study reports a change.", None),
    ],
)
async def test_quantities_check_each_validated_support_span(monkeypatch, claim, quote, reason):
    async def reviewer(*args, **kwargs):
        yield json.dumps([dict(index=0, verdict="support", quote=quote)])

    monkeypatch.setattr(review, "generate", reviewer)
    turn = SimpleNamespace(
        answer=claim.rstrip(".") + " [1].",
        sources=[{"kind": "PubMed", "excerpt": quote + " Other data include 96 and 120."}],
    )
    (row,), notice = await review.assess(turn, SimpleNamespace(levels=[]))
    if reason:
        assert row["verdict"] == "unclear" and row["quote"] == ""
        assert row["candidateQuote"] == quote
        assert reason in " ".join(row["quantityChecks"]) and "citation review" in notice
    else:
        assert row["verdict"] == "support" and row["quote"] == quote
        assert "quantityChecks" not in row and not notice


async def test_rejected_and_conflict_quotes_are_never_reclassified(monkeypatch):
    quote = "We enrolled 120 participants."

    async def reviewer(*args, **kwargs):
        yield json.dumps(
            [
                dict(index=0, verdict="conflict", quote=quote),
                dict(index=1, verdict="support", quote="Invented statement about 96 people."),
                dict(index=2, verdict="support", quote=quote),
                dict(index=2, verdict="support", quote=quote),
            ]
        )

    monkeypatch.setattr(review, "generate", reviewer)
    rows, _ = await review.assess(
        SimpleNamespace(
            answer="96 enrolled [1]. Another 96 enrolled [1]. Finally 96 enrolled [1].",
            sources=[{"kind": "PubMed", "excerpt": quote}],
        ),
        SimpleNamespace(levels=[]),
    )
    assert [r["verdict"] for r in rows] == ["conflict", "unclear", "unclear"]
    assert all("candidateQuote" not in r and "quantityChecks" not in r for r in rows)


@pytest.mark.parametrize(
    ("label", "points", "expected"), [(2, 3, "support"), (1, 3, "unclear"), (2, 5, "unclear")]
)
def test_record_label_does_not_mask_quantity_mismatches(label, points, expected):
    excerpt = "Fatigue decreased by 3 points at week 8."
    claim = f"- Example {label}: Fatigue decreased by {points} points at week 8 [2]."
    rows = review.validate_review(
        review.cited_claims(claim),
        [{}, {"excerpt": excerpt}],
        json.dumps([dict(index=0, quote=excerpt, verdict="support")]),
    )
    assert rows[0]["verdict"] == expected
    assert rows[0]["claim"] == claim


def test_only_passage_ids_can_recover_long_results_and_keep_quantity_checks():
    quote = "The results included " + "multiple endpoints, " * 20 + "and 50 events."
    sources = [{"kind": evidence.PUBMED, "excerpt": quote}]
    claim = dict(source=1, claim="There were 50 events [1].")
    raw = json.dumps([dict(index=0, verdict="support", quote=quote)])
    assert review.validate_review([claim], sources, raw)[0]["verdict"] == "unclear"
    selected = review.resolve_passages(
        '{"0":{"support":1}}', [dict(claim, index=0)], review.numbered_sources({1: sources[0]})
    )
    (checked,) = review.validate_review([claim], sources, "", selections=selected)
    assert checked["verdict"] == "support" and checked["quote"] == quote
    claim["claim"] = "There were 80 events [1]."
    (held,) = review.validate_review([claim], sources, "", selections=selected)
    assert held["verdict"] == "unclear" and held["quantityChecks"]
    selected[0]["verdict"] = "partial"
    (held,) = review.validate_review([claim], sources, "", selections=selected)
    assert held["candidateQuote"] == quote and held["quantityChecks"]
    sources[0]["publicationAlerts"] = [{"kind": "correction"}]
    assert not review.validate_review([claim], sources, "", selections=selected)[0].get(
        "candidateQuote"
    )


@pytest.mark.parametrize(
    ("label", "outcome", "supported"),
    [
        ("SAMPLE (2017)", "HR 0.90", True),
        ("SAMPLE (2018)", "HR 0.90", False),
        ("OTHER (2017)", "HR 0.90", False),
        ("SAMPLE (2017)", "HR 0.80", False),
        ("SAMPLE (2017)", "HR 0.90 in 2017 participants", False),
    ],
)
def test_pubmed_trial_label_only_exempts_a_matching_bibliographic_year(label, outcome, supported):
    claim = f"- {label}, recurrence: {outcome} [1]."
    quote = "The recurrence HR was 0.90."
    paper = dict(
        kind="PubMed", title="Follow-up study (SAMPLE)", detail="Journal · 2017", excerpt=quote
    )
    raw = json.dumps([dict(index=0, verdict="support", quote=quote)])
    for record in (paper, paper | {"kind": "Other"}, paper | {"detail": ""}):
        (row,) = review.validate_review(review.cited_claims(claim), [record], raw)
        assert row["claim"] == claim
        assert (row["verdict"] == "support") == (record == paper and supported)


@pytest.mark.parametrize(
    "label,expected",
    [
        ("- **Estimate (2019 Cochrane review, complete cases):**", True),
        ("- Updated review (2019),", True),
        ("- The 2019 review:", True),
        ("- Updated review (2018),", False),
        ("- Updated review (2019), 2019 participants,", False),
        ("- In 2019,", False),
        ("- The 2019 review at 5 years:", False),
    ],
)
def test_review_year_is_metadata_only_in_a_matching_edition_label(label, expected):
    claim = f"{label} RR 0.95 [1]"
    quote = "The review reported an RR of 0.95."
    paper = dict(
        kind="PubMed",
        title="Sleep study",
        detail="Cochrane Database Syst Rev · 2019",
        excerpt=quote,
    )
    raw = json.dumps([dict(index=0, verdict="support", quote=quote)])
    for source in [paper, paper | {"detail": "Other journal · 2019"}, paper | {"kind": "Other"}]:
        (row,) = review.validate_review(review.cited_claims(claim), [source], raw)
        assert (row["verdict"] == "support") == (source == paper and expected)


@pytest.mark.parametrize(
    "label,estimate,valid",
    [
        ("High dose (≥5 mg/day)", "0.70", True),
        ("Low dose (<5 mg/day)", "0.70", False),
        ("High dose (>5 mg/day)", "0.70", False),
        ("High dose (≥5 g/day)", "0.70", False),
        ("High dose (≥5 mg/week)", "0.70", False),
        ("High dose (≥5 mg/day)", "0.80", False),
        ("High dose (≥5 mg/day) after 2 years", "0.70", False),
    ],
)
def test_dose_definition_can_only_qualify_its_own_subgroup(label, estimate, valid):
    definition = (
        "The analysis compared high dose (≥ 5 mg per day) and low dose (< 5 mg per day) at 2 years."
    )
    result = "For the high dose studies the RR was 0.70 (95% CI 0.50 to 0.90)."
    claim = f"{label}: RR {estimate} (95% CI 0.50 to 0.90) [1]."
    assert bool(review.check_quantities(claim, [definition, result])) != valid
    assert review.check_quantities(claim, [definition, result.replace("0.90", "0.99")])


@pytest.mark.parametrize(
    "first,second,expected",
    [
        ('{"1":{"support":[1]}}', '{"0":{"support":[1]}}', "support"),
        ('{"0":{"support":[42]}}', '{"0":{"support":[42]}}', "unclear"),
        ('{"0":null}', None, "unclear"),
        ('{"0":{"conflict":[1]}}', None, "conflict"),
    ],
)
def test_pathway_review_retries_only_unusable_output(monkeypatch, first, second, expected):
    from asgiref.sync import async_to_sync

    calls = []

    async def generate(system, messages, *, stage, **kwargs):
        calls.append((stage, messages))
        yield first if stage == "review" else second

    monkeypatch.setattr(review, "generate", generate)
    turn = SimpleNamespace(
        status="running",
        plan=dict(
            orchestrated=True,
            checkpoint="approved",
            queries=[dict(pathwayFollowup=["approved"], retryResponse=True)],
        ),
        sources=[dict(kind="PubMed", excerpt="Keratinization was assessed in this study.")],
        answer="Keratinization was assessed in this study [1].",
    )
    rows, warning = async_to_sync(review.assess_citations)(turn, None)
    assert rows[0]["verdict"] == expected
    if second:
        assert [s for s, _ in calls] == ["review", "reviewRetry"]
        assert calls[0][1] == calls[1][1]
        assert "retried" in warning
    else:
        assert len(calls) == 1
