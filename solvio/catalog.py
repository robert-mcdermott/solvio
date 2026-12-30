"""Operator-controlled model catalog. No network destinations or keys from the browser."""

import hashlib
import ipaddress
import os
import re
import tomllib
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

ENDPOINTS = {
    "ollama": "http://localhost:11434",
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "bedrock": "",
}
STANDARD = ("low", "medium", "high")
# Direct Anthropic models tested with every effort level and structured output.
CLAUDE = ("claude-haiku-5-5", "claude-sonnet-5-5", "claude-sonnet-5-6")
# Levels that Chat Completions reported for each OpenAI model in December 2026.
GPT = {
    ("none", *STANDARD): ("gpt-5.1",),
    ("none", *STANDARD, "xhigh"): (
        *("gpt-5.2", "gpt-5.4", "gpt-5.4-mini", "gpt-5.4-nano", "gpt-5.5"),
        *("gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna"),
        *("gpt-6-sol", "gpt-6-luna", "gpt-6.1-terra"),
    ),
    (*STANDARD, "xhigh"): (
        *("gpt-6.1-sol", "gpt-6.2-sol", "gpt-6-astra", "gpt-6.2-astra", "gpt-6.3-astra"),
    ),
}


def capabilities(provider, model):
    """Conservative defaults. Other deployments declare their own supported subset."""
    if provider == "ollama":
        if model.startswith("gpt-oss:"):
            return STANDARD
        if model == "ergo:cloud":
            return ("off", "on")
    if provider == "openai":
        if re.fullmatch(r"(?:o3(?:-mini)?|o4-mini)(?:-\d{4}-\d\d-\d\d)?", model):
            return STANDARD
        if re.fullmatch(r"gpt-5(?:-mini|-nano)?(?:-\d{4}-\d\d-\d\d)?", model):
            return ("minimal", *STANDARD)
        base = re.sub(r"-\d{4}-\d\d-\d\d$", "", model)
        return next((levels for levels, models in GPT.items() if base in models), ())
    if provider == "anthropic" and model in CLAUDE:
        return (*STANDARD, "xhigh", "max")
    if provider in ("anthropic", "bedrock"):
        if re.search(r"claude-(opus|sonnet)-4-6\b", model):
            return (*STANDARD, "max") if "opus" in model or provider == "anthropic" else STANDARD
        if re.search(r"claude-opus-4-[78]\b", model):
            return (*STANDARD, "xhigh", "max")
    if provider == "bedrock" and "amazon.nova-2-lite" in model:
        return STANDARD
    return ()


def views_images(provider, model, url):
    """Whether the model can look at a figure. None means that Ollama has to be asked."""
    if provider == "ollama":
        return None
    if provider in ("anthropic", "bedrock"):
        return "claude" in model
    # A compatible gateway can serve any model, so its operator says so.
    return url == ENDPOINTS["openai"] and bool(re.match(r"gpt-[56]|o3(?!-mini)|o4-mini", model))


@dataclass(frozen=True)
class Route:
    id: str
    provider: str
    model: str
    base_url: str
    api_key: str = field(repr=False)
    region: str
    levels: tuple[str, ...]
    rates: tuple[Decimal, Decimal] | None
    stream_usage: bool
    context_window: int | None = None
    images: bool | None = False

    @property
    def cloud(self):
        if self.provider == "bedrock":
            return True
        if self.provider == "ollama":
            return self.model.endswith((":cloud", "-cloud"))
        parts = urlsplit(self.base_url)
        host = parts.hostname.rstrip(".")
        try:
            public = ipaddress.ip_address(host).is_global
        except ValueError:
            public = "." in host and not host.endswith((".localhost", ".local", ".internal"))
        return parts.scheme == "https" and public

    @property
    def fingerprint(self):
        identity = (
            self.id,
            self.provider,
            self.model,
            self.base_url,
            self.region if self.provider == "bedrock" else "",
        )
        return hashlib.sha256(repr(identity).encode()).hexdigest()

    def public(self):
        return {
            "id": self.id,
            "provider": self.provider,
            "model": self.model,
            "levels": self.levels,
            "cloud": self.cloud,
            "version": self.fingerprint,
            "contextWindow": self.context_window,
            "defaultReserve": 16384 if self.levels else 4096,
        }

    def accepts(self, level):
        return level == "default" or level in self.levels


def rates_for(input_usd, output_usd):
    if input_usd is None and output_usd is None:
        return None
    if any(
        not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6})?", str(value))
        for value in (input_usd, output_usd)
    ):
        raise ImproperlyConfigured(
            "Provide both nonnegative USD rates per million tokens with up to six decimal places."
        )
    return Decimal(str(input_usd)), Decimal(str(output_usd))


