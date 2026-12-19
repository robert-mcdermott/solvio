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
    assert result["summary"]["bothRoundsWithEvidence"] == {"hits": 1, "total": 2, "rate": 0.5}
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


def test_uncited_comparison_hold_is_distinct_from_missing_search(pair, tmp_path):
    a, b = pair
    b["question"] = "What do pooled analyses find for 4000 versus 1000 steps?"
    b["sources"][0].update(
        title="Systematic review of daily steps",
        excerpt="Walking 4,000 versus 1,000 steps.",
        publicationAlerts=[dict(kind="correction", pmid="87")],
    )
    b["plan"]["contrastHolds"] = [1]
    b["answer"] = "Review pending."
    b["assessments"][0]["checks"] = []
    save(tmp_path, [a, b])
    case = dict(
        id="pair", questions=[a["question"], b["question"]], references=["1", "2"], opposite=False
    )
    result, *_ = bench.evaluate_case(case, tmp_path / "pair.json")
    assert result["correctionHolds"] == result["notCited"] == ["2"]
    assert not result["missedInSearch"]
    assert result["inFindings"] == ["1"]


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


def test_masked_claim_review_binds_case_set_and_hides_acceptance(pair, tmp_path):
    a, b = pair
    b["assessments"][0]["checks"] = []
    save(tmp_path, [a, b])
    marker = tmp_path / "manifest.json"
    marker.write_text(json.dumps({"sha256": bench.digest(bench.load_cases())}))
    flags = ["--blind", "--manifest", str(bench.FIXTURE)]
    packet = run(tmp_path, *flags, "--packet")
    assert len(packet["answers"]) == 2 and packet == run(tmp_path, *flags, "--packet")
    for leak in (
        "findings",
        "referencePMIDs",
        "opposite",
        "r1-s1",
        "verdict",
        "questions",
        "comparisonAdequate",
    ):
        assert leak not in str(packet)
    assert all(len(key) == 20 for key in packet["evidence"])
    paths = []
    for reviewer in ["first", "second"]:
        path = tmp_path / reviewer
        path.write_text(
            json.dumps(
                dict(
                    packet,
                    reviewer=reviewer,
                    answers={k: {"claim": "support"} for k in packet["answers"]},
                )
            )
        )
        paths.append(str(path))
    scores = run(tmp_path, *flags, "--reviews", *paths)["independent"]
    assert scores["jointlyRated"]["hits"] == 2
    assert scores["supportedRecovered"]["rate"] == 0.5
    assert scores["flaggedAccepted"]["hits"] == 0
    assert scores["comparisonAdequate"]["rate"] is None
    with pytest.raises(CommandError):
        run(tmp_path, *flags[1:], "--reviews", *paths)
    marker.write_text("{}")
    with pytest.raises(CommandError):
        run(tmp_path, *flags, "--packet")


@pytest.mark.parametrize(
    "change",
    [
        {"id": "../case"},
        {"id": "attempts"},
        {"opposite": 1},
        {"references": ["12", "12"]},
        {"questions": ["a", "a"]},
    ],
)
def test_invalid_private_cases_fail_before_replay(pair, tmp_path, change):
    data = bench.load_cases()
    data[0].update(change)
    bench.FIXTURE.write_text(json.dumps(data))
    with pytest.raises(CommandError):
        run(tmp_path)


async def test_cloud_readers_see_only_blinded_evidence_and_skip_invalid_batches(monkeypatch):
    from types import SimpleNamespace

    from benchmarks import report_readers

    packet = {
        "version": "v",
        "reviewer": "",
        "evidence": {str(n): {"statement": "Public claim", "citations": []} for n in range(4)},
        "answers": {str(n): {"claim": None} for n in range(4)},
    }
    calls = []

    async def ask(prompt, payload, route, stage, model, **options):
        assert stage == "review" and options == {"passages": True}
        assert payload == {k: packet["evidence"][k] for k in payload}
        calls.append(list(payload))
        if len(calls) == 1:
            return {"0": "flag", "1": "unknown", "2": "support"}
        return {"3": "support", "extra": "support"}

    monkeypatch.setattr(report_readers.orchestrator, "ask", ask)
    result = await report_readers.read(packet, SimpleNamespace(fingerprint="abc"))
    assert calls == [["0", "1", "2"], ["3"]]
    assert result["reviewer"] == "model_abc"
    assert [v["claim"] for v in result["answers"].values()] == ["flag", "skip", "support", "skip"]
    assert packet["answers"]["0"]["claim"] is None


def test_three_round_denominators_and_partial_replay(pair, tmp_path):
    a, b = pair
    c = part(3, "Mobility increased by 2 points at week 8.")
    case = bench.load_cases()[0]
    case["questions"].append(c["question"])
    case["references"].append("3")
    bench.FIXTURE.write_text(json.dumps([case]))
    before = run(tmp_path)["summary"]
    assert before["roundsWithEvidence"]["total"] == 3
    assert before["allRoundsWithEvidence"]["hits"] == 0
    save(tmp_path, [a, b, c])
    after = run(tmp_path)["summary"]
    assert after["allRoundsWithEvidence"]["hits"] == 1
    assert after["retrieved"]["total"] == 3


@pytest.mark.parametrize("status", ["checked", "unavailable", None])
def test_arm_scores_distinguish_missing_audit_from_clean_audit(status):
    from benchmarks.arm_verification import check_round

    estimate = "HR 0.75 (95% CI 0.55 to 0.95)"
    study = part(1, "Overall survival, " + estimate + ".")
    study["model"] = dict(provider="anthropic", model="test")
    if status:
        study["plan"]["conclusionAudit"] = {"status": status}
        if status == "checked":
            study["plan"]["conclusionAudit"]["issues"] = []
    entries, mapping = report.index_sources([study])
    row = check_round(study, entries, mapping[0], ["1"], {"1": {"effect": estimate}})
    assert row["provider"] == "anthropic"
    assert row["cited"] == ["1"]
    assert row["audit"] == (status or "missing")
    assert row["issues"] == ([] if status == "checked" else None)
