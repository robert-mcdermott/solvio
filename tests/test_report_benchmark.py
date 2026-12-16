import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from solvio import investigation_report as report
from solvio.management import report_benchmark as bench
from solvio.sources import PUBMED


def run(folder, *args):
    out = StringIO()
    call_command("benchmark_reports", str(folder), "--json", *args, stdout=out)
    return json.loads(out.getvalue())


def part(number, text):
    source = {"kind": PUBMED, "key": f"PMID {number}", "title": f"Study {number}", "excerpt": text}
    statement = text.rstrip(".") + " [1]"
    review = {
        "id": str(number),
        "created": "2026",
        "reviewer": {},
        "notice": "",
        "checks": [{"source": 1, "claim": statement, "verdict": "support", "quote": text}],
    }
    return {
        "id": str(number),
        "parent": str(number - 1) if number > 1 else None,
        "model": {},
        "plan": {"discovery": bench.LIMITS.copy()},
        "question": f"Question {number}",
        "answer": statement,
        "sources": [source],
        "searches": [{"kind": PUBMED, "count": 1, "citations": [1]}],
        "assessments": [review],
    }


def save(folder, rounds):
    replay = report.package({"schema": report.SCHEMA, "rounds": rounds})["replay"]
    (folder / "pair.json").write_text(json.dumps(replay))


@pytest.fixture
def pair(tmp_path, monkeypatch):
    a, b = (
        part(1, "Mobility increased by 4 points at week 8."),
        part(2, "Mobility declined by 3 points at week 8."),
    )
    b["sources"].append(a["sources"][0])
    b["searches"].append({"kind": PUBMED, "error": "test outage"})
    case = {
        "id": "pair",
        "questions": [a["question"], b["question"]],
        "references": ["1", "2"],
        "opposite": True,
    }
    fixture = tmp_path / "cases.json"
    fixture.write_text(json.dumps([case, dict(case, id="missing", opposite=False)]))
    monkeypatch.setattr(bench, "FIXTURE", fixture)
    save(tmp_path, [a, b])
    return a, b


def test_separate_coverage_from_verified_links_and_keep_missing_cases(pair, tmp_path):
    result = run(tmp_path)
    first, missing = result["results"]
    assert result["summary"]["completed"]["rate"] == 0.5
    assert result["summary"]["retrieved"]["rate"] == 0.5
    assert first["records"] == 2 and first["repeats"] == 1
    assert first["inFindings"] == first["cited"] == ["1", "2"]
    assert first["citationLinks"]["hits"] == 2
    assert first["failedSearches"] == 1
    assert result["summary"]["oppositionDetected"]["rate"] == 1
    assert result["summary"]["falseOpposition"]["rate"] is None
    assert missing["oppositionSignal"] is None
    assert missing["missedInSearch"] == ["1", "2"]
    assert missing["notCited"] == missing["heldForReview"] == []
    assert result["independent"] is None
    assert "Mobility" not in str(result)


def test_invalid_reference_and_disagreement_do_not_become_findings(pair, tmp_path):
    a, b = pair
    a["answer"] += "\nAnother claim [9]"
    r = b["assessments"][0]
    b["assessments"].append(dict(r, id="3", checks=[dict(r["checks"][0], verdict="conflict")]))
    save(tmp_path, [a, b])
    row = run(tmp_path)["results"][0]
    assert row["citationLinks"]["hits"] == 2 and row["citationLinks"]["total"] == 3
    assert row["inFindings"] == ["1"]
    assert row["heldForReview"] == ["2"]
    assert row["cited"] == ["1", "2"]


def test_incomplete_and_changed_replay(pair, tmp_path):
    a, _ = pair
    save(tmp_path, [a])
    result = run(tmp_path, "--case", "pair")["results"][0]
    assert not result["complete"] and result["oppositionSignal"] is None
    path = tmp_path / "pair.json"
    path.write_text(path.read_text().replace("Question 1", "Modified"))
    with pytest.raises(CommandError):
        run(tmp_path)
    a["question"] = "Another topic"
    save(tmp_path, [a])
    with pytest.raises(CommandError):
        run(tmp_path)


def test_two_reviews_bind_to_exact_run_and_separate_skips_and_disagreements(pair, tmp_path):
    packet = run(tmp_path, "--packet")
    assert "expectedOpposition" not in str(packet) and "verdict" not in str(packet)
    assert packet["evidence"]["pair"]["claims"]["r2-s1"]["citations"][0]["key"] == "PMID 2"

    def form(name, first, second):
        path = tmp_path / name
        answers = {"pair": {"r1-s1": first, "r2-s1": second, "comparison": "support"}}
        path.write_text(json.dumps(dict(packet, reviewer=name, answers=answers)))
        return str(path)

    left = form("one", "flag", "skip")
    right = form("two", "support", "support")
    scores = run(tmp_path, "--reviews", left, right)["independent"]
    assert scores["disagreements"] == [["pair", "r1-s1"]]
    assert scores["skipped"] == [["pair", "r2-s1"]]
    assert scores["comparisonAdequate"]["rate"] == 1
    assert scores["supportedAccepted"]["rate"] is None
    with pytest.raises(CommandError):
        run(tmp_path, "--reviews", left, left)
    packet["evidence"]["pair"]["questions"][0] = "Replaced"
    with pytest.raises(CommandError):
        run(tmp_path, "--reviews", left, form("three", "flag", "flag"))


def test_cases_use_distinct_papers_outside_trial_development_suite():
    cases = json.loads(bench.FIXTURE.read_bytes())
    trial_ids = {
        case["pmid"]
        for case in json.loads((bench.FIXTURE.parent / "public_trials.json").read_bytes())
    }
    ids = [pmid for case in cases for pmid in case["references"]]
    assert len(set(ids)) == 2 * len(cases) and not trial_ids.intersection(ids)
    assert {case["opposite"] for case in cases} == {True, False}
    for case in cases:
        assert len(case["questions"]) == 2
        assert not any(uid in str(case["questions"]) for uid in ids)
