import json
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from solvio import review
from solvio.interpretation import interpretation_checks
from solvio.management.commands import benchmark_review
from solvio.sources import PUBMED, REPORTER, TRIALS, WEB


@pytest.mark.parametrize(
    "kind,claim,quote,reason",
    [
        (
            PUBMED,
            "Reminders improved retention.",
            "Reminders were associated with higher retention.",
            "causality",
        ),
        (
            PUBMED,
            "The groups were equivalent.",
            "There was no statistically significant difference.",
            "uncertainty",
        ),
        (PUBMED, "There was no effect.", "The change was nonsignificant.", "uncertainty"),
        (
            PUBMED,
            "Scores rose across all sites.",
            "The sample was restricted to one site.",
            "population",
        ),
        (PUBMED, "Scores fell.", "The protocol will measure scores.", "planned assessment"),
        (TRIALS, "Fatigue declined.", "Primary outcome: change in fatigue.", "trial description"),
        (
            REPORTER,
            "Reminders reduced attrition.",
            "Aim: compare reminder schedules.",
            "funding record",
        ),
        (
            PUBMED,
            "There may be bias, but attendance caused the drop.",
            "Attendance correlated with lower scores.",
            "causality",
        ),
        (
            PUBMED,
            "We cannot say reminders improved retention.",
            "Reminders were associated with higher retention.",
            None,
        ),
        (
            PUBMED,
            "Scores were not attributable to attendance.",
            "This was a cross-sectional analysis.",
            None,
        ),
        (
            PUBMED,
            "The groups did not differ significantly.",
            "The difference was not statistically significant.",
            None,
        ),
        (
            PUBMED,
            "Scores improved at follow-up.",
            "Scores improved at follow-up in this observational study.",
            None,
        ),
        (
            PUBMED,
            "The groups were equivalent.",
            "The prespecified equivalence criterion was met.",
            None,
        ),
        (
            PUBMED,
            "Results may not generalize across all sites.",
            "The sample was limited to one site.",
            None,
        ),
        (
            TRIALS,
            "The primary outcome is improved retention.",
            "The primary outcome is improved retention.",
            None,
        ),
        (
            REPORTER,
            "The project will evaluate whether retention improved.",
            "This proposal concerns retention.",
            None,
        ),
    ],
)
def test_interpretation_boundaries(kind, claim, quote, reason):
    flags = interpretation_checks(claim, quote, kind)
    if reason:
        assert len(flags) == 1 and reason in flags[0]
    else:
        assert flags == []


async def test_combined_flags_and_provenance(monkeypatch):
    quote = "Attendance was associated with a 4-point drop at week 8."
    claim = "Attendance caused a 4-point drop at month 8"
    calls = []

    async def proposals(*args, **kwargs):
        calls.append(kwargs["stage"])
        yield json.dumps(
            [
                dict(index=i, verdict="conflict" if i == 1 else "support", quote=quote)
                for i in [0, 1, 2, 3, 4, 5, 5]
            ]
        )

    monkeypatch.setattr(review, "generate", proposals)
    source = {"kind": PUBMED, "excerpt": quote}
    turn = SimpleNamespace(
        answer="\n".join(f"{claim} [{i}]." for i in range(1, 7)),
        sources=[
            source,
            source,
            {**source, "kind": WEB},
            {**source, "publicationAlerts": ["notice"]},
            {**source, "excerpt": "A different study reported a decrease."},
            source,
        ],
    )
    rows, warning = await review.assess(turn, SimpleNamespace(levels=[]))
    assert calls == ["review"]
    assert rows[0]["quote"] == "" and rows[0]["candidateQuote"] == quote
    assert "causality" in rows[0]["interpretationChecks"][0]
    assert "units" in rows[0]["quantityChecks"][0]
    assert "beyond the cited evidence" in warning
    assert [row["verdict"] for row in rows] == [
        "unclear",
        "conflict",
        "unclear",
        "unclear",
        "unclear",
        "unclear",
    ]
    assert rows[1]["quote"] == quote
    assert all(
        "candidateQuote" not in row and "interpretationChecks" not in row for row in rows[1:]
    )


def test_offline_review_never_resolves_routes(monkeypatch):
    monkeypatch.setattr(benchmark_review, "routes", lambda: pytest.fail("must not load routes"))
    stream = StringIO()
    call_command("benchmark_review", "--offline", stdout=stream)
    assert "Offline citation checks" in stream.getvalue()
    report = benchmark_review.offline_report()
    assert report["pairs"] == 26 and not report["falseAlarms"]
    assert report["missed"] == []


