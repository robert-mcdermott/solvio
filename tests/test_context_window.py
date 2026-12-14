import json
from uuid import uuid4

import pytest
from asgiref.sync import async_to_sync
from django.core.exceptions import ImproperlyConfigured
from django.test import Client

from solvio import agent, providers, worker
from solvio.catalog import make_route, routes
from solvio.context_window import cost, fit_history
from solvio.models import Turn

pytestmark = pytest.mark.django_db(transaction=True)


def post(client, **fields):
    return client.post(
        "/api/chat",
        {"question": "What are the limits?", "mode": "chat", **fields},
        content_type="application/json",
    )


def done(client, **fields):
    res = post(client, **fields)
    assert res.status_code == 202, res.content
    t = Turn.objects.get(pk=res.json()["id"])
    async_to_sync(worker.execute)(t)
    t.refresh_from_db()
    assert t.status == "complete", t.notice
    return t


@pytest.fixture
def messages(monkeypatch):
    captured = []

    async def collect(system, messages, **options):
        captured.append(messages)
        yield "Result with limitations."

    monkeypatch.setattr(agent, "generate", collect)
    return captured


def test_context_limits_and_eviction():
    for window in [0, True, "8192", 4095, 10000001]:
        with pytest.raises(ImproperlyConfigured):
            make_route(provider="ollama", model="ergo:cloud", id="example", context_window=window)
    r = make_route(provider="ollama", model="ergo:cloud", id="example", context_window=8192)
    assert r.public()["contextWindow"] == 8192
    assert providers.output_limit(r, False, "default") == 4096
    rows = [dict(content=x) for x in ["old", "older", "new", "newer", "current"]]
    kept, meta = fit_history("sys", rows, cost("sys", rows[2:]) + 100, 100)
    assert kept == rows[2:] and meta["dropped"] == 1 and meta["kept"] == 1
    assert meta["estimate"] == cost("sys", kept)
    assert fit_history("sys", rows, 1, 1)[0] == rows[-1:]


async def test_oversized_request_stops_before_inference():
    r = make_route(provider="ollama", model="ergo:cloud", id="example", context_window=4096)
    with pytest.raises(providers.ProviderError, match="context window"):
        await anext(providers.generate("system", [dict(role="user", content="α" * 5000)], route=r))


def test_brief_replaces_history_and_persists_across_rolling_window(client, messages):
    start = done(client, question="Text to omit")
    t = str(start.thread_id)
    brief = dict(
        version=routes()["default"].fingerprint,
        basis=[str(start.pk)],
        text="Endpoint at 12 months. Verify denominator.",
    )
    assert post(client, thread=t, brief=brief | dict(basis=[str(uuid4())])).status_code == 409
    assert post(client, thread=t, brief=brief | dict(version="b" * 64)).status_code == 409
    first = done(client, thread=t, brief=brief)
    assert len(messages[-1]) == 1 and "Text to omit" not in str(messages[-1])
    assert json.loads(messages[-1][-1]["content"])["reviewedBrief"] == brief["text"]
    assert post(client, thread=t, brief=brief).status_code == 409
    for _ in range(7):
        done(client, thread=t, briefRef=str(first.pk))
        assert "Text to omit" not in str(messages[-1])
        assert brief["text"] in str(messages[-1])
    assert len(messages[-1]) == 11
    done(client, thread=t, fresh=True)
    assert len(messages[-1]) == 1 and brief["text"] not in str(messages[-1])
    assert post(client, thread=t, briefRef=str(first.pk)).status_code == 409
    done(client, thread=t)
    assert len(messages[-1]) == 3 and brief["text"] not in str(messages[-1])
    assert Turn.objects.count() == 11


