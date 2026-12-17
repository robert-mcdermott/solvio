"""Opt-in browser regression. Build the frontend, then run
uv run --group website pytest benchmarks/chat_journey.py
"""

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
