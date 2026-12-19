"""Opt-in paid Haiku evaluation through the same composer and report preview as a researcher."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from django.conf import settings
from django.db import connections

from benchmarks.chat_journey import chat as chat
from benchmarks.chat_journey import (
    django_db_modify_db_settings as django_db_modify_db_settings,
)
from solvio.catalog import routes
from solvio.cohort_reviews import digest
from solvio.management.commands.replay_investigation import verified_replay
from solvio.management.report_benchmark import LIMITS, load_cases
from solvio.models import Turn
from solvio.sources import PUBMED

MODEL = "claude-haiku-5-5"
MANIFEST = Path(__file__).with_name(
    {"update": "update_questions.json", "findings": "finding_questions.json"}[
        os.getenv("SOLVIO_CHAT_SUITE", "update")
    ]
)


@pytest.mark.skipif(os.getenv("SOLVIO_LIVE_CHAT") != "1", reason="paid live investigation")
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["live"], indirect=True)
@pytest.mark.parametrize("case_id", [case["id"] for case in load_cases(MANIFEST)])
def test_investigation(chat, case_id, monkeypatch):
    route = routes()["default"]
    assert settings.CLOUD_ONLY and route.cloud and bool(route.api_key)
    assert (route.provider, route.model, route.base_url) == (
        "anthropic",
        MODEL,
        "https://api.anthropic.com/v1",
    )
    (case,) = load_cases(MANIFEST, case_id)
    folder = Path(os.environ["SOLVIO_CHAT_OUTPUT"]) / case_id
    folder.mkdir(mode=0o700, parents=True)
    (folder / "manifest.json").write_text(json.dumps({"sha256": digest([case])}))
    page, posts = chat
    models = []
    original = httpx.Response.aiter_lines

    async def lines(response):
        async for line in original(response):
            if (
                response.request.url.host == "api.anthropic.com"
                and line.startswith("data:")
                and "message_start" in line
            ):
                event = json.loads(line[5:])
                if event.get("type") == "message_start":
                    models.append(event["message"]["model"])
                    print("API model", models[-1], len(models), flush=True)
            yield line

    monkeypatch.setattr(httpx.Response, "aiter_lines", lines)
    attempts = []
    previous = None

    def allow(request_route):
        data = request_route.request.post_data_json
        posts.append(data)
        if (
            len(posts) > len(case["questions"])
            or len(posts) != len(attempts) + 1
            or data.get("question") != case["questions"][len(attempts)]
            or data.get("mode") != "investigation"
            or not data.get("orchestrated")
            or data.get("discovery") != LIMITS
            or data.get("route") != "default"
            or data.get("planFrom") != previous
        ):
            return request_route.abort()
        request_route.continue_()

    page.route(page.url.rstrip("/") + "/api/chat", allow)
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        for i, question in enumerate(case["questions"], 1):
            start = len(models)
            box = page.get_by_label("Ask Solvio")
            box.fill(question)
            if previous:
                page.get_by_role("button", name="Start a separate report").wait_for()
            box.press("Enter")
            approve = page.get_by_role("button", name="Approve investigation")
            approve.wait_for(timeout=120000)
            turn = pool.submit(Turn.objects.get, question=question).result()
            assert turn.status == "awaiting" and turn.plan["sources"] == [PUBMED]
            assert turn.plan["discovery"] == LIMITS and turn.model == MODEL
            print("Review", i, turn.plan["steps"], flush=True)
            approve.click()
            button = page.get_by_role("button", name="Investigation report").nth(i - 1)
            for _ in range(600):
                page.wait_for_timeout(1000)
                pool.submit(turn.refresh_from_db).result()
                if turn.status in ("complete", "failed", "cancelled"):
                    break
            print(turn.status, turn.stage, len(turn.sources), flush=True)
            attempts.append(
                dict(
                    status=turn.status,
                    calls=len(turn.usage),
                    searches=len(turn.searches),
                    records=len(turn.sources),
                    responseModels=models[start:],
                )
            )
            (folder / "attempts.json").write_text(json.dumps(attempts, indent=2))
            assert turn.status == "complete"
            assert len(models) - start == len(turn.usage) and set(models[start:]) == {MODEL}
            button.wait_for(timeout=20000)
            previous = str(turn.pk)
        with page.expect_response(
            lambda response: response.url.endswith(f"/api/runs/{previous}/report")
        ) as saved:
            button.click()
        package = saved.value.json()
        page.locator(".synthesis-preview").wait_for(timeout=15000)
        path = folder / (case_id + ".json")
        path.write_text(json.dumps(package["replay"], ensure_ascii=False, indent=2))
        assert verified_replay(path)["markdown"] == package["markdown"]
        path.with_suffix(".md").write_bytes(package["markdown"].encode())
        assert len(package["replay"]["snapshot"]["rounds"]) == 2
        if MANIFEST.name == "finding_questions.json":
            assert "### Conclusions from checked findings" in package["markdown"]
        assert models and set(models) == {MODEL}
        print(case_id, package["replay"]["sha256"], len(models), flush=True)
    except Exception:
        (folder / "failure.txt").write_text(page.locator("body").inner_text()[-2500:])
        (folder / "requests.json").write_text(json.dumps(posts, indent=2))
        raise
    finally:
        pool.submit(connections.close_all).result()
        pool.shutdown()
