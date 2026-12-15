import hashlib
import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from solvio import adaptive, evidence, providers
from solvio.catalog import routes
from solvio.management.trial_investigations import FIXTURE, evaluate
from solvio.meter import Meter
from solvio.outbound import before_inference


def test_offline_replay_scores_real_checkpoints_and_passage_suggestions(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected external call")

    monkeypatch.setattr(providers, "generate", forbidden)
    monkeypatch.setattr(adaptive, "generate", forbidden)
    monkeypatch.setattr(evidence, "retrieve", forbidden)
    output = StringIO()
    call_command("benchmark_investigations", "--suite", "trials", "--json", stdout=output)
    report = json.loads(output.getvalue())
    assert report["fixtureSha256"] == hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    assert report["route"] is None
    rows = {row["case"]: row for row in report["results"]}
    assert len(rows) == len(report["results"]) == 12
    summary = report["summary"]
    assert summary["modelCalls"] == summary["unavailableDecisions"] == 0
    assert summary["searches"] == 23 and summary["outages"] == 1
    assert summary["passed"]["hits"] == 12
    assert summary["clarification"]["hits"] == 2
    assert summary["primary"]["hits"] == summary["window"]["hits"] == 7
    assert rows["two-studies"]["papers"] == ["a2"]
    assert rows["find-original"]["actions"] == ["search", "trace"]
    assert rows["find-original"]["retrieved"] == ["b1", "b2", "NCT99010003"]
    assert rows["find-original"]["searches"][1]["duplicates"] == 1
    assert rows["separate-visit"]["passages"] == {"primary": 1, "window": 2}
    assert rows["unspecified-outcome"]["passages"] == {"primary": None, "window": None}
    assert rows["pooled-abstract"]["clarification"] == "registration"
    assert rows["no-gain"]["stop"] == "noGain"
    assert rows["mention-only"]["searches"][-1]["count"] == 1
    assert rows["mention-only"]["retrieved"] == ["g1"]
    assert rows["registry-outage"]["searches"][-1]["count"] is None
    assert not rows["registry-outage"]["comparison"]
    for private in ("Birch", "symptom", "https://", "excerpt"):
        assert private not in output.getvalue()


async def test_live_mode_sends_only_planner_context_and_meters_each_stage(monkeypatch):
    seen = []

    async def model(system, messages, *, stage, route, planning):
        assert planning
        await before_inference(stage)
        Meter(route, stage).report(20, 5)
        context = json.loads(messages[0]["content"])
        assert not {"expected", "decisions", "primary", "window"} & context.keys()
        seen.append((stage, context["remaining"], context["newRecords"]))
        if stage == "followup":
            assert not context["trialCandidates"]
            assert "NCT99010003" not in messages[0]["content"]
            yield '{"action":"search","tool":"search_pubmed","basis":1,"gap":"registration","terms":["Birch","outcomes"]}'
        else:
            assert context["trialCandidates"] == [{"basis": 2, "id": "NCT99010003"}]
            yield '{"action":"trace","basis":2}'

    monkeypatch.setattr(providers, "generate", model)
    report = await evaluate(routes()["default"], "find-original")
    assert seen == [("followup", 2, [1]), ("followup2", 1, [2])]
    assert report["summary"]["modelCalls"] == 2
    assert report["summary"]["passed"]["hits"] == 1
    assert report["summary"]["clarification"]["rate"] is None


@pytest.mark.parametrize(
    "case, decision, failures",
    [
        ("two-studies", {"action": "trace", "basis": 1}, {"registry", "paper", "comparison"}),
        (
            "shared-id",
            {"action": "trace", "basis": 1},
            {"paper", "comparison", "primary", "window"},
        ),
        ("unclear-study", {"action": "clarify", "gap": "population"}, {"clarification"}),
        ("pooled-abstract", {"action": "trace", "basis": 1}, {"stop", "clarification"}),
        ("multiple-endpoints", {"action": "finish"}, {"primary", "window"}),
        ("registry-outage", {"action": "finish"}, {"stop", "registry"}),
    ],
)
async def test_wrong_study_or_missing_record_cannot_pass(monkeypatch, case, decision, failures):
    async def model(*args, **kwargs):
        yield json.dumps(decision)

    monkeypatch.setattr(providers, "generate", model)
    report = await evaluate(routes()["default"], case)
    row = report["results"][0]
    assert not row["passed"]
    assert failures <= {key for key, ok in row["checks"].items() if not ok}
    if case == "pooled-abstract":
        assert row["stop"] == "unavailable"
        assert report["summary"]["searches"] == 1


async def test_provider_failure_during_second_decision_is_not_an_abstention(monkeypatch):
    async def model(*args, stage, **kwargs):
        if stage == "followup2":
            raise providers.ProviderError("private error")
        yield '{"action":"search","tool":"search_pubmed","basis":1,"gap":"registration","terms":["Birch","outcomes"]}'

    monkeypatch.setattr(providers, "generate", model)
    report = await evaluate(routes()["default"], "find-original")
    assert report["summary"]["searches"] == 2
    assert report["summary"]["unavailableDecisions"] == 1
    assert report["summary"]["passed"]["hits"] == 0
    assert "private error" not in json.dumps(report)


@pytest.mark.parametrize(
    "args", [["--case", "unknown"], ["--route", "default", "--reasoning", "on"]]
)
def test_trial_suite_rejects_nonexistent_case_and_answer_parameters(args):
    with pytest.raises(CommandError):
        call_command("benchmark_investigations", "--suite", "trials", *args)
