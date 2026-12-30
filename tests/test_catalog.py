import httpx
import pytest
from asgiref.sync import async_to_sync
from django.core.exceptions import ImproperlyConfigured

from solvio import providers, worker
from solvio.catalog import load_routes, make_route, routes
from solvio.models import Turn


@pytest.mark.parametrize(
    ("provider", "model", "level", "fields"),
    [
        (
            "anthropic",
            "claude-haiku-5-5",
            "high",
            {"thinking": {"type": "adaptive"}, "output_config": {"effort": "high"}},
        ),
        (
            "anthropic",
            "claude-sonnet-5-5",
            "xhigh",
            {"thinking": {"type": "adaptive"}, "output_config": {"effort": "xhigh"}},
        ),
        (
            "anthropic",
            "claude-sonnet-5-6",
            "low",
            {"thinking": {"type": "adaptive"}, "output_config": {"effort": "low"}},
        ),
        ("openai", "gpt-5.4", "xhigh", {"reasoning_effort": "xhigh"}),
        ("openai", "gpt-5.1", "none", {"reasoning_effort": "none"}),
        ("openai", "gpt-6.2-sol", "xhigh", {"reasoning_effort": "xhigh"}),
        ("openai", "gpt-6-luna-2026-09-01", "none", {"reasoning_effort": "none"}),
        (
            "anthropic",
            "claude-sonnet-4-6",
            "low",
            {"thinking": {"type": "adaptive"}, "output_config": {"effort": "low"}},
        ),
        (
            "bedrock",
            "us.anthropic.claude-sonnet-4-6",
            "medium",
            {"thinking": {"type": "adaptive"}, "output_config": {"effort": "medium"}},
        ),
        (
            "bedrock",
            "us.amazon.nova-2-lite-v1:0",
            "high",
            {"reasoningConfig": {"type": "enabled", "maxReasoningEffort": "high"}},
        ),
        ("ollama", "ergo:cloud", "off", {"think": False}),
        ("ollama", "gpt-oss:120b-cloud", "high", {"think": "high"}),
    ],
)
def test_effort(provider, model, level, fields):
    route = make_route(id="option", provider=provider, model=model)
    assert providers.reasoning_fields(route, level) == fields
    assert providers.reasoning_fields(route, "default") == {}
    with pytest.raises(providers.ProviderError):
        providers.reasoning_fields(route, "invented")


def test_private_configuration(tmp_path, monkeypatch):
    config = tmp_path / "models.toml"
    config.write_text(
        '[[models]]\nid="gateway"\nprovider="openai"\nmodel="trial"\napi_key_env="MY_KEY"\nbase_url="https://gateway.example.org/v1"\nlevels=["high"]'
    )
    monkeypatch.delenv("MY_KEY", raising=False)
    with pytest.raises(ImproperlyConfigured):
        load_routes(config, "us-west-2")
    monkeypatch.setenv("MY_KEY", "secret-token")
    model = load_routes(config, "us-west-2")["gateway"]
    assert "secret-token" not in repr(model)
    assert "gateway.example.org" not in repr(model.public())
    assert "secret-token" not in repr(model.public())
    assert providers.request_data("system", [], False, model, "high")[1] == {
        "Authorization": "Bearer secret-token"
    }


async def test_machine_policy(settings):
    local = make_route(id="local", provider="ollama", model="example:small", levels=["off", "on"])
    compat = make_route(
        id="private", provider="openai", model="example", base_url="http://127.0.0.1:8000/v1"
    )
    settings.EXTRA_MODELS = {"local": local, "private": compat}
    settings.CLOUD_ONLY = True
    assert set(routes()) == {"default"}
    with pytest.raises(providers.ProviderError):
        await providers.require_cloud(None, local)
    settings.MODEL = "example:small"
    with pytest.raises(ImproperlyConfigured):
        routes()
    # In-memory request construction only. No local inference.
    settings.CLOUD_ONLY = False
    assert not routes()["default"].cloud
    assert set(routes()) == {"default", "private", "local"}
    assert providers.request_data("system", [], False, local, "on")[2]["think"] is True