@pytest.mark.parametrize(
    "label,change,supported",
    [
        ("**Synthetic example 2:**", 3, True),
        ("**Record 2:**", 3, True),
        ("Example 2:", 3, True),
        ("**Synthetic example 4:**", 3, False),
        ("**Synthetic example 2:**", 5, False),
        ("**Treatment arm 2:**", 3, False),
    ],
)
def test_quantity_review_only_ignores_a_matching_record_label(label, change, supported):
    quote = "Fatigue decreased by 3 points at week 8."
    claim = f"- {label} “Fatigue decreased by {change} points at week 8” [2]."
    source = {"kind": PUBMED, "excerpt": quote}
    raw = json.dumps([{"index": 0, "verdict": "support", "quote": quote}])
    (row,) = review.validate_review(review.cited_claims(claim), [source, source], raw)
    assert (row["verdict"] == "support") is supported
    assert ("quantityChecks" in row) is not supported


@pytest.mark.parametrize(
    "text",
    [
        "Noninferiority proves equivalence.",
        "Non-inferiority alone demonstrates superiority.",
        "Opposite point estimates show a conflict.",
        "Non-overlapping confidence intervals prove different effects.",
        "Different significance levels establish a difference.",
        "HR 0.82 (95% CI 0.70 to 1.00) crosses the null.",
        "HR 0.82 (95% CI 0.70 to 1.00) excludes 1.",
        "The interval includes the null for RR 1.32 (95% CI 1.10 to 1.72).",
    ],
)
def test_explicit_overstatements_require_review(text):
    assert interpretation_checks(text, "Results were reported separately.", PUBMED)


@pytest.mark.parametrize(
    "text",
    [
        "Noninferiority does not imply superiority.",
        "Opposite point estimates alone cannot establish a difference.",
        "The trial demonstrated both noninferiority and superiority.",
        "HR 0.82 (95% CI 0.70 to 1.00) includes the null.",
        "The study includes 1 participant with missing data. HR 0.82 (95% CI 0.70 to 0.93).",
        "HR 1.12 (95% CI 0.90 to 1.59) crosses the null.",
        "HR 0.82 (95% CI 0.70 to 0.90) excludes 1.0.",
        "The mean difference 0.82 (95% CI 0.70 to 1.00) excludes the null.",
        "The intervals include 1.1 and 1.2 for HR 1.20 (95% CI 1.05 to 1.40).",
    ],
)
def test_qualified_or_supported_claims_do_not_trigger_comparison_warning(text):
    assert not interpretation_checks(text, "Results were reported separately.", PUBMED)


def test_all_cause_is_an_endpoint_without_weakening_causal_checks():
    passage = "Activity was associated with lower all-cause mortality."
    assert not interpretation_checks("All-cause mortality was lower.", passage, PUBMED)
    assert not interpretation_checks("The HR for all-cause mortality was 0.75.", passage, PUBMED)
    for claim in ("Activity prevents all-cause mortality.", "The exposures cause mortality."):
        assert any("causality" in note for note in interpretation_checks(claim, passage, PUBMED))


@pytest.mark.parametrize("label", ["Source 1 reports", "Source 2 reports"])
def test_leading_record_reference_must_match_citation(label):
    quote = "Mortality was lower at follow-up."
    source = dict(kind=PUBMED, excerpt=quote)
    row = review.validate_review(
        [dict(source=1, claim=f"{label} lower mortality [1].")],
        [source],
        "",
        selections=[dict(index=0, verdict="support", parts=[quote])],
    )[0]
    assert (row["verdict"] == "support") == label.startswith("Source 1")


@pytest.mark.parametrize(
    ("claim", "excerpt", "reason"),
    [
        (
            "The absolute risk dropped 2 percentage points.",
            "The adjusted hazard ratio was 2.",
            "effect scale",
        ),
        (
            "Scores increased over time.",
            "The cross-sectional analysis found higher scores.",
            "time contrast",
        ),
        (
            "The effect was replicated at every site.",
            "The multicenter trial reported an overall difference.",
            "replication",
        ),
        (
            "The rate of recurrent infections decreased.",
            "Time to first infection was significantly prolonged.",
            "endpoint",
        ),
    ],
)
def test_measurement_mismatch_withholds_model_support(claim, excerpt, reason):
    (row,) = review.validate_review(
        [{"claim": claim, "source": 1}],
        [{"kind": PUBMED, "excerpt": excerpt}],
        json.dumps([dict(index=0, verdict="support", quote=excerpt)]),
    )
    assert row["verdict"] == "unclear"
    assert row["candidateQuote"] == excerpt and reason in row["interpretationChecks"][0]


def test_design_check_considers_all_passages_within_one_citation():
    from solvio.interpretation import design_checks

    quote = "A multicenter trial reported an overall difference."
    assert not design_checks(
        "This does not imply the effect was replicated at every site.", [quote]
    )
    assert not design_checks(
        "The effect was replicated at every site.",
        [quote, "Each site separately confirmed the effect."],
    )
    assert not design_checks(
        "Absolute risk fell 3 percentage points.",
        ["The hazard ratio was 0.8.", "The absolute risk fell 3 percentage points."],
    )
    assert not design_checks(
        "The total number of infections decreased.",
        ["Time to first infection increased.", "The total number of infections also fell."],
    )
