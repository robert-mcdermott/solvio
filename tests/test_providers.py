import json
from types import SimpleNamespace

import httpx
import pytest
from botocore.exceptions import ClientError

from solvio import providers
from solvio.catalog import ENDPOINTS, make_route


@pytest.mark.parametrize(
    ("provider", "path", "wire"),
    [
        ("ollama", "/api/chat", '{"message":{"thinking":"hidden","content":"ok"},"done":true}'),
        (
            "openai",
            "/chat/completions",
            'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]',
        ),
        (
            "anthropic",
            "/messages",
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"ok"}}\n\ndata: {"type":"message_stop"}',
        ),
    ],
)
async def test_adapters(settings, provider, path, wire):
    settings.PROVIDER = provider
    settings.BASE_URL = ENDPOINTS[provider]
    settings.API_KEY = "test"
    endpoint, headers, body = providers.request_data(
        "System", [{"role": "user", "content": "hello"}], False
    )
    assert path == endpoint and body["stream"] is True
    assert ("system" in body) == (provider == "anthropic")
    response = httpx.Response(200, text=wire)
    assert [chunk async for chunk in providers.read_stream(response, provider)] == ["ok"]


@pytest.mark.parametrize("provider", ["ollama", "openai", "anthropic", "bedrock"])
def test_images_take_the_form_each_provider_expects(provider):
    sent = [
        {"role": "user", "content": "first"},
        {"role": "user", "content": "look", "images": [b"one", b"two"]},
    ]
    plain, shown = (providers.wire(provider, m) for m in sent)
    if provider == "bedrock":
        assert plain["content"] == [{"text": "first"}]
        assert [p["image"]["source"]["bytes"] for p in shown["content"][:2]] == [b"one", b"two"]
        assert shown["content"][2] == {"text": "look"}
        return
    assert plain == sent[0]
    if provider == "ollama":
        assert shown == {"role": "user", "content": "look", "images": ["b25l", "dHdv"]}
        return
    assert shown["content"][2] == {"type": "text", "text": "look"}
    first = shown["content"][0]
    if provider == "anthropic":
        source = {"type": "base64", "media_type": "image/png", "data": "b25l"}
        assert first == {"type": "image", "source": source}
    else:
        assert first["image_url"] == {"url": "data:image/png;base64,b25l"}


def test_a_photo_is_sent_as_jpeg():
    photo = b"\xff\xd8\xff photo"
    message = {"role": "user", "content": "look", "images": [photo]}
    shown = {
        p: providers.wire(p, message)["content"][0] for p in ("openai", "anthropic", "bedrock")
    }
    assert shown["bedrock"]["image"] == {"format": "jpeg", "source": {"bytes": photo}}
    assert shown["anthropic"]["source"]["media_type"] == "image/jpeg"
    assert shown["openai"]["image_url"]["url"].startswith("data:image/jpeg;base64,")


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (httpx.Response(200, json={"capabilities": ["completion", "vision"]}), True),
        (httpx.Response(200, json={"capabilities": ["completion"]}), False),
        (httpx.Response(200, json={"capabilities": None}), False),
        (httpx.Response(200, json=[]), False),
        (httpx.Response(404), False),
        (httpx.ConnectError("off"), False),
    ],
)
async def test_ollama_says_which_models_can_see(monkeypatch, reply, expected):
    route = make_route(id="x", provider="ollama", model="m:cloud")
    asked = []

    def answer(request):
        asked.append((request.url.path, request.content))
        if isinstance(reply, Exception):
            raise reply
        return reply

    real = httpx.AsyncClient
    monkeypatch.setattr(
        providers.httpx,
        "AsyncClient",
        lambda **k: real(transport=httpx.MockTransport(answer)),
    )
    assert route.images is None and await providers.sees(route) is expected
    assert asked == [("/api/show", b'{"model":"m:cloud"}')]


async def test_other_routes_are_not_asked(monkeypatch):
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **k: pytest.fail("no request"))
    claude = make_route(id="x", provider="anthropic", model="claude-haiku-5-5", api_key="k")
    assert await providers.sees(claude)


async def test_truncated_response():
    with pytest.raises(providers.ProviderError):
        async for _ in providers.read_stream(httpx.Response(200, text='{"done":false}'), "ollama"):
            pass


