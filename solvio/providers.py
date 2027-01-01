"""Provider-specific wire formats terminate here. Only public answer text is returned."""

import asyncio
import base64
import ipaddress
import json
import socket
from collections.abc import AsyncIterator
from urllib.parse import urlsplit

import httpx
from django.conf import settings

from .catalog import CLAUDE, Route, routes
from .context_window import cost
from .meter import Meter
from .outbound import before_inference, before_request


def structured_route(route):
    return (
        getattr(route, "provider", None) == "anthropic"
        and route.base_url == "https://api.anthropic.com/v1"
        and route.model in CLAUDE
    )


class ProviderError(Exception):
    pass


class IncompleteResponse(ProviderError):
    """Only an interrupted text generation is eligible for a bounded restart."""

    def __init__(
        self, message="The model response was interrupted. No complete answer was received."
    ):
        super().__init__(message)


class LostConnection(IncompleteResponse):
    """The connection ended during a reply. The model didn't run out of room."""


class Unreachable(ProviderError):
    """No reply came, for a reason that may pass. The same request can be sent again."""


class Rejected(ProviderError):
    """The provider refused the request itself, for example because of an image."""


# Some compatible gateways put an error in the assistant text and still send "stop".
INTERRUPTION = "the selected model cannot continue this conversation."


def interrupted(text):
    return INTERRUPTION in text.lower()


class RateLimited(ProviderError):
    message = "Model rate limit reached. Try again later."

    def __init__(self):
        super().__init__(self.message)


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


