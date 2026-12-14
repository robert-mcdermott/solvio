import json
from types import SimpleNamespace

import pytest

from solvio import agent, study_review
from solvio.outbound import AccessChanged
from solvio.study_passages import OUTCOME_FIELDS, split_passages

DOWN = "Mean fatigue fell by 4 points at week 8."
UP = "At week 8, mean fatigue increased by 2 points."


def build(*results, **changes):
    sources = [
        dict(kind="PubMed", key=f"PMID {n}", excerpt=f"Sample {n}. " + result)
        for n, result in enumerate(results, 1)
    ]
    for field, values in changes.items():
        for source, value in zip(sources, values, strict=True):
            source[field] = value
    selected = {n: split_passages(s["excerpt"]) for n, s in enumerate(sources, 1)}
    fields = [
        dict.fromkeys(OUTCOME_FIELDS) | {"outcomes": 2 if result else None} for result in results
    ]
    return sources, selected, fields


def compare(*results, **changes):
    sources, selected, fields = build(*results, **changes)
    table = study_review.snapshot(selected, [], fields, template="outcomes", sources=sources)
    return table["comparison"]["pairs"]


@pytest.mark.parametrize(
    "result,expected",
    [
        (UP, "opposite"),
        ("Mean fatigue increased from 2.5 to 4.5 points at week 8.", "opposite"),
        ("Mean fatigue increased from 4.5 to 2.5 points at week 8.", "unclear"),
        ("Mean fatigue rose from 4 to 4 points at week 8.", "unclear"),
        ("Mean scores rose by 2 points at week 8.", "unclear"),
        ("Mean fatigue never increased at week 8.", "unclear"),
        ("Mean fatigue rose by 1 point at week 8.", "opposite"),
        ("Mean fatigue decreased by 3 points after 8 weeks.", "same"),
        ("Mean fatigue rose by 4 points at month 8.", "context"),
        ("Mean fatigue rose by 2 points.", "context"),
        ("Mean fatigue rose by 2 percent at week 8.", "context"),
        ("Mean pain rose by 4 points at week 8.", "different"),
        ("Mean fatigue did not increase at week 8.", "unclear"),
        ("Mean fatigue will be assessed at week 8.", "unclear"),
        ("Mean fatigue rose by 0 points at week 8.", "unclear"),
        ("Mean fatigue rose by -4 points at week 8.", "unclear"),
        ("Mean fatigue rose by 2 points at weeks 8 and 12.", "unclear"),
        ("Mean fatigue rose in controls but fell in the intervention arm.", "unclear"),
        ("Mean fatigue and pain rose by 3 points at week 8.", "unclear"),
        ("No significant difference was detected.", "unclear"),
        ("Survey completion increased to 80%.", "unclear"),
        ("", "unclear"),
    ],
)
def test_signal_requires_a_single_observed_direction(result, expected):
    (pair,) = compare(DOWN, result)
    assert pair["signal"] == expected
    if expected == "opposite":
        assert pair["directions"] == ["down", "up"] and pair["outcome"] == "mean fatigue"


@pytest.mark.parametrize(
    "attrs",
    [
        {"doi": ["10.1000/DEMO", "10.1000/demo"]},
        {"pmid": ["123", "123"]},
        {"key": ["duplicate", "duplicate"]},
    ],
)
def test_possible_duplicate_blocks_opposition(attrs):
    assert compare(DOWN, UP, **attrs)[0]["signal"] == "overlap"
    assert compare(DOWN + " NCT00000001.", UP + " nct00000001.")[0]["signal"] == "overlap"


def test_inconsistent_window_and_plans_are_not_opposing_results():
    sources, selected, fields = build(DOWN + " At week 12, follow-up ended.", UP)
    fields[0]["window"] = 3

    def signal():
        return study_review.snapshot(selected, [], fields, template="outcomes", sources=sources)[
            "comparison"
        ]["pairs"][0]["signal"]

    assert signal() == "context"
    fields[0]["planned"] = 2
    assert signal() == "unclear"