def test_context_boundaries_and_chart_access(client, messages):
    chart = dict(title="Example", axis="Count", synthetic=True, rows=[dict(label="Group", value=8)])
    attachment = dict(name="analysis.txt", text="Eight simulated observations", chart=chart)
    assert post(client, attachment=attachment, mode="research").status_code == 400
    assert (
        post(
            client, attachment=attachment | dict(chart=chart | dict(rows=chart["rows"] * 13))
        ).status_code
        == 400
    )
    saved = done(client, attachment=attachment)
    assert not messages and not saved.usage and saved.plan["savedAnalysis"]
    t = str(saved.thread_id)
    other = done(client)
    assert post(client, thread=str(other.thread_id), analysisRef=str(saved.pk)).status_code == 409
    assert post(Client(), thread=t, analysisRef=str(saved.pk)).status_code in (401, 404)
    done(client, thread=t)
    assert "Eight simulated" not in str(messages[-1])
    reply = done(client, thread=t, analysisRef=str(saved.pk))
    assert "Eight simulated" in str(messages[-1])
    assert reply.plan["analysisRef"] == str(saved.pk)
    assert client.get("/api/conversations/" + t).json()["turns"][0]["attachment"]["chart"] == chart
    Turn.objects.filter(pk=reply.pk).update(sources=[dict(kind="Web search")])
    brief = dict(version=routes()["default"].fingerprint, basis=[str(reply.pk)], text="Reviewed")
    assert post(client, thread=t, brief=brief).status_code == 409
    Turn.objects.filter(pk=reply.pk).update(sources=[], project_context={"notes": "not reusable"})
    assert post(client, thread=t, brief=brief).status_code == 409


def test_actual_window_shortens_history(client, messages, settings):
    settings.CONTEXT_WINDOW = 4096
    first = done(client, question="older")
    Turn.objects.filter(pk=first.pk).update(answer="x" * 5000)
    next_turn = done(client, thread=str(first.thread_id))
    assert len(messages[-1]) == 1
    assert next_turn.plan["window"]["dropped"] == 1


@pytest.mark.parametrize(
    ("provider", "base"),
    [
        ("ollama", None),
        ("openai", None),
        ("openai", "https://example.openai.azure.com/openai/v1"),
        ("anthropic", None),
        ("bedrock", None),
    ],
)
def test_snapshot_and_brief_are_text_across_deployments(
    client, messages, monkeypatch, provider, base
):
    first = done(client)
    thread = str(first.thread_id)
    chart = dict(title="Example", axis="Count", synthetic=True, rows=[dict(label="Group", value=8)])
    snap = done(
        client,
        thread=thread,
        attachment=dict(name="analysis.txt", text="Eight simulated observations", chart=chart),
    )
    done(
        client,
        thread=thread,
        analysisRef=str(snap.pk),
        brief=dict(
            version=routes()["default"].fingerprint,
            basis=[str(first.pk)],
            text="Verify the denominator",
        ),
    )
    dialogue = messages[-1]
    route = make_route(
        id="example",
        provider=provider,
        model="ergo:cloud" if provider == "ollama" else "deployment",
        base_url=base,
        context_window=8192,
        api_key="server-only" if provider != "bedrock" else "",
    )
    assert "server-only" not in str(route.public())
    assert len(dialogue) == 1
    if provider == "bedrock":

        class ClientStub:
            def converse_stream(self, **kwargs):
                assert kwargs["messages"] == [
                    {"role": "user", "content": [{"text": dialogue[0]["content"]}]}
                ]
                return {"stream": []}

        monkeypatch.setattr("boto3.client", lambda *args, **kwargs: ClientStub())
        providers.open_bedrock("system", dialogue, False, route, "default")
    else:
        path, headers, body = providers.request_data("system", dialogue, False, route)
        assert body["messages"][-1] == dialogue[0]
        if base:
            assert (
                route.base_url + path
                == "https://example.openai.azure.com/openai/v1/chat/completions"
            )
            assert headers["Authorization"] == "Bearer server-only"
            assert body["model"] == "deployment"
    payload = json.loads(dialogue[0]["content"])
    assert payload["reviewedBrief"] == "Verify the denominator"
    assert payload["attachment"]["chart"] == chart
    assert payload["attachment"]["text"] == "Eight simulated observations"
