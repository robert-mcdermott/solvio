import json
from datetime import timedelta
from decimal import Decimal

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured
from django.test import Client
from django.utils import timezone

from solvio import evidence, providers, worker
from solvio.catalog import make_route
from solvio.meter import Meter, collect_calls
from solvio.models import LabUsage, Turn
from solvio.runtime import snapshot


def priced(provider="openai", **kwargs):
    return make_route(
        id="example",
        model="example:cloud",
        provider=provider,
        input_usd_per_million="1.25",
        output_usd_per_million="5",
        **kwargs,
    )


def test_compatible_gateway_opt_in():
    url = "https://gateway.example.org/v1"
    for route, expected in [
        (priced(), True),
        (priced(base_url=url), False),
        (priced(base_url=url, stream_usage=True), True),
        (priced(stream_usage=False), False),
    ]:
        _, _, body = providers.request_data("sys", [], False, route)
        assert body.get("stream_options") == ({"include_usage": True} if expected else None)
    assert priced().fingerprint == priced(stream_usage=False).fingerprint


@pytest.mark.parametrize("value", [None, -1, "NaN", "0.0000001", True, "1e10"])
def test_invalid_rate_configuration(value):
    with pytest.raises(ImproperlyConfigured):
        make_route(
            id="test",
            provider="openai",
            model="test",
            input_usd_per_million=value,
            output_usd_per_million=1,
        )


@pytest.mark.parametrize(
    "provider,events",
    [
        (
            "ollama",
            [
                {"message": {"thinking": "secret", "content": "ok"}},
                {"done": True, "prompt_eval_count": 100, "eval_count": 20},
            ],
        ),
        (
            "anthropic",
            [
                {
                    "type": "message_start",
                    "message": {
                        "usage": {
                            "input_tokens": 40,
                            "cache_read_input_tokens": 55,
                            "cache_creation_input_tokens": 5,
                            "output_tokens": 1,
                        }
                    },
                },
                {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "ok"}},
                {"type": "message_delta", "delta": {}, "usage": {"output_tokens": 10}},
                {
                    "type": "message_delta",
                    "delta": {"stop_reason": "end_turn"},
                    "usage": {"output_tokens": 20},
                },
                {"type": "message_stop"},
            ],
        ),
        (
            "openai",
            [
                {"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}], "usage": None},
                {
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 100,
                        "completion_tokens": 20,
                        "completion_tokens_details": {"reasoning_tokens": 15},
                    },
                },
            ],
        ),
    ],
)
async def test_counts_from_terminal_events(provider, events):
    meter = Meter(priced(provider), "answer")
    prefix = "" if provider == "ollama" else "data: "
    wire = "\n".join(prefix + json.dumps(e) for e in events)
    response = httpx.Response(200, text=wire)
    assert [c async for c in providers.read_stream(response, provider, meter)] == ["ok"]
    assert meter.entry == {"stage": "answer", "input": 100, "output": 20, "usd": "0.000225"}


async def test_bedrock_metadata_after_stop(monkeypatch):
    class Stream:
        def __iter__(self):
            yield {"contentBlockDelta": {"delta": {"text": "ok"}}}
            yield {"messageStop": {"stopReason": "end_turn"}}
            yield {"metadata": {"usage": {"inputTokens": 100, "outputTokens": 20}}}

        def close(self):
            pass

    monkeypatch.setattr(providers, "open_bedrock", lambda *args: Stream())
    calls = []
    with collect_calls(calls):
        assert [c async for c in providers.generate("sys", [], route=priced("bedrock"))] == ["ok"]
    assert calls == [{"stage": "answer", "input": 100, "output": 20, "usd": "0.000225"}]


async def test_missing_and_malformed_usage():
    meter = Meter(priced(), "answer")
    wire = 'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n'
    assert [
        c async for c in providers.read_stream(httpx.Response(200, text=wire), "openai", meter)
    ] == ["ok"]
    assert meter.entry["usd"] is None and meter.entry["input"] is None
    for invalid in [True, -1, 0.2, "120", None, 10**20]:
        meter.report(0, invalid)
        assert (
            meter.entry["input"] == 0
            and meter.entry["output"] is None
            and meter.entry["usd"] is None
        )
    meter.report(0, 0)
    assert Decimal(meter.entry["usd"]) == 0
    free = Meter(make_route(id="default", model="test", provider="openai"), "planning")
    free.report(10, 22)
    assert free.entry["usd"] is None