def test_pairs_trace_nonconsecutive_records_and_validate_before_synthesis():
    sources, _, _ = build(DOWN, UP, UP, "", DOWN, UP)
    sources[1]["publicationAlerts"] = [{"kind": "correction"}]
    turn = SimpleNamespace(
        mode="investigation",
        question="Compare changes",
        attachment=None,
        plan={"studyReview": True, "studyTemplate": "outcomes"},
        sources=sources,
        project_context={},
        searches=[{"citations": [1, 2, 3, 4, 5, 6]}],
    )
    selected, skipped = study_review.selection(turn)
    fields = [dict.fromkeys(OUTCOME_FIELDS) | {"outcomes": 2 if i != 4 else None} for i in selected]
    table = study_review.snapshot(selected, skipped, fields, template="outcomes", sources=sources)
    turn.plan["studyTable"] = table
    pairs = table["comparison"]["pairs"]
    assert len(pairs) == 10 and pairs[0]["left"] == 1 and pairs[0]["right"] == 3
    assert all(2 not in [p["left"], p["right"]] for p in pairs)
    payload = json.loads(agent.dialogue(turn, [])[0]["content"])
    assert [item["records"] for item in payload["crossStudyChecks"]] == [
        [1, 3],
        [1, 6],
        [3, 5],
        [5, 6],
    ]
    assert "Sample 2." not in json.dumps(payload)
    pairs[0]["reason"] = "Invented comparison"
    with pytest.raises(AccessChanged):
        agent.dialogue(turn, [])
    # Old reviews have no pair annotations and reopen without inferred changes.
    del table["comparison"]
    assert "crossStudyChecks" not in json.loads(agent.dialogue(turn, [])[0]["content"])


def test_trial_mentions_in_titles_are_specific_and_preserve_legacy_comparisons():
    sources, selected, fields = build(
        DOWN, UP + " ISRCTN12345678.", title=["Study isrctn12345678", "Follow-up"]
    )
    turn = SimpleNamespace(
        mode="investigation",
        question="Compare",
        attachment=None,
        project_context={},
        searches=[{"citations": [1, 2]}],
        sources=sources,
        plan={"studyReview": True, "studyTemplate": "outcomes"},
    )
    for version in (1, 2, 3):
        table = study_review.snapshot(
            selected, [], fields, template="outcomes", sources=sources, comparison_version=version
        )
        turn.plan["studyTable"] = table
        (pair,) = table["comparison"]["pairs"]
        assert pair["signal"] == ("overlap" if version >= 2 else "opposite")
        payload = json.loads(agent.dialogue(turn, [])[0]["content"])
        assert ("ISRCTN12345678" in payload["crossStudyChecks"][0]["prompt"]) == (version >= 2)
        if version < 3:
            assert "groups" not in table["comparison"]
    assert table["comparison"]["groups"] == [
        {"signal": "Shared trial mention ISRCTN12345678", "records": [1, 2]}
    ]
    table["comparison"]["groups"][0]["records"].append(3)
    with pytest.raises(AccessChanged):
        study_review.checked_records(turn)
    table["comparison"]["version"] = 4
    with pytest.raises(AccessChanged):
        study_review.checked_records(turn)


def test_overlap_groups_are_direct_not_transitive():
    from solvio.study_comparison import overlap_preview

    papers = [
        {"pmid": "1", "title": "NCT12345678", "excerpt": "Primary study."},
        {
            "pmid": "2",
            "title": "Follow-up",
            "excerpt": "nct12345678, ISRCTN12345678 and NCT12345678.",
        },
        {"pmid": "3", "title": "ISRCTN12345678", "excerpt": "Separate report."},
        {"pmid": "4", "title": "NCT123456789", "excerpt": "Separate   report."},
        {"pmid": "5", "title": "XNCT12345678", "excerpt": "Another record."},
    ]
    assert overlap_preview(papers) == [
        {"signal": "Shared trial mention ISRCTN12345678", "pmids": ["2", "3"]},
        {"signal": "Shared trial mention NCT12345678", "pmids": ["1", "2"]},
        {"signal": "Matching abstract excerpt", "pmids": ["3", "4"]},
    ]


def test_population_groups_preserve_source_numbers_without_inferred_links():
    sources, _, _ = build(DOWN, UP, UP, DOWN, DOWN)
    for i, mentions in enumerate(
        ["NCT00000001", "NCT00000001", "NCT00000001 NCT00000002", "NCT00000002", ""]
    ):
        sources[i]["title"] = mentions
    selected = {i: split_passages(sources[i - 1]["excerpt"]) for i in (1, 3, 4, 5)}
    fields = [dict.fromkeys(OUTCOME_FIELDS) | {"outcomes": 2} for _ in selected]
    result = study_review.snapshot(selected, [], fields, template="outcomes", sources=sources)[
        "comparison"
    ]
    assert result["version"] == 3
    assert result["groups"] == [
        {"signal": "Shared trial mention NCT00000001", "records": [1, 3]},
        {"signal": "Shared trial mention NCT00000002", "records": [3, 4]},
    ]
    assert {(p["left"], p["right"]) for p in result["pairs"] if p["signal"] == "overlap"} == {
        (1, 3),
        (3, 4),
    }
