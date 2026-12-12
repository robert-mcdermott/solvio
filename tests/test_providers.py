import httpx
import pytest

from solvio import providers
from solvio.catalog import ENDPOINTS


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
