import io
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError

from solvio import cohort_discussion as discussion

FIRST = "Mobility increased by 3 points at week 8."
OTHER = "Mobility decreased by 4 points at week 8."


def source(number, text):
    return {"kind": "PubMed", "key": f"PMID {number}", "excerpt": text, "title": "Sample"}


def draft(finding=FIRST):
    return discussion.Draft(
        interpretation="The groups differ.",
        studies=[
            discussion.Study(record=1, passage=1, finding=finding, comparison="Check timing.")
        ],
    )


def check(verdict="support", challenge=None):
    return discussion.Audit(
        checks=[
            discussion.Check(
                record=1, verdict=verdict, reason="Check the direction.", challenge=challenge
            )
        ]
    )


def test_cohort_support_on_paired_pubmed_fixtures():
    cases = json.loads((settings.ROOT / "benchmarks" / "citation_checks.json").read_bytes())
    for case in cases:
        if case["kind"] != "PubMed":
            continue
        for key, expected in (("control", "support"), ("error", "unclear")):
            (row,) = discussion.assess(draft(case[key]), check(), [source(1, case["quote"])])
            assert row["verdict"] == expected, case["id"]


@pytest.mark.parametrize(
    ("other", "signal"),
    [
        (OTHER, "opposite"),
        (OTHER.replace("8", "9"), "context"),
        (OTHER.replace("points", "mm"), "context"),
        (OTHER.replace("decreased", "increased"), None),
        ("No significant difference was detected.", None),
        ("Mobility may have decreased by 4 points at week 8.", None),
        ("Sleep decreased by 4 points at week 8.", None),
    ],
)
def test_searches_beyond_draft_without_conflating_endpoints(other, signal):
    sources = [source(1, FIRST), source(2, "Unrelated."), source(3, "Results. " + other)]
    (link,) = discussion.assess(draft(), check(), sources)
    if not signal:
        assert not link["contrasts"]
    else:
        (pair,) = link["contrasts"]
        assert pair["record"] == 3 and pair["passage"] == 2 and pair["quote"] == other
        assert pair["signal"] == signal and not pair["proposed"]


def test_ambiguous_challenge_and_shared_trial_are_not_claimed_as_conflicts():
    audit = check(challenge=discussion.Challenge(record=2, passage=1))
    sources = [source(1, FIRST), source(2, "Mixed results across outcomes.")]
    (link,) = discussion.assess(draft(), audit, sources)
    assert link["contrasts"][0]["signal"] == "unclear"
    sources[1]["excerpt"] = OTHER
    for item in sources:
        item["title"] = "NCT12345678"
    (link,) = discussion.assess(draft(), audit, sources)
    assert link["contrasts"][0]["signal"] == "overlap"


@pytest.mark.parametrize(
    "bad",
    [
        {"record": 1, "passage": 1},
        {"record": 2, "passage": 2},
        {"record": True, "passage": 1},
        {"record": 3, "passage": 1},
        {"record": 4, "passage": 1},
    ],
)
def test_audit_requires_complete_unique_votes_and_eligible_challenges(bad):
    sources = [source(1, FIRST), source(2, OTHER), source(3, OTHER) | {"publicationAlerts": [{}]}]
    vote = check().checks[0].model_dump()
    for votes in [[], [vote, vote], [vote | {"challenge": bad}], [vote | {"reason": "See [99]"}]]:
        with pytest.raises(ValueError):
            discussion.parse_audit(json.dumps({"checks": votes}), draft(), sources)


def turn():
    return SimpleNamespace(
        sources=[source(1, FIRST), source(2, OTHER)],
        searches=[],
        question="Compare?",
        created=datetime.now(UTC),
        provider="ollama",
        model="ergo:cloud",
        reasoning="default",
        plan={
            "terms": ["mobility"],
            "cohortEvidence": {
                "digest": "a" * 64,
                "data": {
                    "synthetic": True,
                    "endpoint": "Mobility",
                    "unit": "points",
                    "method": "arithmetic mean",
                    "reference": 1,
                    "cohorts": [
                        {
                            "group": 1,
                            "included": 10,
                            "excluded": 0,
                            "mean": 2.25,
                            "interval95": [1, 3],
                            "difference": 0,
                        },
                        {
                            "group": 2,
                            "included": 8,
                            "excluded": 2,
                            "mean": 3.25,
                            "interval95": None,
                            "difference": 1,
                        },
                    ],
                },
            },
        },
    )


@pytest.mark.parametrize("audit", [None, check("conflict"), check("unclear"), check()])
def test_no_unreviewed_or_directionally_reversed_claim_enters_discussion(audit):
    subject = turn()
    claim = "Mobility decreased by 3 points at week 8."
    answer = discussion.publish(subject, draft(claim), audit)
    assert "Withheld 1" in answer and claim not in answer and "Check timing." not in answer
    assert "Possible conflict [1] [2]" in answer and "Synthetic example" in answer
    assert "Missing observations" in answer and "95% interval unavailable" in answer


def test_replay_rebuilds_markdown_and_detects_changes(tmp_path):
    subject = turn()
    discussion.publish(subject, draft(), check())
    report = subject.plan["cohortEvidence"]["discussion"]
    path = tmp_path / "discussion.json"
    path.write_text(report["replay"])
    result = io.StringIO()
    call_command("replay_discussion", str(path), stdout=result)
    assert result.getvalue() == report["markdown"] and FIRST in report["markdown"]
    for edit in ("verdict", "source", "markdown"):
        package = json.loads(report["replay"])
        if edit == "verdict":
            package["inputs"]["audit"]["checks"][0]["verdict"] = "conflict"
        elif edit == "source":
            package["inputs"]["sources"][0]["excerpt"] = "Changed."
        else:
            package["markdown"] += "New finding."
        path.write_text(json.dumps(package))
        with pytest.raises(CommandError):
            call_command("replay_discussion", str(path))


@pytest.mark.parametrize(
    "text", ["There were 18 participants.", "In all, 18 unique patients contributed."]
)
def test_group_counts_cannot_be_pooled_even_when_model_approves(text):
    proposal = draft()
    proposal.interpretation = text
    audit = check()
    audit.localSupported = True
    answer = discussion.publish(turn(), proposal, audit)
    assert text not in answer and "unique participants" in answer


def test_verified_local_interpretation_and_unavailable_review():
    audit = check()
    audit.localSupported = True
    assert "The groups differ." in discussion.publish(turn(), draft(), audit)
    assert "The groups differ." not in discussion.publish(turn(), draft(), None)
