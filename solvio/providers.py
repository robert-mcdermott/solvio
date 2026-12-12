"""Provider-specific wire formats terminate here. Only public answer text is returned."""

import asyncio
import json
from collections.abc import AsyncIterator

import httpx
from django.conf import settings


class ProviderError(Exception):
    pass


def request_data(system, messages, planning):
    provider = settings.PROVIDER
    headers = {}
    body = {"model": settings.MODEL, "stream": True, "messages": messages}
    if provider == "anthropic":
        headers.update({"x-api-key": settings.API_KEY, "anthropic-version": "2023-06-01"})
        body.update(system=system, max_tokens=512 if planning else 4096)
        return "/messages", headers, body
    body["messages"] = [{"role": "system", "content": system}, *messages]
    if settings.API_KEY:
        headers["Authorization"] = f"Bearer {settings.API_KEY}"
    if provider == "ollama":
        if settings.MODEL == "ergo:cloud":
            body["think"] = False
        body["options"] = {"num_predict": 512 if planning else 4096}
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


def open_bedrock(system, messages, planning):
    import boto3
    from botocore.config import Config

    client = boto3.client(
        "bedrock-runtime",
        region_name=settings.AWS_REGION,
        config=Config(connect_timeout=8, read_timeout=90, retries={"max_attempts": 1}),
    )
    return client.converse_stream(
        modelId=settings.MODEL,
        system=[{"text": system}],
        messages=[{"role": m["role"], "content": [{"text": m["content"]}]} for m in messages],
        inferenceConfig={"maxTokens": 512 if planning else 4096},
    )["stream"]


async def bedrock(system, messages, planning):
    stream = await asyncio.to_thread(open_bedrock, system, messages, planning)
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


async def generate(system: str, messages: list[dict], *, planning=False) -> AsyncIterator[str]:
    if settings.PROVIDER == "bedrock":
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            async for chunk in bedrock(system, messages, planning):
                yield chunk
        except (BotoCoreError, ClientError) as exc:
            raise ProviderError("Check Bedrock access, model ID and region.") from exc
        return

    path, headers, body = request_data(system, messages, planning)
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(90, connect=8), trust_env=False
        ) as client:
            async with client.stream(
                "POST", settings.BASE_URL + path, headers=headers, json=body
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
                response.raise_for_status()
                async for chunk in read_stream(response, settings.PROVIDER):
                    yield chunk
    except httpx.HTTPError as exc:
        raise ProviderError(
            "Could not reach the model. Check the configured service and retry."
        ) from exc
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ProviderError("The model returned an unexpected stream format.") from exc
