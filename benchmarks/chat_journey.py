"""Opt-in browser regression. Build the frontend, then run
uv run --group website pytest benchmarks/chat_journey.py
"""

import json
import random
import socket
import threading
import time

import pytest
import uvicorn
from django.contrib.auth.models import User
from playwright.sync_api import sync_playwright

from solvio.asgi import application


@pytest.fixture
def chat(client, settings, tmp_path):
    settings.INLINE_WORKER = True
    settings.LOCAL = tmp_path
    settings.CLOUD_ONLY = True
    settings.PROVIDER = "ollama"
    settings.MODEL = "ergo:cloud"
    settings.EXTRA_MODELS = {}
    settings.EXPRESSION_EXAMPLE = ""
    settings.NEXTFLOW_PILOT_USER_ID = ""
    settings.PROJECT_PIPELINE_USER_ID = ""
    settings.MEASUREMENT_USER_ID = ""
    client.force_login(User.objects.create_user("journey"))
    session = client.session.session_key
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(application, log_level="warning", proxy_headers=False)
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                ctx = browser.new_context(viewport={"width": 1440, "height": 1200})
                ctx.add_cookies(
                    [{"name": settings.SESSION_COOKIE_NAME, "value": session, "url": url}]
                )
                page = ctx.new_page()
                page.set_default_timeout(8000)
                posts = []

                def local_only(route):
                    request = route.request
                    if not request.url.startswith(url + "/"):
                        return route.abort()
                    if request.url == url + "/api/chat":
                        data = request.post_data_json
                        posts.append(data)
                        if data.get("pipeline") or not (
                            (data.get("attachment") or {}).get("chart")
                            or data.get("expressionResult")
                        ):
                            return route.abort()
                    route.continue_()

                page.route("**/*", local_only)
                page.goto(url)
                yield page, posts
                browser.close()
        finally:
            server.should_exit = True
            thread.join(5)


@pytest.mark.django_db(transaction=True)
def test_analysis_in_chat(chat):
    page, posts = chat

    def button(text):
        return page.get_by_role("button", name=text, exact=True)

    def body():
        return page.locator("body").inner_text()

    def submit(text):
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill(text)
        box.press("Enter")

    submit("/nfcore ampliseq")
    button("Shortlist ampliseq").click()
    assert "Reference only" in body() and "Shortlisted" in body()
    button("Close").click()
    submit("/nfcore differentialabundance")
    button("Add precomputed plot to chat").wait_for()
    assert not button("Approve plan").count()
    assert "fatigue" not in body()
    button("Close").click()
    submit("/pipeline")
    page.get_by_text("Nextflow launches are disabled", exact=False).wait_for()
    assert not button("Approve plan").count() and "fatigue" not in body()
    assert not posts
    method = page.get_by_role("combobox", name="Analysis method")
    assert method.locator("option").count() >= 6
    method.select_option("proteomics")
    assert "protein intensities" in body()
    method.select_option("differential_expression")
    rng = random.Random(207)
    csv = "Gene,A1,A2,A3,B1,B2,B3\n" + "\n".join(
        f"TEST{i:03d},"
        + ",".join(
            f"{rng.gauss(6, 0.15 + 0.01 * i) + (3 if i < 4 and j >= 3 else 0):.3f}"
            for j in range(6)
        )
        for i in range(40)
    )
    page.get_by_label("Analysis table").set_input_files(
        dict(name="audit.csv", mimeType="text/csv", buffer=csv.encode())
    )
    page.get_by_placeholder("Reference", exact=True).fill("A")
    page.get_by_placeholder("Comparison", exact=True).fill("B")
    for i in range(6):
        page.locator(".de-columns select").nth(i).select_option(
            "reference" if i < 3 else "comparison"
        )
    page.get_by_text("I checked independent", exact=False).click()
    button("Analyze expression").click()
    button("Save chart and settings").wait_for()
    assert "40 tested · 0 lower · 4 higher · 0 excluded" in body()
    button("Save chart and settings").click()
    page.locator(".chat-figure").first.wait_for()
    page.get_by_text("Saved in chat", exact=False).first.wait_for()
    assert "40 tests · BH ≤ 0.05" in body()
    submit("Can you tighten the FDR to 1% and redraw the plot?")
    button("Use table from this tab").click()
    button("Verify and preview change").click()
    button("Save revision to chat").click()
    page.locator(".inline-restore").wait_for(state="detached")
    page.locator(".chat-figure").nth(1).wait_for()
    page.get_by_text("Saved in chat · No model call", exact=True).nth(1).wait_for()
    page.reload()
    page.locator(".chat-figure").nth(1).wait_for()
    page.get_by_text("Saved in chat · No model call", exact=True).nth(1).wait_for()
    assert "40 tests · BH ≤ 0.05" in body() and "40 tests · BH ≤ 0.01" in body()
    assert len(posts) == 2
    assert posts[0]["attachment"]["run"]["input"] == posts[1]["attachment"]["run"]["input"]
    assert posts[1]["replayOf"]
    submit("Set FDR to 0.02")
    button("Verify and preview change").wait_for()
    assert not button("Use table from this tab").count()
    page.locator(".revision-dialog input[type=file]").set_input_files(
        dict(name="audit.csv", mimeType="text/csv", buffer=csv.encode())
    )
    button("Verify and preview change").click()
    button("Save revision to chat").wait_for()
    assert len(posts) == 2