@pytest.mark.django_db(transaction=True)
def test_lab_accounting_across_calls_and_deletion(settings, monkeypatch):
    settings.INPUT_USD_PER_MILLION = "1.25"
    settings.OUTPUT_USD_PER_MILLION = "5"
    owner, reader = Client(), Client()
    owner.force_login(User.objects.create_user("owner"))
    reader.force_login(User.objects.create_user("reader"))

    def post(client, path, **data):
        result = client.post("/api/" + path, data, content_type="application/json")
        assert result.status_code in {200, 201, 202}, result.content
        return result.json()

    lab = post(owner, "labs", name="Example")["id"]
    owner.defaults["HTTP_X_SOLVIO_LAB"] = reader.defaults["HTTP_X_SOLVIO_LAB"] = lab
    assert (
        owner.patch(
            "/api/lab",
            {"action": "member", "username": "reader", "role": "reader", "revision": 1},
            content_type="application/json",
        ).status_code
        == 200
    )
    outputs = iter(
        ['{"terms":["example"]}', "Observation [1]", "[]", '{"terms":["abc"]}', "Personal"]
    )

    async def respond(self, request):
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "ergo:cloud",
                            "remote_host": "https://ollama.com",
                            "remote_model": "ergo",
                        }
                    ]
                },
            )
        assert request.url.path == "/api/chat"
        return httpx.Response(
            200,
            json={
                "message": {"content": next(outputs), "thinking": "sensitive"},
                "done": True,
                "prompt_eval_count": 100,
                "eval_count": 20,
            },
        )

    async def records(kind, terms, **options):
        return [{"kind": kind, "count": 1}], [
            {"key": "PMID 1", "kind": kind, "excerpt": "Test observation"}
        ]

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr(evidence, "retrieve", records)
    job = post(reader, "chat", question="Private question", mode="deep")
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    turn = Turn.objects.get(pk=job["id"])
    assert turn.status == "complete" and turn.answer == "Observation [1]"
    assert [c["stage"] for c in turn.usage] == ["planning", "answer", "review"]
    assert "sensitive" not in str(turn.usage)
    key = reader.cookies[settings.SESSION_COOKIE_NAME].value
    assert async_to_sync(snapshot)(key, job["id"], True, lab)["usage"] == turn.usage
    path = "/api/conversations/" + job["thread"]
    assert owner.get(path).status_code == 404
    assert reader.get(path).json()["turns"][0]["usage"] == turn.usage
    assert "modelUsage" not in reader.get("/api/lab").json()
    assert reader.delete(path).status_code == 200
    settings.INPUT_USD_PER_MILLION = settings.OUTPUT_USD_PER_MILLION = None
    pid = post(owner, "projects", title="Study")["id"]
    data = post(
        reader,
        f"projects/{pid}/terms",
        query="Private search",
        provider="ollama",
        model="ergo:cloud",
        reasoning="default",
        route="default",
    )
    assert data["usage"] == [{"stage": "terms", "input": 100, "output": 20, "usd": None}]
    summary = owner.get("/api/lab").json()["modelUsage"]
    assert len(summary) == 1 and summary[0]["calls"] == summary[0]["measured"] == 4
    assert summary[0]["input"] == 400 and summary[0]["output"] == 80
    assert summary[0]["priced"] == 3 and Decimal(summary[0]["estimatedUsd"]) == Decimal("0.000675")
    assert "Private" not in json.dumps(summary)
    reader.defaults.clear()
    post(reader, "chat", mode="chat", question="Personal")
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    assert LabUsage.objects.count() == 4
    assert Turn.objects.get().usage[0]["input"] == 100
    LabUsage.objects.update(recorded=timezone.now() - timedelta(days=1))
    assert not owner.get("/api/lab").json()["modelUsage"]


@pytest.mark.parametrize(
    "trailer", ["data: malformed", 'data: {"error":"truncated"}', "data: [DONE]"]
)
async def test_optional_usage_failure_preserves_answer(trailer):
    meter = Meter(priced(), "answer")
    wire = 'data: {"choices":[{"delta":{"content":"done"},"finish_reason":"stop"}]}\n' + trailer
    assert [
        c async for c in providers.read_stream(httpx.Response(200, text=wire), "openai", meter)
    ] == ["done"]
    assert meter.entry["usd"] is None
