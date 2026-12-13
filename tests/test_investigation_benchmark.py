import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from solvio import adaptive, evidence, providers
from solvio.catalog import routes
from solvio.management.investigations import FIXTURE, Finding, compare, score
from solvio.meter import Meter
from solvio.outbound import before_inference


def test_paired_replay_has_no_external_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("The offline benchmark must never call external services")

    monkeypatch.setattr(providers, "generate", forbidden)
    monkeypatch.setattr(adaptive, "generate", forbidden)
    monkeypatch.setattr(evidence, "retrieve", forbidden)
    output = StringIO()
    call_command("benchmark_investigations", "--json", stdout=output)
    report = json.loads(output.getvalue())
    assert report["route"] is None
    assert report["pairs"] == {"fixedOnly": 1, "adaptiveOnly": 1, "both": 6, "neither": 0}
    rows = {(row["case"], row["arm"]): row for row in report["results"]}
    assert len(rows) == len(json.loads(FIXTURE.read_bytes())) * 2 == 16
    for arm, searches in (("fixed", 14), ("adaptive", 11)):
        metrics = report["summary"][arm]
        assert metrics["searches"] == searches
        assert metrics["recall"]["rate"] == 0.75
        assert metrics["citationPrecision"]["total"] == 3
        assert metrics["abstention"]["hits"] == 4
        assert metrics["modelCalls"] == 0
        assert metrics["outages"] == 1
        assert rows["revoked", arm]["status"] == "blocked"
        assert rows["revoked", arm]["searches"] == []
        assert rows["outage", arm]["searches"][1]["count"] is None
        assert rows["outage", arm]["retrieved"] == ["m1"]
        assert rows["empty", arm]["status"] == "empty"
        assert rows["untrusted", arm]["citations"] == [2]
    assert rows["follow-up", "adaptive"]["retrieved"] == ["h1", "h2"]
    assert rows["follow-up", "fixed"]["verdict"] == "unknown"
    assert rows["follow-up", "fixed"]["grounded"]
    assert not rows["follow-up", "fixed"]["passed"]
    assert rows["disagreement", "fixed"]["verdict"] == "mixed"
    assert rows["disagreement", "fixed"]["searches"][1]["duplicates"] == 1
    assert rows["disagreement", "adaptive"]["supported"]
    assert not rows["disagreement", "adaptive"]["passed"]
    assert rows["missing-scope", "adaptive"]["decision"] == "clarify"


@pytest.mark.parametrize("numbers", [[], [0], [-1], [4], [1], [1, 1], [1, 2, 3]])
def test_conflict_needs_distinct_valid_citations_on_both_sides(numbers):
    result = score(
        {"yes": ["a"], "no": ["b"]},
        ["a", "b", "c"],
        Finding(verdict="mixed", citations=numbers),
        "complete",
    )
    assert not result["supported"]
    assert not result["passed"]


@pytest.mark.parametrize(
    "options",
    [
        ["--case", "missing"],
        ["--route", "missing"],
        ["--reasoning", "on"],
        ["--route", "default", "--reasoning", "invalid"],
    ],
)
def test_reject_invalid_configuration(options):
    with pytest.raises(CommandError):
        call_command("benchmark_investigations", *options)


async def test_model_trial_uses_catalog_reasoning_and_meter(monkeypatch, settings):
    settings.INPUT_USD_PER_MILLION = "1"
    settings.OUTPUT_USD_PER_MILLION = "2"

    async def model(system, messages, *, route, stage="answer", effort="default", **kwargs):
        await before_inference(stage)
        Meter(route, stage).report(20, 5)
        payload = json.loads(messages[0]["content"])
        assert "yes" not in payload and "decision" not in payload
        if stage == "followup":
            assert effort == "default" and kwargs["planning"]
            yield '{"action":"search","tool":"search_pmc","basis":1,"gap":"follow_up","terms":["Harbor","six-month"]}'
        else:
            assert effort == "on"
            yield '{"verdict":"yes","citations":[2]}'

    monkeypatch.setattr(providers, "generate", model)
    report = await compare(routes()["default"], "on", "follow-up")
    assert report["pairs"]["adaptiveOnly"] == 1
    assert report["summary"]["fixed"]["estimatedUsd"] == "0.00003"
    assert report["summary"]["adaptive"]["estimatedUsd"] == "0.00006"
    assert report["summary"]["adaptive"]["modelCalls"] == 2
    assert report["summary"]["fixed"]["citationPrecision"]["rate"] == 0
    assert report["summary"]["fixed"]["grounded"]["rate"] == 0
    for private in ("Harbor", "six-month", "http://", "api_key", "excerpt"):
        assert private not in json.dumps(report)


async def test_invalid_decision_and_answer_never_count_as_abstention(monkeypatch):
    async def model(system, messages, *, route, stage="answer", **kwargs):
        Meter(route, stage).report(10, 10)
        if stage == "followup":
            yield '{"action":"search","tool":"search_pubmed","basis":1,"gap":"methods","terms":["survey","Lake"]}'
        else:
            yield '{"verdict":"unknown","citations":[],"extra":true}'

    monkeypatch.setattr(providers, "generate", model)
    report = await compare(routes()["default"], case_id="missing-scope")
    metrics = report["summary"]["adaptive"]
    assert metrics["unavailableDecisions"] == 1
    assert metrics["searches"] == 1
    assert metrics["estimatedUsd"] is None
    assert metrics["support"]["rate"] is None
    assert metrics["abstention"]["rate"] == 0
    assert all(r["status"] == "invalid_response" for r in report["results"])


async def test_provider_error_is_not_an_empty_search(monkeypatch):
    async def failing_model(system, messages, *, route, stage="answer", **kwargs):
        await before_inference(stage)
        Meter(route, stage)
        raise providers.ProviderError("sensitive provider detail")
        yield

    monkeypatch.setattr(providers, "generate", failing_model)
    report = await compare(routes()["default"], case_id="registration")
    assert "sensitive provider detail" not in json.dumps(report)
    assert all(r["status"] == "provider_error" and not r["passed"] for r in report["results"])
    assert report["summary"]["adaptive"]["estimatedUsd"] is None
    assert report["summary"]["adaptive"]["modelCalls"] == 2
    assert report["summary"]["adaptive"]["searches"] == 1


def test_frozen_labels_reference_unique_records():
    cases = json.loads(FIXTURE.read_bytes())
    assert len({c["id"] for c in cases}) == len(cases)
    for case in cases:
        keys = {r["key"] for r in case["records"]}
        labels = set(case["yes"] + case["no"])
        assert labels <= keys
        assert len(labels) == len(case["yes"]) + len(case["no"])
        assert len(keys) == len(case["records"])