@pytest.mark.parametrize("host", ["", "https://invalid.example", "https://ollama.com"])
async def test_ollama_manifest(host):
    def respond(request):
        assert request.method == "GET" and request.url.path == "/api/tags"
        return httpx.Response(
            200,
            json={"models": [{"name": "ergo:cloud", "remote_host": host, "remote_model": "ergo"}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        if host == "https://ollama.com":
            await providers.require_cloud(client, routes()["default"])
        else:
            with pytest.raises(providers.ProviderError):
                await providers.require_cloud(client, routes()["default"])


@pytest.mark.django_db(transaction=True)
def test_selection_validation_and_worker_drift(settings, client):
    settings.EXTRA_MODELS = {
        "external": make_route(
            id="external", provider="openai", model="gpt-5.4", api_key="never-in-ui"
        )
    }
    assert b"never-in-ui" not in client.get("/api/workspace").content

    def submit(**data):
        return client.post(
            "/api/chat", {"question": "Example", **data}, content_type="application/json"
        )

    for invalid in [
        {"route": "unknown"},
        {"reasoning": "high"},
        {"base_url": "arbitrary"},
        {"tools": ["other"]},
        {"mode": "chat", "tools": ["PubMed"]},
    ]:
        assert submit(**invalid).status_code == 400
    result = submit(route="external", reasoning="high", tools=["PubMed", "OpenAlex"])
    assert result.status_code == 202
    turn = Turn.objects.get()
    assert turn.provider == "openai" and turn.reasoning == "high"
    assert turn.tools == ["PubMed", "OpenAlex"]
    settings.EXTRA_MODELS = {}
    async_to_sync(worker.execute)(async_to_sync(worker.claim)())
    turn.refresh_from_db()
    assert turn.status == "failed" and "changed" in turn.notice


def test_bedrock_envelope(monkeypatch):
    import boto3

    calls = []

    class FakeBedrock:
        def converse_stream(self, **kwargs):
            calls.append(kwargs)
            return {"stream": []}

    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: FakeBedrock())
    route = make_route(id="aws", model="us.amazon.nova-2-lite-v1:0", provider="bedrock")
    providers.open_bedrock("system", [], False, route, "high")
    assert "inferenceConfig" not in calls[0]
    assert (
        calls[0]["additionalModelRequestFields"]["reasoningConfig"]["maxReasoningEffort"] == "high"
    )


def test_only_known_levels_are_offered():
    def levels(model):
        return make_route(id="x", provider="openai", model=model).levels

    # These always reason, so they reject "none".
    assert levels("gpt-6.2-sol") == levels("gpt-6.3-astra") == ("low", "medium", "high", "xhigh")
    assert levels("gpt-6-luna")[0] == "none" and levels("gpt-5.1")[-1] == "high"
    assert levels("gpt-7") == levels("gpt-6.2-sol-healthcare") == ()


def test_enable_openai_from_environment(monkeypatch):
    ids = "gpt-6.2-sol, o4-mini"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ImproperlyConfigured, match="OPENAI_API_KEY"):
        load_routes(None, "", openai_models=ids)
    monkeypatch.setenv("OPENAI_API_KEY", "hidden-test-token")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "other-test-token")
    assert not load_routes(None, "")
    options = load_routes(None, "", openai_models=ids, anthropic_models="claude-haiku-5-5")
    assert set(options) == {"openai-gpt-6.2-sol", "openai-o4-mini", "anthropic-claude-haiku-5-5"}
    route = options["openai-gpt-6.2-sol"]
    assert (route.base_url, route.api_key) == ("https://api.openai.com/v1", "hidden-test-token")
    assert route.cloud and route.stream_usage and route.images
    assert "test-token" not in repr(options)
    for invalid in ("claude-haiku-5-5", "gpt-5.4,gpt-5.4", "gpt-5.4,", "omni"):
        with pytest.raises(ImproperlyConfigured):
            load_routes(None, "", openai_models=invalid)


