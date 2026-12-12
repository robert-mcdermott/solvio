"""Inspect deployment tools offline. A live check requires one explicit search ID."""

import asyncio
import json
from time import monotonic

import httpx
from django.core.management.base import BaseCommand, CommandError

from solvio.evidence import search
from solvio.search_policy import enabled_services
from solvio.tool_health import latest, remember
from solvio.tool_registry import contracts


async def probe(tool):
    started = monotonic()
    async with httpx.AsyncClient(timeout=tool["timeoutSeconds"]) as client:
        trace, _ = await search(client, tool["name"], ["example"])
    return remember(
        tool["name"],
        tool["service"],
        trace.get("failure", "ok"),
        round((monotonic() - started) * 1000),
    )


class Command(BaseCommand):
    help = (
        "List tool contracts offline or check one enabled public service with the term 'example'."
    )
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument(
            "--schemas", action="store_true", help="Include input and output schemas."
        )
        parser.add_argument("--live", metavar="SEARCH_ID", help="Send one public search attempt.")

    def handle(self, *args, **options):
        tools = list(contracts(enabled_services()))
        live = options["live"]
        if live is not None:
            tools = [t for t in tools if t["toolId"] == live and "service" in t]
            if len(tools) != 1:
                raise CommandError("Choose one enabled public search ID from inspect_tools.")
        for tool in tools:
            if not options["schemas"]:
                del tool["inputSchema"], tool["outputSchema"]
            if "service" in tool:
                tool["health"] = (
                    asyncio.run(probe(tool)) if live else latest(tool["name"], tool["service"])
                )
        self.stdout.write(json.dumps(tools, indent=2))
        if live and tools[0]["health"]["status"] != "ok":
            raise CommandError("Public service check failed. See the reported status.")