def output_limit(
    route,
    planning,
    effort,
    *,
    passages=False,
    extended_planning=False,
    screening=False,
    program=False,
    papers=False,
):
    # Some models charge hidden reasoning against the same generation budget.
    if program:
        limit = 32768 if route.levels and effort not in ("off", "none") else 16384
    elif passages and (planning or effort in ("off", "none")):
        # Multi-record extraction can exhaust the search planner's budget before
        # a reasoning model emits even the first structured field.
        limit = 2048 if planning else 4096
        if planning and extended_planning:
            # Whole-answer checks can include multiple rounds and hidden reasoning.
            limit = 8192
        if route.levels:
            # Abstract screening compares several studies in one request.
            limit = 16384 if screening else 8192
    elif planning:
        # A short JSON reply, but some models reason first without being asked.
        limit = 2048
    else:
        limit = 16384 if route.levels and effort not in ("off", "none") else 4096
        if papers:
            # Models that reason without being asked weigh up to 84 passages first.
            limit = max(limit, 10240)
    return min(limit, route.context_window // 2) if route.context_window else limit


def reply_object(raw):
    """The JSON object in a reply. A model that corrects itself sends another one, which counts."""
    decoder, at, found = json.JSONDecoder(), raw.index("{"), None
    while at >= 0:
        found, end = decoder.raw_decode(raw, at)
        at = raw.find("{", end)
    return found


async def sees(route):
    """Whether this model can look at figures. Ollama reports it for each model."""
    if route.images is not None:
        return route.images
    try:
        async with httpx.AsyncClient(timeout=6, trust_env=False) as client:
            reply = await client.post(route.base_url + "/api/show", json={"model": route.model})
            reply.raise_for_status()
            return "vision" in (reply.json().get("capabilities") or ())
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        return False


def image_format(data):
    return "jpeg" if data.startswith(b"\xff\xd8") else "png"


def wire(provider, message):
    """One message as its provider expects it. Images are PNG or JPEG and go before the text."""
    role, text, images = message["role"], message["content"], message.get("images") or ()
    if provider == "bedrock":
        shown = [
            {"image": {"format": image_format(data), "source": {"bytes": data}}} for data in images
        ]
        return {"role": role, "content": [*shown, {"text": text}]}
    if not images:
        return {"role": role, "content": text}
    encoded = [("image/" + image_format(d), base64.b64encode(d).decode()) for d in images]
    if provider == "ollama":
        return {"role": role, "content": text, "images": [data for _, data in encoded]}
    if provider == "anthropic":
        shown = [
            {"type": "image", "source": {"type": "base64", "media_type": kind, "data": data}}
            for kind, data in encoded
        ]
    else:
        urls = [{"url": f"data:{kind};base64,{data}"} for kind, data in encoded]
        shown = [{"type": "image_url", "image_url": url} for url in urls]
    return {"role": role, "content": [*shown, {"type": "text", "text": text}]}


def request_data(system, messages, planning, route=None, effort="default", limit=None):
    route = route or routes()["default"]
    limit = limit or output_limit(route, planning, effort)
    provider = route.provider
    headers = {}
    messages = [wire(provider, m) for m in messages]
    body = {"model": route.model, "stream": True, "messages": messages}
    body.update(reasoning_fields(route, effort))
    if provider == "anthropic":
        headers.update({"x-api-key": route.api_key, "anthropic-version": "2023-06-01"})
        body.update(system=system, max_tokens=limit)
        return "/messages", headers, body
    body["messages"] = [{"role": "system", "content": system}, *messages]
    if route.api_key:
        headers["Authorization"] = f"Bearer {route.api_key}"
    if provider == "ollama":
        # The flash cloud endpoint otherwise spends the whole structured
        # planning allowance before emitting JSON. Keep answer settings intact.
        if (
            planning
            and effort == "default"
            and ("off" in route.levels or route.model == "glm-5.3-flash:cloud")
        ):
            body["think"] = False
        body["options"] = {"num_predict": limit}
        return "/api/chat", headers, body
    if route.stream_usage:
        body["stream_options"] = {"include_usage": True}
    return "/chat/completions", headers, body


async def read_openai_usage(lines, meter):
    # Optional accounting after the answer finished must not lose a valid response.
    try:
        async with asyncio.timeout(3):
            async for line in lines:
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    return
                event = json.loads(data)
                if isinstance(event, dict) and isinstance(event.get("usage"), dict):
                    meter.observe(event)
                    return
    except (TimeoutError, httpx.HTTPError, ValueError):
        return


async def read_stream(response, provider, meter=None):
    # Keep enough overlap for a gateway error split between arbitrary chunks.
    tail = ""
    failed = False
    try:
        async for chunk in stream_events(response, provider, meter):
            joined = tail + chunk
            if failed or interrupted(joined):
                # Drain the stream to retain any usage trailer for the failed call.
                failed = True
                continue
            tail = joined[-len(INTERRUPTION) :]
            yield chunk
    except (httpx.ReadError, httpx.ReadTimeout, httpx.RemoteProtocolError) as exc:
        raise LostConnection() from exc
    if failed:
        raise IncompleteResponse()


async def stream_events(response, provider, meter):
    lines = response.aiter_lines()
    async for line in lines:
        if provider != "ollama":
            if not line.startswith("data:"):
                continue
            line = line[5:].strip()
        if not line:
            continue
        if line == "[DONE]" and provider == "openai":
            return
        event = json.loads(line)
        if "error" in event:
            raise ProviderError("The provider reported an error during generation.")
        if meter:
            meter.observe(event)
        if provider == "ollama":
            if content := event.get("message", {}).get("content"):
                yield content
            if event.get("done"):
                reason = event.get("done_reason")
                if reason == "length":
                    raise IncompleteResponse("The model reached its output limit.")
                if reason not in (None, "stop"):
                    raise ProviderError("Ollama stopped the response early.")
                return
        elif provider == "anthropic":
            if event["type"] == "content_block_delta" and event["delta"]["type"] == "text_delta":
                yield event["delta"]["text"]
            if event["type"] == "message_delta":
                reason = event.get("delta", {}).get("stop_reason")
                if reason == "max_tokens":
                    raise IncompleteResponse("The model reached its output limit.")
                if reason == "refusal":
                    raise ProviderError(
                        "The model declined this request under its provider’s safety policy. "
                        "Reword the question or choose another model."
                    )
                if reason not in (None, "end_turn", "stop_sequence"):
                    raise ProviderError("Anthropic stopped the response early.")
            if event["type"] == "message_stop":
                return
        elif choices := event.get("choices"):
            choice = choices[0]
            if choice.get("delta", {}).get("refusal"):
                raise ProviderError("The provider declined this response.")
            if content := choice.get("delta", {}).get("content"):
                yield content
            if choice.get("finish_reason") is not None:
                if meter and meter.route.stream_usage:
                    await read_openai_usage(lines, meter)
                if choice["finish_reason"] == "length":
                    raise IncompleteResponse("The model reached its output limit.")
                if choice["finish_reason"] != "stop":
                    raise ProviderError("The provider stopped the response early.")
                return
    raise IncompleteResponse("The model stream ended unexpectedly.")


def open_bedrock(system, messages, planning, route, effort, limit=None):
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
        options["inferenceConfig"] = {"maxTokens": limit or output_limit(route, planning, effort)}
    return client.converse_stream(
        modelId=route.model,
        system=[{"text": system}],
        messages=[wire("bedrock", m) for m in messages],
        **options,
    )["stream"]


async def bedrock(system, messages, planning, route, effort, stage, limit):
    await before_request()
    meter = Meter(route, stage)
    stream = await asyncio.to_thread(open_bedrock, system, messages, planning, route, effort, limit)
    try:
        events = iter(stream)
        stop = None
        while event := await asyncio.to_thread(next, events, None):
            meter.observe(event)
            if "messageStop" in event:
                stop = event["messageStop"].get("stopReason")
            if stop:
                continue
            if text := event.get("contentBlockDelta", {}).get("delta", {}).get("text"):
                yield text
        if stop in (None, "max_tokens"):
            raise IncompleteResponse()
        if stop not in ("end_turn", "stop_sequence"):
            raise ProviderError("Bedrock stopped the response early.")
    finally:
        stream.close()


async def generate(
    system: str,
    messages: list[dict],
    *,
    planning=False,
    passages=False,
    extended_planning=False,
    route: Route | None = None,
    effort="default",
    stage="answer",
    response_schema: dict | None = None,
    papers=False,
    most: int | None = None,
) -> AsyncIterator[str]:
    route = route or routes()["default"]
    limit = most or output_limit(
        route,
        planning,
        effort,
        passages=passages,
        extended_planning=extended_planning,
        screening=stage.startswith("screen"),
        program=stage.startswith("code"),
        papers=papers,
    )
    if route.context_window:
        available = route.context_window - cost(system, messages)
        if available < output_limit(route, planning, effort):
            raise ProviderError(
                "Estimated input and reply exceed the configured context window. Shorten the request, reduce evidence or use a larger window."
            )
        limit = min(limit, available)
    await before_inference(stage)
    if route.provider == "bedrock":
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            async for chunk in bedrock(system, messages, planning, route, effort, stage, limit):
                yield chunk
        except (BotoCoreError, ClientError) as exc:
            code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if code == "ValidationException":
                raise Rejected("Bedrock rejected this request. Check the model’s limits.") from exc
            # In the middle of a reply the name starts with a small letter.
            if str(code).casefold() in ("throttlingexception", "toomanyrequestsexception"):
                raise RateLimited() from exc
            raise ProviderError("Check Bedrock access, model ID and region.") from exc
        return

    path, headers, body = request_data(system, messages, planning, route, effort, limit)
    if response_schema is not None and route.provider == "anthropic":
        body.setdefault("output_config", {})["format"] = {
            "type": "json_schema",
            "schema": response_schema,
        }
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(90, connect=8),
            trust_env=False,
            event_hooks={"request": [before_request]},
        ) as client:
            if settings.CLOUD_ONLY:
                await require_cloud(client, route)
            meter = Meter(route, stage)
            async with client.stream(
                "POST", route.base_url + path, headers=headers, json=body
            ) as response:
                if response.status_code in (401, 403):
                    raise ProviderError(
                        "Model access denied. Check provider credentials or Ollama sign-in."
                    )
                if response.status_code == 429:
                    raise RateLimited()
                if response.status_code == 404:
                    raise ProviderError(
                        "Model or endpoint unavailable. Check the configured model name and URL."
                    )
                if response.status_code in (400, 422):
                    raise Rejected(
                        "The model rejected this request. Check context size and reasoning settings."
                    )
                response.raise_for_status()
                async for chunk in read_stream(response, route.provider, meter):
                    yield chunk
    except httpx.HTTPError as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        passing = (
            isinstance(exc, httpx.TransportError) or status and (status >= 500 or status == 408)
        )
        raise (Unreachable if passing else ProviderError)(
            "Could not reach the model. Check the configured service and retry."
        ) from exc
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ProviderError("The model returned an unexpected stream format.") from exc