def make_route(
    *,
    id,
    provider,
    model,
    base_url=None,
    api_key="",
    region="",
    levels=None,
    input_usd_per_million=None,
    output_usd_per_million=None,
    stream_usage=None,
    context_window=None,
    images=None,
):
    if context_window is not None and (
        type(context_window) is not int or not 4096 <= context_window <= 10_000_000
    ):
        raise ImproperlyConfigured("Use a context window of 4,096 to 10,000,000 tokens.")
    if (
        not re.fullmatch(r"[a-zA-Z0-9._-]{1,64}", id)
        or provider not in ENDPOINTS
        or not 0 < len(model) <= 256
    ):
        raise ImproperlyConfigured("Invalid model route.")
    url = (base_url if base_url is not None else ENDPOINTS[provider]).rstrip("/")
    parts = urlsplit(url)
    if provider != "bedrock" and (
        not parts.hostname
        or parts.scheme not in ("http", "https")
        or parts.username
        or parts.query
        or parts.fragment
    ):
        raise ImproperlyConfigured(f"Invalid inference endpoint for {id}.")
    if images is None:
        images = views_images(provider, model, url)
    elif type(images) is not bool:
        raise ImproperlyConfigured(f"Set images to true or false for {id}.")
    supported = capabilities(provider, model)
    if levels is None:
        levels = supported
    if not isinstance(levels, (list, tuple)) or len(levels) != len(set(levels)):
        raise ImproperlyConfigured(f"Invalid reasoning settings for {id}.")
    allowed = set(supported or STANDARD)
    if not supported and provider == "openai":
        allowed.update(["minimal", "none", "xhigh", "max"])
    elif not supported and provider == "ollama":
        allowed.update(["on", "off", "xhigh", "max"])
    elif not supported and (
        provider == "anthropic" or (provider == "bedrock" and "claude" in model)
    ):
        allowed.update(["xhigh", "max"])
    elif not supported and provider == "bedrock":
        allowed.clear()
    if not set(levels) <= allowed or (
        set(levels) & {"on", "off"} and not set(levels) <= {"on", "off"}
    ):
        raise ImproperlyConfigured(f"Unsupported reasoning levels for {id}.")
    if stream_usage is None:
        stream_usage = provider == "openai" and url == ENDPOINTS["openai"]
    elif provider != "openai" or type(stream_usage) is not bool:
        raise ImproperlyConfigured("stream_usage must be a boolean on an OpenAI protocol route.")
    return Route(
        id,
        provider,
        model,
        url,
        api_key,
        region,
        tuple(levels),
        rates_for(input_usd_per_million, output_usd_per_million),
        stream_usage,
        context_window,
        images,
    )


# Settings that enable models by name alone, and the IDs each one takes. Bedrock IDs start with a
# vendor or a routing prefix. Longer ones, such as ARNs, go in the TOML catalog.
ENABLED = {
    "anthropic": r"claude-[a-z0-9][a-z0-9.-]{0,46}",
    "openai": r"(?:gpt-|o)\d[a-z0-9.-]{0,46}",
    "bedrock": r"(?=.{1,56}$)[a-z0-9-]+\.[a-z0-9][a-z0-9.:-]*",
}


def load_routes(path, region, *, anthropic_models="", openai_models="", bedrock_models=""):
    """Add explicitly enabled Claude, OpenAI and Bedrock models to any operator-managed routes."""
    items = []
    if path:
        with Path(path).open("rb") as f:
            items.extend(tomllib.load(f)["models"])
    enabled = {
        "anthropic": anthropic_models,
        "openai": openai_models,
        "bedrock": bedrock_models,
    }
    for provider, names in enabled.items():
        for value in names.split(",") if names.strip() else ():
            model = value.strip()
            if not re.fullmatch(ENABLED[provider], model):
                name = f"SOLVIO_{provider.upper()}_MODELS"
                raise ImproperlyConfigured(f"Check the model IDs in {name}.")
            item = {
                "id": f"{provider}-{model}".replace(":", "-"),
                "model": model,
                "provider": provider,
            }
            if provider != "bedrock":  # Bedrock uses the AWS credentials.
                item["api_key_env"] = f"{provider.upper()}_API_KEY"
            items.append(item)
    routes = {}
    for item in items:
        key_name = item.pop("api_key_env", None)
        if "api_key" in item:
            raise ImproperlyConfigured("Supply api_key_env instead of an inline secret.")
        key = os.getenv(key_name, "") if key_name else ""
        if key_name and not key:
            raise ImproperlyConfigured(f"Missing environment variable {key_name}.")
        item.setdefault("region", region)
        route = make_route(**item, api_key=key)
        if route.id == "default" or route.id in routes:
            raise ImproperlyConfigured("Model identifiers must be unique. 'default' is reserved.")
        routes[route.id] = route
    return routes


def routes():
    primary = make_route(
        id="default",
        provider=settings.PROVIDER,
        model=settings.MODEL,
        base_url=settings.BASE_URL,
        api_key=settings.API_KEY,
        region=settings.AWS_REGION,
        levels=settings.REASONING_LEVELS,
        input_usd_per_million=settings.INPUT_USD_PER_MILLION,
        output_usd_per_million=settings.OUTPUT_USD_PER_MILLION,
        stream_usage=settings.STREAM_USAGE,
        context_window=settings.CONTEXT_WINDOW,
        images=settings.MODEL_IMAGES,
    )
    if settings.CLOUD_ONLY and not primary.cloud:
        raise ImproperlyConfigured("The default model must be remote with SOLVIO_CLOUD_ONLY=1.")
    return {
        "default": primary,
        **{
            key: route
            for key, route in settings.EXTRA_MODELS.items()
            if not settings.CLOUD_ONLY or route.cloud
        },
    }


def reviewer_snapshot(route, reasoning):
    return {
        "route": route.id,
        "version": route.fingerprint,
        "provider": route.provider,
        "model": route.model,
        "reasoning": reasoning,
    }


def reviewer_route(selection):
    """Resolve only the exact endpoint and effort chosen at submission."""
    if not isinstance(selection, dict) or not isinstance(selection.get("route"), str):
        return None
    route = routes().get(selection["route"])
    level = selection.get("reasoning")
    if route and route.accepts(level) and selection == reviewer_snapshot(route, level):
        return route
    return None
