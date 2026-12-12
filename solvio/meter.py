"""Per-call counters. No provider payload, messages or reasoning text are retained."""

from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal

_calls = ContextVar[list | None]("usage_calls", default=None)


@contextmanager
def collect_calls(calls):
    token = _calls.set(calls)
    try:
        yield
    finally:
        _calls.reset(token)


def count(value):
    return value if type(value) is int and 0 <= value <= 1_000_000_000 else None


class Meter:
    def __init__(self, route, stage):
        self.route = route
        self.entry = {"stage": stage, "input": None, "output": None, "usd": None}
        self.anthropic = {}
        calls = _calls.get()
        if calls is not None:
            calls.append(self.entry)

    def report(self, inputs, outputs):
        inputs, outputs = count(inputs), count(outputs)
        self.entry.update(input=inputs, output=outputs, usd=None)
        if self.route.rates and inputs is not None and outputs is not None:
            incoming, outgoing = self.route.rates
            usd = (inputs * incoming + outputs * outgoing) / Decimal(1_000_000)
            self.entry["usd"] = format(usd, "f")

    def observe(self, event):
        provider = self.route.provider
        if provider == "ollama":
            if event.get("done"):
                self.report(event.get("prompt_eval_count"), event.get("eval_count"))
        elif provider == "openai":
            if isinstance(usage := event.get("usage"), dict):
                self.report(usage.get("prompt_tokens"), usage.get("completion_tokens"))
        elif provider == "anthropic":
            if event.get("type") == "message_start":
                message = event.get("message")
                usage = message.get("usage") if isinstance(message, dict) else None
            elif event.get("type") == "message_delta":
                usage = event.get("usage")
            else:
                return
            if not isinstance(usage, dict):
                return
            # Deltas are cumulative. The initial output count is not the final count.
            for key in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
                if key in usage:
                    self.anthropic[key] = count(usage[key])
            parts = self.anthropic
            inputs = (
                sum(parts.values())
                if "input_tokens" in parts and None not in parts.values()
                else None
            )
            outputs = usage.get("output_tokens") if event["type"] == "message_delta" else None
            self.report(inputs, outputs)
        elif provider == "bedrock":
            meta = event.get("metadata")
            if isinstance(meta, dict) and isinstance(usage := meta.get("usage"), dict):
                self.report(usage.get("inputTokens"), usage.get("outputTokens"))