def test_enable_claude_from_environment(tmp_path, monkeypatch):
    ids = "claude-haiku-5-5, claude-sonnet-5-5"
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ImproperlyConfigured, match="ANTHROPIC_API_KEY"):
        load_routes(None, "", anthropic_models=ids)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "hidden-test-token")
    assert not load_routes(None, "")
    assert len(load_routes(None, "", anthropic_models=ids)) == 2
    file = tmp_path / "routes.toml"
    file.write_text('[[models]]\nid="other"\nprovider="ollama"\nmodel="ergo:cloud"\n')
    options = load_routes(file, "", anthropic_models=ids)
    assert set(options) == {"other", "anthropic-claude-haiku-5-5", "anthropic-claude-sonnet-5-5"}
    assert "hidden-test-token" not in repr(options)
    assert options["anthropic-claude-haiku-5-5"].provider == "anthropic"
    for invalid in ("unrelated", "claude-a,claude-a", "claude-name,"):
        with pytest.raises(ImproperlyConfigured):
            load_routes(None, "", anthropic_models=invalid)


def test_enable_bedrock_from_environment(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    ids = "us.anthropic.claude-haiku-5-5, global.anthropic.claude-sonnet-4-5-20250929-v1:0"
    options = load_routes(None, "us-east-1", bedrock_models=ids)
    # The AWS name goes to Bedrock unchanged. Only Solvio's own ID leaves out the colon.
    assert {key: route.model for key, route in options.items()} == {
        "bedrock-us.anthropic.claude-haiku-5-5": "us.anthropic.claude-haiku-5-5",
        "bedrock-global.anthropic.claude-sonnet-4-5-20250929-v1-0": (
            "global.anthropic.claude-sonnet-4-5-20250929-v1:0"
        ),
    }
    for route in options.values():
        assert (route.provider, route.region, route.api_key) == ("bedrock", "us-east-1", "")
        assert route.cloud and route.images
    # A model already in the file stays there, under its own ID.
    file = tmp_path / "routes.toml"
    file.write_text(
        '[[models]]\nid="bedrock-haiku"\nprovider="bedrock"\nmodel="us.anthropic.claude-haiku-5-5"\n'
    )
    assert set(load_routes(file, "", bedrock_models="us.anthropic.claude-sonnet-5-5")) == {
        "bedrock-haiku",
        "bedrock-us.anthropic.claude-sonnet-5-5",
    }


@pytest.mark.parametrize(
    "invalid",
    [
        "claude-haiku-5-5",
        "us.anthropic.claude-haiku-5-5,",
        "us.anthropic.claude-haiku-5-5,us.anthropic.claude-haiku-5-5",
        "arn:aws:bedrock:us-west-2:000000000000:inference-profile/us.anthropic.claude-haiku-5-5",
        "us.anthropic." + "a" * 60,
    ],
)
def test_reject_unusable_bedrock_names(invalid):
    with pytest.raises(ImproperlyConfigured):
        load_routes(None, "", bedrock_models=invalid)


@pytest.mark.parametrize(
    ("route", "expected"),
    [
        (dict(provider="anthropic", model="claude-haiku-5-5"), True),
        (dict(provider="bedrock", model="us.anthropic.claude-sonnet-4-6"), True),
        (dict(provider="bedrock", model="amazon.nova-2-lite-v1:0"), False),
        (dict(provider="openai", model="gpt-5.4"), True),
        (dict(provider="openai", model="gpt-5-mini"), True),
        (dict(provider="openai", model="gpt-6.2-sol"), True),
        (dict(provider="openai", model="o3-mini"), False),
        (dict(provider="openai", model="gpt-5.4", base_url="https://gw.example.org/v1"), False),
        (
            dict(provider="openai", model="m", base_url="https://g.example.org/v1", images=True),
            True,
        ),
        (dict(provider="anthropic", model="claude-haiku-5-5", images=False), False),
        # Ollama reports it for each model.
        (dict(provider="ollama", model="kimi:cloud"), None),
    ],
)
def test_which_models_get_figures(route, expected):
    made = make_route(id="x", **route)
    assert made.images is expected
    # A lab's approval of a model doesn't depend on this setting.
    assert made.fingerprint == make_route(id="x", **{**route, "images": True}).fingerprint


def test_the_image_setting_is_yes_or_no():
    with pytest.raises(ImproperlyConfigured, match="images"):
        make_route(id="x", provider="openai", model="m", images="yes")
