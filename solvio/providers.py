"""Provider-specific wire formats terminate here. Only public answer text is returned."""

import asyncio
import ipaddress
import json
import socket
from collections.abc import AsyncIterator
from urllib.parse import urlsplit

import httpx
from django.conf import settings

from .catalog import Route, routes
from .outbound import before_request


class ProviderError(Exception):
    pass


async def require_cloud(client, route):
    if not route.cloud:
        raise ProviderError("Local inference is disabled on this machine.")
    if route.provider == "ollama":
        # A name alone is insufficient. Check the installed manifest before any inference.
        response = await client.get(route.base_url + "/api/tags", timeout=6)
        response.raise_for_status()
        entries = [item for item in response.json()["models"] if item.get("name") == route.model]
        if (
            not route.model.endswith((":cloud", "-cloud"))
            or len(entries) != 1
            or entries[0].get("remote_host") != "https://ollama.com"
            or not entries[0].get("remote_model")
        ):
            raise ProviderError("Ollama did not confirm a cloud model. No inference was started.")
        return
    host = urlsplit(route.base_url).hostname
    try:
        addresses = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ProviderError("Could not resolve the cloud endpoint.") from exc
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise ProviderError("Solvio requires a remote cloud endpoint.")


def reasoning_fields(route: Route, effort: str):
    if not route.accepts(effort):
        raise ProviderError("Unsupported reasoning level for this model.")
    if effort == "default":
        return {}
    if route.provider == "openai":
        return {"reasoning_effort": effort}
    if route.provider == "ollama":
        return {"think": {"on": True, "off": False}.get(effort, effort)}
    if route.provider == "bedrock" and "amazon.nova-2-lite" in route.model:
        return {"reasoningConfig": {"type": "enabled", "maxReasoningEffort": effort}}
    return {"thinking": {"type": "adaptive"}, "output_config": {"effort": effort}}


def output_limit(route, planning, effort):
    # Some models charge hidden reasoning against the same generation budget.
    if planning:
        return 2048 if route.levels else 512
    if route.levels and effort not in ("off", "none"):
        return 16384
    return 4096


def request_data(system, messages, planning, route=None, effort="default"):
    route = route or routes()["default"]
    provider = route.provider
    headers = {}
    body = {"model": route.model, "stream": True, "messages": messages}
    body.update(reasoning_fields(route, effort))
    if provider == "anthropic":
        headers.update({"x-api-key": route.api_key, "anthropic-version": "2023-06-01"})
        body.update(system=system, max_tokens=output_limit(route, planning, effort))
        return "/messages", headers, body
    body["messages"] = [{"role": "system", "content": system}, *messages]
    if route.api_key:
        headers["Authorization"] = f"Bearer {route.api_key}"
    if provider == "ollama":
        if planning and "off" in route.levels and effort == "default":
            body["think"] = False
        body["options"] = {"num_predict": output_limit(route, planning, effort)}
        return "/api/chat", headers, body
    return "/chat/completions", headers, body


async def read_stream(response, provider):
    async for line in response.aiter_lines():
        if provider != "ollama":
            if not line.startswith("data:"):
                continue
            line = line[5:].strip()
        if not line:
            continue
        if line == "[DONE]":
            return
        event = json.loads(line)
        if "error" in event:
            raise ProviderError("The provider reported an error during generation.")
        if provider == "ollama":
            if content := event.get("message", {}).get("content"):
                yield content
            if event.get("done"):
                if event.get("done_reason") == "length":
                    raise ProviderError("The model reached its output limit.")
                return
        elif provider == "anthropic":
            if event["type"] == "content_block_delta" and event["delta"]["type"] == "text_delta":
                yield event["delta"]["text"]
            if (
                event["type"] == "message_delta"
                and event["delta"].get("stop_reason") == "max_tokens"
            ):
                raise ProviderError("The model reached its output limit.")
            if event["type"] == "message_stop":
                return
        elif choices := event.get("choices"):
            choice = choices[0]
            if content := choice.get("delta", {}).get("content"):
                yield content
            if choice.get("finish_reason") == "length":
                raise ProviderError("The model reached its output limit.")
            if choice.get("finish_reason") == "stop":
                return
    raise ProviderError("The model stream ended unexpectedly.")


def open_bedrock(system, messages, planning, route, effort):
    import boto3
    from botocore.config import Config

    client = boto3.client(
        "bedrock-runtime",
        region_name=route.region,
        config=Config(
            ignore_configured_endpoint_urls=True,
            connect_timeout=8,
            read_timeout=90,
            retries={"max_attempts": 1},
        ),
    )
    extra = reasoning_fields(route, effort)
    options = {"additionalModelRequestFields": extra} if extra else {}
    if "reasoningConfig" not in extra or effort != "high":
        options["inferenceConfig"] = {"maxTokens": output_limit(route, planning, effort)}
    return client.converse_stream(
        modelId=route.model,
        system=[{"text": system}],
        messages=[{"role": m["role"], "content": [{"text": m["content"]}]} for m in messages],
        **options,
    )["stream"]


async def bedrock(system, messages, planning, route, effort):
    await before_request()
    stream = await asyncio.to_thread(open_bedrock, system, messages, planning, route, effort)
    try:
        events = iter(stream)
        while event := await asyncio.to_thread(next, events, None):
            if "messageStop" in event:
                if event["messageStop"].get("stopReason") not in ("end_turn", "stop_sequence"):
                    raise ProviderError("Bedrock stopped the response early.")
                return
            if text := event.get("contentBlockDelta", {}).get("delta", {}).get("text"):
                yield text
        raise ProviderError("Bedrock ended the stream unexpectedly.")
    finally:
        stream.close()


async def generate(
    system: str,
    messages: list[dict],
    *,
    planning=False,
    route: Route | None = None,
    effort="default",
) -> AsyncIterator[str]:
    route = route or routes()["default"]
    if route.provider == "bedrock":
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            async for chunk in bedrock(system, messages, planning, route, effort):
                yield chunk
        except (BotoCoreError, ClientError) as exc:
            raise ProviderError("Check Bedrock access, model ID and region.") from exc
        return

    path, headers, body = request_data(system, messages, planning, route, effort)
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(90, connect=8),
            trust_env=False,
            event_hooks={"request": [before_request]},
        ) as client:
            if settings.CLOUD_ONLY:
                await require_cloud(client, route)
            async with client.stream(
                "POST", route.base_url + path, headers=headers, json=body
            ) as response:
                if response.status_code in (401, 403):
                    raise ProviderError(
                        "Model access denied. Check provider credentials or Ollama sign-in."
                    )
                if response.status_code == 429:
                    raise ProviderError("Model rate limit reached. Try again later.")
                if response.status_code == 404:
                    raise ProviderError(
                        "Model or endpoint unavailable. Check the configured model name and URL."
                    )
                if response.status_code in (400, 422):
                    raise ProviderError(
                        "The model rejected this request. Check context size and reasoning settings."
                    )
                response.raise_for_status()
                async for chunk in read_stream(response, route.provider):
                    yield chunk
    except httpx.HTTPError as exc:
        raise ProviderError(
            "Could not reach the model. Check the configured service and retry."
        ) from exc
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ProviderError("The model returned an unexpected stream format.") from exc