@pytest.mark.django_db(transaction=True)
def test_view_only_recovery_and_stale_runner(chat):
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    # Show the personal test once. The live status recheck must reject a stale offer.
    page.route(
        "**/api/pipeline-options",
        lambda route: route.fulfill(json={"scope": "personal", "status": "idle"}),
        times=1,
    )
    box.fill("/pipeline")
    box.press("Enter")
    button("Review developer test").click()
    page.get_by_text("Runner availability changed", exact=False).wait_for()
    assert not posts
    button("Refresh availability").click()
    page.get_by_text("Nextflow launches are disabled", exact=False).wait_for()
    assert not button("Review developer test").count()
    page.locator(".nf-catalog").get_by_role("button", name="Close", exact=True).click()
    box.fill("Run nf-core/differentialabundance on my data")
    box.press("Enter")
    button("Add precomputed plot to chat").click()
    page.get_by_text("Saved in chat · No model call", exact=True).wait_for()
    box.fill("Set FDR to 1%")
    button("Start expression analysis").click()
    button("Choose a table").wait_for()
    assert len(posts) == 1 and posts[0]["expressionResult"]


@pytest.mark.django_db(transaction=True)
def test_chat_planner_routes_and_runs_reviewed_steps(chat, monkeypatch):
    page, posts = chat
    requests = []
    answers = iter(['{"tools":["unknown"]}', '{"tools":["input"]}', '{"tools":["plan_workflow"]}'])

    async def propose(prompt, payload, planner, *args):
        requests.append(payload)
        if planner.id == "plan_chat":
            assert set(payload) == {"question", "menu"}
            return next(answers)
        assert planner.id == "plan_workflow"
        assert set(payload) == {"question", "columns"}
        assert "private.csv" not in str(payload) and "9123" not in str(payload)
        if len(requests) == 4:
            # An out-of-bounds step must not become an executable workflow.
            return '{"steps":[{"operation":"summary","x":"c999","y":null,"missing":"blank"}]}'
        x, y = [c["id"] for c in payload["columns"]]
        return json.dumps(
            {
                "steps": [
                    dict(operation="summary", x=x, y=None, missing="blank"),
                    dict(operation="scatter", x=x, y=y, missing="blank"),
                ]
            }
        )

    monkeypatch.setattr("solvio.analysis_plans.request_plan", propose)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("/plan Please analyze my data")
    box.press("Enter")
    goal = page.get_by_label("What do you want to find out?")
    assert goal.input_value() == "Please analyze my data"
    assert not requests
    button("Suggest a plan").click()
    button("Retry planning").click()
    button("Edit goal").click()
    goal.fill("Describe baseline and plot it against follow-up in my table")
    button("Suggest a plan").click()
    button("Choose CSV or TSV").wait_for()
    assert len(requests) == 3 and not posts
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="private.csv",
            mimeType="text/csv",
            buffer=b"baseline,followup\n9123,7\n4124,3\n5034,5\n2132,2\n",
        )
    )
    button("Send for planning").wait_for()
    assert len(requests) == 3 and not page.get_by_role("dialog").count()
    button("Send for planning").click()
    page.get_by_text("No usable model plan", exact=False).wait_for()
    assert button("Build steps manually").is_enabled() and not button("Run 2 steps").count()
    button("Send for planning").click()
    run = button("Run 2 steps")
    run.wait_for()
    assert run.is_disabled() and len(requests) == 5 and not posts
    page.get_by_text("I reviewed all steps", exact=False).click()
    run.click()
    button("Save chart and settings").click()
    page.locator(".chat-figure").first.wait_for()
    assert len(posts) == 1 and posts[0]["attachment"]["run"]["settings"]["kind"] == "workflow"
    page.reload()
    page.locator(".chat-figure").first.wait_for()