async def test_bedrock(settings, monkeypatch):
    settings.PROVIDER = "bedrock"

    class Stream:
        closed = False

        def __iter__(self):
            yield {"contentBlockDelta": {"delta": {"text": "ok"}}}
            yield {"messageStop": {"stopReason": "end_turn"}}

        def close(self):
            self.closed = True

    stream = Stream()
    monkeypatch.setattr(providers, "open_bedrock", lambda *args: stream)
    assert [part async for part in providers.generate("sys", [])] == ["ok"]
    assert stream.closed


@pytest.mark.parametrize(
    ("code", "error"),
    [
        ("ThrottlingException", providers.RateLimited),
        ("throttlingException", providers.RateLimited),
        ("ValidationException", providers.Rejected),
        ("AccessDeniedException", providers.ProviderError),
    ],
)
async def test_bedrock_errors(settings, monkeypatch, code, error):
    settings.PROVIDER = "bedrock"

    def refuse(*args):
        raise ClientError({"Error": {"Code": code}}, "ConverseStream")

    monkeypatch.setattr(providers, "open_bedrock", refuse)
    with pytest.raises(providers.ProviderError) as caught:
        async for _ in providers.generate("sys", []):
            pass
    assert type(caught.value) is error


def test_passage_budget_accounts_for_reasoning_and_small_contexts():
    route = SimpleNamespace(levels=["low", "high"], context_window=32000)
    assert providers.output_limit(route, True, "default") == 2048
    assert providers.output_limit(route, True, "default", passages=True) == 8192
    assert providers.output_limit(route, False, "off", passages=True) == 8192
    assert providers.output_limit(route, False, "off", papers=True) == 10240
    assert providers.output_limit(route, True, "default", passages=True, screening=True) == 16000
    route.context_window = 6000
    assert providers.output_limit(route, True, "low", passages=True) == 3000
    route.levels = []
    assert providers.output_limit(route, True, "default", passages=True) == 2048
    assert (
        providers.output_limit(route, True, "default", passages=True, extended_planning=True)
        == 3000
    )


def test_a_short_plan_leaves_room_for_reasoning():
    """Some models reason first and can't be told not to, so their levels are unknown here."""
    route = SimpleNamespace(levels=[], context_window=None)
    assert providers.output_limit(route, True, "default") == 2048


@pytest.mark.parametrize(
    "raw,found",
    [
        ('{"terms": ["a"]}', {"terms": ["a"]}),
        ('```json\n{"a": {"b": [1]}}\n```', {"a": {"b": [1]}}),
        ('{"a": 1}\n\nWait, that breaks a rule. Corrected:\n\n{"a": 2}', {"a": 2}),
    ],
)
def test_the_last_object_of_a_reply_counts(raw, found):
    assert providers.reply_object(raw) == found


@pytest.mark.parametrize("raw", ["No.", '{"a": [{"b": 1}', '{"a": 1} or {maybe}'])
def test_a_broken_reply_is_not_read_in_part(raw):
    with pytest.raises(ValueError):
        providers.reply_object(raw)


def test_flash_cloud_disables_thinking_for_structured_calls_only():
    route = SimpleNamespace(
        provider="ollama",
        model="glm-5.3-flash:cloud",
        levels=(),
        context_window=None,
        api_key="",
        accepts=lambda effort: True,
    )
    assert providers.request_data("system", [], True, route)[2]["think"] is False
    assert "think" not in providers.request_data("system", [], False, route)[2]
    route.model = "other:cloud"
    assert "think" not in providers.request_data("system", [], True, route)[2]


@pytest.mark.parametrize(
    ("provider", "wire"),
    [
        ("openai", 'data: {"choices":[{"delta":{"content":"Yes."},"finish_reason":"length"}]}'),
        ("anthropic", 'data: {"type":"message_delta","delta":{"stop_reason":"max_tokens"}}'),
        ("ollama", '{"done":true,"done_reason":"length"}'),
        ("openai", 'data: {"choices":[{"delta":{"content":"Yes."}}]}'),
    ],
)
async def test_interruptions_are_distinct_from_refusals(provider, wire):
    with pytest.raises(providers.IncompleteResponse):
        async for _ in providers.read_stream(httpx.Response(200, text=wire), provider):
            pass


