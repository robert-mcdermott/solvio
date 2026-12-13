"""A claim must preserve which outcome changed and which sites contributed."""

import json

import pytest

from solvio.interpretation import adjacent_site_limit, interpretation_checks
from solvio.quantities import outcome_checks
from solvio.review import cited_claims, validate_review
from solvio.sources import PUBMED


@pytest.mark.parametrize(
    ("passage", "claim", "count"),
    [
        (
            "At week 8, mean fatigue fell by 3.5 points while pain rose by 2 points.",
            "Mean fatigue fell by 2 points.",
            1,
        ),
        (
            "Survey completion rose by 15% and retention rose by 10%.",
            "Retention grew by 15 percent and survey completion grew by 10%.",
            2,
        ),
        (
            "Nausea declined by 1 point. Sleep disturbance dropped by 3 points.",
            "Sleep disturbance decreased by 1 point.",
            1,
        ),
        (
            "Retention rose by 10 percentage points, response rose by 12 percentage points.",
            "Response increased by 10 percentage points.",
            1,
        ),
        (
            "Fatigue fell by 4 points and pain fell by 2 points.",
            "Pain fell by 2 points and fatigue fell by 4 points.",
            0,
        ),
        (
            "Fatigue fell by 4 points and pain fell by 2 points.",
            "Pain fell by 4 percent.",
            0,
        ),
        (
            "Fatigue fell by 4 points and pain fell by 2 points.",
            "Anxiety fell by 4 points.",
            0,
        ),
        (
            "Pain fell by 2 points. Pain fell by 4 points. Fatigue fell by 3 points.",
            "Pain fell by 3 points.",
            0,
        ),
        (
            "Fatigue fell by 4 points and pain fell by 2 points.",
            "Sleep and pain fell by 4 points.",
            0,
        ),
        (
            "Fatigue fell by 4 points and pain fell by 2 points.",
            "Pain and fatigue fell by 4 and 2 points, respectively.",
            0,
        ),
        (
            "Pain fell by 2 points. Sleep fell by 4 points.",
            "Pain fell by 4 points and pain fell by 2 points.",
            0,
        ),
    ],
)
def test_outcome_assignments(passage, claim, count):
    checks = outcome_checks(claim, passage)
    assert len(checks) == count
    assert all("outcome" in check for check in checks)


@pytest.mark.parametrize(
    "passage,claim,flag",
    [
        ("Rural sites returned no data.", "Data were obtained from every site.", True),
        ("One hospital failed to submit any reports.", "All hospitals submitted reports.", True),
        ("Two centres did not respond.", "Each centre responded.", True),
        ("One clinic was excluded from analysis.", "All clinics were analyzed.", True),
        ("Two sites did not provide follow-up data.", "Not every site responded.", False),
        ("Hospitals submitted no reports.", "All hospitals submitted no reports.", False),
        ("Some sites did not respond.", "All sites were invited.", False),
        ("One hospital was excluded from analysis.", "All hospitals returned data.", False),
        ("Two sites did not report adverse events.", "All sites submitted surveys.", False),
        ("One site did not return surveys.", "All responding sites provided data.", False),
        ("Several sites returned no data.", "It is unclear whether all sites responded.", False),
    ],
)
def test_site_participation(passage, claim, flag):
    checks = interpretation_checks(claim, passage, PUBMED)
    assert any("site coverage" in check for check in checks) is flag


def test_context_is_scoped_to_each_verified_passage():
    narrow = "Responses were collected at the central clinic."
    full = narrow + " Satellite clinics did not return questionnaires."
    outcome = "Sleep fell by 2 points and anxiety fell by 4 points."
    rows = validate_review(
        cited_claims("All clinics returned surveys [1] [2].\nAnxiety fell by 2 points [3]."),
        [{"kind": PUBMED, "excerpt": quote} for quote in (full, full, outcome)],
        json.dumps(
            [
                dict(index=i, quote=quote, verdict="support")
                for i, quote in enumerate((narrow, full, outcome))
            ]
        ),
    )
    assert rows[0]["verdict"] == "unclear" and rows[0]["candidateQuote"] == narrow
    assert rows[0]["siteContext"] == "Satellite clinics did not return questionnaires."
    assert "siteContext" not in rows[1] and "siteContext" not in rows[2]
    assert rows[1]["verdict"] == "unclear" and rows[1]["candidateQuote"] == full
    assert "site coverage" in rows[1]["interpretationChecks"][0]
    assert rows[2]["verdict"] == "unclear" and rows[2]["candidateQuote"] == outcome
    assert "anxiety" in rows[2]["quantityChecks"][0]


def test_adjacent_limits_require_unique_location_and_clear_boundaries():
    claim = "All hospitals provided data."
    selected = "Follow-up data came from urban hospitals."
    limit = "Rural hospitals returned no data."
    assert adjacent_site_limit(claim, selected, f"{limit} {selected}") == limit
    assert adjacent_site_limit(claim, selected, f"{selected} {limit}") == limit
    for excerpt in (
        f"{selected} {limit} {selected}",
        f"{selected} Another visit was scheduled. {limit}",
        f"{selected} {limit.rstrip('.')}",
        f"{selected} " + "Additional " * 21 + limit,
        f"{limit} No missingness was reported at baseline. {selected}",
    ):
        assert adjacent_site_limit(claim, selected, excerpt) is None
    assert (
        adjacent_site_limit("Not all hospitals provided data.", selected, f"{selected} {limit}")
        is None
    )


def test_context_cannot_rescue_or_modify_unverified_proposals():
    quote = "Survey data came from the central clinic."
    excerpt = quote + " Satellite clinics submitted no reports."
    sources = [{"kind": PUBMED, "excerpt": excerpt}, {"kind": PUBMED, "excerpt": quote}]
    pairs = cited_claims("All clinics provided reports [1] [2].")
    conflict, supported = validate_review(
        pairs,
        sources,
        json.dumps(
            [
                dict(index=0, quote=quote, verdict="conflict"),
                dict(index=1, quote=quote, verdict="support"),
            ]
        ),
    )
    assert conflict["verdict"] == "conflict" and supported["verdict"] == "support"
    assert "siteContext" not in conflict and "siteContext" not in supported
    for proposed in (quote, "An unmatched sentence from a different clinic."):
        entry = dict(index=0, quote=proposed, verdict="support")
        raw = [entry, entry] if proposed == quote else [entry]
        row = validate_review(pairs, sources, json.dumps(raw))[0]
        assert row["verdict"] == "unclear" and "siteContext" not in row