@pytest.mark.django_db(transaction=True)
def test_chat_planner_fast_chat_to_investigation(chat, monkeypatch):
    page, posts = chat
    calls = []

    async def propose(prompt, payload, *args):
        calls.append("router")
        return '{"tools":["investigate"]}'

    async def searches(system, messages, **kwargs):
        if kwargs.get("stage") == "followup":
            calls.append("adapt")
            yield '{"action":"search","option":2,"basis":null,"gap":"registration"}'
            return
        calls.append("investigation")
        yield json.dumps(
            {
                "steps": [
                    dict(
                        focus="Published mobility findings",
                        tool="search_pubmed",
                        terms=["stroke", "mobility"],
                    ),
                    dict(
                        focus="Registered outcomes",
                        tool="search_trials",
                        terms=["stroke", "walking"],
                    ),
                ]
            }
        )

    monkeypatch.setattr("solvio.analysis_plans.request_plan", propose)

    async def empty_records(kind, terms):
        calls.append(kind)
        return [{"kind": kind, "count": 0, "query": " AND ".join(terms)}], []

    monkeypatch.setattr("solvio.orchestrator.generate", searches)
    monkeypatch.setattr("solvio.evidence.retrieve", empty_records)

    def review_first(route):
        data = route.request.post_data_json
        assert data["mode"] == "investigation" and data["orchestrated"] and data["reviewSearch"]
        assert data["tools"] == [] and "attachment" not in data
        posts.append(data)
        route.continue_()

    page.route("**/api/chat", review_first)
    page.locator("button.mode").click()
    page.locator(".mode-menu button").filter(has_text="Fast chat").click()
    page.get_by_role("textbox", name="Ask Solvio").fill("Investigate mobility after stroke")
    page.get_by_role("button", name="Plan a task").click()
    page.get_by_role("button", name="Suggest a plan").click()
    prepare = page.get_by_role("button", name="Prepare searches for review")
    prepare.wait_for()
    assert calls == ["router"] and not posts
    prepare.click()
    page.get_by_role("button", name="Approve investigation").wait_for()
    assert calls == ["router", "investigation"] and len(posts) == 1
    assert "Registered outcomes" in page.locator("body").inner_text()
    page.get_by_role("button", name="Approve investigation").click()
    page.get_by_text("No usable records", exact=False).first.wait_for(timeout=15000)
    assert calls == ["router", "investigation", "PubMed", "adapt", "ClinicalTrials.gov"]


@pytest.mark.django_db(transaction=True)
def test_plan_recruiting_trials_from_literature_mode(chat, monkeypatch):
    page, posts = chat

    async def choose(*args):
        return '{"tools":["search_trials"]}'

    monkeypatch.setattr("solvio.analysis_plans.request_plan", choose)
    monkeypatch.setattr(
        "solvio.evidence.generate", lambda *a, **kw: pytest.fail("Unexpected model call")
    )

    def review_first(route):
        data = route.request.post_data_json
        assert data["mode"] == "trials" and data["reviewSearch"]
        assert not data["tools"] and "attachment" not in data
        posts.append(data)
        route.continue_()

    page.route("**/api/chat", review_first)
    page.locator("button.mode").click()
    page.locator(".mode-menu button").filter(has_text="Literature").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "/plan What clinical trials are currently active and recruiting at the Fred Hutchinson Cancer Center?"
    )
    box.press("Enter")
    page.get_by_role("button", name="Suggest a plan").click()
    page.get_by_text("Prepare terms for ClinicalTrials.gov", exact=False).wait_for()
    assert not posts
    page.get_by_role("button", name="Prepare searches for review").click()
    page.get_by_role("button", name="Approve and search").wait_for()
    assert len(posts) == 1 and "Fred Hutchinson Cancer Center" in page.locator("body").inner_text()