@pytest.mark.parametrize(
    ("provider", "wire"),
    [
        ("openai", 'data: {"choices":[{"delta":{},"finish_reason":"content_filter"}]}'),
        ("openai", 'data: {"choices":[{"delta":{"refusal":"Declined"}}]}'),
        ("anthropic", 'data: {"type":"message_delta","delta":{"stop_reason":"refusal"}}'),
        ("ollama", '{"done":true,"done_reason":"blocked"}'),
    ],
)
async def test_blocked_answers_are_not_retryable(provider, wire):
    with pytest.raises(providers.ProviderError) as exc:
        async for _ in providers.read_stream(httpx.Response(200, text=wire), provider):
            pass
    assert not isinstance(exc.value, providers.IncompleteResponse)


async def test_gateway_interruption_can_split_inside_a_successful_stream():
    import json

    from solvio.meter import Meter

    route = SimpleNamespace(provider="openai", stream_usage=True, rates=None)
    meter = Meter(route, "answer")
    events = [
        {"choices": [{"delta": {"content": text}}]}
        for text in [
            "Yes. An effect",
            "The selected model cannot ",
            "continue this",
            " conversation.",
        ]
    ] + [
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": {"prompt_tokens": 24, "completion_tokens": 12}},
    ]
    wire = "".join("data: " + json.dumps(event) + "\n" for event in events) + "data: [DONE]"
    with pytest.raises(providers.IncompleteResponse):
        async for _ in providers.read_stream(httpx.Response(200, text=wire), "openai", meter):
            pass
    assert meter.entry["output"] == 12


@pytest.mark.parametrize(
    ("reply", "passing"),
    [
        (httpx.ConnectError("off"), True),
        (httpx.ConnectTimeout("slow"), True),
        (httpx.ReadError("cut"), True),
        (httpx.Response(503), True),
        (httpx.Response(529), True),
        (httpx.Response(401), False),
        (httpx.Response(402), False),
        (httpx.Response(404), False),
        (httpx.Response(429), False),
    ],
)
async def test_only_passing_faults_can_be_sent_again(monkeypatch, settings, reply, passing):
    def answer(request):
        if isinstance(reply, Exception):
            raise reply
        return reply

    real = httpx.AsyncClient
    client = lambda **k: real(transport=httpx.MockTransport(answer))  # noqa: E731
    monkeypatch.setattr(providers.httpx, "AsyncClient", client)
    settings.CLOUD_ONLY = False
    route = make_route(id="x", provider="anthropic", model="claude-haiku-5-5", api_key="k")
    with pytest.raises(providers.ProviderError) as exc:
        async for _ in providers.generate("sys", [{"role": "user", "content": "hi"}], route=route):
            pass
    assert isinstance(exc.value, providers.Unreachable) == passing


async def test_a_reply_cut_off_by_the_network_is_not_a_long_one():
    async def body():
        yield b'data: {"choices":[{"delta":{"content":"Yes"}}]}\n\n'
        raise httpx.ReadError("cut")

    with pytest.raises(providers.LostConnection):
        async for _ in providers.read_stream(httpx.Response(200, content=body()), "openai"):
            pass


async def test_a_larger_reply_still_fits_the_context_window(monkeypatch, settings):
    asked = []

    def answer(request):
        asked.append(json.loads(request.content)["options"]["num_predict"])
        return httpx.Response(200, content=b'{"message":{"content":"Yes"},"done":true}\n')

    real = httpx.AsyncClient
    client = lambda **k: real(transport=httpx.MockTransport(answer))  # noqa: E731
    monkeypatch.setattr(providers.httpx, "AsyncClient", client)
    settings.CLOUD_ONLY = False
    for window in (None, 20_000):
        route = make_route(id="x", provider="ollama", model="some:cloud", context_window=window)
        call = providers.generate(
            "sys", [{"role": "user", "content": "hi"}], planning=True, route=route, most=32_768
        )
        assert [part async for part in call] == ["Yes"]
    assert asked[0] == 32_768 and 19_000 < asked[1] < 20_000
