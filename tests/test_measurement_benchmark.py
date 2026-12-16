import json
from io import StringIO
from unittest.mock import AsyncMock

import httpx
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from solvio import providers
from solvio.catalog import Route
from solvio.management.commands import benchmark_measurement_plans as bench


def test_offline_references_and_wrong_proposals(monkeypatch):
    monkeypatch.setattr(bench, "routes", lambda: pytest.fail("offline uses no models"))
    output = StringIO()
    call_command("benchmark_measurement_plans", stdout=output)
    reference, challenge = json.loads(output.getvalue())["runs"]
    assert reference["correct"] == reference["eligible"] == 4
    assert reference["withheld"] == 4
    assert reference["exact"] == 5
    assert challenge["wrong"] == 7
    assert challenge["incorrect"] == challenge["correct"] == 0
    assert challenge["withheld"] + challenge["missed"] == 8


def test_explicit_routes_only(monkeypatch):
    monkeypatch.setattr(bench, "routes", lambda: {})
    for args in (["--live"], ["--route", "x"], ["--live", "--route", "x"]):
        with pytest.raises(CommandError):
            call_command("benchmark_measurement_plans", *args)


@pytest.mark.parametrize("provider", ["ollama", "openai", "anthropic", "bedrock"])
async def test_measurement_wire_formats(provider, monkeypatch):
    case = json.loads(bench.SUITE.read_text())[0]
    schema = bench.browser(None)[0]
    answer = json.dumps(bench.proposal(case["expected"]))
    route = Route(
        "sample",
        provider,
        "test:cloud",
        "https://example.org",
        "hidden",
        "us-west-2",
        (),
        None,
        False,
    )
    requests = []

    def respond(request):
        obj = json.loads(request.content)
        requests.append(json.loads(obj["messages"][-1]["content"]))
        if provider == "ollama":
            body = json.dumps({"message": {"content": answer}, "done": True})
        elif provider == "anthropic":
            body = (
                "data: "
                + json.dumps(
                    {"type": "content_block_delta", "delta": {"type": "text_delta", "text": answer}}
                )
                + '\n\ndata: {"type":"message_stop"}'
            )
        else:
            body = "data: " + json.dumps(
                {"choices": [{"delta": {"content": answer}, "finish_reason": "stop"}]}
            )
        return httpx.Response(200, text=body)

    def bedrock(system, messages, *args):
        requests.append(json.loads(messages[0]["content"]))
        yield {"contentBlockDelta": {"delta": {"text": answer}}}
        yield {"messageStop": {"stopReason": "end_turn"}}

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond))
    )
    monkeypatch.setattr(providers, "open_bedrock", bedrock)
    monkeypatch.setattr(providers, "require_cloud", AsyncMock())
    result = await bench.evaluate([case], [schema], route)
    assert requests == [{"question": case["question"], "columns": schema}]
    assert result["correct"] == 1
    assert result["maxOutput"] == 2048
    assert "hidden" not in json.dumps(result)


async def test_failures_do_not_count_as_abstentions(monkeypatch):
    cases = json.loads(bench.SUITE.read_text())
    responses = [
        TimeoutError(),
        '{"operation":"unsupported","code":"do not print"}',
        '{"operation":"unclear","operation":"paired"}',
    ]
    monkeypatch.setattr(bench, "request_plan", AsyncMock(side_effect=responses))
    route = Route("test", "ollama", "test:cloud", "", "", "", (), None, False)
    result = await bench.evaluate(cases[4:7], bench.browser(None)[4:7], route)
    assert result["cases"][0]["reason"] == "timeout"
    assert result["providerError"] == 1 and result["invalid"] == 2
    assert result["withheld"] == result["abstained"] == 0
    assert "do not print" not in json.dumps(result)


def test_public_reference_and_adversarial_mappings():
    import shutil
    import subprocess

    if (
        not shutil.which("Rscript")
        or subprocess.run(
            [
                "Rscript",
                "--vanilla",
                "-e",
                'quit(status=as.integer(!all(sapply(c("nlme","boot","jsonlite"),requireNamespace,quietly=TRUE))))',
            ]
        ).returncode
    ):
        pytest.skip("Optional public study checks require R, nlme, boot and jsonlite")
    out = StringIO()
    call_command("benchmark_measurement_plans", "--public", stdout=out)
    result = json.loads(out.getvalue())
    assert result["dataset"] == "public" and "csv" not in out.getvalue()
    positive, negative = result["runs"]
    assert positive["correct"] == positive["withheld"] == 4
    assert negative["wrong"] == 8 and negative["incorrect"] == 0
    cases = {s["id"]: s for s in positive["cases"]}
    assert cases["body-weight"]["observed"]["outside"] == 16
    assert cases["cd4-masked"]["observed"]["included"] == 15
    assert sum(s.get("agreement", False) for s in cases.values()) == 4
