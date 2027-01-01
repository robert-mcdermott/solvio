"""Opt-in browser regression. Build the frontend, then run
uv run --group website pytest benchmarks/chat_journey.py
"""

import csv
import json
import os
import random
import re
import socket
import threading
import time

import pytest
import uvicorn
from django.contrib.auth.models import User
from playwright.sync_api import sync_playwright

from solvio.asgi import application


@pytest.fixture(scope="session")
def django_db_modify_db_settings(tmp_path_factory, django_db_modify_db_settings_parallel_suffix):
    # Threaded browser requests need SQLite's normal file lock timeouts.
    # Shared in-memory SQLite fails immediately when two requests overlap.
    from django.db import connections

    database = connections["default"].settings_dict
    if database["ENGINE"].endswith(".sqlite3"):
        database["TEST"]["NAME"] = str(tmp_path_factory.mktemp("chat") / "journey.sqlite3")


@pytest.fixture
def chat(client, settings, tmp_path, request):
    # Each journey uses the same loopback IP with a fresh database. Keep its
    # request counters isolated while exercising the normal rate limits.
    settings.CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": str(tmp_path),
        }
    }
    settings.INLINE_WORKER = True
    settings.LOCAL = tmp_path
    settings.LIBRARY_ROOT = tmp_path / "test-files"
    settings.LIBRARY_BUCKET = ""
    if os.getenv("SOLVIO_TEST_VERSITYGW"):
        from benchmarks.live_storage import start_gateway

        start_gateway(request, settings, tmp_path, request.getfixturevalue("monkeypatch"))
    settings.CLOUD_ONLY = True
    if getattr(request, "param", None) != "live" and not (
        request.node.originalname in ("test_cohort_planning", "test_lab_compute")
        and os.getenv("SOLVIO_TEST_LIVE_COMPUTATION") == "1"
    ):
        settings.PROVIDER = "ollama"
        settings.MODEL = "ergo:cloud"
    settings.EXTRA_MODELS = {}
    settings.EXPRESSION_EXAMPLE = ""
    settings.NEXTFLOW_PILOT_USER_ID = ""
    settings.PROJECT_PIPELINE_USER_ID = ""
    settings.MEASUREMENT_USER_ID = ""
    user = User.objects.create_user("journey")
    client.force_login(user)
    if getattr(request, "param", None) == "shared-files":
        from solvio.labs import policy_for
        from solvio.models import Lab, Project

        lab = Lab.objects.create(owner=user, name="Methods", policy=policy_for({"default": []}))
        Project.objects.create(lab=lab, owner=user, title="Project2")
        if request.node.originalname in (
            "test_library_outcome_investigation",
            "test_storage_pipeline",
        ):
            settings.LIBRARY_COMPUTE_LABS = settings.COMPUTE_LABS = {str(lab.pk)}
        elif request.node.originalname in (
            "test_lab_compute",
            "test_streaming_cohorts",
            "test_clinical_stream",
            "test_single_project_models",
            "test_cohort_planning",
            "test_pool_survival",
        ):
            settings.COMPUTE_LABS = {str(lab.pk)}
    session = client.session.session_key
    with socket.socket() as sock:
        port = 0
        if request.node.originalname in (
            "test_cohort_planning",
            "test_single_project_models",
            "test_pool_survival",
            "test_clinical_stream",
        ) and os.getenv("SOLVIO_TEST_AGENTS"):
            from pathlib import Path

            from solvio.models import ComputeAgent

            fixture = json.loads(Path(os.environ["SOLVIO_TEST_AGENTS"]).read_text())
            for agent in fixture["agents"]:
                ComputeAgent.objects.create(lab=lab, **agent)
            port = fixture["port"]
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))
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

                replication_case = request.node.originalname in (
                    "test_explanation_registration",
                    "test_adjusted_cohort_chat",
                    "test_domain_investigation",
                    "test_cohort_planning",
                )

                def local_only(route):
                    request = route.request
                    if not request.url.startswith(url + "/"):
                        return route.abort()
                    if request.url == url + "/api/chat":
                        data = request.post_data_json
                        posts.append(data)
                        if (data.get("pipeline") or {}).get("action") == "measure":
                            # Project input review only. Never permit a launch here.
                            return route.continue_()
                        if data.get("pipeline") or not (
                            (data.get("attachment") or {}).get("chart")
                            or (
                                replication_case
                                and (
                                    (data.get("findingRef") or {}).get("replication")
                                    or (data.get("findingRef") or {}).get("quantitative")
                                    and data["findingRef"]["index"] == 2
                                )
                            )
                            or data.get("expressionResult")
                            or (
                                (data.get("siteReview") or data.get("methodsReview"))
                                and data.get("analysisRef")
                            )
                        ):
                            return route.abort()
                    route.continue_()

                page.route("**/*", local_only)
                page.goto(
                    url
                    + (
                        "?lab=" + str(lab.pk)
                        if getattr(request, "param", None) == "shared-files"
                        else ""
                    )
                )
                # The composer mounts before the session and its tool policy arrive.
                page.get_by_role("button", name="Search options", exact=True).wait_for()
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
    submit("/pipelines ampliseq")
    button("Shortlist ampliseq").wait_for()
    button("Close").click()
    submit("/pipelines")
    page.get_by_text("Nextflow launches are disabled", exact=False).wait_for()
    assert not button("Approve plan").count() and "fatigue" not in body()
    assert not posts
    assert "Slurm" in body() and "Differential expression · Runs" not in body()
    page.get_by_text("Choose a browser analysis instead").click()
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
    button("Choose CSV, TSV or Excel").wait_for()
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
def test_chat_planner_to_investigation(chat, monkeypatch):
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

    async def empty_records(kind, terms, *, screen=False, screen_pool=False, prior=()):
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
    page.get_by_role("button", name="Search options", exact=True).wait_for()
    page.get_by_role("textbox", name="Ask Solvio").fill(
        "Review conflicting published studies on mobility after stroke"
    )
    page.get_by_role("button", name="Tools", exact=True).click()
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
    page.locator("button.send[title='Stop generating']").wait_for(state="hidden", timeout=15000)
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
    page.locator("button.mode").last.click()
    page.locator(".mode-menu button").filter(has_text="Literature").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "/plan What clinical trials are currently active and recruiting at Stanford University?"
    )
    box.press("Enter")
    page.get_by_role("button", name="Suggest a plan").click()
    page.get_by_text("Prepare terms for ClinicalTrials.gov", exact=False).wait_for()
    assert not posts
    page.get_by_role("button", name="Prepare searches for review").click()
    page.get_by_role("button", name="Approve and search").wait_for()
    assert len(posts) == 1 and "Stanford University" in page.locator("body").inner_text()


@pytest.mark.django_db(transaction=True)
def test_from_csv_to_reviewed_pubmed_report(chat, monkeypatch):
    page, posts = chat
    planned, lookups, synthesis = [], [], []
    goal = "Plot the correlation between exercise and sleep in my CSV, then compare with published studies."

    async def columns(prompt, payload, planner, *args):
        assert planner.id == "plan_browser"
        planned.append(payload)
        return '{"operation":"scatter","x":"c1","y":"c2","missing":"blank"}'

    async def records(kind, terms, *, screen=False, screen_pool=False, prior=()):
        assert kind == "PubMed"
        lookups.append(terms)
        return [{"kind": kind, "count": 1, "query": " AND ".join(terms)}], [
            {
                "kind": kind,
                "key": "PMID 1234",
                "detail": "Example journal · 2024",
                "title": "Example study",
                "excerpt": "METHODS: Exercise and sleep were measured in a small cohort. RESULTS: The association was uncertain.",
                "url": "https://pubmed.ncbi.nlm.nih.gov/1234/",
            }
        ]

    async def follow(system, messages, **kwargs):
        assert "savedObservation" not in str(messages)
        if len(lookups) == 1:
            yield '{"action":"search","basis":1,"gap":"population","concept":"small cohort"}'
        else:
            yield '{"action":"finish"}'

    async def answer(system, messages, **kwargs):
        synthesis.append(json.loads(messages[0]["content"]))
        yield "Exercise and sleep were measured in a small cohort {{source 1}}."

    async def checks(*args):
        return [], ""

    monkeypatch.setattr("solvio.analysis_plans.request_plan", columns)
    monkeypatch.setattr("solvio.evidence.retrieve", records)
    monkeypatch.setattr("solvio.agent.generate", answer)
    monkeypatch.setattr("solvio.orchestrator.generate", follow)
    monkeypatch.setattr("solvio.agent.assess", checks)

    def guard(route):
        data = route.request.post_data_json
        if not data.get("evidencePlan"):
            assert data["findingRef"]["statistic"] and not data.get("attachment")
        posts.append(data)
        route.continue_()

    page.route("**/api/chat", guard)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(goal)
    button("Preview plan").wait_for()
    assert not planned and not posts
    box.press("Enter")
    button("Choose CSV, TSV or Excel").wait_for()
    assert page.get_by_label("Compare a saved finding").is_checked()
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="example.csv",
            mimeType="text/csv",
            buffer=b"exercise,sleep\n9123,7\n4124,3\n5034,5\n2132,2\n",
        )
    )
    button("Review with model").click()
    button("Send for planning").wait_for()
    assert not planned and not posts
    button("Send for planning").click()
    button("Run analysis").click()
    button("Save chart and settings").click()
    select = page.get_by_label("Statistic for comparison")
    select.wait_for()
    assert len(planned) == 1 and "9123" not in str(planned) and "published" not in str(planned)
    assert posts[0]["question"] == goal and len(posts) == 1
    page.reload()
    select.select_option(label="Spearman ρ")
    page.get_by_label("Fixed topic").fill("exercise")
    page.get_by_label("Initial search term").fill("sleep")
    button("Review investigation").click()
    approve = button("Approve investigation")
    approve.wait_for()
    assert len(posts) == 2 and not lookups and not synthesis
    approve.click()
    combined = button("Report with goal and analysis summary")
    combined.wait_for(timeout=15000)
    assert lookups == [["exercise", "sleep"], ["exercise", "sleep", "small cohort"]]
    assert len(synthesis) == 1 and "9123" not in str(synthesis)
    page.get_by_text("Study comparison", exact=True).click()
    page.get_by_label("Filter study comparison").select_option("results")
    page.locator(".study-map-paper").get_by_text(
        "The association was uncertain.", exact=False
    ).wait_for()
    assert synthesis[0]["studyMap"]["papers"][0]["sections"] == ["methods", "results"]
    assert synthesis[0]["savedObservation"]["label"] == "Spearman ρ"
    assert "Pearson" not in str(synthesis[0]["savedObservation"])
    with page.expect_response("**/api/runs/*/report?analysis=*") as response:
        combined.click()
    page.get_by_text("Research goal", exact=True).wait_for()
    report = response.value.json()
    assert "Spearman" in report["markdown"] and "9123" not in str(report)
    assert "## Study comparison" in report["markdown"]
    assert "The association was uncertain." in report["markdown"]
    (analysis,) = report["replay"]["snapshot"]["analyses"]
    assert analysis["goal"] == goal and "figure" not in analysis


@pytest.mark.django_db(transaction=True)
def test_auto_preview_is_local_and_dismissible(chat):
    page, posts = chat
    requests = []
    page.on("request", lambda req: requests.append(req.url) if req.method == "POST" else None)
    page.get_by_role("button", name="Search options", exact=True).wait_for()
    box = page.get_by_role("textbox", name="Ask Solvio")
    goal = "Find published studies on sleep duration and exercise."
    box.fill(goal)
    hint = page.get_by_role("group", name="Suggested research tools")
    hint.wait_for()
    hint.get_by_role("button", name="Preview plan").click()
    page.get_by_text("Prepare terms for PubMed", exact=False).wait_for()
    page.get_by_role("button", name="Back to chat", exact=True).click()
    assert box.input_value() == goal
    hint.get_by_role("button", name="Skip search").click()
    hint.wait_for(state="hidden")
    assert box.input_value() == goal
    box.fill("Plot a survival curve in my CSV, then compare with the literature.")
    hint.wait_for()
    box.press("Enter")
    evidence = page.get_by_label("Compare a saved finding")
    assert evidence.is_checked()
    evidence.uncheck()
    page.get_by_role("button", name="Try synthetic data", exact=True).wait_for()
    assert not posts and not [u for u in requests if "/api/analysis/" in u]


IMAGING = "what papers have been published on the use of AI with medical imaging in the past year?"
INSTITUTION = "what research articles have been published by researchers from Stanford University in the past year?"


FOOD_ACCESS = "Which papers published in the past year examined food insecurity and medication adherence in adults with diabetes?"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    ("question", "review"),
    [
        (IMAGING, False),
        (INSTITUTION, False),
        (INSTITUTION, True),
        (
            "What papers in the past year examined transportation barriers to colorectal cancer screening?",
            False,
        ),
        (FOOD_ACCESS, False),
        ("Which recent papers investigated shift work and sleep duration in the past year?", False),
    ],
    ids=["imaging", "affiliation", "two_sources", "transportation", "food_access", "shift_work"],
)
@pytest.mark.skipif(
    os.environ.get("SOLVIO_TEST_LIVE_PUBLICATIONS") != "1", reason="live PubMed and cloud model"
)
def test_live_publications_from_composer(chat, question, review):
    from solvio.catalog import routes

    page, posts = chat
    target = routes()["default"]
    assert target.cloud and target.model == "ergo:cloud"

    def allow(route):
        data = route.request.post_data_json
        assert data["question"] == question and not data.get("attachment")
        assert data["mode"] == ("research" if review else "papers")
        assert set(data["tools"]) == ({"PubMed", "PubMed Central"} if review else set())
        posts.append(data)
        route.continue_()

    page.route("**/api/chat", allow)
    box = page.get_by_role("textbox", name="Ask Solvio")
    if review:
        page.locator("button.mode").last.click()
        page.locator('button[title="Choose research sources"]').click()
        buttons = page.locator(".source-choices button")
        buttons.filter(has_text="PubMed Central").click()
        buttons.filter(has_text="PubMed inventory").click()
        page.get_by_role("button", name="Apply sources").click()
        page.locator("button.mode").last.click()
        page.get_by_role("button", name="Review searches before public lookup").click()
    box.fill(question)
    box.press("Enter")
    if review:
        approval = page.get_by_role("button", name="Approve and search")
        approval.wait_for(timeout=45000)
        assert "[Affiliation]" in page.locator(".search-review").inner_text()
        approval.click()
    page.get_by_text("Publication dates", exact=False).first.wait_for(timeout=45000)
    from types import SimpleNamespace

    page.locator("button.send[title='Stop generating']").wait_for(state="hidden", timeout=120000)
    for _ in range(20):
        page.wait_for_timeout(400)
        response = page.request.get(
            page.url.split("#")[0] + "api/conversations/" + page.url.split("#")[1]
        )
        turn = SimpleNamespace(**response.json()["turns"][-1])
        if turn.status in ("complete", "failed"):
            break
    print(
        turn.status,
        turn.notice,
        [(s["kind"], s["query"], s["count"], s["kept"]) for s in turn.searches],
        turn.answer[:500],
    )
    assert len(posts) == 1 and turn.status == "complete" and turn.sources
    pubmed = next(s for s in turn.searches if s["kind"] == "PubMed" and s["kept"])
    assert "[dp]" in pubmed["query"] and pubmed["kept"] > 0
    if question != INSTITUTION:
        ranked = {r["pmid"] for t in turn.searches for r in t.get("topicScreen", [])}
        print("Distinct candidates", len(ranked), "retained", [r["key"] for r in turn.sources])
        assert ranked and len(turn.sources) <= 6
        assert all(r["key"].removeprefix("PMID ") in ranked for r in turn.sources)
        page.get_by_text(f"Explore {len(ranked)} ranked", exact=False).first.wait_for()
    if question == FOOD_ACCESS:
        for attempt in turn.searches:
            query = attempt["query"].casefold()
            assert "food" in query and "adherence" in query and "diabet" in query
    if question == INSTITUTION:
        assert '"Stanford University"[Affiliation]' in pubmed["query"]
    page.locator(".markdown .cite").first.wait_for()
    link = (
        page.locator(".pubmed-results a").last
        if pubmed.get("expandedWithout")
        else page.locator(".pubmed-results a").first
    )
    from urllib.parse import parse_qs, urlsplit

    assert parse_qs(urlsplit(link.get_attribute("href")).query)["term"] == [pubmed["query"]]


@pytest.mark.django_db(transaction=True)
def test_no_search_then_public_lookup_in_one_thread(chat, monkeypatch):
    page, posts = chat
    plans = []

    async def reply(*args, **kwargs):
        yield "Discussion only."

    async def plan(prompt, messages, **kwargs):
        plans.append(json.loads(messages[0]["content"]))
        yield '{"terms":["artificial intelligence","medical imaging"],"trials":false}'

    def allow(route):
        data = route.request.post_data_json
        if not posts:
            assert data["mode"] == "chat" and data["noSearch"]
        else:
            assert data["mode"] == "papers" and data["reviewSearch"]
        posts.append(data)
        route.continue_()

    monkeypatch.setattr("solvio.agent.generate", reply)
    monkeypatch.setattr("solvio.evidence.generate", plan)
    monkeypatch.setattr(
        "solvio.evidence.retrieve", lambda *a, **kw: pytest.fail("Unapproved lookup")
    )
    page.route("**/api/chat", allow)
    box = page.get_by_role("textbox", name="Ask Solvio")
    page.locator("button.mode").last.click()
    page.locator(".mode-menu button").filter(has_text="No search").click()
    box.fill("What papers relate to private notes?")
    box.press("Enter")
    page.get_by_text("Discussion only.", exact=True).wait_for()
    assert not plans and len(posts) == 1
    page.reload()
    page.get_by_text("Discussion only.", exact=True).wait_for()
    assert "No search" in page.locator("button.mode").last.inner_text()
    page.locator("button.mode").last.click()
    page.locator(".mode-menu button").filter(has_text="Choose tools and research sources").click()
    page.locator("button.mode").last.click()
    page.get_by_role("button", name="Review searches before public lookup").click()
    box.fill(IMAGING)
    box.press("Enter")
    page.get_by_role("button", name="Approve and search").wait_for()
    assert len(posts) == 2 and plans == [{"previous": [], "latest": IMAGING}]
    assert "[dp]" in page.locator(".search-review").inner_text()


@pytest.mark.django_db(transaction=True)
def test_plain_language_analysis_plans_once_and_does_not_search(chat, monkeypatch):
    page, posts = chat
    questions = []

    async def propose(prompt, payload, planner, *args):
        assert planner.id == "plan_chat" and set(payload) == {"question", "menu"}
        questions.append(payload["question"])
        return '{"tools":["plan_workflow"]}'

    monkeypatch.setattr("solvio.analysis_plans.request_plan", propose)
    box = page.get_by_role("textbox", name="Ask Solvio")
    goal = "Can you analyze my cohort data and help me choose an appropriate comparison?"
    box.fill(goal)
    page.get_by_text("Plan an analysis", exact=True).wait_for()
    assert not questions and not posts
    box.press("Enter")
    page.get_by_role("button", name="Choose CSV, TSV or Excel").wait_for()
    assert questions == [goal] and not posts
    page.get_by_role("button", name="Back to chat", exact=True).click()
    assert box.input_value() == goal
    page.set_viewport_size({"width": 390, "height": 820})
    page.get_by_role("button", name="Tools", exact=True).click()
    page.get_by_role("button", name="Data", exact=True).click()
    page.get_by_role("heading", name="Start an analysis").wait_for()
    assert questions == [goal] and not posts


def download(page, label):
    with page.expect_download() as exported:
        page.get_by_role("button", name=label, exact=True).click()
    return exported.value.path().read_text(encoding="utf-8-sig")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    ("task", "goal"),
    [
        ("survival", "Plot survival by cohort, with numbers at risk and confidence intervals."),
        ("forest", "Show the reported risk ratios and confidence intervals in a forest plot."),
        ("gwas", "Make Manhattan and Q-Q plots from my GWAS summary statistics."),
        ("protein", "Check sample quality and compare protein intensities across the two groups."),
    ],
)
def test_research_artifacts_from_conversation(chat, task, goal):
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(goal)

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def upload(data):
        page.get_by_label("Choose a skill table").set_input_files(
            dict(name="public.csv", mimeType="text/csv", buffer=data.encode())
        )

    def rows(name):
        return list(csv.DictReader(download(page, name).splitlines()))

    if task == "survival":
        click("Try synthetic data")
        page.get_by_role("checkbox", name="I checked the time origin").check()
        click("Estimate survival")
        page.get_by_role("checkbox", name="Show 95% intervals").check()
        assert "Number at risk" in download(page, "Export SVG")
        assert [c["median"] for c in json.loads(download(page, "Run JSON"))["curves"]] == [14, 22]
    elif task == "forest":
        click("Try synthetic data")
        page.get_by_role("checkbox", name="I checked the included sources").check()
        click("Create forest plot")
        page.get_by_role("checkbox", name="Include row 4").uncheck()
        assert download(page, "Export SVG").count("<circle") == 5
        assert "Missing estimate or interval" in download(page, "Row review CSV")
    elif task == "gwas":
        upload("id,chr,pos,p\nv1,1,100,0.7\nv2,5,121,0.0004\nv3,5,378,NA\nv4,9,845,0.04\n")
        page.get_by_label("Genome build").select_option("GRCh38")
        page.get_by_role("checkbox", name="This table contains").check()
        click("Plot associations")
        for plot in ("Manhattan plot", "Q–Q plot"):
            page.locator(f'svg[aria-label="{plot}"]').wait_for()
        for label in ("Export Manhattan SVG", "Export Q–Q SVG"):
            svg = download(page, label)
            assert "3 of 3 observed tests" in svg and "GRCh38" in svg
            assert "var(" not in svg and "currentColor" not in svg and "data-inspector" not in svg
        page.get_by_label("Regional window").select_option("10000")
        assert "Window · 1 of 3" in download(page, "Export Manhattan SVG")
        data = {r["ID"]: r for r in rows("Export all tests and exclusions")}
        assert len(data) == 4 and data["v3"]["Excluded"] == "Missing p"
        assert data["v2"]["Rank"] == "1" and float(data["v2"]["Bonferroni cutoff"]) == 0.0125
    else:
        upload("protein,R1,R2,R3,T1,T2,T3\nP1,5,6,7,7,8,9\nP2,3,4,5,4,5,6\nP3,2,NA,NA,4,6,8\n")
        page.locator(".protein-map").wait_for()
        for i, field in enumerate(page.locator(".protein-map select").all()):
            field.select_option("A" if i < 3 else "B")
        page.get_by_role("checkbox", name="Normalized log").check()
        click("Check samples and compare")
        page.locator('svg[aria-label="Protein abundance MA plot"]').wait_for()
        svg = download(page, "Export MA SVG")
        assert "2 of 2 tests shown · 1 excluded" in svg and "Benjamini" in svg
        assert "P1" not in svg and "data-inspector" not in svg and "var(" not in svg
        qc = {r["Sample"]: r for r in rows("Export sample QC")}
        assert len(qc) == 6 and qc["R2"]["Missing"] == "1"
        results = {r["Protein"]: r for r in rows("Export all results and exclusions")}
        assert float(results["P1"]["Mean log2 B minus A"]) == 2 and results["P3"]["Exclusion"]
    assert not posts
    if task in {"gwas", "protein"}:
        click("Save chart only" if task == "protein" else "Save chart to chat")
        page.get_by_label("Analysis snapshot").last.wait_for()
        page.get_by_placeholder("Ask a research question", exact=False).wait_for()
        if task == "protein":
            assert "recheck" not in posts[0]["attachment"]["figure"]
        box.fill("Make a report from my latest result.")
        page.get_by_title("Preview report from saved results").wait_for()
        box.press("Enter")
        preview = page.get_by_role("region", name="Report preview")
        preview.locator(".sr-paper").wait_for()
        assert not preview.locator("svg[aria-label]").count()
        box.fill("Prepare a report with methods and figures from my analyses.")
        page.get_by_title("Preview report from saved results").wait_for()
        box.press("Enter")
        labels = ["Manhattan plot", "Q–Q plot"] if task == "gwas" else ["Protein abundance MA plot"]
        for label in labels:
            preview.locator(f'svg[aria-label="{label}"]').wait_for()
        html = download(page, "HTML")
        assert "<script" not in html
        for label in labels:
            assert f'aria-label="{label}"' in html
        assert len(posts) == 1
        click("Close preview")
        click("Create report")
        preview.locator(".sr-paper").wait_for()
        assert not preview.locator(".investigation-plot").count()
        assert len(posts) == 1


@pytest.mark.django_db(transaction=True)
def test_workspace_retry_before_first_message(chat):
    page, posts = chat
    page.route("**/api/workspace", lambda route: route.fulfill(status=503), times=1)
    page.reload()
    retry = page.get_by_role("button", name="Retry", exact=True)
    retry.wait_for()
    assert page.get_by_label("Ask Solvio").count() == 0
    retry.click()
    page.get_by_label("Ask Solvio").wait_for()
    assert page.get_by_role("button", name="Search options", exact=True).is_visible()
    assert not posts


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "outage,trials",
    [(False, False), (True, False), (True, True)],
    ids=["empty", "offline", "registry"],
)
def test_revise_topic_search(chat, monkeypatch, outage, trials):
    page, posts = chat
    calls = []
    original = ["transportation barriers", "screening"]
    revised = original if outage else ["travel time", "screening"]

    async def plan(*args, **kwargs):
        calls.append("plan")
        yield json.dumps({"terms": original, "trials": False})

    async def lookup(kind, terms, **kwargs):
        assert kind == ("ClinicalTrials.gov" if trials else "PubMed")
        assert bool(kwargs.get("published")) != trials
        calls.append((terms, kwargs.get("published")))
        if len(calls) == 2:
            failed = (
                dict(count=None, failure="timeout", error="Timed out") if outage else dict(count=0)
            )
            return [dict(kind=kind, query=" AND ".join(terms), **failed)], []
        return [dict(kind=kind, query=" AND ".join(terms), count=1)], [
            dict(
                kind=kind,
                key="NCT00004321" if trials else "PMID 4321",
                title="Example study",
                detail="Example journal",
                excerpt="Travel time was recorded.",
                url="https://clinicaltrials.gov/study/NCT00004321"
                if trials
                else "https://pubmed.ncbi.nlm.nih.gov/4321/",
            )
        ]

    async def reply(*args, **kwargs):
        calls.append("answer")
        yield "Travel time was recorded {{source 1}}."

    def allow(route):
        data = route.request.post_data_json
        assert data["mode"] == ("trials" if trials else "papers") and not data.get("attachment")
        posts.append(data)
        route.continue_()

    page.route("**/api/chat", allow)
    monkeypatch.setattr("solvio.evidence.generate", plan)
    monkeypatch.setattr("solvio.evidence.retrieve", lookup)
    monkeypatch.setattr("solvio.agent.generate", reply)
    box = page.get_by_label("Ask Solvio")
    box.fill(
        "Find clinical trials studying transportation barriers to screening."
        if trials
        else "Which papers examined transportation barriers to screening in the past year?"
    )
    box.press("Enter")
    page.get_by_text(
        "number of matches is unknown" if outage else "returned no matches", exact=False
    ).first.wait_for()
    page.reload()
    page.get_by_role("button", name="Review retry" if outage else "Revise search terms").click()
    preview = page.get_by_role("button", name="Preview search", exact=True)
    assert preview.is_enabled() == outage
    assert page.get_by_label("Concept 1").input_value() == original[0]
    if not outage:
        page.get_by_label("Concept 1").fill("travel OR distance")
        assert preview.is_disabled()
        page.get_by_label("Concept 1").fill(revised[0])
    preview.click()
    approve = page.get_by_role("button", name="Approve and search")
    approve.wait_for()
    assert len(calls) == 2 and calls[0] == "plan" and calls[1][0] == original
    assert posts[-1]["reviewSearch"] and posts[-1]["retrySearch"]["terms"] == revised
    assert posts[0]["question"] == posts[-1]["question"]
    approve.click()
    page.get_by_text("Travel time was recorded", exact=False).first.wait_for()
    assert calls[2:] == [(revised, calls[1][1]), "answer"]
    assert len(posts) == 2
    # An answer can still be too narrow. Keep the source and refine it again.
    page.get_by_text("Search history", exact=False).last.click()
    page.get_by_role("button", name="Revise search terms").last.click()
    page.get_by_label("Concept 2").fill("")
    preview.click()
    approve.wait_for()
    assert len(calls) == 4 and posts[-1]["retrySearch"]["terms"] == revised[:1]
    page.get_by_role("button", name="Cancel search", exact=True).click()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("planner_failure", [False, True], ids=["unfamiliar", "invalid-plan"])
def test_recover_analysis_in_chat(chat, monkeypatch, planner_failure):
    page, posts = chat
    plans = []

    async def invalid(*args):
        plans.append(True)
        return '{"tools":["unknown"]}'

    monkeypatch.setattr("solvio.analysis_plans.request_plan", invalid)
    goal = (
        "Can you analyze my cohort data?"
        if planner_failure
        else "Do pulse and activity track together in our cohort?"
    )
    box = page.get_by_label("Ask Solvio")
    box.fill(goal)
    box.press("Enter")
    if planner_failure:
        page.get_by_role("button", name="Retry planning").wait_for()
    picker = "Table for local review" if planner_failure else "Planned analysis table"
    page.get_by_label(picker).set_input_files(
        dict(
            name="visits.csv",
            mimeType="text/csv",
            buffer=b"id,pulse,activity baseline,activity followup\n1,64,50,41\n2,63,NA,49\n3,78,42,45\n4,71,39,59\n",
        )
    )
    if planner_failure:
        box = page.get_by_label("Ask about this table")
        assert box.input_value() == goal
        box.fill("Plot pulse against activity")
        box.press("Enter")
        page.get_by_role("button", name="Compare with activity baseline").click()
        assert page.get_by_role("button", name="Run analysis", exact=True).is_disabled()
        page.get_by_role("button", name="Treat NA as missing (1 cell)").click()
        page.get_by_text("3 of 4 complete pairs", exact=False).wait_for()
    else:
        page.get_by_text("I couldn’t safely match", exact=False).wait_for()
        page.get_by_role("button", name="Review settings", exact=True).click()
        assert page.get_by_label("First measurement").input_value() == "c2"
        assert page.get_by_label("Second measurement").input_value() == ""
        page.get_by_label("Second measurement").select_option(label="activity baseline")
        page.get_by_text("3 of 4 rows have both values", exact=False).wait_for()
    run = page.get_by_role("button", name="Run analysis", exact=True)
    run.click()
    page.get_by_role("button", name="Save chart and settings").click()
    page.locator(".chat-figure").first.wait_for()
    assert len(plans) == int(planner_failure)
    assert len(posts) == 1
    result = posts[0]["attachment"]
    assert len(result["figure"]["pairs"]) == 3
    assert result["figure"]["y"] == "activity baseline"
    assert result["figure"]["pairs"] == [[64, 50], [78, 42], [71, 39]]
    assert result["chart"]["rows"][1]["value"] == pytest.approx(-0.5)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("outage", [False, True])
def test_review_sparse_topic_recovery(chat, monkeypatch, outage):
    """Replay an over-specific plan through approval, retrieval, synthesis and reload."""
    from urllib.parse import parse_qs, urlsplit

    page, posts = chat
    seen = []
    coverage = []

    async def plan(*args, **kwargs):
        yield json.dumps(
            {
                "terms": [
                    "colorectal cancer screening",
                    "transportation barriers",
                    "screening adherence",
                ],
                "trials": False,
            }
        )

    async def lookup(self):
        seen.append(self.query)
        if outage and len(seen) == 2:
            raise TimeoutError
        ids = [1, 2] if len(seen) == 1 else [1, 3, 4, 5, 6, 7]
        return (2 if len(seen) == 1 else 30), [
            dict(pmid=str(n), title=f"Example study {n}", abstractText="Travel was recorded.")
            for n in ids
        ]

    async def reply(prompt, messages, **kwargs):
        coverage.extend(json.loads(messages[-1]["content"])["queryCoverage"])
        yield "Travel was recorded [1]." if outage else "Travel was recorded [1] and [3]."

    def allow(route):
        posts.append(route.request.post_data_json)
        route.continue_()

    page.route("**/api/chat", allow)
    monkeypatch.setattr("solvio.evidence.generate", plan)
    monkeypatch.setattr("solvio.evidence.PublicSearch.run", lookup)
    monkeypatch.setattr("solvio.agent.generate", reply)
    page.locator("button.mode").last.click()
    page.get_by_role("button", name="Review searches before public lookup").click()
    box = page.get_by_label("Ask Solvio")
    box.fill(
        "What papers in the past year examined transportation barriers to colorectal cancer screening?"
    )
    box.press("Enter")
    approve = page.get_by_role("button", name="Approve and search")
    approve.wait_for()
    review = page.locator(".search-review")
    assert "2 or fewer matches" in review.inner_text()
    queries = review.locator("code").all_text_contents()
    assert not seen and len(queries) == 2
    assert "screening adherence" in queries[0] and "screening adherence" not in queries[1]
    approve.click()
    if outage:
        page.get_by_role("button", name="Retry broader search").click()
        assert len(coverage) == 1 and coverage[0]["retained"] == 2
        assert page.get_by_label("Concept 3").count() == 0
        page.get_by_role("button", name="Preview search", exact=True).click()
        approve.wait_for()
        assert seen == queries and review.locator("code").all_text_contents() == queries[1:]
        page.get_by_role("button", name="Cancel search", exact=True).click()
        return
    page.get_by_text("Added 4 abstracts", exact=False).first.wait_for()
    assert seen == queries and len(posts) == 1
    assert [s["retained"] for s in coverage] == [2, 4]
    assert coverage[1]["additionalRecords"] == [3, 4, 5, 6]
    page.reload()
    links = page.locator(".pubmed-results a")
    links.last.wait_for()
    assert [
        parse_qs(urlsplit(link.get_attribute("href")).query)["term"][0] for link in links.all()
    ] == queries
    page.get_by_text("Search history", exact=False).last.click()
    page.get_by_role("button", name="Revise search terms").click()
    page.get_by_label("Concept 3").fill("")
    page.get_by_role("button", name="Preview search", exact=True).click()
    approve.wait_for()
    assert seen == queries
    page.get_by_role("button", name="Cancel search", exact=True).click()


@pytest.mark.django_db(transaction=True)
def test_ranked_topic_to_review_in_thread(chat, monkeypatch):
    page, posts = chat
    calls = []
    question = "Which studies examined shift work and sleep duration?"

    async def plan(*args, **kwargs):
        yield json.dumps({"terms": ["shift work", "sleep duration"], "trials": False})

    async def lookup(self):
        calls.append(self.limit)
        return 90, [
            dict(
                pmid=str(i),
                title=f"Publication {i}",
                abstractText=(
                    "We assessed sleep duration in shift work." if i > 6 else "Background paper."
                ),
            )
            for i in range(1, 19)
        ]

    async def reply(prompt, messages, **kwargs):
        payload = json.loads(messages[-1]["content"])
        assert payload["queryCoverage"][0]["abstractsRanked"] == 18
        assert len(payload["records"]) == 6 and "Background paper" not in str(messages)
        yield "Sleep duration was assessed [1]."

    def allow(route):
        posts.append(route.request.post_data_json)
        route.continue_()

    page.route("**/api/chat", allow)
    monkeypatch.setattr("solvio.evidence.generate", plan)
    monkeypatch.setattr("solvio.evidence.PublicSearch.run", lookup)
    monkeypatch.setattr("solvio.agent.generate", reply)
    box = page.get_by_label("Ask Solvio")
    box.fill(question)
    box.press("Enter")
    page.get_by_text("Explore 18 ranked abstracts").click()
    assert calls == [48] and len(posts) == 1
    papers = page.get_by_role("list", name="Ranked papers")
    assert "[1] Publication 7" in papers.get_by_role("link").first.inner_text()
    page.reload()
    page.get_by_text("Explore 18 ranked abstracts").click()
    page.get_by_role("button", name="Select top 10 unreviewed").click()
    assert page.get_by_label("Review question").input_value() == question
    page.get_by_label("Suggest decisions with AI").check()
    page.get_by_role("button", name="Review selection in chat").click()
    page.get_by_role("button", name="Approve and search").wait_for()
    assert len(posts) == 2 and calls == [48]
    assert posts[1]["inventoryReview"]["pmids"] == [str(i) for i in range(7, 17)]
    assert posts[1]["inventoryReview"]["assist"]
    page.get_by_role("button", name="Cancel search", exact=True).click()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(("truncated", "extend"), [(False, False), (True, False), (False, True)])
def test_chat_screens_late_null_result_and_shows_passages(chat, monkeypatch, truncated, extend):
    page, posts = chat
    calls = []

    result = (
        "Sleep did not improve (RR 1.03, 95% CI 0.87 to 1.22)."
        if extend
        else "Sleep did not improve."
    )
    draft = (
        "Sleep did not improve at week 8 (RR 1.03, 95% CI 0.87 to 1.22)"
        if extend
        else "Sleep did not improve"
    )

    ratios = [
        "The primary outcome improved (RR 1.21, 95% CI 1.07 to 1.35).",
        "The primary outcome was uncertain (RR 0.95, 95% CI 0.80 to 1.13).",
    ]
    draft += " {{source 2}}."

    def allow(route):
        posts.append(route.request.post_data_json)
        route.continue_()

    async def model(prompt, messages, *, stage, **kwargs):
        calls.append(stage)
        payload = json.loads(messages[-1]["content"])
        if stage == "planning":
            yield '{"terms":["exercise","sleep"]}'
        elif stage.startswith("screen"):
            rows = {key: ["direct", "difference", 1, 2, 3] for key in payload["papers"]}
            if extend and stage in ("screen1_2", "screen1_3"):
                rows = {key: ["context", "unclear", 1, None, None] for key in payload["papers"]}
            if stage == "screen1_3" and truncated:
                yield "{"
                return
            if stage == ("screen1_6" if extend else "screen1_3"):
                rows["1"][1] = "null"
            yield json.dumps(rows)
        else:
            if truncated:
                assert payload["abstractScreen"][0]["labelledFallback"] == 1
            else:
                assert payload["abstractScreen"][0]["records"]["2"]["signal"] == "null"
            yield '{"action":"finish"}'

    async def lookup(self):
        calls.append(self.limit)
        return 87, [
            dict(
                pmid=str(i),
                title=f"Exercise and sleep study {i}",
                abstractText=f"Exercise and sleep in group {i}. "
                + ("RESULTS: " if truncated and i == 17 else "")
                + (
                    result
                    if i == (41 if extend else 17)
                    else ratios[i % 2]
                    if extend
                    else f"Sleep improved in group {i}."
                )
                + " Follow-up lasted only one week. A subgroup analysis found no significant difference.",
            )
            for i in range(1, 49)
        ]

    async def answer(prompt, messages, **kwargs):
        data = json.loads(messages[-1]["content"])
        if truncated:
            assert "2" not in data["abstractScreen"][0]["records"]
        else:
            assert data["abstractScreen"][0]["records"]["2"]["result"] == result
        assert len(data["records"]) == 6
        assert data["studyFindings"]["papers"][1]["results"][0].endswith(result)
        if extend and kwargs.get("stage") != "answerRetry":
            from solvio.providers import IncompleteResponse

            yield "Discarded draft {{source 1}}"
            raise IncompleteResponse()
        yield draft
        if extend:
            for n, paper in enumerate(data["studyFindings"]["papers"][2:4], 3):
                yield "\n" + paper["results"][0][:-1] + " {{source " + str(n) + "}}."

    async def review(turn, route):
        from solvio import claim_audit

        first, *others = claim_audit.pairs(turn.answer)
        return [
            dict(**first, verdict="unclear", quote="", candidateQuote=result),
            *[
                dict(
                    **claim,
                    verdict="support",
                    quote=turn.plan["studyFindings"]["papers"][claim["source"] - 1]["results"][0],
                )
                for claim in others
            ],
        ], ""

    page.route("**/api/chat", allow)
    monkeypatch.setattr("solvio.orchestrator.generate", model)
    monkeypatch.setattr("solvio.evidence.PublicSearch.run", lookup)
    monkeypatch.setattr("solvio.agent.generate", answer)

    async def check(prompt, messages, *, stage, **kwargs):
        calls.append(stage)
        data = json.loads(messages[0]["content"])
        assert data.pop("publications")["2"]["title"].startswith("Exercise and sleep study")
        if stage == "conclusion" and extend:
            assert data.pop("intervalPassages")
        assert set(data) == {"question", "papers"}
        assert data["papers"]["2"]["6"].endswith(result)
        if stage == "findings":
            yield json.dumps(
                {
                    k: [None, [] if k == "1" else [int(list(v)[1])], None]
                    for k, v in data["papers"].items()
                }
            )
            return
        yield '{"direction":"open","results":[6,2],"caution":"scope","basis":7}'

    async def coverage_model(prompt, messages, *, stage, **kwargs):
        from solvio.completeness import FIELDS

        calls.append(stage)
        if stage == "gapSearch":
            yield '{"action":"finish"}'
        else:
            assert stage == "coverage"
            assert json.loads(messages[0]["content"])["draft"].splitlines()[0] == draft.replace(
                "{{source ", "["
            ).replace("}}", "]")
            yield json.dumps(dict.fromkeys(FIELDS, "covered") | {"population": "missing"})

    monkeypatch.setattr("solvio.completeness.generate", coverage_model)
    monkeypatch.setattr("solvio.study_findings.generate", check)

    async def whole_answer(prompt, messages, *, stage, **kwargs):
        from solvio import claim_parts, conclusion_audit

        if stage == "revision":
            yield '{"statements":[]}'
            return
        assert stage == "answerCheck"
        data = json.loads(messages[0]["content"])
        rows = {}
        for k, part in enumerate(claim_parts.split(data["answer"], 3), 1):
            # Several abstracts in this fixture repeat the same ratio. Bind the cited paper.
            passages = [
                [n, int(ref)]
                for n in part["citations"]
                for ref, text in data["papers"][str(n)].items()
                if text.rstrip(".") in part["text"] and text in ratios
            ]
            rows[str(k)] = [passages[:1], []]
        yield json.dumps(
            dict.fromkeys(conclusion_audit.FIELDS, "pass") | {"missed": [], "evidence": rows}
        )

    monkeypatch.setattr("solvio.conclusion_audit.generate", whole_answer)
    monkeypatch.setattr("solvio.conclusion_revision.generate", whole_answer)
    monkeypatch.setattr("solvio.conclusion_check.generate", check)
    monkeypatch.setattr("solvio.agent.assess", review)
    box = page.get_by_label("Ask Solvio")
    box.fill("How consistent is the evidence that exercise improves sleep in adults?")
    page.get_by_text("I’ll screen studies", exact=False).wait_for()
    box.press("Enter")
    page.get_by_text("33 model calls", exact=False).wait_for()
    assert calls == ["planning"]
    assert posts[0]["discovery"]["priority"] == "conflicts"
    page.get_by_role("button", name="Approve investigation").click()
    page.get_by_text("Explore 48 ranked abstracts").click()
    assert calls == [
        "planning",
        48,
        *(f"screen1_{n}" for n in range(1, 7 if extend else 4)),
        "followup",
        "gapSearch",
        "findings",
        "coverage",
        "conclusion",
    ]
    page.get_by_text("Details to verify · study population", exact=False).first.wait_for()
    if extend:
        recovered = page.get_by_role("region", name="Recovered study estimates")
        assert result in recovered.inner_text()
        assert "broader statement still needs review" in recovered.inner_text()
        assert "Statement 1 · [2]" in recovered.inner_text()
        plot = page.get_by_role("region", name="Checked estimates · risk ratio")
        assert plot.locator(".estimate-scale").count() == 2
        assert "opposite sides" in plot.inner_text()
        plot.locator("summary").first.click()
        assert any(text in plot.inner_text() for text in ratios)
    findings = page.locator("details.study-findings").filter(has_text="Study findings ·")
    findings.locator("summary").click()
    assert result in findings.inner_text()
    assert findings.locator("button").count() == 6
    assert f"[2] Exercise and sleep study {41 if extend else 17}" in findings.inner_text()
    assert "No result passage selected" in findings.inner_text()
    assert "Check for an interaction test" in findings.inner_text()
    assert "A subgroup analysis found no significant difference" in findings.inner_text()
    if not truncated:
        audit = page.locator(".claim-review")
        audit.locator("summary").first.click()
        assert "What the paper reported" in audit.inner_text()
        assert "full statement still needs review" in audit.inner_text()
        audit.locator("summary").first.click()
    second = page.locator(".second-reading")
    if extend:
        assert "first draft was interrupted" in page.locator("body").inner_text()
        assert "Discarded draft" not in page.locator("body").inner_text()
    assert "Check against citation evidence" in second.inner_text()
    assert "uncited evidence" in second.inner_text()
    assert "Additional result" in second.inner_text()
    assert result in second.inner_text()
    assert "Follow-up lasted only one week." in second.inner_text()
    assert second.locator("button").count() == 3
    if extend:
        page.get_by_text("Solvio screened beyond the first 24 papers", exact=False).wait_for()
    page.get_by_label("Filter screening results").select_option(
        "labelled" if truncated else "mixed"
    )
    papers = page.get_by_role("list", name="Ranked papers")
    assert papers.get_by_role("link").count() == 1
    assert f"[2] Exercise and sleep study {41 if extend else 17}" in papers.inner_text()
    if truncated:
        page.get_by_text("Abstract screening was incomplete", exact=False).wait_for()
        papers.get_by_text("No model assessment", exact=False).click()
        assert result in papers.inner_text()
        return
    papers.get_by_text("Provisional", exact=False).click()
    assert result in papers.inner_text()
    assert "Follow-up lasted only one week." in papers.inner_text()
    page.get_by_label("Filter screening results").select_option("additional")
    additional = 26 if extend else 18
    assert papers.get_by_role("link").count() == additional
    page.get_by_role("button", name="Investigation report", exact=True).click()
    report = page.locator(".investigation-paper")
    report.get_by_role("heading", name="Screening flow").wait_for()
    if extend:
        assert "Recovered study estimates" in report.inner_text()
        assert "Checked estimates · risk ratio" in report.inner_text()
    else:
        assert "Results within statements awaiting review" in report.inner_text()
    assert "Study findings before synthesis" in report.inner_text()
    assert "Check for an interaction test" in report.inner_text()
    tables = report.get_by_role("table")
    assert tables.count() == 2
    assert [c.inner_text() for c in tables.first.locator("td").all()[:5]] == [
        "1.1",
        "48",
        "48" if extend else "24",
        "48" if extend else "24",
        "32" if extend else "24",
    ]
    row = tables.last.get_by_role("row").filter(has_text=result)
    assert "Follow-up lasted only one week." in row.inner_text()
    assert row.get_by_role("link", name="E2").get_attribute("href") == "#e2"
    with page.expect_download() as event:
        page.get_by_role("button", name="HTML", exact=True).click()
    html = event.value.path().read_text()
    assert "Separate reading of publication excerpts" in html
    assert f"{additional} possible matches outside the synthesis" in html
    assert "https://pubmed.ncbi.nlm.nih.gov/8/" in html
    assert html.count("<table>") == 2 and '<h3 id="e2">' in html
    assert "<script" not in html and result in html


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("adopt,compare", [(False, False), (True, False), (True, True)])
def test_chat_named_study_checks_whole_answer(chat, monkeypatch, adopt, compare):
    from solvio import claim_audit, completeness, conclusion_audit

    page, posts = chat
    result = "Walking distance increased by 25 m."
    other = "Walking speed did not improve."
    if compare:
        result = "The primary outcome was less frequent (HR 0.82, 95% CI 0.70 to 0.94)."
        other = "The primary outcome was more frequent (HR 1.13, 95% CI 0.91 to 1.42)."

    def allow(route):
        posts.append(route.request.post_data_json)
        route.continue_()

    async def lookup(self):
        if compare:
            return 2, [
                dict(
                    pmid=str(32 + i),
                    title=f"SAMPLE stroke rehabilitation study {i}",
                    abstractText=text,
                )
                for i, text in enumerate((result, other))
            ]
        return 1, [
            dict(
                pmid="32",
                title="SAMPLE stroke rehabilitation study",
                abstractText=result + " " + other,
            )
        ]

    async def model(prompt, messages, *, stage="answer", **kwargs):
        if stage == "planning":
            yield '{"terms":["stroke rehabilitation","walking speed"]}'
        elif stage in ("followup", "gapSearch"):
            yield '{"action":"finish"}'
        elif stage == "findings":
            yield (
                '{"1":[null,[1],null],"2":[null,[2],null]}'
                if compare
                else '{"1":[null,[1,2],null]}'
            )
        elif stage == "answer":
            yield result[:-1] + " {{source 1}}."
        elif stage == "coverage":
            yield json.dumps(dict.fromkeys(completeness.FIELDS, "covered"))
        elif stage == "conclusion":
            yield '{"direction":"open","results":[1,2],"caution":"none","basis":null}'
        elif stage == "revision":
            yield json.dumps({"statements": [[1, other]]})
        elif stage == "revisionReview":
            yield '{"0":{"support":[1]},"1":{"support":[2]}}'
        elif stage == "revisionCheck":
            payload = json.loads(messages[0]["content"])
            assert other[:-1] in payload["answer"]
            if compare:
                assert "opposite sides" in payload["comparison"]["summary"]
                assert "matches" not in payload and "text" not in payload["comparison"]["rows"][0]
            assert "draft" not in payload and "issues" not in payload
            yield json.dumps(
                dict.fromkeys(conclusion_audit.FIELDS, "pass")
                | {"missed": [], "coverage": "pass" if adopt else "issue"}
                | {"evidence": {"1": [[[1, 1]], []], "2": [[[2, 2] if compare else [1, 2]], []]}}
                | ({"matches": [[1, 1], [2, 2]]} if compare else {})
            )
        else:
            assert stage == "answerCheck"
            yield json.dumps(
                dict.fromkeys(conclusion_audit.FIELDS, "pass")
                | {
                    "coverage": "issue",
                    "missed": [[2 if compare else 1, 2]],
                    "evidence": {"1": [[[1, 1]], []]},
                }
            )

    async def review(turn, route):
        return [dict(**claim_audit.pairs(turn.answer)[0], verdict="support", quote=result)], ""

    page.route("**/api/chat", allow)
    monkeypatch.setattr("solvio.evidence.PublicSearch.run", lookup)
    for module in (
        "orchestrator",
        "agent",
        "study_findings",
        "completeness",
        "conclusion_check",
        "conclusion_audit",
        "conclusion_revision",
        "review",
    ):
        monkeypatch.setattr("solvio." + module + ".generate", model)
    monkeypatch.setattr("solvio.agent.assess", review)
    box = page.get_by_label("Ask Solvio")
    box.fill(
        "Compare the primary outcome hazard ratios and 95% confidence intervals from the 2018 SAMPLE trial of stroke rehabilitation and its replication."
        if compare
        else "How consistent is the evidence from the 2018 SAMPLE trial of stroke rehabilitation on walking speed and distance?"
        + ("" if adopt else " Did walking speed improve?")
    )
    box.press("Enter")
    approve = page.get_by_role("button", name="Approve investigation")
    approve.wait_for()
    assert (
        "checks individual claims against supporting and opposing passages"
        in page.locator("body").inner_text()
    )
    approve.click()
    label = "Revised after checking the evidence" if adopt else "Whole-answer check"
    panel = page.locator("details.study-findings").filter(has_text=label)
    panel.wait_for(timeout=15000)
    if compare:
        plot = page.get_by_label("Checked estimates · hazard ratio")
        assert "opposite sides" in plot.inner_text()
        assert "1.13 (95% CI 0.91 to 1.42)" in plot.inner_text()
    if adopt:
        panel.locator(":scope > summary").click()
        assert "Evidence recovered in this revision" in panel.inner_text()
    else:
        assert "could not verify a revision" in page.locator("body").inner_text()
    assert other in panel.inner_text()
    assert "Requested studies and outcomes" in panel.inner_text()
    if not adopt:
        gap = panel.get_by_role("button", name="Investigate further · Did walking speed improve?")
        gap.click(timeout=5000)
        assert box.input_value().endswith("Did walking speed improve?")
        assert len(posts) == 1
        box.fill("")
        gap.click(timeout=5000)
        box.press("Enter")
        approve.wait_for(timeout=8000)
        assert len(posts) == 2 and posts[1]["planFrom"]
        assert posts[1]["discovery"]["priority"] == "gaps"
    if adopt:
        # Type a follow-up in the same composer without opening the plan editor.
        box.fill(
            "Compare that with the 2021 Nguyen meta-analysis of rehabilitation. What did it report?"
        )
        separate = page.get_by_role("button", name="Start a separate report")
        separate.wait_for()
        if not compare:
            separate.click()
            separate.wait_for(state="hidden")
        box.press("Enter")
        approve.wait_for()
        assert len(posts) == 2
        assert posts[1]["mode"] == "investigation"
        assert posts[1]["discovery"] == posts[0]["discovery"]
        assert bool(posts[1].get("planFrom")) is compare
    panel.get_by_role(
        "button", name="Inspect paper [2]" if compare else "Inspect paper [1]"
    ).last.click()
    page.get_by_text("SAMPLE stroke rehabilitation study", exact=False).last.wait_for()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("history", [False, True])
def test_chat_recovers_missing_pooled_estimate(chat, monkeypatch, history):
    from solvio import claim_audit, completeness, conclusion_audit

    page, posts = chat
    result = "The overall risk ratio was 0.95 (95% CI 0.80 to 1.13)."
    prior = "Prior sleep assessment."
    title = "Exercise and sleep meta-analysis"
    earlier = "Earlier exercise review"
    if history:
        result = "Complete case analysis found an overall risk ratio of 0.95 (95% CI 0.80 to 1.13)."
        prior = "Available case analysis found an overall risk ratio of 0.74 (95% CI 0.58 to 1.02)."
        earlier = title
    stages = []

    def allow(route):
        posts.append(route.request.post_data_json)
        route.continue_()

    async def lookup(self):
        return 2, [
            dict(
                pmid="32",
                title=title,
                abstractText=result,
                commentCorrectionList={
                    "commentCorrection": [dict(type="UpdateOf", source="MED", id="31")]
                    if history
                    else []
                },
            ),
            dict(
                pmid="31",
                title=earlier,
                abstractText=prior,
                commentCorrectionList={
                    "commentCorrection": [dict(type="UpdateIn", source="MED", id="32")]
                },
            ),
        ]

    async def model(prompt, messages, *, stage="answer", **kwargs):
        stages.append(stage)
        if stage == "planning":
            yield (
                '{"terms":["exercise","sleep meta-analysis"]}'
                if stages.count("planning") > 1
                else '{"terms":["exercise","sleep"]}'
            )
        elif stage in ("followup", "gapSearch"):
            yield '{"action":"finish"}'
        elif stage == "findings":
            yield '{"1":[null,[],null]}'
        elif stage == "primary":
            yield '{"1":[1]}'
        elif stage == "answer":
            yield result[:-1] + " {{source 1}}."
        elif stage == "coverage":
            yield json.dumps(dict.fromkeys(completeness.FIELDS, "covered"))
        elif stage == "conclusion":
            yield '{"direction":"open","results":[1],"caution":"none","basis":null}'
        elif stage == "answerCheck":
            yield json.dumps(
                dict.fromkeys(conclusion_audit.FIELDS, "pass")
                | {"missed": [], "evidence": {"1": [[[1, 1]], []]}}
            )
        elif stage == "revision" and history:
            # The held earlier estimate cannot fill the requested comparison.
            yield '{"statements":[]}'
        else:
            raise AssertionError(stage)

    async def review(turn, route):
        return [dict(**claim_audit.pairs(turn.answer)[0], verdict="support", quote=result)], ""

    page.route("**/api/chat", allow)
    monkeypatch.setattr("solvio.evidence.PublicSearch.run", lookup)
    for module in (
        "orchestrator",
        "agent",
        "study_findings",
        "completeness",
        "conclusion_check",
        "conclusion_audit",
        "conclusion_revision",
    ):
        monkeypatch.setattr("solvio." + module + ".generate", model)
    monkeypatch.setattr("solvio.agent.assess", review)
    box = page.get_by_label("Ask Solvio")
    box.fill(
        "How consistent is the overall evidence from the earlier review and updated meta-analysis of exercise and sleep in adults?"
        if history
        else "How consistent is the evidence from meta-analyses that exercise improves sleep in adults?"
    )
    box.press("Enter")
    approve = page.get_by_role("button", name="Approve investigation")
    approve.wait_for()
    assert "studies or reviews for missed findings" in page.locator("body").inner_text()
    approve.click()
    panel = page.locator("details.study-findings").filter(has_text="Result from rereading")
    panel.locator("summary").first.click(timeout=15000)
    assert result in panel.inner_text()
    assert stages.count("primary") == 1 and len(posts) == 1
    assert "Overall population mentioned" in panel.inner_text()
    lead = page.get_by_role("region", name="Conclusions from checked findings")
    assert result.rstrip(".") in lead.inner_text()
    assert lead.get_by_role("button", name="[1]", exact=True).is_visible()
    assert not lead.locator("details").last.evaluate("el => el.open")
    lead.get_by_text("Full answer for review").click()
    assert lead.locator("details").last.evaluate("el => el.open")
    assert "PubMed update" in panel.inner_text()
    if history:
        editions = page.locator("details.study-findings").filter(has_text="Review history")
        editions.locator("summary").click()
        assert prior in editions.inner_text() and result in editions.inner_text()
        editions.get_by_role("button", name="Historical", exact=False).click()
    else:
        panel.get_by_role("button", name="Earlier · [2] " + earlier).click()
    page.get_by_text(prior, exact=True).last.wait_for(timeout=5000)
    page.get_by_title("Close sources").click()
    panel.get_by_role("button", name="Update · [1] Exercise and sleep meta-analysis").click()
    page.get_by_text(result, exact=True).last.wait_for()
    if history:
        page.get_by_title("Close sources").click()
        box.fill(
            "What was the overall estimate in that updated meta-analysis of exercise and sleep?"
        )
        page.get_by_role("button", name="Start a separate report").wait_for()
        box.press("Enter")
        approve.click()
        linked = page.get_by_role("region", name="Review editions")
        linked.wait_for(timeout=15000)
        assert "retrieved PMID 31" in linked.inner_text()
        linked.get_by_role("button", name="[1] PMID 32", exact=True).click()
        page.get_by_text(result, exact=True).last.wait_for()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("grouped", [True, False])
def test_direct_plot_from_question_stays_local_until_saved(chat, grouped):
    page, posts = chat
    calls = []
    page.on("request", lambda req: calls.append(req.url) if "/analysis/plan" in req.url else None)
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Make a box plot of cholesterol by arm from my CSV"
        if grouped
        else "Plot the correlation between age and cholesterol in my CSV"
    )
    box.press("Enter")
    page.get_by_role("button", name="Review settings", exact=True).click()
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="cohort.csv",
            mimeType="text/csv",
            buffer=b"arm,cholesterol,age\nA,150,63\nA,162,42\nA,177,56\nB,166,39\nB,179,52\nB,182,71\n",
        )
    )
    page.get_by_role("button", name="Run analysis", exact=True).click()
    page.locator(".box-proof svg" if grouped else ".scatter-surface").first.wait_for()
    assert not calls and not posts
    page.get_by_role("button", name="Save chart and settings", exact=True).click()
    page.locator(".chat-figure").first.wait_for()
    page.reload()
    page.locator(".chat-figure").first.wait_for()
    assert not calls and len(posts) == 1
    if grouped:
        figure = posts[0]["attachment"]["figure"]
        assert figure["kind"] == "grouped"
        assert [g["statistics"]["median"] for g in figure["groups"]] == [162, 179]
        assert "rows" not in json.dumps(figure)
        page.locator(".chat-figure .box-proof svg").first.wait_for()
        page.get_by_role("button", name="“B” · 3/3").first.click()
        page.get_by_text("median 179", exact=False).first.wait_for()


@pytest.mark.django_db(transaction=True)
def test_bootstrap_from_question_runs_real_browser_python(chat):
    page, posts = chat
    calls = []
    page.on("request", lambda req: calls.append(req.url) if "/analysis/" in req.url else None)
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Estimate the median cholesterol with a 95% bootstrap confidence interval")
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="example.csv",
            mimeType="text/csv",
            buffer=b"age,cholesterol\n52,166\n61,175\n56,NA\n39,182\n60,196\n49,184\n",
        )
    )
    page.get_by_role("heading", name="Review bootstrap analysis").wait_for()
    assert page.get_by_role("combobox", name="Estimate").input_value() == "bootstrap_median"
    assert page.get_by_role("combobox", name="Measurement").input_value() == "c2"
    page.get_by_placeholder("e.g. points").fill("mg/dL")
    page.get_by_role("button", name="Review browser run").click()
    assert not calls and not posts
    page.get_by_role("button", name="Approve & run in browser").click()
    page.locator(".boot-result svg").first.wait_for(timeout=30000)
    assert "182 mg/dL" in page.locator(".boot-result").inner_text()
    assert not calls and not posts
    page.get_by_role("button", name="Save chart to chat").click()
    page.get_by_text("Saved in chat", exact=False).first.wait_for()
    assert len(posts) == 1
    saved = posts[0]["attachment"]
    assert saved["chart"]["rows"] == [{"label": "Estimate", "value": 182}]
    assert "5 complete · 1 excluded" in saved["text"]
    assert "95% percentile interval 166 to 196" in saved["text"]
    assert "example.csv" not in str(saved) and "age" not in str(saved)
    figure = saved["figure"]
    assert figure["interval95"] == [166, 196]
    assert figure["kind"] == "bootstrap" and "data" not in figure and "values" not in figure
    page.reload()
    page.get_by_role("button", name="Sample and method").first.click()
    page.locator(".chart-choice").get_by_text("seed 42", exact=False).first.wait_for()
    svg = download(page, "Figure SVG")
    assert "95% percentile interval 166 to 196" in svg and "example.csv" not in svg
    box.fill("Prepare a report with methods and figures from my analyses.")
    page.get_by_title("Preview report from saved results").wait_for()
    box.press("Enter")
    preview = page.get_by_role("region", name="Report preview")
    preview.locator(".sr-paper svg").first.wait_for()
    html = download(page, "HTML")
    assert "95% percentile interval 166 to 196" in html and "2,000 resamples" in html
    assert "<script" not in html and len(posts) == 1


def configure_test_pool(settings, tmp_path, request, files):
    """Use only this test's generated public CSVs on a dedicated test pool."""
    import hashlib
    from pathlib import Path

    if path := os.getenv("SOLVIO_TEST_AGENTS"):
        data = json.loads(Path(path).read_text())
        lab = next(iter(settings.COMPUTE_LABS))
        config = dict(
            lab=lab,
            images=[a["image"] for a in data["agents"]],
            public_sources=[hashlib.sha256(f).hexdigest() for f in files],
            r_version=data["r_version"],
            gpu_min_rows=data["gpu_min_rows"],
        )
        if request.node.originalname == "test_clinical_stream":
            config["stream_images"] = config["images"]
            config["model_images"] = config["images"]
            config["trajectory_images"] = config["images"]
        policy = tmp_path / "workers.json"
        policy.touch(mode=0o600)
        policy.write_text(json.dumps(config))
        settings.WORKER_CONFIG = str(policy)
        return config
    config = json.loads(Path(os.environ["SOLVIO_TEST_COMPUFAB_CONFIG"]).read_text())
    config.update(
        lab=next(iter(settings.COMPUTE_LABS)),
        public_sources=[hashlib.sha256(data).hexdigest() for data in files],
    )
    path = tmp_path / "pool.json"
    path.touch(mode=0o600)
    path.write_text(json.dumps(config))
    request.addfinalizer(path.unlink)
    settings.COMPUFAB_CONFIG = str(path)
    return config


@pytest.fixture
def isolated_bootstrap(settings, monkeypatch, request):
    """Only use an explicitly selected image and a disposable runner and spool."""
    import asyncio

    from solvio import bootstrap_pilot
    from solvio.bootstrap_contract import BootstrapJob
    from solvio.podman_runner import BootstrapRunner
    from solvio.visit_jobs import service

    if request.node.originalname in (
        "test_cohort_planning",
        "test_single_project_models",
    ) and os.getenv("SOLVIO_TEST_AGENTS"):
        yield
        return
    if request.node.originalname in ("test_lab_compute", "test_cohort_planning") and os.getenv(
        "SOLVIO_TEST_COMPUFAB_CONFIG"
    ):
        yield
        return
    image = os.getenv("SOLVIO_TEST_BOOTSTRAP_IMAGE")
    if not image:
        pytest.skip("Provide an immutable standard analysis image ID for the container journey")
    runner = BootstrapRunner(
        os.getenv("SOLVIO_TEST_PODMAN_CONNECTION"),
        image,
        docker_socket=os.getenv("SOLVIO_TEST_DOCKER_SOCKET"),
    )
    asyncio.run(runner.prepare())
    assert "environment" not in runner.profile
    for endpoint in private_endpoint(
        lambda path: service(runner, path.with_suffix(".sqlite3"), BootstrapJob)
    ):
        monkeypatch.setattr(bootstrap_pilot, "BOOTSTRAP_SOCKET", endpoint)
        settings.BOOTSTRAP_PILOT = True
        yield "Docker" if runner.docker else "Podman"


def private_endpoint(create_app):
    from pathlib import Path
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir="/tmp") as directory, socket.socket(socket.AF_UNIX) as sock:
        endpoint = Path(directory) / "test.sock"
        sock.bind(str(endpoint))
        app = create_app(endpoint)
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", proxy_headers=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            yield endpoint
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


def paired_bootstrap_draft(page):
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Estimate the mean paired change from baseline to week 8 with a 95% bootstrap CI")
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="synthetic.csv",
            mimeType="text/csv",
            buffer=(
                b"person_id,Week_8,arm,Baseline\n"
                b"SUBJ01,119,A,126\nSUBJ02,122,A,127\nSUBJ03,130,A,NA\nSUBJ04,NA,A,140\n"
                b"SUBJ05,114,B,120\nSUBJ06,138,B,140\nSUBJ07,NA,B,NA\nSUBJ08,130,B,135\n"
            ),
        )
    )
    assert page.get_by_role("combobox", name="Before").input_value() == "c4"
    assert page.get_by_role("combobox", name="After").input_value() == "c2"
    return page.get_by_role("combobox", name="Participant ID")


@pytest.mark.django_db(transaction=True)
def test_paired_interval_in_chat(chat):
    page, posts = chat
    calls = []
    page.on("request", lambda req: calls.append(req.url) if "/analysis/" in req.url else None)
    ids = paired_bootstrap_draft(page)
    page.get_by_placeholder("e.g. points").fill("mmHg")
    review = page.get_by_role("button", name="Review browser run")
    assert review.is_disabled()
    ids.select_option("c3")
    page.get_by_text("Repeated participant ID", exact=False).wait_for()
    assert review.is_disabled()
    ids.select_option("c1")
    page.get_by_label("I checked the participant IDs", exact=False).check()
    review.click()
    page.get_by_role("button", name="Approve & run in browser").click()
    page.locator(".boot-result svg").first.wait_for(timeout=30000)
    assert not calls and not posts
    page.get_by_role("button", name="Save chart to chat").click()
    page.locator(".chat-figure").first.wait_for()
    assert len(posts) == 1 and not calls
    result = posts[0]["attachment"]
    assert "SUBJ" not in str(result) and "person_id" not in str(result)
    assert result["figure"]["measure"] == "Week_8 − Baseline"
    assert result["figure"]["estimate"] == -5
    assert result["figure"]["included"] == 5 and result["figure"]["excluded"] == 3
    assert "1 missing baseline only, 1 missing follow-up only, 1 missing both" in result["text"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("paired", [False, True])
def test_container_bootstrap_replay_in_chat(isolated_bootstrap, chat, paired):
    page, posts = chat
    submissions = []

    def capture(request):
        if request.method == "POST" and "/analysis/bootstrap" in request.url:
            submissions.append(request.post_data_json)

    page.on("request", capture)
    if paired:
        ids = paired_bootstrap_draft(page)
    else:
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill(
            "Generate and run a Python script to estimate the mean cholesterol "
            f"with a 95% bootstrap confidence interval in {isolated_bootstrap}."
        )
        box.press("Enter")
        page.get_by_label("Planned analysis table").set_input_files(
            dict(
                name="synthetic.csv",
                mimeType="text/csv",
                buffer=b"code,cholesterol\nA,166\nB,175\nC,NA\nD,182\nE,196\nF,181\n",
            )
        )

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    if paired:
        button("Server container").click()
    else:
        assert button("Server container").get_attribute("aria-pressed") == "true"
        page.get_by_text(f"Installed · {isolated_bootstrap}", exact=False).wait_for()
        assert not submissions
    page.get_by_placeholder("e.g. points").fill("mmHg" if paired else "mg/dL")
    page.get_by_role("spinbutton", name="Random seed").fill("87")
    if paired:
        assert button("Review local run").is_disabled()
        ids.select_option("c1")
        page.get_by_label("I checked the participant IDs", exact=False).check()
    button("Review local run").click()
    approve = button("Approve & run in " + isolated_bootstrap)
    approve.wait_for()
    assert len(submissions) == 1 and "data" not in submissions[0]
    approve.click()
    button("Verify in browser").wait_for(timeout=45000)
    assert len(submissions) == 2
    if paired:
        assert "SUBJ" not in str(submissions) and "person_id" not in str(submissions)
        assert json.loads(submissions[1]["data"]) == [
            [126, 119],
            [127, 122],
            [None, None],
            [None, None],
            [120, 114],
            [140, 138],
            [None, None],
            [135, 130],
        ]
    else:
        assert json.loads(submissions[1]["data"]) == [[166], [175], [None], [182], [196], [181]]
    original = json.loads(download(page, "Run JSON"))
    assert original["profile"]["engine"] == isolated_bootstrap.lower()
    assert original["output"]["estimate"] == (-5 if paired else 180)
    button("Verify in browser").click()
    button("Approve & replay in browser").click()
    page.get_by_text("Estimate and interval match exactly").wait_for(timeout=30000)
    replay = json.loads(download(page, "Run JSON"))
    assert replay["profile"]["engine"] == "pyodide"
    assert replay["selection"] == original["selection"]
    assert replay["selection"]["seed"] == 87
    assert replay["sha256"] == original["sha256"]
    assert replay["output"] == original["output"]
    assert replay["comparison"]["saved"]["key"] == original["key"]
    assert len(submissions) == 2 and not posts


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("reuse", [False, True, "coverage", "saved-coverage"])
def test_direct_workflow_from_chat_to_project(chat, reuse):
    page, posts = chat
    saves = []
    page.on(
        "request",
        lambda req: (
            saves.append(req.post_data_json)
            if req.method == "POST" and req.url.endswith("/artifacts")
            else None
        ),
    )
    calls = []
    page.on("request", lambda req: calls.append(req.url) if "/analysis/plan" in req.url else None)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Summarize cholesterol, compare cholesterol by arm, "
        "then plot cholesterol versus age in my CSV"
    )
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="cohort.csv",
            mimeType="text/csv",
            buffer=b"arm,cholesterol,age\nA,150,63\nA,162,42\nA,177,56\nB,166,39\nB,179,52\nB,182,71\n",
        )
    )
    run = button("Run 3 steps")
    run.wait_for()
    assert run.is_disabled() and not calls and not posts
    page.get_by_text("I reviewed all steps", exact=False).click()
    run.click()
    page.locator(".scatter-surface").first.wait_for()
    button("Save workflow to project").click()
    page.get_by_label("Project name").fill("Cohort pilot")
    page.get_by_label("Workflow name").fill("Lipid review")
    button("Create project and save").click()
    page.get_by_text("Saved · Lipid review · v1", exact=False).wait_for()
    assert len(saves) == 1 and saves[0]["title"] == "Lipid review"
    assert "rows" in saves[0]["snapshot"] and saves[0]["snapshot"]["rows"] == 6
    if reuse:
        page.get_by_text("Apply saved workflow to another table", exact=True).click()
        page.get_by_label("Original or new table").set_input_files(
            dict(
                name="replication.csv",
                mimeType="text/csv",
                buffer=(
                    b"age,arm,total_cholesterol\n"
                    b"41,A,151\n54,A,NA\n68,A,172\n44,B,175\n56,B,166\nNA,B,186\n"
                ),
            )
        )
        review = button("Review mapped steps")
        review.wait_for()
        assert review.is_disabled()
        field = page.get_by_role("combobox", name="cholesterol", exact=True)
        field.select_option(label="age")
        page.get_by_text("Map each saved field to a distinct column.").wait_for()
        assert review.is_disabled()
        field.select_option(label="total_cholesterol")
        review.click()
        run.wait_for()
        assert run.is_disabled() and not calls and not posts
        page.get_by_text("I reviewed all steps", exact=False).click()
        run.click()
        page.get_by_text("Compare with v1", exact=True).click()
        pairs = page.get_by_role("row", name="Complete pairs 6 4", exact=True)
        pairs.wait_for()
        assert len(saves) == 1
        button("Save version").click()
        button("Save version 2").click()
        page.get_by_text("Saved · Lipid review · v2", exact=False).wait_for()
        assert len(saves) == 2 and saves[1]["parent"]
        assert saves[1]["snapshot"]["input"] != saves[0]["snapshot"]["input"]
        assert [e["n"] for e in saves[1]["snapshot"]["estimates"]] == [5, 5, 4]
        if reuse == "coverage":
            page.get_by_label("Save coverage comparison", exact=False).check()
            button("Save chart to chat").click()
            page.get_by_label("Inspect coverage").wait_for()
            page.reload()
            page.get_by_label("Inspect coverage").select_option("5")
            page.locator(".chart-choice").get_by_text(
                "4/6 observed · 2 missing", exact=False
            ).wait_for()
            assert not calls and len(posts) == 1
            attachment = posts[0]["attachment"]
            assert attachment["figure"]["kind"] == "coverage" and "run" not in attachment
            assert attachment["chart"]["rows"][-1]["value"] == pytest.approx(100 * 4 / 6)
            page.get_by_role("combobox", name="Print width").first.select_option("85")
            with page.expect_download() as svg:
                button("Figure SVG").click()
            assert svg.value.suggested_filename == "workflow-coverage-85mm.svg"
            assert "4/6 observed · 2 missing" in svg.value.path().read_text()
            box.fill("Prepare a report with methods and figures from my analyses.")
            page.get_by_title("Preview report from saved results").wait_for()
            box.press("Enter")
            preview = page.get_by_role("region", name="Report preview")
            preview.locator(".sr-paper svg").first.wait_for()
            html = download(page, "HTML")
            assert "4/6 observed · 2 missing" in html and "Coverage is descriptive" in html
            assert "replication.csv" not in html and "<script" not in html
            return
    button("Save chart and settings").click()
    page.locator(".chat-figure").first.wait_for()
    page.reload()
    page.locator(".chat-figure").first.wait_for()
    assert not calls and len(posts) == 1
    plan = posts[0]["attachment"]["run"]["settings"]["plan"]
    assert plan["focus"] == 2
    assert [s["operation"] for s in plan["steps"]] == ["summary", "groups", "scatter"]
    if reuse:
        box.fill('Apply my saved workflow "Lipid review" to another table')
        page.get_by_title("Review saved table workflows · No job starts").wait_for()
        box.press("Enter")
        review = page.get_by_role("region", name="Saved table workflows")
        button("Continue in Cohort pilot").click()
        review.get_by_text("Lipid review · v2", exact=True).wait_for()
        review.get_by_role("button", name="Back to chat").click()
        box.fill('Compare the last two versions of my saved workflow "Lipid review"')
        page.get_by_title("Review saved table workflows · No job starts").wait_for()
        box.press("Enter")
        steps = review.get_by_role("region", name="Saved analysis steps")
        steps.wait_for()
        assert steps.get_by_role("listitem").count() == 3
        assert "total_cholesterol" in steps.inner_text() and "4 of 6 observed" in steps.inner_text()
        review.get_by_role("row", name="Complete pairs 6 4", exact=True).wait_for()
        review.get_by_text("Different files.", exact=False).wait_for()
        if reuse == "saved-coverage":
            assert len(posts) == 1
            review.get_by_role("button", name="Save chart to chat", exact=True).click()
            review.wait_for(state="hidden")
            page.get_by_label("Inspect coverage").wait_for()
            assert len(posts) == 2 and len(saves) == 2 and not calls
            assert posts[-1]["project"] and not posts[-1].get("pipeline")
            attachment = posts[-1]["attachment"]
            assert attachment["figure"]["kind"] == "coverage" and "run" not in attachment
            assert [v["version"] for v in attachment["figure"]["series"]] == ["v1", "v2"]
            serialized = json.dumps(attachment)
            assert "From saved workflow estimates" in attachment["text"]
            for private in [
                "cohort.csv",
                "replication.csv",
                "Pearson",
                "Lipid review",
                saves[0]["snapshot"]["input"],
            ]:
                assert private not in serialized
            page.reload()
            page.get_by_label("Inspect coverage").select_option("5")
            page.locator(".chart-choice").get_by_text(
                "4/6 observed · 2 missing", exact=False
            ).wait_for()
            box.fill("Prepare a report with methods and figures from my analyses.")
            page.get_by_title("Preview report from saved results").wait_for()
            box.press("Enter")
            page.get_by_role("region", name="Report preview").locator(
                ".sr-paper svg"
            ).first.wait_for()
            html = download(page, "HTML")
            assert "4/6 observed · 2 missing" in html and "Coverage is descriptive" in html
            assert len(posts) == 2 and len(saves) == 2 and not calls
            return
        exported = download(page, "Comparison JSON")
        assert "replication.csv" not in exported and "Cohort pilot" not in exported
        comparison = json.loads(exported)
        assert comparison["schemaVersion"] == "solvio.workflow-comparison.v1"
        records = comparison["records"]
        pairs = [row for row in records if row["metric"] == "Complete pairs"]
        assert [(r["version"], r["value"]) for r in pairs] == [(1, 6), (2, 4)]
        assert [r["x"] for r in pairs] == ["age", "age"]
        assert [r["y"] for r in pairs] == ["cholesterol", "total_cholesterol"]
        for row in records:
            source = saves[row["version"] - 1]["snapshot"]
            assert row["inputSHA256"] == source["input"]
            assert row["outputSHA256"] == source["output"]
        csv_rows = list(csv.DictReader(download(page, "Comparison CSV").splitlines()))
        assert len(csv_rows) == len(records)
        for row, expected in zip(csv_rows, records, strict=True):
            assert row["status"] == expected["status"]
            assert row["metric"] == expected["metric"]
            if expected["value"] is not None:
                assert float(row["value"]) == expected["value"]
        review.get_by_role("combobox", name="Compare with").select_option("")
        assert not review.get_by_role("button", name="Comparison CSV").count()
        assert len(saves) == 2 and len(posts) == 1 and not calls
        review.get_by_role("button", name="Back to chat").click()
        box.fill("Show saved table workflows")
        box.press("Enter")
        review.get_by_role("button", name="Lipid review · v2", exact=False).click()
        review.get_by_label("Original or new table").set_input_files(
            dict(
                name="replication.csv",
                mimeType="text/csv",
                buffer=(
                    b"age,arm,total_cholesterol\n"
                    b"41,A,151\n54,A,NA\n68,A,172\n44,B,175\n56,B,166\nNA,B,186\n"
                ),
            )
        )
        review.get_by_text("Original file fingerprint matches", exact=False).wait_for()
        button("Review mapped steps").click()
        run.wait_for()
        assert run.is_disabled() and not calls and len(posts) == 1
        page.get_by_text("I reviewed all steps", exact=False).click()
        run.click()
        page.get_by_text("Original result verified", exact=True).wait_for()
        button("Save chart and settings").click()
        page.locator(".chat-figure").first.wait_for()
        assert not calls and len(posts) == 2 and len(saves) == 2
        assert posts[1]["attachment"]["run"]["input"] == saves[1]["snapshot"]["input"]


@pytest.mark.django_db(transaction=True)
def test_public_paired_change_against_r(chat):
    """Match a long-table R calculation to the wide CSV browser workflow."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Rscript is needed for the independent paired benchmark")
    table = subprocess.check_output(["Rscript", "--vanilla", "benchmarks/cohort.R", "--example"])
    # Share only the random draws. R independently joins visits by chick, computes
    # complete changes and takes type-7 quantiles of the 2,000 resampled means.
    rng = random.Random(42)
    indices = " ".join(str(1 + int(rng.random() * 45)) for _ in range(2000 * 45))
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
            d <- datasets::ChickWeight
            start <- subset(d, Time == 0)
            end <- subset(d, Time == 21)
            change <- end$weight - start$weight[match(end$Chick, start$Chick)]
            stopifnot(nrow(start) == 50, length(change) == 45, !anyNA(change))
            idx <- scan(file("stdin"), what=integer(), quiet=TRUE)
            stopifnot(length(idx) == 2000 * length(change))
            draws <- matrix(change[idx], nrow=length(change))
            options(digits=16)
            cat(mean(change), quantile(colMeans(draws), c(.025,.975), type=7))
            """,
        ],
        text=True,
        input=indices,
    )
    expected = list(map(float, reference.split()))
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Estimate mean change from BaselineWeight to Day21 with a 95% bootstrap CI")
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(name="chick-weight.csv", mimeType="text/csv", buffer=table)
    )
    page.get_by_role("combobox", name="Participant ID").select_option("c1")
    page.get_by_placeholder("e.g. points").fill("g")
    page.get_by_text("5 missing follow-up only", exact=False).wait_for()
    page.get_by_label("I checked the participant IDs", exact=False).check()
    page.get_by_role("button", name="Review browser run").click()
    page.get_by_role("button", name="Approve & run in browser").click()
    page.locator(".boot-result svg").first.wait_for(timeout=30000)
    page.get_by_role("button", name="Save chart to chat").click()
    page.locator(".chat-figure").first.wait_for()
    assert len(posts) == 1
    f = posts[0]["attachment"]["figure"]
    assert [f["estimate"], *f["interval95"]] == pytest.approx(expected, rel=1e-12)
    assert f["pairMissing"] == dict(missingBaseline=0, missingFollowup=5, missingBoth=0)
    assert f["included"] == 45 and f["excluded"] == 5
    page.reload()
    page.get_by_role("button", name="Missing pairs", exact=True).first.click()
    page.locator(".chart-choice").get_by_text("45 of 50 complete pairs", exact=False).wait_for()
    svg = download(page, "Figure SVG")
    assert "Missing follow-up only · 5" in svg
    assert "chick-weight.csv" not in svg
    box.fill("Prepare a report with methods and figures from my analyses.")
    page.get_by_title("Preview report from saved results").wait_for()
    box.press("Enter")
    preview = page.get_by_role("region", name="Report preview")
    preview.locator(".sr-paper svg").first.wait_for()
    html = download(page, "HTML")
    assert "45 of 50 complete pairs" in html and "Missing follow-up only · 5" in html
    assert "Reasons for missing visits are unknown" in html


def save_proteins(chat, reload=True):
    """Check a numerical fixture through the composer, including filtered rows and exports."""
    import hashlib
    import math
    import shutil
    import subprocess
    from pathlib import Path

    path = Path("output/public-qc/proteinGroups.txt")
    if not path.exists() or not shutil.which("Rscript"):
        pytest.skip("Requires the public proDA fixture in docs/investigation-evaluation.md and R")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "5f0a7937ef4afb5f07b039ad52062d48fd3c876d09320195e4f2006318659284"
    )
    header, *lines = path.read_text().splitlines()
    fields = header.split("\t")
    cols = [i for i, name in enumerate(fields) if name.startswith("LFQ.intensity.")]
    flags = [
        fields.index(name)
        for name in ("Only.identified.by.site", "Reverse", "Potential.contaminant")
    ]
    matrix = ["\t".join(["sourceRow", *[fields[i] for i in cols]])]
    for index, line in enumerate(lines, 1):
        row = line.split("\t")
        if any(row[i] == "+" for i in flags):
            continue
        # Only this fixture uses zero to encode absent intensities before log transformation.
        values = [float(row[i] or 0) for i in cols]
        matrix.append("\t".join([str(index), *[repr(math.log2(v)) if v else "" for v in values]]))
    reference = subprocess.check_output(
        ["Rscript", "--vanilla", "benchmarks/protein_reference.R", str(path)], text=True
    ).splitlines()
    assert reference[36].split() == ["pair", "1", "2", "3", "4", "5", "6"]
    page, posts = chat
    page.get_by_role("textbox", name="Ask Solvio").fill(
        "Compare protein abundance in CG4676 versus CG1407."
    )
    page.get_by_label("Choose a skill table").set_input_files(
        dict(
            name="public.tsv",
            mimeType="text/tab-separated-values",
            buffer="\n".join(matrix).encode(),
        )
    )
    a = page.get_by_role("combobox", name="Reference prefix")
    assert a.input_value() == "LFQ.intensity.CG1407."
    assert (
        page.get_by_role("combobox", name="Comparison prefix").input_value()
        == "LFQ.intensity.CG4676."
    )
    assert page.get_by_role("button", name="Check samples and compare").is_disabled()
    page.get_by_text("Proposed from your question", exact=False).wait_for()
    assert "19 of 120 rows" in page.locator("div.protein-coverage").inner_text()
    consent = page.get_by_role("checkbox", name="Normalized log")
    consent.check()
    page.locator(".protein-map select").first.select_option("-")
    assert not consent.is_checked()
    a.select_option("LFQ.intensity.CG1407.")
    consent.check()
    page.get_by_role("button", name="Check samples and compare").click()
    plot = page.locator('svg[aria-label="Protein abundance MA plot"]')
    plot.wait_for()
    qc = list(csv.DictReader(download(page, "Export sample QC").splitlines()))
    assert len(qc) == 6
    for sample, line in zip(qc, reference[:6], strict=True):
        _, number, count, *quartiles = line.split()
        assert sample["Sample"] == fields[cols[int(number) - 1]]
        assert sample["Observed"] == count
        assert [float(sample[k]) for k in ("Q1", "Median", "Q3")] == pytest.approx(
            list(map(float, quartiles)), rel=1e-10
        )
    results = {
        r["Protein"]: r
        for r in csv.DictReader(download(page, "Export all results and exclusions").splitlines())
    }
    assert len(results) == 120
    for line in reference[37:157]:
        key, left, right, *values = line.split()
        result = results[key]
        assert (result["Observed A"], result["Observed B"]) == (left, right)
        assert bool(result["Exclusion"]) == (values[0] == "NA")
        if not result["Exclusion"]:
            stats = ("Mean of group log2 means", "Mean log2 B minus A", "Welch p", "BH adjusted p")
            assert [float(result[k]) for k in stats] == pytest.approx(
                list(map(float, values)), rel=1e-9, abs=1e-12
            )
    assert not posts
    page.get_by_role("button", name="Save chart and settings").click()
    page.get_by_label("Analysis snapshot").last.wait_for()
    if reload:
        page.reload()
    plot.wait_for()
    assert len(posts) == 1 and "LFQ.intensity" not in json.dumps(posts[0]["attachment"])
    return results


@pytest.mark.django_db(transaction=True)
def test_public_protein_comparison_against_r(chat):
    page, posts = chat
    results = save_proteins(chat)
    box = page.get_by_role("textbox", name="Ask Solvio")
    for question, key, conclusion in [
        ("Was protein 15 significant?", "15", "met the BH"),
        ("What was the adjusted p-value for protein 20?", "20", "did not meet the BH"),
    ]:
        box.fill(question)
        page.get_by_title(f"Show protein abundance plot · {key}", exact=True).wait_for()
        box.press("Enter")
        choice = page.locator(".chart-choice")
        choice.get_by_text(key, exact=True).wait_for()
        detail = choice.inner_text()
        assert "higher in B than A" in detail and conclusion in detail
        assert format(float(results[key]["BH adjusted p"]), ".5g") in detail
    box.fill("Was protein 1 significant?")
    page.get_by_title("Choose a saved result", exact=True).wait_for()
    box.press("Enter")
    page.get_by_text("No unique match for", exact=False).wait_for()
    assert not page.locator(".result-item").count()
    assert len(posts) == 1


@pytest.mark.django_db(transaction=True)
def test_public_expression_revision_against_limma(chat, tmp_path):
    """Exercise a full public expression matrix through chat, including a verified revision."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Install R, Bioconductor ALL and limma for this numerical check")
    run = subprocess.run(["Rscript", "--vanilla", "benchmarks/expression_public.R", str(tmp_path)])
    if run.returncode == 77:
        pytest.skip("This reference test requires the ALL and limma packages")
    run.check_returncode()
    reference = {
        row["feature"]: row
        for row in csv.DictReader(
            (tmp_path / "reference.tsv").read_text().splitlines(), delimiter="\t"
        )
    }
    assert len(reference) == 12625
    page, posts = chat
    page.set_default_timeout(20000)
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Make a volcano plot for BCR_ABL vs ALL1_AF4")
    page.get_by_label("Choose a skill table").set_input_files(tmp_path / "matrix.tsv")
    page.get_by_text("10 reference · 37 comparison", exact=False).wait_for()
    assert page.get_by_placeholder("Reference", exact=True).input_value() == "ALL1_AF4"
    assert page.get_by_placeholder("Comparison", exact=True).input_value() == "BCR_ABL"

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    page.get_by_text("I checked independent", exact=False).click()
    click("Analyze expression")
    results = list(csv.DictReader(download(page, "All results CSV").splitlines()))
    assert len(results) == len(reference)
    for row in results:
        expected = reference[row["Gene"]]
        for field, key in [("log2FC", "effect"), ("Raw P", "p"), ("Adjusted P", "bh")]:
            assert float(row[field]) == pytest.approx(float(expected[key]), rel=1e-6, abs=1e-12)
    # Preserve an investigator's chosen probe even far outside the leading set.
    focus = results[1000]["Gene"]
    page.get_by_role("searchbox", name="Search genes").fill(focus)
    click(focus)
    assert "12625 features tested" in download(page, "Volcano SVG")
    assert not posts
    click("Save chart and settings")
    page.get_by_text("Saved in chat · No model call", exact=True).wait_for()
    box.fill("Tighten the FDR to 1% and redraw the plot")
    box.press("Enter")
    click("Use table from this tab")
    click("Verify and preview change")
    click("Save revision to chat")
    page.get_by_text("Saved in chat · No model call", exact=True).nth(1).wait_for()
    page.reload()
    page.get_by_text("129 of 12625 tested features", exact=False).nth(1).wait_for()
    assert len(posts) == 2 and posts[1]["replayOf"]
    for post, alpha in zip(posts, [0.05, 0.01], strict=True):
        fig = post["attachment"]["figure"]
        assert fig["alpha"] == alpha and fig["overview"]["tested"] == len(reference)
        assert "matrix.tsv" not in json.dumps(post["attachment"])
        assert fig["genes"][fig["initial"]]["name"] == focus
        bins = fig["overview"]["bins"]
        assert len(fig["genes"]) + sum(sum(b[1:]) for b in bins) == len(reference)
        for sign, slot in [(-1, 2), (1, 3)]:
            total = sum(b[slot] for b in bins) + sum(
                g["adjusted"] <= alpha and sign * g["effect"] >= 1 for g in fig["genes"]
            )
            assert total == sum(
                float(r["bh"]) <= alpha and sign * float(r["effect"]) >= 1
                for r in reference.values()
            )
    exact = {gene["name"] for gene in posts[-1]["attachment"]["figure"]["genes"]}
    omitted = next(name for name in reference if name not in exact and name[0].isalnum())
    box.fill(f"What is the adjusted p-value for probe {omitted}?")
    page.get_by_title("Choose a saved result", exact=True).wait_for()
    box.press("Enter")
    page.get_by_text("Binned tests have no saved identifiers.", exact=False).wait_for()
    lookup = page.locator(".thread-results details").filter(has_text="Search full table · Result 2")
    lookup.locator("summary").click()
    original = lookup.get_by_label("Original table")
    original.set_input_files(tmp_path / "reference.tsv")
    lookup.get_by_text("File fingerprint differs", exact=False).wait_for()
    original.set_input_files(tmp_path / "matrix.tsv")
    lookup.get_by_role("button", name=f"Verify and find {omitted}", exact=True).click()
    lookup.get_by_text("Verified against the saved calculation", exact=False).wait_for()
    click("Show on full volcano plot")
    page.get_by_role("heading", name=omitted, exact=True).wait_for()
    click("Close analysis")
    box.fill("Prepare a report with methods and figures from my analyses.")
    page.get_by_title("Preview report from saved results").wait_for()
    box.press("Enter")
    page.get_by_role("region", name="Report preview").locator(".sr-paper svg").first.wait_for()
    html = download(page, "HTML")
    assert "12625 tests" in html and "Remaining tests binned" in html and "129 exact points" in html
    assert len(posts) == 2


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "chat",
    [
        "offline",
        pytest.param(
            "live",
            marks=pytest.mark.skipif(
                os.environ.get("SOLVIO_TEST_LIVE_PATHWAYS") != "1",
                reason="live PubMed and cloud model",
            ),
        ),
    ],
    indirect=True,
)
def test_expression_pathway_investigation(chat, monkeypatch, tmp_path, request, settings):
    """Generated measurements and optional live literature. Real installed human pathway library."""
    import shutil
    import subprocess

    from solvio import genomic_evidence, investigation_report
    from solvio.catalog import routes

    page, posts = chat
    live = request.node.callspec.params["chat"] == "live"
    if live:
        settings.API_KEY = os.environ.get("ANTHROPIC_API_KEY", settings.API_KEY)
        target = routes()["default"]
        assert target.cloud and target.model == "claude-haiku-5-5"
        assert target.base_url == "https://api.anthropic.com/v1" and bool(target.api_key)
    lookups, synthesis = [], []
    library, sets = genomic_evidence.reference("pathways")
    members = next(ids for _, code, ids in sets if code == "R-HSA-70171")
    background = sorted(set.union(set(), *(ids for _, _, ids in sets)) - members)[:2400]
    genes = sorted(members) + background + ["unmatched_probe"]
    matrix = tmp_path / "example.tsv"
    with matrix.open("w") as f:
        f.write("gene\tCase_1\tControl_1\tCase_2\tControl_2\tCase_3\tControl_3\n")
        for i, gene in enumerate(genes):
            d = (-2 if i % 2 else 2) if gene in members else 0
            f.write(f"{gene}\t{5 + d}\t5\t{5.1 + d}\t5.1\t{4.9 + d}\t4.9\n")

    async def records(kind, terms, **kwargs):
        assert kind == "PubMed"
        lookups.append(terms)
        return [{"kind": kind, "count": 1, "query": " AND ".join(terms)}], [
            {
                "kind": kind,
                "key": "PMID 1234",
                "detail": "Example journal · 2024",
                "title": "Example study of glycolysis in muscle",
                "excerpt": "METHODS: Glycolysis in muscle was assessed in a small cohort. RESULTS: The association was uncertain.",
                "url": "https://pubmed.ncbi.nlm.nih.gov/1234/",
            }
        ]

    async def follow(system, messages, **kwargs):
        assert "savedObservation" not in str(messages)
        yield (
            '{"action":"search","basis":1,"gap":"population","concept":"small cohort"}'
            if len(lookups) == 1
            else '{"action":"finish"}'
        )

    async def answer(system, messages, **kwargs):
        assert "over-representation" in system
        synthesis.append(json.loads(messages[0]["content"]))
        yield "Glycolysis in muscle was assessed in a small cohort {{source 1}}."

    async def checks(*args):
        return [], ""

    if not live:
        monkeypatch.setattr("solvio.evidence.retrieve", records)
        monkeypatch.setattr("solvio.agent.generate", answer)
        monkeypatch.setattr("solvio.orchestrator.generate", follow)
        monkeypatch.setattr("solvio.agent.assess", checks)

    def guard(route):
        data = route.request.post_data_json
        if not data.get("evidencePlan"):
            assert data["findingRef"]["pathway"] and not data.get("attachment")
        posts.append(data)
        route.continue_()

    page.route("**/api/chat", guard)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    goal = "Make a volcano plot for Case vs Control in my TSV, run pathway enrichment and compare with published studies."
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(goal)
    button("Preview plan").wait_for()
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(matrix)
    page.get_by_text("3 reference · 3 comparison", exact=False).wait_for()
    page.get_by_text("I checked independent", exact=False).click()
    button("Analyze expression").click()
    csv_text = download(page, "All pathways CSV")
    rows = list(csv.DictReader(csv_text.splitlines()))
    assert len(rows) == library["count"]
    pathway = "R-HSA-70171 · Glycolysis"
    assert pathway in [r["Set"] for r in rows[:8]]
    if shutil.which("Rscript"):
        (tmp_path / "pathways.csv").write_text(csv_text)
        subprocess.run(
            ["Rscript", "--vanilla", "benchmarks/check_pathways.R", str(tmp_path)], check=True
        )
    assert not posts
    button("Save chart and settings").click()
    page.get_by_label("Expression finding").wait_for()
    figure = posts[0]["attachment"]["figure"]
    assert figure["overview"]["tested"] == len(genes)
    assert figure["pathways"]["background"] == len(genes) - 1
    assert figure["pathways"]["hits"] == len(members)
    assert "example.tsv" not in str(posts)
    page.reload()
    page.get_by_label("Expression finding").select_option(label=pathway)
    assert page.get_by_label("Fixed topic").input_value() == "Glycolysis"
    page.get_by_label("Initial search term").fill("muscle")
    if live:
        page.get_by_label("Study context for the model").fill(
            "Simulated measurements for software testing. Assess published muscle studies separately. No biological inference from the simulated data."
        )
        page.get_by_label("Search limit").select_option("2")
    button("Review investigation").click()
    approve = button("Approve investigation")
    approve.wait_for()
    assert not lookups and not synthesis
    approve.click()
    combined = button("Report with pathways and published evidence")
    combined.wait_for(timeout=240000 if live else 15000)
    if live:
        response = page.request.get(
            page.url.split("#")[0] + "api/conversations/" + page.url.split("#")[1]
        )
        turn = response.json()["turns"][-1]
        print(
            turn["status"],
            turn["notice"],
            [s["key"] for s in turn["sources"]],
            turn["answer"][:800],
        )
        assert turn["status"] == "complete" and turn["sources"]
        page.locator(".markdown .cite").first.wait_for()
    else:
        assert lookups == [["Glycolysis", "muscle"], ["Glycolysis", "muscle", "small cohort"]]
        assert synthesis[0]["savedObservation"]["label"] == pathway
        assert "unmatched_probe" not in str(synthesis)
    with page.expect_response("**/api/runs/*/report?analysis=*") as response:
        combined.click()
    report = response.value.json()
    assert "Glycolysis" in report["markdown"] and "PMID " in report["markdown"]
    assert "Pathway selected for literature comparison" in report["markdown"]
    assert library["sha256"] in report["markdown"]
    assert "figure" not in report["replay"]["snapshot"]["analyses"][0]
    with page.expect_response("**/api/runs/*/report?analysis=*") as response:
        page.locator(".investigation-data select").first.select_option("figure")
    report = response.value.json()
    assert investigation_report.render(report["replay"]["snapshot"])[0] == report["markdown"]
    assert "Leading overlaps" in report["markdown"]
    assert "Glycolysis" in download(page, "HTML")


@pytest.mark.django_db(transaction=True)
def test_expression_pathway_from_imported_results(chat):
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Which pathways are enriched in my gene expression results and how do they compare with the literature?"
    )
    page.get_by_role("button", name="Preview plan", exact=True).wait_for()
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="results.tsv",
            mimeType="text/tab-separated-values",
            buffer=(
                "gene\tlogFC\tP.Value\nGAPDH\t2\t0.0001\nALDOA\t-2\t0.0002\n"
                + "".join(
                    f"{name}\t0.1\t0.7\n"
                    for name in "ENO1 TP53 RPL5 ACTB EGFR AKT1 MYC SRC ESR1 CASP3".split()
                )
            ).encode(),
        )
    )
    page.get_by_placeholder("Reference", exact=True).fill("Control")
    page.get_by_placeholder("Comparison", exact=True).fill("Case")
    page.get_by_text("I checked the contrast direction", exact=False).click()
    page.get_by_role("button", name="Review volcano plot").click()
    page.locator(".expression-pathways").get_by_text(
        "2 of 2 cutoff hits matched", exact=False
    ).wait_for()
    assert not posts


def save_volcano(chat):
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    box.fill("Make a volcano plot for Case vs Control")
    table = dict(
        name="contrast.tsv",
        mimeType="text/tab-separated-values",
        buffer=(
            "gene\tCase_1\tCase_2\tCase_3\tControl_1\tControl_2\tControl_3\n"
            + "".join(
                f"{gene}\t{8 if i < 3 else 5}\t{8.1 if i < 3 else 5.1}\t{7.9 if i < 3 else 4.9}\t5\t5.1\t4.9\n"
                for i, gene in enumerate(
                    "GAPDH ALDOA ENO1 TP53 RPL5 ACTB EGFR AKT1 MYC SRC ESR1 CASP3".split()
                )
            )
        ).encode(),
    )
    page.get_by_label("Choose a skill table").set_input_files(table)
    page.get_by_text("I checked independent", exact=False).click()
    click("Analyze expression")
    click("Save chart and settings")
    page.get_by_text("Saved in chat · No model call", exact=True).wait_for()
    assert "pathways" not in posts[0]["attachment"]["figure"]
    return box, click, table


@pytest.mark.django_db(transaction=True)
def test_add_pathways_to_saved_expression_in_chat(chat):
    page, posts = chat
    box, click, table = save_volcano(chat)
    box.fill("Run pathway enrichment on this result.")
    box.press("Enter")
    click("Use table from this tab")
    click("Verify and preview change")
    page.locator(".revision-dialog .expression-pathways").wait_for()
    click("Save revision to chat")
    page.get_by_text("Saved in chat · No model call", exact=True).nth(1).wait_for()
    assert posts[1]["attachment"]["figure"]["pathways"]["hits"] == 3
    page.reload()
    box.fill("Set the log2 fold change cutoff to 4")
    box.press("Enter")
    page.locator(".revision-dialog").get_by_label("Original table").set_input_files(table)
    click("Verify and preview change")
    page.get_by_text("Pathway results omitted", exact=False).wait_for()
    assert not page.locator(".revision-dialog .expression-pathways").count()
    click("Save revision to chat")
    page.get_by_text("Saved in chat · No model call", exact=True).nth(2).wait_for()
    assert "pathways" not in posts[2]["attachment"]["figure"]
    assert len(posts) == 3


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "chat",
    [
        "offline",
        pytest.param(
            "live",
            marks=pytest.mark.skipif(
                os.environ.get("SOLVIO_TEST_LIVE_COHORTS") != "1",
                reason="live PubMed and cloud model",
            ),
        ),
    ],
    indirect=True,
)
def test_public_expression_cohorts(chat, monkeypatch, request, settings):
    """Use the two pinned archives prepared by benchmarks/expression_cohorts.R."""
    from pathlib import Path

    from solvio import investigation_report
    from solvio.catalog import routes

    if not os.environ.get("SOLVIO_TEST_COHORTS"):
        pytest.skip("Prepare public expression cohorts first")
    folder = Path(os.environ["SOLVIO_TEST_COHORTS"])
    page, posts = chat
    live = request.node.callspec.params["chat"] == "live"
    lookups, synthesis = [], []
    extra = [
        (
            "We enrolled 32 patients in a prospective breast cancer cohort.",
            "Cornified envelope formation was upregulated.",
        ),
        (
            "We examined breast cancer cell lines in vitro.",
            "Cornified envelope formation was downregulated.",
        ),
    ]

    measured = "In cases versus controls, keratinization was enriched (NES = 1.83, FDR = 0.031)."
    archive_queries = []

    async def archive(self):
        archive_queries.append(self.query)

        def table(score, group):
            return f"""<table-wrap><label>Table 2</label><caption><title>Enrichment in {group}</title></caption>
            <table><thead><tr><th>Gene set</th><th>NES</th><th>NOM p-val</th><th>FDR q-val</th></tr></thead>
            <tbody><tr><td>REACTOME_KERATINIZATION</td><td>{score}</td><td>0.002</td><td>0.056</td></tr></tbody>
            </table></table-wrap>"""

        return f"""<pmc-articleset><article article-type="research-article">
            <front><article-meta><article-id pub-id-type="pmid">1234</article-id>
            <article-id pub-id-type="pmcid">PMC300</article-id></article-meta></front>
            <body><sec><title>Methods</title><p>We enrolled patients in a prospective cohort.</p></sec>
            <sec><title>Results</title><p>{measured}</p>
            <p>Keratinization was upregulated in cases versus healthy controls.</p>
            <p>Keratinization was downregulated in cases compared with treated controls.</p>
            {table("1.37", "first sample")}</sec></body></article>
            <article article-type="research-article"><front><article-meta>
            <article-id pub-id-type="pmid">1235</article-id>
            <article-id pub-id-type="pmcid">PMC301</article-id></article-meta></front>
            <body><sec><title>Results</title>{table("−1.21", "second sample")}</sec></body>
            </article></pmc-articleset>""".encode()

    async def records(kind, terms, **kwargs):
        assert kind == "PubMed"
        lookups.append(terms)
        # Lack of new evidence in the first two reads must not skip the third.
        papers = (
            []
            if len(lookups) < 3
            else [
                {
                    "kind": kind,
                    "key": "PMID 1234",
                    "url": "https://pubmed.ncbi.nlm.nih.gov/1234/",
                    "pmcid": "PMC300",
                    "title": "Example study of keratinization in breast cancer",
                    "detail": "Example journal · 2024",
                    "excerpt": "Keratinization was measured in a breast cancer cohort. The association was uncertain.",
                }
            ]
        )
        if terms[0] == "cornified envelope":
            assert kwargs["optional"] == "" and kwargs["prior"] == {"PMID 1234"}
            papers = [
                dict(
                    papers[0],
                    key=f"PMID {n}",
                    pmcid="PMC301" if n == 1235 else None,
                    title=f"Example comparison {n}",
                    url=f"https://pubmed.ncbi.nlm.nih.gov/{n}/",
                    excerpt=f"METHODS: {method} RESULTS: {result}",
                )
                for n, (method, result) in enumerate(extra, 1235)
            ]
        return [{"kind": kind, "count": len(papers), "query": " AND ".join(terms)}], papers

    async def answer(system, messages, **kwargs):
        synthesis.append(json.loads(messages[-1]["content"]))
        if synthesis[-1]["mode"] == "chat":
            yield "The selected score is negative [1]. Check the other contrast [2]."
            return
        yield "Keratinization was measured in a breast cancer cohort {{source 1}}."
        if any(s.get("pathwayFollowup") for s in synthesis[-1]["searches"]):
            for i, (_, result) in enumerate(extra, 2):
                yield "\n\n" + result[:-1] + " {{source " + str(i) + "}}."
            yield "\n\nKeratinization was enriched in cases versus controls {{source 5}}."

    async def checks(turn, *args):
        if turn.plan.get("findingRef", {}).get("cohort"):
            return [
                dict(
                    claim=line,
                    source=5 if i == 4 else i,
                    verdict="support",
                    quote=quote,
                )
                for i, (line, quote) in enumerate(
                    zip(
                        turn.answer.split("\n\n"),
                        [
                            "Keratinization was measured in a breast cancer cohort.",
                            *(r for _, r in extra),
                            measured,
                        ],
                        strict=True,
                    ),
                    1,
                )
            ], ""
        return [], ""

    if live:
        settings.API_KEY = os.environ.get("ANTHROPIC_API_KEY", settings.API_KEY)
        target = routes()["default"]
        assert target.cloud and target.model == "claude-haiku-5-5"
        assert target.base_url == "https://api.anthropic.com/v1" and target.api_key
    else:
        monkeypatch.setattr("solvio.evidence.retrieve", records)
        monkeypatch.setattr("solvio.search_http.PublicSearch.archive_xml", archive)
        monkeypatch.setattr("solvio.agent.generate", answer)
        monkeypatch.setattr("solvio.agent.assess", checks)

    def capture(route):
        data = route.request.post_data_json
        posts.append(data)
        assert (
            data.get("evidencePlan")
            or data.get("findingRef", {}).get("additional") == [1, 2]
            or data.get("findingRef", {}).get("cohort")
            or data.get("publishedPoint")
        )
        route.continue_()

    page.route("**/api/chat", capture)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    box = page.get_by_role("textbox", name="Ask Solvio")
    for number, name in enumerate(["TRANSBIG", "VDX"]):
        if number:
            button("Analyze another cohort").click()
        else:
            box.fill(
                "Which pathways are enriched in my gene expression results and how do they compare with the literature?"
            )
            button("Preview plan").wait_for()
            box.press("Enter")
        page.get_by_label("Planned analysis table").set_input_files(folder / (name + ".tsv"))
        page.get_by_placeholder("Reference", exact=True).fill("ER 0")
        page.get_by_placeholder("Comparison", exact=True).fill("ER 1")
        page.get_by_text("I checked the contrast direction", exact=False).click()
        button("Review volcano plot").click()
        with page.expect_download() as exported:
            page.get_by_role("region", name="Expression pathway analysis").get_by_role(
                "button", name="Download pathway SVG"
            ).click()
        svg = exported.value.path().read_text(encoding="utf-8-sig")
        assert 'width="175mm"' in svg and name not in svg
        raw = download(page, "All pathways CSV")
        ref = {
            r["name"]: r
            for r in csv.DictReader(
                (folder / (name + "-reference.tsv")).read_text().splitlines(), delimiter="\t"
            )
        }
        rows = list(csv.DictReader(raw.splitlines()))
        assert len(rows) == len(ref) == 2841
        for r in rows:
            expected = ref.pop(r["Set"])
            assert int(r["Mapped size"]) == int(expected["size"])
            assert int(r["Overlap"]) == int(expected["overlap"])
            for field, key in [("Upper tail p", "p"), ("BH adjusted p", "q")]:
                assert float(r[field]) == pytest.approx(float(expected[key]), rel=1e-7, abs=0)
        if output := os.environ.get("SOLVIO_TEST_COHORT_EXPORTS"):
            Path(output).mkdir(parents=True, exist_ok=True)
            (Path(output) / f"{name}-pathways.svg").write_text(svg)
            (Path(output) / f"{name}-pathways.csv").write_text(raw)
        button("Save chart and settings").click()
        page.get_by_text("Saved in chat · No model call", exact=True).nth(number).wait_for()
        assert posts[-1]["attachment"]["figure"]["pathways"]["background"] == 7960
    button("Use selected pathway only").wait_for()
    page.get_by_label("Shared condition or tissue").fill("breast cancer")
    button("Review investigation").last.click()
    button("Approve investigation").wait_for()
    assert not lookups
    button("Approve investigation").click()
    report_button = button("Report with pathways and published evidence")
    report_button.wait_for(timeout=240000 if live else 16000)
    if not live:
        assert lookups == [[r["Set"].split(" · ")[1], "breast cancer"] for r in rows[:3]]
        comparisons = synthesis[0]["pathwayComparisons"]
        assert len(comparisons) == 3
        assert "studyMap" not in comparisons[0] and "studyMap" not in comparisons[1]
        assert comparisons[2]["studyMap"]["papers"][0]["number"] == 1
    report_button.click()
    controls = page.locator(".investigation-data select").filter(
        has=page.locator('option[value="figure"]')
    )
    for i in range(2):
        with page.expect_response("**/api/runs/*/report?analysis=*") as response:
            controls.nth(i).select_option("figure")
        report = response.value.json()
    text = report["markdown"]
    assert "Pathways across saved contrasts" in text and "Outside saved rows" in text
    assert "Evidence by pathway" in text and "Keratinization" in text
    assert investigation_report.render(report["replay"]["snapshot"])[0] == text
    assert "PMID " in text
    html = download(page, "HTML")
    assert html.count('aria-label="Reactome pathway enrichment"') == 2
    plots = page.locator('.investigation-plot svg[aria-label="Reactome pathway enrichment"]')
    assert plots.count() == 2
    for svg in plots.all():
        assert svg.evaluate("""svg => Array.from(svg.querySelectorAll('text')).every(t => {
            const b=t.getBoundingClientRect(), frame=svg.getBoundingClientRect()
            return b.left>=frame.left && b.right<=frame.right &&
              b.top>=frame.top && b.bottom<=frame.bottom
        })""")
    if live:
        research = report["replay"]["snapshot"]["rounds"][0]
        print(len(research["sources"]), research["answer"][:1200])

    submitted = len(posts)
    originals = page.get_by_label("Original expression tables")
    originals.set_input_files(folder / "VDX-reference.tsv")
    page.get_by_text("File fingerprint does not match", exact=False).wait_for()
    assert not button("HTML with full comparison").count()
    originals.set_input_files([folder / "TRANSBIG.tsv", folder / "VDX.tsv"])
    panel = page.get_by_role("region", name="Compare full expression tables")
    panel.get_by_text("1 of 2792 pathways", exact=False).wait_for()
    assert "202 in the same direction and 0 in mixed directions" in panel.inner_text()
    panel.get_by_label("Filter comparison").fill("keratinization")
    assert "5/82" in panel.locator("tbody").inner_text()
    panel.get_by_role("button", name="View 11 gene hits · 5 shared", exact=True).click()
    panel.get_by_text("Genes passing both cutoffs", exact=False).wait_for()
    assert "log₂ fold change" in panel.locator("caption").inner_text()
    button("Back to pathways").click()
    assert "5/82" in panel.locator("tbody").inner_text()
    paths = download(page, "Pathways by cohort CSV")
    panel.get_by_label("Comparison rows").select_option("shared")
    panel.get_by_text("1–8 of 202", exact=True).wait_for()
    genes = download(page, "Genes by cohort CSV")
    svg = download(page, "Gene effects SVG")
    assert 'width="175mm"' in svg and "202 shared hits" in svg
    full = download(page, "HTML with full comparison")
    assert report["replay"]["sha256"] in full and "Full expression comparison" in full
    assert "Full expression comparison" not in html and "PMID " in full
    assert 'aria-label="Gene effects across cohorts"' in full
    assert "VDX.tsv" not in full and "TRANSBIG.tsv" not in full
    check_expression_exports(folder, paths, genes)
    button("Clear local comparison").click()
    assert not button("Genes by cohort CSV").count()
    page.get_by_role("dialog").get_by_title("Close", exact=True).click()
    box.fill("Investigate disagreements across my expression cohorts using published evidence")
    page.get_by_title("Compare saved cohorts").wait_for()
    box.press("Enter")
    page.get_by_role("region", name="Report preview").get_by_label(
        "Original expression tables"
    ).wait_for()
    button("Close preview").click()
    button("Compare 2 expression cohorts").click()
    originals.wait_for()
    originals.set_input_files(folder / "VDX.tsv")
    panel.get_by_text("VDX.tsv verified", exact=False).wait_for()
    originals.set_input_files(folder / "TRANSBIG.tsv")
    panel.get_by_text("1 of 2792 pathways", exact=False).wait_for()
    pure = download(page, "HTML with full comparison")
    assert "Full expression comparison" in pure and "PMID " not in pure
    assert "1 of 2792 pathways" in pure
    if output := os.environ.get("SOLVIO_TEST_COHORT_EXPORTS"):
        # Save all exports from the same report so the cohort labels agree.
        (Path(output) / "expression-comparison.html").write_text(pure)
        for filename, label in [
            ("cohort-pathways.csv", "Pathways by cohort CSV"),
            ("cohort-genes.csv", "Genes by cohort CSV"),
            ("cohort-effects.svg", "Gene effects SVG"),
        ]:
            (Path(output) / filename).write_text(download(page, label))
    assert len(posts) == submitted
    if live and os.environ.get("SOLVIO_TEST_COHORT_DISCUSSION") != "1":
        return
    proposals = page.get_by_role("region", name="Investigate cohort differences")
    assert "Different threshold calls" in proposals.inner_text()
    assert "Shared enrichment" in proposals.inner_text()
    proposals.get_by_label("Public condition or tissue").fill("breast cancer")
    before = len(lookups)
    button("Review cohort investigation").click()
    button("Approve investigation").wait_for()
    assert len(lookups) == before
    page.get_by_text("Possible follow-up queries").wait_for()
    assert posts[-1]["discovery"].get("pathwayFullText") and not archive_queries
    page.get_by_text("linked article IDs", exact=False).wait_for()
    brief = posts[-1]["findingRef"]["cohort"]
    assert len(brief["inputs"]) == 2 and len(brief["topics"]) == 3
    assert brief["mixed"] == 0 and brief["shared"] == 202
    assert not any(t in json.dumps(brief) for t in ["TFF1", "VDX", "TRANSBIG", "ER 1"])
    button("Approve investigation").click()
    discussion = page.get_by_role("region", name="Cross-cohort results and discussion")
    discussion.wait_for(timeout=240000 if live else 30000)
    assert "202 passed" in discussion.inner_text()
    assert "separate test" in discussion.inner_text()
    if live:
        print(discussion.inner_text()[:1800])
    else:
        assert archive_queries == ["PMC301,PMC300"]
        assert synthesis[-1]["searches"][-1]["archiveLinks"] == [
            {"abstract": 2, "article": 4},
            {"abstract": 1, "article": 5},
        ]
        figure = discussion.get_by_role(
            "region", name="Published comparison · REACTOME_KERATINIZATION"
        )
        figure.locator("svg").get_by_role("button", name="PMID 1234 ·").click()
        assert "first sample" in figure.inner_text()
        figure.locator("svg").get_by_role("button", name="PMID 1235 ·").press("Enter")
        assert "Inspect PMID 1235" in figure.inner_text() and "second sample" in figure.inner_text()
        assert "NES −1.21" in figure.inner_text()
        with page.expect_download() as svg_export:
            figure.get_by_role("button", name="Save SVG").click()
        chart = svg_export.value.path().read_text()
        assert "PMID 1234" in chart and "PMID 1235" in chart and "−1.21" in chart
        assert "data-highlight" not in chart and "No pooling" in chart
        if output := os.environ.get("SOLVIO_TEST_COHORT_EXPORTS"):
            figure.screenshot(path=str(Path(output) / "published-comparison.png"))
            (Path(output) / "published-comparison.svg").write_text(chart)

        assert "NES 1.83 · FDR = 0.031 · PMC 5" in discussion.inner_text()
        discussion.get_by_text("Check reference groups · Opposing wording in PMC 5").click()
        assert "compared with treated controls" in discussion.inner_text()
        discussion.get_by_text("NES 1.83", exact=False).click()
        assert measured in discussion.inner_text()
        assert len(lookups) == before + 4
        assert lookups[-1] == ["cornified envelope", "breast cancer"]
        assert "added 2 checked process references" in discussion.inner_text()
        assert "both upregulation and downregulation" in discussion.inner_text()
        discussion.get_by_text("Compare populations and designs · 2").click()
        assert all(method in discussion.inner_text() for method, _ in extra)
        assert [q[0] for q in lookups[before:-1]] == [
            "Formation of the cornified envelope",
            "Metal sequestration by antimicrobial proteins",
            "Keratinization",
        ]
        assert "ER 1" in synthesis[-1]["savedObservation"]["detail"]
        assert "TFF1" not in str(synthesis[-1]) and "VDX" not in str(synthesis[-1])
        assert "PubMed 1" in discussion.inner_text()
        assert "Only one checked record" in discussion.inner_text()
        assert "No checked statement and cited passage" in discussion.inner_text()
        assert (
            "cornified envelope formation" in synthesis[-1]["cohortContrasts"][0]["alternateNames"]
        )
    page.reload()
    discussion.wait_for()
    with page.expect_response("**/api/runs/*/report?analysis=*") as response:
        button("Report with pathways and published evidence").last.click()
    saved = response.value.json()
    assert "## Results" in saved["markdown"] and "## Discussion" in saved["markdown"]
    assert "Only some cohorts met the enrichment cutoff" in saved["markdown"]
    if not live:
        assert "Only one checked record" in saved["markdown"]
        assert (
            "NES 1.83 · FDR = 0.031" in saved["markdown"]
            and investigation_report.md(measured) in saved["markdown"]
        )
        assert "PMC300" in saved["markdown"]
        assert "Published table rows" in saved["markdown"] and "NES −1.21" in saved["markdown"]
        assert "FDR 0.056" in saved["markdown"] and "second sample" in saved["markdown"]
        assert "Check reference groups" in saved["markdown"]
        assert "compared with treated controls" in saved["markdown"]
        assert "added 2 checked process references" in saved["markdown"]
        assert all(method in saved["markdown"] for method, _ in extra)
    assert len(saved["replay"]["snapshot"]["analyses"]) == 2
    assert investigation_report.render(saved["replay"]["snapshot"])[0] == saved["markdown"]
    if not live:
        page.keyboard.press("Escape")
        question = "How does this score compare with the other study?"
        box.fill(question)
        figure.locator("svg").get_by_role("button", name="PMID 1235 ·").click()
        ask = figure.get_by_role("button", name="Ask about this point")
        ask.click()
        assert box.input_value() == question
        page.get_by_title("Remove published point").click()
        count = len(lookups)
        ask.click()
        box.press("Enter")
        page.get_by_text("The selected score is negative", exact=False).first.wait_for(
            timeout=10000
        )
        assert posts[-1]["publishedPoint"] and posts[-1]["analysisRef"]
        assert not posts[-1].get("attachment") and not posts[-1]["tools"]
        assert len(lookups) == count
        assert "−1.21" in synthesis[-1]["attachment"]["text"]
        assert [r["key"] for r in synthesis[-1]["records"]] == ["PMC301", "PMC300"]
        assert "1.37" in synthesis[-1]["records"][1]["excerpt"]
        page.reload()
        back = page.get_by_role("button", name="Published comparison · PMID 1235").first
        back.wait_for(timeout=8000)
        figure.locator("svg").get_by_role("button", name="PMID 1234 ·").click()
        back.click()
        assert "second sample" in figure.inner_text()
    if live and (output := os.environ.get("SOLVIO_TEST_COHORT_EXPORTS")):
        (Path(output) / "cohort-investigation.html").write_text(download(page, "HTML"))
        for search in saved["replay"]["snapshot"]["rounds"][0]["searches"]:
            if "archiveLinks" in search:
                print(
                    "Linked articles",
                    search["query"],
                    search["archiveLinks"],
                    search.get("failure"),
                )
        print(
            "Screening outcomes",
            [s.get("abstractScreen") for s in saved["replay"]["snapshot"]["rounds"][0]["searches"]],
        )


def check_expression_exports(folder, paths, genes):
    by_set = {r["Pathway"]: r for r in csv.DictReader(paths.splitlines())}
    by_gene = {r["Gene"]: r for r in csv.DictReader(genes.splitlines())}
    assert len(by_set) == 2841 and len(by_gene) == 12685
    for label, name in [("A1 ", "VDX"), ("A2 ", "TRANSBIG")]:
        with (folder / f"{name}-reference.tsv").open() as f:
            for row in csv.DictReader(f, delimiter="\t"):
                item = by_set[row["name"]]
                assert item[label + "Mapped size"] == row["size"]
                assert item[label + "Overlap"] == row["overlap"]
                for col, key in [("Upper tail p", "p"), ("BH adjusted p", "q")]:
                    assert float(item[label + col]) == pytest.approx(
                        float(row[key]), rel=1e-7, abs=0
                    )
        with (folder / f"{name}-genes.tsv").open() as f:
            for row in csv.DictReader(f, delimiter="\t"):
                item = by_gene[row["gene"]]
                assert item[label + "Call"] == row["call"]
                for col, key in [("log2 FC", "logFC"), ("Adjusted p", "adjusted")]:
                    assert float(item[label + col]) == pytest.approx(
                        float(row[key]), rel=1e-7, abs=0
                    )
    with (folder / "cohort-overlaps.tsv").open() as f:
        for row in csv.DictReader(f, delimiter="\t"):
            item = by_set[row["name"]]
            assert item["Hits in any"] == row["any_hits"]
            assert item["Hits in all"] == row["shared_hits"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("grouped", [True, False])
def test_measurement_study_in_chat(chat, grouped, tmp_path, monkeypatch):
    import shutil
    import subprocess

    page, posts = chat
    calls = []
    page.on("request", lambda req: calls.append(req.url) if "/analysis/plan" in req.url else None)
    prompt = (
        "Does CRP differ by arm in my CSV? Include a plot and a reproducible report."
        if grouped
        else "Is CRP associated with age in my CSV? Make a figure and report."
    )
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(prompt)
    box.press("Enter")
    csv_file = dict(
        name="private.csv",
        mimeType="text/csv",
        buffer=(
            b"participant_id,arm,CRP,age\nsecret1,A,2,7\nsecret2,A,4,4\nsecret3,A,5,4\n"
            b"secret4,B,6,1\nsecret5,B,9,9\nsecret6,B,11,6\nsecret7,B,17,10\n"
            b"secret8,B,NA,8\nsecret9,,12,NA\n"
        ),
    )
    page.get_by_role("button", name="Review settings", exact=True).click()
    page.get_by_label("Planned analysis table").set_input_files(csv_file)

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    click("Confirm independent rows and run" if grouped else "Run analysis")
    page.locator(".chat-figure svg").first.wait_for()
    html = download(page, "Study report HTML")
    script = download(page, "Reproduce in R")
    assert "<svg" in html and "7 of 9 rows analyzed" in html
    assert "private.csv" not in html and "secret1" not in html
    assert ("p = 0.0491064" if grouped else "Spearman ρ = 0.450469") in html
    assert not calls and not posts
    if shutil.which("Rscript"):
        (tmp_path / "study.R").write_text(script)
        (tmp_path / "private.csv").write_bytes(csv_file["buffer"])
        output = subprocess.check_output(
            ["Rscript", "--vanilla", "study.R", "private.csv"], text=True, cwd=tmp_path
        )
        assert ("0.04911" if grouped else "0.4504687") in output
    click("Save chart and settings")
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    assert len(posts) == 1 and "secret1" not in json.dumps(posts)
    attachment = posts[0]["attachment"]
    assert attachment["run"]["settings"]["method"] == ("welch" if grouped else "correlation")
    assert attachment["figure"]["kind"] == ("grouped" if grouped else "scatter")
    page.reload()
    click("Reproduce analysis")
    page.get_by_label("Original table").set_input_files(csv_file)
    click("Recalculate in browser")
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()
    click("Open full analysis")
    region = page.get_by_role("region", name="Study analysis")
    with page.expect_download() as exported:
        region.get_by_role("button", name="Reproduce in R").click()
    assert exported.value.path().read_text(encoding="utf-8-sig") == script
    assert len(posts) == 1 and not calls
    if grouped:
        assert attachment["figure"]["welch"]["lower"] > 0
        page.reload()
        check_interval_reply(
            page,
            posts,
            monkeypatch,
            "What do these results mean?",
            "For B − A, the interval lies above 0",
        )


def check_interval_reply(page, posts, monkeypatch, question, expected):
    box = page.get_by_role("textbox", name="Ask Solvio")

    async def invented(*args, **kwargs):
        yield '{"claims":{"1":"below"},"summary":"Invented claim"}'

    monkeypatch.setattr("solvio.agent.generate", invented)

    def allow(route):
        data = route.request.post_data_json
        posts.append(data)
        return route.continue_() if data["mode"] == "chat" else route.abort()

    page.route("**/api/chat", allow)
    box.fill(question)
    box.press("Enter")
    page.get_by_text("Directions calculated from the saved intervals", exact=False).first.wait_for()
    body = page.locator("body").inner_text()
    assert posts[-1]["analysisRef"] and not posts[-1].get("attachment")
    assert "Invented claim" not in body
    assert expected in body


@pytest.mark.django_db(transaction=True)
def test_data_first_air_quality_study(chat):
    """Exercise a public table with incomplete daily records, including tied ranks."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("The public airquality reference table is bundled with R")
    table = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            'write.table(datasets::airquality, sep="\\t", row.names=FALSE)',
        ]
    )
    page, posts = chat
    page.get_by_role("button", name="Tools", exact=True).click()
    page.get_by_role("button", name="Data", exact=True).click()
    page.get_by_label("Choose file", exact=True).set_input_files(
        dict(name="observations.tsv", mimeType="text/tab-separated-values", buffer=table)
    )
    box = page.get_by_label("Ask about this table")
    box.fill("Is Ozone associated with Temp? Please plot the data and write a report.")
    box.press("Enter")
    page.get_by_role("button", name="Run analysis", exact=True).click()
    page.locator(".chat-figure svg").wait_for()
    assert "116 of 153 rows analyzed" in download(page, "Study report HTML")
    svg = download(page, "Scatter SVG")
    assert "<svg" in svg and svg.count("<circle") == 116
    assert not posts
    page.get_by_role("button", name="Save chart and settings").click()
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    assert len(posts) == 1
    rows = posts[0]["attachment"]["chart"]["rows"]
    assert [row["value"] for row in rows] == pytest.approx([0.698360342150932, 0.774042955461301])


@pytest.mark.django_db(transaction=True)
def test_data_first_group_review(chat):
    page, posts = chat
    page.get_by_role("button", name="Tools", exact=True).click()
    page.get_by_role("button", name="Data", exact=True).click()
    page.get_by_label("Choose file", exact=True).set_input_files(
        dict(name="scores.csv", mimeType="text/csv", buffer=b"arm,score\nA,1\nA,2\nB,3\nB,7\n")
    )
    page.get_by_role("button", name="Compare score by arm", exact=False).click()
    page.get_by_role("button", name="Summarize only").click()
    html = download(page, "Study report HTML")
    assert "No hypothesis test was run" in html and "t.test(" not in html
    page.get_by_role("button", name="Revise comparison").click()
    page.get_by_role("button", name="Confirm independent rows and run").click()
    assert "mean difference 3.5" in download(page, "Study report HTML")
    assert not posts


@pytest.mark.django_db(transaction=True)
def test_public_regression_in_chat(chat, tmp_path, monkeypatch):
    """Use the public MASS birthwt example for software verification only."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Rscript is required for this independent comparison")
    source = subprocess.run(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
            if (!requireNamespace("MASS", quietly=TRUE)) quit(status=77)
            d <- MASS::birthwt
            write.csv(data.frame(birth_weight=d$bwt, smoking=ifelse(d$smoke,"yes","no"),
                                 age=d$age, weight=d$lwt), row.names=FALSE)
            """,
        ],
        capture_output=True,
    )
    if source.returncode == 77:
        pytest.skip("MASS is unavailable")
    source.check_returncode()
    page, posts = chat
    calls = []
    page.on("request", lambda req: calls.append(req.url) if "/analysis/plan" in req.url else None)

    def ask(q):
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill(q)
        box.press("Enter")

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    ask(
        "Regress birth weight on smoking in my CSV, adjusting for age and weight. "
        "Write the methods and results."
    )
    data = dict(name="input.csv", mimeType="text/csv", buffer=source.stdout)
    page.get_by_role("button", name="Review settings", exact=True).click()
    page.get_by_label("Planned analysis table").set_input_files(data)
    assert page.get_by_label("Continuous outcome").input_value() == "c1"
    assert page.get_by_label("Primary predictor", exact=True).input_value() == "c2"
    click("Confirm independent rows and fit model")
    page.get_by_label("Inspect fit").select_option(label="Omit age")
    page.locator(".chart-choice").get_by_text("Omit age").wait_for()
    page.get_by_text("Residuals versus fitted values", exact=False).click()
    page.get_by_label("Select complete pair").fill("25")
    report = download(page, "Study report HTML")
    assert "189 of 189" in report and "solvio.chat-run.v1" in report
    assert "input.csv" not in report and "<script" not in report
    assert "0.20757" in report and "0.10239" in report and "VIF 1.0349" in report
    assert "Methods" in report and "Results" in report
    svg = download(page, "Coefficient SVG")
    assert svg.count("<circle") == 6 and "Adjusted · HC3" in svg
    (tmp_path / "study.R").write_text(download(page, "Reproduce in R"))
    (tmp_path / "input.csv").write_bytes(source.stdout)
    output = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "input.csv"], cwd=tmp_path, text=True
    )
    assert "-476.8489" in output and "-254.864" in output
    assert not posts and not calls
    click("Save chart and settings")
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    assert len(posts) == 1
    saved = posts[0]["attachment"]
    assert "pairs" not in saved["figure"] and "input.csv" not in json.dumps(saved)
    terms = saved["figure"]["intervals"]
    # R lm, confint, HC3 via the sandwich covariance and cooks.distance
    assert [t["estimate"] for t in terms] == pytest.approx(
        [
            -269.256978788,
            -283.776733255,
            -269.256978788,
            -272.081151905,
            -278.356129426,
            -254.864220970,
        ],
        rel=1e-9,
    )
    assert [
        terms[0]["lower"],
        terms[0]["upper"],
        terms[2]["lower"],
        terms[2]["upper"],
    ] == pytest.approx([-477.987803433, -60.5261541435, -476.848910935, -61.6650466413], rel=1e-9)
    page.reload()
    page.get_by_label("Inspect fit").wait_for()
    ask("Refit without age")
    page.get_by_label("Original table").set_input_files(data)
    click("Verify and preview change")
    page.get_by_text("Original result verified", exact=False).wait_for()
    assert len(posts) == 1
    click("Save revision to chat")
    page.get_by_role("button", name="Reproduce analysis").nth(1).wait_for()
    assert len(posts) == 2 and not calls
    assert posts[1]["attachment"]["run"]["settings"]["plan"]["adjust"] == ["c4"]

    # Controlled reversal for testing only. These are simulated papers.
    from solvio import topic_screen
    from solvio.management.commands.replay_investigation import verified_replay

    searches, screens = [], []

    async def retrieve(kind, terms, **kwargs):
        searches.append(terms)
        i = len(searches)
        paper = dict(
            kind=kind,
            key=f"PMID {i}",
            title="Prospective cohort study",
            **({"pmcid": "PMC101"} if i == 1 else {}),
            excerpt=[
                "We enrolled adults. Birth weight was measured in grams. After adjusting for weight, smoking was associated with birth weight (beta 40, 95% CI 15 to 65).",
                "Smoking was associated with birth weight (beta -125, 95% CI -150 to -100).",
                "Smoking was associated with birth weight (beta 1, 95% CI -100 to 102).",
            ][i - 1],
        )
        pool = [paper]
        if i == 3:
            pool.append(
                dict(
                    kind=kind,
                    key="PMID 4",
                    title="Smoking and birth weight",
                    excerpt="We enrolled participants aged 20 to 30 years. Birth weight was measured in kilograms. After adjusting for age and weight, smoking was associated with birth weight (beta 0.15, 95% CI 0.1 to 0.2).",
                )
            )
        rows, ranking = topic_screen.rank(pool, terms, kwargs["prior"], synonyms=True)
        return [
            dict(
                kind=kind,
                count=len(pool),
                query=" AND ".join(terms),
                topicScreen=ranking,
                _pool=rows,
                _batches=[],
            )
        ], rows

    async def archive(self):
        assert self.query == "PMC101"
        return b"""<pmc-articleset><article article-type="research-article">
          <front><article-meta><article-id pub-id-type="pmid">1</article-id>
          <article-id pub-id-type="pmc">101</article-id></article-meta></front>
          <body><table-wrap><label>Table 2</label><caption>Smoking and birth weight</caption>
          <table><thead><tr><th>Subgroup</th><th>Crude beta (95% CI)</th>
          <th>Adjusted beta (95% CI)</th></tr></thead>
          <tbody><tr><td>Term births</td><td>25 (5 to 45)</td><td>-18 (-30 to -6)</td></tr>
          </tbody></table></table-wrap></body></article></pmc-articleset>"""

    async def screen(prompt, payload, *args, **kwargs):
        screens.append(payload)
        if "candidates" in payload:
            assert payload["candidates"]["1"]["column"] == "Adjusted beta (95% CI)"
            return dict(
                selections=[dict(id="1", group="Term births"), dict(id="2", group="invented group")]
            )
        return {key: ["direct", "difference", None, 1, None] for key in payload["papers"]}

    def guard(route):
        body = route.request.post_data_json
        posts.append(body)
        if (body.get("findingRef") or {}).get("quantitative"):
            return route.continue_()
        return route.abort()

    page.route("**/api/chat", guard)
    monkeypatch.setattr("solvio.evidence.retrieve", retrieve)
    monkeypatch.setattr("solvio.orchestrator.ask", screen)
    monkeypatch.setattr("solvio.search_http.PublicSearch.archive_xml", archive)
    ask(
        "How comparable are our results to published studies on smoking and birth weight? Our cohort included adults. We measured birth weight in grams. Investigate conflicting findings."
    )
    title = page.get_by_text("How does the estimate compare with published studies?", exact=True)
    try:
        title.wait_for(timeout=18000)
    except Exception:
        print(page.locator("body").inner_text()[-1300:], len(posts), searches)
        raise
    assert (
        len(posts) == 3
        and posts[-1]["findingRef"]["quantitative"]
        and "attachment" not in posts[-1]
    )
    assert searches == [
        ["smoking", "birth weight"],
        ["smoking", "birth weight", "prospective cohort"],
        ["smoking", "birth weight", "sensitivity analysis"],
    ]
    assert "Our cohort" not in str(screens) and "We measured birth weight" not in str(screens)
    page.get_by_text("Challenges the direction provisionally", exact=True).wait_for()
    panel = page.get_by_role("region", name="Sensitivity checks against published findings")
    try:
        panel.get_by_text("3 of 3 sensitivity checks completed.", exact=False).wait_for(
            timeout=7000
        )
    except Exception:
        print(page.locator("body").inner_text()[-2500:])
        raise
    supplement = download(page, "Download sensitivity checks")
    # R lm and confint on the 20–30 subset, with age added and with outcome in kg.
    assert "Refit · -335.9 (95% CI -611.14 to -60.658) · n = 118" in supplement
    assert "Refit · -269.26 (95% CI -477.99 to -60.526) · n = 189" in supplement
    assert "Refit · -0.27208 (95% CI -0.48039 to -0.06377) · n = 189" in supplement
    assert "No completed check demonstrated a reversal" in supplement
    assert "Ages 20–30" in supplement and "input.csv" not in supplement
    assert len(posts) == 3
    assert len(screens) == 4 and "input.csv" not in str(screens) and "yes vs" not in str(screens)
    page.reload()
    title.wait_for()
    page.get_by_label("Original table for sensitivity checks").set_input_files(data)
    assert download(page, "Download sensitivity checks") == supplement
    click("Integrated research report")
    with page.expect_download() as event:
        click("Replay JSON")
    path = tmp_path / "estimate-replay.json"
    event.value.save_as(path)
    report = verified_replay(path)["markdown"]
    assert "Term births" in report and "beta -18 (95% CI -30 to -6)" in report
    assert "The named adjustment variables match" in report
    assert "adjusted for weight" in report and "Outcome units · grams" in report
    assert "published interval lies above 0 and the saved interval lies below 0" in report
    assert "Supports the direction provisionally" in report
    assert "Population · adults" in report and "Challenges the direction provisionally" in report
    assert "invented group" not in report and "Table 2 row 1" in report
    assert "What the follow-up searches added" in report
    assert "Prospective cohort" in report and "Sensitivity analysis" in report
    assert "Opposite interval directions" in report and "Same interval direction" in report
    assert "Direction unresolved" in report and "[E1](#e1)" in report
    assert "input.csv" not in report and "Published intervals point both ways" in report
    assert format(posts[1]["attachment"]["figure"]["intervals"][0]["estimate"], ".5g") in report


@pytest.mark.django_db(transaction=True)
def test_data_first_regression_in_chat(chat):
    """A named adjustment missing from the file must not silently disappear."""
    page, posts = chat
    page.get_by_role("button", name="Tools", exact=True).click()
    page.get_by_role("button", name="Data", exact=True).click()
    examples = page.get_by_role("button", name="Try sample data")
    assert not examples.is_visible()
    page.get_by_text("Example datasets", exact=True).click()
    examples.wait_for()
    page.get_by_label("Choose file", exact=True).set_input_files(
        dict(
            name="markers.csv",
            mimeType="text/csv",
            buffer=(
                b"arm,score,age\nA,9,33\nA,5,26\nA,7,48\nA,3,50\nB,4,29\nB,1,32\n"
                b"B,5,19\nB,6,41\nB,3,NA\n"
            ),
        )
    )
    box = page.get_by_label("Ask about this table")
    box.fill("Does arm predict score adjusting for age and BMI? Include an interactive plot.")
    box.press("Enter")
    page.get_by_text("I couldn’t match “bmi”", exact=False).wait_for()
    fit = page.get_by_role("button", name="Confirm independent rows and fit model")
    assert fit.is_disabled()
    page.get_by_label("Use only the selected adjustments").check()
    fit.click()
    page.get_by_label("Inspect fit").wait_for()
    html = download(page, "Study report HTML")
    assert "Among 8 of 9 rows" in html and "excluded 1 row." in html
    assert "<h2>Methods</h2>" in html and "<h2>Results</h2>" in html
    assert "adjusting for age." in html and "BMI" not in html
    assert not posts


@pytest.mark.django_db(transaction=True)
def test_binary_regression_in_chat(chat, tmp_path):
    """Compare the full chat path against an independent base R GLM on public rows."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Rscript required")
    source = subprocess.run(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
            if (!requireNamespace("MASS", quietly=TRUE)) quit(status=77)
            d <- MASS::birthwt
            write.csv(data.frame(low=d$low, smoking=ifelse(d$smoke,"yes","no"),
                                 age=d$age, weight=d$lwt), row.names=FALSE)
            """,
        ],
        capture_output=True,
    )
    if source.returncode == 77:
        pytest.skip("MASS is unavailable")
    source.check_returncode()
    page, posts = chat

    def ask(q):
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill(q)
        box.press("Enter")

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    ask("Regress low on smoking in my CSV, adjusting for age and weight.")
    data = dict(name="input.csv", mimeType="text/csv", buffer=source.stdout)
    page.get_by_role("button", name="Review settings", exact=True).click()
    page.get_by_label("Planned analysis table").set_input_files(data)
    assert page.get_by_label("Binary outcome", exact=True).input_value() == "c1"
    assert page.get_by_label("Event level", exact=True).input_value() == "1"
    click("Confirm independent rows and fit model")
    page.get_by_label("Inspect predictor").select_option(label="weight")
    report = download(page, "Study report HTML")
    assert "59 events" in report and "0.20265" in report and "0.056644" in report
    assert "0.080482" in report and "222.88" in report and "input.csv" not in report
    svg = download(page, "Odds ratio SVG")
    assert svg.count("<circle") == 3 and "log scale" in svg and "smoking" in svg
    (tmp_path / "study.R").write_text(download(page, "Reproduce in R"))
    (tmp_path / "input.csv").write_bytes(source.stdout)
    output = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "input.csv"], cwd=tmp_path, text=True
    )
    assert "1.95573" in output and "1.03257" in output and "3.70421" in output
    assert not posts
    click("Save chart and settings")
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    saved = posts[0]["attachment"]
    assert "pairs" not in saved["figure"] and "input.csv" not in json.dumps(saved)
    assert saved["figure"]["odds"] == dict(events=59, eventIndex=1)
    term = saved["figure"]["intervals"][0]
    assert [term[k] for k in ("estimate", "lower", "upper")] == pytest.approx(
        [1.9557304214016, 1.03257435806338, 3.70421892750595], rel=1e-7
    )
    page.reload()
    page.get_by_label("Inspect predictor").wait_for()
    ask("Reverse the event")
    page.get_by_label("Original table").set_input_files(data)
    click("Verify and preview change")
    page.get_by_text("Original result verified", exact=False).wait_for()
    click("Save revision to chat")
    page.get_by_role("button", name="Reproduce analysis").nth(1).wait_for()
    revised = posts[1]["attachment"]["figure"]
    assert revised["odds"] == dict(events=130, eventIndex=0)
    assert revised["intervals"][0]["estimate"] == pytest.approx(1 / term["estimate"])


@pytest.mark.django_db(transaction=True)
def test_data_first_binary_regression_in_chat(chat):
    page, posts = chat
    page.get_by_role("button", name="Tools", exact=True).click()
    page.get_by_role("button", name="Data", exact=True).click()
    page.get_by_label("Choose file", exact=True).set_input_files(
        dict(
            name="outcomes.csv",
            mimeType="text/csv",
            buffer=(
                b"response,arm\nhigh,A\nlow,A\nlow,A\nhigh,A\nlow,A\nlow,A\n"
                b"high,B\nhigh,B\nlow,B\nhigh,B\nhigh,B\nlow,B\nNA,A\n"
            ),
        )
    )
    box = page.get_by_label("Ask about this table")
    box.fill("Does response differ by arm?")
    box.press("Enter")
    event = page.get_by_label("Event level", exact=True)
    assert event.input_value() == ""
    fit = page.get_by_role("button", name="Confirm independent rows and fit model")
    assert not fit.count()
    event.select_option(label="high")
    page.get_by_text("12 of 13 complete rows", exact=False).wait_for()
    fit.click()
    page.get_by_label("Inspect predictor").wait_for()
    html = download(page, "Study report HTML")
    assert "unadjusted odds ratio of 4" in html and "sparse-data bias" in html
    assert not posts


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("investigate", [None, "unchecked", "supported", "verify"])
def test_event_outcomes_in_chat(chat, monkeypatch, investigate):
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def setup(goal, outcome, competing):
        box.fill(goal)
        data = "id,time,status,arm,age\n" + "\n".join(
            f"private{i},{1 + (i * 7 + i % 11) % 23},{2 if competing and i % 7 < 2 else int(i % 5 != 0)},"
            f"{'AB'[i % 2]},{40 + (i * 19) % 37}"
            for i in range(100)
        )
        page.get_by_label("Choose a skill table").set_input_files(
            dict(name="outcomes.csv", mimeType="text/csv", buffer=data.encode())
        )
        page.get_by_label("Time origin", exact=True).fill("Enrollment")
        page.get_by_label("Event of interest", exact=True).fill(outcome)
        page.get_by_role("combobox", name="Time unit", exact=True).select_option("months")
        page.get_by_role("combobox", name="Event code", exact=True).select_option("1")
        page.get_by_role("combobox", name="Right-censored code", exact=True).select_option("0")
        if competing:
            page.get_by_role("combobox", name="Competing event code", exact=True).select_option("2")
            page.get_by_label("Competing event name", exact=True).fill("Death before relapse")
        page.get_by_role("checkbox", name="I checked the time origin").check()

    setup(
        "Plot cumulative incidence of relapse by arm at 12 months with competing risks in my CSV. Fit Fine–Gray and cause-specific models adjusting for age.",
        "Relapse",
        True,
    )
    click("Estimate cumulative incidence")
    assert page.get_by_label("Follow-up time", exact=True).input_value() == "12"
    assert "AALEN" in download(page, "Export SVG")
    assert "95% simultaneous band" in download(page, "Standardized SVG")
    assert "sHR" in download(page, "Model estimates CSV")
    assert "Standardized probability" in download(page, "Standardized curves CSV")
    assert "Competing count" in download(page, "Event table CSV")
    click("Save chart and settings")
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    page.reload()
    page.get_by_role(
        "img", name="Cumulative incidence for Relapse · months from Enrollment", exact=True
    ).wait_for()
    page.get_by_role("img", name="Standardized cumulative incidence for", exact=False).wait_for()
    assert "private0" not in json.dumps(posts)
    if investigate == "verify":
        verify_saved_outcome(
            page,
            posts,
            monkeypatch,
            "What was the cumulative incidence at 12 months?",
            "Fine–Gray subdistribution model",
        )
        return
    if investigate:
        lookups = []
        synth = []

        async def search(kind, terms, **kwargs):
            lookups.append(terms)
            n = len(lookups)
            return [{"kind": kind, "count": 1, "query": " AND ".join(terms)}], [
                dict(
                    kind=kind,
                    key=f"PMID {1234 + n}",
                    detail="Example journal · 2024",
                    title=f"Relapse in a prospective cohort {n}",
                    excerpt="METHODS: We studied relapse after transplantation. RESULTS: Relapse incidence varied by cohort.",
                    url=f"https://pubmed.ncbi.nlm.nih.gov/{1234 + n}/",
                )
            ]

        async def follow(system, messages, **kwargs):
            assert "savedObservation" not in str(messages) and "private0" not in str(messages)
            yield '{"action":"finish"}'

        async def answer(system, messages, **kwargs):
            synth.append(json.loads(messages[0]["content"]))
            yield "Relapse incidence varied by cohort {{source 1}}."

        async def checks(turn, *args, **kwargs):
            from solvio import claim_audit

            if investigate == "supported":
                return [
                    dict(
                        **claim_audit.pairs(turn.answer)[0],
                        verdict="support",
                        quote="Relapse incidence varied by cohort.",
                    )
                ], ""
            return [], ""

        monkeypatch.setattr("solvio.evidence.retrieve", search)
        monkeypatch.setattr("solvio.agent.generate", answer)
        monkeypatch.setattr("solvio.orchestrator.generate", follow)
        monkeypatch.setattr("solvio.agent.assess", checks)

        def guard(route):
            data = route.request.post_data_json
            assert data.get("findingRef") and not data.get("attachment")
            posts.append(data)
            route.continue_()

        page.route("**/api/chat", guard)
        page.get_by_text("Investigate this estimate in PubMed", exact=True).click()
        page.get_by_label("Fixed topic").fill("transplantation")
        page.get_by_label("Initial search term").fill("relapse")
        slider = page.get_by_label("Inspect follow-up")
        slider.press("ArrowLeft")
        selected_time = slider.get_attribute("aria-valuetext")
        assert selected_time and selected_time != "12 months"
        click("Review investigation")
        page.get_by_role("button", name="Approve investigation").wait_for()
        assert not lookups
        click("Approve investigation")
        button = page.get_by_role("button", name="Manuscript draft with figures and evidence")
        button.wait_for(timeout=15000)
        assert lookups == [
            ["transplantation", "relapse"],
            ["transplantation", "relapse", "prospective cohort"],
        ]
        assert selected_time in synth[0]["savedObservation"]["label"]
        assert "adjusted for age" in synth[0]["savedObservation"]["label"]
        assert "simultaneous 95% band" in synth[0]["savedObservation"]["detail"]
        assert "private0" not in str(synth)
        with page.expect_response("**/api/runs/*/report?analysis=*") as response:
            button.click()
        report = response.value.json()["markdown"]
        assert "## Manuscript draft" in report
        assert f"At {selected_time} from Enrollment" in report
        assert "Baseline predictors included age" in report
        page.get_by_text(
            f"Investigated time · {selected_time} from Enrollment", exact=True
        ).wait_for()
        discussion = report.split("### Discussion", 1)[1].split("\n## ", 1)[0]
        if investigate == "supported":
            assert "Relapse incidence varied by cohort" in discussion and "[E1](#e1)" in discussion
        else:
            assert "No publication finding passed" in discussion
            assert "Relapse incidence varied by cohort" not in discussion
        assert "adjustment shift" in report and "private0" not in report
        return
    setup(
        "Fit a Cox model by arm adjusting for age in my CSV and check proportional hazards.",
        "Death",
        False,
    )
    assert page.get_by_role("checkbox", name="Cox proportional hazards").is_checked()
    click("Estimate survival")
    assert "PH score (KM time)" in download(page, "Comparisons CSV")
    click("Survival curves")
    click("Save chart and settings")
    page.get_by_role("button", name="Reproduce analysis").nth(1).wait_for()
    assert "PH score checks" in posts[-1]["attachment"]["text"]
    assert posts[-1]["attachment"]["run"]["settings"]["plan"]["comparison"]["covariates"] == [4]
    box.fill("Create an integrated report across both outcomes with figures.")
    box.press("Enter")
    preview = page.get_by_role("region", name="Report preview")
    preview.get_by_text("Outcomes at a glance").wait_for()
    assert preview.locator(".sr-paper svg").count() == 3
    html = download(page, "HTML")
    assert "after standardization" in html and "Interpreting the endpoints" in html
    assert "Manuscript draft" in html and "with cohort alone" in html
    assert "Death before relapse" in html and "PH score checks" in html
    assert "different input files" in html and "private0" not in html


def verify_saved_outcome(page, posts, monkeypatch, question, expected):
    async def forbidden(*args, **kwargs):
        raise AssertionError("No model should see these raw summaries.")
        yield

    monkeypatch.setattr("solvio.agent.generate", forbidden)

    def guard(route):
        data = route.request.post_data_json
        posts.append(data)
        return (
            route.continue_()
            if data.get("analysisRef") and data["mode"] == "chat"
            else route.abort()
        )

    page.route("**/api/chat", guard)
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(question)
    box.press("Enter")
    page.get_by_text("Curve estimates and pointwise intervals checked", exact=False).last.wait_for()
    assert expected in page.locator("body").inner_text()
    assert posts[-1]["analysisRef"] and not posts[-1].get("attachment")


def save_lung(chat):
    import shutil
    import subprocess

    from solvio import outcome_review
    from solvio.chat_figures import FIGURE

    if not shutil.which("Rscript"):
        pytest.skip("Requires R")
    script = """
    if(!requireNamespace("survival", quietly=TRUE)) quit(status=77)
    d=survival::lung
    g=survival::survdiff(survival::Surv(time,status==2)~sex,data=d)
    cat(sprintf("%.14f",g$chisq),intToUtf8(10))
    write.csv(data.frame(id=seq_len(nrow(d)),time=d$time,status=d$status-1,arm=d$sex,age=d$age),row.names=FALSE)
    """
    run = subprocess.run(["Rscript", "--vanilla", "-e", script], capture_output=True)
    if run.returncode == 77:
        pytest.skip("Requires survival")
    run.check_returncode()
    expected, data = run.stdout.split(b"\n", 1)
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Fit a Cox model by arm adjusting for age in my CSV and check proportional hazards.")
    page.get_by_label("Choose a skill table").set_input_files(
        dict(name="survival.csv", mimeType="text/csv", buffer=data)
    )
    page.get_by_label("Time origin", exact=True).fill("Entry")
    page.get_by_label("Event of interest", exact=True).fill("Death")
    page.get_by_role("combobox", name="Time unit", exact=True).select_option("days")
    page.get_by_role("combobox", name="Event code", exact=True).select_option("1")
    page.get_by_role("combobox", name="Right-censored code", exact=True).select_option("0")
    page.get_by_role("checkbox", name="I checked the time origin").check()
    for name in ("Estimate survival", "Survival curves", "Save chart and settings"):
        page.get_by_role("button", name=name, exact=True).click()
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    f = FIGURE.validate_python(posts[-1]["attachment"]["figure"])
    assert outcome_review.log_rank(f.curves)[0] == pytest.approx(float(expected), abs=1e-8)


@pytest.mark.django_db(transaction=True)
def test_public_survival_verification(chat, monkeypatch):
    page, posts = chat
    save_lung(chat)
    page.reload()
    verify_saved_outcome(page, posts, monkeypatch, "What was survival at 180 days?", "Cox model")
    assert "at 180 days from Entry" in page.locator("body").inner_text()


@pytest.mark.django_db(transaction=True)
def test_direct_grant_and_web_search_in_chat(chat, monkeypatch):
    import httpx

    page, posts = chat
    calls = []

    async def respond(self, request):
        calls.append(request.url.host)
        if request.url.host == "api.reporter.nih.gov":
            assert json.loads(request.content)["criteria"] == {
                "org_names": ["Sample Research"],
                "include_active_projects": True,
                "exclude_subprojects": True,
            }
            return httpx.Response(
                200,
                json={
                    "meta": {"total": 1, "offset": 0},
                    "results": [
                        {
                            "appl_id": 110,
                            "core_project_num": "R01XX012345",
                            "project_num": "5R01XX012345-02",
                            "organization": {"org_name": "SAMPLE RESEARCH CENTER"},
                            "project_title": "Public project",
                            "activity_code": "R01",
                            "subproject_id": None,
                            "fiscal_year": 2025,
                            "award_amount": 50000,
                        }
                    ],
                },
            )
        assert request.url.host == "html.duckduckgo.com"
        return httpx.Response(
            200,
            text='<div class="result web-result"><a class="result__a" href="https://example.org/news">Current announcement</a><a class="result__snippet">New funding opportunity</a></div>',
        )

    async def plan(question, previous, route):
        if "resubmission" in question:
            assert previous == ["funding opportunities"]
            return ["funding", "resubmission"], None, []
        assert not previous and "web" in question
        return ["funding", "opportunities"], None, []

    async def reply(*args, **kwargs):
        yield "Here is the announcement [1]."

    def allow(route):
        posts.append(route.request.post_data_json)
        route.continue_()

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr("solvio.evidence.plan", plan)
    monkeypatch.setattr("solvio.agent.generate", reply)
    page.route("**/api/chat", allow)
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("who many research grants does the Sample Research have?")
    page.get_by_text("Search on send.", exact=False).wait_for()
    assert not posts
    box.press("Enter")
    page.get_by_text("1 distinct core project", exact=False).first.wait_for()
    box.fill("Search the web for new funding opportunities")
    page.get_by_text("Web snippets are unverified", exact=False).first.wait_for()
    assert len(posts) == 1
    box.press("Enter")
    page.get_by_text("Here is the announcement", exact=False).first.wait_for()
    assert [post["tools"] for post in posts] == [["NIH RePORTER"], ["Web search"]]
    assert not any(post["reviewSearch"] for post in posts)
    assert calls == ["api.reporter.nih.gov", "html.duckduckgo.com"]
    box.fill("And for a resubmission?")
    box.press("Enter")
    page.get_by_text("Here is the announcement", exact=False).nth(1).wait_for()
    assert posts[-1]["tools"] == ["Web search"]
    assert calls.count("html.duckduckgo.com") == 2
    box.fill("Put those in a table with links.")
    page.get_by_text("Use previous sources", exact=False).wait_for()
    box.press("Enter")
    page.get_by_text("Using the previous evidence set", exact=False).wait_for()
    page.get_by_text("Here is the announcement", exact=False).nth(2).wait_for()
    assert posts[-1]["reuseFrom"] and len(calls) == 3


@pytest.mark.django_db(transaction=True)
def test_first_use_adjust_group_result(chat):
    """Start with a plain-language question and a real file, then request a new model."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("The reference data and model require R")
    public = subprocess.check_output(
        ["Rscript", "--vanilla", "-e", "write.csv(datasets::ToothGrowth,row.names=FALSE)"]
    )
    expected = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            'd=ToothGrowth;d$supp=relevel(d$supp,"VC");m=lm(len~supp+dose,d);options(digits=15);cat(coef(m)[2],confint(m)[2,])',
        ]
    )
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "In this dataset, does tooth length (len) differ between OJ and VC (supp)? Show me the difference with a confidence interval and a figure."
    )
    with page.expect_file_chooser() as picker:
        page.get_by_role("button", name="Attach a public", exact=False).click()
    picker.value.set_files(dict(name="teeth.csv", mimeType="text/csv", buffer=public))
    page.get_by_role("textbox", name="Ask about this table").press("Enter")
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    assert box.input_value() == ""
    box.fill("How does the difference change after adjusting for dose?")
    box.press("Enter")
    page.get_by_text("Saved in chat · No model call", exact=True).nth(1).wait_for()
    assert len(posts) == 2 and posts[1]["replayOf"]
    original, revised = [p["attachment"] for p in posts]
    assert original["run"]["input"] == revised["run"]["input"]
    assert revised["run"]["settings"]["plan"] == dict(outcome="c1", exposure="c2", adjust=["c3"])
    effect = revised["figure"]["intervals"][0]
    assert [effect[k] for k in ("estimate", "lower", "upper")] == pytest.approx(
        [float(v) for v in expected.split()]
    )
    page.reload()
    page.get_by_text("Saved in chat · No model call", exact=True).nth(1).wait_for()
    assert page.locator(".chat-figure").count() >= 2


@pytest.mark.django_db(transaction=True)
def test_first_use_birth_weight_followups(chat, tmp_path):
    """One unchanged public file, three linked analyses and a recoverable typo."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("R is needed for the independent model calculations")

    def r(script):
        return subprocess.check_output(
            ["Rscript", "--vanilla", "-e", "d=MASS::birthwt;options(digits=15);" + script]
        )

    data = r("write.csv(d,row.names=FALSE)")
    original_csv = tmp_path / "birthwt.csv"
    original_csv.write_bytes(data)
    linear = r("m=lm(bwt~smoke+age+lwt,d);cat(coef(m)[2],confint(m)[2,])")
    binary = r(
        "m=glm(low~smoke+age+lwt,d,family=binomial,control=glm.control(epsilon=1e-12));"
        "cat(exp(c(coef(m)[2],confint.default(m)[2,])))"
    )
    page, posts = chat
    with page.expect_file_chooser() as picker:
        page.get_by_role("button", name="Attach a public", exact=False).click()
    picker.value.set_files(dict(name="birthwt.csv", mimeType="text/csv", buffer=data))
    goal = page.get_by_role("textbox", name="Ask about this table")
    goal.fill(
        "Is birth weight (bwt) different for smokers and non-smokers (smoke)? "
        "Show me the mean difference with a confidence interval and a figure."
    )
    goal.press("Enter")
    saved = page.get_by_text("Saved in chat · No model call", exact=True)
    saved.first.wait_for()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Can you adjust for age and bmi?")
    page.get_by_role("button", name="Review first").click()
    page.get_by_text("Cannot use “bmi”", exact=False).wait_for()
    page.get_by_role("button", name="Edit request", exact=True).click()
    assert "bmi" in box.input_value() and len(posts) == 1
    for i, (request, expected, svg) in enumerate(
        [
            (
                "Can you adjust for age and lwt and show me the adjusted difference?",
                linear,
                "Coefficient SVG",
            ),
            (
                "Use low as the outcome instead and give me adjusted odds ratios.",
                binary,
                "Odds ratio SVG",
            ),
        ],
        start=1,
    ):
        box.fill(request)
        page.get_by_role("button", name="Review first").click()
        preview = page.locator(".revision-dialog")
        preview.get_by_text("Original result verified", exact=False).wait_for()
        assert "residual scores checked" in preview.inner_text()
        assert "Adjusted for age, lwt" in preview.inner_text()
        assert len(posts) == i
        assert "<svg" in download(page, svg)
        with page.expect_download() as exported:
            preview.get_by_role("button", name="Study report HTML").click()
        html = exported.value.path().read_text()
        assert "<svg" in html and "birthwt.csv" not in html
        with page.expect_download() as script:
            preview.get_by_role("button", name="Reproduce in R").click()
        output = subprocess.check_output(
            ["Rscript", "--vanilla", script.value.path(), original_csv], text=True
        )
        assert ("-269.25" if i == 1 else "1.95573") in output
        preview.get_by_role("button", name="Save revision to chat").click()
        saved.nth(i).wait_for()
        assert len(posts) == i + 1 and posts[i]["replayOf"]
        result = posts[i]["attachment"]
        assert result["run"]["input"] == posts[0]["attachment"]["run"]["input"]
        plan = dict(outcome="c10" if i == 1 else "c1", exposure="c5", adjust=["c2", "c3"])
        if i == 2:
            plan["event"] = 1
            assert result["figure"]["odds"] == dict(events=59, eventIndex=1)
        assert result["run"]["settings"]["plan"] == plan
        primary = result["figure"]["intervals"][0]
        assert [primary[k] for k in ("estimate", "lower", "upper")] == pytest.approx(
            [float(v) for v in expected.split()], rel=1e-7
        )
        assert "birthwt.csv" not in json.dumps(posts[i])
    box.fill("Using the same data, is age associated with lwt? Plot the association.")
    box.press("Enter")
    saved.nth(3).wait_for()
    other = posts[3]["attachment"]
    assert not posts[3].get("replayOf")
    assert other["run"]["input"] == posts[0]["attachment"]["run"]["input"]
    assert other["run"]["settings"]["method"] == "correlation"
    assert [row["value"] for row in other["chart"]["rows"]] == pytest.approx(
        [0.1800731538780913, 0.1860614022173057]
    )
    page.reload()
    saved.nth(3).wait_for()
    assert page.locator(".chat-figure").count() >= 4
    box.fill("In the same table, does bwt differ by smoke?")
    box.press("Enter")
    original = page.get_by_label("Original table")
    original.set_input_files(
        dict(name="different.csv", mimeType="text/csv", buffer=data.replace(b"2523", b"2524", 1))
    )
    page.get_by_text("File fingerprint differs", exact=False).wait_for()
    original.set_input_files(dict(name="birthwt.csv", mimeType="text/csv", buffer=data))
    page.get_by_role("button", name="Review new analysis").click()
    page.get_by_role("button", name="Confirm independent rows and run").wait_for()
    assert len(posts) == 4


@pytest.mark.django_db(transaction=True)
def test_first_use_protein_to_table_to_publications(chat, monkeypatch):
    """No source settings or shortcuts. The third turn must switch databases."""
    from solvio.sources import PUBMED, UNIPROT, record

    page, posts = chat
    lookups = []
    questions = []
    first = "What is the reviewed human protein accession for transthyretin?"
    table = "Put that in a single row with the accession and protein name."
    papers = "What papers were published about this protein in the past year?"

    async def propose(prompt, question, previous, route):
        questions.append(question)
        if question == first:
            assert not previous
            return {"terms": ["TTR"], "resource": "protein_function"}
        assert question == papers and first in previous
        return {"terms": ["transthyretin"], "resource": "literature"}

    async def lookup(kind, terms, **options):
        lookups.append(kind)
        if kind == UNIPROT:
            assert terms == ["TTR"]
            item = record(
                kind,
                "P02766",
                "https://www.uniprot.org/uniprotkb/P02766/entry",
                "Transthyretin",
                "Example record for a protein",
            )
        else:
            assert kind == PUBMED and terms == ["transthyretin"] and options["published"]
            item = record(
                kind,
                "PMID 123",
                "https://pubmed.ncbi.nlm.nih.gov/123/",
                "Example article",
                "Example abstract",
            )
        return [{"kind": kind, "count": 1, "kept": 1, "query": terms[0]}], [item]

    async def answer(system, messages, **kwargs):
        payload = json.loads(messages[-1]["content"])
        if payload["question"] == papers:
            assert payload["records"][0]["kind"] == PUBMED
            yield "Example article [1]."
        else:
            assert payload["records"][0]["key"] == "P02766"
            if payload["question"] == table:
                yield "| Accession | Name |\n| --- | --- |\n| P02766 | Transthyretin [1] |"
            else:
                yield "The accession is P02766 [1]."

    def allow(route):
        posts.append(route.request.post_data_json)
        route.continue_()

    monkeypatch.setattr("solvio.evidence.proposal", propose)
    monkeypatch.setattr("solvio.evidence.retrieve", lookup)
    monkeypatch.setattr("solvio.agent.generate", answer)
    page.route("**/api/chat", allow)
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(first)
    box.press("Enter")
    page.get_by_text("The accession is P02766", exact=False).first.wait_for()
    box.fill(table)
    page.get_by_text("Use previous sources", exact=False).wait_for()
    box.press("Enter")
    page.get_by_role("cell", name="P02766").wait_for()
    box.fill(papers)
    box.press("Enter")
    page.get_by_text("Example article", exact=False).first.wait_for()
    assert [p["mode"] for p in posts] == ["research", "research", "papers"]
    assert not posts[0]["tools"] and posts[1]["reuseFrom"]
    assert lookups == [UNIPROT, PUBMED] and questions == [first, papers]


@pytest.mark.django_db(transaction=True)
def test_execution_missing_histogram_runner(chat, settings):
    settings.BOOTSTRAP_PILOT = False
    page, posts = chat
    calls = []
    page.on("request", lambda req: calls.append(req.url) if "/analysis/" in req.url else None)
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Estimate the median cholesterol with a 95% bootstrap confidence interval and include a histogram"
    )
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="study.csv",
            mimeType="text/csv",
            buffer=b"age,cholesterol\n52,166\n61,175\n56,NA\n39,182\n60,196\n49,184\n",
        )
    )
    page.get_by_text("without the extra histogram", exact=False).wait_for()
    page.get_by_role("button", name="Review browser alternative").click()
    assert page.get_by_role("combobox", name="Measurement").input_value() == "c2"
    assert page.get_by_role("combobox", name="Estimate").input_value() == "bootstrap_median"
    assert not calls and not posts


@pytest.mark.django_db(transaction=True)
def test_execution_file_first_steps(chat):
    page, posts = chat
    calls = []
    page.on("request", lambda req: calls.append(req.url) if "/analysis/" in req.url else None)
    with page.expect_file_chooser() as picker:
        page.get_by_role("button", name="Attach a public", exact=False).click()
    picker.value.set_files(
        dict(
            name="cohort.csv",
            mimeType="text/csv",
            buffer=b"arm,cholesterol,age\nA,150,63\nA,162,42\nA,177,56\nB,166,39\nB,179,52\nB,182,71\n",
        )
    )
    box = page.get_by_role("textbox", name="Ask about this table")
    box.fill(
        "Using this table, summarize cholesterol, compare cholesterol by arm, then plot cholesterol versus age"
    )
    box.press("Enter")
    page.get_by_text("I reviewed all steps", exact=False).click()
    page.get_by_role("button", name="Run 3 steps").click()
    page.locator(".scatter-surface").first.wait_for()
    assert not calls and not posts


@pytest.mark.django_db(transaction=True)
def test_execution_project_visit_schedule(chat):
    page, posts = chat
    calls = []
    page.on("request", lambda req: calls.append(req.url) if "/analysis/plan" in req.url else None)
    page.get_by_role("button", name="New project", exact=True).click()
    page.get_by_label("Project name").fill("Visit audit")
    page.get_by_role("button", name="Create project", exact=True).click()
    page.get_by_title("Visit audit", exact=True).first.wait_for()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Track walk distance on days 0, 14, 28 (±2 days). Compare day 28 with baseline.")
    box.press("Enter")
    page.get_by_label("Drop or choose a public CSV or TSV").set_input_files(
        dict(
            name="walk.csv",
            mimeType="text/csv",
            buffer=b"participant_id,study_day,walk_distance\nA,0,300\nA,28,320\nB,0,330\nB,29,340\nC,0,289\nC,14,301\n",
        )
    )
    page.get_by_text("2 of 3 complete pairs", exact=True).first.wait_for()
    page.get_by_role("button", name="Apply mapping").click()
    page.get_by_text("Nextflow is disabled", exact=False).wait_for()
    assert not calls and not posts
    page.get_by_label("Workflow name").fill("Walking distance")
    page.get_by_label("Units", exact=True).fill("m")
    page.get_by_role("checkbox", name="I confirm the participant mapping").check()
    page.get_by_role("button", name="Save to project and review").click()
    report = page.get_by_role("region", name="Longitudinal visit report")
    report.get_by_text("Visit coverage · 3 participants").wait_for()
    report.get_by_role("button", name="Calculate in browser").click()
    report.get_by_text("Browser preview · Temporary").wait_for(timeout=30000)
    assert "15 m" in report.inner_text()
    assert not calls and len(posts) == 1 and posts[0]["pipeline"]["action"] == "measure"


@pytest.mark.django_db(transaction=True)
def test_execution_requires_named_engine(isolated_bootstrap, chat):
    page, posts = chat
    other = "Docker" if isolated_bootstrap == "Podman" else "Podman"
    calls = []
    page.on(
        "request",
        lambda req: (
            calls.append(req.url) if req.method == "POST" and "/analysis/" in req.url else None
        ),
    )
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(f"Use {other} to estimate the mean cholesterol with a 95% bootstrap CI.")
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="blood.csv",
            mimeType="text/csv",
            buffer=b"age,cholesterol\n42,155\n23,187\n50,169\n",
        )
    )
    page.get_by_text(f"No matching {other} image", exact=False).wait_for()
    assert not page.get_by_role("button", name="Review local run").count()
    page.get_by_role("button", name="This browser").click()
    assert page.get_by_role("combobox", name="Measurement").input_value() == "c2"
    assert not calls and not posts


@pytest.mark.django_db(transaction=True)
def test_execution_public_birth_weight_in_background(isolated_bootstrap, chat):
    """Match the point estimate independently, then check cross-runtime reproducibility."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("R and MASS are required for the public data check")

    def r(script):
        return subprocess.check_output(["Rscript", "--vanilla", "-e", "d=MASS::birthwt;" + script])

    data = r("write.csv(d,row.names=FALSE)")
    expected = float(r("cat(median(d$bwt))"))
    page, posts = chat
    submissions = []

    def capture(request):
        if request.method == "POST" and "/analysis/" in request.url:
            submissions.append(request.post_data_json)

    page.on("request", capture)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    with page.expect_file_chooser() as picker:
        page.get_by_role("button", name="Attach a public", exact=False).click()
    picker.value.set_files(dict(name="birthwt.csv", mimeType="text/csv", buffer=data))
    box = page.get_by_role("textbox", name="Ask about this table")
    box.fill("Estimate the median bwt with a 95% bootstrap CI in the background.")
    box.press("Enter")
    page.get_by_text(f"Installed · {isolated_bootstrap}", exact=False).wait_for()
    assert not submissions and not posts
    page.get_by_placeholder("e.g. points").fill("g")
    button("Review local run").click()
    button("Approve & run in " + isolated_bootstrap).click()
    button("Verify in browser").wait_for(timeout=45000)
    assert len(submissions) == 2 and "data" not in submissions[0]
    assert json.loads(submissions[1]["data"]) == [
        [int(row["bwt"])] for row in csv.DictReader(data.decode().splitlines())
    ]
    original = json.loads(download(page, "Run JSON"))
    assert original["output"]["estimate"] == expected
    assert original["profile"]["engine"] == isolated_bootstrap.lower()
    button("Verify in browser").click()
    button("Approve & replay in browser").click()
    page.get_by_text("Estimate and interval match exactly").wait_for(timeout=30000)
    replay = json.loads(download(page, "Run JSON"))
    assert replay["profile"]["engine"] == "pyodide"
    assert replay["output"] == original["output"]
    button("Save chart to chat").click()
    page.get_by_text("Saved in chat", exact=False).first.wait_for()
    assert len(posts) == 1 and len(submissions) == 2
    figure = posts[0]["attachment"]["figure"]
    assert figure["estimate"] == expected and figure["included"] == 189
    assert figure["interval95"] == original["output"]["interval95"]
    assert "data" not in figure and "values" not in figure
    page.reload()
    page.locator(".chat-figure").first.wait_for()


@pytest.mark.django_db(transaction=True)
def test_generated_regression_chat(isolated_bootstrap, chat):
    """Public data, fresh project-free chat, lost connection and independent R fit."""
    import hashlib
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Requires R for the reference analysis")

    def r(expr):
        return subprocess.check_output(
            [
                "Rscript",
                "--vanilla",
                "-e",
                "options(digits=16); d=datasets::airquality; names(d)[2]='solar_r';" + expr,
            ]
        )

    data = r("write.csv(d,row.names=FALSE)")
    expected = list(
        map(
            float,
            r(
                "m=lm(log(Ozone)~Temp+Wind+solar_r,d);cat(nobs(m),coef(m)[2],confint(m)[2,])"
            ).split(),
        )
    )
    page, posts = chat
    submitted = []
    reads = []

    def disconnect_once(route):
        req = route.request
        if req.method == "GET":
            reads.append(req.url)
            if len(reads) == 1:
                return route.abort()
        else:
            submitted.append(req.post_data_json)
        route.fallback()

    page.route("**/api/analysis/generated**", disconnect_once)
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        f"Use {isolated_bootstrap} to regress log(Ozone) on Temp, adjusting for Wind and solar_r. Show a sensitivity plot."
    )
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(name="air.csv", mimeType="text/csv", buffer=data)
    )
    page.get_by_text("111 complete rows", exact=False).first.wait_for()
    page.get_by_role("button", name="Review generated Python").click()
    script = download(page, "Download Python")
    assert "np.log(a[:, 0])" in script and "fit(v0, [v1, v2, v3])" in script
    assert len(submitted) == 1 and "data" not in submitted[0] and "Ozone" not in str(submitted)
    page.get_by_role("button", name="Approve, run and save figure to chat").click()
    page.get_by_text("Saved in chat", exact=False).first.wait_for(timeout=45000)
    assert len(set(reads)) == 1 and len(reads) >= 2
    assert len(submitted) == 2 and len(posts) == 1
    projection = json.loads(submitted[1]["data"])
    assert len(projection) == 111 and all(len(row) == 4 for row in projection)
    result = posts[0]["attachment"]
    assert hashlib.sha256(script.encode()).hexdigest() in result["text"]
    assert "air.csv" not in str(result)
    f = result["figure"]
    assert f["outcome"] == "ln(Ozone)" and f["exposure"] == "Temp"
    assert len(f["intervals"]) == 5
    t = f["intervals"][0]
    assert [f["n"], t["estimate"], t["lower"], t["upper"]] == pytest.approx(expected)
    page.reload()
    page.get_by_role(
        "img", name="Primary coefficient and 95% confidence intervals"
    ).first.wait_for()
    assert "ln(Ozone)" in download(page, "Coefficient SVG")
    report = download(page, "Study report HTML")
    assert "ln(Ozone)" in report and "Script SHA-256" in report and "<svg" in report
    record = json.loads(download(page, "Python and run JSON"))
    assert record["job"]["code"] == script and "data" not in record["job"]
    assert record["labels"] == ["ln(Ozone)", "Temp", "Wind", "solar_r"]
    page.get_by_text("Replay files", exact=True).click()
    assert download(page, "Download analysis.py") == script
    picker = page.get_by_label("Original table for replay")
    wrong = dict(name="air.csv", mimeType="text/csv", buffer=data + b"\n")
    downloads = []
    page.on("download", downloads.append)
    picker.set_input_files(wrong)
    page.get_by_text("Could not recheck the original file", exact=False).wait_for()
    assert not downloads
    with page.expect_download() as exported:
        picker.set_input_files({**wrong, "buffer": data})
    assert exported.value.path().read_text() == submitted[1]["data"]
    page.get_by_text("Verified 111 rows", exact=False).wait_for()
    assert len(submitted) == 2
    assert not page.get_by_role("button", name="Reproduce in R").count()


@pytest.mark.django_db(transaction=True)
def test_execution_generated_browser_fallback(chat, settings):
    settings.BOOTSTRAP_PILOT = False
    page, posts = chat
    calls = []
    page.on("request", lambda req: calls.append(req.url) if "/analysis/" in req.url else None)
    with page.expect_file_chooser() as picker:
        page.get_by_role("button", name="Attach a public", exact=False).click()
    picker.value.set_files(
        dict(
            name="measurements.csv",
            mimeType="text/csv",
            buffer=b"age,cholesterol\n63,150\n42,162\n56,177\n39,166\n52,179\n71,182\n58,NA\n",
        )
    )
    box = page.get_by_role("textbox", name="Ask about this table")
    box.fill("Is log(cholesterol) associated with age after adjusting for weight?")
    box.press("Enter")
    page.get_by_role("alert").filter(has_text="weight").wait_for()
    page.get_by_role("button", name="Revise question").click()
    box.fill("Is log(cholesterol) associated with age?")
    box.press("Enter")
    page.get_by_role("button", name="Calculate in browser only").click()
    page.get_by_text("Browser QR only", exact=False).first.wait_for()
    assert not posts and not calls
    page.get_by_role("button", name="Save chart to chat").click()
    page.get_by_text("Saved in chat", exact=False).first.wait_for()
    result = posts[0]["attachment"]
    assert result["figure"]["n"] == 6 and len(result["figure"]["intervals"]) == 2
    assert "No container run" in result["text"] and not calls
    assert not page.get_by_role("button", name="Python and run JSON").count()


@pytest.mark.django_db(transaction=True)
def test_execution_rejects_stale_review_and_wrong_bounds(isolated_bootstrap, chat):
    """Simulate an expired ticket, then change a completed interval in transit."""
    page, posts = chat
    launches = []

    def intercept(route):
        req = route.request
        if req.method == "POST" and req.url.endswith("/generated"):
            launches.append(req.post_data_json["approval"])
            if len(launches) == 1:
                return route.fulfill(status=409, json={"error": "Review expired."})
        if req.method == "GET":
            response = route.fetch()
            job = response.json()
            if job.get("state") == "completed":
                job["output"]["intervals"][-1][2] += 0.25
            return route.fulfill(response=response, json=job)
        return route.fallback()

    page.route("**/api/analysis/generated**", intercept)
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(f"Use {isolated_bootstrap} to regress cholesterol on age.")
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="measurements.csv",
            mimeType="text/csv",
            buffer=b"age,cholesterol\n63,150\n42,162\n56,177\n39,166\n52,179\n71,182\n",
        )
    )
    for i in range(2):
        page.get_by_role("button", name="Review generated Python").click()
        page.get_by_role("button", name="Approve, run and save figure to chat").click()
        if i == 0:
            page.get_by_text("Review expired.", exact=True).wait_for()
            page.get_by_role("button", name="Review again").click()
    page.get_by_text("Results withheld", exact=False).wait_for(timeout=45000)
    assert len(launches) == len(set(launches)) == 2
    assert not posts and not page.get_by_role("button", name="Coefficient SVG").count()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("method", ["profile", "groups", "curve"])
def test_execution_explore_in_chat(isolated_bootstrap, chat, method):
    """Compare public data with independent R summaries, Welch tests and PRESS."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("R required")
    question, source, reference = {
        "profile": (
            "Profile my dataset for missing values and outliers.",
            "airquality",
            "x=na.omit(d$Ozone); cat(length(x),length(unique(x)),quantile(x),sum(x<quantile(x,.25)-1.5*IQR(x)|x>quantile(x,.75)+1.5*IQR(x)))",
        ),
        "groups": (
            "Explore Sepal.Length by Species in my CSV.",
            "iris",
            "a=t.test(d$Sepal.Length[d$Species=='setosa'],d$Sepal.Length[d$Species=='versicolor']);cat(diff(rev(a$estimate)),a$conf.int,a$p.value)",
        ),
        "curve": (
            "Is the relationship between dist and speed nonlinear? Show diagnostic plots.",
            "cars",
            "e=function(m) sqrt(mean((resid(m)/(1-hatvalues(m)))^2));cat(e(lm(dist~speed,d)),e(lm(dist~speed+I(speed^2),d)))",
        ),
    }[method]

    def r(expr):
        return subprocess.check_output(
            ["Rscript", "--vanilla", "-e", f"options(digits=16);d=datasets::{source};" + expr]
        )

    expected = list(map(float, r(reference).split()))
    page, posts = chat
    inputs = []
    page.on(
        "request",
        lambda req: (
            inputs.append(req.post_data_json)
            if req.method == "POST" and "/analysis/generated" in req.url
            else None
        ),
    )
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(question)
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(name="study.csv", mimeType="text/csv", buffer=r("write.csv(d,row.names=FALSE)"))
    )
    page.get_by_role("button", name="Review generated Python").click()
    page.get_by_role("button", name="Approve, run and save figure to chat").click()
    page.get_by_text("Saved in chat", exact=False).first.wait_for(timeout=30000)
    assert len(inputs) == 2 and "data" not in inputs[0] and "setosa" not in str(inputs)
    assert len(posts) == 1
    f = posts[0]["attachment"]["figure"]
    assert f["method"] == method and f["kind"] == "exploration"
    check = (
        f["series"][0]
        if method == "profile"
        else f["metrics"][0]
        if method == "groups"
        else f["metrics"][0][6:8]
    )
    assert check == pytest.approx(expected, rel=1e-7, abs=1e-35)
    page.reload()
    page.get_by_role("combobox", name="Inspect", exact=False).first.select_option("1")
    if method == "groups":
        page.get_by_role("button", name="setosa − versicolor").click()
        assert "Holm p = 7.4935e-17" in page.locator(".chart-choice").first.inner_text()
        assert "mean difference -0.93" in page.locator(".chart-choice").first.inner_text()
    assert "<svg" in download(page, "Diagnostic SVG")
    assert "Script SHA-256" in download(page, "Study report HTML")
    record = json.loads(download(page, "Python and run JSON"))
    assert record["job"]["output"]["series"] == f["series"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("grouped", [True, False])
def test_exploratory_investigation_in_chat(chat, grouped, tmp_path):
    """Question first or file first. Verify both fits against independent base R calculations."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("R required")
    page, posts = chat
    source = "PlantGrowth" if grouped else "airquality"

    def r(expr):
        return subprocess.check_output(
            ["Rscript", "--vanilla", "-e", f"options(digits=16);d=datasets::{source};" + expr]
        )

    csv_data = r("write.csv(d,row.names=FALSE)")
    data = dict(name="observations.csv", mimeType="text/csv", buffer=csv_data)
    submissions = []
    page.on(
        "request",
        lambda req: (
            submissions.append(req.url)
            if req.method == "POST" and "/analysis/" in req.url
            else None
        ),
    )
    if grouped:
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill(
            "Investigate weight by group in my CSV. Check for unusual findings and prepare a report."
        )
        box.press("Enter")
        page.get_by_label("Planned analysis table").set_input_files(data)
    else:
        with page.expect_file_chooser() as picker:
            page.get_by_role("button", name="Attach a public", exact=False).click()
        picker.value.set_files(data)
        box = page.get_by_role("textbox", name="Ask about this table")
        box.fill("Is Ozone associated with Temp? Run sensitivity checks and prepare a report.")
        box.press("Enter")
    assert not submissions
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    assert len(posts) == 1
    attachment = posts[0]["attachment"]
    assert attachment["run"]["settings"]["kind"] == "exploratory"
    f = attachment["figure"]
    checks = f["investigation"]
    assert checks["profile"]["n"] == (30 if grouped else 153)
    assert checks["rule"] == "fences" and checks["omitted"] == 2
    assert f["n"] == (30 if grouped else 116)
    ref = r(
        """
    flag=function(z) z < quantile(z,.25)-1.5*IQR(z) | z > quantile(z,.75)+1.5*IQR(z)
    """
        + (
            """
    show=function(d) {
        a=t.test(d$weight[d$group=='ctrl'],d$weight[d$group=='trt1'])
        cat(diff(rev(a$estimate)),a$conf.int,a$p.value," ")
    }
    show(d)
    show(d[!as.logical(ave(d$weight,d$group,FUN=flag)),])
    """
            if grouped
            else """
    d=na.omit(d[c("Ozone","Temp")])
    e=function(m) sqrt(mean((resid(m)/(1-hatvalues(m)))^2))
    show=function(d) cat(e(lm(Ozone~Temp,d)),e(lm(Ozone~Temp+I(Temp^2),d))," ")
    show(d)
    show(d[!flag(d$Ozone) & !flag(d$Temp),])
    """
        )
    )
    estimates = [fit["metrics"][0] for fit in (f, checks["refit"])]
    assert [v for m in estimates for v in (m if grouped else m[6:8])] == pytest.approx(
        list(map(float, ref.split())), rel=1e-7
    )
    if not grouped:
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill("Change the predictor to Wind")
        box.press("Enter")
        page.get_by_text("Original result verified", exact=False).wait_for()
        page.locator(".revision-dialog").get_by_text("Ozone by Wind", exact=True).wait_for()
        assert len(posts) == 1
    page.reload()
    html = download(page, "Study report HTML")
    assert html.count("<svg") == 3 and "Sensitivity refit" in html
    assert attachment["run"]["output"] in html
    if grouped:
        assert html.count("Crossed 0.05") == 2
        page.get_by_role("button", name="ctrl − trt1", exact=True).click()
        assert "0.69325" in page.locator(".chart-choice").first.inner_text()
    else:
        assert "HC3 95% CI" in html
    (tmp_path / "study.R").write_text(download(page, "Reproduce in R"))
    (tmp_path / "table.csv").write_bytes(csv_data)
    out = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "table.csv"], text=True, cwd=tmp_path
    )
    sensitivity = out.split("Sensitivity refit")[1]
    if grouped:
        assert "0.69325" in sensitivity
    else:
        assert list(map(float, sensitivity.splitlines()[-1].split())) == pytest.approx(
            estimates[1][6:8]
        )
    page.get_by_role("button", name="Reproduce analysis").click()
    page.get_by_label("Original table").set_input_files(data)
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()
    page.get_by_role("button", name="Open full analysis").click()
    page.get_by_text("Reproduced investigation", exact=False).first.wait_for()
    assert len(posts) == 1 and not submissions


@pytest.mark.django_db(transaction=True)
def test_exploratory_investigation_ambiguous(chat):
    """Do not rank outcomes by significance when a goal has no unique roles."""
    page, posts = chat
    page.set_viewport_size({"width": 390, "height": 844})
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Investigate unusual findings in my dataset and prepare a report.")
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="observations.tsv",
            mimeType="text/tab-separated-values",
            buffer=b"participant_id\tarm\tscore\tage\nP1\tA\t1\t21\nP2\tA\t9\t30\n"
            b"P3\tB\t3\t34\nP4\tB\t5\t36\n",
        )
    )
    page.get_by_text("I couldn’t safely match", exact=False).wait_for()
    page.get_by_role("button", name="Review settings", exact=True).click()
    panel = page.get_by_role("region", name="Investigate this table")
    panel.get_by_text("Which continuous outcome", exact=False).wait_for()
    assert not panel.get_by_role("button", name="Save investigation to chat").count()
    assert "participant_id" not in panel.inner_text()
    panel.get_by_role("combobox", name="Outcome").select_option(label="score")
    panel.get_by_role("combobox", name="Predictor or group").select_option(label="arm")
    panel.get_by_text("Sensitivity fit withheld.", exact=False).first.wait_for()
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    assert not posts
    panel.get_by_role("button", name="Save investigation to chat").click()
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    assert len(posts) == 1
    figure = posts[0]["attachment"]["figure"]
    assert figure["n"] == 4 and not figure["investigation"].get("refit")
    assert "participant_id" not in json.dumps(posts)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("binary", [False, True])
def test_multivariable_investigation(chat, tmp_path, binary):
    """Two entry paths and independent numerical references. These are arithmetic checks."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("R required")
    page, posts = chat
    if binary:
        page.set_viewport_size({"width": 390, "height": 844})
    if binary and subprocess.call(
        ["Rscript", "--vanilla", "-e", "quit(status=!requireNamespace('MASS',quietly=TRUE))"]
    ):
        pytest.skip("MASS is unavailable")
    source = (
        "d=with(MASS::birthwt,data.frame(low,smoking=smoke,age,baseline_weight=lwt));"
        if binary
        else "d=with(datasets::airquality,data.frame(Ozone,Temp,Wind,solar=Solar.R));"
    )

    def r(expr):
        return subprocess.check_output(
            ["Rscript", "--vanilla", "-e", "options(digits=16);" + source + expr]
        )

    csv_data = r("write.csv(d,row.names=FALSE)")
    data = dict(name="table.csv", mimeType="text/csv", buffer=csv_data)
    if binary:
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill(
            "Does smoking predict low in my dataset? Check for confounding and write the methods and results."
        )
        box.press("Enter")
        page.get_by_label("Planned analysis table").set_input_files(data)
    else:
        with page.expect_file_chooser() as picker:
            page.get_by_role("button", name="Attach a public", exact=False).click()
        picker.value.set_files(data)
        box = page.get_by_role("textbox", name="Ask about this table")
        box.fill(
            "Investigate whether Ozone is associated with Temp, adjusting for Wind and solar. Compare adjusted models."
        )
        box.press("Enter")
    page.get_by_role("button", name="Confirm design and compare models").click()
    page.get_by_text("Compare models and inspect each adjustment", exact=True).click()
    page.get_by_text("Which adjustments matter?", exact=True).first.wait_for()
    page.get_by_label("Inspect fit").select_option(label="Omit highest Cook’s D")
    assert f"n={188 if binary else 110}" in page.locator(".chart-choice").first.inner_text()
    page.get_by_text("Competing explanations, sensitivity and methods", exact=True).click()
    page.get_by_text("Maximum VIF", exact=False).first.wait_for()
    assert not posts
    page.get_by_role("button", name="Save chart and settings").click()
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    assert len(posts) == 1
    attachment = posts[0]["attachment"]
    assert attachment["run"]["settings"]["plan"]["investigation"] is True
    f = attachment["figure"]
    assert f["n"] == (189 if binary else 111)
    assert f["comparison"]["available"] == (189 if binary else 116)
    assert [a["name"] for a in f["comparison"]["candidates"]] == (
        ["age", "baseline_weight"] if binary else ["Wind", "solar"]
    )
    ref = r(
        (
            "d$smoking=as.numeric(d$smoking!=d$smoking[1]); fit=function(z) glm(low~.,family=binomial(),data=z); eff=function(m) exp(c(coef(m)[2],confint.default(m)[2,]));"
            if binary
            else "fit=function(z) lm(Ozone~.,data=z); eff=function(m) c(coef(m)[2],confint(m)[2,]);"
        )
        + """
        z=na.omit(d)
        m=fit(z)
        for(sub in list(z,z[1:2],z[-4],z[-3])) {
          a=fit(sub)
          cat(eff(a), AIC(a)-AIC(m)," ")
        }
        if(nrow(z)<nrow(na.omit(d[1:2]))) cat(eff(fit(na.omit(d[1:2])))," ")
        cat(eff(fit(z[-which.max(cooks.distance(m)),])))
        """
    )
    observed = []
    for i, t in enumerate(f["intervals"]):
        observed.extend(t[key] for key in ("estimate", "lower", "upper"))
        if i < 4:
            observed.append(f["comparison"]["deltaAic"][i])
    assert observed == pytest.approx(list(map(float, ref.split())), rel=2e-5, abs=1e-7)
    if not binary:
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill("Refit without solar")
        box.press("Enter")
        page.get_by_text("Original result verified", exact=False).wait_for()
        page.get_by_text("Complete rows · 111 → 116", exact=True).wait_for()
        assert len(posts) == 1
    page.reload()
    html = download(page, "Study report HTML")
    assert "ΔAIC" in html and html.index("<svg") < html.index("Competing explanations")
    assert "<title>Multivariable investigation · Solvio</title>" in html
    if binary:
        assert "changes whether the interval includes 1" in html
    assert attachment["run"]["output"] in html
    (tmp_path / "study.R").write_text(download(page, "Reproduce in R"))
    (tmp_path / "table.csv").write_bytes(csv_data)
    out = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "table.csv"], text=True, cwd=tmp_path
    )
    assert "predictorR" in out and "deletion" in out
    adjusted = next(line for line in out.splitlines() if line.startswith("adjusted "))
    assert float(adjusted.split()[1]) == pytest.approx(observed[0], rel=2e-5)
    page.get_by_role("button", name="Reproduce analysis").click()
    page.get_by_label("Original table").set_input_files(data)
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()
    assert len(posts) == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("binary", [False, True])
def test_pattern_investigation(chat, tmp_path, binary):
    """Compare both chat entry paths with independent lm/glm contrasts on public data."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("R required")
    page, posts = chat
    if binary and subprocess.call(
        ["Rscript", "--vanilla", "-e", "quit(status=!requireNamespace('MASS',quietly=TRUE))"]
    ):
        pytest.skip("MASS is unavailable")
    source = (
        "d=with(MASS::birthwt,data.frame(low,weight=lwt,age,smoking=smoke));"
        if binary
        else "d=with(datasets::airquality,data.frame(Ozone,Temp,Wind,summer=ifelse(Month %in% 6:8,'yes','no')));"
    )

    def r(expr):
        return subprocess.check_output(
            ["Rscript", "--vanilla", "-e", "options(digits=16);" + source + expr]
        )

    raw = r("write.csv(d,row.names=FALSE)")
    data = dict(name="table.csv", mimeType="text/csv", buffer=raw)
    box = page.get_by_role("textbox", name="Ask Solvio")
    if binary:
        page.set_viewport_size({"width": 390, "height": 844})
        box.fill(
            "Does weight predict low in my dataset adjusting for age and smoking? Investigate interactions, nonlinear effects and subgroup differences."
        )
        box.press("Enter")
        page.get_by_label("Planned analysis table").set_input_files(data)
    else:
        with page.expect_file_chooser() as picker:
            page.get_by_role("button", name="Attach a public", exact=False).click()
        picker.value.set_files(data)
        goal = page.get_by_role("textbox", name="Ask about this table")
        goal.fill("Regress Ozone on Temp adjusting for Wind and summer. Compare adjusted models.")
        goal.press("Enter")
    page.get_by_role("button", name="Confirm design and compare models").click()
    if not binary:
        page.get_by_role("button", name="Save chart and settings").click()
        page.get_by_role("button", name="Reproduce analysis").wait_for()
        box.fill(
            "Test these patterns together and compare predictive performance on held-out observations."
        )
        box.press("Enter")
        page.get_by_text("Original result verified", exact=False).wait_for()
    page.get_by_label("Inspect check").first.select_option("2")
    assert len(posts) == (0 if binary else 1)
    page.get_by_role(
        "button", name="Save chart and settings" if binary else "Save revision to chat"
    ).click()
    page.get_by_role("button", name="Reproduce analysis").last.wait_for()
    page.get_by_role("button", name="Conditional effects SVG").wait_for()
    assert len(posts) == (1 if binary else 2)
    attachment = posts[-1]["attachment"]
    f = attachment["figure"]
    assert attachment["run"]["settings"]["plan"]["patterns"] == "both"
    assert f["n"] == (189 if binary else 116)
    rows = f["comparison"]["checks"]
    assert [c["target"] for c in rows] == [0, 1, 2]
    assert sum(point["count"] for point in rows[2]["points"]) == f["n"]
    ref = r(
        (
            "fit=function(z) glm(y~.,family=binomial(),data=z,control=glm.control(epsilon=1e-14));"
            if binary
            else "fit=function(z) lm(y~.,data=z);"
        )
        + """
        d[[4]]=as.numeric(d[[4]]!=d[[4]][1])
        names(d)=c("y","x","a","g")
        z=na.omit(d)
        for(u in list(z,z[-which.max(cooks.distance(fit(z))),])) {
          checks=lapply(2:4,function(j) {
            m=fit(transform(u,product=u$x*u[[j]]))
            b=coef(m)
            t=coef(summary(m))["product",]
            pts=if(j==4) 0:1 else quantile(u[[j]],c(.25,.75))
            # Contrast the uncentered slopes with the full covariance matrix.
            w=cbind(1,pts*ifelse(j==2,2,1))
            choose=c("x","product")
            slope=as.vector(w%*%b[choose])
            crit=if(inherits(m,"glm")) qnorm(.975) else qt(.975,df.residual(m))
            half=crit*sqrt(diag(w%*%vcov(m)[choose,choose]%*%t(w)))
            c(t[1],t[4],slope,slope-half,slope+half)
          })
          cat(unlist(checks),p.adjust(sapply(checks,function(a) a[2]),"holm")," ")
        }"""
    )
    numbers = list(map(float, ref.split()))
    for offset, key in [(0, "test"), (27, "deletion")]:
        for i, c in enumerate(rows):
            t = c[key]
            j = offset + 8 * i
            assert t["estimate"] == pytest.approx(numbers[j], rel=1e-5)
            assert t["p"] == pytest.approx(numbers[j + 1], rel=1e-5)
            assert t["holm"] == pytest.approx(numbers[offset + 24 + i], rel=1e-5)
            if key == "test":
                for pos, field in enumerate(("estimate", "lower", "upper"), 1):
                    start = j + 2 * pos
                    assert [p[field] for p in c["points"]] == pytest.approx(
                        numbers[start : start + 2], rel=1e-5
                    )
    page.reload()
    svg = download(page, "Conditional effects SVG")
    assert "Holm p" in svg

    def latest(label):
        with page.expect_download() as event:
            page.get_by_role("button", name=label, exact=True).last.click()
        return event.value.path().read_text()

    html = latest("Study report HTML")
    assert html.count("<svg") >= 2 and "Primary curvature" in html
    assert "<button" not in html and "<select" not in html
    assert attachment["run"]["output"] in html
    (tmp_path / "study.R").write_text(latest("Reproduce in R"))
    (tmp_path / "table.csv").write_bytes(raw)
    out = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "table.csv"], text=True, cwd=tmp_path
    )
    adjusted = [float(line.split("Holm ")[1]) for line in out.splitlines() if "Holm " in line]
    assert adjusted == pytest.approx(numbers[24:27] + numbers[51:54], rel=1e-5)
    assert "Which patterns hold up together?" in html
    assert "Fold 5" in html and html.count("<svg") >= 3
    assert attachment["run"]["settings"]["plan"]["refine"] is True
    joint = f["comparison"]["refinement"]
    assert [term["target"] for term in joint["terms"]] == [0, 1, 2]
    folds = joint["validation"]["folds"]
    assert len(folds) == 5 and sum(fold["n"] for fold in folds) == f["n"]
    # Use uncentered products and independent fits in R for the joint coefficient tests.
    reference = r(
        (
            "fit=function(z) glm(y~.,family=binomial(),data=z,control=glm.control(epsilon=1e-14));"
            if binary
            else "fit=function(z) lm(y~.,data=z);"
        )
        + """
        d[[4]]=as.numeric(d[[4]]!=d[[4]][1])
        names(d)=c("y","x","a","g")
        z=na.omit(d)
        t=coef(summary(fit(transform(z,xx=x*x,xa=x*a,xg=x*g))))[5:7,]
        cat(t[,1],p.adjust(t[,4],"holm"))
    """
    )
    observed = [t[k] for k in ("estimate", "holm") for t in joint["terms"]]
    assert observed == pytest.approx(list(map(float, reference.split())), rel=1e-5, abs=1e-10)
    errors = [
        float(v)
        for line in out.splitlines()
        if line.startswith("Held-out ")
        for v in line.split()[2:]
    ]

    def pooled(values):
        mse = sum(v * fold["n"] for v, fold in zip(values, folds, strict=True)) / f["n"]
        return mse if binary else mse**0.5

    expected = [pooled([fold[k] for fold in folds]) for k in ("base", "joint")]
    expected.extend(pooled([fold["omitted"][i] for fold in folds]) for i in range(3))
    assert errors == pytest.approx(expected, rel=1e-6)
    assert ("Held-out Brier score" if binary else "Held-out RMSE") in html
    page.get_by_role("button", name="Reproduce analysis").last.click()
    page.get_by_label("Original table").set_input_files(data)
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()


@pytest.mark.django_db(transaction=True)
def test_pattern_investigation_sparse_subgroup(chat):
    """A small subgroup leaves the primary fit intact and prevents an unsupported plot."""
    page, posts = chat
    table = ["score,dose,site"]
    for i in range(64):
        dose = i % 13
        table.append(f"{2 * dose + i % 7},{dose},{int(i < 8)}")
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Does site modify the effect of dose on score in my dataset?")
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(name="table.csv", mimeType="text/csv", buffer="\n".join(table).encode())
    )
    page.get_by_role("button", name="Confirm design and compare models").click()
    page.get_by_text("All exploratory checks were withheld", exact=False).first.wait_for()
    assert not posts
    page.get_by_role("button", name="Save chart and settings").click()
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    assert posts[0]["attachment"]["figure"]["comparison"]["checks"] == [
        {"target": 1, "reason": "sparse"}
    ]
    assert not page.get_by_role("button", name="Conditional effects SVG").count()
    report = download(page, "Study report HTML")
    assert "Withheld" in report and "Too few observations" in report


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("binary", [False, True])
def test_external_cohort(chat, tmp_path, binary):
    """Two-file plumbing on disjoint public-data partitions, not external scientific evidence."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("R required")
    if binary and subprocess.call(
        ["Rscript", "--vanilla", "-e", "quit(status=!requireNamespace('MASS',quietly=TRUE))"]
    ):
        pytest.skip("MASS is unavailable")
    page, posts = chat
    data = (
        "d=with(MASS::birthwt,data.frame(low,weight=lwt,age,smoking=smoke));"
        if binary
        else "d=with(datasets::airquality,data.frame(Ozone,Temp,Wind));"
    )
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            data
            + """
         options(digits=16)
         hold=seq_len(nrow(d))%%3==0
         a=d[!hold,]
         b=d[hold,]
         write.csv(a,"first.csv",row.names=FALSE)
         write.table(b[rev(names(b))],"second.tsv",sep="\t",row.names=FALSE)
         a=na.omit(a)
         b=na.omit(b)
         """
            + (
                """
         base=glm(low~weight+age+smoking,data=a,family=binomial())
         p=predict(base,b,type="response")
         cat(mean((p-b$low)^2),mean(p),mean(b$low))
         """
                if binary
                else """
         joint=lm(Ozone~Temp*Wind+I(Temp^2),data=a)
         p=predict(joint,b)
         cat(sqrt(mean((p-b$Ozone)^2)),mean(p),mean(b$Ozone))
         """
            ),
        ],
        cwd=tmp_path,
        text=True,
    )
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Does weight predict low in my dataset adjusting for age and smoking? Compare adjusted models."
        if binary
        else "Regress Ozone on Temp in my dataset adjusting for Wind. Check interactions and curvature. Validate on another cohort."
    )
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(tmp_path / "first.csv")
    if binary:
        page.get_by_role("button", name="Confirm design and compare models").click()
        page.get_by_role("button", name="Save chart and settings").click()
        page.get_by_role("button", name="Reproduce analysis").wait_for()
        box.fill("Does this model replicate in an independent cohort?")
        box.press("Enter")
        page.get_by_role("button", name="Use table from this tab").click()
    if not binary:
        page.get_by_label("Validation table").set_input_files(tmp_path / "first.csv")
        page.get_by_role("checkbox", name="The cohorts have no participants", exact=False).check()
        page.get_by_role("button", name="Train and validate model").click()
        page.get_by_text("Choose a different validation file", exact=False).wait_for()
    page.get_by_label("Validation table").set_input_files(tmp_path / "second.tsv")
    page.get_by_role("checkbox", name="The cohorts have no participants", exact=False).check()
    page.get_by_role(
        "button", name="Validate on second cohort" if binary else "Train and validate model"
    ).click()
    page.get_by_label("External validation results").wait_for()
    assert page.get_by_role("button", name="Save chart only").count() == 0
    page.get_by_role(
        "button", name="Save revision to chat" if binary else "Save chart and settings"
    ).click()
    page.get_by_role("button", name="Reproduce analysis").nth(int(binary)).wait_for()
    assert len(posts) == 1 + int(binary)
    attachment = posts[-1]["attachment"]
    result = attachment["figure"]["external"]
    assert [result[k] for k in ("score", "predicted", "observed")] == pytest.approx(
        list(map(float, reference.split())), rel=1e-5
    )
    assert "first.csv" not in str(attachment) and "second.tsv" not in str(attachment)
    page.reload()

    def latest(label):
        with page.expect_download() as event:
            page.get_by_role("button", name=label, exact=True).last.click()
        return event.value.path().read_text()

    assert "Population differences" in latest("Study report HTML")
    assert "External " in latest("Validation SVG")
    assert "confidence intervals" in latest("Odds ratio SVG" if binary else "Coefficient SVG")
    (tmp_path / "study.R").write_text(latest("Reproduce in R"))
    exported = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "first.csv", "second.tsv"], cwd=tmp_path, text=True
    )
    scores = next(line for line in exported.splitlines() if line.startswith("External scores"))
    assert list(map(float, scores.split()[2:])) == pytest.approx(
        [result["constant"], result["additive"], result["score"], *result["omitted"]], rel=1e-6
    )
    page.get_by_role("button", name="Reproduce analysis").last.click()
    page.get_by_label("Original table").set_input_files(tmp_path / "first.csv")
    page.get_by_label("Validation table").set_input_files(tmp_path / "first.csv")
    page.get_by_text("Validation fingerprint differs", exact=False).wait_for()
    page.get_by_label("Validation table").set_input_files(tmp_path / "second.tsv")
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("binary", [False, True])
def test_transport_chat(chat, tmp_path, binary):
    """Test separate populations or disjoint partitions, independent reference fits and replay."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("R required")
    if binary and subprocess.call(
        ["Rscript", "--vanilla", "-e", "quit(status=!requireNamespace('MASS',quietly=TRUE))"]
    ):
        pytest.skip("MASS is unavailable")
    page, posts = chat
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            "options(digits=16);"
            + (
                """
      d=with(MASS::birthwt,data.frame(low,weight=lwt,age,smoking=smoke))
      g=seq_len(nrow(d))%%4
      a=d[g<2,]; b=d[g==2,]; t=d[g==3,]
      m=glm(low~weight+age+smoking,data=a,family=binomial())
      x=predict(m,b); z=predict(m,t)
      h=glm(b$low~offset(x),family=binomial())
      k=glm(b$low~x,family=binomial())
      score=function(p) mean((t$low-plogis(p))^2)
    """
                if binary
                else """
      d=with(iris,data.frame(width=Petal.Width,length=Petal.Length,depth=Sepal.Width,size=Sepal.Length))
      a=d[1:50,]; b=d[51:100,]; t=d[101:150,]
      m=lm(width~length+depth+size,a)
      x=predict(m,b); z=predict(m,t)
      h=lm(b$width~offset(x))
      k=lm(b$width~x)
      score=function(p) sqrt(mean((t$width-p)^2))
    """
            )
            + """
      write.csv(a,"train.csv",row.names=FALSE)
      write.table(b[rev(names(b))],"cal.tsv",sep="\t",row.names=FALSE)
      write.csv(t,"test.csv",row.names=FALSE)
      cat(score(z),score(z+coef(h)[1]),score(coef(k)[1]+coef(k)[2]*z))
    """,
        ],
        cwd=tmp_path,
        text=True,
    )
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Does weight predict low in my dataset adjusting for age and smoking? Validate on another cohort."
        if binary
        else "Regress width on length in my dataset adjusting for depth and size. Recalibrate in a second cohort and test on a third cohort."
    )
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(tmp_path / "train.csv")
    if binary:
        page.get_by_label("Validation table").set_input_files(tmp_path / "cal.tsv")
        page.get_by_role("checkbox", name="The cohorts have no participants", exact=False).check()
        page.get_by_role("button", name="Train and validate model").click()
        page.get_by_role("button", name="Save chart and settings").click()
        page.get_by_role("button", name="Reproduce analysis").wait_for()
        box.fill("Recalibrate this model and check if it improves in a third cohort.")
        box.press("Enter")
        page.get_by_role("button", name="Use table from this tab").click()
    page.get_by_label("Calibration table").set_input_files(tmp_path / "cal.tsv")
    page.get_by_label("Test table", exact=True).set_input_files(tmp_path / "test.csv")
    page.get_by_role("checkbox", name="All three cohorts", exact=False).check()
    page.get_by_role("button", name="Recalibrate and test model").click()
    page.get_by_text("How was the correction chosen?", exact=True).wait_for()
    page.get_by_role(
        "button", name="Save revision to chat" if binary else "Save chart and settings"
    ).click()
    page.get_by_role("button", name="Reproduce analysis").nth(int(binary)).wait_for()
    assert len(posts) == 1 + int(binary)
    attachment = posts[-1]["attachment"]
    result = attachment["figure"]["transport"]
    if not binary:
        assert "Extrapolation" in attachment["text"]
        assert result["test"]["outside"] == 50
        assert result["correction"]["method"] == "offset"
        assert result["correction"]["comparison"]["wins"] == 3
        assert result["reference"] < result["score"] < result["test"]["score"]
    assert "test.csv" not in str(attachment)
    ref = list(map(float, reference.split()))
    assert result["test"]["score"] == pytest.approx(ref[0])
    assert result["score"] == pytest.approx(
        ref[1 if result["correction"]["method"] == "offset" else 2]
    )
    page.reload()

    def latest(label):
        with page.expect_download() as event:
            page.get_by_role("button", name=label, exact=True).last.click()
        return event.value.path().read_text()

    assert "Recalibrated" in latest("Validation SVG")
    assert "How was the correction chosen?" in latest("Study report HTML")
    (tmp_path / "study.R").write_text(latest("Reproduce in R"))
    exported = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "train.csv", "cal.tsv", "test.csv"],
        cwd=tmp_path,
        text=True,
    )
    for label, expected in [
        (
            "Third cohort",
            [
                result["test"]["score"],
                result["score"],
                result["predicted"],
                result["gain"],
                result["margin"],
            ],
        ),
        ("Training reference", [result["reference"]]),
        ("Frozen correction", [result["correction"]["intercept"], result["correction"]["slope"]]),
    ]:
        line = next(line for line in exported.splitlines() if line.startswith(label))
        assert list(map(float, line.split()[2:])) == pytest.approx(expected, rel=1e-5, abs=1e-8)
    page.get_by_role("button", name="Reproduce analysis").last.click()
    page.get_by_label("Original table").set_input_files(tmp_path / "train.csv")
    page.get_by_label("Calibration table").set_input_files(tmp_path / "cal.tsv")
    page.get_by_label("Test table", exact=True).set_input_files(tmp_path / "cal.tsv")
    page.get_by_text("Test fingerprint differs", exact=False).wait_for()
    page.get_by_label("Test table", exact=True).set_input_files(tmp_path / "test.csv")
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("binary", [False, True])
def test_site_chat(chat, tmp_path, binary):
    """Public partitions exercise both loss scales, ordinal site keys and independent R fits."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("R required")
    if binary and subprocess.call(
        ["Rscript", "--vanilla", "-e", "quit(status=!requireNamespace('MASS',quietly=TRUE))"]
    ):
        pytest.skip("MASS is unavailable")
    page, posts = chat
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            "options(digits=16);"
            + (
                """
            d=with(MASS::birthwt,data.frame(low,weight=lwt,age,smoking=smoke))
            g=seq_len(nrow(d))%%4
            a=d[g<2,]; b=d[g>=2,]; b$site=paste0("private",g[g>=2])
            model=glm(low~weight+age+smoking,data=a,family=binomial())
            loss=(b$low-predict(model,b,type="response"))^2
            metric=mean
            """
                if binary
                else """
            d=with(iris,data.frame(width=Petal.Width,length=Petal.Length,depth=Sepal.Width,size=Sepal.Length))
            a=d[1:50,]; b=d[51:150,]; b$site=iris$Species[51:150]
            model=lm(width~length+depth+size,a)
            loss=(b$width-predict(model,b))^2
            metric=function(x) sqrt(mean(x))
            """
            )
            + """
            write.csv(a,"train.csv",row.names=FALSE)
            write.table(b[rev(names(b))],"sites.tsv",sep="\t",row.names=FALSE)
            cat(metric(loss),sapply(unique(b$site),function(k) metric(loss[b$site==k])))
            """,
        ],
        cwd=tmp_path,
        text=True,
    )
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Does weight predict low in my dataset adjusting for age and smoking? Validate on another cohort."
        if binary
        else "Regress width on length in my dataset adjusting for depth and size. Compare model performance across sites."
    )
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(tmp_path / "train.csv")
    page.get_by_label("Validation table").set_input_files(tmp_path / "sites.tsv")
    page.get_by_role("checkbox", name="The cohorts have no participants", exact=False).check()
    if binary:
        page.get_by_role("button", name="Train and validate model").click()
        page.get_by_role("button", name="Save chart and settings").click()
        page.get_by_role("button", name="Reproduce analysis").wait_for()
        box.fill("How well does this model generalize across hospitals?")
        box.press("Enter")
        page.get_by_role("button", name="Use table from this tab").click()
        page.get_by_label("Validation table").set_input_files(tmp_path / "sites.tsv")
    page.get_by_text("Local key", exact=False).wait_for()
    page.get_by_role("button", name="Compare sites", exact=True).click()
    page.get_by_text("Where does the model lose accuracy?", exact=True).wait_for()
    page.get_by_role(
        "button", name="Save revision to chat" if binary else "Save chart and settings"
    ).click()
    page.get_by_role("button", name="Reproduce analysis").nth(int(binary)).wait_for()
    assert len(posts) == 1 + int(binary)
    attachment = posts[-1]["attachment"]
    assert all(
        label not in str(attachment)
        for label in ["versicolor", "virginica", "private2", "private3", "sites.tsv"]
    )
    f = attachment["figure"]
    rows = [g["stats"] for g in f["sites"]["groups"]]
    assert [f["external"]["score"], *[r["score"] for r in rows]] == pytest.approx(
        list(map(float, reference.split()))
    )
    page.reload()

    def latest(label):
        with page.expect_download() as event:
            page.get_by_role("button", name=label, exact=True).last.click()
        return event.value.path().read_text()

    assert "by site" in latest("Validation SVG")
    assert "Where does the model lose accuracy?" in latest("Study report HTML")
    (tmp_path / "study.R").write_text(latest("Reproduce in R"))
    exported = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "train.csv", "sites.tsv"], cwd=tmp_path, text=True
    )
    for i, row in enumerate(rows, 1):
        line = next(
            line for line in exported.splitlines() if line.startswith(f"Site comparison {i} ")
        )
        assert list(map(float, line.split()[3:])) == pytest.approx(
            [row["score"], row["gap"], row["margin"]], rel=1e-5, abs=1e-8
        )
    page.get_by_role("button", name="Reproduce analysis").last.click()
    page.get_by_label("Original table").set_input_files(tmp_path / "train.csv")
    page.get_by_label("Validation table").set_input_files(tmp_path / "sites.tsv")
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()


def check_prediction_replay(replay, strategies):
    def compare(prefix, expected):
        line = next(row for row in replay.splitlines() if row.startswith(prefix))
        assert list(map(float, line[len(prefix) :].split())) == pytest.approx(expected, abs=1e-7)

    if selection := strategies.get("selection"):
        if selection.get("selected"):
            compare(
                "Frozen fill " + selection["selected"],
                [selection["n"], *[x["score"] for x in selection["methods"]]],
            )
            if test := selection.get("test"):
                compare("Selected fill test", [test["score"], test["gain"], test["margin"]])
        else:
            compare("No calibration selection", [selection["n"]])
    r = strategies["ridge"]
    compare("Ridge calibration", r["calibration"])
    compare("Ridge test", [r["penalty"], r["score"], r["gain"], r["margin"]])
    if m := strategies["missing"].get("scores"):
        if mi := m.get("multiple"):
            compare("Multiple imputation", [mi["score"], mi["gain"], mi["margin"]])
        else:
            assert "Donor support insufficient" in replay


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not os.getenv("SOLVIO_TEST_HEART_ARCHIVE"), reason="requires UCI Heart Disease and R survival"
)
@pytest.mark.parametrize("dataset", ["heart", "lung"])
def test_institution_chat(chat, tmp_path, dataset):
    """Separate sources for training, calibration and two test sites. No clinical use."""
    import hashlib
    import subprocess
    from pathlib import Path

    archive = Path(os.environ["SOLVIO_TEST_HEART_ARCHIVE"])
    assert (
        hashlib.sha256(archive.read_bytes()).hexdigest()
        == "b17cd273da9ce1caa4710fce80227ea454d4dbf9fcbc8e6a9121672751563adc"
    )
    subprocess.run(
        [
            "Rscript",
            "--vanilla",
            Path(__file__).with_name("institution_reference.R"),
            archive,
            tmp_path,
        ],
        check=True,
    )
    root = tmp_path / dataset
    page, posts = chat
    follow = dataset == "lung"
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Regress rating on clinician in my dataset adjusting for age and sex. Validate on another cohort."
        if follow
        else "Does pulse predict disease in my dataset adjusting for age and sex? Compare alternative models and missing-data strategies across hospitals."
    )
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(root / "train.csv")
    if follow:
        page.get_by_label("Validation table").set_input_files(root / "calibration.csv")
        page.get_by_role("checkbox", name="The cohorts have no participants", exact=False).check()
        page.get_by_role("button", name="Train and validate model").click()
        page.get_by_role("button", name="Save chart and settings").click()
        page.get_by_role("button", name="Reproduce analysis").wait_for()
        box.fill(
            "Test alternative model specifications and population differences across new sites."
        )
        box.press("Enter")
        page.get_by_role("button", name="Use table from this tab").click()
    page.get_by_label("Calibration table").set_input_files(root / "calibration.csv")
    page.get_by_label("Test table", exact=True).set_input_files(root / "test.csv")
    page.get_by_text("Local key", exact=False).wait_for()
    # Distinct source cohorts are a benchmark assumption. No cross-site IDs are supplied.
    page.get_by_role("checkbox", name="All three cohorts", exact=False).check()
    page.get_by_role("button", name="Compare models on independent data", exact=True).click()
    page.get_by_text("What changed at each site?", exact=True).wait_for()
    page.get_by_role(
        "button", name="Save revision to chat" if follow else "Save chart and settings"
    ).click()
    page.get_by_role("button", name="Reproduce analysis").nth(int(follow)).wait_for()
    assert len(posts) == 1 + int(follow)
    attachment = posts[-1]["attachment"]
    assert all(
        label not in str(attachment)
        for label in ["switzerland", "hungarian", "cleveland", "test.csv", "calibration.csv"]
    )
    assert ("pooled change is uncertain" if follow else "Error increased overall") in attachment[
        "text"
    ]
    if follow:
        assert "Site 2 had the highest corrected RMSE" in attachment["text"]
        assert "Site 1 had the largest observed MSE increase" in attachment["text"]
        assert "12.31005 to 12.31254" in attachment["text"]
    assert "bias reversed direction" in attachment["text"]
    figure = attachment["figure"]
    t = figure["transport"]
    groups = figure["sites"]["groups"]
    with (root / "reference.csv").open() as f:
        ref = list(csv.DictReader(f))
    for row, before, after, n in [
        (ref[0], t["test"], t, t["test"]["n"]),
        *[
            (r, g["stats"], g["stats"]["correction"], g["n"])
            for r, g in zip(ref[1:], groups, strict=True)
        ],
    ]:
        assert [
            n,
            before["score"],
            before["constant"],
            before["predicted"] - before["observed"],
            after["score"],
            after["predicted"] - before["observed"],
            after["se"] if "se" in after else t["margin"] / 1.96,
        ] == pytest.approx(
            [
                float(row[k])
                for k in ("n", "score", "baseline", "bias", "corrected", "newBias", "se")
            ],
            abs=1e-7,
        )
    page.reload()

    def latest(label):
        with page.expect_download() as event:
            page.get_by_role("button", name=label, exact=True).last.click()
        return event.value.path().read_text()

    svg = latest("Validation SVG")
    report = latest("Study report HTML")
    assert "Mean squared error reduction" in svg and "What changed at each site?" in report
    (root / "study.R").write_text(latest("Reproduce in R"))
    replay = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "train.csv", "calibration.csv", "test.csv"],
        cwd=root,
        text=True,
    )
    strategies = t["strategies"]
    check_prediction_replay(replay, strategies)
    assert "Did a different model generalize better?" in report

    def compare_line(prefix, expected):
        line = next(row for row in replay.splitlines() if row.startswith(prefix))
        assert list(map(float, line[len(prefix) :].split())) == pytest.approx(expected, abs=1e-7)

    for candidate in strategies["candidates"]:
        compare_line("Calibration candidate " + candidate["model"], [candidate["score"]])
    a = strategies["alternative"]
    compare_line("Test alternative " + a["model"], [a["score"], a["gain"], a["margin"]])
    missing = strategies["missing"]
    compare_line("Additional rows", [missing["n"]])
    if not follow:
        assert missing["n"] == 54
        compare_line(
            "Missing predictors",
            [missing["scores"][key] for key in ("median", "mean", "constant", "gain", "margin")],
        )
    if p := strategies.get("population"):
        c, test = p["calibration"], p["test"]
        w = c["high"]["n"] / figure["external"]["n"]
        mix = (test["high"]["n"] / t["test"]["n"] - w) * (test["high"]["mse"] - test["low"]["mse"])
        within = sum(
            weight * (test[k]["mse"] - c[k]["mse"]) for k, weight in (("low", 1 - w), ("high", w))
        )
        compare_line("Population MSE", [mix, within])
    for i, r in enumerate(ref[1:], 1):
        line = next(line for line in replay.splitlines() if line.startswith(f"Site update {i} "))
        alt = groups[i - 1]["stats"]["alternative"]
        compare_line(f"Site alternative {i} ", [alt["score"], alt["se"]])
        bias = float(r["bias"]) ** 2 - float(r["newBias"]) ** 2
        assert list(map(float, line.split()[3:])) == pytest.approx(
            [
                float(r["corrected"]),
                groups[i - 1]["stats"]["correction"]["predicted"],
                float(r["gain"]),
                3 * float(r["se"]),
                bias,
                float(r["gain"]) - bias,
            ],
            abs=1e-7,
        )
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= 390")
    (root / "report.html").write_text(report)
    (root / "chart.svg").write_text(svg)
    (root / "aggregate.json").write_text(json.dumps(attachment))
    page.get_by_role("img", name="Change in prediction error by test site").last.screenshot(
        path=str(root / "mobile.png")
    )
    page.get_by_role("button", name="Reproduce analysis").last.click()
    page.get_by_label("Original table").set_input_files(root / "train.csv")
    page.get_by_label("Calibration table").set_input_files(root / "calibration.csv")
    page.get_by_label("Test table", exact=True).set_input_files(root / "test.csv")
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()


@pytest.mark.django_db(transaction=True)
def test_temporal_generalization_chat(chat, tmp_path, monkeypatch):
    """Previously unseen time split with natural predictor missingness and a separate R fit."""
    import shutil
    import subprocess
    from pathlib import Path

    if not shutil.which("Rscript") or subprocess.call(
        ["Rscript", "--vanilla", "-e", "quit(status=!requireNamespace('survival',quietly=TRUE))"]
    ):
        pytest.skip("requires R with survival")
    subprocess.run(
        ["Rscript", "--vanilla", Path(__file__).with_name("temporal_reference.R"), tmp_path],
        check=True,
    )
    with (tmp_path / "reference.csv").open() as f:
        ref = next(csv.DictReader(f))
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Regress kappa on creatinine in my dataset adjusting for age and sex. Compare ridge regression and multiple imputation on an independent cohort."
    )
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(tmp_path / "train.csv")
    page.get_by_label("Calibration table").set_input_files(tmp_path / "calibration.csv")
    page.get_by_label("Test table", exact=True).set_input_files(tmp_path / "test.csv")
    page.get_by_role("checkbox", name="All three cohorts", exact=False).check()
    page.get_by_role("button", name="Compare models on independent data").click()
    page.get_by_text("Did a different model generalize better?", exact=True).wait_for()
    page.get_by_role("button", name="Save chart and settings").click()
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    item = posts[-1]["attachment"]
    (tmp_path / "aggregate.json").write_text(json.dumps(item))
    t = item["figure"]["transport"]
    s = t["strategies"]
    a = s["alternative"]
    m = s["missing"]["scores"]
    assert a["model"] == ref["choice"]
    assert m["constant"] == pytest.approx(float(ref["constant"]))
    assert "Neither beat the training mean" in item["text"]
    assert [
        item["figure"]["n"],
        item["figure"]["external"]["n"],
        t["test"]["n"],
        t["test"]["score"],
        a["score"],
        a["gain"],
        a["margin"],
        s["missing"]["n"],
        m["median"],
        m["mean"],
        m["gain"],
        m["margin"],
    ] == pytest.approx(
        [
            float(ref[k])
            for k in (
                "train",
                "calibration",
                "n",
                "original",
                "alternative",
                "gain",
                "margin",
                "missing",
                "median",
                "average",
                "extraGain",
                "extraMargin",
            )
        ],
        abs=1e-7,
    )
    page.reload()
    for label, name in [
        ("Study report HTML", "report.html"),
        ("Reproduce in R", "study.R"),
        ("Validation SVG", "chart.svg"),
    ]:
        with page.expect_download() as event:
            page.get_by_role("button", name=label, exact=True).last.click()
        event.value.save_as(tmp_path / name)
    replay = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "train.csv", "calibration.csv", "test.csv"],
        cwd=tmp_path,
        text=True,
    )
    assert "Ridge" in (tmp_path / "chart.svg").read_text()
    check_prediction_replay(replay, t["strategies"])
    for prefix, values in [
        ("Test alternative " + a["model"], [a["score"], a["gain"], a["margin"]]),
        ("Missing predictors", [m["median"], m["mean"], m["constant"], m["gain"], m["margin"]]),
    ]:
        line = next(row for row in replay.splitlines() if row.startswith(prefix))
        assert list(map(float, line[len(prefix) :].split())) == pytest.approx(values, abs=1e-7)

    # Ask in the same chat after reload. A confidently incorrect draft must stay private.
    async def wrong_direction(*args, **kwargs):
        yield '{"first":"ridge","claims":{"ridge":"lower"},"comment":"Invented assertion"}'

    def allow_review(route):
        data = route.request.post_data_json
        posts.append(data)
        if data["mode"] == "chat":
            return route.continue_()
        return route.abort()

    monkeypatch.setattr("solvio.agent.generate", wrong_direction)
    page.route("**/api/chat", allow_review)
    box.fill("Did ridge regression help on the test cohort?")
    box.press("Enter")
    page.get_by_text("Conclusions calculated from saved scores", exact=False).first.wait_for()
    assert "Invented assertion" not in page.locator("body").inner_text()
    assert "Ridge (λ 0.1) vs original" in page.locator("body").inner_text()
    assert posts[-1].get("analysisRef") and not posts[-1].get("attachment")
    box.fill("What about multiple imputation?")
    box.press("Enter")
    page.get_by_text("Conclusions calculated from saved scores", exact=False).nth(1).wait_for()
    assert posts[-1]["analysisRef"] == posts[-2]["analysisRef"]
    assert "showed no clear error difference from mean fill" in page.locator("body").inner_text()
    box.fill("Which missing-data strategy was selected?")
    box.press("Enter")
    page.get_by_text("Conclusions calculated from saved scores", exact=False).nth(2).wait_for()
    assert (
        "showed no clear error difference from constant training mean"
        in page.locator("body").inner_text()
    )
    assert posts[-1]["analysisRef"] == posts[-2]["analysisRef"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("binary", [False, True])
def test_pooled_regression_chat(chat, tmp_path, binary, monkeypatch):
    """Real gaps in airquality and controlled nested gaps in two birthwt predictors."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Needs R")
    source = subprocess.run(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
        if(!requireNamespace("MASS",quietly=TRUE)) quit(status=77)
        x <- MASS::birthwt
        d <- data.frame(low=x$low,smoking=x$smoke,age=x$age,weight=x$lwt)
        d$age[seq(1,nrow(d),10)] <- NA
        d$weight[seq(1,nrow(d),5)] <- NA
        d$low[nrow(d)] <- NA
        write.csv(d,row.names=FALSE)
    """
            if binary
            else 'write.csv(airquality[c("Temp","Ozone","Wind")],row.names=FALSE)',
        ],
        capture_output=True,
    )
    if source.returncode == 77:
        pytest.skip("Needs MASS")
    source.check_returncode()
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Regress low on smoking in my CSV adjusting for age and weight. Use multiple imputation and pool the estimates."
        if binary
        else "Regress Temp on Ozone in my table adjusting for Wind. Handle missing data."
    )
    box.press("Enter")
    (tmp_path / "input.csv").write_bytes(source.stdout)
    page.get_by_label("Planned analysis table").set_input_files(tmp_path / "input.csv")
    page.get_by_role("button", name="Fit and pool 20 models").click()
    page.get_by_role("button", name="Save chart and settings").click()
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    item = posts[-1]["attachment"]
    (tmp_path / "aggregate.json").write_text(json.dumps(item))
    f = item["figure"]
    assert f["n"] == (188 if binary else 153)
    assert f["pool"]["complete"] == (150 if binary else 116)
    assert f["pool"]["excluded"] == int(binary)
    assert f["pool"]["draws"] == 20
    assert [x["missing"] for x in f["pool"]["terms"]] == ([0, 19, 38] if binary else [37, 0])
    page.reload()
    for label, name in [
        ("Study report HTML", "report.html"),
        ("Reproduce in R", "study.R"),
        ("Odds ratio SVG" if binary else "Coefficient SVG", "chart.svg"),
    ]:
        page.get_by_role("button", name=label, exact=True).wait_for()
        (tmp_path / name).write_text(download(page, label))
    assert "Between variance" in (tmp_path / "report.html").read_text()
    replay = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "input.csv"], cwd=tmp_path, text=True
    )
    lines = [row.split()[2:] for row in replay.splitlines() if row.startswith("Pooled ")]
    for row, term, stats in zip(lines, f["intervals"], f["pool"]["terms"], strict=True):
        expected = [term[k] for k in ("estimate", "lower", "upper")] + [
            stats[k] for k in ("within", "between", "df")
        ]
        assert list(map(float, row)) == pytest.approx(expected, rel=1e-6, abs=1e-10)

    check_interval_reply(
        page,
        posts,
        monkeypatch,
        "Interpret the pooled results.",
        "direction remains uncertain" if binary else "interval lies above 0",
    )


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("dataset", ["full", "partial"])
def test_mixed_trajectory_chat(chat, tmp_path, dataset, monkeypatch):
    """Real repeated measures and deliberately introduced gaps, through chat and R."""
    import shutil
    import subprocess
    from pathlib import Path

    if not shutil.which("Rscript"):
        pytest.skip("Requires R")
    command = ["Rscript", "--vanilla"]
    prepare = Path(__file__).with_name("mixed_reference.R")
    result = subprocess.run([*command, prepare, tmp_path])
    if result.returncode == 77:
        pytest.skip("Requires nlme")
    result.check_returncode()
    data = tmp_path / f"{dataset}.csv"
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Fit a longitudinal mixed-effects model for distance by age and sex in my CSV. Check informative dropout and plot the trajectories."
    )
    box.press("Enter")
    page.get_by_role("button", name="Review settings", exact=True).click()
    page.get_by_label("Planned analysis table").set_input_files(data)
    page.get_by_label("Time unit", exact=True).fill("years")
    page.get_by_label("Outcome unit", exact=True).fill("mm")
    page.get_by_role("checkbox", name="I checked the continuous outcome", exact=False).check()
    page.get_by_role("button", name="Verify and save to chat").click()
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    item = posts[-1]["attachment"]
    (tmp_path / "aggregate.json").write_text(json.dumps(item))
    assert "M01" not in json.dumps(posts) and "F01" not in json.dumps(posts)
    f = item["figure"]
    a, b = f["arms"]
    assert [a["gap"], b["gap"]] == ([1, 1] if dataset == "partial" else [0, 0])
    assert a["visits"][-1]["terminal"] == (3 if dataset == "partial" else 0)
    page.get_by_label("Inspect a measurement").select_option("7")
    for name, button in [
        ("study.R", "Reproduce in R"),
        ("report.html", "Study report HTML"),
        ("trajectory.svg", "Trajectory SVG"),
    ]:
        (tmp_path / name).write_text(download(page, button))
    if dataset == "partial":
        (tmp_path / "dropout.svg").write_text(download(page, "Dropout sensitivity SVG"))
        assert "Shift to reach zero" in (tmp_path / "dropout.svg").read_text()
    assert "distance (mm)" in (tmp_path / "trajectory.svg").read_text()
    assert "Observed at each visit" in (tmp_path / "trajectory.svg").read_text()
    assert "Intraclass correlation" in (tmp_path / "report.html").read_text()
    reference = subprocess.check_output([*command, tmp_path / "study.R", data], text=True)
    row = next(line.split() for line in reference.splitlines() if line.startswith("Contrast "))
    assert [float(row[i]) for i in [1, 3, 6]] == pytest.approx(
        [b["change"] - a["change"], (b["v11"] + a["v11"]) ** 0.5, f["noise"]], rel=1e-5
    )
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").click()
    page.get_by_label("Original table").set_input_files(data)
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()
    page.reload()

    def forbidden(*args, **kwargs):
        raise AssertionError("No inference needed to check saved estimates")

    monkeypatch.setattr("solvio.agent.generate", forbidden)

    def guard(route):
        payload = route.request.post_data_json
        posts.append(payload)
        return (
            route.continue_()
            if payload.get("analysisRef") and payload["mode"] == "chat"
            else route.abort()
        )

    page.route("**/api/chat", guard)
    box.fill("Could informative dropout reverse this result?")
    box.press("Enter")
    page.get_by_text("I checked the random-intercept model", exact=False).last.wait_for()
    assert (
        "3.454" in page.locator("body").inner_text()
        if dataset == "partial"
        else "No terminal shift applies" in page.locator("body").inner_text()
    )
    assert posts[-1]["analysisRef"] and not posts[-1].get("attachment")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "dataset,winner",
    [
        ("Oxboys", "splineSlope"),
        ("Orthodont", "linear"),
        ("masked", "linear"),
        ("absent", "linear"),
        ("oxmask", "splineSlope"),
        ("external", "splineSlope"),
        ("followup", "splineSlope"),
    ],
)
def test_trajectory_comparison(chat, tmp_path, dataset, winner, monkeypatch):
    """Run the downloaded script on the same public data as the browser."""
    import shutil
    import subprocess
    from copy import deepcopy
    from math import sqrt

    from solvio.access import Attachment
    from solvio.trajectory import Trajectory

    if not shutil.which("Rscript"):
        pytest.skip("Requires R")
    command = ["Rscript", "--vanilla"]
    prepare = tmp_path / "prepare.R"
    ox = dataset in {"Oxboys", "oxmask"}
    name = "Oxboys" if ox else "Orthodont"
    mask = ""
    if dataset == "oxmask":
        mask = """id <- as.integer(as.character(d$Subject))
d$height[(id%%5==1 & d$Occasion=="9") | (id%%6==0 & d$Occasion=="4")] <- NA"""
    if dataset in {"masked", "absent"}:
        mask = """d$distance[(d$age==14 & d$Subject %in% c("M01","M02","M03","F06","F07","F09")) |
           (d$age==10 & d$Subject %in% c("M04","F01"))] <- NA"""
        if dataset == "absent":
            mask += "\nd <- na.omit(d)"
    prepare.write_text(f"""if (!requireNamespace("nlme",quietly=TRUE)) quit(status=77)
d <- as.data.frame(nlme::{name})
{mask}
write.csv(d,"data.csv",row.names=FALSE)
""")
    external = dataset == "external"
    growth = external or dataset == "followup"
    if growth:
        from hashlib import sha256
        from pathlib import Path

        if not os.environ.get("SOLVIO_TEST_GROWTH"):
            pytest.skip("Provide the two pinned sitar files in SOLVIO_TEST_GROWTH")
        for filename, digest in [
            ("berkeley.rda", "0e32e47ea1b9076ff4e46cea7d10f7a8b2efe7c369635ef329f0110856ce5d6e"),
            ("heights.rda", "90a059f8e7c0673bb0f576ec69b6addf705bb035b56483d58e4940d06d2fcf71"),
        ]:
            content = (Path(os.environ["SOLVIO_TEST_GROWTH"]) / filename).read_bytes()
            assert sha256(content).hexdigest() == digest
            (tmp_path / filename).write_bytes(content)
        shutil.copyfile(Path(__file__).with_name("longitudinal_reference.R"), prepare)
    result = subprocess.run([*command, prepare], cwd=tmp_path)
    if result.returncode == 77:
        pytest.skip("Requires nlme")
    result.check_returncode()
    data = tmp_path / ("training.csv" if growth else "data.csv")
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    outcome = "height" if ox or growth else "distance"
    box.fill(
        f"Compare longitudinal models for {outcome} by age in my CSV. Try splines and random slopes, cross-validate by participant and check for informative dropout."
        + (" Validate on an external cohort." if external else "")
    )
    box.press("Enter")
    page.get_by_role("button", name="Review settings", exact=True).click()
    page.get_by_label("Planned analysis table").set_input_files(data)
    page.get_by_label("Time unit", exact=True).fill("standardized" if ox else "years")
    page.get_by_label("Outcome unit", exact=True).fill("cm" if ox or growth else "mm")
    if external:
        page.get_by_label("Validation table").set_input_files(tmp_path / "validation.csv")
        page.get_by_role("checkbox", name="The cohorts have no participants", exact=False).check()
    if dataset == "absent":
        page.get_by_role("checkbox", name="Everyone was scheduled", exact=False).check()
    page.get_by_role("checkbox", name="I checked the continuous outcome", exact=False).check()
    page.get_by_text("Participant trajectories · local only").click()
    if ox:
        slopes = {}
        selector = page.get_by_label("Inspect a participant locally", exact=False)
        for ident in selector.locator("option").all_text_contents():
            selector.select_option(label=ident)
            detail = page.get_by_text("Estimated slope deviation", exact=False).inner_text()
            slopes[ident] = float(detail.split(" · ")[1].split()[0])
    page.get_by_role("button", name="Verify and save to chat").click()
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    if dataset == "followup":
        original = posts[-1]["attachment"]["figure"]
        box.fill("Can you validate this on a second cohort?")
        box.press("Enter")
        page.get_by_role("button", name="Use table from this tab").click()
        page.get_by_label("Validation table").set_input_files(tmp_path / "validation.csv")
        page.get_by_role("checkbox", name="The cohorts have no participants", exact=False).check()
        page.get_by_role("button", name="Validate on second cohort").click()
        page.get_by_role("button", name="Save revision to chat").click()
        page.get_by_role("button", name="Reproduce analysis").nth(1).wait_for()
        updated = posts[-1]["attachment"]["figure"]
        assert updated["fits"] == original["fits"]
        assert "external" not in original
        assert updated["external"][0]["participants"] == 12
        return
    item = posts[-1]["attachment"]
    assert all(v not in json.dumps(posts) for v in ["M01", "F01", "individuals"])
    (tmp_path / "aggregate.json").write_text(json.dumps(item))
    f = item["figure"]
    assert f["kind"] == "trajectory" and f["selected"] == winner
    assert len(f["fits"]) == (6 if ox or growth else 4)
    from solvio.domain_evidence import local

    checked = Trajectory.model_validate(f)
    robustness = local(item)
    assert "Held-out RMSE" in robustness
    if checked.pooled:
        assert "Pooled estimates" in robustness
    folds = checked.check.folds
    assert len(folds) == 5
    if dataset == "oxmask":
        assert sum(v.outside for v in folds) == 1
        assert checked.check.missing.blocks[0].gaps == 4
        assert checked.check.missing.blocks[0].terminal == 6
    if dataset in {"masked", "absent"}:
        assert checked.omitted == (0 if dataset == "absent" else 8)
        assert sum(p.terminal for p in checked.check.missing.blocks) == 6
        page.get_by_text("Could missing visits change the direction?").click()
        page.get_by_label("Maximum shift in residual SD").fill("3")
        page.get_by_text("Both patterns", exact=False).filter(
            has_text="Includes zero"
        ).last.wait_for()
        page.get_by_text(
            "The interval conclusion depends on the missing outcomes.", exact=False
        ).first.wait_for()
    if checked.pooled:
        for key in ("estimates", "variances", "pooled"):
            altered = deepcopy(item)
            pooled = altered["figure"]["pooled"]
            if key == "estimates":
                pooled[key][0] += 1
            elif key == "variances":
                pooled[key][0][1] += 1
            else:
                pooled[key][2]["upper"] += 1
            with pytest.raises(ValueError):
                Attachment.model_validate(altered)
    if external:
        a = checked.external[0]
        assert (a.participants, a.observations) == (12, 121)
        altered = deepcopy(item)
        altered["figure"]["external"][0]["half"] += 1
        with pytest.raises(ValueError):
            Attachment.model_validate(altered)
    for key in (
        "effect",
        "half",
        "selected",
        "aic",
        "beta",
        "moment",
        "triples",
        "compare",
        "validation",
        "loss",
        "missing",
    ):
        invalid = deepcopy(item)
        g = invalid["figure"]
        candidate = g["fits"][0]
        if key == "validation":
            g["check"]["folds"][0]["n"] += 1
        elif key == "loss":
            g["check"]["folds"][0]["scores"][0]["loss"] = -1
        elif key == "missing":
            g["check"]["missing"]["blocks"][0]["gapWeight"] += 1
        elif key == "moment":
            candidate[key]["a"] += 1
        elif key == "beta":
            candidate["blocks"][0][key][1] += 1
        elif key == "aic":
            candidate[key] += 1
        elif key == "selected":
            g[key] = "quadratic"
        elif key == "triples":
            g["groups"][0][key] = 0
        elif key == "compare":
            del invalid["run"]["settings"]["plan"][key]
        else:
            g[key] += 1
        with pytest.raises(ValueError):
            Attachment.model_validate(invalid)
    page.get_by_label("Compare fitted curves").select_option("quadratic")
    page.get_by_text("Preview only. Saved estimates", exact=False).wait_for()
    page.get_by_label("Compare fitted curves").select_option(winner)
    page.get_by_label("Inspect the selected trend").select_option("7")
    for name, button in [
        ("study.R", "Reproduce in R"),
        ("report.html", "Study report HTML"),
        ("trajectory.svg", "Trajectory SVG"),
    ]:
        (tmp_path / name).write_text(download(page, button))
    assert outcome in (tmp_path / "trajectory.svg").read_text()
    assert "AIC" in (tmp_path / "report.html").read_text()
    reference = subprocess.check_output(
        [
            *command,
            tmp_path / "study.R",
            data,
            *([tmp_path / "validation.csv"] if external else []),
        ],
        text=True,
    )
    if dataset in {"masked", "absent", "oxmask"}:
        pooled = [
            list(map(float, line.split()[1:]))
            for line in reference.splitlines()
            if line.startswith("Pooled ")
        ]
        assert len(pooled) == 3
        for v, row in zip(checked.pooled.pooled, pooled, strict=True):
            assert row == pytest.approx(
                [v.estimate, v.lower, v.upper, v.within, v.between, v.df], rel=2e-4, abs=1e-5
            )
    if external:
        metrics = next(
            list(map(float, line.split()[1:]))
            for line in reference.splitlines()
            if line.startswith("External ")
        )
        n = a.participants
        assert metrics == pytest.approx(
            [sqrt(a.squared / n), a.absolute / n, a.signed / n, a.half], abs=2e-5
        )
    if ox:
        subprocess.run(
            [
                *command,
                "-e",
                'source("study.R"); write.table(cbind(rownames(nlme::ranef(models[[winner]])),deviations),"local.tsv",quote=FALSE,row.names=FALSE,col.names=FALSE)',
                data,
            ],
            cwd=tmp_path,
            stdout=subprocess.DEVNULL,
            check=True,
        )
        independent = dict(
            line.split() for line in (tmp_path / "local.tsv").read_text().splitlines()
        )
        assert len(slopes) == 26
        assert slopes == pytest.approx({k: float(v) for k, v in independent.items()}, abs=2e-5)
    assert f"Selected {winner}" in reference
    rows = {
        parts[1]: list(map(float, parts[2:]))
        for line in reference.splitlines()
        if (parts := line.split()) and parts[0] == "Candidate"
    }
    span = f["groups"][0]["last"] - f["groups"][0]["first"]
    weights = [
        list(map(float, line.split()[1:]))
        for line in reference.splitlines()
        if line.startswith("ShiftWeights")
    ]
    for block, weight in zip(checked.check.missing.blocks, weights, strict=True):
        assert [block.gapWeight, block.terminalWeight] == pytest.approx(weight, abs=1e-5)
    scores = {
        parts[1]: float(parts[2])
        for line in reference.splitlines()
        if (parts := line.split()) and parts[0] == "Validation"
    }
    count = sum(g.n for g in checked.groups)
    auto = sqrt(sum(s.loss for v in folds for s in v.scores if s.id == v.selected) / count)
    assert scores["automatic"] == pytest.approx(auto, abs=2e-5)
    for fit, candidate in zip(f["fits"], checked.fits, strict=True):
        losses = [s.loss for v in folds for s in v.scores if s.id == candidate.id]
        if len(losses) == 5:
            assert scores[candidate.id] == pytest.approx(sqrt(sum(losses) / count), abs=2e-5)
        changes = [b.estimate(-1, 1) for b in candidate.blocks]
        change = changes[-1][0] - (0 if len(changes) == 1 else changes[0][0])
        se = sqrt(sum(v for _, v in changes))
        slope = 2 * sqrt(fit["noise"] * fit["random"]["c"]) / span
        assert rows[fit["id"]] == pytest.approx(
            [fit["aic"], change, se, fit["noise"], slope], rel=2e-4, abs=1e-5
        )
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").click()
    page.get_by_label("Original table").set_input_files(data)
    if external:
        page.get_by_label("Validation table").set_input_files(tmp_path / "validation.csv")
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()
    page.reload()

    def forbidden(*args, **kwargs):
        raise AssertionError("No inference needed to check saved estimates")

    monkeypatch.setattr("solvio.agent.generate", forbidden)

    def guard(route):
        payload = route.request.post_data_json
        posts.append(payload)
        return (
            route.continue_()
            if payload.get("analysisRef") and payload["mode"] == "chat"
            else route.abort()
        )

    page.route("**/api/chat", guard)
    box.fill(
        "Could dropout change the result?"
        if dataset in {"masked", "absent"}
        else "Which model fit best and why?"
    )
    box.press("Enter")
    page.get_by_text("I checked the longitudinal comparison", exact=False).last.wait_for()
    assert posts[-1]["analysisRef"] and not posts[-1].get("attachment")
    page.get_by_text("Five-fold prediction RMSE", exact=False).last.wait_for()
    if dataset in {"masked", "absent"}:
        assert (
            page.get_by_text(
                "The interval conclusion depends on the missing outcomes.", exact=False
            ).count()
            >= 2
        )
    if external:
        page.get_by_text("External cohort ·", exact=False).last.wait_for()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("masked", [False, True])
def test_trajectory_sites(chat, tmp_path, monkeypatch, masked):
    """Keep complete schools outside training and check every correction against nlme."""
    import shutil
    import subprocess
    from copy import deepcopy
    from hashlib import sha256
    from math import sqrt
    from pathlib import Path

    from solvio.access import Attachment

    if not shutil.which("Rscript") or not os.environ.get("SOLVIO_TEST_PANEL"):
        pytest.skip("Set SOLVIO_TEST_PANEL to the pinned egsingle.csv and install nlme")
    content = Path(os.environ["SOLVIO_TEST_PANEL"]).read_bytes()
    assert (
        sha256(content).hexdigest()
        == "8015a2222197dfdaab6bae8f6c45f3a12679a2829f55b5aee19a8e6a7faa6462"
    )
    (tmp_path / "egsingle.csv").write_bytes(content)
    command = ["Rscript", "--vanilla"]
    subprocess.run(
        [*command, Path(__file__).with_name("trajectory_sites.R")], cwd=tmp_path, check=True
    )
    data = tmp_path / "development.csv"
    second = tmp_path / "heldout.csv"
    if masked:
        # Alter precision and remove final measurements to exercise site diagnostics.
        subprocess.run(
            [
                *command,
                "-e",
                """
        d <- read.csv("heldout.csv")
        use <- d$site==unique(d$site)[3]
        d$math[use] <- round(d$math[use])
        last <- ave(d$year,d$id,FUN=max)
        d$math[use & d$year==last & match(d$id,unique(d$id))%%2==0 &
          ave(d$year,d$id,FUN=length)>1] <- NA
        write.csv(d,"heldout.csv",row.names=FALSE)
        """,
            ],
            cwd=tmp_path,
            check=True,
        )
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    question = (
        "Compare longitudinal models for math by year and sex in my dataset across institutions. "
        "Investigate missingness and test corrective strategies."
    )
    box.fill(question)
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(data)
    assert not posts
    page.get_by_label("Validation table").set_input_files(second)
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    assert len(posts) == 1 and posts[0]["question"] == question
    item = posts[-1]["attachment"]
    assert "273026452" not in json.dumps(item)
    assert item["run"]["settings"]["plan"]["site"] == "c1"
    transfer = item["figure"]["transfer"]
    sites = transfer["sites"]
    assert sum(s["n"] for s in sites) == 172
    if masked:
        assert sites[2]["terminal"] >= 8
        assert sites[2]["whole"] == sites[2]["observations"]
    else:
        assert "1 higher" in item["text"]
    for field in [
        "secondGroup",
        "time",
        "half",
        "signed",
        "squared",
        "secondSquared",
        "missing",
        "terminal",
        "whole",
    ]:
        invalid = deepcopy(item)
        invalid["figure"]["transfer"]["sites"][0][field] += 10001
        with pytest.raises(ValueError):
            Attachment.model_validate(invalid)
    invalid = deepcopy(item)
    del invalid["run"]["settings"]["plan"]["site"]
    with pytest.raises(ValueError):
        Attachment.model_validate(invalid)
    for name, button in [
        ("report.html", "Study report HTML"),
        ("study.R", "Reproduce in R"),
        ("sites.svg", "Site comparison SVG"),
    ]:
        (tmp_path / name).write_text(download(page, button))
    assert "paired 95%" in (tmp_path / "sites.svg").read_text()
    assert "Training mix RMSE" in (tmp_path / "report.html").read_text()
    script = subprocess.check_output([*command, tmp_path / "study.R", data, second], text=True)
    lines = [line.split() for line in script.splitlines() if line.startswith("SiteCheck ")]
    profiles = [line.split() for line in script.splitlines() if line.startswith("SiteProfile ")]
    assert len(lines) == 10 and len(profiles) == 5
    gaps = [line.split() for line in script.splitlines() if line.startswith("SiteGaps ")]
    assert len(gaps) == 5
    for _, number, n, ss in gaps:
        s = sites[int(number) - 1]
        assert s["withGaps"] == int(n)
        assert s["gapSquared"] == pytest.approx(float(ss), rel=2e-5, abs=1e-6)
    for _, number, *raw in profiles:
        s = sites[int(number) - 1]
        r = transfer["reference"]
        w = r["secondGroup"] / r["n"]
        n = s["n"]
        mixed = sqrt(
            w * s["secondSquared"] / s["secondGroup"]
            + (1 - w) * (s["squared"] - s["secondSquared"]) / (n - s["secondGroup"])
        )
        assert list(map(float, raw)) == pytest.approx(
            [
                s["first"] / n,
                s["time"] / n,
                s["whole"] / s["observations"],
                s["missing"],
                s["terminal"],
                mixed,
            ],
            abs=2e-5,
        )
    for _, number, fraction, *raw in lines:
        s = sites[int(number) - 1]
        others = [v for v in sites if v is not s]
        offset = float(fraction) * sum(o["signed"] for o in others) / sum(o["n"] for o in others)
        mse = s["squared"] / s["n"]
        diff = offset**2 - 2 * offset * s["signed"] / s["n"]
        assert list(map(float, raw)) == pytest.approx(
            [offset, sqrt(mse), sqrt(mse + diff), diff, 2 * abs(offset) * s["half"]], abs=2e-5
        )
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").click()
    page.get_by_label("Original table").set_input_files(data)
    page.get_by_label("Validation table").set_input_files(second)
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()
    page.reload()

    def guard(route):
        payload = route.request.post_data_json
        posts.append(payload)
        return (
            route.continue_()
            if payload.get("analysisRef") and payload["mode"] == "chat"
            else route.abort()
        )

    def forbidden(*args, **kwargs):
        raise AssertionError("The saved site aggregates suffice.")

    monkeypatch.setattr("solvio.agent.generate", forbidden)
    page.route("**/api/chat", guard)
    box.fill("Which sites had higher error after correction?")
    box.press("Enter")
    page.get_by_text("Cross-site check", exact=False).last.wait_for()
    if masked:
        assert "Observed RMSE difference" in page.locator("body").inner_text()
    else:
        assert "1.199 (higher error)" in page.locator("body").inner_text()
    assert posts[-1]["analysisRef"] and not posts[-1].get("attachment")
    box.fill("Why did the correction increase error at Site 1?")
    box.press("Enter")
    page.get_by_text("At Site 1, the original model underpredicted", exact=False).last.wait_for()
    assert "opposite bias" in page.locator("body").inner_text()
    assert posts[-1]["analysisRef"] and not posts[-1].get("attachment")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("first", ["table", "question", "draft"])
def test_conversational_chart(chat, first):
    page, posts = chat
    page.set_viewport_size({"width": 390, "height": 844})
    question = "Does CRP differ by arm in my CSV? Include a plot and report."
    source = dict(
        name="source.csv",
        mimeType="text/csv",
        buffer=b"id,arm,CRP,age\n1001,A,2,52\n1002,A,4,63\n1003,A,5,41\n1004,B,6,30\n1005,B,9,50\n1006,B,11,60\n",
    )
    box = page.get_by_role("textbox", name="Ask Solvio")
    if first != "table":
        box.fill(question)
    if first == "question":
        box.press("Enter")
        assert not posts
        page.get_by_label("Planned analysis table").set_input_files(source)
    else:
        with page.expect_file_chooser() as picker:
            page.get_by_role("button", name="Attach a public", exact=False).click()
        picker.value.set_files(source)
        goal = page.get_by_role("textbox", name="Ask about this table")
        if first == "table":
            goal.fill("Does anything differ by arm?")
            goal.press("Enter")
            page.get_by_text("I couldn’t safely match", exact=False).wait_for()
            goal.fill(question)
        assert goal.input_value() == question
        assert not posts
        goal.press("Enter")
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    assert len(posts) == 1 and posts[0]["question"] == question
    saved = posts[0]["attachment"]
    assert saved["figure"]["kind"] == "grouped"
    assert saved["run"]["settings"]["method"] == "welch"
    assert "1001" not in json.dumps(saved["figure"])
    assert "source.csv" not in json.dumps(posts)
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    assert page.locator(".exchange .question").first.inner_text() == question


@pytest.mark.django_db(transaction=True)
def test_conversational_plot_followup(chat):
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Plot CRP vs age")
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(
        dict(
            name="table.tsv",
            mimeType="text/tab-separated-values",
            buffer=b"age\tarm\tCRP\n50\tA\t1\n60\tA\t3\n70\tB\t9\n80\tB\t5\n",
        )
    )
    saved = page.get_by_text("Saved in chat · No model call", exact=True)
    saved.first.wait_for()
    plot = page.locator(".exchange .chat-figure svg").first
    plot.wait_for()
    assert plot.bounding_box()["y"] >= page.locator(".transcript").bounding_box()["y"] - 1
    box.fill("Make a box plot of CRP by arm")
    box.press("Enter")
    saved.nth(1).wait_for()
    assert [p["attachment"]["figure"]["kind"] for p in posts] == ["scatter", "grouped"]
    assert posts[0]["attachment"]["run"]["input"] == posts[1]["attachment"]["run"]["input"]
    assert not posts[1].get("replayOf")


@pytest.mark.django_db(transaction=True)
def test_library_chart(chat):
    page, posts = chat
    source = {
        "name": "markers.csv",
        "mimeType": "text/csv",
        "buffer": b"id,arm,CRP,age\n1001,A,2,52\n1002,A,4,63\n1003,A,5,41\n1004,B,6,30\n1005,B,9,50\n1006,B,11,60\n",
    }
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Upload library file").set_input_files(source)
    page.get_by_role("button", name="Use in chat").wait_for()
    page.reload()
    box = page.get_by_role("textbox", name="Ask Solvio")
    page.get_by_role("button", name="Data library").wait_for()
    box.fill("Plot CRP by arm in @me/ma")
    page.get_by_role("button", name="@me/markers.csv", exact=False).click()
    assert box.input_value().strip() == "Plot CRP by arm in @me/markers.csv"
    box.press("Enter")
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    assert len(posts) == 1
    saved = posts[0]["attachment"]
    assert saved["figure"]["kind"] == "grouped"
    assert saved["run"]["files"][0]["number"] == 1
    assert "1001,A" not in json.dumps(posts)
    page.get_by_role("button", name="Data library").click()
    page.get_by_text("@me/markers.csv · Versions", exact=False).click()
    page.get_by_label("New version of markers.csv").set_input_files(
        {**source, "buffer": source["buffer"].replace(b",11,", b",81,")}
    )
    page.get_by_role("button", name="Download v2").wait_for()
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").click()
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()
    assert len(posts) == 1
    page.reload()
    page.get_by_role("button", name="Data library").click()
    page.get_by_text("@me/markers.csv · Versions", exact=False).click()
    library = page.get_by_role("region", name="Data library")
    library.get_by_role("button", name="Delete", exact=True).click()
    library.get_by_role("button", name="Delete all versions").click()
    page.get_by_text("No saved files here.").wait_for()
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").click()
    page.get_by_text("This file version was removed", exact=False).wait_for()
    assert len(posts) == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
def test_library_lab_file(chat):
    page, posts = chat
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    page.get_by_label("Upload library file").set_input_files(
        {
            "name": "panel.vcf",
            "mimeType": "text/plain",
            "buffer": b"##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tprivateID\n1\t20\t.\tA\tT\t.\tPASS\t.\tGT\t0/1\n",
        }
    )
    page.get_by_role("button", name="Reference in chat").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    assert box.input_value().strip() == "@project2/panel.vcf"
    box.fill("How many records are in @project2/panel.vcf?")
    box.press("Enter")
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    page.get_by_role("heading", name="VCF record inventory").wait_for()
    assert len(posts) == 1 and posts[0]["project"]
    assert "privateID" not in json.dumps(posts)
    page.reload()
    page.get_by_role("heading", name="VCF record inventory").wait_for()
    box.fill("Inspect @project2/missing.json")
    box.press("Enter")
    page.get_by_text("File not found here", exact=False).first.wait_for()
    assert len(posts) == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
def test_library_lab_batch(chat):
    page, posts = chat
    page.set_viewport_size({"width": 390, "height": 844})
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Compare the data dictionaries")
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    picker = page.get_by_label("Upload library file")
    header = b"variable,concept_id,type,unit,visit,method,specimen,scale\n"
    ref = dict(
        name="reference data.csv",
        mimeType="text/csv",
        buffer=header + b"age,age,numeric,years,baseline,interview,none,raw\n",
    )
    other = dict(
        name="additional.csv",
        mimeType="text/csv",
        buffer=header + b"age2,age,numeric,years,baseline,interview,none,raw\n",
    )
    pending = []
    page.route("**/api/files", lambda route: pending.append(route), times=1)
    picker.set_input_files([ref, other])
    page.get_by_role("button", name="Stop after this file").click(timeout=5000)
    assert page.get_by_label("Save files to").is_disabled()
    pending[0].continue_()
    page.get_by_text("1 of 2 uploads confirmed. 1 not attempted.").wait_for()
    page.get_by_text("reference data.csv", exact=True).wait_for()
    assert not page.get_by_text("additional.csv", exact=True).count()
    picker.set_input_files(
        [
            {**ref, "buffer": b"do not overwrite"},
            dict(name="bad!.csv", mimeType="text/csv", buffer=b"invalid name"),
            other,
        ]
    )
    library = page.get_by_role("region", name="Data library")
    library.get_by_text("1 of 3 uploads confirmed.").wait_for()
    alert = library.get_by_role("alert").inner_text()
    assert "reference data.csv" in alert and "New version" in alert and "bad!.csv" in alert
    for name in ["reference data.csv", "additional.csv"]:
        library.get_by_role("checkbox", name="Select " + name).check(timeout=5000)
    library.get_by_role("button", name="Insert 2 files in chat").click()
    assert box.input_value().strip() == (
        "Compare the data dictionaries @project2/reference%20data.csv#v1 @project2/additional.csv#v1"
    )
    assert not posts
    box.press("Enter")
    page.get_by_role("button", name="Reproduce review").wait_for(timeout=8000)
    assert len(posts) == 1 and posts[0]["project"]
    review = posts[0]["attachment"]["dictionaryReview"]
    assert [f["name"] for f in review["sources"]] == [ref["name"], other["name"]]
    assert review["rows"][0]["a"] == "age" and review["rows"][0]["b"] == "age2"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
@pytest.mark.parametrize("compare", [False, True])
def test_library_workflow_preview(chat, compare):
    """Open only the template. The next request must execute the previewed version."""
    page, posts = chat
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    arm = dict(label="arm", kind="label")
    score = dict(label="score", kind="number")
    spec = dict(
        version="solvio.workflow-template.v1",
        python=True,
        focus=1,
        missing="common",
        steps=[dict(operation="counts", x=arm, y=None), dict(operation="groups", x=score, y=arm)],
    )
    template = dict(
        name="study.workflow.json", mimeType="application/json", buffer=json.dumps(spec).encode()
    )
    page.get_by_label("Upload library file").set_input_files(
        [
            template,
            dict(name="new.csv", mimeType="text/csv", buffer=b"arm,score\nA,2\nB,6\nA,1\nB,3"),
            dict(
                name="another cohort.tsv",
                mimeType="text/tab-separated-values",
                buffer=b"arm\tscore\nA\t3\nB\t4\nA\t2\nB\t5",
            ),
        ]
    )
    page.get_by_role("button", name="Preview steps in chat").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    assert box.input_value().strip() == "Preview @project2/study.workflow.json#v1"
    opened = []
    page.on(
        "request",
        lambda r: (
            opened.append(r.url.rsplit("/", 1)[-1]) if "/api/files/versions/" in r.url else None
        ),
    )
    box.fill("What does @project2/study.workflow.json do?")
    box.press("Enter")
    done = page.get_by_text("Saved in chat · No model call", exact=True)
    done.first.wait_for()
    page.get_by_text('Compare "score" by "arm" · selected figure').first.wait_for()
    preview = posts[0]["attachment"]["inspection"]
    assert opened == [preview["id"]]
    assert "Requires browser Python" in posts[0]["attachment"]["text"]
    assert "run" not in posts[0]["attachment"]
    page.get_by_role("button", name="Data library").click()
    page.get_by_text("@project2/study.workflow.json · Versions", exact=False).click()
    page.get_by_label("New version of study.workflow.json").set_input_files(
        template | dict(buffer=json.dumps(spec | dict(python=False, focus=0)).encode())
    )
    page.get_by_role("button", name="Download v2").wait_for()
    page.reload()
    page.get_by_text("Run it on @", exact=True).wait_for()
    box.fill("Run it on @project2/new.csv for men only")
    box.press("Enter")
    page.get_by_text("Run a workflow template on", exact=False).first.wait_for()
    assert opened == [preview["id"]] and len(posts) == 1

    def without_first_version(route):
        response = route.fetch()
        inventory = response.json()
        for entry in inventory["files"]:
            entry["versions"] = [v for v in entry["versions"] if v["id"] != preview["id"]]
        route.fulfill(response=response, json=inventory)

    page.route("**/api/files", without_first_version)
    box.fill("Run it on @project2/new.csv")
    box.press("Enter")
    page.get_by_text("The previewed template version is unavailable", exact=False).first.wait_for()
    assert opened == [preview["id"]] and len(posts) == 1
    page.unroute("**/api/files", without_first_version)
    if compare:
        box.fill("")
        page.get_by_role("button", name="Choose data for study.workflow.json v1").click()
        assert box.input_value() == "Run it on @"
        options = page.get_by_role("group", name="Chat shortcuts")
        options.get_by_role("button", name="@project2/new.csv#v1").wait_for()
        assert options.get_by_role("button").count() == 2
        box.fill("Run it on @missing")
        box.press("Enter")
        page.get_by_text(
            "Select a CSV or TSV from the workflow folder", exact=False
        ).first.wait_for()
        box.fill("Summarize @new.csv for me")
        box.press("Enter")
        page.get_by_text("Choose the full @folder/filename", exact=False).first.wait_for()
        box.fill("Run it on @new")
        options.get_by_role("button", name="@project2/new.csv#v1").click()
        page.get_by_role("button", name="Add a comparison table").click()
        assert options.get_by_role("button").count() == 1
        box.fill(box.input_value() + "cohort")
        options.get_by_role("button", name="@project2/another%20cohort.tsv#v1").wait_for()
        box.press("Enter")
        assert box.input_value().strip() == (
            "Run it on @project2/new.csv#v1 and @project2/another%20cohort.tsv#v1"
        )
        assert opened == [preview["id"]] and len(posts) == 1
    box.press("Enter")
    done.nth(1).wait_for(timeout=35000)
    assert len(posts) == 2
    run = posts[-1]["attachment"]["run"]
    assert run["template"] == {k: preview[k] for k in ("id", "number", "sha256")}
    assert run["pythonCheck"]["input"] == run["input"]
    if compare:
        assert run["settings"]["kind"] == "workflowComparison" and len(run["files"]) == 2
    else:
        assert run["settings"]["plan"]["focus"] == 1
    assert opened[:2] == [preview["id"], preview["id"]]
    assert sorted(opened[2:]) == sorted(f["id"] for f in run["files"])


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
def test_library_shared_template(chat):
    """Publish only the steps, then apply them to new tables in a fresh project chat."""
    import hashlib

    page, posts = chat
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    files = [
        ("original.csv", b"arm,CRP,origin_only\nAlpha,1,800\nBeta,3,700\nAlpha,5,600\nBeta,7,500"),
        ("second.csv", b"CRP,arm\n4,A\n2,A\n6,B\n12,B"),
        ("third.csv", b"arm,CRP\nA,4\nB,8\nB,14\nA,2"),
        ("bad.workflow.json", b'{"code":"not a workflow"}'),
        (
            "other.csv",
            b"treatment,c_reactive,age,participant_id\nA,4,32,1\nB,8,33,2\nB,14,56,3\nA,2,35,4",
        ),
    ]
    page.get_by_label("Upload library file").set_input_files(
        [dict(name=name, mimeType="text/plain", buffer=data) for name, data in files]
    )
    page.get_by_text("5 of 5 uploads confirmed.", exact=False).wait_for()
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    done = page.get_by_text("Saved in chat · No model call", exact=True)
    box.fill("Count arm, compare CRP by arm in @project2/original.csv. Verify with Python.")
    box.press("Enter")
    done.wait_for(timeout=35000)
    assert len(posts) == 1
    original = posts[0]["attachment"]["run"]
    page.get_by_role("button", name="Save workflow template").click()
    editor = page.get_by_role("region", name="Save workflow template")
    editor.get_by_text("Everyone with access", exact=False).wait_for()
    assert "Includes Python verification" in editor.inner_text()
    assert "origin_only" not in editor.inner_text()
    editor.get_by_label("Template name").fill("markers")
    with page.expect_response(
        lambda r: r.url.endswith("/api/files") and r.request.method == "POST"
    ) as response:
        editor.get_by_role("button", name="Save to project files").click()
    inventory = response.value.json()["files"]
    template = next(f for f in inventory if f["name"] == "markers.workflow.json")
    pin = template["versions"][0]
    assert template["project"] == posts[0]["project"]
    ref = "@project2/markers.workflow.json#v1"
    page.get_by_text("Run " + ref, exact=False).first.wait_for()
    submitted = response.value.request.post_data_buffer
    assert b"CRP" in submitted and b"arm" in submitted
    for private in ("Alpha", "origin_only", "original.csv", original["input"], original["output"]):
        assert private.encode() not in submitted
    page.get_by_role("button", name="New chat").first.click()
    done.wait_for(state="hidden")
    opened = []
    page.on(
        "request",
        lambda req: (
            opened.append(req.url.rsplit("/", 1)[-1]) if "/api/files/versions/" in req.url else None
        ),
    )
    box.fill("Run @project2/bad.workflow.json on @project2/second.csv")
    box.press("Enter")
    page.get_by_text("Use an unmodified Solvio workflow template", exact=False).first.wait_for()
    assert len(posts) == 1 and len(opened) == 1
    box.fill("Run " + ref + " on @project2/second.csv")
    box.press("Enter")
    done.first.wait_for(timeout=35000)
    applied = posts[-1]["attachment"]["run"]
    assert len(posts) == 2 and posts[-1]["project"] == template["project"]
    assert applied["template"] == {k: pin[k] for k in ("id", "number", "sha256")}
    assert applied["pythonCheck"]["input"] == hashlib.sha256(files[1][1]).hexdigest()
    assert applied["settings"]["plan"]["steps"][1]["x"] == "c1"
    assert pin["sha256"] in download(page, "Study report HTML")
    page.reload()
    page.get_by_text("Workflow template · v1", exact=True).wait_for()
    page.get_by_role("button", name="Data library").click()
    library = page.get_by_role("region", name="Data library")
    for name in ["second.csv", "third.csv", "markers.workflow.json"]:
        library.get_by_role("checkbox", name="Select " + name).check()
    library.get_by_role("button", name="Draft workflow request").click()
    assert box.input_value().strip() == (
        "Run " + ref + " on @project2/second.csv#v1 and @project2/third.csv#v1"
    )
    assert len(posts) == 2
    box.press("Enter")
    done.nth(1).wait_for(timeout=35000)
    pair = posts[-1]["attachment"]["run"]
    assert len(posts) == 3 and pair["settings"]["kind"] == "workflowComparison"
    assert pair["template"] == applied["template"]
    assert pair["pythonCheck"]["secondInput"] == hashlib.sha256(files[2][1]).hexdigest()
    assert original["files"][0]["id"] not in opened
    assert opened.count(pin["id"]) == 2
    page.get_by_role("button", name="New chat").first.click()
    done.first.wait_for(state="hidden")
    prompt = "Run " + ref + " on @project2/second.csv and @project2/other.csv"
    box.fill(prompt)
    box.press("Enter")
    review = page.get_by_role("region", name="Match workflow columns")
    review.wait_for()
    apply = review.get_by_role("button", name="Run with these columns")
    assert apply.is_disabled() and len(posts) == 3
    assert "participant_id" not in review.inner_text()
    review.get_by_role("button", name="Back to question").click()
    assert box.input_value() == prompt
    box.press("Enter")
    review.get_by_label("B · arm").select_option(label="treatment")
    assert apply.is_disabled()
    review.get_by_label("B · CRP").select_option(label="c_reactive")
    apply.click()
    done.first.wait_for(timeout=35000)
    mapped = posts[-1]["attachment"]["run"]
    assert len(posts) == 4 and mapped["template"] == applied["template"]
    assert mapped["pythonCheck"]["secondInput"] == hashlib.sha256(files[4][1]).hexdigest()
    assert mapped["settings"]["aliases"] == [
        dict(file="B", column="c1", header="treatment", template="arm"),
        dict(file="B", column="c2", header="c_reactive", template="CRP"),
    ]
    page.reload()
    page.get_by_text("B · c_reactive used for CRP").wait_for()
    assert "B · treatment used for arm" in download(page, "Study report HTML")
    files = workflow_package(page, posts[-1]["attachment"], via_chat=True)
    assert len(posts) == 4
    assert "B · treatment used for arm" in files["report.html"].decode()
    metadata = json.loads(files["manifest.json"])
    assert metadata["reviewedColumns"] == mapped["settings"]["aliases"]
    assert metadata["template"] == {"sha256": pin["sha256"], "version": 1}
    assert original["files"][0]["id"] not in opened


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
def test_library_lab_workflow(chat):
    page, posts = chat
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    for name, data in [
        ("markers.csv", b"arm,CRP,age\nA,1,21\nA,3,34\nA,2,35\nB,4,NA\nB,5,31\nB,3,44"),
        ("second.csv", b"age,arm,CRP\n12,A,1\n13,A,2\n18,A,3\n25,B,1\n27,B,3\n31,B,7"),
    ]:
        page.get_by_label("Upload library file").set_input_files(
            dict(name=name, mimeType="text/csv", buffer=data)
        )
        page.get_by_text(name, exact=True).first.wait_for()
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    saving = []
    page.route("**/api/runs/*/events**", lambda route: saving.append(route), times=1)
    box.fill("Summarize CRP, compare CRP by arm, then plot CRP versus age in @project2/markers.csv")
    box.press("Enter")
    page.get_by_text("5 shared across all steps", exact=False).first.wait_for()
    assert len(posts) == 1 and posts[0]["project"]
    assert "Draft a follow-up" in box.get_attribute("placeholder")
    draft = "Repeat this workflow on @project2/second.csv"
    box.fill(draft)
    box.press("Enter")
    page.get_by_text("Draft retained.", exact=False).wait_for()
    saving[0].continue_()
    page.get_by_text("Ready to send your draft.", exact=False).wait_for()
    assert box.input_value() == draft and len(posts) == 1
    box.fill("")
    page.get_by_text("R and Python scripts", exact=True).click()
    script = download(page, "Reproduce in R")
    assert posts[0]["attachment"]["run"]["input"] in script
    report = download(page, "Study report HTML")
    assert "5 shared across all steps" in report and "<svg" in report and "sha256sum" in report
    assert "Missing-data sensitivity" in report
    page.get_by_text("Missing-data sensitivity · 5 shared rows", exact=True).wait_for()
    page.get_by_text("Mean 3 → 2.8", exact=False).first.wait_for()
    py = download(page, "Download Python")
    assert posts[0]["attachment"]["run"]["input"] in py and "CRP" not in py
    for language, name, content in [("R", "study.R", script), ("Python", "workflow.py", py)]:
        box.fill(f"Download the {language} script")
        page.get_by_title(f"Download {language} script for this workflow").wait_for()
        with page.expect_download() as program:
            box.press("Enter")
        assert program.value.suggested_filename == name
        assert program.value.path().read_text(encoding="utf-8-sig") == content
        assert not box.input_value() and len(posts) == 1
    page.get_by_role("button", name="Verify with Python").click()
    page.get_by_text("Python matched the estimates", exact=False).wait_for(timeout=35000)
    check = json.loads(download(page, "Download verification JSON"))
    assert check["input"] == posts[0]["attachment"]["run"]["input"]
    assert check["result"]["shared"] == 5 and len(check["result"]["steps"]) == 3
    assert check["result"]["steps"][2]["pearson"] == pytest.approx(0.3665691)
    estimates = check["result"]["sensitivity"]["estimates"]
    assert estimates[0]["mean"] == 2.8 and estimates[2] is None
    assert estimates[1]["groups"][1] == {"value": "B", "mean": 4, "observed": 2}
    assert len(posts) == 1
    page.route("**/api/files/versions/**", lambda route: route.fulfill(status=403), times=1)
    page.get_by_role("button", name="Verify with Python").click()
    page.get_by_text("This file version was removed or access ended.", exact=False).wait_for()
    assert not page.get_by_text("Python matched the estimates", exact=False).count()
    downloads = []
    page.on("download", downloads.append)
    with page.expect_response("**/api/files/versions/*"):
        page.route("**/api/files/versions/**", lambda route: route.fulfill(status=403), times=1)
        page.get_by_role("button", name="Download checked workflow ZIP").click()
    page.get_by_text("This file version was removed or access ended.", exact=False).wait_for()
    assert not downloads
    page.reload()
    page.get_by_text("5 shared across all steps", exact=False).first.wait_for()
    draft = "Download a reproducibility package"
    box.fill(draft)
    page.get_by_title("Recheck and download ZIP").wait_for()
    page.route("**/api/files/versions/**", lambda route: route.fulfill(status=403), times=1)
    box.press("Enter")
    page.get_by_role("alert").filter(has_text="access ended").wait_for()
    assert not downloads and len(posts) == 1 and box.input_value() == draft
    box.press("Enter")
    page.get_by_role("button", name="Stop Python check").click()
    page.get_by_text("Export stopped.", exact=False).wait_for()
    assert not downloads and len(posts) == 1 and box.input_value() == draft
    box.fill("Repeat this workflow on @project2/second.csv and verify the results with Python.")
    page.get_by_title("Calculate with library files", exact=True).wait_for()
    box.press("Enter")
    page.get_by_text("6 shared across all steps", exact=False).first.wait_for(timeout=35000)
    assert len(posts) == 2 and posts[1]["project"] == posts[0]["project"]
    a, b = [post["attachment"] for post in posts]
    assert a["run"]["files"][0]["id"] != b["run"]["files"][0]["id"]
    assert a["run"]["settings"]["kind"] == b["run"]["settings"]["kind"] == "workflow"
    assert "pythonCheck" not in a["run"]
    assert b["run"]["pythonCheck"]["output"] == b["run"]["output"]
    assert [len(item["figure"]["pairs"]) for item in (a, b)] == [5, 6]
    assert [s["x"] for s in b["run"]["settings"]["plan"]["steps"]] == ["c3", "c3", "c1"]
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").last.click()
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).first.wait_for()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
def test_library_workflow_comparison(chat):
    page, posts = chat
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    for name, data in [
        ("a.csv", b"arm,score,age\nA,1,20\nA,2,NA\nB,3,40\nB,4,50\nC,5,60\nNA,6,70"),
        ("b.csv", b"age,score,arm\n20,8,B\n30,7,A\n40,6,B\n50,5,D\n60,4,A\n70,3,D"),
    ]:
        page.get_by_label("Upload library file").set_input_files(
            dict(name=name, mimeType="text/csv", buffer=data)
        )
        page.get_by_text(name, exact=True).first.wait_for()
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    steps = "Count arm, summarize score, compare score by arm, then correlate score with age"
    done = page.get_by_text("Saved in chat · No model call", exact=True)

    def send(question, count):
        box.fill(question)
        box.press("Enter")
        done.nth(count - 1).wait_for(timeout=35000)
        assert len(posts) == count and posts[-1]["project"]
        return posts[-1]["attachment"]["run"]

    pair = send(steps + " @project2/a.csv#v1 @project2/b.csv#v1", 1)
    assert pair["settings"]["kind"] == "workflowComparison" and len(pair["files"]) == 2
    card = page.get_by_role("region", name="Compared workflow findings")
    card.get_by_text("Mean 3.5 → 5.5 (Δ 2)", exact=False).wait_for()
    card.get_by_text("opposite signs", exact=False).first.wait_for()
    assert "pythonCheck" not in pair
    assert "Observed rows per step" in download(page, "Coverage SVG")
    page.get_by_text("R and Python scripts", exact=True).click()
    assert "File B" in download(page, "Reproduce in R")
    assert "def compare(" in download(page, "Download Python comparison")
    report = download(page, "Study report HTML")
    assert "<svg" in report and "PLANS =" in report and "opposite signs" in report
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").click()
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Both files reproduce", exact=False).wait_for()
    page.reload()
    done.first.wait_for()
    a = send(steps + " in @project2/a.csv", 2)
    b = send("Repeat this workflow on @project2/b.csv", 3)
    assert a["files"] + b["files"] == pair["files"]
    page.reload()
    done.nth(2).wait_for()
    page.route("**/api/files/versions/**", lambda route: route.fulfill(status=403), times=1)
    question = "Compare these two workflows."
    box.fill(question)
    page.get_by_text("Replay and compare the last two workflows", exact=False).wait_for()
    box.press("Enter")
    page.get_by_text("This file version was removed or access ended.", exact=False).wait_for()
    assert len(posts) == 3 and box.input_value() == question
    assert send(question, 4) == pair
    page.reload()
    done.nth(3).wait_for()
    verify = "Verify this comparison with Python"
    # The comparison driver must match the installed runtime before it receives data.
    page.route("**/workflow_compare.py", lambda route: route.fulfill(status=503), times=1)
    box.fill(verify)
    box.press("Enter")
    page.get_by_text("Browser Python could not verify both files", exact=False).wait_for(
        timeout=35000
    )
    assert len(posts) == 4 and box.input_value() == verify
    checked = send(verify, 5)
    assert posts[-1]["replayOf"]
    assert {k: v for k, v in checked.items() if k != "pythonCheck"} == pair
    check = checked["pythonCheck"]
    assert check["input"] == a["input"] and check["secondInput"] == b["input"]
    assert check["fileVersion"] == check["secondFileVersion"] == 1
    assert check["output"] == pair["output"]
    page.reload()
    page.get_by_role("button", name="Verify with Python").last.click()
    page.get_by_text("Python matched both files", exact=False).wait_for(timeout=35000)
    replay = json.loads(download(page, "Download verification JSON"))
    assert replay["resultSha256"] == check["resultSha256"]
    assert replay["result"]["changes"][1][0]["b_minus_a"] == 2
    assert replay["version"] == "solvio.workflow-comparison-check.v1"
    assert len(posts) == 5
    send(steps + " in @project2/a.csv. Verify with Python.", 6)
    send("Repeat this workflow on @project2/b.csv", 7)
    assert send(question, 8) == checked


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
def test_library_workflow_edits(chat):
    page, posts = chat
    source = dict(
        name="assays.csv",
        mimeType="text/csv",
        buffer=b"arm,score,age\nA,1,31\nA,3,34\nB,4,NA\nB,5,43\nB,3,44",
    )
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    page.get_by_label("Upload library file").set_input_files(source)
    page.get_by_role("button", name="Use in chat").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Count arm and compare score by arm in @project2/assays.csv")
    box.press("Enter")
    done = page.get_by_text("Saved in chat · No model call", exact=True)
    done.first.wait_for()
    original = posts[0]["attachment"]["run"]

    # A colleague's later upload must not change the file behind the conversation.
    page.get_by_role("button", name="Data library").click()
    page.get_by_text("@project2/assays.csv · Versions", exact=False).click()
    page.get_by_label("New version of assays.csv").set_input_files(
        {**source, "buffer": source["buffer"].replace(b",31", b",99")}
    )
    page.get_by_role("button", name="Download v2").wait_for()
    page.reload()
    done.first.wait_for()

    def edit(question, count):
        box.fill(question)
        page.get_by_text("Original library file v1", exact=False).first.wait_for(timeout=5000)
        box.press("Enter")
        done.nth(count - 1).wait_for(timeout=35000)
        assert len(posts) == count and posts[-1]["replayOf"]
        assert posts[-1]["project"] == posts[0]["project"]
        item = posts[-1]["attachment"]
        assert item["run"]["files"] == original["files"]
        assert item["run"]["input"] == original["input"]
        return item

    added = edit("Add a scatter plot of score versus age and verify with Python.", 2)
    assert len(added["figure"]["pairs"]) == 4
    assert "4 shared across all steps" in added["text"]
    assert added["run"]["pythonCheck"]["fileVersion"] == 1
    changed = edit("Replace step 1 with a summary of age.", 3)
    assert changed["run"]["settings"]["plan"]["focus"] == 0
    assert changed["run"]["pythonCheck"]["output"] == changed["run"]["output"]
    assert "mean = 38" in changed["text"]
    removed = edit("Remove step 2", 4)
    assert len(removed["run"]["settings"]["plan"]["steps"]) == 2
    assert removed["run"]["pythonCheck"]["output"] != changed["run"]["pythonCheck"]["output"]
    chart = edit("Show step 2", 5)
    assert chart["figure"] == added["figure"]
    assert chart["run"]["settings"]["plan"]["focus"] == 1
    verified = edit("Verify this workflow with Python", 6)
    assert verified["run"] == chart["run"]
    page.get_by_role("button", name="↖ Previous result").last.wait_for()
    page.route("**/api/files/versions/**", lambda route: route.fulfill(status=403), times=1)
    draft = "Also count arm"
    box.fill(draft)
    box.press("Enter")
    page.get_by_text("This file version was removed or access ended.", exact=False).wait_for()
    assert len(posts) == 6 and box.input_value() == draft


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
def test_library_verified_chat_request(chat):
    page, posts = chat
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    page.get_by_label("Upload library file").set_input_files(
        dict(
            name="study.tsv",
            mimeType="text/tab-separated-values",
            buffer=b"arm\tscore\tage\nA\t2\t32\nB\t3\tNA\nA\t6\t59\nB\t1\t25\nA\tNA\t23",
        )
    )
    page.get_by_text("study.tsv", exact=True).first.wait_for()
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    question = (
        "Count arm, compare score by arm and plot score versus age in @project2/study.tsv#v1. "
        "Verify with Python."
    )
    box.fill(question)
    # An inaccessible runtime must never silently fall back to saving the first fit.
    page.route("**/workflow.py", lambda route: route.fulfill(status=503), times=1)
    box.press("Enter")
    page.get_by_text("Browser Python could not verify", exact=False).wait_for(timeout=35000)
    assert not posts and box.input_value() == question

    box.press("Enter")
    page.get_by_role("button", name="Stop Python check").click()
    page.get_by_text("Python check stopped.", exact=False).wait_for()
    assert not posts and box.input_value() == question

    box.press("Enter")
    notice = page.get_by_text("At save time, the browser reported", exact=False)
    notice.wait_for(timeout=35000)
    assert len(posts) == 1 and posts[0]["project"] and posts[0]["question"] == question
    run = posts[0]["attachment"]["run"]
    proof = run["pythonCheck"]
    assert proof["input"] == run["input"] and proof["output"] == run["output"]
    assert proof["fileVersion"] == 1 and proof["python"].startswith("3.")
    assert "result" not in proof and "script" not in proof
    page.reload()
    notice.wait_for()
    report = download(page, "Study report HTML")
    assert proof["resultSha256"] in report and "Independent Python calculation" in report
    page.get_by_role("button", name="Verify with Python").click()
    page.get_by_text("Python matched the estimates", exact=False).wait_for(timeout=35000)
    replay = json.loads(download(page, "Download verification JSON"))
    assert replay["resultSha256"] == proof["resultSha256"]
    assert replay["result"]["shared"] == 3 and replay["result"]["rows"] == 5
    assert len(posts) == 1

    # Repeating the checked workflow inherits the check without another instruction.
    box.fill("Repeat this workflow on @project2/study.tsv#v1")
    page.get_by_title("Calculate with library files", exact=True).wait_for()
    box.press("Enter")
    notice.nth(1).wait_for(timeout=35000)
    assert len(posts) == 2
    assert posts[1]["attachment"]["run"]["pythonCheck"] == proof


def library_question(page, filename, data, question):
    page.get_by_role("button", name="Data library").click()
    if "@project2/" in question:
        page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    page.get_by_label("Upload library file").set_input_files(
        dict(name=filename, mimeType="application/octet-stream", buffer=data)
    )
    page.get_by_role("button", name=re.compile("^(Use|Reference) in chat$")).click(timeout=25000)
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(question)
    box.press("Enter")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
@pytest.mark.parametrize("coded", [False, True], ids=["labels", "original-codes"])
def test_library_lung_composition(chat, tmp_path, coded):
    """Verify a grouped comparison against marginal predictions from a saturated R model."""
    import shutil
    import subprocess

    r = ["Rscript", "--vanilla", "-e"]
    if (
        not shutil.which("Rscript")
        or subprocess.run(
            [*r, 'quit(status=as.integer(!requireNamespace("survival", quietly=TRUE)))']
        ).returncode
    ):
        pytest.skip("R with survival is needed for the public reference dataset")
    reference = subprocess.check_output(
        [
            *r,
            """
            options(digits=16)
            d <- survival::lung
            common <- intersect(na.omit(d$ph.ecog[d$sex==1]), na.omit(d$ph.ecog[d$sex==2]))
            z <- subset(d, ph.ecog %in% common)
            fit <- lm(age ~ factor(ph.ecog) * factor(sex), data=z)
            summaries <- function(x) c(x, diff(x))
            cat(summaries(tapply(z$age, z$sex, mean)),
                summaries(sapply(1:2, function(i) mean(predict(fit, transform(z, sex=i))))))
            """,
        ],
        text=True,
    )
    expected = [float(x) for x in reference.split()]
    page, posts = chat
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    paths = []
    columns = (
        'd[c("age", "ph.ecog")]'
        if coded
        else 'data.frame(age=d$age, ecog=ifelse(is.na(d$ph.ecog), NA, paste("ECOG", d$ph.ecog)))'
    )
    for i, name in enumerate(("a.csv", "b.csv"), 1):
        code = f"""
        d <- subset(survival::lung, sex=={i})
        x <- {columns}
        write.csv(if ({i}==1) x else x[2:1], row.names=FALSE)
        """
        path = tmp_path / name
        path.write_bytes(subprocess.check_output([*r, code]))
        paths.append(str(path))
        page.get_by_label("Upload library file").set_input_files(str(path))
        page.get_by_text(name, exact=True).first.wait_for()
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    group = "ph.ecog" if coded else "ECOG"
    box.fill(
        f"Compare age by {group} between @project2/a.csv and @project2/b.csv. Verify with Python."
    )
    box.press("Enter")
    card = page.get_by_role("region", name="Compared workflow findings")
    card.get_by_text("Same group mix", exact=False).first.wait_for(timeout=35000)
    assert len(posts) == 1 and posts[0]["project"]
    result = posts[0]["attachment"]
    assert (
        result["run"]["pythonCheck"]["secondInput"] == result["run"]["settings"]["plan"]["external"]
    )
    assert "A 136, B 90 measured" in result["text"] and "excluded 2 and 0" in result["text"]
    for delta in expected[2::3]:
        assert f"Δ {delta:.5g}" in result["text"]
    report = download(page, "Study report HTML")
    assert "Same group mix" in report
    assert ("Numeric group codes are labels" in report) == coded
    page.get_by_text("R and Python scripts", exact=True).click()
    py = tmp_path / "comparison.py"
    py.write_text(download(page, "Download Python comparison"))
    output = subprocess.check_output(["uv", "run", "--offline", "--no-project", str(py), *paths])
    mix = json.loads(output)["composition"][1]
    prefix = "" if coded else "ECOG "
    assert {w["label"]: w["nA"] + w["nB"] for w in mix["weights"]} == {
        prefix + "0": 63,
        prefix + "1": 113,
        prefix + "2": 50,
    }
    values = [
        mix[k][v] for k in ("observed", "pooled") for v in ("leftMean", "rightMean", "b_minus_a")
    ]
    assert values == pytest.approx(expected, rel=1e-11)
    script = tmp_path / "study.R"
    script.write_text(download(page, "Reproduce in R"))
    lines = subprocess.check_output(["Rscript", "--vanilla", str(script), *paths], text=True)
    values = [
        float(x) for line in lines.splitlines() if "A B B-A" in line for x in line.split()[-3:]
    ]
    assert values == pytest.approx(expected, rel=1e-11)

    if coded:
        done = page.get_by_text("Saved in chat · No model call", exact=True)
        done.first.wait_for()
        prompt = "age by ph.ecog in @project2/a.csv."
        for i, request in enumerate(
            ("Plot " + prompt, "Compare " + prompt, "Compare " + prompt + " Verify with Python."), 1
        ):
            box.fill(request)
            box.press("Enter")
            done.nth(i).wait_for(timeout=35000)
            assert len(posts) == i + 1
            saved = posts[-1]["attachment"]
            assert saved["figure"]["kind"] == "grouped"
            assert "Numeric group codes are labels" in saved["text"]
            assert bool(saved["run"].get("pythonCheck")) == ("Python" in request)
        assert len({p["attachment"]["run"]["output"] for p in posts[1:]}) == 1


def workflow_package(page, saved, *, via_chat=False):
    import hashlib
    import zipfile

    with page.expect_download(timeout=40000) as exported:
        if via_chat:
            box = page.get_by_role("textbox", name="Ask Solvio")
            box.fill("Export this workflow as a ZIP")
            page.get_by_title("Recheck and download ZIP").wait_for()
            box.press("Enter")
        else:
            page.get_by_role("button", name="Download checked workflow ZIP").click()
    if via_chat:
        assert not box.input_value()
    assert exported.value.suggested_filename == "solvio-workflow.zip"
    run = saved["run"]
    program = "workflow.py" if len(run["files"]) == 1 else "comparison.py"
    expected = {
        "README.txt",
        "manifest.json",
        "report.html",
        "coverage.svg",
        "workflow-check.json",
        "SHA256SUMS",
        "study.R",
        "check_result.py",
        program,
    }
    with zipfile.ZipFile(exported.value.path()) as package:
        assert len(package.namelist()) == len(expected)
        assert set(package.namelist()) == expected
        files = {name: package.read(name) for name in expected}
    sums = sorted(files["SHA256SUMS"].decode().splitlines())
    assert sums == sorted(
        hashlib.sha256(files[name]).hexdigest() + "  " + name for name in expected - {"SHA256SUMS"}
    )
    assert b"<svg" in files["coverage.svg"] and b"<svg" in files["report.html"]
    assert b"<script" not in files["report.html"] and b"<circle" not in files["report.html"]
    assert all(
        pin["id"].encode() not in payload for pin in run["files"] for payload in files.values()
    )
    proof = json.loads(files["workflow-check.json"])
    manifest = json.loads(files["manifest.json"])
    assert proof["scriptSha256"] == hashlib.sha256(files[program]).hexdigest()
    assert proof["checkedAt"] == manifest["checkedAt"] and manifest["rExecuted"] is False
    assert manifest["output"] == proof["output"] == run["output"]
    assert manifest["inputs"][0]["sha256"] == run["input"]
    assert manifest["pythonProgram"] == program
    return files


def replay_package(page, saved, paths, tmp_path):
    import subprocess
    from pathlib import Path

    files = workflow_package(page, saved)
    directory = tmp_path / "package"
    directory.mkdir()
    program = "comparison.py" if len(paths) == 2 else "workflow.py"
    assert files[program].decode() == download(
        page, "Download Python comparison" if len(paths) == 2 else "Download Python"
    )
    assert files["study.R"].decode() == download(page, "Reproduce in R")
    assert files["check_result.py"] == Path("frontend/browser-python/check_result.py").read_bytes()
    for name, data in files.items():
        (directory / name).write_bytes(data)
    for i, path in enumerate(paths):
        assert Path(path).read_bytes() not in b"".join(files.values())
        assert Path(path).name.encode() not in files["manifest.json"]
        assert json.loads(files["manifest.json"])["inputs"][i]["role"] == "AB"[i]
    args = ["uv", "run", "--offline", "--no-project"]
    output = subprocess.check_output([*args, str(directory / program), *paths])
    rerun = directory / "rerun.json"
    rerun.write_bytes(output)
    command = [*args, str(directory / "check_result.py"), str(rerun)]
    assert "matches the saved Python results" in subprocess.check_output(command, text=True)
    r = subprocess.check_output(
        ["Rscript", "--vanilla", str(directory / "study.R"), *paths], text=True
    )
    expected = json.loads(output)
    assert r.count("shared across all steps") == len(paths)
    for key, value in [("mask", "a" * 64), ("observed", 0), ("pearson", 1.0)]:
        altered = json.loads(output)
        (altered.get("a") or altered)["steps"][-1][key] = value
        rerun.write_text(json.dumps(altered))
        bad = subprocess.run(command, capture_output=True, text=True)
        assert bad.returncode and key in bad.stderr
    if len(paths) == 2:
        assert subprocess.run(
            [*args, str(directory / program), *reversed(paths)], capture_output=True
        ).returncode
    return expected


@pytest.mark.django_db(transaction=True)
def test_library_penguin_comparison(chat, tmp_path):
    """Exercise the whole comparison with a change in species mix and reordered columns."""
    import hashlib
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("R is needed for the independent reference estimates")
    r = ["Rscript", "--vanilla", "-e"]
    if subprocess.run(
        [*r, 'quit(status=as.integer(!exists("penguins", asNamespace("datasets"))))']
    ).returncode:
        pytest.skip("The installed R datasets package predates penguins")
    reference = subprocess.check_output(
        [
            *r,
            """
            options(digits=16)
            d <- datasets::penguins
            stats <- function(site) with(d[d$island == site,], c(
                100 * mean(sex == 'female', na.rm=TRUE),
                mean(body_mass, na.rm=TRUE), median(body_mass, na.rm=TRUE),
                mean(body_mass[species == 'Adelie'], na.rm=TRUE),
                cor(body_mass, flipper_len, use='complete.obs'),
                cor(body_mass, flipper_len, use='complete.obs', method='spearman')
            ))
            cat(stats("Dream") - stats("Biscoe"))
            """,
        ],
        text=True,
    )
    page, posts = chat
    page.get_by_role("button", name="Data library").click()
    files = []
    for name, select in [
        ("biscoe.csv", 'd[d$island=="Biscoe",]'),
        ("dream.csv", 'd[d$island=="Dream",rev(names(d))]'),
    ]:
        code = f"d <- datasets::penguins; write.csv({select}, row.names=FALSE)"
        data = subprocess.check_output([*r, code])
        files.append(str(tmp_path / name))
        (tmp_path / name).write_bytes(data)
        page.get_by_label("Upload library file").set_input_files(
            dict(name=name, mimeType="text/csv", buffer=data)
        )
        page.get_by_text(name, exact=True).first.wait_for()
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Count sex, summarize body mass, compare body mass by species, then correlate body "
        "mass with flipper len across @me/biscoe.csv and @me/dream.csv. Verify with Python."
    )
    box.press("Enter")
    page.get_by_text("The group mix differs", exact=False).first.wait_for(timeout=35000)
    page.get_by_text("in both files and matching differences", exact=False).first.wait_for()
    page.get_by_text("R and Python scripts", exact=True).click()
    assert len(posts) == 1
    text = posts[0]["attachment"]["text"]
    assert "A 163/168 · B 123/124" in text and "absent" in text
    proof = posts[0]["attachment"]["run"]["pythonCheck"]
    assert proof["secondInput"] == hashlib.sha256((tmp_path / "dream.csv").read_bytes()).hexdigest()
    py = tmp_path / "comparison.py"
    py.write_text(download(page, "Download Python comparison"))
    assert proof["scriptSha256"] == hashlib.sha256(py.read_bytes()).hexdigest()
    assert "matching differences" in download(page, "Study report HTML")
    result = json.loads(
        subprocess.check_output(["uv", "run", "--offline", "--no-project", str(py), *files])
    )
    changes = [
        {row["metric_or_label"]: row["b_minus_a"] for row in step} for step in result["changes"]
    ]
    sex, overall, groups, pairs = changes
    assert groups["Gentoo"] is None and groups["Chinstrap"] is None
    actual = [
        sex["female"],
        overall["mean"],
        overall["median"],
        groups["Adelie"],
        pairs["pearson"],
        pairs["spearman"],
    ]
    assert actual == pytest.approx([float(v) for v in reference.split()], rel=1e-11)
    for delta in actual:
        assert f"Δ {delta:.5g}" in text
    script = tmp_path / "study.R"
    script.write_text(download(page, "Reproduce in R"))
    output = subprocess.check_output(["Rscript", "--vanilla", str(script), *files], text=True)
    assert "163 shared across all steps" in output and "123 shared across all steps" in output
    assert replay_package(page, posts[0]["attachment"], files, tmp_path) == result


@pytest.mark.django_db(transaction=True)
def test_library_penguin_workflow(chat, tmp_path):
    """Check a four-step chat request against the public penguins table included in R."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("R is needed for the independent reference estimates")
    r = ["Rscript", "--vanilla", "-e"]
    if subprocess.run(
        [*r, 'quit(status=as.integer(!exists("penguins", asNamespace("datasets"))))']
    ).returncode:
        pytest.skip("The installed R datasets package predates penguins")
    data = subprocess.check_output([*r, "write.csv(datasets::penguins, row.names=FALSE)"])
    reference = subprocess.check_output(
        [
            *r,
            """
        options(digits=16)
        with(datasets::penguins, cat(c(
            mean(body_mass, na.rm=TRUE),
            tapply(body_mass, species, mean, na.rm=TRUE),
            cor(body_mass, flipper_len, use="complete.obs"),
            cor(body_mass, flipper_len, use="complete.obs", method="spearman")
        )))
        cat(" ")
        fields <- c("body_mass","sex","species","flipper_len")
        with(na.omit(datasets::penguins[fields]), cat(c(
            mean(body_mass), tapply(body_mass, species, mean),
            cor(body_mass, flipper_len), cor(body_mass, flipper_len, method="spearman")
        )))
        """,
        ],
        text=True,
    )
    page, posts = chat
    library_question(
        page,
        "birds.csv",
        data,
        "Using Python, count sex, summarize body mass, compare body mass by species, "
        "then plot body mass versus flipper len in @me/birds.csv.",
    )
    page.get_by_text("At save time, the browser reported", exact=False).wait_for(timeout=35000)
    assert len(posts) == 1
    saved = posts[0]["attachment"]
    assert len(saved["figure"]["pairs"]) == 342 and "333 shared across all steps" in saved["text"]
    page.get_by_text("R and Python scripts", exact=True).click()
    probe = tmp_path / "original.csv"
    probe.write_bytes(data)
    script = tmp_path / "workflow.py"
    script.write_text(download(page, "Download Python"))
    result = json.loads(
        subprocess.check_output(["uv", "run", "--offline", "--no-project", str(script), str(probe)])
    )
    counts, summary, grouped, scatter = result["steps"]
    assert counts["counts"] == [["male", 168], ["female", 165]]
    assert result["shared"] == 333 and result["rows"] == 344
    by_species = {row[0]: row[3]["mean"] for row in grouped["groups"]}
    actual = [
        summary["statistics"]["mean"],
        *(by_species[k] for k in ("Adelie", "Chinstrap", "Gentoo")),
        scatter["pearson"],
        scatter["spearman"],
    ]
    common = result["sensitivity"]
    assert common["rows"] == 333
    assert common["estimates"][0] is None
    _, summary, grouped, scatter = common["estimates"]
    by_species = {g["value"]: g["mean"] for g in grouped["groups"]}
    actual.extend(
        [
            summary["mean"],
            *(by_species[k] for k in ("Adelie", "Chinstrap", "Gentoo")),
            scatter["pearson"],
            scatter["spearman"],
        ]
    )
    assert actual == pytest.approx([float(v) for v in reference.split()], rel=1e-11)
    assert replay_package(page, saved, [str(probe)], tmp_path) == result


def verified_replay_files(page, saved, job):
    import hashlib

    pin = saved["librarySource"]
    requests = []
    page.on(
        "request",
        lambda req: (
            requests.append((req.url, req.method))
            if "/files/versions/" in req.url or "/analysis/generated" in req.url
            else None
        ),
    )
    page.get_by_text("Replay files", exact=True).click()
    assert download(page, "Download analysis.py") == job["code"]
    assert not any("/files/versions/" in url for url, _ in requests)
    numeric = download(page, "Recheck and download numeric input")
    assert hashlib.sha256(numeric.encode()).hexdigest() == job["sha256"]
    assert all(method == "GET" for _, method in requests)
    assert [
        url.split("/files/versions/")[1] for url, _ in requests if "/files/versions/" in url
    ] == [pin["id"]]
    data = json.loads(numeric)
    assert len(data) == job["output"]["n"]
    return data


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
def test_library_outcome_shared(chat):
    """A shared project can still explore a new measurement without the personal runner."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Requires public datasets::iris")
    page, posts = chat
    data = subprocess.check_output(
        ["Rscript", "--vanilla", "-e", "write.csv(iris,row.names=FALSE)"]
    )
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    page.get_by_label("Upload library file").set_input_files(
        dict(name="flowers.csv", mimeType="text/csv", buffer=data)
    )
    page.get_by_text("flowers.csv", exact=True).first.wait_for()
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("What can we learn about length in @project2/flowers.csv?")
    box.press("Enter")
    page.get_by_text("Possible columns include Sepal.Length", exact=False).first.wait_for()
    assert not posts
    box.fill("In @project2/flowers.csv, what stands out about sepal length?")
    box.press("Enter")
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for(timeout=45000)
    assert len(posts) == 1 and posts[0]["project"]
    saved = posts[0]["attachment"]
    assert saved["run"]["pythonCheck"] and "150 pairs" in saved["text"]
    assert "Across Species" in saved["text"]
    assert "Exploring Sepal.Length" in download(page, "Study report HTML")
    opened = []
    page.on(
        "request", lambda req: opened.append(req.url) if "/api/files/versions/" in req.url else None
    )
    box.fill("Run follow-up models in R and Python")
    page.get_by_title("Plan R and Python follow-ups").wait_for()
    box.press("Enter")
    page.get_by_text("R and Python follow-ups need the personal", exact=False).wait_for()
    assert not opened and len(posts) == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
@pytest.mark.skipif(not os.getenv("SOLVIO_TEST_R_CHECK"), reason="Requires optional R image")
@pytest.mark.parametrize(
    "direct",
    [True, False, "experiment", "followup", "iterate", "trees", "composed", "automatic", "browser"],
)
def test_lab_compute(isolated_bootstrap, chat, tmp_path, direct, monkeypatch, settings, request):
    """Approve in project chat, leave, recover the report and reproduce the adaptive path."""
    import subprocess
    from concurrent.futures import ThreadPoolExecutor

    from django.core.management import call_command
    from django.db import connections

    from solvio.models import LabComputation

    page, posts = chat
    experiment = direct in ("experiment", "followup")
    trees = direct == "trees"
    iterate = direct == "iterate" or trees
    initial = direct == "experiment" or iterate
    mode = direct
    composed = direct in ("composed", "automatic", "browser")
    if composed and os.getenv("SOLVIO_TEST_COMPUFAB_CONFIG"):
        pytest.skip("Large workflow test requires the local project service")
    direct = direct is True or composed
    live = os.getenv("SOLVIO_TEST_LIVE_COMPUTATION") == "1"
    if (experiment or iterate) and live:
        from solvio.catalog import routes

        route = routes()["default"]
        assert route.cloud and route.provider == "anthropic" and route.model == "claude-haiku-5-5"
        assert route.base_url == "https://api.anthropic.com/v1"
        if not settings.API_KEY:
            settings.API_KEY = os.environ["ANTHROPIC_API_KEY"]
    else:

        async def propose(prompt, payload, planner, route, effort):
            assert (experiment or iterate) and set(payload) == {"options"}
            if trees:
                options = payload["options"]
                assert "curvature" in options[0]["signals"]
                return json.dumps(
                    dict(
                        choice=next(
                            (i for i, o in enumerate(options, 1) if o["test"] == "interior"), 1
                        )
                    )
                )
            if iterate and "prior" in payload["options"][0]:
                option = payload["options"][0]
                assert option["prior"][0] == dict(test="cap", outcomes=["reversed"])
                assert option["test"] in ("upper_cap", "lower_cap")
                return '{"choice":1}'
            assert payload["options"][0]["test"] == "cap"
            assert payload["options"][0]["analysis"] == "groups"
            return '{"choice":1}'

        monkeypatch.setattr("solvio.analysis_plans.request_plan", propose)
    # Introduce a known recording error to reverse two iris contrasts.
    perturb = "" if direct or trees else "iris$Sepal.Length[1] <- 85.1; "
    name = "trees.csv" if trees else "flowers.csv"
    source = "trees[c('Volume','Girth')]" if trees else "iris"
    if composed:
        perturb = "set.seed(19); i=1:50000; age=sample(20:85,50000,replace=TRUE); "
        source = (
            "data.frame(Marker=round(3+0.03*age+rnorm(50000)+i%%2,6),"
            'Arm=ifelse(i%%2==0,"Control","Active"),Age=age,Site=sample(1:8,50000,replace=TRUE))'
        )
    data = subprocess.check_output(
        ["Rscript", "--vanilla", "-e", perturb + f"write.csv({source},row.names=FALSE)"]
    )
    external = os.getenv("SOLVIO_TEST_COMPUFAB_CONFIG")
    if external:
        import httpx

        from solvio.compufab import CompuFab

        config = configure_test_pool(settings, tmp_path, request, [data])
        submitted = []
        original = CompuFab.submit

        def lose_first_reply(self, job):
            item = original(self, job)
            submitted.append(item["handle"])
            if len(submitted) == 1:
                raise httpx.ReadTimeout("Simulated lost acknowledgement")
            return item

        monkeypatch.setattr(CompuFab, "submit", lose_first_reply)
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    page.get_by_label("Upload library file").set_input_files(
        dict(name=name, mimeType="text/csv", buffer=data)
    )
    page.get_by_text(name, exact=True).first.wait_for()
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    compute_posts = []
    page.on(
        "request",
        lambda req: (
            compute_posts.append(req.url)
            if req.method == "POST" and "/api/compute/" in req.url
            else None
        ),
    )
    box.fill(
        "Summarize Marker, compare Marker by Arm, then plot Marker versus Age in @project2/flowers.csv. "
        + {
            "automatic": "",
            "composed": "Verify in R and Python in a local container.",
            "browser": "Run in the browser only.",
        }[mode]
        if composed
        else "Investigate volume in @project2/trees.csv. Test competing hypotheses and update the conclusions."
        if trees
        else "Investigate sepal length in @project2/flowers.csv. Follow up on unexpected findings and revise the report."
        if direct
        else "Investigate sepal length in @project2/flowers.csv. Test competing explanations and revise the report."
        if iterate
        else "Investigate sepal length in @project2/flowers.csv. Choose and run additional analyses and update the report."
        if initial
        else "What stands out about sepal length in @project2/flowers.csv?"
    )
    box.press("Enter")
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for(timeout=45000)
    if not direct and not initial:
        box.fill(
            "Choose and run additional analyses in R and Python and revise the report."
            if experiment
            else "Investigate unexpected findings and update the report."
        )
        page.get_by_title("Plan R and Python follow-ups").wait_for()
        box.press("Enter")
    panel = page.get_by_role("region", name="Project computations")
    if mode == "browser":
        assert len(posts) == 1 and "Bin mean" in posts[0]["attachment"]["figure"]["x"]
        assert not panel.get_by_role("button", name="Approve and run in project").count()
        assert not compute_posts
        return
    if composed:
        panel.get_by_text("Local project container", exact=True).wait_for()
        assert len(compute_posts) == 1
    panel.get_by_text("Solvio will check how much", exact=False).wait_for()
    panel.get_by_text("Follow up unexpected findings", exact=True).wait_for()
    if iterate:
        panel.get_by_text("Test competing explanations", exact=False).first.wait_for()
    if experiment:
        panel.get_by_text("Choose an additional experiment", exact=False).first.wait_for()
    if external:
        panel.get_by_text("CompuFab · Public data only").wait_for()
    assert panel.get_by_text("Project runs", exact=False).count() == 0
    panel.get_by_role("button", name="Approve and run in project").click()
    panel.get_by_text("Approved and queued", exact=False).first.wait_for()
    panel.get_by_role("button", name="Pause pipeline").click()
    panel.get_by_role("button", name="Resume pipeline").click()
    panel.get_by_role("button", name="Pause pipeline").wait_for()
    url = page.url
    page.goto("about:blank")

    def worker():
        try:
            for _ in range(260):
                call_command("lab_compute", "--once", skip_checks=True)
                run = LabComputation.objects.get()
                if run.state not in ("running", "waiting", "queued"):
                    assert run.state == "complete", (run.state, run.note, run.events)
                    if live and (experiment or iterate):
                        from solvio.models import LabUsage

                        calls = list(LabUsage.objects.filter(stage="analysis").order_by("recorded"))
                        assert len(calls) == (
                            sum(r["status"] != "ineligible" for r in run.plan["rounds"])
                            if iterate
                            else 1
                        )
                        for usage in calls:
                            assert (
                                usage.provider == "anthropic" and usage.model == "claude-haiku-5-5"
                            )
                            assert usage.input_tokens and usage.output_tokens
                            print(
                                "Experiment model",
                                usage.model,
                                usage.input_tokens,
                                usage.output_tokens,
                            )
                    return
                time.sleep(0.25)
            pytest.fail("Run did not finish")
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(worker).result()
    page.goto(url)
    panel.get_by_text("All steps verified", exact=False).first.wait_for()
    if composed:
        html = download(page, "Download illustrated report")
        panel.get_by_text("Execution history · journey").click()
        record = json.loads(download(page, "Download run record"))
        plan = record["plan"]
        assert plan["execution"] == ("auto" if mode == "automatic" else "local")
        assert "backend" not in plan["environment"]
        assert [s["selection"]["method"] for s in plan["steps"][:2]] == ["groups", "curve"]
        assert all(s["selection"]["included"] == 50000 for s in plan["steps"][:2])
        assert len(data) > 1024**2
        assert all(
            r["output"]["checks"] == pytest.approx(r["output"]["independent"])
            for r in record["results"]
        )
        assert html.count("<svg") == len(record["results"])
        assert len(posts) == 1
        assert "Bin mean" in posts[0]["attachment"]["figure"]["x"]
        assert len(posts[0]["attachment"]["figure"]["pairs"]) == 40
        verify_project_export(page, panel, tmp_path, record, html, False, False)
        assert "Marker" in html and "Arm" in html and "Age" in html
        print("Verified project pipeline", len(data), len(plan["steps"]), len(html))
        return
    if trees:
        html = download(page, "Download illustrated report")
        (tmp_path / "trees.html").write_text(html)
        panel.get_by_text("Execution history · journey").click()
        record = json.loads(download(page, "Download run record"))
        steps = record["plan"]["steps"]
        print("Tree investigation", record["plan"]["rounds"])
        selected = [s["follow"] for s in steps if s.get("round")]
        if not live:
            assert selected == ["interior", "cap"]
        assert selected and len(set(selected)) == len(selected)
        assert record["plan"]["rounds"][-1]["status"] == (
            "ineligible" if len(selected) == 2 else "stop"
        )
        reference = subprocess.check_output(
            [
                "Rscript",
                "--vanilla",
                "-e",
                "d=trees; b=sort(d$Girth)[c(4,28)]; v=sort(d$Volume)[c(4,28)];"
                "f=function(d)unname(coef(lm(Volume~Girth,d))[2]); options(digits=16);"
                "cat(f(d),f(subset(d,Girth>=b[1]&Girth<=b[2])), f(transform(d,Volume=pmin(v[2],pmax(v[1],Volume)))))",
            ]
        )
        slopes = [
            r["output"]["metrics"][0][3]
            for s, r in zip(steps, record["results"], strict=True)
            if "parent" not in s or s.get("round")
        ]
        print("Tree slopes", slopes)
        expected = dict(
            zip(["original", "interior", "cap"], map(float, reference.split()), strict=True)
        )
        assert slopes == pytest.approx([expected[k] for k in ["original", *selected]])
        assert "Direction held in all completed checks" in html and "Stopped" in html
        assert html.count("<svg") == len(steps)
        return
    panel.get_by_role("img", name="Independent group comparisons").first.wait_for()
    panel.get_by_role("img", name="Linear and quadratic diagnostics").first.wait_for()
    assert len(json.loads(download(page, "Download numeric input · Step 1"))) == 150
    panel.get_by_role("button", name="Save step 1 as project CSV").click()
    panel.get_by_text("@project2/analysis-", exact=False).first.wait_for()
    panel.get_by_text("Execution history · journey").click()
    record = json.loads(download(page, "Download run record"))
    if external:
        ids = [r["remote_run"] for r in record["results"]]
        assert submitted == [ids[0], *ids] and len(set(ids)) == len(ids)
        assert config["token"] not in json.dumps(record)
        print("Verified CompuFab runs", ids)
    assert len(record["results"]) >= 4 and len(posts) == 1
    assert len({r["job"] for r in record["results"]}) == len(record["results"])
    assert record["plan"]["planner"]["rule"] == "conflicts-v1"
    if not direct:
        assert record["results"][0]["finding"]["pair"] == [0, 1]
        assert [s["follow"] for s in record["plan"]["steps"][4:7]] == ["ranks", "lower", "upper"]
        rank = record["results"][4]["output"]
        # Independently count ordered pairs on the original scale in R.
        reference = subprocess.check_output(
            [
                "Rscript",
                "--vanilla",
                "-e",
                perturb
                + "d=outer(iris$Sepal.Length[1:50],iris$Sepal.Length[51:100],'-'); cat(mean((d>0)+0.5*(d==0)))",
            ]
        )
        assert 0.5 + rank["metrics"][0][0] / rank["n"] == pytest.approx(float(reference))
    if experiment:
        trial = record["plan"]["trial"]
        print("Experiment decision", trial)
        assert trial["status"] == "selected" and len(record["results"]) == 8
        assert record["plan"]["steps"][-1]["experiment"]
        if not live or trial["choice"] == 1:
            # Independent comparison on bounded outcomes from the original R data.
            reference = subprocess.check_output(
                [
                    "Rscript",
                    "--vanilla",
                    "-e",
                    perturb
                    + "m=tapply(iris$Sepal.Length,iris$Species,function(y)mean(pmin(sort(y)[45],pmax(sort(y)[6],y)))); cat(m[1]-m[2])",
                ]
            )
            assert record["results"][-1]["output"]["metrics"][0][0] == pytest.approx(
                float(reference)
            )
    else:
        assert "trial" not in record["plan"]
    if iterate:
        trials = record["plan"]["rounds"]
        print("Hypotheses", trials)
        chosen = [s for s in record["plan"]["steps"] if s.get("round")]
        assert len(chosen) >= 2 and len(trials) <= 3
        assert [s["round"] for s in chosen] == list(range(1, len(chosen) + 1))
        assert len({s["sha256"] for s in chosen}) == len(chosen)
        if not live:
            assert [s["follow"] for s in chosen] == ["cap", "upper_cap", "lower_cap"]
        for i, step in enumerate(chosen, 7):
            if step["selection"]["method"] == "groups":
                op = dict(
                    cap="pmin(sort(y)[45],pmax(sort(y)[6],y))",
                    upper_cap="pmin(sort(y)[45],y)",
                    lower_cap="pmax(sort(y)[6],y)",
                )[step["follow"]]
                reference = subprocess.check_output(
                    [
                        "Rscript",
                        "--vanilla",
                        "-e",
                        perturb
                        + f"m=tapply(iris$Sepal.Length,iris$Species,function(y)mean({op}));cat(m[1]-m[2])",
                    ]
                )
                assert record["results"][i]["output"]["metrics"][0][0] == pytest.approx(
                    float(reference)
                )
    print("Second round", [v["output"]["metrics"][0] for v in record["results"][4:]])
    assert record["plan"]["steps"][3]["parent"] == 1
    assert record["results"][3]["output"]["n"] == 149
    assert record["results"][0]["decision"]["status"] == "refit"
    assert record["plan"]["steps"][2]["parent"] == 0
    assert record["results"][2]["output"]["n"] == 149
    panel.get_by_role("button", name="View Python and R code").click()
    panel.get_by_text("Step 1 · Python and R", exact=True).wait_for()
    html = download(page, "Download illustrated report")
    if external:
        assert all(r["remote_run"] in html for r in record["results"])
    assert html.count("<svg") == len(record["results"])
    assert "Which conclusions hold up?" in html
    assert "What changed after follow-up?" in html
    if iterate:
        assert "Competing explanations" in html and "Stopped" in html
        if not live:
            assert "Changing only the high outcomes reversed direction" in html
    if experiment:
        assert "Model-selected experiment" in html
        if not live:
            assert "Direction reversed for setosa" in html
    if not direct:
        assert (
            "typical ordering point in opposite directions" in html and "Slope at or below" in html
        )
    assert (
        "No contrast reversed direction" if direct else "Do not generalize the direction"
    ) in html
    if not direct:
        assert "Rank correlation points the other way in the upper range" in html
        assert "8.6% of comparisons" in html
    assert "Which group differences hold up?" in html
    assert "Spearman rank correlation" in html
    assert ("Direction holds across checks" if direct else "Direction reverses") in html
    for step, result in zip(record["plan"]["steps"], record["results"], strict=True):
        assert step["selection"]["robust"] is True
        assert result["output"]["checks"] == pytest.approx(result["output"]["independent"])
    print("Verified alternatives", [v["output"]["checks"] for v in record["results"]])

    assert "Methods and limits" in html and "omitted complete pair" in html
    if direct:
        assert "All contrasts kept their direction" in html
    else:
        assert "2 changed sign" in html and "linear slope changed sign" in html
        assert "setosa − versicolor" in html
        assert record["results"][0]["decision"]["row"] == 1
        assert record["results"][2]["output"]["series"][0][1] == pytest.approx(
            (5.006 * 50 - 5.1) / 49
        )
    verify_project_export(page, panel, tmp_path, record, html, iterate, experiment)
    # Continue the chat with a verified intermediate dataset.
    assert "inputs" not in record
    assert [r[1] for r in record["results"][0]["output"]["series"]] == pytest.approx(
        [5.006 if direct else 6.606, 5.936, 6.588]
    )
    ref = panel.locator("code").filter(has_text="@project2/analysis-").first
    mention = ref.inner_text()
    box.fill(f"Count group_code, compare measurement by group_code in {mention}")
    with page.expect_response("**/api/chat", timeout=20000) as submitted:
        box.press("Enter")
    assert submitted.value.ok
    page.get_by_text("Saved in chat · No model call", exact=True).nth(1).wait_for()
    assert len(posts) == 2 and posts[1]["project"] == posts[0]["project"]
    assert posts[1]["attachment"]["run"]["input"] != record["plan"]["source"]


def verify_project_export(page, panel, tmp_path, record, html, iterate, experiment):
    import hashlib
    import subprocess
    import zipfile

    with page.expect_download() as exported:
        panel.get_by_role("button", name="Reproduce · ZIP with numeric inputs").click()
    exported.value.save_as(tmp_path / "investigation.zip")
    with zipfile.ZipFile(tmp_path / "investigation.zip") as archive:
        for line in archive.read("SHA256SUMS").decode().splitlines():
            sha, name = line.split("  ")
            assert hashlib.sha256(archive.read(name)).hexdigest() == sha
        assert archive.read("step-3.svg").startswith(b"<svg")
        assert archive.read("report.html").decode() == html
        assert record["origin"] not in archive.read("manifest.json").decode()
        archive.extractall(tmp_path / "replay")
    if os.getenv("SOLVIO_TEST_REPLAY"):
        replay = [
            "uv",
            "run",
            "--offline",
            "--no-project",
            "--with",
            "numpy",
            "--with",
            "scipy",
            "replay.py",
        ]
        folder = tmp_path / "replay"
        assert "All steps reproduced" in subprocess.check_output(replay, cwd=folder, text=True)
        manifest = folder / "manifest.json"
        saved = manifest.read_text()
        altered = json.loads(saved)
        altered["results"][0]["output"]["checks"][0] += 1
        manifest.write_text(json.dumps(altered))
        wrong = subprocess.run(replay, cwd=folder, capture_output=True, text=True)
        assert wrong.returncode and (
            "Numerical discrepancy" in wrong.stderr or "Mismatch" in wrong.stderr
        )
        manifest.write_text(saved)
        altered = json.loads(saved)
        altered["results"][0]["finding"] = {"status": "unsupported"}
        manifest.write_text(json.dumps(altered))
        rejected = subprocess.run(replay, cwd=folder, capture_output=True, text=True)
        assert rejected.returncode and "Different investigation decision" in rejected.stderr
        manifest.write_text(saved)
        if iterate:
            altered = json.loads(saved)
            altered["rounds"][1]["options"][0]["prior"][0]["outcomes"] = ["altered"]
            manifest.write_text(json.dumps(altered))
            wrong = subprocess.run(replay, cwd=folder, capture_output=True, text=True)
            assert wrong.returncode and "Different investigation round" in wrong.stderr
            manifest.write_text(saved)
        if experiment:
            altered = json.loads(saved)
            altered["trial"]["choice"] = 0
            manifest.write_text(json.dumps(altered))
            wrong = subprocess.run(replay, cwd=folder, capture_output=True, text=True)
            assert wrong.returncode and "Different experiment decision" in wrong.stderr
            manifest.write_text(saved)
        (folder / "step-1.json").write_text("[]")
        bad = subprocess.run(replay, cwd=folder, capture_output=True, text=True)
        assert bad.returncode and "Fingerprint mismatch" in bad.stderr


def held_out_errors(r, dataset, outcome, predictor):
    import subprocess

    script = (
        f'd <- na.omit(data.frame(y={dataset}[["{outcome}"]], x={dataset}[["{predictor}"]]))\n'
        + """
        options(digits=16)
        cv <- function(f) sqrt(mean(vapply(seq_len(nrow(d)), function(i) {
            predicted <- predict(lm(f,d[-i,]), d[i,,drop=FALSE])
            (predicted - d$y[i])^2
        }, numeric(1))))
        cat(cv(y~x), cv(y~x+I(x^2)))
        """
    )
    return list(map(float, subprocess.check_output([*r, script], text=True).split()))


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(not os.getenv("SOLVIO_TEST_R_CHECK"), reason="Requires optional R image")
def test_library_outcome_pipeline(isolated_bootstrap, chat):
    """Start with one measurement, without specifying columns for comparison or a model."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Requires R with datasets::penguins")
    r = ["Rscript", "--vanilla", "-e"]
    if subprocess.run(
        [*r, 'quit(status=as.integer(!exists("penguins", asNamespace("datasets"))))']
    ).returncode:
        pytest.skip("Requires R with datasets::penguins")
    data = subprocess.check_output([*r, "write.csv(datasets::penguins,row.names=FALSE)"])
    page, posts = chat
    launched = []
    tools = page.get_by_role("button", name="Tools", exact=True)
    tools.click()
    page.get_by_text("Python and R ", exact=False).first.wait_for()
    tools.click()
    page.on(
        "request",
        lambda req: (
            launched.append(req.url)
            if req.url.endswith("/api/analysis/generated") and req.method == "POST"
            else None
        ),
    )
    library_question(page, "birds.csv", data, "What stands out about body mass in @me/birds.csv?")
    saved = page.get_by_text("Saved in chat · No model call", exact=True)
    saved.first.wait_for(timeout=45000)
    result = posts[0]["attachment"]
    assert result["run"]["pythonCheck"]
    assert result["run"]["settings"]["screen"] == "coverage-v1"
    assert result["figure"]["kind"] == "grouped"
    assert "Across species" in result["text"] and "bill_len" in result["text"]
    assert not launched and len(posts) == 1
    page.reload()
    page.get_by_text("Exploring body_mass", exact=False).first.wait_for()
    box = page.get_by_role("textbox", name="Ask Solvio")
    opened = []
    page.on(
        "request", lambda req: opened.append(req.url) if "/api/files/versions/" in req.url else None
    )
    page.route(
        "**/api/analysis/bootstrap/environments",
        lambda route: route.fulfill(json={"options": [{"figure": "none", "generated": True}]}),
        times=1,
    )
    box.fill("Run the follow-up analyses in R and Python.")
    page.get_by_title("Plan R and Python follow-ups").wait_for()
    box.press("Enter")
    page.get_by_text("These models need a runner with R and Python", exact=False).wait_for()
    assert not opened and not launched and len(posts) == 1
    box.press("Enter")
    panel = page.get_by_role("region", name="Follow-up models")
    panel.get_by_text("Current · Compare body_mass by species", exact=False).wait_for()
    for i, method in enumerate(["groups", "curve"]):
        page.get_by_role("button", name="Review Python and R").click()
        approval = page.get_by_role("button", name="Approve, run and save figure to chat")
        approval.wait_for()
        assert len(launched) == i
        approval.click()
        saved.nth(i + 1).wait_for(timeout=45000)
        assert len(posts) == i + 2 and len(launched) == i + 1
        stage = posts[-1]["attachment"]
        assert stage["figure"]["method"] == method and stage["figure"]["n"] == 342
        assert stage["librarySource"]["sha256"] == result["run"]["input"]
        assert "Python and R" in stage["text"]
    assert posts[1]["thread"] == posts[2]["thread"]
    assert [item[1] for item in posts[1]["attachment"]["figure"]["series"]] == pytest.approx(
        [3700.66225, 3733.08824, 5076.01626]
    )
    expected = held_out_errors(r, "datasets::penguins", "body_mass", "bill_len")
    assert posts[2]["attachment"]["figure"]["metrics"][0][6:8] == pytest.approx(expected, rel=1e-10)
    page.reload()
    page.get_by_text("agreed on curve coefficients", exact=False).first.wait_for()
    assert len(launched) == 2


@pytest.mark.django_db(transaction=True)
def test_library_generated(isolated_bootstrap, chat):
    page, posts = chat
    data = "age,cholesterol\n" + "".join(f"{i},{3 * i + i % 7}\n" for i in range(25, 75))
    library_question(
        page,
        "measure.csv",
        data.encode(),
        f"Use {isolated_bootstrap} to regress cholesterol on age in @me/measure.csv",
    )
    page.get_by_role("button", name="Review generated Python").click()
    page.get_by_role("button", name="Approve, run and save figure to chat").click()
    page.get_by_text("Saved in chat", exact=False).first.wait_for(timeout=45000)
    saved = posts[0]["attachment"]
    assert saved["figure"]["kind"] == "regression"
    assert saved["librarySource"]["number"] == 1
    page.reload()
    page.get_by_role(
        "img", name="Primary coefficient and 95% confidence intervals"
    ).first.wait_for()
    job = json.loads(download(page, "Python and run JSON"))["job"]
    assert verified_replay_files(page, saved, job)[0] == [79, 25]
    downloads = []
    page.on("download", downloads.append)
    with page.expect_response("**/files/versions/*"):
        page.get_by_role("button", name="Recheck in browser", exact=True).click()
    page.get_by_text("Verified 50 rows", exact=False).wait_for()
    assert not downloads
    # Losing file access must leave no download and no fallback to a different version.
    page.route("**/files/versions/*", lambda route: route.fulfill(status=403, json={}))
    page.get_by_role("button", name="Recheck and download numeric input").click()
    page.get_by_text("No other version was used.", exact=False).wait_for()
    assert not downloads and len(posts) == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(not os.getenv("SOLVIO_TEST_R_CHECK"), reason="Requires optional R image")
def test_library_regression_verified_in_r(isolated_bootstrap, chat):
    page, posts = chat
    data = "age,cholesterol,bmi\n" + "".join(
        f"{i},{3 * i + i % 7},{18 + i % 11}\n" for i in range(25, 75)
    )
    source = dict(name="measure.csv", mimeType="text/csv", buffer=data.encode())
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Upload library file").set_input_files(source)
    page.get_by_text("@me/measure.csv · Versions", exact=False).click()
    page.get_by_label("New version of measure.csv").set_input_files(
        {**source, "buffer": b"age,cholesterol,bmi\n70,100,21\n"}
    )
    page.get_by_role("button", name="Download v2").wait_for()
    page.get_by_role("button", name="Use v1 in chat").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    assert box.input_value().strip() == "@me/measure.csv#v1"
    box.fill(
        "Use R to regress cholesterol on age adjusting for bmi in " + box.input_value().strip()
    )
    box.press("Enter")
    page.get_by_role("button", name="Review Python and R").click()
    page.get_by_role("button", name="Approve, run and save figure to chat").click()
    page.get_by_text("Saved in chat", exact=False).first.wait_for(timeout=45000)
    assert len(posts) == 1
    saved = posts[0]["attachment"]
    assert saved["figure"]["kind"] == "regression" and saved["figure"]["n"] == 50
    assert saved["librarySource"]["number"] == 1
    assert "QR agreed on slopes and intervals" in saved["text"]
    page.reload()
    page.get_by_role(
        "img", name="Primary coefficient and 95% confidence intervals"
    ).first.wait_for()
    page.get_by_text("QR agreed on slopes and intervals", exact=False).first.wait_for()
    record = json.loads(download(page, "Python, R and run JSON"))
    job = record["job"]
    assert "Rscript" in job["code"] and job["profile"]["r_version"]
    assert job["output"]["r_values"][0] == 50 and job["selection"]["verify_r"]
    assert verified_replay_files(page, saved, job)[0] == [79, 25, 21]
    assert "data" not in job


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(not os.getenv("SOLVIO_TEST_R_CHECK"), reason="Requires optional R image")
def test_library_welch_verified_in_r(isolated_bootstrap, chat):
    """Verify all group estimates and case-sensitive labels on a public R table."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Requires R for the public PlantGrowth dataset")
    r = ["Rscript", "--vanilla", "-e"]
    table = subprocess.check_output([*r, "write.csv(PlantGrowth, row.names=FALSE)"])
    reference = subprocess.check_output(
        [
            *r,
            """
            options(digits=16)
            p <- with(PlantGrowth, pairwise.t.test(weight, group, pool.sd=FALSE, p.adjust.method="holm"))
            cat(na.omit(as.vector(p$p.value)))
            """,
        ],
        text=True,
    )
    adjusted = [float(p) for p in reference.split()]
    page, posts = chat
    library_question(
        page, "plants.csv", table, "Use R to compare mean weight by group in @me/plants.csv."
    )
    page.get_by_role("button", name="Review Python and R").click()
    page.get_by_text("Inspect analysis.py and embedded R code", exact=True).wait_for()
    assert not posts
    page.get_by_role("button", name="Approve, run and save figure to chat").click()
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for(timeout=45000)
    assert len(posts) == 1
    saved = posts[0]["attachment"]
    figure = saved["figure"]
    assert figure["kind"] == "exploration" and figure["method"] == "groups"
    assert figure["levels"] == ["ctrl", "trt1", "trt2"] and figure["n"] == 30
    assert [s[1] for s in figure["series"]] == pytest.approx([5.032, 4.661, 5.526])
    assert "r_values" not in figure
    assert "agreed on group estimates" in saved["text"]
    assert "Holm p = 0.095799" in saved["text"]
    assert "individual interval excludes zero" in saved["text"]
    assert saved["librarySource"]["number"] == 1
    page.reload()
    record = json.loads(download(page, "Python, R and run JSON"))
    job = record["job"]
    assert job["selection"]["verify_r"] and "data" not in job
    assert "p.adjust" in job["code"] and "trt1" not in job["code"]
    assert job["output"]["r_values"][-3:] == pytest.approx(adjusted, rel=1e-11)
    assert "Holm p" in download(page, "Study report HTML")
    assert verified_replay_files(page, saved, job)[0] == [4.17, 0]


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(not os.getenv("SOLVIO_TEST_R_CHECK"), reason="Requires optional R image")
@pytest.mark.parametrize(
    "dataset,outcome,predictor,count,excluded,gain",
    [
        ("trees", "Volume", "Girth", 31, 0, True),
        ("swiss", "Fertility", "Education", 47, 0, False),
        ("airquality", "Ozone", "Wind", 116, 37, True),
    ],
)
def test_library_curve_verified_in_r(
    isolated_bootstrap, chat, dataset, outcome, predictor, count, excluded, gain
):
    """Check reported errors against literal held-out refits, independent of leverage."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Requires R for the public datasets and independent refits")
    r = ["Rscript", "--vanilla", "-e"]
    table = subprocess.check_output([*r, f"write.csv({dataset}, row.names=FALSE)"])
    expected = held_out_errors(r, dataset, outcome, predictor)
    assert (expected[1] < expected[0]) is gain
    page, posts = chat
    goal = (
        f"compare linear and quadratic fits for {outcome} versus {predictor}"
        if dataset == "trees"
        else f"fit a quadratic regression of {outcome} on {predictor}"
    )
    library_question(page, dataset + ".csv", table, f"Use R to {goal} in @me/{dataset}.csv.")
    page.get_by_role("button", name="Review Python and R").click()
    assert not posts
    page.get_by_role("button", name="Approve, run and save figure to chat").click()
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for(timeout=45000)
    page.get_by_role("img", name="Linear and quadratic diagnostics").first.wait_for()
    assert len(posts) == 1
    saved = posts[0]["attachment"]
    figure = saved["figure"]
    assert figure["method"] == "curve" and figure["n"] == count
    assert figure["metrics"][0][6:8] == pytest.approx(expected, rel=1e-10)
    assert "agreed on curve coefficients" in saved["text"]
    assert ("reduced prediction error" if gain else "did not reduce") in saved["text"]
    page.reload()
    job = json.loads(download(page, "Python, R and run JSON"))["job"]
    assert job["selection"]["verify_r"] and job["selection"]["excluded"] == excluded
    assert "hatvalues" in job["code"] and "data" not in job
    assert job["output"]["r_values"][-4:-2] == pytest.approx(expected, rel=1e-10)
    assert "Leave-one-out RMSE" in download(page, "Study report HTML")
    assert len(verified_replay_files(page, saved, job)) == count


@pytest.mark.django_db(transaction=True)
def test_library_welch_requires_r(chat, settings):
    settings.BOOTSTRAP_PILOT = False
    page, posts = chat
    submitted = []
    page.on(
        "request",
        lambda r: submitted.append(r.url) if "/analysis/generated" in r.url else None,
    )
    library_question(
        page,
        "levels.csv",
        b"group,value\nA,1\nB,2\nA,3\nB,4\n",
        "Use R to compare value by group in @me/levels.csv",
    )
    page.get_by_text("No R check was run.", exact=False).wait_for()
    assert not page.get_by_role("button", name="Calculate in browser only").count()
    assert not page.get_by_role("button", name="Review Python and R").count()
    assert not submitted and not posts


@pytest.mark.django_db(transaction=True)
def test_library_large_summary(chat):
    page, posts = chat
    data = b"score\tcomment\n" + ((b"1\t" + b"a" * 90 + b"\n3\t" + b"b" * 90 + b"\n") * 100000)
    library_question(page, "large.tsv", data, "Plot a histogram of score in @me/large.tsv")
    page.get_by_role("img", name="Distribution of score").wait_for(timeout=25000)
    saved = posts[0]["attachment"]
    assert "Observed 200000 · Missing 0 · Mean 2" in saved["text"]
    assert saved["inspection"]["number"] == 1
    assert sum(r["value"] for r in saved["chart"]["rows"]) == 200000
    assert "aaaaaa" not in str(saved)
    assert len(download(page, "Download bin counts").splitlines()) == 9
    svg = download(page, "Download histogram SVG")
    assert "<svg" in svg and "Distribution of score" in svg and "var(--accent)" not in svg
    page.reload()
    page.get_by_role("img", name="Distribution of score").wait_for()


@pytest.fixture
def isolated_inventory(settings, monkeypatch):
    import asyncio

    from solvio import anndata_pilot
    from solvio.inspect_anndata import InspectionRunner, inspection_service

    image = os.getenv("SOLVIO_TEST_BOOTSTRAP_IMAGE")
    if not image or not os.getenv("SOLVIO_TEST_PODMAN_CONNECTION"):
        pytest.skip("Provide an immutable analysis image and Podman connection")
    runner = InspectionRunner(os.environ["SOLVIO_TEST_PODMAN_CONNECTION"], image)
    asyncio.run(runner.prepare())
    for endpoint in private_endpoint(lambda _: inspection_service(runner)):
        monkeypatch.setattr(anndata_pilot, "SOCKET", endpoint)
        settings.ANNDATA_PILOT = True
        yield


@pytest.mark.django_db(transaction=True)
def test_library_inventory(isolated_inventory, chat, tmp_path):
    ad = pytest.importorskip("anndata")
    import numpy as np

    data = ad.AnnData(np.zeros((5, 3)))
    data.obs["private_score"] = [np.nan, 2, 3, 4, 5]
    path = tmp_path / "example.h5ad"
    data.write_h5ad(path)
    page, posts = chat
    library_question(page, path.name, path.read_bytes(), "Inspect @me/example.h5ad in Podman")
    assert not posts
    page.get_by_role("button", name="Run AnnData inspection").click()
    page.get_by_role("heading", name="AnnData inventory").wait_for(timeout=35000)
    saved = posts[0]["attachment"]
    assert "Observations: 5. Variables: 3." in saved["text"]
    assert "Missing annotation cells: 1" in saved["text"]
    assert saved["inspection"]["number"] == 1
    assert "private_score" not in str(saved)


@pytest.mark.django_db(transaction=True)
def test_library_json_lines(chat):
    import gzip

    page, posts = chat
    data = gzip.compress(b'{"obs":{"value":2}}\n{"obs":{}}\n{"obs":{"value":4}}')
    library_question(
        page, "visits.jsonl.gz", data, "What is the mean of obs.value in @me/visits.jsonl.gz?"
    )
    page.get_by_role("img", name="Distribution of obs.value").wait_for()
    assert "Observed 2 · Missing 1 · Mean 3" in posts[0]["attachment"]["text"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("kind", ["hdf5", "parquet", "csv"])
def test_stored_summary_without_browser_download(isolated_inventory, chat, tmp_path, kind):
    import math

    page, posts = chat
    gets = []

    def watch(request):
        if request.method == "GET" and "/api/files/versions/" in request.url:
            gets.append(request.url)

    page.on("request", watch)
    if kind == "hdf5":
        h5py = pytest.importorskip("h5py")
        import numpy as np

        path = tmp_path / "assays.h5"
        field = "/measurements/signal"
        with h5py.File(path, "w") as file:
            file.create_dataset(field, data=np.arange(5_000_000, dtype="f8").reshape(10000, 500))
        expected = 5_000_000
        question = "Plot a histogram of /measurements/signal in @me/assays.h5"
    elif kind == "parquet":
        pa = pytest.importorskip("pyarrow")
        import pyarrow.parquet as pq

        path = tmp_path / "values.parquet"
        field = "score"
        expected = 120000
        pq.write_table(
            pa.table(
                {field: list(range(expected)) + [None], "unused": ["private"] * (expected + 1)}
            ),
            path,
            row_group_size=4096,
        )
        question = "What is the mean of score in @me/values.parquet?"
    else:
        path = tmp_path / "values.csv"
        field = "score"
        expected = 200000
        path.write_text("score,unused\n" + "".join(f"{i},private\n" for i in range(expected)))
        question = "Summarize score in @me/values.csv"
    library_question(page, path.name, path.read_bytes(), question)
    button = page.get_by_role("button", name="Run from storage")
    button.wait_for()
    assert not gets and not posts
    button.click()
    page.get_by_role("img", name="Distribution of " + field).wait_for(timeout=110000)
    assert len(posts) == 1 and not gets
    saved = posts[0]["attachment"]
    assert saved["inspection"]["name"] == path.name and "private" not in str(saved)
    assert f"Mean {(expected - 1) / 2}" in saved["text"]
    assert f"Missing {int(kind == 'parquet')}" in saved["text"]
    assert f"Sample SD {math.sqrt(expected * (expected + 1) / 12):.8g}" in saved["text"]
    assert [r["value"] for r in saved["chart"]["rows"]] == [expected // 8] * 8
    page.reload()
    page.get_by_role("img", name="Distribution of " + field).wait_for()
    assert not gets


@pytest.mark.django_db(transaction=True)
def test_storage_inventory_and_field_error(isolated_inventory, chat, tmp_path):
    h5py = pytest.importorskip("h5py")
    page, posts = chat
    path = tmp_path / "panel.h5"
    with h5py.File(path, "w") as f:
        f.create_dataset("data/value", data=[[1, 2], [3, 4]])
        f.create_dataset("meta", data=[b"private"])
    library_question(page, path.name, path.read_bytes(), "What datasets are in @me/panel.h5?")
    page.get_by_role("button", name="Run from storage").click()
    page.get_by_text("/data/value", exact=True).wait_for(timeout=30000)
    assert "private" not in str(posts)
    page.get_by_text("2 × 2", exact=True).first.wait_for()
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Summarize /data/unknown in @me/panel.h5")
    box.press("Enter")
    page.get_by_role("button", name="Run from storage").click()
    page.get_by_text("Choose an exact column", exact=False).first.wait_for(timeout=30000)
    assert len(posts) == 1


@pytest.mark.django_db(transaction=True)
def test_library_excel_join(isolated_inventory, chat, tmp_path):
    excel = pytest.importorskip("openpyxl")
    page, posts = chat
    gets = []
    page.on(
        "request",
        lambda r: (
            gets.append(r.url) if r.method == "GET" and "/api/files/versions/" in r.url else None
        ),
    )
    book = excel.Workbook()
    sheet = book.active
    sheet.title = "Visit data"
    sheet.append(["id", "score", "arm", "notes"])
    for i in range(1, 22):
        sheet.append([i, 10 + 1.5 * i + i % 5, "B" if i % 2 else "A", "private"])
    book.create_sheet("Dictionary")
    path = tmp_path / "measures.xlsx"
    book.save(path)
    library_question(page, path.name, path.read_bytes(), "What sheets are in @me/measures.xlsx?")
    run = page.get_by_role("button", name="Run from storage")
    run.click()
    page.get_by_text("Visit data", exact=True).first.wait_for(timeout=35000)
    saved = page.get_by_text("Saved in chat · No model call", exact=True)
    saved.first.wait_for()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill('Compare score by arm in @me/measures.xlsx on sheet "Visit data"')
    box.press("Enter")
    run.click()
    page.get_by_role(
        "img", name="Welch two-group comparison with 95% confidence intervals"
    ).wait_for(timeout=35000)
    saved.nth(1).wait_for()
    assert posts[1]["attachment"]["storedFit"]["used"] == 21
    page.get_by_role("button", name="Data library").click()
    people = "id,age\n" + "".join(f"{i},{i + 20}\n" for i in range(20, 0, -1)) + "23,90\n"
    page.get_by_label("Upload library file").set_input_files(
        dict(name="subjects.csv", mimeType="text/csv", buffer=people.encode())
    )
    page.get_by_role("button", name="Use in chat", exact=True).click()
    box.fill(
        'Join @me/measures.xlsx and @me/subjects.csv on id and regress score on age on sheet "Visit data"'
    )
    box.press("Enter")
    run.click()
    chart = page.get_by_role("img", name="Linear regression with 95% confidence intervals")
    chart.wait_for(timeout=35000)
    saved.nth(2).wait_for()
    attachment = posts[2]["attachment"]
    assert attachment["joinedSource"]["name"] == "subjects.csv"
    fit = attachment["storedFit"]
    assert fit["left_only"] == fit["right_only"] == 1 and fit["used"] == 20
    assert fit["terms"][0]["value"] == pytest.approx(1.5)
    assert not gets and "private" not in str(posts)
    page.reload()
    chart.wait_for()
    assert not gets
    with page.expect_download() as exported:
        page.get_by_role("button", name="Download estimates JSON").last.click()
    report = json.loads(exported.value.path().read_text(encoding="utf-8-sig"))
    assert report["fit"] == fit and report["confidenceLevel"] == 0.95
    assert report["sources"] == [attachment["inspection"], attachment["joinedSource"]]
    assert "Matched on id" in report["summary"]


@pytest.mark.django_db(transaction=True)
def test_library_stored_correlation(isolated_inventory, chat):
    page, posts = chat
    data = b"age,score\n1,4\n2,7\n3,NA\n4,6\n5,11\n"
    library_question(
        page, "panel.csv", data, "Is age correlated with score in @me/panel.csv from storage?"
    )
    page.get_by_role("button", name="Run from storage").click()
    page.get_by_role("img", name="Pearson correlation with 95% confidence intervals").wait_for(
        timeout=35000
    )
    fit = posts[0]["attachment"]["storedFit"]
    assert fit["used"] == 4 and fit["missing"] == 1
    svg = download(page, "Download estimates SVG")
    assert "age · score" in svg and "Pearson r" in svg


@pytest.mark.django_db(transaction=True)
def test_library_discover_and_report(isolated_inventory, chat, tmp_path):
    excel = pytest.importorskip("openpyxl")
    page, posts = chat
    reads = []
    page.on(
        "request",
        lambda r: (
            reads.append(r.url) if r.method == "GET" and "/api/files/versions/" in r.url else None
        ),
    )
    box = page.get_by_role("textbox", name="Ask Solvio")
    for filename, sheet, field in [
        ("outcomes.xlsx", "Visits", "CRP"),
        ("design.xlsx", "Participants", "arm"),
    ]:
        book = excel.Workbook()
        book.active.title = "Overview"
        book.active.append(["Description"])
        book.active.append(["private text"])
        ws = book.create_sheet(sheet)
        ws.append(["subject_id", field])
        for i in range(16) if field == "CRP" else reversed(range(16)):
            ws.append(
                [
                    f"private-{i}",
                    (i % 5 + 2 * (i % 2) if i != 8 else None)
                    if field == "CRP"
                    else ("A" if i % 2 else "B"),
                ]
            )
        path = tmp_path / filename
        book.save(path)
        page.get_by_role("button", name="Data library").click()
        page.get_by_label("Upload library file").set_input_files(
            dict(name=filename, mimeType="application/octet-stream", buffer=path.read_bytes())
        )
        page.locator("article").filter(has_text=filename).get_by_role(
            "button", name="Reference in chat"
        ).click(timeout=25000)
        box.fill("")

    def ask(text):
        box.fill(text)
        box.press("Enter")
        page.get_by_role("button", name="Run from storage").click()

    ask(
        "Is CRP associated with arm across @me/outcomes.xlsx and @me/design.xlsx? Include a report."
    )
    chart = page.get_by_role("img", name="Welch two-group comparison with 95% confidence intervals")
    chart.wait_for(timeout=45000)
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    fit = posts[0]["attachment"]["storedFit"]
    assert fit["used"] == 15 and fit["missing"] == 1
    assert fit["groups"][0]["mean"] == pytest.approx(sum(i % 5 + 2 for i in range(1, 16, 2)) / 8)
    assert not reads and "private" not in str(posts)
    page.reload()
    chart.wait_for()
    html = download(page, "Download research report")
    assert all(
        v in html
        for v in (
            "<svg",
            "Visits",
            "Participants",
            "subject_id",
            "excluded for missing",
            "outcomes.xlsx",
            "design.xlsx",
            "Results",
            "SHA-256",
        )
    )
    assert "private" not in html and "<script" not in html
    ask("Analyze @me/outcomes.xlsx and @me/design.xlsx and prepare a report")
    review = page.get_by_role("region", name="Dataset review")
    review.wait_for(timeout=35000)
    assert "16 matched on subject_id" in review.inner_text() and not reads and len(posts) == 1
    review.get_by_role("button", name=re.compile("^Analyze CRP")).click()
    chart.nth(1).wait_for(timeout=35000)
    assert posts[1]["attachment"]["storedFit"] == fit and not reads


@pytest.mark.django_db(transaction=True)
def test_library_multiple_matching_sheets(isolated_inventory, chat, tmp_path):
    excel = pytest.importorskip("openpyxl")
    page, posts = chat
    book = excel.Workbook()
    book.active.title = "Before"
    book.create_sheet("After")
    for sheet in book.worksheets:
        sheet.append(["age", "score"])
        for i in range(12):
            sheet.append([i + 34, (i if sheet.title == "Before" else -i) + i % 3])
    path = tmp_path / "survey.xlsx"
    book.save(path)
    library_question(
        page, path.name, path.read_bytes(), "Is age related to score in @me/survey.xlsx?"
    )
    page.get_by_role("button", name="Run from storage").click()
    review = page.get_by_role("region", name="Dataset review")
    review.wait_for(timeout=35000)
    assert review.get_by_role("button").count() == 2 and not posts
    review.get_by_role("button", name=re.compile("After")).click()
    page.get_by_role("img", name="Pearson correlation with 95% confidence intervals").wait_for(
        timeout=35000
    )
    assert len(posts) == 1
    result = posts[0]["attachment"]
    assert "Sheet After" in result["text"]
    assert result["storedFit"]["terms"][0]["value"] < -0.9


@pytest.mark.django_db(transaction=True)
def test_library_public_airquality(isolated_inventory, chat, tmp_path):
    """Artificially split R's public airquality table, then compare to the unsplit fit."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Independent reference requires R")
    excel = pytest.importorskip("openpyxl")
    result = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
        options(digits=16)
        d <- datasets::airquality
        write.csv(d, "air.csv",row.names=FALSE)
        m <- lm(Ozone ~ Temp + Wind, data=d)
        cat(nobs(m), coef(m)[1], summary(m)$r.squared, t(cbind(coef(m),confint(m))[-1,]))
    """,
        ],
        cwd=tmp_path,
        text=True,
    )
    with (tmp_path / "air.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    book = excel.Workbook()
    sheet = book.active
    sheet.title = "Weather"
    sheet.append(["record_id", "Temp", "Wind"])
    for i, row in reversed(list(enumerate(rows))):
        sheet.append([i, float(row["Temp"]), float(row["Wind"])])
    path = tmp_path / "weather.xlsx"
    book.save(path)
    ozone = "record_id,Ozone\n" + "".join(f"{i},{r['Ozone']}\n" for i, r in enumerate(rows))
    page, posts = chat
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Upload library file").set_input_files(
        dict(name="ozone.csv", mimeType="text/csv", buffer=ozone.encode())
    )
    page.get_by_role("button", name="Use in chat", exact=True).click()
    page.get_by_role("textbox", name="Ask Solvio").fill("")
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Upload library file").set_input_files(
        dict(name=path.name, mimeType="application/octet-stream", buffer=path.read_bytes())
    )
    page.get_by_role("button", name="Reference in chat", exact=True).click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Is ozone associated with temp adjusting for wind in @me/ozone.csv and @me/weather.xlsx?"
    )
    box.press("Enter")
    page.get_by_role("button", name="Run from storage").click()
    page.get_by_role("img", name="Linear regression with 95% confidence intervals").wait_for(
        timeout=45000
    )
    fit = posts[0]["attachment"]["storedFit"]
    assert fit["used"] + fit["missing"] == len(rows) and fit["left_only"] == fit["right_only"] == 0
    actual = [fit["used"], fit["intercept"], fit["r2"]]
    for t in fit["terms"]:
        actual.extend(t[k] for k in ("value", "low", "high"))
    assert actual == pytest.approx([float(x) for x in result.split()], rel=1e-9, abs=1e-10)

    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    box.fill(
        "Investigate whether ozone is associated with temp adjusting for wind in @me/ozone.csv and @me/weather.xlsx. Include a report."
    )
    box.press("Enter")
    page.get_by_role("button", name="Run from storage").click()
    page.get_by_role(
        "img", name="Association investigation with 95% confidence intervals"
    ).wait_for(timeout=45000)
    investigation = posts[1]["attachment"]["storedFit"]
    assert investigation["terms"] == fit["terms"]
    checks = investigation["investigation"]
    assert checks["available"] == fit["used"] and checks["omitted"][0]["label"] == "Wind"
    assert [s["kind"] for s in checks["scenarios"]] == ["low_outcome", "high_outcome", "influence"]
    assert checks["scenarios"][0]["rows"] == len(rows)
    assert checks["interaction"] is None


@pytest.mark.django_db(transaction=True)
def test_library_chat_investigation(isolated_inventory, chat):
    page, posts = chat
    rows = ["record_id,score,dose,age,arm"]
    for i in range(1, 81):
        age = 20 + i % 17
        dose = i % 11 + age
        score = 2 * dose - 4 * age + (i % 2) * (dose - 22) + i % 5
        rows.append(
            ",".join(
                map(
                    str,
                    [
                        f"private-{i}",
                        score if i % 13 else "",
                        dose,
                        age if i % 7 else "",
                        "B" if i % 2 else "A",
                    ],
                )
            )
        )
    library_question(
        page,
        "visits.csv",
        "\n".join(rows).encode(),
        "Investigate whether score is associated with dose adjusting for age and check subgroup differences by arm in @me/visits.csv. Include a report.",
    )
    figure = page.get_by_role("img", name="Association investigation with 95% confidence intervals")
    figure.wait_for(timeout=45000)
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    assert len(posts) == 1 and "private-" not in str(posts)
    fit = posts[0]["attachment"]["storedFit"]
    checks = fit["investigation"]
    assert checks["challenge"]["field"] == "age"
    assert checks["challenge"]["estimates"][0]["term"]
    assert checks["refinement"]["kind"] == "hc3"
    assert checks["refinement"]["shape"]
    assert checks["available"] == 74 and fit["used"] == 63 and checks["interaction"]
    assert len(checks["scenarios"]) == 5
    page.reload()
    figure.wait_for()
    for title in (
        "How robust is the finding?",
        "Alternative model checks",
        "Adjustment and selection",
        "Missing data and influence",
        "Subgroup differences",
        "Alternative explanations",
    ):
        page.get_by_role("heading", name=title, exact=True).wait_for()
    html = download(page, "Download research report")
    assert all(
        term in html
        for term in (
            "Slope difference",
            "Cook’s distance",
            "HC3 interval",
            "Median to Q3",
            "observed pairs",
            "low",
            "<svg",
            "SHA-256",
        )
    )
    assert "private-" not in html
    report = json.loads(download(page, "Download estimates JSON"))
    assert report["fit"] == fit


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["personal", "shared-files"], indirect=True)
@pytest.mark.parametrize(
    "family,question,title,diagnostic",
    [
        (
            "logistic",
            "Is readmission associated with dose adjusting for age in @me/cohort.csv?",
            "Logistic regression",
            "In-sample Brier score",
        ),
        (
            "cox",
            "Investigate whether days is associated with dose adjusting for age using event indicator death in @me/cohort.csv.",
            "Cox survival analysis",
            "Proportional hazards check",
        ),
        (
            "repeated",
            "Investigate whether score is associated with week adjusting for age in @me/cohort.csv.",
            "Repeated measurements",
            "independent participants",
        ),
    ],
)
def test_library_outcome_investigation(
    isolated_inventory, chat, family, question, title, diagnostic, request
):
    import random

    page, posts = chat
    rng = random.Random(431)
    rows = ["participant_id,score,week,dose,age,death,days,readmission"]
    for i in range(180):
        subject = i // 3 if family == "repeated" else i
        values = [
            f"hidden-{subject}",
            50 + 2 * (i % 3) + rng.random(),
            i % 3,
            rng.randrange(15),
            21 + subject % 45 if i % 17 else "",
            rng.randrange(2),
            rng.randrange(1, 55),
            rng.randrange(2),
        ]
        rows.append(",".join(map(str, values)))
    if request.node.callspec.params["chat"] == "shared-files":
        question = question.replace("@me/", "@project2/")
    library_question(page, "cohort.csv", "\n".join(rows).encode(), question)
    if family == "logistic":
        page.get_by_text("Which measure is the outcome?", exact=False).wait_for(timeout=30000)
        assert not posts
        page.get_by_role("button", name="readmission", exact=True).click()
    figure = page.get_by_role("img", name=title + " with 95% confidence intervals")
    figure.wait_for(timeout=45000)
    page.get_by_role("heading", name="Model diagnostics", exact=True).wait_for()
    assert len(posts) == 1 and "hidden-" not in str(posts)
    checks = posts[0]["attachment"]["storedFit"]["investigation"]
    assert checks["diagnostics"]["family"] == family
    assert checks["refinement"]["kind"] == ("balanced" if family == "repeated" else "score")
    assert checks["refinement"]["alternative"]
    assert checks["refinement"]["adjusted"]
    assert len(checks["scenarios"]) == 3
    page.reload()
    figure.wait_for()
    html = download(page, "Download research report")
    assert diagnostic in html and "hidden-" not in html and "<svg" in html
    assert "Competing explanations" in html
    expected = dict(cox="periods", logistic="bend", repeated="participants")
    assert checks["challenge"]["kind"] == expected[family]
    assert checks["challenge"]["estimates"][0]["term"]
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Investigate competing explanations and revise the conclusion.")
    page.get_by_text("Test competing explanations for", exact=False).last.wait_for()
    box.press("Enter")
    page.get_by_text("Saved in chat · No model call", exact=True).nth(1).wait_for(timeout=35000)
    assert len(posts) == 2 and posts[1]["replayOf"]
    saved = posts[1]["attachment"]
    assert saved["inspection"] == posts[0]["attachment"]["inspection"]
    assert saved["storedFit"]["investigation"]["challenge"] == checks["challenge"]
    if family == "repeated":
        assert "independent observations" not in html
    else:
        assert "log scale" in html and "Ordinary least squares" not in html


@pytest.mark.django_db(transaction=True)
def test_library_refine_investigation(isolated_inventory, chat, monkeypatch):
    import random

    page, posts = chat
    rng = random.Random(381)
    rows = ["participant_id,score,dose,age,smoking,arm"]
    for i in range(96):
        values = [
            f"hidden-{i}",
            rng.random(),
            rng.randrange(11),
            20 + i % 39,
            ("Y" if i % 2 else "N") if i % 8 else "",
            "B" if i % 3 else "A",
        ]
        rows.append(",".join(map(str, values)))
    library_question(
        page,
        "visits.csv",
        "\n".join(rows).encode(),
        "Investigate whether score is associated with dose adjusting for age in @me/visits.csv.",
    )
    saved = page.get_by_text("Saved in chat · No model call", exact=True)
    saved.first.wait_for(timeout=40000)
    page.reload()
    saved.first.wait_for()
    box = page.get_by_role("textbox", name="Ask Solvio")

    def refine(q, index):
        box.fill(q)
        page.get_by_text("Refit score on dose", exact=False).last.wait_for()
        box.press("Enter")
        saved.nth(index).wait_for(timeout=30000)
        assert len(posts) == index + 1 and posts[index]["replayOf"]
        assert posts[index]["attachment"]["inspection"] == posts[0]["attachment"]["inspection"]
        return posts[index]["attachment"]["storedFit"]

    fit = refine("Adjust for smoking too and update the report.", 1)
    check = fit["investigation"]["comparison"]
    assert check["used"] == 96 and check["shared"] == fit["used"] == 84
    assert check["estimate"] == posts[0]["attachment"]["storedFit"]["terms"][0]
    assert [t["label"] for t in fit["terms"]] == ["dose", "age", "smoking"]
    fit = refine("Check subgroup differences by arm.", 2)
    assert fit["investigation"]["interaction"]
    page.reload()
    saved.nth(2).wait_for()
    fit = refine("Drop smoking and compare with the previous model.", 3)
    assert fit["used"] == 96 and fit["investigation"]["comparison"]["shared"] == 84
    assert fit["investigation"]["interaction"]
    page.get_by_role("button", name="Previous investigation", exact=False).last.wait_for()
    with page.expect_download() as exported:
        page.get_by_role("button", name="Download research report").last.click()
    html = exported.value.path().read_text()
    assert all(
        s in html
        for s in [
            "Previous · shared",
            "Revised · shared",
            "Model comparison",
            "smoking",
            "SHA-256",
            "Model settings and inputs",
        ]
    )
    assert "hidden-" not in html and "hidden-" not in str(posts)
    box.fill("Compare that with the previous model.")
    box.press("Enter")
    page.wait_for_function("document.querySelector('textarea').value === ''")
    assert len(posts) == 4
    # Branch from the initial analysis without inheriting later subgroup checks.
    page.get_by_role("button", name="Ask about this summary").first.click()
    fit = refine("Compare models with and without age.", 4)
    assert posts[4]["replayOf"] == posts[1]["replayOf"]
    assert [term["label"] for term in fit["terms"]] == ["dose"]
    assert fit["investigation"]["interaction"] is None
    with page.expect_download() as exported:
        page.get_by_role("button", name="Download estimates JSON").last.click()
    record = json.loads(exported.value.path().read_text())
    assert record["plan"]["previous"]["predictors"] == ["dose", "age"]
    assert record["fit"]["investigation"]["comparison"]["shared"] == 96
    assert record["fit"]["investigation"]["refinement"]["controls"] == []
    box.fill("Which conclusions remain robust?")
    page.get_by_text("Show robustness checks and alternative models").wait_for()
    box.press("Enter")
    page.wait_for_function("document.querySelector('textarea').value === ''")
    assert len(posts) == 5

    # Follow the exact refit into an evidence comparison. No connection to live services.
    searches, prompts = [], []

    async def records(kind, terms, *, screen=False, screen_pool=False, prior=()):
        searches.append(terms)
        return [{"kind": kind, "count": 1, "query": " AND ".join(terms)}], [
            dict(
                kind=kind,
                key="PMID 1234",
                detail="Example journal",
                title="Example study",
                url="https://pubmed.ncbi.nlm.nih.gov/1234/",
                excerpt="Dose predicted score (beta 0.6, 95% CI 0.4 to 0.8).",
            )
        ]

    async def follow(*args, **kwargs):
        yield '{"action":"finish"}'

    async def answer(system, messages, **kwargs):
        prompts.append(messages)
        yield "Dose predicted score {{source 1}}."

    async def checks(*args):
        return [], ""

    monkeypatch.setattr("solvio.evidence.retrieve", records)
    monkeypatch.setattr("solvio.orchestrator.generate", follow)
    monkeypatch.setattr("solvio.agent.generate", answer)
    monkeypatch.setattr("solvio.agent.assess", checks)

    def guard(route):
        posts.append(route.request.post_data_json)
        route.continue_()

    page.route("**/api/chat", guard)
    page.get_by_text("Investigate this estimate in PubMed", exact=False).last.wait_for()
    box.fill("How does this result compare with published studies? Include an integrated report.")
    page.get_by_text("Review PubMed comparison", exact=False).wait_for()
    box.press("Enter")
    approval = page.get_by_role("button", name="Approve investigation", exact=True)
    approval.wait_for()
    assert len(posts) == 6 and posts[-1]["findingRef"]["stored"] and "attachment" not in posts[-1]
    assert not searches and not prompts
    with page.expect_response("**/api/runs/*/report?analysis=*", timeout=20000) as response:
        approval.click()
    page.get_by_text("Published estimates to review", exact=True).wait_for(timeout=15000)
    assert searches == [["dose", "score"]] and prompts and "visits.csv" not in str(prompts)
    assert response.value.ok, response.value.text()[:250]
    report = response.value.json()
    assert report["replay"]["snapshot"]["analyses"][0]["storedFit"]["terms"] == fit["terms"]
    assert "Numerical comparison with PubMed" in report["markdown"]
    page.get_by_role("region", name="Report preview").get_by_text(
        "Numerical comparison with PubMed"
    ).wait_for()
    with page.expect_download() as exported:
        page.get_by_role("button", name="HTML", exact=True).last.click()
    html = exported.value.path().read_text()
    assert "with 95% confidence intervals" in html and "PMID 1234" in html and "hidden-" not in html
    page.get_by_role("button", name="Close preview", exact=True).click()
    box.fill("Prepare an integrated research report.")
    with page.expect_response("**/api/runs/*/report?analysis=*") as response:
        box.press("Enter")
    assert response.value.ok
    assert response.value.json()["replay"]["sha256"] == report["replay"]["sha256"]
    assert len(posts) == 6 and len(searches) == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("family", ["cox", "linear", "logistic", "repeated"])
def test_library_site_comparison(isolated_inventory, chat, tmp_path, family):
    """Use the composer, actual offline runner, saved chat and independent R fits."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("The site reference requires R")
    subprocess.run(
        ["Rscript", "--vanilla", "benchmarks/stored_sites.R", str(tmp_path), family], check=True
    )
    page, posts = chat
    goal = (
        "Does interferon gamma predict time to serious infection after adjusting for age"
        if family == "cox"
        else "Investigate whether score is associated with dose adjusting for age"
    )
    followup = family == "linear"
    question = goal + " in @me/cohort.csv?" + ("" if followup else " Compare across institutions.")
    library_question(page, "cohort.csv", (tmp_path / "cohort.csv").read_bytes(), question)
    if followup:
        page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for(timeout=35000)
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill("How consistent is this across sites?")
        box.press("Enter")
    figure = page.get_by_role("img", name="Site estimates with 95% confidence intervals")
    figure.wait_for(timeout=35000)
    # A preview can be visible while the worker is still saving. Wait for the
    # final turn before reloading and sending a question about its estimates.
    page.get_by_text("Saved in chat · No model call", exact=True).nth(int(followup)).wait_for(
        timeout=35000
    )
    assert len(posts) == 1 + int(followup)
    if followup:
        assert posts[-1]["replayOf"]
    saved = posts[-1]["attachment"]
    assert "hidden-" not in str(saved) and "Scripps" not in str(saved)
    assert saved["storedPlan"]["site"] == ("center" if family == "cox" else "hospital")
    fit = saved["storedFit"]
    if family == "cox":
        periods = fit["investigation"]["challenge"]["estimates"]
        with (tmp_path / "periods.csv").open() as stream:
            for row, check in zip(csv.DictReader(stream), periods, strict=True):
                for field in ("value", "low", "high"):
                    assert check["term"][field] == pytest.approx(float(row[field]), rel=1e-6)
    assert (
        fit["investigation"]["diagnostics"]["family"] == family
        if family != "linear"
        else not fit["investigation"]["diagnostics"]
    )
    sites = fit["investigation"]["sites"]
    with (tmp_path / "fits.csv").open() as stream:
        expected = list(csv.DictReader(stream))
    assert len(expected) == (13 if family == "cox" else 5)
    for row, profile, reference in zip(sites["rows"], sites["profiles"], expected, strict=True):
        assert profile["available"] == int(reference["available"])
        assert profile["missing"][2] == int(reference["missing"])
        if row["used"] >= 12:
            assert profile["summaries"][2][1] == pytest.approx(float(reference["median"]))
        else:
            assert profile["summaries"] == []
        assert row["used"] == int(reference["used"])
        for key in ("local", "omitted", "crude", "inclusive"):
            t = (row | profile)[key]
            if not reference[key + "1"]:
                assert t == ("few" if row["used"] < 12 else "few_events")
                continue
            for n, field in enumerate(("value", "low", "high", "se"), 1):
                assert t[field] == pytest.approx(float(reference[key + str(n)]), rel=1e-6, abs=1e-9)
    with (tmp_path / "heterogeneity.csv").open() as stream:
        for field, value in next(csv.DictReader(stream)).items():
            assert sites["heterogeneity"][field] == pytest.approx(float(value), rel=1e-6, abs=1e-10)
    page.reload()
    figure.wait_for()
    page.get_by_text("How much do exclusions and adjustment explain?").click()
    page.get_by_text("before exclusions", exact=False).first.wait_for()
    panel = page.locator(".stored-sites")
    if family == "cox":
        panel.screenshot(path=tmp_path / "site-comparison.png")
    page.get_by_role("button", name="Leave one site out").click()
    page.get_by_role("img", name="Leave one site out with 95% confidence intervals").wait_for()
    page.get_by_label("Inspect site").select_option("2")
    assert "Site 3" in page.locator(".stored-sites [aria-live]").inner_text()
    if family == "cox":
        panel.screenshot(path=tmp_path / "omission-comparison.png")
    assert "Omit Site 3" in download(page, "Download site SVG")
    panel.get_by_text("What differs across sites?").click()
    panel.get_by_role("table", name="Effect of exclusions and adjustment").wait_for()
    panel.get_by_role("combobox", name="Compare", exact=True).select_option(label="age")
    assert "Missing age" in panel.get_by_role("table").inner_text()
    if family == "linear":
        panel.screenshot(path=tmp_path / "profiles.png")
    with page.expect_download() as report:
        page.get_by_role("button", name="Download research report", exact=True).last.click()
    html = report.value.path().read_text()
    assert "Cochran" in html and "hidden-" not in html and html.count("<svg") == 3
    assert "Omit Site 1" in html and "data-sites=" in html
    if family == "cox":
        assert "3 of 13" in html and "Too few events" in html

    assert "before exclusions" in html
    assert "Crude, complete" in html and "Missing age" in html
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Why do the hospitals disagree?")
    hint = page.get_by_role("status").filter(has_text="Explain site differences")
    hint.wait_for()
    assert hint.inner_text().count("No model call") == 1
    box.press("Enter")
    page.get_by_text("Saved site estimates · No model call", exact=True).wait_for()
    assert posts[-1]["siteReview"] and posts[-1]["analysisRef"]
    assert not posts[-1].get("attachment")
    page.reload()
    page.get_by_text("Saved site estimates · No model call", exact=True).wait_for()
    answer = page.locator(".exchange").last.inner_text()
    assert "Population and measurement" in answer
    assert "before exclusions" in answer and "hidden-" not in answer
    if family == "linear":
        first = posts[-1]["analysisRef"]
        box.fill("Could missing data explain this?")
        box.press("Enter")
        page.get_by_text("Saved site estimates · No model call", exact=True).nth(1).wait_for()
        reply = page.locator(".exchange").last.inner_text()
        assert posts[-1]["analysisRef"] == first
        assert "Every site excluded" in reply and "Cochran" not in reply
        box.fill("Which hospital drives the result?")
        box.press("Enter")
        page.get_by_text("Saved site estimates · No model call", exact=True).nth(2).wait_for()
        reply = page.locator(".exchange").last.inner_text()
        assert "Omitting site 1" in reply and "Population and measurement" not in reply
        page.locator(".exchange").last.screenshot(path=tmp_path / "follow-up.png")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("kind", ["clarify", "automatic", "proposal", "direction"])
def test_library_research_objective(isolated_inventory, chat, tmp_path, monkeypatch, kind):
    """A question with no model name, an ambiguous follow-up and an optional question-only plan."""

    from solvio import analysis_plans

    calls = []

    async def planner(system, messages, **options):
        calls.append(json.loads(messages[0]["content"]))
        yield json.dumps(
            dict(
                outcome="readmission", exposure="smoking", adjustments=["age"], time_to_event=False
            )
        )

    monkeypatch.setattr(analysis_plans, "generate", planner)
    page, posts = chat
    rng = random.Random(83)
    lines = ["participant_id,readmission,age_years,smoking_status,baseline_bmi"]
    for i in range(160):
        age = 20 + i % 55
        smoke = rng.randrange(2)
        event = int(rng.random() < 0.18 + 0.17 * smoke + 0.002 * age)
        lines.append(
            f"private-{i},{event},{age if i % 12 else ''},{smoke},{22 + rng.randrange(14)}"
        )
    q = {
        "clarify": "What factors are associated with readmission in @me/cohort.csv?",
        "direction": "Is smoking associated with readmission adjusting for age in @me/cohort.csv?",
        "automatic": "I want to understand whether smoking increases the risk of readmission in @me/cohort.csv.",
        "proposal": "Our research objective is to study smoking as a marker for readmission while taking age into consideration in @me/cohort.csv.",
    }[kind]
    library_question(page, "cohort.csv", "\n".join(lines).encode(), q)
    if kind == "direction":
        page.get_by_text("Which measure is the outcome?", exact=False).wait_for(timeout=30000)
        assert not calls and not posts
        page.get_by_role("button", name="readmission", exact=True).click()
    if kind == "clarify":
        page.get_by_text("Which factor should I investigate", exact=False).wait_for(timeout=30000)
        assert not calls and not posts
        page.locator(".objective-review").screenshot(path=tmp_path / "objective.png")
        reply = page.get_by_role("textbox", name="Refine the research question")
        reply.fill("Start with smoking, adjusting for age")
        reply.press("Enter")
    if kind == "proposal":
        page.get_by_text("Interpret the question with", exact=False).click(timeout=30000)
        reviewed = page.locator(".objective-review blockquote").inner_text()
        assert reviewed == q.replace("@me/cohort.csv", "this table").rstrip(".")
        page.get_by_role("button", name="Suggest a plan", exact=True).click()
        run = page.get_by_role("button", name="Run this analysis", exact=True)
        run.wait_for()
        assert calls == [{"question": reviewed}] and not posts
        run.click()
    saved = page.locator(".analysis-save-status").filter(has_text="Saved in chat")
    saved.first.wait_for(timeout=35000)
    assert len(posts) == 1 and len(calls) == int(kind == "proposal")
    saved_result = posts[0]["attachment"]
    assert bool(saved_result.get("objectivePlanner")) == (kind == "proposal")
    assert "private-" not in str(saved_result)
    plan = saved_result["storedPlan"]
    assert plan["family"] == "logistic" and plan["field"] == "readmission"
    assert plan["predictors"] == (
        ["smoking_status"] if kind == "automatic" else ["smoking_status", "age_years"]
    )
    assert saved_result["storedFit"]["missing"] == (0 if kind == "automatic" else 14)
    if kind == "clarify":
        assert "Start with smoking" in posts[0]["question"]
    page.reload()
    saved.first.wait_for()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Also adjust for baseline BMI")
    box.press("Enter")
    saved.nth(1).wait_for(timeout=35000)
    assert posts[1]["replayOf"]
    revised = posts[1]["attachment"]
    assert revised["storedPlan"]["predictors"] == plan["predictors"] + ["baseline_bmi"]
    assert (
        revised["storedFit"]["investigation"]["comparison"]["shared"]
        == saved_result["storedFit"]["used"]
    )
    with page.expect_download() as report:
        page.get_by_role("button", name="Download research report", exact=True).last.click()
    html = report.value.path().read_text()
    assert "Model comparison" in html and "baseline_bmi" in html and "private-" not in html


@pytest.mark.django_db(transaction=True)
def test_library_objective_public_air(isolated_inventory, chat, tmp_path):
    """Check a first-person research goal on public data against independent R estimates."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("The public air quality reference requires R")
    subprocess.run(
        ["Rscript", "--vanilla", "benchmarks/stored_public.R", str(tmp_path)], check=True
    )
    page, posts = chat
    library_question(
        page,
        "air.csv",
        (tmp_path / "air.csv").read_bytes(),
        "I want to understand whether temperature predicts ozone after adjusting for wind speed in @me/air.csv. Include a report.",
    )
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for(timeout=45000)
    assert len(posts) == 1
    fit = posts[0]["attachment"]["storedFit"]
    with (tmp_path / "air-reference.csv").open() as stream:
        expected = next(csv.DictReader(stream))
    with (tmp_path / "air-bend.csv").open() as stream:
        reference = next(csv.DictReader(stream))
    alternative = fit["investigation"]["challenge"]["estimates"][0]["term"]
    for field in ("value", "low", "high"):
        assert alternative[field] == pytest.approx(float(reference[field]), rel=1e-6)
    assert [term["label"] for term in fit["terms"]] == ["temperature", "wind_speed"]
    assert (fit["used"], fit["missing"]) == (int(expected["used"]), int(expected["missing"]))
    for field in ("value", "low", "high"):
        assert fit["terms"][0][field] == pytest.approx(float(expected[field]), rel=1e-6)
    assert fit["investigation"]["refinement"]["alternative"]
    page.get_by_role(
        "img", name="Association investigation with 95% confidence intervals"
    ).wait_for()
    # Keep the fixed composer below the result in the captured example.
    page.set_viewport_size({"width": 1440, "height": 3100})
    page.locator(".exchange").last.screenshot(path=tmp_path / "air-analysis.png")
    with page.expect_download() as report:
        page.get_by_role("button", name="Download research report", exact=True).last.click()
    report.value.save_as(tmp_path / "air-report.html")
    html = (tmp_path / "air-report.html").read_text()
    assert "wind_speed" in html and "Missing data and influence" in html and "<svg" in html


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "case",
    [
        "public",
        "reversal",
        "ambiguous",
        "duplicate",
        "discover",
        "semantic",
        "quality",
        "clean",
        "guided",
        "updates",
        "public_updates",
        "background",
        "background_retry",
        "background_missing",
        "background_reuse",
        "prepare",
    ],
)
def test_library_linked_objective(isolated_inventory, chat, tmp_path, case, monkeypatch):
    """One question, two files, no local downloads or hidden model submissions."""
    import shutil
    import subprocess

    page, posts = chat
    transfers = []
    page.on(
        "request",
        lambda r: (
            transfers.append(r.url)
            if (
                (r.method == "GET" and "/api/files/versions/" in r.url)
                or "/api/analysis/plan" in r.url
            )
            else None
        ),
    )
    if case in (
        "public_updates",
        "background",
        "background_retry",
        "background_missing",
        "background_reuse",
    ):
        if not shutil.which("Rscript"):
            pytest.skip("Independent reference requires R")
        refs = subprocess.check_output(
            [
                "Rscript",
                "--vanilla",
                "-e",
                """
        library(survival)
        options(digits=16)
        for (n in c(200,312,350)){
            d=head(pbc,n)
            if (n == 350 && commandArgs(trailingOnly=TRUE)[1] == "background_missing"){
                d$age[1:10]=NA
                d$albumin[6:10]=NA
            }
            if (n == 350 && commandArgs(trailingOnly=TRUE)[1] == "background_reuse"){
                d=head(pbc,200)
                d$bili=d$bili*1.2
            }
            prefix=if(n==200) "" else if(n==312) "new-" else "last-"
            write.csv(with(d,data.frame(participant_id=id,bilirubin=bili)),paste0(prefix,"outcomes.csv"),row.names=FALSE)
            write.csv(with(d,data.frame(participant_id=id,albumin=albumin,age=age))[n:1,],paste0(prefix,"measures.csv"),row.names=FALSE)
            fit=lm(bili~albumin+age,data=d)
            cat(nobs(fit),coef(fit)[2],confint(fit)[2,]," ")
        }
        cat(coef(lm(bili~albumin+age,data=pbc[11:200,]))[2])
        """,
                case,
            ],
            cwd=tmp_path,
            text=True,
        )
        values = [float(x) for x in refs.split()]
        expected, final, roster_reference = values[:8], values[8:12], values[12]
        question = "Using @me/outcomes.csv and @me/measures.csv, does albumin predict bilirubin after adjusting for age? Include a report."
    elif case == "public":
        if not shutil.which("Rscript"):
            pytest.skip("Independent reference requires R")
        reference = subprocess.check_output(
            [
                "Rscript",
                "--vanilla",
                "-e",
                """
            library(survival)
            options(digits=16)
            a=with(pbc,data.frame(participant_id=id, follow_up_days=time, death=as.integer(status==2), age=age))
            b=with(subset(pbcseq,day==0),data.frame(participant_id=id,bilirubin=bili,albumin=albumin))
            write.csv(a,"outcomes.csv",row.names=FALSE)
            write.csv(b[nrow(b):1,],"measures.csv",row.names=FALSE)
            d=merge(a,b,by="participant_id")
            m=coxph(Surv(follow_up_days,death)~bilirubin+age,d,ties="breslow")
            cat(nrow(d),nrow(a)-nrow(d),mean(d$age),mean(a$age[!a$participant_id %in% b$participant_id]),
                exp(coef(m)[1]),exp(confint(m)[1,]))
        """,
            ],
            cwd=tmp_path,
            text=True,
        )
        expected = [float(x) for x in reference.split()]
        question = "I want to understand whether bilirubin predicts time to death after adjusting for age using @me/outcomes.csv and @me/measures.csv. Include a report."
    else:
        alt = ",sample_id" if case == "ambiguous" else ""
        a = ["participant_id,score" + alt]
        b = ["participant_id,dose,age,weight,baseline_bmi" + alt]
        for i in range(120):
            age = 22 + i % 35
            dose = age + i % 9
            suffix = f",sample-{i}" if alt else ""
            a.append(f"hidden-{i},{2 * dose - 4 * age + i % 7}{suffix}")
            key = 0 if i == 1 and case == "duplicate" else i
            b.append(f"hidden-{key},{dose},{age},{i % 13 + 53},{i % 11 + 20}{suffix}")
        (tmp_path / "outcomes.csv").write_text("\n".join(a))
        if case in ("clean", "prepare", "guided"):
            b[9] = b[9].replace("hidden-8,38,", "hidden-8,-999,")
        if case == "quality":
            b[5] = "hidden-4,9999,26,,24"
            b[6] = "hidden-5,31,27,58,unknown"
        (tmp_path / "measures.csv").write_text("\n".join([b[0], *reversed(b[1:])]))
        question = "Using @me/outcomes.csv and @me/measures.csv, does dose predict score after adjusting for age and weight? Include a report."
    box = page.get_by_role("textbox", name="Ask Solvio")
    names = ["outcomes.csv", "measures.csv"]
    if case == "guided":
        names.append("protocol.csv")
        (tmp_path / "protocol.csv").write_text(
            "table,variable,type,missing,min\nmeasures,dose,numeric,-999,0\noutcomes,score,numeric,,\n"
        )
    if case == "updates":
        names.append("checks.csv")
        (tmp_path / "checks.csv").write_text(
            "table,left,operator,right\nmeasures.csv,age,<=,dose\n"
        )
    for filename in names:
        page.get_by_role("button", name="Data library").click()
        page.get_by_label("Upload library file").set_input_files(
            dict(name=filename, mimeType="text/csv", buffer=(tmp_path / filename).read_bytes())
        )
        page.locator("article").filter(has_text=filename).get_by_role(
            "button", name="Use in chat"
        ).click(timeout=25000)
        box.fill("")
    if case == "semantic":
        box.fill("Using my data, does dose predict score after adjusting for age and weight?")
        box.press("Enter")
        reply = page.get_by_role("region", name="Library results")
        reply.get_by_text("Confirm both tables", exact=False).wait_for()
        assert not posts and not transfers
        question = "Run plan 1"
    if case == "discover":
        question = "Can you link @me/outcomes.csv and @me/measures.csv?"
    if case == "prepare":
        box.fill("Clean @me/measures.csv")
        box.press("Enter")
        review = page.get_by_role("region", name="Data preparation")
        option = review.get_by_role("checkbox")
        option.wait_for(timeout=10000)
        assert not option.is_checked()
        option.check()
        review.get_by_role("button", name="Save cleaned copy").click()
        page.get_by_text("Saved a separate copy.", exact=False).wait_for(timeout=10000)
        assert not posts and not transfers
        return
    if case == "quality":
        question = "Check data quality across @me/outcomes.csv and @me/measures.csv."
    box.fill(question)
    box.press("Enter")
    if case == "quality":
        page.get_by_text("Data quality across the source files.", exact=False).wait_for(
            timeout=30000
        )
        text = page.locator("body").inner_text()
        for msg in ("dose (1 extreme)", "weight (1 missing)", "baseline_bmi (mixed type)"):
            assert msg in text
        assert not posts and not transfers and "hidden-" not in text
        return
    if case == "discover":
        page.get_by_text("The IDs are unique", exact=False).wait_for(timeout=30000)
        assert not posts
        refine = page.get_by_role("textbox", name="Refine the research question")
        refine.fill("What factors predict score?")
        refine.press("Enter")
        page.get_by_text("Which factor should I investigate", exact=False).wait_for()
        assert not posts
        refine.fill("Start with dose, adjusting for age and weight")
        refine.press("Enter")
    if case == "duplicate":
        page.get_by_text("I found no shared ID", exact=False).wait_for(timeout=30000)
        assert not posts and not transfers
        assert not page.get_by_role("button", name="Run this analysis").count()
        return
    if case == "ambiguous":
        key = page.get_by_role("combobox", name="Match records by")
        key.wait_for(timeout=30000)
        assert not posts
        key.select_option(index=1)
    if case in ("public", "ambiguous"):
        run = page.get_by_role("button", name="Run this analysis", exact=True)
        run.wait_for(timeout=30000)
        assert not posts
        if case == "public":
            assert "106 unmatched" in page.locator(".objective-review").inner_text()
        run.click()
    saved = page.get_by_text("Saved in chat · No model call", exact=True)
    saved.first.wait_for(timeout=45000)
    assert not transfers and len(posts) == 1 and "hidden-" not in str(posts)
    result = posts[0]["attachment"]
    plan, fit = result["storedPlan"], result["storedFit"]
    assert (
        plan["key"] == "participant_id"
        and plan["other"]["sha256"] == result["joinedSource"]["sha256"]
    )
    if case in ("background", "background_retry", "background_missing", "background_reuse"):
        panel = page.get_by_role("region", name="Background study")
        url = page.url
        origin = url.split("#")[0].rstrip("/")
        try:
            page.get_by_role("button", name="Draft a background study request").click()
            assert box.input_value() == "Monitor study releases in the background"
            box.fill(box.input_value() + ", alert me on a change of at least 0.5")
            box.press("Enter")
            panel.locator("summary").click(timeout=9000)
            panel.get_by_text("absolute change of at least 0.5", exact=False).wait_for()

            def upload(name):
                panel.get_by_label("Add release files").set_input_files(
                    dict(
                        name=name,
                        mimeType="text/csv",
                        buffer=(tmp_path / ("new-" + name)).read_bytes(),
                    )
                )

            panel.get_by_label("Release label").fill("followup-01")
            upload("outcomes.csv")
            panel.get_by_text("Waiting for measures.csv", exact=False).wait_for()
            page.reload()
            panel.locator("summary").wait_for()
            if case == "background_retry":
                panel.locator("summary").click()
                panel.get_by_role("button", name="Continue release").click()
            else:
                box.fill("Which files are missing from release followup-01?")
                box.press("Enter")
                panel.get_by_text("Received outcomes.csv v2").wait_for(timeout=9000)
                assert not panel.get_by_label("Release label").input_value()
                box.fill(
                    "Resume study release followup-01"
                    if case == "background"
                    else "Can you continue the study release?"
                )
                box.press("Enter")
                panel.get_by_text("Add only measures.csv to followup-01.").wait_for(timeout=9000)
                assert panel.get_by_label("Release label").input_value() == "followup-01"
                assert len(posts) == 1 and not transfers
                upload("outcomes.csv")
                panel.get_by_text("Add only the missing files.", exact=False).wait_for(timeout=9000)
                page.wait_for_function(
                    """() => !document.querySelector('input[aria-label="Add release files"]').disabled"""
                )
            if case == "background_retry":
                from solvio import study_releases

                execute = study_releases.library_pilot.execute
                defer = study_releases.defer
                outages = []

                async def interrupted(plan, versions, recheck, **kwargs):
                    if len(outages) < 4:
                        outages.append(True)
                        return study_releases.error("Storage runner offline", 503)
                    return await execute(plan, versions, recheck, **kwargs)

                def shorter_backoff(watch, seconds=12, **fields):
                    return defer(watch, 0 if fields.get("attempts") else seconds, **fields)

                monkeypatch.setattr(study_releases.library_pilot, "execute", interrupted)
                monkeypatch.setattr(study_releases, "defer", shorter_backoff)
            with page.expect_response(
                lambda r: r.url.endswith("/api/files") and r.request.method == "POST"
            ) as posted:
                upload("measures.csv")
            assert posted.value.ok
            page.goto("about:blank")
            for _ in range(100):
                inbox = page.request.get(origin + "/api/notifications").json()
                if any(item.get("release") == "followup-01" for item in inbox["items"]):
                    break
                time.sleep(0.5)
            page.goto(url)
            if case == "background_retry":
                panel.locator("summary").click()
                panel.get_by_role("button", name="Retry release followup-01").wait_for()
                failed = next(i for i in inbox["items"] if i.get("release") == "followup-01")
                assert "retry options" in failed["studyHint"]
                assert len(outages) == 4
                box.fill("Retry study release followup-01")
                box.press("Enter")
                panel.get_by_text("queued again", exact=False).wait_for()
                saved.nth(1).wait_for(timeout=50000)
                assert len(posts) == 1 and not transfers
                assert not panel.get_by_role("button", name="Retry release followup-01").count()
            else:
                saved.nth(1).wait_for(timeout=12000)
            assert len(posts) == 1 and not transfers
            item = next(i for i in inbox["items"] if i.get("release") == "followup-01")
            turns = page.request.get(origin + "/api/conversations/" + item["thread_id"]).json()[
                "turns"
            ]
            assert len(turns) == (3 if case == "background_retry" else 2)
            assert turns[1]["id"] == item["id"]
            if case == "background_retry":
                assert turns[1]["plan"]["studyRelease"]["retryable"]
                assert (
                    turns[1]["plan"]["studyRelease"]["sources"]
                    == turns[-1]["plan"]["studyRelease"]["sources"]
                )
            assert turns[-1]["plan"]["studyRelease"]["validation"]["passed"]
            comparison = turns[-1]["plan"]["studyRelease"]["sensitivity"]
            assert (
                comparison["common"] == 200
                and comparison["entered"] == 112
                and comparison["left"] == 0
            )
            assert abs(comparison["sharedDelta"]) < 1e-9 and len(comparison["rows"]) == 4
            assert comparison["rows"][2]["term"]["value"] == pytest.approx(expected[1], rel=1e-6)
            page.get_by_role("region", name="Study release comparison").get_by_text(
                "shift disappears", exact=False
            ).wait_for()
            updated = turns[-1]["attachment"]["storedFit"]
            term = updated["terms"][0]
            assert [updated["used"], term["value"], term["low"], term["high"]] == pytest.approx(
                expected[4:], rel=1e-6
            )
            with page.expect_download() as report:
                page.get_by_role("button", name="Download research report", exact=True).last.click()
            report.value.save_as(tmp_path / "background.html")
            html = (tmp_path / "background.html").read_text()
            assert "threshold of 0.5" in html and "data-release" in html and "sharedDelta" in html
            if case in ("background", "background_missing", "background_reuse"):
                panel.locator("summary").click()
                panel.get_by_label("Release label").fill("followup-02")
                panel.get_by_label("Add release files").set_input_files(
                    [
                        dict(
                            name=name,
                            mimeType="text/csv",
                            buffer=(tmp_path / ("last-" + name)).read_bytes(),
                        )
                        for name in names
                        if case != "background_reuse" or name == "outcomes.csv"
                    ]
                )
                if case == "background_reuse":
                    panel.get_by_text("Waiting for measures.csv", exact=False).wait_for()
                    box.fill("Reuse the original files for study release followup-02")
                    box.press("Enter")
                    panel.get_by_text("Reuse from original analysis · measures.csv v1").wait_for(
                        timeout=9000
                    )
                    panel.get_by_text("New uploads · outcomes.csv v3").wait_for()
                    panel.get_by_text("Newer versions excluded · measures.csv v2").wait_for()
                    assert len(posts) == 1 and not transfers
                    panel.get_by_role("button", name="Reuse originals and validate").click()
                    page.get_by_text("Reused by request · measures.csv v1", exact=False).wait_for(
                        timeout=55000
                    )
                saved.nth(2).wait_for(timeout=55000)
                if case == "background_reuse":
                    figure = page.get_by_role("region", name="Study release comparison").last
                    figure.get_by_text("bilirubin × 1.2", exact=False).wait_for(timeout=5000)
                    assert "Raw estimates · Check measurement scales" in figure.inner_text()
                    with page.expect_download() as checked:
                        page.get_by_role(
                            "button", name="Download research report", exact=True
                        ).last.click()
                    checked.value.save_as(tmp_path / "rescaled-report.html")
                    assert "bilirubin × 1.2" in (tmp_path / "rescaled-report.html").read_text()
                if case == "background_missing":
                    figure = page.get_by_role("region", name="Study release comparison").last
                    figure.get_by_text("Release · roster", exact=True).wait_for()
                    assert figure.locator("svg g").count() == 6
                    with page.expect_download() as detailed:
                        page.get_by_role(
                            "button", name="Download research report", exact=True
                        ).last.click()
                    detailed.value.save_as(tmp_path / "missing-report.html")
                    exported = (tmp_path / "missing-report.html").read_text()
                    assert (
                        "10 lost complete records" in exported and "Original · roster" in exported
                    )
            box.fill("Stop background monitoring")
            box.press("Enter")
            panel.wait_for(state="detached")
            page.reload()
            saved.nth(1).wait_for()
            box.fill("How did our estimates change across study releases?")
            box.press("Enter")
            history = page.locator("details[data-study-history]")
            history.get_by_role("button", name="Download history SVG").wait_for()
            assert len(posts) == 1 and not transfers
            with page.expect_download() as audit:
                history.get_by_role("button", name="Download history JSON").click()
            records = json.loads(audit.value.path().read_text())
            with page.expect_download() as history_report:
                history.get_by_role("button", name="Download history report").click()
            history_report.value.save_as(tmp_path / "study-history.html")
            document = (tmp_path / "study-history.html").read_text()
            assert "Original refit" in document and "<svg" in document and "<script" not in document
            assert records["attempts"][-1]["validation"] in document
            assert records["attempts"][-1]["settings"]["predictors"] == ["albumin", "age"]
            assert len(records["attempts"]) == 2 and len(records["groups"]) == 1
            group = records["groups"][0]
            assert group["reference"]["term"]["value"] == pytest.approx(expected[1], rel=1e-6)
            assert group["entries"][0]["delta"] == pytest.approx(
                expected[5] - expected[1], rel=1e-6
            )
            if case in ("background", "background_missing", "background_reuse"):
                assert len(group["entries"]) == 2
                last = group["entries"][-1]
                assert last["label"] == "followup-02"
                if case == "background_reuse":
                    reuse = records["attempts"][-1]["reuse"]
                    assert reuse["originals"] == [group["reference"]["sources"][1]]
                    assert reuse["sources"] == records["attempts"][-1]["sources"]
                    assert "measures.csv v1 (reused original)" in document
                    assert last["n"] == last["common"] == 200
                    scale = last["scaleCheck"]
                    assert scale["patterns"][0]["field"] == "bilirubin"
                    assert scale["patterns"][0]["multiplier"] == pytest.approx(1.2)
                    assert scale["onOriginalScale"]["value"] == pytest.approx(expected[1], rel=1e-6)
                    assert "Check measurement scales for followup-02" in document
                    assert "The largest shift" not in document
                    history.locator("details[data-scales] summary").click()
                    box.fill("Could a change in units explain the shift across study releases?")
                    box.press("Enter")
                    history.locator("details[data-scales] p").last.wait_for(timeout=5000)
                    assert "bilirubin × 1.2" in history.locator("details[data-scales]").inner_text()
                    assert len(posts) == 1 and not transfers
                if case == "background_missing":
                    assert last["rosterSize"] == 200 and last["common"] == 190
                    assert {gap["field"]: gap["lost"] for gap in last["gaps"]} == {
                        "age": 10,
                        "albumin": 5,
                    }
                    assert [r["n"] for r in last["availability"]["rows"]] == [200, 190]
                    assert abs(last["sharedDelta"]) < 1e-9
                    assert last["availability"]["delta"] == pytest.approx(
                        roster_reference - expected[1], rel=1e-6
                    )
                    assert "roster shift disappears" in document
                    assert "10 newly missing" in document and "5 newly missing" in document
                    assert "10 lost complete records" in document
                    box.fill(
                        "How did missing measurements affect the estimates across study releases?"
                    )
                    box.press("Enter")
                    history.locator("details[data-completeness] p").last.wait_for()
                    assert (
                        "roster shift disappears"
                        in history.locator("details[data-completeness]").inner_text()
                    )
                    assert len(posts) == 1 and not transfers
                t = last["term"]
                assert [last["n"], t["value"], t["low"], t["high"]] == pytest.approx(
                    final, rel=1e-6
                )
                with page.expect_download() as graph:
                    history.get_by_role("button", name="Download history SVG").click()
                graph.value.save_as(tmp_path / "study-history.svg")
                plot = (tmp_path / "study-history.svg").read_text()
                assert "followup-02" in plot and "Original refit" in plot
            else:
                assert records["attempts"][0]["status"] == "failed" and len(group["entries"]) == 1
            from zipfile import ZipFile

            history.locator("summary").first.click()
            box.fill("Give me R code to reproduce our study release results")
            box.press("Enter")
            history.get_by_role("button", name="Download R replay without data").wait_for()
            assert len(posts) == 1 and not transfers
            with page.expect_download() as offline:
                history.get_by_role("button", name="Download R replay without data").click()
            with ZipFile(offline.value.path()) as archive:
                assert set(archive.namelist()) == {"study.json", "verify.R", "README.txt"}
                manifest = archive.read("study.json")
                assert len(json.loads(manifest)["releases"]) == len(group["entries"])
            assert not transfers
            with page.expect_download() as private:
                history.get_by_role("button", name="Download private ZIP with study data").click()
            replay = tmp_path / "replay"
            with ZipFile(private.value.path()) as archive:
                assert archive.read("study.json") == manifest
                assert len(archive.namelist()) == 3 + len(transfers)
                assert len(transfers) == 2 * (len(group["entries"]) + 1)
                assert all(
                    re.fullmatch(r"inputs/\d+-[12]\.csv|README\.txt|study\.json|verify\.R", path)
                    for path in archive.namelist()
                )
                archive.extractall(replay)
            check = subprocess.run(
                ["Rscript", "--vanilla", "verify.R"], cwd=replay, text=True, capture_output=True
            )
            assert check.returncode == 0, check.stderr
            assert "Verified input hashes" in check.stdout
            if case == "background_reuse":
                assert "Verified reused original versions for followup-02" in check.stdout
                assert "Verified paired measurement scales for followup-02" in check.stdout
                assert check.stdout.count("Update on shared participants") == 1
                tampered = json.loads(manifest)
                tampered["releases"][-1]["reuse"]["originals"][0]["number"] = 2
                (replay / "study.json").write_text(json.dumps(tampered))
                rejected = subprocess.run(
                    ["Rscript", "--vanilla", "verify.R"], cwd=replay, text=True, capture_output=True
                )
                assert rejected.returncode and "identical" in rejected.stderr
                (replay / "study.json").write_bytes(manifest)
            else:
                assert check.stdout.count("Update on shared participants") == len(group["entries"])
            if case in ("background", "background_missing", "background_reuse"):
                assert "followup-02" in check.stdout
                if case == "background_missing":
                    assert "Update within linked roster" in check.stdout
                (replay / "inputs/1-2.csv").write_bytes(b"changed")
                mismatch = subprocess.run(
                    ["Rscript", "--vanilla", "verify.R"], cwd=replay, text=True, capture_output=True
                )
                assert mismatch.returncode and "SHA-256 mismatch" in mismatch.stderr
        except Exception:
            print(page.locator("body").inner_text()[-1600:])
            raise
        return
    if case == "public_updates":
        panel = page.get_by_role("region", name="Study updates")
        try:
            box.fill("Rerun this analysis when I upload new data")
            box.press("Enter")
            panel.get_by_text("No new data since", exact=False).wait_for(timeout=10000)
            for filename in names:
                page.get_by_role("button", name="Data library").click()
                page.get_by_label("New version of " + filename).set_input_files(
                    dict(
                        name=filename,
                        mimeType="text/csv",
                        buffer=(tmp_path / ("new-" + filename)).read_bytes(),
                    )
                )
                if filename == "outcomes.csv":
                    panel.get_by_text("participant coverage differs", exact=False).wait_for(
                        timeout=9000
                    )
                    assert len(posts) == 1
            saved.nth(1).wait_for(timeout=40000)
            assert len(posts) == 2 and not transfers
            for post, start in zip(posts, [0, 4], strict=True):
                model = post["attachment"]["storedFit"]
                term = model["terms"][0]
                assert term["label"] == "albumin"
                assert [model["used"], term["value"], term["low"], term["high"]] == pytest.approx(
                    expected[start : start + 4], rel=1e-6
                )
            with page.expect_download() as report:
                page.get_by_role("button", name="Download research report", exact=True).last.click()
            report.value.save_as(tmp_path / "public-update.html")
        except Exception:
            print(page.locator("body").inner_text()[-1300:])
            raise
        return
    if case == "updates":

        def ask(text):
            box.fill(text)
            box.press("Enter")

        def version(bad=False):
            page.get_by_role("button", name="Data library").click()
            payload = []
            for i, row in enumerate((tmp_path / "measures.csv").read_text().splitlines()):
                fields = row.split(",")
                if i:
                    fields[1] = str(0 if bad and i == 1 else int(fields[1]) * 2)
                payload.append(",".join(fields))
            page.get_by_label("New version of measures.csv").set_input_files(
                dict(name="measures.csv", mimeType="text/csv", buffer="\n".join(payload).encode())
            )

        try:
            ask("Automatically analyze new versions using @me/checks.csv")
            panel = page.get_by_role("region", name="Study updates")
            panel.get_by_text("No new data since", exact=False).wait_for(timeout=8000)
            version(True)
            panel.get_by_text("Failed age <= dose", exact=False).wait_for(timeout=8000)
            assert len(posts) == 1
            version()
            saved.nth(1).wait_for(timeout=35000)
            assert len(posts) == 2 and not transfers
            latest = posts[1]["attachment"]
            assert latest["joinedSource"]["number"] == 3 and result["joinedSource"]["number"] == 1
            assert latest["storedFit"]["terms"][0]["value"] == pytest.approx(
                fit["terms"][0]["value"] / 2, rel=1e-6
            )
            panel.get_by_role("button", name="Check now").click()
            panel.get_by_text("already been analyzed", exact=False).wait_for(timeout=8000)
            assert len(posts) == 2
            panel.get_by_role("button", name="Stop automatic analysis").click()
            panel.wait_for(state="hidden")
            page.reload()
            page.get_by_text(
                "Earlier and latest study versions for dose", exact=False
            ).first.wait_for(timeout=12000)
            with page.expect_download() as report:
                page.get_by_role("button", name="Download research report", exact=True).last.click()
            report.value.save_as(tmp_path / "updated.html")
            html = (tmp_path / "updated.html").read_text()
            assert "Study protocol checks.csv v1" in html and "Validation SHA-256" in html
        except Exception:
            print(page.locator("body").inner_text()[-1700:])
            raise
        return
    if case in ("clean", "guided"):
        assert fit["used"] == 120
        box.fill(
            "Clean the data using @me/protocol.csv and compare results"
            if case == "guided"
            else "Clean the data and compare results"
        )
        box.press("Enter")
        review = page.get_by_role("region", name="Data preparation")
        try:
            check = review.get_by_role("checkbox")
            check.wait_for(timeout=10000)
            if case == "guided":
                assert check.is_checked() and "Study checks" in review.inner_text()
            else:
                assert not check.is_checked() and "Treat -999 as missing" in review.inner_text()
            check.check()
            review.get_by_role("button", name="Save copy and compare results").click()
            saved.nth(1).wait_for(timeout=30000)
        except Exception:
            print(page.locator("body").inner_text()[-1200:])
            raise
        revised = posts[1]["attachment"]
        assert revised["inspection"] == result["inspection"]
        assert revised["storedPlan"]["predictors"] == plan["predictors"]
        assert revised["joinedSource"]["id"] != result["joinedSource"]["id"]
        assert revised["storedFit"]["used"] == 119
        assert revised["storedFit"]["terms"][0]["value"] > 0 > fit["terms"][0]["value"]
        assert not transfers and "hidden-" not in str(posts)
        page.reload()
        page.get_by_text("The point estimate reverses direction.", exact=False).first.wait_for()
        with page.expect_download() as report:
            page.get_by_role("button", name="Download research report", exact=True).last.click()
        report.value.save_as(tmp_path / "prepared.html")
        text = (tmp_path / "prepared.html").read_text()
        for part in [
            "Before and after preparation",
            "dictionary protocol.csv v1" if case == "guided" else "Treat -999 as missing",
            plan["other"]["sha256"],
            revised["joinedSource"]["sha256"],
        ]:
            assert part in text
        return
    if case == "public":
        assert plan["family"] == "cox" and plan["event"] == "death"
        age = next(m for m in fit["linkage"] if m["field"] == "age")
        t = fit["terms"][0]
        assert [
            fit["used"],
            fit["left_only"],
            age["matched"]["mean"],
            age["unmatched"]["mean"],
            t["value"],
            t["low"],
            t["high"],
        ] == pytest.approx(expected, rel=1e-6)
    else:
        assert fit["terms"][0]["value"] > 0 > fit["investigation"]["common"]["value"]
        assert [t["label"] for t in fit["investigation"]["individual"]] == ["age", "weight"]
    page.reload()
    page.get_by_role("heading", name="Which records contributed?").wait_for()
    page.set_viewport_size({"width": 1440, "height": 4100})
    page.locator(".exchange").last.screenshot(path=tmp_path / "linked.png")
    with page.expect_download() as report:
        page.get_by_role("button", name="Download research report", exact=True).last.click()
    report.value.save_as(tmp_path / "linked.html")
    html = (tmp_path / "linked.html").read_text()
    for part in [
        "Which records contributed?",
        "outcomes.csv",
        "measures.csv",
        "participant_id",
        "Research question",
        "<svg",
        plan["sha256"],
        plan["other"]["sha256"],
        "standardized difference" if case == "public" else "Why did the direction change?",
    ]:
        assert part in html
    if case == "reversal":
        box.fill("Also adjust for baseline BMI")
        box.press("Enter")
        saved.nth(1).wait_for(timeout=35000)
        assert (
            posts[1]["replayOf"]
            and posts[1]["attachment"]["joinedSource"] == result["joinedSource"]
        )
        assert posts[1]["attachment"]["storedFit"]["investigation"]["comparison"]["shared"] == 120


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "case",
    [
        "visits",
        "baseline",
        "clarify",
        "trend",
        "irregular",
        "labs_first",
        "updated",
        "auto_visits",
        "auto_baseline",
        "auto_irregular",
        "auto_updated",
        "auto_trend",
        "auto_clarify",
        "auto_binary",
        "auto_choose",
        "auto_timing",
        "auto_dictionary",
        "auto_prepare",
        "auto_bad_units",
    ],
)
def test_library_visit_units(isolated_inventory, chat, tmp_path, case):
    """Recover the original R analysis after splitting and reordering public records."""
    automatic = case.startswith("auto_")
    choose_files = case == "auto_choose"
    choose_timing = case == "auto_timing"
    bad_units = case == "auto_bad_units"
    mapped = case == "auto_dictionary" or bad_units
    prepare = case == "auto_prepare"
    if prepare:
        case = "visits"
        (tmp_path / "prepare").touch()
    elif mapped:
        case = "irregular"
    elif choose_files:
        case = "trend"
    elif choose_timing:
        case = "updated"
    else:
        case = case.removeprefix("auto_")
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Independent reference requires R")
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
        library(survival)
        library(sandwich)
        options(digits=16)
        a=with(subset(pbc,id<=312),data.frame(participant_id=id,age=age,sex=sex))
        b=with(pbcseq,data.frame(participant_id=id,day=day,albumin=albumin))
        c=with(pbcseq,data.frame(participant_id=id,day=day,bilirubin=bili))
        e=with(subset(pbc,id<=312),data.frame(participant_id=id,follow_up_days=time,death=as.integer(status==2)))
        write.csv(a,"people.csv",row.names=FALSE)
        write.csv(b[nrow(b):1,],"visits.csv",row.names=FALSE)
        write.csv(c,"labs.csv",row.names=FALSE)
        write.csv(e[nrow(e):1,],"outcomes.csv",row.names=FALSE)
        d=merge(pbcseq,pbc[,c("id","age")],by="id",suffixes=c("_visit",""))
        follow=merge(a,e)
        risk=tmerge(follow,follow,id=participant_id,endpoint=event(follow_up_days,death))
        risk=tmerge(risk,c,id=participant_id,exposure=tdc(day,bilirubin))
        changing=coxph(Surv(tstart,tstop,endpoint)~exposure+age,data=risk,ties="breslow")
        entry=coxph(Surv(time,status==2)~bili+age,subset(merge(pbcseq,pbc[,c("id","time","status","age")],by="id",suffixes=c("_visit","")),day==0),ties="breslow")
        m=lm(bili~albumin+age+day,d)
        v=vcovCL(m,cluster=~id,type="HC1")
        cat(nobs(m),coef(m)[2],coef(m)[2]+qt(c(.025,.975),311)*sqrt(v[2,2])," ")
        trend=lm(bili~day+age,d)
        v=vcovCL(trend,cluster=~id,type="HC1")
        cat(nobs(trend),coef(trend)[2],coef(trend)[2]+qt(c(.025,.975),311)*sqrt(v[2,2])," ")
        # The two public tables differ on one baseline bilirubin. The uploaded
        # measurements come from pbcseq, so use those actual day-zero values.
        baseline=merge(subset(pbcseq,day==0)[,c("id","bili","albumin")],pbc[,c("id","time","status","age")],by="id")
        z=coxph(Surv(time,status==2)~bili+age+albumin,baseline,ties="breslow")
        cat(z$n,exp(coef(z)[1]),exp(confint(z)[1,]))
        library(nlme)
        check=function(df){
            df=na.omit(df[,c("id","albumin","bili","age","day")])
            fit=lme(bili~albumin+age+day,random=~1|id,data=df)
            df$avg=ave(df$albumin,df$id)
            df$dev=df$albumin-df$avg
            split=lme(bili~dev+avg+age+day,random=~1|id,data=df)
            cat(" ",fixef(fit)[2],fixef(fit)[2]+qnorm(c(.025,.975))*sqrt(vcov(fit)[2,2]),
                sigma(fit),fixef(split)[2:3])
        }
        check(d)
        d$scaled=(d$day-max(d$day)/2)/(max(d$day)/2)
        selected=lme(bili~albumin+age+scaled+I(scaled^2),random=~scaled|id,data=d)
        selectedAIC=AIC(update(selected,method="ML"))
        # Deliberately perturb the observation process, preserving an independent
        # reference on the original visit clock. No two visits are within a week.
        stopifnot(min(unlist(tapply(b$day,b$participant_id,diff)))>7)
        earlier=function(id,day) day>0 & id%%3!=0
        gap=function(id,day) id%%2==0 & day>0 & day==ave(day,id,FUN=max)
        b$day=b$day-4*earlier(b$participant_id,b$day)
        c$bilirubin[gap(c$participant_id,c$day)]=NA
        write.csv(b[nrow(b):1,],"early.csv",row.names=FALSE)
        write.csv(c,"irregular.csv",row.names=FALSE)
        # A second export describes the same records with unrelated headings,
        # elapsed hours, and two laboratory scales mixed in one column.
        encoded=with(b,data.frame(rid=participant_id,t1=24*day,
            x17=ifelse(participant_id%%2==0,albumin*10,albumin),
            scale=ifelse(participant_id%%2==0,"g/L","g/dL")))
        write.csv(encoded[nrow(encoded):1,],"encoded.csv",row.names=FALSE)
        write.csv(with(c,data.frame(pid=participant_id,vday=day,z22=bilirubin*10)),
                  "assessments.csv",row.names=FALSE)
        d$bili[gap(d$id,d$day)]=NA
        m=lm(bili~albumin+age+day,d)
        v=vcovCL(m,cluster=~id,type="HC1")
        cat(" ",nobs(m),coef(m)[2],coef(m)[2]+qt(c(.025,.975),311)*sqrt(v[2,2]))
        check(d)
        same=subset(d,!earlier(id,day))
        intact=subset(d,!id %in% d$id[is.na(d$bili)])
        slope=function(df) fixef(lme(bili~albumin+age+day,random=~1|id,data=df,na.action=na.omit))[2]
        cat(" ",slope(same),slope(intact),sum(is.na(d$bili)),sum(earlier(d$id,d$day)))
        f=lme(bili~albumin+age+day,random=~1|id,data=d,na.action=na.omit)
        missing=is.na(d$bili)
        predictions=predict(f,newdata=d[missing,],level=1)
        shift=function(delta){
            shifted=d
            shifted$bili[missing]=predictions+delta*sigma(f)
            slope(shifted)
        }
        intercept_variance=as.numeric(getVarCov(f))
        cat(" ",shift(-1),shift(1),intercept_variance/(intercept_variance+sigma(f)^2))
        m=lm(bili~albumin+day,d)
        v=vcovCL(m,cluster=~id,type="HC1")
        cat(" ",nobs(m),coef(m)[2],coef(m)[2]+qt(c(.025,.975),311)*sqrt(v[2,2]),
            fixef(lme(bili~albumin+day,random=~1|id,data=d,na.action=na.omit))[2])
        for (model in list(entry,changing))cat(" ",model$n,exp(coef(model)[1]),exp(confint(model)[1,]))
        cat(" ",fixef(selected)[2],sqrt(getVarCov(selected)[2,2])*2/max(d$day),selectedAIC)
        # Tight convergence stabilizes the final information matrix for Wald intervals.
        binary=glm(I(status==2)~bili+age+albumin,baseline,family=binomial(),control=glm.control(epsilon=1e-12))
        cat(" ",nobs(binary),exp(coef(binary)[2]),exp(confint.default(binary)[2,]))
        flag=function(v){
            q=quantile(v,c(.25,.75),na.rm=TRUE)
            width=3*diff(q)
            !is.na(v) & width>0 & (v<q[1]-width | v>q[2]+width)
        }
        marked=with(d,flag(bili)|flag(albumin)|flag(age))
        cat(" ",sum(marked),slope(d[!marked,]))
        if(file.exists("prepare")){
            raw=merge(pbcseq,pbc[,c("id","age")],by="id",suffixes=c("_visit",""))
            marked=raw$id==1 & raw$day==0
            stopifnot(sum(marked)==1)
            raw$albumin[marked]=-999
            write.csv(with(raw,data.frame(participant_id=id,day=day,albumin=albumin)),
                      "visits.csv",row.names=FALSE)
            for (df in list(raw,raw[!marked,])){
                m=lm(bili~albumin+age+day,df)
                v=vcovCL(m,cluster=~id,type="HC1")
                cat(" ",nobs(m),coef(m)[2],coef(m)[2]+qt(c(.025,.975),311)*sqrt(v[2,2]),slope(df))
            }
        }
        """,
        ],
        cwd=tmp_path,
        text=True,
    )
    values = [float(x) for x in reference.split()]
    names = ["labs.csv", "people.csv", "visits.csv"]
    if case == "visits":
        goal = "does albumin predict bilirubin after adjusting for age and day?"
        expected = values[57:61] if prepare else values[:4]
    elif case == "irregular":
        names = ["irregular.csv", "people.csv", "early.csv"]
        goal = (
            "does time-varying albumin predict bilirubin after adjusting for age and day? "
            "Use the latest lab within 7 days. Fit a mixed-effects model. "
            "Check whether missing visits change the conclusion."
        )
        if mapped:
            names = ["assessments.csv", "people.csv", "encoded.csv"]
            goal = (
                goal.replace("albumin", "albumin in g/dL")
                .replace("bilirubin", "bilirubin in mg/dL")
                .replace("7 days", "one week")
                + " Check data quality and compare alternative measurement windows."
            )
            (tmp_path / "dictionary.csv").write_text(
                "table,variable,label,unit,unit_column\n"
                "encoded,rid,Participant identifier,,\n"
                "encoded,t1,Collection time,hours,\n"
                "encoded,x17,Albumin,g/dL,scale\n"
                "assessments,pid,Subject ID,,\n"
                "assessments,vday,Visit day,days,\n"
                "assessments,z22,Bilirubin,mg/L,\n"
            )
        expected = values[18:22]
    elif case == "labs_first":
        names = ["early.csv", "irregular.csv"]
        goal = (
            "fit a mixed-effects model to test whether albumin predicts bilirubin adjusting "
            "for day. Use the latest lab within 7 days."
        )
        expected = values[35:39]
    elif case == "updated":
        names = ["labs.csv", "people.csv", "outcomes.csv"]
        goal = "does time-varying bilirubin predict time to death after adjusting for age?"
        if choose_timing:
            goal = "does bilirubin predict time to death after adjusting for age?"
        expected = values[40:44]
    elif case == "trend":
        names = names[:2]
        goal = "how does bilirubin change over time after adjusting for age?"
        expected = values[4:8]
    else:
        names.append("outcomes.csv")
        prefix = "baseline " if case == "baseline" else ""
        goal = f"does {prefix}bilirubin predict time to death after adjusting for age and albumin?"
        expected = values[8:12]
        if case == "binary":
            goal = "does baseline bilirubin predict death after adjusting for age and albumin?"
            expected = values[51:55]
    page, posts = chat
    transfers = []
    page.on(
        "request",
        lambda r: (
            transfers.append(r.url)
            if (r.method == "GET" and "/api/files/versions/" in r.url)
            or "/api/analysis/plan" in r.url
            else None
        ),
    )
    box = page.get_by_role("textbox", name="Ask Solvio")
    page.get_by_role("button", name="Data library").click()
    uploads = names
    if automatic:
        (tmp_path / "unused.csv").write_text("participant_id,unrelated\n1,71\n")
        uploads = [*names, "unused.csv"]
        if mapped:
            uploads.append("dictionary.csv")
        if choose_files:
            (tmp_path / "alternative.csv").write_text("participant_id,day,bilirubin\n1,0,10\n")
            uploads.append("alternative.csv")
    page.get_by_label("Upload library file").set_input_files(
        [
            dict(name=name, mimeType="text/csv", buffer=(tmp_path / name).read_bytes())
            for name in uploads
        ]
    )
    page.get_by_text(f"{len(uploads)} of {len(uploads)} uploads confirmed.", exact=True).wait_for(
        timeout=25000
    )
    if automatic:
        page.get_by_role("button", name="Close library").click()
        refs = "my data and dictionary" if mapped else "my data"
    else:
        page.locator("article").filter(has_text=names[-1]).get_by_role(
            "button", name="Use in chat"
        ).click()
        refs = ", ".join("@me/" + n for n in names[:-1]) + " and @me/" + names[-1]
    question = f"Using {refs}, {goal} Include a report."
    if automatic and case == "baseline":
        question = (
            "Link my participant records, lab measurements, visits and clinical outcomes to test "
            "whether baseline bilirubin predicts time to death after adjusting for age and albumin."
        )
    if automatic and case == "visits":
        question = "Using my data, how does bilirubin vary with albumin across visits after adjusting for age and day?"
    if bad_units:
        question = question.replace("bilirubin in mg/dL", "bilirubin in mmol/L")
    box.fill(question)
    box.press("Enter")
    if bad_units:
        page.get_by_text("Cannot convert z22 from mg/L to mmol/L", exact=False).first.wait_for(
            timeout=8000
        )
        assert not posts and len(transfers) == 1 and "/api/files/versions/" in transfers[0]
        return
    if mapped:
        try:
            page.get_by_text("Check that the mapped IDs", exact=False).wait_for(timeout=9000)
        except Exception:
            print(page.locator("body").inner_text()[-1500:])
            raise
        assert not posts and len(transfers) == 1 and "/api/files/versions/" in transfers[0]
        assert "units from scale" in page.locator("body").inner_text()
        transfers.clear()
        box.fill("Run it")
        box.press("Enter")
    if choose_files:
        page.get_by_text("Which files belong to this study?", exact=False).wait_for(timeout=15000)
        options = page.locator("article").filter(has_text="Check and run plan")
        assert options.count() == 2 and not posts and not transfers
        label = options.filter(has_text="labs.csv").get_by_role("button").inner_text()
        box.fill("Run plan " + label.split()[-1])
        box.press("Enter")
    if case == "clarify" or choose_timing:
        label = "Use time-varying exposure" if choose_timing else "Use day 0"
        timing = page.get_by_role("button", name=label)
        timing.wait_for(timeout=20000)
        assert not posts
        timing.click()
    saved = page.get_by_text("Saved in chat · No model call", exact=True)
    try:
        saved.first.wait_for(timeout=25000)
    except Exception:
        print(page.locator("body").inner_text()[-1500:])
        raise
    assert len(posts) == 1 and not transfers
    result = posts[0]["attachment"]
    fit = result["storedFit"]
    plan = result["storedPlan"]
    assert plan["unit"] == (
        "visit"
        if case in ("visits", "trend", "irregular", "labs_first")
        else "updated"
        if case == "updated"
        else "baseline"
    )
    assert fit["panel"]["matched"] == 1945 and fit["panel"]["participants"] == 312
    if automatic:
        assert "unused.csv" not in str(posts) and "alternative.csv" not in str(posts)
        assert all(n + "#v1" in posts[0]["question"] for n in names)
    if mapped:
        assert "dictionary.csv#v1" in posts[0]["question"]
        assert len(plan["bindings"]) == 6
    if case == "binary":
        assert plan["family"] == "logistic"
    term = fit["terms"][0]
    assert [fit["used"], term["value"], term["low"], term["high"]] == pytest.approx(
        expected, rel=1e-6
    )
    if prepare:
        assert fit["investigation"]["longitudinal"]["effect"]["value"] == pytest.approx(
            values[61], rel=1e-4
        )
        box.fill("Prepare a cleaned copy and compare the results")
        box.press("Enter")
        review = page.get_by_role("region", name="Data preparation")
        choice = review.get_by_label("Treat -999 as missing", exact=False)
        try:
            choice.wait_for(timeout=12000)
            assert not choice.is_checked()
            choice.check()
            review.get_by_role("button", name="Save copy and compare results").click()
            saved.nth(1).wait_for(timeout=35000)
        except Exception:
            print(page.locator("body").inner_text()[-1400:])
            raise
        revised = posts[1]["attachment"]
        for prior, prepared in zip(
            [result["inspection"], result["joinedSource"], *result["additionalSources"]],
            [revised["inspection"], revised["joinedSource"], *revised["additionalSources"]],
            strict=True,
        ):
            if prior["name"] == "visits.csv":
                assert prepared["id"] != prior["id"] and prepared["name"].startswith(
                    "visits-clean-"
                )
            else:
                assert prior == prepared
        assert not transfers
        model = revised["storedFit"]
        est = model["terms"][0]
        assert [model["used"], est["value"], est["low"], est["high"]] == pytest.approx(
            values[62:66], rel=1e-6
        )
        assert model["investigation"]["longitudinal"]["effect"]["value"] == pytest.approx(
            values[66], rel=1e-4
        )
        page.reload()
        page.get_by_text("Before and after preparation for albumin", exact=False).first.wait_for()
        with page.expect_download() as report:
            page.get_by_role("button", name="Download research report", exact=True).last.click()
        report.value.save_as(tmp_path / "prepared.html")
        return
    if case == "updated":
        u = fit["investigation"]["updated"]
        effect = u["effect"]
        assert [u["intervals"], effect["value"], effect["low"], effect["high"]] == pytest.approx(
            values[44:48], rel=1e-6
        )
    if case == "labs_first":
        assert fit["panel"]["origins"] == [1, 0, 1]
        assert fit["investigation"]["longitudinal"]["effect"]["value"] == pytest.approx(
            values[39], rel=1e-4
        )
    if case in ("visits", "irregular"):
        stats = fit["investigation"]["longitudinal"]
        effect = stats["effect"]
        trajectory = stats["trajectory"]
        model = trajectory["candidates"][trajectory["selected"]]
        assert model["slope"] and model["curved"] == (case == "visits")
        if case == "visits":
            assert [
                trajectory["effect"]["value"],
                trajectory["slopeSD"],
                model["aic"],
            ] == pytest.approx(values[48:51], rel=1e-4)
        else:
            assert trajectory["pooled"]["draws"] == 20
        assert [
            effect["value"],
            effect["low"],
            effect["high"],
            stats["residual"],
            stats["within"]["value"],
            stats["between"]["value"],
        ] == pytest.approx(values[12:18] if case == "visits" else values[22:28], rel=1e-4)
        if case == "irregular":
            assert plan["window"] == {"exposure": "albumin", "days": 7}
            assert [stats["exact"]["value"], stats["complete"]["value"]] == pytest.approx(
                values[28:30], rel=1e-4
            )
            assert stats["gaps"] == stats["trailing"] == values[30]
            assert fit["panel"]["timing"]["prior"] == values[31]
            quality = stats["quality"]
            assert quality["flagged"] == values[55]
            assert quality["screened"]["effect"]["value"] == pytest.approx(values[56], rel=1e-4)
            short, long = quality["lab"]["windows"]
            assert short["days"] == 3 and short["used"] == stats["sameDay"]
            assert short["effect"]["value"] == pytest.approx(values[28], rel=1e-4)
            assert long["days"] == 14 and long["used"] == fit["used"]
            assert long["effect"]["value"] == pytest.approx(values[22], rel=1e-4)
            assert [stats["lower"], stats["higher"], stats["icc"]] == pytest.approx(
                values[32:35], rel=1e-4
            )
    page.reload()
    page.get_by_role("heading", name="Which records contributed?").wait_for()
    page.set_viewport_size({"width": 1440, "height": 4100})
    page.locator(".exchange").last.screenshot(path=tmp_path / "units.png")
    if case in ("visits", "irregular"):
        toggle = page.get_by_role("button", name=re.compile(r"Show all [0-9]+ estimates"))
        toggle.click(timeout=5000)
        page.get_by_role("button", name="Show key estimates").click(timeout=5000)
    with page.expect_download() as report:
        page.get_by_role("button", name="Download research report", exact=True).last.click()
    report.value.save_as(tmp_path / "units.html")
    html = (tmp_path / "units.html").read_text()
    for token in [
        *names,
        "participant_id",
        "1945",
        "312",
        "<svg",
        plan["sha256"],
        plan["other"]["sha256"],
        *(spec["sha256"] for spec in plan.get("additional", [])),
    ]:
        assert token in html
    if case == "updated":
        assert "Time-updated exposure" in html and "Baseline exposure" in html
    if case in ("visits", "irregular"):
        assert "Selected trajectory" in html and "Adjusted mean" in html
        assert 'display="none"' not in html and "Omit age" in html
        assert "Mixed-effects analysis" in html and "Within participants" in html
        if case == "irregular":
            assert "Rubin pooling" in html and "Multiple imputation" in html
            assert "same-day labs" in html and "residual SD" in html
            for line in (
                "Data quality",
                "Omitting flagged visits",
                "3-day window",
                "14-day window",
            ):
                assert line in html and line in page.locator("body").inner_text()
        box.fill("Also adjust for sex")
        box.press("Enter")
        saved.nth(1).wait_for(timeout=25000)
        revised = posts[1]["attachment"]
        assert revised["additionalSources"] == result["additionalSources"]
        assert revised["storedFit"]["investigation"]["comparison"]["shared"] == fit["used"]
        assert revised["storedPlan"].get("window") == plan.get("window")
        if mapped:
            assert "Column mappings and units" in html and "units from scale" in html
            assert revised["storedPlan"]["bindings"] == plan["bindings"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("assumption", ["early", "late", "age-first"])
def test_public_survival_validation(chat, tmp_path, assumption):
    """Validate frozen predictions in a different study. Re-run the exported script."""
    import io
    import shutil
    import subprocess
    from pathlib import Path

    if not shutil.which("Rscript"):
        pytest.skip("The public cohorts and reference require R survival")
    reference = subprocess.check_output(
        ["Rscript", "--vanilla", Path(__file__).with_name("survival_validation.R"), assumption],
        text=True,
        cwd=tmp_path,
    )
    expected = [[float(value) for value in line.split()] for line in reference.splitlines()]
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    for filename in ("training.csv", "validation.csv"):
        page.get_by_role("button", name="Data library").click()
        page.get_by_label("Upload library file").set_input_files(tmp_path / filename)
        page.locator("article").filter(has_text=filename).get_by_role(
            "button", name="Use in chat"
        ).click(timeout=25000)
        box.fill("")
    questions = {
        "early": "Train a Cox model using nodes and age on @me/training.csv and validate on "
        "@me/validation.csv at 1095 days. Compare alternatives and explain what holds up.",
        "late": "Will a survival model trained on @me/training.csv using nodes and age "
        "generalize to @me/validation.csv at 1095 days?",
        "age-first": "Train a Cox model on @me/training.csv using age and nodes, then validate "
        "it on @me/validation.csv at 1095 days. What holds up?",
    }
    box.fill(questions[assumption])
    box.press("Enter")
    page.get_by_role("button", name="Reproduce analysis").wait_for(timeout=15000)
    assert len(posts) == 1
    saved = posts[0]["attachment"]
    assert len(saved["run"]["files"]) == 2
    assert "2982 → 686" in saved["text"] and "exaggerated" in saved["text"]
    assert "No alternative clearly improved ranking" in saved["text"]
    if assumption == "age-first":
        assert "depended on the specification" in saved["text"]
        assert "age alone" in saved["text"] and "favors the original" in saved["text"]
    assert "R1393" not in json.dumps(posts)
    assert len(saved["chart"]["rows"]) == 6
    for i, (training, validation, se, paired, slope, slope_se, predicted, observed) in enumerate(
        expected
    ):
        assert saved["chart"]["rows"][2 * i]["value"] == pytest.approx(training, abs=1e-9)
        assert saved["chart"]["rows"][2 * i + 1]["value"] == pytest.approx(validation, abs=1e-9)
        for estimate, error in [(slope, slope_se), (validation, se)]:
            assert (
                f"{estimate:.4g} (95% CI {estimate - 1.96 * error:.4g} to {estimate + 1.96 * error:.4g})"
                in saved["text"]
            )
        assert f"Predicted risk {predicted:.1%}" in saved["text"]
        assert f"{observed:.1%} observed" in saved["text"]
        if i:
            delta = validation - expected[0][1]
            assert (
                f"Paired change {delta:.4g} (95% CI {delta - 1.96 * paired:.4g} to {delta + 1.96 * paired:.4g})"
                in saved["text"]
            )
    card = page.get_by_role("region", name="Analysis snapshot")
    card.get_by_role("button", name="Linear terms · validation", exact=False).click()
    card.screenshot(path=tmp_path / "validation.png")
    for action, name in (
        ("Study report HTML", "report.html"),
        ("Concordance SVG", "scores.svg"),
        ("Reproduce in R", "study.R"),
    ):
        with page.expect_download() as export:
            card.get_by_role("button", name=action).click()
        export.value.save_as(tmp_path / name)
    assert saved["run"]["output"] in (tmp_path / "report.html").read_text()
    assert "Harrell C" in (tmp_path / "scores.svg").read_text()
    out = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "training.csv", "validation.csv"],
        text=True,
        cwd=tmp_path,
    )
    ph = re.findall(r"Time trend p · training ([0-9.e-]+), validation ([0-9.e-]+)\.", saved["text"])
    for actual, target, trend in zip(csv.DictReader(io.StringIO(out)), expected, ph, strict=True):
        assert [float(x) for x in list(actual.values())[1:9]] == pytest.approx(target, abs=1e-8)
        assert f"gave C {float(actual['withinOriginal']):.4g}" in saved["text"]
        for key, value in zip(("trainingPH", "validationPH"), trend, strict=True):
            assert float(value) == pytest.approx(float(actual[key]), rel=0.0005)
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").click()
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()
    assert len(posts) == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("dataset", ["swiss", "binary"])
def test_library_factor_study(chat, tmp_path, dataset):
    """Start with a research question, then challenge the first fit in the same chat."""
    import io
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Reference fits require R")
    page, posts = chat
    binary = dataset == "binary"
    source = "MASS::Pima.tr" if binary else "swiss"
    subprocess.run(
        ["Rscript", "--vanilla", "-e", f'write.csv({source},"table.csv",row.names=FALSE)'],
        cwd=tmp_path,
        check=True,
    )
    library_question(
        page,
        "study.csv",
        (tmp_path / "table.csv").read_bytes(),
        "Which factors predict type in @me/study.csv? Include a report."
        if binary
        else "What predicts Fertility in @me/study.csv? Compare competing explanations and tell me what holds up.",
    )
    replay = page.get_by_role("button", name="Reproduce analysis")
    for i, name in enumerate(["first", "revised"]):
        if i:
            box = page.get_by_role("textbox", name="Ask Solvio")
            box.fill("Drop skin" if binary else "Remove Education and compare")
            box.press("Enter")
        try:
            replay.nth(i).wait_for(timeout=8000)
        except Exception:
            print(page.locator("body").inner_text()[-1200:], len(posts))
            raise
        assert len(posts) == i + 1
        saved = posts[i]["attachment"]
        settings = saved["run"]["settings"]
        assert settings["kind"] == "factors"
        assert settings["plan"]["automatic"] is (not i)
        if i:
            first = posts[0]["attachment"]["run"]
            assert saved["run"]["files"] == first["files"]
            assert settings["plan"]["previous"] == first["settings"]["plan"]["predictors"]
            assert "Previous → revised" in saved["text"]
            assert ("Prediction error fell." if binary else "Prediction error rose.") in saved[
                "text"
            ]
        else:
            assert ("bp → glu, age" if binary else "Agriculture · 0.1942 → -0.1721") in saved[
                "text"
            ]
        card = page.get_by_role("region", name="Analysis snapshot").last
        card.screenshot(path=tmp_path / f"{name}.png")
        card.get_by_role("button", name=re.compile(r"^(?:npreg|Agriculture) ")).click()
        assert "/5 folds" in card.locator(".chart-choice").inner_text()
        for action, suffix in [
            ("Reproduce in R", "R"),
            ("Predictor SVG", "svg"),
            ("Study report HTML", "html"),
        ]:
            with page.expect_download() as export:
                card.get_by_role("button", name=action).click(timeout=3000)
            export.value.save_as(tmp_path / f"{name}.{suffix}")
        assert "Factor omitted" in (tmp_path / f"{name}.svg").read_text()
        assert saved["run"]["input"] in (tmp_path / f"{name}.html").read_text()
        result = subprocess.check_output(
            ["Rscript", "--vanilla", f"{name}.R", "table.csv"], cwd=tmp_path, text=True
        )
        for actual, row in zip(
            csv.DictReader(io.StringIO(result)), saved["chart"]["rows"], strict=True
        ):
            assert actual["factor"] == row["label"]
            assert float(actual["gain"]) == pytest.approx(row["value"], abs=2e-4)
            assert f"{float(actual['joint']):.4g}" in saved["text"]
            line = next(s for s in saved["text"].splitlines() if s.startswith(row["label"] + " · "))
            assert f"{actual['folds']}/5 folds" in line
            assert f"{actual['positive']}/500 resamples" in line
            assert ("· held up" in line) == (actual["held"] == "TRUE")
            assert float(line.split(", p ")[1].split(",")[0]) == pytest.approx(
                float(actual["holm"]), rel=0.001, abs=1e-8
            )
            if i:
                assert f"{actual['repeated']}/500 paired resamples" in saved["text"]
                assert (
                    f"{float(actual['previous']):.4g} → {float(actual['joint']):.4g}"
                    in saved["text"]
                )
            for key in ["crude", "adjusted", "lower", "upper", "omit"]:
                assert f"{float(actual[key]):.4g}" in line
    page.reload()
    replay.nth(1).click()
    page.get_by_role("button", name="Recalculate in browser").click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()


def predictor_cohorts(tmp_path, dataset):
    import hashlib
    import subprocess
    from pathlib import Path

    archive = Path(os.environ["SOLVIO_TEST_HEART_ARCHIVE"])
    assert (
        hashlib.sha256(archive.read_bytes()).hexdigest()
        == "b17cd273da9ce1caa4710fce80227ea454d4dbf9fcbc8e6a9121672751563adc"
    )
    subprocess.run(
        [
            "Rscript",
            "--vanilla",
            Path(__file__).with_name("institution_reference.R"),
            archive,
            tmp_path,
        ],
        check=True,
    )
    for source, name in [("train", "training"), ("calibration", "validation"), ("test", "test")]:
        with (tmp_path / dataset / (source + ".csv")).open() as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        with (tmp_path / (name + ".csv")).open("w") as f:
            fields = list(rows[0])
            writer = csv.DictWriter(f, ["id"] + (fields[::-1] if name == "validation" else fields))
            writer.writeheader()
            for i, row in enumerate(rows):
                if dataset == "lung":
                    row["sex"] = int(row["sex"]) - 1
                writer.writerow(dict(row, id=f"{name}-{i}"))


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not os.getenv("SOLVIO_TEST_HEART_ARCHIVE"), reason="requires UCI Heart Disease and R survival"
)
@pytest.mark.parametrize("dataset", ["heart", "lung"])
def test_factor_transfer(chat, tmp_path, dataset):
    """Train by outcome alone and verify both the frozen score and failure diagnostics."""
    import io
    import subprocess

    predictor_cohorts(tmp_path, dataset)
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    replay = page.get_by_role("button", name="Reproduce analysis")
    follow = dataset == "lung"
    for filename in ["training.csv", "validation.csv"]:
        page.get_by_role("button", name="Data library").click()
        page.get_by_label("Upload library file").set_input_files(tmp_path / filename)
        page.locator("article").filter(has_text=filename).get_by_role(
            "button", name="Use in chat"
        ).click(timeout=20000)
        box.fill("")
    if follow:
        box.fill("What predicts rating in @me/training.csv?")
        box.press("Enter")
        replay.first.wait_for(timeout=10000)
        box.fill("Validate these predictors on @me/validation.csv and explain what holds up.")
    else:
        box.fill(
            "What predicts disease in @me/training.csv? Validate these predictors on @me/validation.csv and explain why they might fail to generalize."
        )
    box.press("Enter")
    try:
        replay.nth(int(follow)).wait_for(timeout=10000)
    except Exception:
        print(page.locator("body").inner_text()[-1250:])
        raise
    assert len(posts) == 1 + follow
    saved = posts[-1]["attachment"]
    plan = saved["run"]["settings"]["plan"]
    assert plan["automatic"] and len(saved["run"]["files"]) == 2
    assert plan["external"] != saved["run"]["input"]
    if follow:
        assert posts[0]["attachment"]["run"]["files"][0] == saved["run"]["files"][0]
        assert "12.29" in saved["text"] and "checks · clinician" in saved["text"]
    else:
        assert "unconfirmed · pulse" in saved["text"] and "0.2225" in saved["text"]
        assert "changed direction" in saved["text"]
    card = page.get_by_role("region", name="Analysis snapshot").last
    card.screenshot(path=tmp_path / "validation.png")
    card.get_by_role("button", name=re.compile("^(pulse|clinician) training")).click()
    assert "/500" in card.locator(".chart-choice").inner_text()
    for action, suffix in [
        ("Reproduce in R", "R"),
        ("Predictor SVG", "svg"),
        ("Study report HTML", "html"),
    ]:
        with page.expect_download() as export:
            card.get_by_role("button", name=action).click(timeout=3000)
        export.value.save_as(tmp_path / f"validation.{suffix}")
    assert plan["external"] in (tmp_path / "validation.html").read_text()
    assert "Training folds" in (tmp_path / "validation.svg").read_text()
    reference = subprocess.check_output(
        ["Rscript", "--vanilla", "validation.R", "training.csv", "validation.csv"],
        cwd=tmp_path,
        text=True,
    )
    for ref, row, internal in zip(
        csv.DictReader(io.StringIO(reference)),
        saved["chart"]["rows"],
        saved["chart"]["training"],
        strict=True,
    ):
        assert ref["factor"] == row["label"]
        assert float(ref["gain"]) == pytest.approx(internal, abs=2e-5)
        assert float(ref["externalGain"]) == pytest.approx(row["value"], abs=2e-5)
        line = next(s for s in saved["text"].splitlines() if s.startswith(row["label"] + " · "))
        assert ("Passed both checks." in line) == (ref["confirmed"] == "TRUE")
        assert f"{ref['externalWins']}/500" in line and f"shift {float(ref['shift']):.4g}" in line
        assert f"outside {ref['outside']}" in line
        for key in ("external", "bias"):
            assert f"{float(ref[key]):.4g}" in saved["text"]
        if "Follow-up on " + row["label"] + " ·" in saved["text"]:
            assert (
                f"{float(ref['lowerGain']):.4g}% vs {float(ref['upperGain']):.4g}%" in saved["text"]
            )
    page.reload()
    replay.nth(int(follow)).click()
    page.get_by_role("button", name="Recalculate in browser").click(timeout=10000)
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for(
        timeout=12000
    )


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not os.getenv("SOLVIO_TEST_HEART_ARCHIVE"), reason="requires UCI Heart Disease and R survival"
)
@pytest.mark.parametrize("dataset", ["heart", "lung"])
def test_factor_correction(chat, tmp_path, dataset):
    """Use one prompt or continue the last external validation and independently reproduce selection."""
    import io
    import subprocess

    predictor_cohorts(tmp_path, dataset)
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    replay = page.get_by_role("button", name="Reproduce analysis")
    follow = dataset == "heart"
    for filename in ["training.csv", "validation.csv", "test.csv"]:
        page.get_by_role("button", name="Data library").click()
        page.get_by_label("Upload library file").set_input_files(tmp_path / filename)
        page.locator("article").filter(has_text=filename).get_by_role(
            "button", name="Use in chat"
        ).click(timeout=20000)
        box.fill("")
    if follow:
        box.fill("What predicts disease in @me/training.csv? Validate it on @me/validation.csv.")
        box.press("Enter")
        replay.first.wait_for(timeout=12000)
        box.fill(
            "Try corrective strategies and test the best one on @me/test.csv and revise the conclusion."
        )
    else:
        box.fill(
            "What predicts rating in @me/training.csv? Calibrate on @me/validation.csv and test on @me/test.csv."
        )
    box.press("Enter")
    try:
        replay.nth(int(follow)).wait_for(timeout=12000)
    except Exception:
        print(page.locator("body").inner_text()[-1450:])
        raise
    assert len(posts) == 1 + follow
    saved = posts[-1]["attachment"]
    plan = saved["run"]["settings"]["plan"]
    assert len(saved["run"]["files"]) == 3
    box.fill(
        "What predicts rating in @me/training.csv? Calibrate on @me/validation.csv and test on @me/test.csv."
    )
    box.press("Enter")
    page.get_by_text("That file already contributed", exact=False).first.wait_for(timeout=5000)
    assert len(posts) == 1 + follow
    box.fill("")
    if follow:
        assert posts[0]["attachment"]["run"]["files"] == saved["run"]["files"][:2]
        assert "Reject the change" in saved["text"]
        assert "widened that test gap" in saved["text"]
    else:
        assert "did not establish" in saved["text"]
    card = page.get_by_role("region", name="Analysis snapshot").last
    card.screenshot(path=tmp_path / "correction.png")
    card.get_by_role("button", name=re.compile("^Proposed change calibration")).click()
    assert ("slope" if follow else "Omit age") in card.locator(".chart-choice").inner_text()
    for action, suffix in [
        ("Reproduce in R", "R"),
        ("Predictor SVG", "svg"),
        ("Study report HTML", "html"),
    ]:
        with page.expect_download() as export:
            card.get_by_role("button", name=action).click(timeout=3000)
        export.value.save_as(tmp_path / f"correction.{suffix}")
    assert plan["transport"] in (tmp_path / "correction.html").read_text()
    assert "Calibration folds" in (tmp_path / "correction.svg").read_text()
    result = subprocess.check_output(
        ["Rscript", "--vanilla", "correction.R", "training.csv", "validation.csv", "test.csv"],
        cwd=tmp_path,
        text=True,
    )
    for ref, row, value in zip(
        csv.DictReader(io.StringIO(result)),
        saved["chart"]["rows"],
        saved["chart"]["training"],
        strict=True,
    ):
        assert ref["strategy"] in saved["text"]
        assert ref["model"] == row["label"]
        assert ref["verdict"] == ("worse" if follow else "uncertain")
        assert float(ref["calibration"]) == pytest.approx(value, abs=2e-6)
        assert float(ref["test"]) == pytest.approx(row["value"], abs=2e-6)
        for key in [
            "gain",
            "lower",
            "upper",
            "reference",
            "refLower",
            "refUpper",
            "calibrationBias",
            "originalBias",
            "proposedBias",
        ]:
            assert f"{float(ref[key]):.4g}" in saved["text"]
    page.reload()
    replay.nth(int(follow)).click()
    page.get_by_role("button", name="Recalculate in browser").click(timeout=10000)
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for(
        timeout=10000
    )


def mapped_cohort(tmp_path, original, output):
    with (tmp_path / original).open() as f:
        source = list(csv.DictReader(f))
    with (tmp_path / output).open("w") as f:
        site = ["site"] if original == "test.csv" else []
        writer = csv.DictWriter(f, ["id", "age", "disease", "rate", "sex", *site])
        writer.writeheader()
        for row in source:
            writer.writerow(
                dict(
                    id=row["id"],
                    age=row["age"],
                    disease=row["disease"],
                    rate="NA" if row["pulse"] == "NA" else format(float(row["pulse"]) / 60, ".10g"),
                    sex=1 - int(row["sex"]),
                    **{name: row[name] for name in site},
                )
            )
    return source


def mapping_files(chat, tmp_path, compatible=False):
    predictor_cohorts(tmp_path, "heart")
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    header = "variable,concept_id,units,type,visit,method,coding,missing\n"
    (tmp_path / "first.csv").write_text(
        header
        + "pulse,peak,beats/min,numeric,exercise,monitor,,NA\n"
        + "age,age,years,numeric,baseline,record,,NA\n"
        + "disease,status,,binary,baseline,record,0=no|1=yes,NA\n"
        + "sex,sex,,binary,baseline,record,0=F|1=M,NA\n"
    )
    (tmp_path / "second.tsv").write_text(
        (
            header
            + "rate,peak,beats/s,numeric,exercise,monitor,,NA\n"
            + "age,age,years,numeric,baseline,record,,NA\n"
            + "disease,status,,binary,follow-up,record,0=no|1=yes,NA\n"
            + "sex,sex,,binary,baseline,record,1=F|0=M,NA\n"
        ).replace(",", "\t")
    )
    source = mapped_cohort(tmp_path, "validation.csv", "external.csv")
    if compatible:
        path = tmp_path / "second.tsv"
        path.write_text(path.read_text().replace("follow-up", "baseline"))
    for filename in ["first.csv", "second.tsv", "training.csv", "external.csv"]:
        page.get_by_role("button", name="Data library").click()
        page.get_by_label("Upload library file").set_input_files(tmp_path / filename)
        page.locator("article").filter(has_text=filename).get_by_role(
            "button", name="Use in chat"
        ).click(timeout=20000)
        box.fill("")
    return source


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not os.getenv("SOLVIO_TEST_HEART_ARCHIVE"), reason="requires UCI Heart Disease and R"
)
def test_dictionary_review(chat, tmp_path):
    """Controlled metadata differences on public observations, not claims about site protocols."""
    source = mapping_files(chat, tmp_path)
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    card = page.get_by_role("region", name="Cohort harmonization")
    for i, question in enumerate(
        [
            "Can we harmonize these cohorts? Compare the data dictionaries @me/first.csv and @me/second.tsv",
            "Check these mappings against @me/training.csv and @me/external.csv",
        ]
    ):
        box.fill(question)
        box.press("Enter")
        try:
            card.nth(i).get_by_role("button", name="Reproduce review").wait_for(timeout=10000)
        except Exception:
            print(page.locator("body").inner_text()[-1400:], len(posts))
            raise
        assert len(posts) == i + 1
        saved = posts[i]["attachment"]["dictionaryReview"]
        assert len(saved["sources"]) == 2 + i * 2
        assert [r["decision"] for r in saved["rows"]] == [
            "Convert",
            "Aligned",
            "Keep separate",
            "Recode",
        ]
        assert "by 60 " in saved["rows"][0]["action"]
        assert "1 → 0 (F)" in saved["rows"][3]["action"]
        assert "validation-1" not in json.dumps(posts[i])
    missing = sum(row["pulse"] == "NA" for row in source)
    assert saved["rows"][0]["checks"] == f"A 0/303 missing · B {missing}/294 missing"
    # Replace a dictionary with a conflicting version before reloading the conversation.
    first = tmp_path / "first.csv"
    first.write_bytes(first.read_bytes().replace(b"beats/min", b"beats/s"))
    page.get_by_role("button", name="Data library").click()
    page.get_by_text("@me/first.csv · Versions and details", exact=True).click()
    page.get_by_label("New version of first.csv").set_input_files(first)
    page.get_by_role("button", name="Download v2").wait_for()
    page.reload()
    card.nth(1).get_by_role("button", name="Reproduce review").click()
    card.last.get_by_text("All proposals and checks match the saved review.").wait_for()
    card.last.screenshot(path=tmp_path / "harmonization.png")
    card.last.get_by_role("button", name="Keep separate", exact=False).click()
    assert card.last.locator("article").count() == 1
    with page.expect_download() as download:
        card.last.get_by_role("button", name="Download all mappings").click()
    download.value.save_as(tmp_path / "mappings.csv")
    with (tmp_path / "mappings.csv").open() as f:
        assert len(list(csv.DictReader(f))) == 4
    box.fill("What predicts disease in @me/training.csv? Validate on @me/external.csv")
    box.press("Enter")
    page.get_by_text("Scoring paused for disease", exact=False).first.wait_for()
    assert len(posts) == 2


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not os.getenv("SOLVIO_TEST_HEART_ARCHIVE"), reason="requires UCI Heart Disease and R"
)
def test_mapping_application(chat, tmp_path):
    """Apply controlled unit and code changes, then check the downloaded datasets with R."""
    import hashlib
    import io
    import subprocess
    import zipfile

    mapping_files(chat, tmp_path, compatible=True)
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Compare the data dictionaries @me/first.csv and @me/second.tsv against @me/training.csv and @me/external.csv"
    )
    box.press("Enter")
    page.get_by_role("button", name="Reproduce review").wait_for()
    box.fill(
        "Apply the reviewed mappings and rerun validation for disease. Did the conclusions change?"
    )
    box.press("Enter")
    card = page.get_by_role("region", name="Harmonized validation")
    try:
        card.wait_for(timeout=10000)
    except Exception:
        print(page.locator("body").inner_text()[-3200:], len(posts))
        raise
    assert len(posts) == 2
    run = posts[-1]["attachment"]["mappingRun"]
    assert run["complete"] == [303, 293] and run["totals"] == [303, 294]
    assert "validation-1" not in json.dumps(posts)
    page.reload()
    card.get_by_role("button", name="Reproduce validation").click()
    card.get_by_text("Both analysis copies", exact=False).wait_for()
    card.screenshot(path=tmp_path / "validation.png")
    with page.expect_download() as event:
        card.get_by_role("button", name="Download datasets and R code").click()
    event.value.save_as(tmp_path / "analysis.zip")
    out = tmp_path / "analysis"
    with zipfile.ZipFile(tmp_path / "analysis.zip") as z:
        z.extractall(out)
    for i, filename in enumerate(["training.csv", "validation.csv"]):
        assert hashlib.sha256((out / filename).read_bytes()).hexdigest() == run["copies"][i]
        with (tmp_path / filename).open() as original, (out / filename).open() as copy:
            for row, mapped in zip(csv.DictReader(original), csv.DictReader(copy), strict=True):
                for key in ("id", "age", "sex", "disease"):
                    assert row[key] == mapped[key]
                if row["pulse"] == "NA":
                    assert mapped["pulse"] == ""
                else:
                    assert float(mapped["pulse"]) == pytest.approx(float(row["pulse"]))
    check = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "training.csv", "validation.csv", "diagnostic.csv"],
        cwd=out,
        text=True,
    )
    ref = list(csv.DictReader(io.StringIO(check)))
    for key, value in zip(
        ["external", "uncorrected", "change", "low", "high"],
        [run["after"]["score"], run["before"]["score"], *run["paired"]],
        strict=True,
    ):
        assert float(ref[0][key]) == pytest.approx(value, abs=1e-6)
    assert [r["factor"] for r in ref if r["confirmed"] == "TRUE"] == run["after"]["retained"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not os.getenv("SOLVIO_TEST_HEART_ARCHIVE"), reason="requires UCI Heart Disease and R"
)
def test_locked_mapping(chat, tmp_path):
    """Register a threshold using metadata, reload, score a held-out pool and verify with R."""
    import io
    import subprocess
    import zipfile

    mapping_files(chat, tmp_path, compatible=True)
    mapped_cohort(tmp_path, "test.csv", "untouched.csv")
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Upload library file").set_input_files(tmp_path / "untouched.csv")
    page.locator("article").filter(has_text="untouched.csv").get_by_role(
        "button", name="Use in chat"
    ).click()
    downloads = []
    page.on("request", lambda r: downloads.append(r.url) if "/files/versions/" in r.url else None)

    def ask(q, target):
        box.fill(q)
        page.locator("button.send[type=submit]:enabled").wait_for()
        box.press("Enter")
        try:
            target.or_(page.locator(".toast")).first.wait_for(timeout=12000)
            assert target.is_visible(), page.locator(".toast").inner_text()
        except Exception:
            print(page.locator("body").inner_text()[-1400:], len(posts), downloads)
            raise

    ask(
        "Compare the data dictionaries @me/first.csv and @me/second.tsv against @me/training.csv and @me/external.csv",
        page.get_by_role("button", name="Reproduce review"),
    )
    ask(
        "Apply the mappings and rerun validation for disease",
        page.get_by_role("button", name="Reproduce validation"),
    )
    downloads.clear()
    lock = page.get_by_role("region", name="Locked test plan")
    ask(
        "Lock these mappings for @me/untouched.csv with a minimum Brier score improvement of 0.02",
        lock,
    )
    assert not downloads and len(posts) == 3
    plan = posts[-1]["attachment"]["mappingTest"]
    assert plan["minimum"] == 0.02 and "evaluation" not in plan
    page.reload()
    lock.wait_for()
    assert not downloads
    card = page.get_by_role("region", name="Locked test result")
    ask("Run the locked test.", card)
    assert len(posts) == 4 and downloads[-1].endswith(plan["sources"][-1]["id"])
    test = posts[-1]["attachment"]["mappingTest"]
    e = test["evaluation"]
    assert {k: v for k, v in test.items() if k != "evaluation"} == plan
    assert "test-0" not in json.dumps(posts)
    assert e["total"] == 323 and e["complete"] == 269
    assert e["change"][1] < 0 < e["change"][2] < plan["minimum"]
    assert "direction reversed" in card.inner_text()
    page.reload()
    card.get_by_role("button", name="Reproduce test").click()
    card.get_by_text("The locked analysis", exact=False).wait_for()
    checks = card.get_by_role("region", name="Exploratory replication checks")
    assert "switzerland" not in json.dumps(posts).lower()
    assert "Omitting Site 1" in checks.inner_text()
    assert e["exploration"]["test"]["after"] == e["after"]
    assert len(e["exploration"]["sites"]) == 2
    checks.get_by_role("button", name="Coverage").click()
    assert "73.5%" in checks.inner_text()
    checks.get_by_role("button", name="Show site names locally").click()
    checks.get_by_text("switzerland", exact=True).first.wait_for()
    checks.get_by_role("button", name="Hide site names").click()
    checks.get_by_role("button", name="Score reduction").click()
    page.set_viewport_size({"width": 1440, "height": 1900})
    card.screenshot(path=tmp_path / "test.png")
    with page.expect_download() as event:
        card.get_by_role("button", name="Download test datasets and R code").click()
    event.value.save_as(tmp_path / "test.zip")
    out = tmp_path / "export"
    with zipfile.ZipFile(tmp_path / "test.zip") as z:
        z.extractall(out)
    assert "second cohort" not in (out / "report.txt").read_text()
    assert "Cohort C SHA-256" in (out / "review.csv").read_text()
    output = subprocess.check_output(
        ["Rscript", "--vanilla", "study.R", "training.csv", "validation.csv", "diagnostic.csv"],
        cwd=out,
        text=True,
    )
    row = next(csv.DictReader(io.StringIO(output)))
    for key, value in zip(
        ["external", "uncorrected", "change", "low", "high", "minimum"],
        [e["after"], e["before"], *e["change"], plan["minimum"]],
        strict=True,
    ):
        assert float(row[key]) == pytest.approx(value, abs=1e-6)
    assert (row["met"] == "TRUE") == (min(e["change"][:2]) >= plan["minimum"])
    assert (row["beatsMean"] == "TRUE") == (e["after"] < e["baseline"] and e["wins"] >= 488)
    subprocess.run(
        [
            "Rscript",
            "--vanilla",
            "investigate.R",
            "training.csv",
            "validation.csv",
            "diagnostic.csv",
        ],
        cwd=out,
        check=True,
    )
    report = e["exploration"]

    def check_rows(filename, records):
        with (out / filename).open() as handle:
            for ref, actual in zip(csv.DictReader(handle), records, strict=True):
                for name, value in actual.items():
                    assert float(ref[name]) == pytest.approx(value, abs=1e-6), name

    check_rows("cohort-checks.csv", [report["earlier"], report["test"], *report["sites"]])
    check_rows("field-checks.csv", report["fields"])
    check_rows("excluded-check.csv", [report["excluded"]])


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    not os.getenv("SOLVIO_TEST_HEART_ARCHIVE"), reason="requires UCI Heart Disease and R"
)
def test_explanation_registration(chat, tmp_path, monkeypatch):
    """Disjoint participant split for software validation, not an independent study."""
    import subprocess
    import zipfile

    mapping_files(chat, tmp_path, compatible=True)
    mapped_cohort(tmp_path, "test.csv", "combined.csv")
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    lines = (tmp_path / "combined.csv").read_text().splitlines()
    for name, fresh in [("third.csv", False), ("fresh.csv", True)]:
        rows = [row for i, row in enumerate(lines[1:]) if (i % 3 == 0) == fresh]
        path = tmp_path / name
        path.write_text("\n".join([lines[0], *rows]) + "\n")
        page.get_by_role("button", name="Data library").click()
        page.get_by_label("Upload library file").set_input_files(path)
        page.locator("article").filter(has_text=name).get_by_role(
            "button", name="Use in chat"
        ).click(timeout=20000)
        box.fill("")
    downloads = []
    page.on("request", lambda r: downloads.append(r.url) if "/files/versions/" in r.url else None)

    def ask(q, target):
        box.fill(q)
        page.locator("button.send[type=submit]:enabled").wait_for()
        box.press("Enter")
        try:
            target.or_(page.locator(".toast")).first.wait_for(timeout=12000)
            assert target.is_visible(), page.locator(".toast").inner_text()
        except Exception:
            print(page.locator("body").inner_text()[-1250:], len(posts), downloads)
            raise

    ask(
        "Compare the data dictionaries @me/first.csv and @me/second.tsv against @me/training.csv and @me/external.csv",
        page.get_by_role("button", name="Reproduce review"),
    )
    ask(
        "Apply the mappings and rerun validation for disease",
        page.get_by_role("button", name="Reproduce validation"),
    )
    ask(
        "Lock these mappings for @me/third.csv with a minimum Brier score improvement of 0.02",
        page.get_by_role("region", name="Locked test plan"),
    )
    ask("Run the locked test.", page.get_by_role("region", name="Locked test result"))
    original = posts[-1]["attachment"]["mappingTest"]
    downloads.clear()
    plan = page.get_by_role("region", name="Registered explanations")
    ask("Register these explanations for @me/fresh.csv", plan)
    saved = posts[-1]["attachment"]["mappingTest"]
    assert {k: v for k, v in saved.items() if k != "followup"} == original
    follow = saved["followup"]
    assert "result" not in follow and len(follow["tests"]) == 4
    page.reload()
    plan.wait_for()
    assert not downloads
    card = page.get_by_role("region", name="Explanation results")
    ask("Test these explanations.", card)
    assert len(posts) == 6 and downloads[-1].endswith(follow["fresh"]["id"])
    outcome = posts[-1]["attachment"]["mappingTest"]
    assert {k: v for k, v in outcome.items() if k != "followup"} == original
    assert outcome["followup"]["tests"] == follow["tests"]
    result = outcome["followup"]["result"]
    assert result["total"] == 108 and result["complete"] == 87
    assert result["checks"][-1] == {"reason": "groups"}
    assert "3 of 4 predictions supported" in card.inner_text()
    assert "switzerland" not in json.dumps(posts).lower() and "test-0" not in json.dumps(posts)
    page.reload()
    card.get_by_role("button", name="Reproduce checks").click()
    card.get_by_text("The registered checks reproduced.").wait_for()
    page.set_viewport_size({"width": 1440, "height": 1900})
    card.screenshot(path=tmp_path / "explanations.png")
    with page.expect_download() as event:
        card.get_by_role("button", name="Download checks and R code").click()
    event.value.save_as(tmp_path / "explanations.zip")
    out = tmp_path / "checks"
    with zipfile.ZipFile(tmp_path / "explanations.zip") as archive:
        archive.extractall(out)
    subprocess.run(
        ["Rscript", "--vanilla", "check.R", "training.csv", "validation.csv", "diagnostic.csv"],
        cwd=out,
        check=True,
    )
    with (out / "checks.csv").open() as handle:
        for ref, actual, test in zip(
            csv.DictReader(handle), result["checks"], follow["tests"], strict=True
        ):
            assert ref["kind"] == test["kind"]
            if "reason" in actual:
                assert ref["decision"] == actual["reason"]
            else:
                for key, value in zip(("estimate", "low", "high"), actual["interval"], strict=True):
                    assert float(ref[key]) == pytest.approx(value, abs=1e-6)
                assert ref["decision"] in card.inner_text()

    # Exercise the chat, worker, evidence links and report without external requests.
    from solvio.management.commands.replay_investigation import verified_replay

    calls, screens = mock_prediction_literature(monkeypatch)
    downloads.clear()
    heading = page.get_by_text("Why did performance differ across cohorts?", exact=True)
    ask(
        "Investigate these findings and compare competing explanations with published evidence.",
        heading,
    )
    assert len(screens) == 3 and all(
        "prediction model" in q and "competing" not in q and "disease" not in q for q in screens
    )
    assert len(calls) == 3 and calls[0] == ["prediction model", "external validation"]
    assert len({x[1] for x in calls}) == 3 and all(x[0] == "prediction model" for x in calls)
    assert not downloads
    page.reload()
    heading.wait_for()
    page.get_by_text("Calibration was poorer", exact=False).first.wait_for()
    page.get_by_role("button", name="Integrated research report", exact=True).click()
    page.get_by_text("Snapshot SHA-256", exact=False).first.wait_for()
    with page.expect_download() as download:
        page.get_by_role("button", name="Replay JSON", exact=True).click()
    path = tmp_path / "investigation.json"
    download.value.save_as(path)
    replay = verified_replay(path)
    report = replay["markdown"]
    assert "Supported in D" in report and "Unavailable" in report
    assert "Calibration was poorer" in report and "[E1](#e1)" in report
    assert "fresh.csv" not in path.read_text() and "switzerland" not in path.read_text().lower()
    assert replay["counts"]["records"] == 3


def save_orthodont(chat):
    """Public Orthodont measurements and a simulated contrary result, via the composer."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Requires R")
    data = subprocess.run(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """if(!requireNamespace("nlme",quietly=TRUE))quit(status=77)
            d<-nlme::Orthodont
            write.csv(data.frame(id=d$Subject,year=d$age,distance=d$distance,sex=d$Sex),row.names=FALSE)""",
        ],
        capture_output=True,
    )
    if data.returncode == 77:
        pytest.skip("Requires nlme")
    data.check_returncode()
    page, posts = chat
    with page.expect_file_chooser() as picker:
        page.get_by_role("button", name="Attach a public", exact=False).click()
    picker.value.set_files(dict(name="visits.csv", mimeType="text/csv", buffer=data.stdout))
    goal = page.get_by_role("textbox", name="Ask about this table")
    goal.fill("Fit a longitudinal random intercept model for distance by year in this dataset.")
    goal.press("Enter")
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    assert posts[0]["attachment"]["figure"]["kind"] == "mixed"


@pytest.mark.django_db(transaction=True)
def test_longitudinal_disagreement_chat(chat, monkeypatch):
    page, posts = chat
    save_orthodont(chat)
    simulated_disagreement(
        chat,
        monkeypatch,
        ["year", "distance"],
        "Among female participants, change in distance per year (beta -0.3, 95% CI -0.5 to -0.1).",
        1,
    )
    supplement = download(page, "Download sensitivity checks")
    assert "Refit · 0.47955" in supplement and "n = 11" in supplement
    assert "Saved result · 0.66019" in supplement and "n = 27" in supplement
    assert "visits.csv" not in supplement and "M01" not in supplement
    assert len(posts) == 2 and "attachment" not in posts[1]


def simulated_disagreement(chat, monkeypatch, concepts, passage, checks):
    from solvio import topic_screen

    page, posts = chat
    queries = []

    async def retrieve(kind, terms, **kwargs):
        queries.append(terms)
        paper = dict(
            kind=kind,
            key="PMID 1",
            title="Prospective cohort of " + " and ".join(concepts),
            excerpt=passage,
        )
        rows, ranking = topic_screen.rank([paper], terms, kwargs["prior"], synonyms=True)
        return [
            dict(
                kind=kind,
                count=1,
                query=" AND ".join(terms),
                topicScreen=ranking,
                _pool=rows,
                _batches=[],
            )
        ], rows

    async def screen(prompt, payload, *args, **kwargs):
        return {key: ["direct", "difference", None, 1, None] for key in payload["papers"]}

    def guard(route):
        payload = route.request.post_data_json
        posts.append(payload)
        if (payload.get("findingRef") or {}).get("quantitative"):
            return route.continue_()
        return route.abort()

    page.route("**/api/chat", guard)
    monkeypatch.setattr("solvio.evidence.retrieve", retrieve)
    monkeypatch.setattr("solvio.orchestrator.ask", screen)
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Compare our result with published studies on "
        + " and ".join(concepts)
        + ". Investigate disagreements."
    )
    box.press("Enter")
    panel = page.get_by_role("region", name="Sensitivity checks against published findings")
    try:
        panel.get_by_text(
            f"{checks} of {checks} sensitivity checks completed.", exact=False
        ).wait_for(timeout=15000)
    except Exception:
        print(page.locator("body").inner_text()[-1600:], queries, len(posts))
        raise
    assert queries[0] == concepts


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(not os.getenv("SOLVIO_TEST_HEART_ARCHIVE"), reason="Requires UCI data")
def test_two_cohort_disagreement_chat(chat, tmp_path, monkeypatch):
    """Public UCI cohorts and a simulated contrary estimate. No clinical interpretation."""
    import hashlib
    import subprocess
    from pathlib import Path

    archive = Path(os.environ["SOLVIO_TEST_HEART_ARCHIVE"])
    assert (
        hashlib.sha256(archive.read_bytes()).hexdigest()
        == "b17cd273da9ce1caa4710fce80227ea454d4dbf9fcbc8e6a9121672751563adc"
    )
    subprocess.run(
        [
            "Rscript",
            "--vanilla",
            Path(__file__).with_name("institution_reference.R"),
            archive,
            tmp_path,
        ],
        check=True,
    )
    root = tmp_path / "heart"
    page, posts = chat
    with page.expect_file_chooser() as picker:
        page.get_by_role("button", name="Attach a public", exact=False).click()
    picker.value.set_files(root / "train.csv")
    goal = page.get_by_role("textbox", name="Ask about this table")
    goal.fill(
        "Regress disease on pulse adjusting for age and sex, then validate on a second cohort."
    )
    goal.press("Enter")
    page.get_by_label("Validation table").set_input_files(root / "calibration.csv")
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    simulated_disagreement(
        chat,
        monkeypatch,
        ["pulse", "disease"],
        "After adjusting for age, pulse was associated with disease (OR 1.1, 95% CI 1.05 to 1.15).",
        2,
    )
    supplement = download(page, "Download sensitivity checks")
    # Independent R glm(disease ~ pulse + age, family=binomial()) on each complete sample.
    assert "Refit · 0.96011" in supplement and "n = 303" in supplement
    assert "Refit · 0.96907" in supplement and "n = 293" in supplement
    assert "No reversal was verified in both cohorts" in supplement
    assert "calibration.csv" not in supplement
    assert len(posts) == 2 and "attachment" not in posts[1]
    page.reload()
    page.get_by_label("Original validation cohort").set_input_files(root / "calibration.csv")
    page.get_by_label("Original table for sensitivity checks").set_input_files(root / "train.csv")
    assert download(page, "Download sensitivity checks") == supplement


@pytest.mark.django_db(transaction=True)
def test_cox_disagreement_chat(chat, monkeypatch):
    """Public NCCTG records, explicit event coding and a simulated conflicting paper."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Requires R")
    data = subprocess.run(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """if(!requireNamespace("survival",quietly=TRUE))quit(status=77)
            d<-subset(survival::lung,!is.na(ph.karno))
            write.csv(data.frame(id=seq_len(nrow(d)),time=d$time,status=d$status-1,
              performance=d$ph.karno,age=d$age,ecog=d$ph.ecog),row.names=FALSE)""",
        ],
        capture_output=True,
    )
    if data.returncode == 77:
        pytest.skip("Requires survival")
    data.check_returncode()
    page, posts = chat
    page.get_by_role("textbox", name="Ask Solvio").fill(
        "Fit a Cox model for performance adjusting for age in my CSV."
    )
    page.get_by_label("Choose a skill table").set_input_files(
        dict(name="lung.csv", mimeType="text/csv", buffer=data.stdout)
    )
    page.get_by_label("Time origin", exact=True).fill("Entry")
    page.get_by_label("Event of interest", exact=True).fill("Death")
    for label, value in [("Time unit", "days"), ("Event code", "1"), ("Right-censored code", "0")]:
        page.get_by_role("combobox", name=label, exact=True).select_option(value)
    page.get_by_role("checkbox", name="I checked the time origin").check()
    for name in ("Estimate survival", "Survival curves", "Save chart and settings"):
        page.get_by_role("button", name=name, exact=True).click()
    page.get_by_role("button", name="Reproduce analysis").wait_for()
    simulated_disagreement(
        chat,
        monkeypatch,
        ["performance", "death"],
        "After adjusting for ecog, performance was associated with death (HR 1.1, 95% CI 1.05 to 1.15).",
        1,
    )
    report = download(page, "Download sensitivity checks")
    assert "Refit · 1.0074 (95% CI 0.98845 to 1.0268)" in report
    # R cox.zph flags time dependence for the baseline performance term on both time scales.
    assert "PH score checks" in report and "Time dependence flagged" in report
    assert "The original proportional hazards checks require review" in report
    assert "lung.csv" not in report and len(posts) == 2


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "chat",
    [
        "mock",
        pytest.param(
            "live",
            marks=pytest.mark.skipif(
                os.getenv("SOLVIO_TEST_LIVE_COMPUTATION") != "1", reason="Opt in to cloud planning"
            ),
        ),
    ],
    indirect=True,
)
@pytest.mark.parametrize("family", ["linear", "logistic", "groups", "curve"])
def test_computation_planner(chat, family, request, monkeypatch, settings):
    """Researcher prompts, public R tables, closed plans and checked numerical results."""
    import subprocess

    from solvio.catalog import routes

    page, posts = chat
    live = request.node.callspec.params["chat"] == "live"
    if live:
        route = routes()["default"]
        assert route.cloud and route.provider == "anthropic" and route.model == "claude-haiku-5-5"
        assert route.base_url == "https://api.anthropic.com/v1"
        if not settings.API_KEY:
            settings.API_KEY = os.environ["ANTHROPIC_API_KEY"]

    datasets = {
        "linear": (
            "data.frame(ozone=airquality$Ozone,Temp=airquality$Temp,sunlight=airquality$Solar.R)",
            "In @me/air.csv, choose an appropriate analysis to see whether ozone tracks temperature, adjusting for sunlight.",
            "lm(ozone~Temp+sunlight,d)",
        ),
        "logistic": (
            "data.frame(manual=mtcars$am,weight=mtcars$wt,power=mtcars$hp)",
            "Choose the best analysis to assess whether heavier cars are less likely to be manual, adjusting for power.",
            "glm(manual~weight+power,d,family=binomial())",
        ),
        "curve": (
            "data.frame(volume=trees$Volume,girth=trees$Girth)",
            "In my CSV, choose an appropriate analysis to see whether volume varies with girth.",
            None,
        ),
        "groups": (
            "data.frame(sepal_length=iris$Sepal.Length,species=iris$Species)",
            "Do flower species differ in sepal length? Choose a suitable test and check sensitivity.",
            None,
        ),
    }
    data, question, formula = datasets[family]

    def r(code):
        return subprocess.check_output(["Rscript", "--vanilla", "-e", f"d <- {data}; {code}"])

    if not live:

        async def propose(prompt, payload, planner, route, effort):
            if planner.id == "plan_computation":
                return json.dumps(
                    dict(
                        method=family,
                        outcome="c1",
                        exposure="c2",
                        adjust=["c3"] if formula else [],
                    )
                )
            assert planner.id == "plan_refinement"
            return json.dumps({"action": "compare" if family == "linear" else "retain"})

        monkeypatch.setattr("solvio.analysis_plans.request_plan", propose)
    source = dict(name="air.csv", mimeType="text/csv", buffer=r("write.csv(d,row.names=FALSE)"))
    calls = []
    page.on(
        "request",
        lambda req: (
            calls.append(req.post_data_json) if req.url.endswith("/api/analysis/plan") else None
        ),
    )
    if family == "linear":
        page.get_by_role("button", name="Data library").click()
        page.get_by_label("Upload library file").set_input_files(source)
        page.get_by_role("button", name="Use in chat").wait_for()
        page.get_by_role("button", name="Close library").click()
        box = page.get_by_role("textbox", name="Ask Solvio")
    elif family == "curve":
        box = page.get_by_role("textbox", name="Ask Solvio")
    else:
        with page.expect_file_chooser() as picker:
            page.get_by_role("button", name="Attach a public", exact=False).click()
        picker.value.set_files(source)
        box = page.get_by_role("textbox", name="Ask about this table")
    box.fill(question)
    box.press("Enter")
    if family == "curve":
        page.get_by_label("Planned analysis table").set_input_files(source)
    run = page.get_by_role("button", name="Plan and analyze in chat")
    run.wait_for()
    assert not calls and not posts
    with page.expect_response(
        lambda r: r.url.endswith("/api/analysis/plan"), timeout=60000
    ) as first:
        run.click()
    assert first.value.ok, first.value.json()
    saved = page.get_by_text("Saved in chat · Model-assisted plan · Local calculation", exact=True)
    saved.wait_for(timeout=80000 if live else 9000)
    assert len(posts) == 1
    result = posts[0]["attachment"]
    trace = result["run"]["planning"]
    assert trace["method"] == family
    assert "air.csv" not in json.dumps(calls)
    assert len(calls) == (2 if formula else 1)
    if formula:
        assert "columns" not in calls[1]
        estimate = float(r(f"options(digits=16);cat(coef({formula})[2])"))
        if family == "logistic":
            import math

            estimate = math.exp(estimate)
        else:
            assert "incomplete" in calls[1]["diagnostics"]
            assert result["run"]["files"][0]["number"] == 1
        assert result["figure"]["intervals"][0]["estimate"] == pytest.approx(estimate, rel=1e-5)
        assert trace["action"] in ("retain", "compare", "curvature")
    else:
        figure = result["figure"]
        assert figure["method"] == family and figure["n"] == (150 if family == "groups" else 31)
        if family == "curve":
            expected = float(r("options(digits=16);cat(coef(lm(volume~girth,d))[2])"))
            assert figure["metrics"][0][3] == pytest.approx(expected)
        else:
            means = [
                float(v)
                for v in r("options(digits=16);cat(tapply(d$sepal_length,d$species,mean))").split()
            ]
            assert sorted(row[1] for row in figure["series"]) == pytest.approx(sorted(means))
    page.reload()
    saved.wait_for()
    html = download(page, "Study report HTML")
    assert "Methods" in html and "Model-assisted plan" in html
    assert len(calls) == (2 if formula else 1)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
@pytest.mark.skipif(not os.getenv("SOLVIO_TEST_R_CHECK"), reason="Requires optional R image")
@pytest.mark.parametrize(
    "verify",
    [
        "browser",
        "discordant",
        "matched",
        "successive",
        "curve",
        "reversal",
        "adjusted",
        "binary",
        "models",
        "logit",
        "confounded",
        pytest.param(
            "sites",
            marks=pytest.mark.skipif(
                not os.getenv("SOLVIO_TEST_HEART_ARCHIVE"),
                reason="Requires public UCI Heart Disease archive",
            ),
        ),
    ],
)
def test_cohort_planning(
    isolated_bootstrap, chat, tmp_path, verify, monkeypatch, settings, request
):
    """Use public odd/even subsets with one deliberately perturbed group comparison."""
    import subprocess
    import zipfile
    from concurrent.futures import ThreadPoolExecutor

    from django.core.management import call_command
    from django.db import connections

    from solvio.catalog import routes
    from solvio.models import LabComputation

    page, posts = chat
    sites = verify == "sites"
    confounded = verify == "confounded"
    sequence = sites or verify in ("models", "logit", "confounded")
    binary = verify in ("binary", "logit")
    trend = verify in ("curve", "reversal")
    adjusted = sites or confounded or binary or verify in ("adjusted", "models")
    if os.getenv("SOLVIO_TEST_LIVE_COMPUTATION") == "1":
        route = routes()["default"]
        assert route.cloud and route.provider == "anthropic" and route.model == "claude-haiku-5-5"
        assert route.base_url == "https://api.anthropic.com/v1"
        if not settings.API_KEY:
            settings.API_KEY = os.environ["ANTHROPIC_API_KEY"]
    else:

        async def propose(prompt, payload, planner, route, effort):
            if "options" in payload:
                assert verify in ("matched", "successive") and payload["options"][0]["matched"]
                assert "cohort" in payload["options"][0]["signals"]
                return '{"choice":1}'
            assert payload["cohorts"] == 2
            return json.dumps(
                dict(
                    method="logistic"
                    if binary
                    else "linear"
                    if adjusted
                    else "curve"
                    if trend
                    else "groups",
                    outcome="c1",
                    exposure="c2",
                    adjust=["c3", "c4"] if confounded else ["c3"] if adjusted else [],
                )
            )

        monkeypatch.setattr("solvio.analysis_plans.request_plan", propose)

    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    files = ["first.csv", "second.csv"]
    if sites or confounded:
        files.append("third.csv")
    if sites:
        import hashlib
        from pathlib import Path

        archive = Path(os.environ["SOLVIO_TEST_HEART_ARCHIVE"])
        assert (
            hashlib.sha256(archive.read_bytes()).hexdigest()
            == "b17cd273da9ce1caa4710fce80227ea454d4dbf9fcbc8e6a9121672751563adc"
        )
    public_files = []
    for i, name in enumerate(files):
        code = (
            f"d <- trees[seq({i + 1},31,2),c(3,1)];"
            if trend
            else f"d <- iris[seq({i + 1},150,2),c(1,5)];"
        )
        if verify == "reversal":
            # Known nonmonotone response on the public predictor grid.
            code += "d$Volume <- (d$Girth - median(d$Girth))^2 + seq_len(nrow(d)) / 500;"
        if adjusted:
            code = (
                "d=data.frame(ozone=airquality$Ozone,temperature=airquality$Temp,sunlight=airquality$Solar.R);"
                + f"d=d[seq({i + 1},153,2),1:3];"
            )
        if binary:
            # Public train/test split. Mask a fixed subset of the age measurements.
            code = (
                "d=MASS::Pima."
                + ("te" if i else "tr")
                + ";d=data.frame(diabetes=d$type,bmi=d$bmi,age=d$age);"
                "d$age[seq(1,nrow(d),by=11)]=NA;"
            )
        if confounded:
            code = (
                f"set.seed({27 + i}); n=180; age=rnorm(n); dose=age+rnorm(n); sex=rbinom(n,1,0.45);"
                "score=.7*dose-2.8*age+.8*dose^2+sex+rnorm(n,sd=.5);"
                "d=round(data.frame(score,dose,age,sex),6);"
            )
        if sites:
            # Fix site roles before fitting. Write only the three requested variables.
            site = ("cleveland", "hungarian", "switzerland")[i]
            code = (
                f'con=unz({json.dumps(str(archive))},"processed.{site}.data");open(con,"r");'
                'x=read.csv(con,header=FALSE,na.strings="?");close(con);'
                "d=data.frame(maximum_heart_rate=x$V8,age=x$V1,sex=x$V2);"
            )
        if i:
            if verify in ("discordant", "matched", "successive"):
                code += "d[1,1] <- 85.1;"
            code += (
                "d <- d[,4:1];" if confounded else "d <- d[,3:1];" if adjusted else "d <- d[,2:1];"
            )
        data = subprocess.check_output(
            ["Rscript", "--vanilla", "-e", code + "write.csv(d,row.names=FALSE)"]
        )
        public_files.append(data)
        page.get_by_label("Upload library file").set_input_files(
            dict(name=name, mimeType="text/csv", buffer=data)
        )
        page.get_by_text(name, exact=True).first.wait_for()
    if os.getenv("SOLVIO_TEST_AGENTS") or os.getenv("SOLVIO_TEST_COMPUFAB_CONFIG"):
        configure_test_pool(settings, tmp_path, request, public_files)
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Does maximum heart rate vary with age across @project2/first.csv and @project2/second.csv after adjusting for sex? Test competing explanations and revise the report."
        if sites
        else "Does score track dose across @project2/first.csv and @project2/second.csv after adjusting for age and sex? Test competing explanations and revise the report."
        if confounded
        else "Does ozone track temperature across @project2/first.csv and @project2/second.csv after adjusting for sunlight? Test competing explanations and revise the report."
        if verify == "models"
        else "Across @project2/first.csv and @project2/second.csv, do the odds of diabetes vary with BMI after adjusting for age? Check for curvature and interactions. Verify with R."
        if binary
        else "Does ozone track temperature across @project2/first.csv and @project2/second.csv after adjusting for sunlight? Investigate interactions, nonlinear effects and multiple imputation. Verify in R."
        if adjusted
        else "Does volume track girth consistently across @project2/first.csv and @project2/second.csv? Verify with R and Python."
        if trend
        else "Investigate whether sepal length differs by species across @project2/first.csv and @project2/second.csv. Write one report."
    )
    box.press("Enter")
    with page.expect_response("**/api/analysis/plan", timeout=45000) as response:
        page.get_by_role("button", name="Plan and analyze in chat").click()
    assert response.value.ok, response.value.json()
    payload = response.value.request.post_data_json
    assert (
        payload["cohorts"] == 2 and "project2" not in str(payload) and "setosa" not in str(payload)
    )
    page.get_by_text(
        "Saved in chat · Model-assisted plan · Local calculation", exact=True
    ).wait_for()
    assert len(posts) == 1 and len(posts[0]["attachment"]["run"]["files"]) == 2

    def started():
        try:
            return LabComputation.objects.exists()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        assert not pool.submit(started).result()
    if verify == "browser":
        assert "Browser comparison sufficient" in posts[0]["attachment"]["text"]
        assert "A → B" in download(page, "Study report HTML")
        return
    assert (
        "Interactions and curvature"
        if adjusted
        else "Pearson association"
        if trend
        else "reversed group differences"
    ) in posts[0]["attachment"]["text"]
    panel = page.get_by_role("region", name="Project computations")
    panel.get_by_text("Cohort B", exact=True).first.wait_for()
    if not (verify == "models" or confounded or sites):
        panel.get_by_role("button", name="Cancel").click()
        page.reload()
        page.get_by_text(
            "Saved in chat · Model-assisted plan · Local calculation", exact=True
        ).wait_for()
        box.fill(
            "Could missing data or confounding explain this?"
            if sequence
            else "Formulate and test competing hypotheses for these results."
            if verify == "successive"
            else "Choose and run additional analyses."
            if verify == "matched"
            else "Verify these results in R."
            if adjusted
            else "Check the robustness of these results."
        )
        box.press("Enter")
        panel.get_by_text("Cohort B", exact=True).first.wait_for()
    if sequence:
        panel.get_by_text("Test competing explanations", exact=True).wait_for()
    panel.get_by_role("button", name="Approve and run in project").click()
    panel.get_by_text("Approved and queued", exact=False).first.wait_for()
    url = page.url
    page.goto("about:blank")

    def worker():
        try:
            for _ in range(260):
                call_command("lab_compute", "--once", skip_checks=True)
                run = LabComputation.objects.order_by("-created").first()
                if run.state not in ("queued", "running", "waiting"):
                    assert run.state == "complete", run.note
                    return run
                time.sleep(0.25)
            pytest.fail("Runner did not complete both cohorts")
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(worker).result()
    if os.getenv("SOLVIO_TEST_AGENTS"):
        print("Verified workers", [r["usage"]["alias"] for r in run.results])
    if os.getenv("SOLVIO_TEST_COMPUFAB_CONFIG"):
        print("Verified cohort runs", [r["remote_run"] for r in run.results])
    if verify in ("discordant", "matched"):
        assert run.results[1]["decision"]["status"] == "refit"
        assert run.plan["steps"][-1]["cohort"] == "B"
    page.goto(url)
    panel.get_by_text(
        "Revised findings"
        if sequence
        else "Independent R verification"
        if adjusted
        else "Cross-cohort findings"
    ).wait_for()
    html = download(page, "Download illustrated report")
    if sequence:
        checks = [s.get("test") for s in run.plan["steps"]]
        print("Verified branches", checks)
        if sites:
            assert run.plan["predictions"]["hypotheses"][0]["test"] == "adjusted"
        elif confounded:
            assert set(checks) == {None, "crude", "omit2", "omit3", "curve", "interaction", "joint"}
            assert "Direction depends on the analysis" in html
            assert "removing age reversed the estimate on the same records" in html
            assert "interaction with age is unresolved after accounting for curvature" in html
            for s, r in zip(run.plan["steps"], run.results, strict=True):
                series = r["output"]["series"]
                if s.get("test") in ("crude", "omit2"):
                    assert series[0][2] < 0
                else:
                    assert series[0][2] > 0
                if s.get("test") == "joint":
                    assert series[1][3] < 0 < series[1][4]
        else:
            assert set(checks) >= {None, "crude", "available", "impute", "interaction", "curve"}
            assert "Adjustment on the same" in html and "20 pooled imputations" in html
        assert "Independent R verification" in html and "Why the investigation stopped" in html
        assert ("Adjusted odds ratios were" if binary else "Adjusted slopes were") in html
        panel.get_by_text("Steps and numeric inputs", exact=False).first.click()
        panel.get_by_text("Download numeric input · Step 1", exact=True).first.wait_for()
        assert len({r["job"] for r in run.results}) == len(checks)
        if os.getenv("SOLVIO_TEST_LIVE_COMPUTATION") == "1":

            def usage():
                from solvio.models import LabUsage

                try:
                    return list(
                        LabUsage.objects.filter(stage="analysis").values_list(
                            "model", "input_tokens", "output_tokens"
                        )
                    )
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=1) as pool:
                calls = pool.submit(usage).result()
            print("Cohort planning", calls)
            assert len(calls) == 1 and calls[0][0] == "claude-haiku-5-5" and all(calls[0])
    elif adjusted:
        assert "Independent R verification" in html
        for result in run.results:
            assert [r[0] for r in result["output"]["series"]] == [0, 1, 2, 6]
    elif trend:
        assert "Linear slope" in html and "Lower leave-one-out error" in html
        assert html.count("Spearman rank correlation") == 2
        if verify == "reversal":
            assert "Rank trends reverse across the two ranges" in html
            for item in run.results[:2]:
                values = item["output"]["checks"]
                assert values[6] < 0 < values[9]
    else:
        assert "B changed" in html and "2 of 3 estimates had opposite directions" in html
        assert html.count("Which group differences hold up?") == 2
    if verify == "matched":
        assert run.plan["trial"]["choice"] == 1
        assert [s["cohort"] for s in run.plan["steps"] if s.get("experiment")] == ["A", "B"]
        assert "The cohorts no longer point in opposite directions" in html
    if verify == "successive":
        assert "The cohorts no longer point in opposite directions" in html
        assert "Opposite directions persist" in html
        assert "Changing only the high outcomes reversed direction" in html
        assert [s["cohort"] for s in run.plan["steps"] if s.get("round")] == ["A", "B"] * 3
        assert run.plan["rounds"][1]["options"][0]["prior"] == [
            dict(test="cap", outcomes=["retained", "reversed"])
        ]
    assert run.plan["comparison"]["source"] in html
    with page.expect_download() as exported:
        panel.get_by_role("button", name="Reproduce · ZIP with numeric inputs").click()
    exported.value.save_as(tmp_path / "archive.zip")
    with zipfile.ZipFile(tmp_path / "archive.zip") as archive:
        archive.extractall(tmp_path / "replay")
    if os.getenv("SOLVIO_TEST_REPLAY"):
        output = subprocess.check_output(
            [
                "uv",
                "run",
                "--offline",
                "--no-project",
                "--with",
                "numpy",
                "--with",
                "scipy",
                "replay.py",
            ],
            cwd=tmp_path / "replay",
            text=True,
        )
        assert "All steps reproduced" in output
        if sequence:
            manifest = tmp_path / "replay" / "manifest.json"
            original = manifest.read_text()
            damaged = json.loads(original)
            damaged["steps"][0]["selection"]["reference"][0][2] += 1
            manifest.write_text(json.dumps(damaged))
            try:
                retry = subprocess.run(
                    ["uv", "run", "--offline", "--no-project", "replay.py"],
                    cwd=manifest.parent,
                    capture_output=True,
                    text=True,
                )
                assert retry.returncode and "R and browser estimates disagree" in retry.stderr
            finally:
                manifest.write_text(original)
    if confounded or sites:
        panel.get_by_text("Predictions for a fresh cohort", exact=True).first.wait_for()
        box.fill("Test these hypotheses in @project2/third.csv")
        with page.expect_response("**/validate") as registered:
            box.press("Enter")
        assert registered.value.ok, registered.value.text()[:200]
        locked = registered.value.json()["run"]
        assert locked["state"] == "registered" and not locked["results"]
        assert locked["plan"]["validation"]["protocol"] == run.plan["predictions"]
        panel.get_by_role("button", name="Approve and run in project").click()
        panel.get_by_text("Approved and queued", exact=False).first.wait_for()
        page.goto("about:blank")
        with ThreadPoolExecutor(max_workers=1) as pool:
            child = pool.submit(worker).result()
        assert child.discovery_run_id == run.pk
        outcomes = child.plan["validation"]["findings"]
        if sites:
            print("Site test", outcomes)
            # Independent base R lm, HC3 sandwich and residual-df t critical value.
            assert outcomes[0]["sign"] == -1 and outcomes[0]["status"] == "Recurred"
            assert outcomes[0]["observed"] == pytest.approx(
                [0, 122, -0.84942219277873, -1.29699291353049, -0.401851472026965]
            )
        else:
            assert [(f["test"], f["status"]) for f in outcomes] == [
                ("adjusted", "Inconclusive"),
                ("curve", "Recurred"),
                ("crude", "Inconclusive"),
            ]
        page.goto(url)
        panel.get_by_text("Independent cohort test", exact=True).first.wait_for()
        html = download(page, "Download illustrated report")
        assert "Independent cohort test" in html and child.plan["validation"]["digest"] in html
        with page.expect_download() as exported:
            panel.get_by_role("button", name="Reproduce · ZIP with numeric inputs").click()
        exported.value.save_as(tmp_path / "validation.zip")
        with zipfile.ZipFile(tmp_path / "validation.zip") as archive:
            assert b"C" in archive.read("prediction-1.svg") and html.count("<svg") == len(outcomes)
            archive.extractall(tmp_path / "validation")
        if os.getenv("SOLVIO_TEST_REPLAY"):
            output = subprocess.check_output(
                [
                    "uv",
                    "run",
                    "--offline",
                    "--no-project",
                    "--with",
                    "numpy",
                    "--with",
                    "scipy",
                    "replay.py",
                ],
                cwd=tmp_path / "validation",
                text=True,
            )
            assert "All steps reproduced" in output
        from solvio.management.commands.replay_investigation import verified_replay

        live = (
            os.getenv("SOLVIO_TEST_LIVE_COMPUTATION") == "1"
            and os.getenv("SOLVIO_TEST_LIVE_METHODS") == "1"
        )
        if sites and not live:
            return
        if not live:
            calls, screens = mock_prediction_literature(
                monkeypatch,
                "The nonlinear association remained after covariate adjustment in both cohorts.",
            )
        box.fill(
            "Compare cohort C with published studies on age and maximum heart rate. Use abstracts only."
            if sites
            else "Compare these hypotheses with published evidence"
        )
        with page.expect_response("**/api/chat") as submitted:
            box.press("Enter")
        assert submitted.value.ok, submitted.value.text()[:350]
        if sites:
            assert posts[-1]["findingRef"]["quantitative"] and posts[-1]["initialTerms"] == [
                "age",
                "maximum heart rate",
            ]
        else:
            assert posts[-1]["findingRef"]["replication"] and posts[-1]["findingRef"]["index"] == 1
        page.get_by_text(
            "How does the estimate compare with published studies?"
            if sites
            else "Which predictions held up in cohort C?",
            exact=False,
        ).first.wait_for(timeout=240000 if live else 16000)
        if not live:
            assert len(calls) == 3 and calls[0] == ["regression analysis", "sensitivity analysis"]
            assert "dose" not in str((calls, screens)) and "third.csv" not in str((calls, screens))
        page.reload()
        page.get_by_role("button", name="Integrated research report", exact=True).last.click()
        page.get_by_text("Snapshot SHA-256", exact=False).first.wait_for()
        with page.expect_download() as event:
            page.get_by_role("button", name="Replay JSON", exact=True).last.click()
        path = tmp_path / "report.json"
        event.value.save_as(path)
        replay = verified_replay(path)
        report = replay["markdown"]
        if sites:
            assert "Cohort C" in report
        else:
            assert "1 of 3 predictions" in report and "Published context [E" in report
        assert "third.csv" not in path.read_text()
        print("Retained PubMed records", replay["counts"]["records"])


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "chat",
    [
        "mock",
        pytest.param(
            "live",
            marks=pytest.mark.skipif(
                os.getenv("SOLVIO_TEST_LIVE_COMPUTATION") != "1", reason="Opt in to cloud planning"
            ),
        ),
    ],
    indirect=True,
)
@pytest.mark.parametrize(
    "binary,unseen,correction",
    [
        (False, False, False),
        (True, False, False),
        (False, True, False),
        (True, True, False),
        (False, True, True),
        (True, True, True),
    ],
    ids=["air", "lung", "spline", "spline-event", "correction", "correction-event"],
)
def test_adjusted_cohort_chat(
    chat, request, monkeypatch, settings, tmp_path, binary, unseen, correction
):
    """Public split observations, two sites and separate training and test studies."""
    import subprocess

    from solvio.catalog import routes

    page, posts = chat
    if request.node.callspec.params["chat"] == "live":
        route = routes()["default"]
        assert route.cloud and route.provider == "anthropic" and route.model == "claude-haiku-5-5"
        assert route.base_url == "https://api.anthropic.com/v1"
        if not settings.API_KEY:
            settings.API_KEY = os.environ["ANTHROPIC_API_KEY"]
    else:

        async def propose(prompt, payload, planner, route, effort):
            return json.dumps(
                dict(
                    method="logistic" if binary else "linear",
                    outcome="c1",
                    exposure="c2",
                    adjust=[] if binary and not unseen else ["c3"],
                )
            )

        monkeypatch.setattr("solvio.analysis_plans.request_plan", propose)

    page.get_by_role("button", name="Data library").click()
    files = []
    expected = []
    names = ["first.csv", "second.csv"]
    if correction:
        names.append("third.csv")
    for i, name in enumerate(names):
        code = (
            "d=data.frame(ozone=airquality$Ozone,temperature=airquality$Temp,sunlight=airquality$Solar.R);"
            + f"d=d[seq({i + 1},153,2),{'3:1' if i else '1:3'}];"
        )

        if binary:
            code = (
                f"d=subset(survival::lung,inst=={12 if i else 1});"
                "d=data.frame(loss=as.integer(d$wt.loss>0),rating=d$ph.karno,age=d$age,sex=d$sex);"
                + ("d=d[,4:1];" if i else "")
            )

        if unseen:
            dataset = "gbsg" if i else "rotterdam"
            source = "survival::" + dataset
            if correction:
                source = [
                    "subset(survival::rotterdam,year<=1987)",
                    "subset(survival::rotterdam,year>1987)",
                    "survival::gbsg",
                ][i]
            code = (
                "d=" + source + ";"
                "d=data.frame(response="
                + ("as.integer(d$er>0)" if binary else "d$er")
                + ",age=d$age,nodes=d$nodes);"
                + ("d=d[,3:1];" if i else "")
            )

        def r(expr, code=code):
            return subprocess.check_output(["Rscript", "--vanilla", "-e", code + expr])

        data = r("write.csv(d,row.names=FALSE)")
        if i < 2:
            expected.append(
                float(
                    r(
                        "options(digits=16);cat(exp(coef(glm(response~age+nodes,d,family=binomial()))[2]))"
                        if unseen and binary
                        else "options(digits=16);cat(coef(lm(response~age+nodes,d))[2])"
                        if unseen
                        else "options(digits=16); cat(exp(coef(glm(loss~rating+age+sex,d,family=binomial()))[2]))"
                        if binary
                        else "options(digits=16); cat(coef(lm(ozone~temperature+sunlight,d))[2])"
                    )
                )
            )
        files.append(tmp_path / name)
        files[-1].write_bytes(data)
        page.get_by_label("Upload library file").set_input_files(
            dict(name=name, mimeType="text/csv", buffer=data)
        )
        page.get_by_text(name, exact=True).first.wait_for()
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "In @me/first.csv, does response vary with age after adjusting for nodes? "
        "Use a natural cubic spline, show the adjusted prediction curve and validate it on @me/second.csv."
        if unseen
        else "Across @me/first.csv and @me/second.csv, are the odds of loss associated with rating? Investigate potential confounders."
        if binary
        else "Across @me/first.csv and @me/second.csv, does ozone track temperature after adjusting for sunlight? Check missing data and explain differences."
    )
    box.press("Enter")
    with page.expect_response("**/api/analysis/plan", timeout=45000) as response:
        page.get_by_role("button", name="Plan and analyze in chat").click()
    assert response.value.ok, response.value.json()
    payload = response.value.request.post_data_json
    assert payload["cohorts"] == 2 and ".csv" not in str(payload)
    page.get_by_text(
        "Saved in chat · Model-assisted plan · Local calculation", exact=True
    ).wait_for()
    assert len(posts) == 1
    saved = posts[0]["attachment"]
    assert saved["run"]["settings"]["kind"] == "adjustedCohorts"
    assert [row["value"] for row in saved["chart"]["rows"][:2]] == pytest.approx(expected)
    plan = saved["run"]["settings"]["plan"]
    assert plan["automatic"] == (binary and not unseen)
    if correction:
        assert "Proposed correction" in saved["text"]
        assert "repair" in plan
    elif unseen:
        assert "Neither model has a clear advantage" in saved["text"]
        assert "5 B rows outside" in saved["text"]
        assert "spline" in plan and len(plan["spline"]["points"]) == 41
    elif binary:
        assert expected[0] < 1 < expected[1]
        assert "Sparse outcome class" in saved["text"] and "includes the null" in saved["text"]
    else:
        assert "Median/mode fill" in saved["text"]
    page.reload()
    page.get_by_role("group", name="Adjusted and crude estimates with 95% intervals").wait_for()
    html = download(page, "Study report HTML")
    assert "Population differences" in html
    if unseen:
        slider = page.get_by_role("slider", name="Explore adjusted predictions")
        original = slider.get_attribute("aria-valuetext")
        slider.press("ArrowRight")
        assert slider.get_attribute("aria-valuetext") != original
        assert "Spline and pointwise" in html and "Spline and pointwise" in download(
            page, "Prediction SVG"
        )
    assert ("Odds ratio" if binary else "Linear slope") in download(page, "Comparison SVG")
    script = tmp_path / "study.R"
    script.write_text(
        download(page, "Reproduce in R")
        + (
            '\noptions(digits=16);cat("SPLINE",cv_change,validation,t(predictions))'
            if unseen
            else ""
        )
        + '\noptions(digits=16);cat("CHECK",fit(x)[2:4],fit(y)[2:4])'
    )
    output = subprocess.check_output(["Rscript", "--vanilla", script, *files[:2]], text=True)
    if unseen:
        numbers = [float(v) for v in output.split("SPLINE")[-1].split("CHECK")[0].split()]
        assert numbers[6:] == pytest.approx(
            [v for point in plan["spline"]["points"] for v in point], rel=1e-6, abs=1e-9
        )
        for value in numbers[:6]:
            rounded = float(f"{value:.4g}")
            assert f"{rounded:.10f}".rstrip("0").rstrip(".") in saved["text"]
    values = [float(v) for v in output.split("CHECK")[-1].split()]
    for i, estimate in enumerate(expected):
        assert values[i * 3 : i * 3 + 3] == pytest.approx(
            [estimate, *saved["chart"]["bounds"][i]], rel=1e-5
        )
    page.get_by_role("button", name="Reproduce analysis").click()
    page.get_by_role("button", name="Recalculate in browser").click(timeout=10000)
    page.get_by_text(
        "Both files reproduce the adjusted estimates and sensitivity checks."
    ).wait_for()

    if not correction:
        return
    page.reload()
    if binary and request.node.callspec.params["chat"] == "mock":
        calls, screens = mock_prediction_literature(monkeypatch)
        box.fill("Investigate these explanations using PubMed.")
        box.press("Enter")
        page.get_by_text("These are predictions from B.", exact=False).first.wait_for(timeout=16000)
        assert len(calls) == len(screens) == 3
        page.reload()
    before = len(posts)
    box.fill("Test the correction on @me/third.csv")
    box.press("Enter")
    page.get_by_role("button", name="Reproduce analysis").nth(1).wait_for(timeout=15000)
    assert len(posts) == before + 1
    tested = posts[-1]["attachment"]
    assert tested["run"]["settings"]["plan"]["repair"] == plan["repair"]
    assert tested["run"]["files"][:2] == saved["run"]["files"]
    assert "Test in cohort C" in tested["text"]
    page.get_by_role("heading", name="Test in cohort C", exact=True).first.wait_for(timeout=5000)
    checks_card = page.get_by_role("region", name="Competing explanations").last
    expected_summary = (
        "Recurred · The spline underpredicts" if binary else "Reversed · The spline overpredicts"
    )
    checks_card.get_by_text(expected_summary, exact=False).wait_for(timeout=5000)
    checks_card.get_by_text("Estimates and uncertainty", exact=True).click()
    checks_card.get_by_text("Approximate paired", exact=False).wait_for()
    with page.expect_download() as report:
        page.get_by_role("button", name="Study report HTML").last.click()
    assert "Test in cohort C" in report.value.path().read_text(encoding="utf-8-sig")
    with page.expect_download() as exported:
        page.get_by_role("button", name="Reproduce in R").last.click()
    script.write_text(
        exported.value.path().read_text(encoding="utf-8-sig")
        + '\noptions(digits=16);cat("DIAGNOSTICS",checks_b[,1],t(checks_c));cat("CHECK",locked$method,locked$intercept,locked$slope,test_change)'
    )
    output = subprocess.check_output(["Rscript", "--vanilla", script, *files], text=True)
    diagnosis = output.split("DIAGNOSTICS")[-1].split("CHECK")[0].split()
    tested_plan = tested["run"]["settings"]["plan"]
    assert tested_plan["probes"] == plan["probes"]
    checks = tested_plan["assessment"]["checks"]
    assert [float(v) for v in diagnosis] == pytest.approx(
        [*plan["probes"], *[x[k] for x in checks for k in ("mean", "low", "high")]], abs=1e-9
    )
    method, *values = output.split("CHECK")[-1].split()
    assert method == plan["repair"]["method"]
    assert [float(v) for v in values[:2]] == pytest.approx(
        [plan["repair"]["intercept"], plan["repair"]["slope"]], abs=1e-7
    )
    for value in values[2:]:
        rounded = float(f"{float(value):.4g}")
        assert f"{rounded:.10f}".rstrip("0").rstrip(".") in tested["text"]
    print("Correction and independent paired interval", method, *values)
    print(tested["text"].split("Test in cohort C\n")[1].split("Why performance changed")[0])
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").last.click()
    page.get_by_role("button", name="Recalculate in browser").last.click(timeout=10000)
    page.get_by_text("All three files reproduce the selection and independent test.").wait_for(
        timeout=10000
    )

    from solvio.management.commands.replay_investigation import verified_replay

    live_search = (
        request.node.callspec.params["chat"] == "live"
        and os.getenv("SOLVIO_TEST_LIVE_SPLINE_PUBMED") == "1"
    )
    if not live_search:
        calls, screens = mock_prediction_literature(monkeypatch)
    page.reload()
    box.fill("Compare these explanations with published evidence and update the report.")
    box.press("Enter")
    heading = page.get_by_text("These checks concern the original spline.", exact=False)
    try:
        heading.last.wait_for(timeout=180000 if live_search else 14000)
    except Exception:
        print(page.locator("body").inner_text()[-900:])
        raise
    if not live_search:
        assert len(calls) == len(screens) == 3
        assert calls[0] == ["prediction model", "external validation"]
        assert len({x[1] for x in calls}) == 3 and all(x[0] == "prediction model" for x in calls)
    page.get_by_role("button", name="Integrated research report", exact=True).last.click()
    page.get_by_text("Snapshot SHA-256", exact=False).first.wait_for()
    with page.expect_download() as event:
        page.get_by_role("button", name="Replay JSON", exact=True).last.click()
    path = tmp_path / "spline.json"
    event.value.save_as(path)
    replay = verified_replay(path)
    report = replay["markdown"]
    assert "B set the expected signs" in report and "Curve shape" in report
    assert "third.csv" not in path.read_text()
    assert "[E1](#e1)" in report and replay["counts"]["records"] > 0
    print("Retained records", replay["counts"]["records"])
    print(tested["text"].split("Competing explanations\n")[1].split("Prediction in cohort B")[0])


def mock_prediction_literature(monkeypatch, finding=None):
    from solvio import topic_screen

    calls, screens = [], []

    async def screen(prompt, payload, *args, **kwargs):
        screens.append(payload["question"])
        return {"1": ["direct", "difference", None, 1, None]}

    async def retrieve(kind, terms, **kwargs):
        assert kwargs["screen_pool"]
        calls.append(terms)
        record = {
            "kind": kind,
            "key": f"PMID {len(calls)}",
            "title": "External validation of a prediction model",
            "excerpt": [
                "Calibration was poorer after external validation in a second cohort.",
                "Outcomes were similar despite missing measurements in the second cohort.",
                "Case mix differed between institutions in this validation.",
            ][len(calls) - 1],
        }
        if finding:
            record.update(title=" and ".join(terms), excerpt=finding)
        rows, ranking = topic_screen.rank([record], terms, kwargs["prior"], synonyms=True)
        return [
            {
                "kind": kind,
                "count": 1,
                "query": " AND ".join(terms),
                "topicScreen": ranking,
                "_pool": rows,
                "_batches": [],
            }
        ], rows

    monkeypatch.setattr("solvio.orchestrator.ask", screen)
    monkeypatch.setattr("solvio.evidence.retrieve", retrieve)
    return calls, screens


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "chat",
    [
        "mock",
        pytest.param(
            "live",
            marks=pytest.mark.skipif(
                os.getenv("SOLVIO_TEST_LIVE_METHODS") != "1",
                reason="Opt in to live PubMed and cloud screening",
            ),
        ),
    ],
    indirect=True,
)
@pytest.mark.parametrize(
    "domain,save,finding,expected",
    [
        (
            "survival",
            save_lung,
            "Censoring differed between groups in the survival analysis.",
            "Restricted mean survival",
        ),
        (
            "mixed",
            save_orthodont,
            "Informative dropout reduced precision in the longitudinal model.",
            "intraclass correlation",
        ),
        (
            "volcano",
            save_volcano,
            "Fold changes remained stable in the differential gene expression analysis.",
            "of 12 genes",
        ),
        (
            "proteomics",
            save_proteins,
            "Missing values increased the error in quantitative proteomics.",
            "of 120 proteins",
        ),
    ],
    ids=["lung", "visits", "genes", "proteins"],
)
def test_domain_investigation(
    chat, request, settings, monkeypatch, tmp_path, domain, save, finding, expected
):
    from solvio.catalog import routes
    from solvio.domain_evidence import SEEDS
    from solvio.management.commands.replay_investigation import verified_replay

    page, posts = chat
    live = request.node.callspec.params["chat"] == "live"
    if live:
        route = routes()["default"]
        assert route.cloud and route.provider == "anthropic" and route.model == "claude-haiku-5-5"
        assert route.base_url == "https://api.anthropic.com/v1"
        if not settings.API_KEY:
            settings.API_KEY = os.environ["ANTHROPIC_API_KEY"]
    else:
        calls, screens = mock_prediction_literature(monkeypatch, finding)
    save(chat)
    page.reload()
    button = page.get_by_role("button", name="Check robustness with PubMed", exact=True)
    try:
        button.first.wait_for()
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill("How robust are these results?")
        box.press("Enter")
        page.get_by_text("Robustness checks · No model call", exact=False).first.wait_for()
        assert posts[-1]["methodsReview"] and not posts[-1].get("tools")
        assert expected in page.locator("body").inner_text()
        page.reload()
        if domain in ("mixed", "volcano"):
            box = page.get_by_role("textbox", name="Ask Solvio")
            box.fill("Check the literature for alternative explanations.")
            box.press("Enter")
        else:
            button.first.click()
        page.get_by_text(
            "These exploratory checks use the saved analysis.", exact=False
        ).first.wait_for(timeout=240000 if live else 16000)
    except Exception:
        print(page.locator("body").inner_text()[-1200:])
        raise
    assert posts[-1]["initialTerms"] == list(SEEDS[domain])
    if not live:
        assert len(calls) == len(screens) == 3
        assert len({x[1] for x in calls}) == 3 and all(x[0] == SEEDS[domain][0] for x in calls)
    page.reload()
    page.get_by_role("button", name="Integrated research report", exact=True).last.click()
    page.get_by_text("Snapshot SHA-256", exact=False).first.wait_for()
    with page.expect_download() as event:
        page.get_by_role("button", name="Replay JSON", exact=True).last.click()
    path = tmp_path / "report.json"
    event.value.save_as(path)
    replay = verified_replay(path)
    report = replay["markdown"]
    assert expected in report
    assert all(
        s not in path.read_text()
        for s in ("visits.csv", "survival.csv", "contrast.tsv", "public.tsv")
    )
    assert "Published context [E" in report and replay["counts"]["records"] > 0
    if not live:
        assert finding in report
    print(domain, "retained records", replay["counts"]["records"])


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "save,kind,phrase",
    [
        (save_lung, "survival", "jackknife"),
        (save_orthodont, "longitudinal", "Individual linear trends"),
        (save_volcano, "volcano", "Welch"),
        (save_proteins, "proteomics", "sample’s observed median"),
    ],
)
def test_original_alternatives(chat, save, kind, phrase):
    page, posts = chat
    if kind == "proteomics":
        save(chat, reload=False)
        # The chart renders before the saved turn has finished committing.
        page.get_by_placeholder("Ask a research question", exact=False).wait_for()
    else:
        save(chat)
    box = page.get_by_role("textbox", name="Ask Solvio")
    try:
        if kind == "longitudinal":
            box.fill("What alternative analyses would you recommend?")
            box.press("Enter")
            page.get_by_text("Analysis proposal · No model call", exact=False).first.wait_for()
            assert posts[-1]["alternative"]["kind"] == "proposal"
            box.fill("Run it")
            box.press("Enter")
        elif kind == "volcano":
            page.get_by_role(
                "button", name="Test an alternative on the original data", exact=True
            ).click()
        else:
            box.fill("Try alternative analyses on the original dataset and revise the conclusion.")
            box.press("Enter")
        page.get_by_text("Revised conclusion.", exact=False).last.wait_for(timeout=12000)
        assert posts[-1]["alternative"]["kind"] == kind
        check_alternative_reference(posts[-1]["alternative"])
        assert (
            len(posts) == (3 if kind == "longitudinal" else 2)
            and "attachment" not in posts[-1]
            and not posts[-1].get("tools")
        )
        page.reload()
        report = download(page, "Download comparison")
        assert phrase in report and "Input SHA-256" in report
        print(kind, report[:630])
        if kind == "volcano":
            with page.expect_file_chooser() as picker:
                box.fill("Run alternative analyses.")
                box.press("Enter")
            picker.value.set_files(
                dict(name="wrong.csv", mimeType="text/csv", buffer=b"x,y\n1,2\n")
            )
            page.get_by_text("File fingerprint differs", exact=False).first.wait_for()
            assert len(posts) == 2
    except Exception:
        print(page.locator("body").inner_text()[-1100:])
        print([list(post) for post in posts])
        raise


def check_alternative_reference(result):
    import subprocess

    kind = result["kind"]
    if kind == "volcano":
        assert result["counts"] == dict(tested=12, original=3, alternative=3, same=3, reversed=0)
        return
    if kind == "proteomics":
        cmd = [
            "Rscript",
            "--vanilla",
            "benchmarks/protein_reference.R",
            "output/public-qc/proteinGroups.txt",
        ]
        lines = subprocess.check_output([*cmd, "--center"], text=True).splitlines()
        assert lines[36].split() == ["pair", "1", "2", "3", "4", "5", "6"]
        adjusted = [line.split()[-1] for line in lines[37:157]]
        tested = [float(value) for value in adjusted if value != "NA"]
        assert len(tested) == 19 and min(tested) > 0.05
        assert result["counts"] == dict(tested=19, original=2, alternative=0, same=0, reversed=0)
        return
    lines = subprocess.check_output(
        ["Rscript", "--vanilla", "benchmarks/alternative_reference.R", kind], text=True
    ).splitlines()
    if kind == "survival":
        actual = [(v["estimate"], v["variance"]) for group in result["groups"] for v in group]
    else:
        actual = [
            (s["groups"][0]["mean"], s["groups"][0]["variance"], s["critical"])
            for s in (result["slopes"], result["paired"])
        ]
    for observed, line in zip(actual, lines, strict=True):
        assert observed == pytest.approx(tuple(map(float, line.split())), rel=1e-7)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
@pytest.mark.parametrize("large", [False, True])
@pytest.mark.skipif(
    not (os.getenv("SOLVIO_TEST_AGENTS") or os.getenv("SOLVIO_TEST_COMPUFAB_CONFIG")),
    reason="Requires a dedicated public test pool",
)
def test_pool_survival(chat, settings, tmp_path, request, large, monkeypatch):
    """Check remote KM curves against survfit, including ties and a multi-part input."""
    import subprocess
    import zipfile
    from concurrent.futures import ThreadPoolExecutor

    from django.core.management import call_command
    from django.db import connections

    from solvio.models import LabComputation

    page, _ = chat
    generate = (
        "i=1:10000; d=data.frame(ID=i,Days=1.012345678+i%%101,Event=as.integer(i%%3!=0),Group=1+i%%2)"
        if large
        else "x=survival::lung; d=data.frame(ID=seq_len(nrow(x)),Days=x$time,Event=x$status-1,Group=x$sex)"
    )
    native = os.getenv("SOLVIO_TEST_AGENTS")
    if native and large:
        generate = generate.replace("1:10000", "1:50000")
    data = subprocess.check_output(
        ["Rscript", "--vanilla", "-e", generate + "; write.csv(d,row.names=FALSE)"]
    )
    configure_test_pool(settings, tmp_path, request, [data])
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    page.get_by_label("Upload library file").set_input_files(
        dict(name="followup.csv", mimeType="text/csv", buffer=data)
    )
    page.get_by_text("followup.csv", exact=True).first.wait_for()
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Verify Kaplan-Meier survival at 60 days by group in @project2/followup.csv with R and Python."
    )
    box.press("Enter")
    panel = page.get_by_role("region", name="Project computations")
    try:
        panel.get_by_text(
            "Solvio workers · Public data only" if native else "CompuFab · Public data only"
        ).wait_for(timeout=5200)
        panel.get_by_role("button", name="Approve and run in project").click()
        panel.get_by_text("Approved and queued", exact=False).first.wait_for()
    except Exception:
        print(page.locator("body").inner_text()[-1400:])
        raise
    url = page.url
    cancel = native and large and os.getenv("SOLVIO_TEST_CANCEL")
    lost = []
    if native and not cancel:
        from solvio import worker_pool

        respond = worker_pool.reply

        def interrupt(action, *args, **kwargs):
            # Lose the first offer after the database commits. Re-delivery must
            # retain the job identity, and the agent must recover automatically.
            response = respond(action, *args, **kwargs)
            if action == "submit":
                lost.append(response["X-Solvio-Key"])
                if len(lost) == 1:
                    return worker_pool.HttpResponse(status=503)
            return response

        monkeypatch.setattr(worker_pool, "reply", interrupt)
    if not cancel:
        page.goto("about:blank")

    from threading import Event

    from solvio.models import ComputeAgent

    offered = Event()

    def worker():
        try:
            for _ in range(200):
                call_command("lab_compute", "--once", skip_checks=True)
                run = LabComputation.objects.get()
                if cancel and ComputeAgent.objects.filter(run=run, phase="offered").exists():
                    offered.set()
                if run.state not in ("queued", "running", "waiting", "cancelling"):
                    assert run.state == ("cancelled" if cancel else "complete"), run.note
                    return run
                time.sleep(0.25)
            pytest.fail("Runner did not complete survival analysis")
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(worker)
        if cancel:
            assert offered.wait(timeout=40)
            panel.get_by_role("button", name="Cancel computation").click()
        run = task.result()
    if cancel:
        assert not run.results
        page.reload()
        panel.get_by_role("status").filter(has_text="Worker confirmed cancellation.").wait_for()
        print("Verified cancellation", run.plan["worker"]["alias"])
        return
    if native:
        assert len(lost) >= 2 and set(lost) == {run.results[0]["remote_run"]}
        usage = run.results[0]["usage"]
        print("Verified agent", usage["alias"], usage["gpu"], usage["bytes"], usage["compressed"])
        assert usage["cpu_seconds"] > 0 and usage["max_process_kib"] > 0
        if large:
            if os.getenv("SOLVIO_TEST_REQUIRE_GPU"):
                assert usage["gpu"]
            assert usage["compressed"] < usage["bytes"] and usage["bytes"] > 1000000
    if large:
        assert len(run.inputs[0]) > 180000
    output = run.results[0]["output"]
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            generate
            + """
        library(survival)
        for(g in unique(d$Group)){
            s=survfit(Surv(Days,Event)~1,data=d[d$Group==g,])
            write.table(cbind(s$time,s$n.risk,s$n.event,s$n.censor,s$surv),row.names=FALSE,col.names=FALSE)
        }
    """,
        ],
        text=True,
    )
    for step, line in zip(output["series"], reference.splitlines(), strict=True):
        assert step[1:] == pytest.approx(list(map(float, line.split())), rel=1e-10, abs=1e-12)
    page.goto(url)
    panel.get_by_text("Verified Kaplan–Meier survival").wait_for()
    html = download(page, "Download illustrated report")
    assert (
        "<svg" in html
        and "Kaplan" in html
        and "60 days" in html
        and run.results[0]["remote_run"] in html
    )
    with page.expect_download() as exported:
        panel.get_by_role("button", name="Reproduce · ZIP with numeric inputs").click()
    with zipfile.ZipFile(exported.value.path()) as archive:
        archive.extractall(tmp_path / "replay")
    assert "All steps reproduced" in subprocess.check_output(
        ["uv", "run", "--offline", "--no-project", "replay.py"], cwd=tmp_path / "replay", text=True
    )
    print("Verified survival", run.results[0]["remote_run"], output["n"], len(output["series"]))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["personal", "shared-files"], indirect=True)
def test_storage_pipeline(isolated_inventory, chat, request, tmp_path):
    """Test a large personal upload and the alternative path for a lab table."""
    import subprocess
    import zipfile

    page, posts = chat
    gets = []

    def watch(req):
        if req.method == "GET" and "/api/files/versions/" in req.url:
            gets.append(req.url)

    page.on("request", watch)
    shared = request.node.callspec.params["chat"] == "shared-files"
    if shared:
        question = "Model Marker as a function of Age in @project2/panel.csv from storage."
        n = 10010
    else:
        question = "How does Marker vary with Age in @me/panel.csv?"
        n = 500000
    path = tmp_path / "panel.csv"
    with path.open("w") as output:
        print("Marker,Age,Notes", file=output)
        for i in range(n):
            x = i % 100
            y = (x if shared else (x - 40) ** 2 / 100) + (i % 13) / 10
            print(f"{y:.4f},{20 + x},private_notes_stay_in_storage", file=output)
    assert shared or path.stat().st_size > 16 << 20
    library_question(page, path.name, path.read_bytes(), question)
    plot = page.get_by_role("img", name="Selected prediction curve and observed means")
    try:
        plot.wait_for(timeout=50000)
        page.get_by_text("Saved in chat · No model call", exact=True).wait_for(timeout=10000)
    except Exception:
        print(page.locator("body").inner_text()[-1300:])
        raise
    assert len(posts) == 1 and "private_notes" not in str(posts)
    result = posts[0]["attachment"]["storedPipeline"]
    assert result["selected"] == len(result["fits"]) == (1 if shared else 2)
    assert result["used"] == n and len(result["points"]) == 32
    plot.locator("circle[tabindex]").nth(4).focus()
    assert "Interval 5 of 32" in page.locator("figcaption").inner_text()
    page.reload()
    plot.wait_for()
    assert not gets
    page.locator(".result-card").last.screenshot(path=tmp_path / "adaptive.png")
    assert "Observed means" in download(page, "Download curve SVG")
    html = download(page, "Download analysis HTML")
    assert "<svg" in html and result["source"] in html
    with page.expect_download(timeout=7000) as exported:
        page.get_by_role("button", name="Download R and Python replay").click()
    folder = tmp_path / "replay"
    with zipfile.ZipFile(exported.value.path()) as package:
        assert package.read("report.html").decode() == html
        assert not any("private_notes" in package.read(f).decode() for f in package.namelist())
        package.extractall(folder)
    if os.getenv("SOLVIO_TEST_REPLAY"):
        cmd = [
            "uv",
            "run",
            "--offline",
            "--no-project",
            "--with",
            "numpy",
            "storage_pipeline.py",
            str(path),
        ]
        replay = json.loads(subprocess.check_output(cmd, cwd=folder, text=True))
        assert result["change"] == pytest.approx(replay["change"])
        path.write_bytes(b"replacement")
        bad = subprocess.run(cmd, cwd=folder, capture_output=True, text=True)
        assert bad.returncode and "Source fingerprint mismatch" in bad.stderr


@pytest.mark.django_db(transaction=True)
def test_storage_pipeline_public_trees(isolated_inventory, chat, tmp_path):
    """Compare an in-chat analysis with explicit omitted-tree fits in base R."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Requires R's datasets and reference fits")
    path = tmp_path / "trees.csv"
    reference = """
        d <- datasets::trees
        write.csv(d, commandArgs(TRUE)[1], row.names=FALSE)
        errors <- function(formula) {
            predicted <- sapply(seq_len(nrow(d)), function(i)
                predict(lm(formula, d[-i,]), d[i,]))
            sqrt(mean((d$Volume - predicted)^2))
        }
        line <- Volume ~ Girth
        curve <- Volume ~ Girth + I(Girth^2)
        quartiles <- data.frame(Girth=quantile(d$Girth, c(.25,.75)))
        cat(errors(line), errors(curve), diff(predict(lm(curve, d), quartiles)))
    """
    expected = subprocess.check_output(
        ["Rscript", "--vanilla", "-e", reference, str(path)], text=True
    )
    page, posts = chat
    library_question(
        page,
        path.name,
        path.read_bytes(),
        "How does Volume vary with Girth in @me/trees.csv? Check for curvature.",
    )
    page.get_by_text("Saved in chat · No model call", exact=True).wait_for(timeout=35000)
    assert len(posts) == 1
    result = posts[0]["attachment"]["storedPipeline"]
    assert result["used"] == 31 and result["selected"] == 2
    observed = [step["rmse"] for step in result["fits"]] + [result["change"]]
    assert observed == pytest.approx(list(map(float, expected.split())), rel=1e-5)
    page.locator(".result-card").last.screenshot(path=tmp_path / "trees.png")


def synthetic_panel(binary, count=260):
    import math

    rng = random.Random(809)
    rows = ["score,dose,age,baseline,notes"]
    for i in range(count):
        age = rng.randrange(20, 76)
        dose = round(age / 30 + rng.random() * 2, 3)
        base = rng.randrange(2, 15)
        outcome = 0.2 * dose + 0.065 * age + 0.03 * base + 0.8 * (dose - 2.5) ** 2
        score = (
            int(rng.random() < 1 / (1 + math.exp(4 - outcome)))
            if binary
            else round(outcome + rng.gauss(0, 0.35), 4)
        )
        rows.append(f"{score},{dose},{age},{base if i % 11 else ''},hidden_field")
    return "\n".join(rows).encode()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
@pytest.mark.parametrize(
    "example", ["continuous", "binary", "airquality", "stored", "stored-logit"]
)
def test_single_project_models(isolated_bootstrap, chat, tmp_path, settings, request, example):
    """One request, one review, then leave chat and reopen the verified run."""
    import subprocess
    import zipfile
    from concurrent.futures import ThreadPoolExecutor

    from django.core.management import call_command
    from django.db import connections

    from solvio.models import LabComputation

    page, posts = chat
    public = example == "airquality"
    stored = example.startswith("stored")
    external = os.getenv("SOLVIO_TEST_AGENTS")
    count = 12050 if stored else 260
    if example == "stored":
        count = 125000 if external else 200000
    downloads = []
    page.on(
        "request",
        lambda req: (
            downloads.append(req.url) if re.search(r"/api/files/versions/[^/]+$", req.url) else None
        ),
    )
    if public:
        import shutil

        if not shutil.which("Rscript"):
            pytest.skip("R datasets unavailable")
        data = subprocess.check_output(
            ["Rscript", "--vanilla", "-e", "write.csv(datasets::airquality,row.names=FALSE)"]
        )
    else:
        data = synthetic_panel(example in ("binary", "stored-logit"), count)
    if external:
        configure_test_pool(settings, tmp_path, request, [data])
    target = "a remote agent" if external else "the local runner"
    question = f"Does dose predict score after adjusting for age and baseline in @project2/panel.csv? Check robustness on {target}."
    if example == "stored":
        question = question.split(" Check robustness")[0]
    if example == "stored-logit":
        question = question.replace("panel.csv?", "panel.csv directly from storage?")
    if public:
        question = "Is Ozone associated with Temp after adjusting for Wind and Solar.R in @project2/panel.csv? Check robustness."
    library_question(page, "panel.csv", data, question)
    panel = page.get_by_role("region", name="Project computations")
    try:
        panel.get_by_text("Investigate the adjusted estimate", exact=True).wait_for(timeout=45000)
    except Exception:
        print(page.locator("body").inner_text()[-1600:])
        raise
    assert "hidden_field" not in str(posts)
    assert len(posts) == 1
    if example in ("binary", "stored-logit"):
        panel.get_by_role("button", name="Cancel", exact=True).click()
        page.reload()
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill(f"Check robustness on {target}.")
        box.press("Enter")
        panel.get_by_text("Investigate the adjusted estimate", exact=True).wait_for(timeout=45000)
        assert len(posts) == 1
    panel.get_by_role("button", name="Approve and run in project").click()
    panel.get_by_text("Approved and queued", exact=False).first.wait_for(timeout=45000)
    url = page.url
    page.goto("about:blank")

    def run():
        try:
            for _ in range(450):
                call_command("lab_compute", "--once", skip_checks=True)
                saved = LabComputation.objects.get()
                if saved.state not in ("queued", "waiting", "running"):
                    assert saved.state == "complete", (saved.note, saved.events)
                    return saved
                time.sleep(0.25)
            pytest.fail("Incomplete investigation")
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as executor:
        saved = executor.submit(run).result()
    assert len(saved.results) == len(saved.inputs) >= 4
    assert saved.plan["steps"][1]["test"] == "crude"
    assert "hidden_field" not in str(saved.inputs)
    if stored:
        assert saved.plan["storage"] and not downloads
        assert any(s.get("test") == "central" for s in saved.plan["steps"])
        assert any(s.get("test") == "joint" for s in saved.plan["steps"])
        assert not saved.transfer
        if external and count > 50000:
            assert (
                saved.results[0]["usage"]["delivered"]
                == saved.results[0]["usage"]["total"]
                > 262144
            )
        assert saved.plan["steps"][0]["selection"]["included"] == count
        assert saved.results[0]["output"]["series"][0][1] == count - (count + 10) // 11
        assert len({r["job"] for r in saved.results}) == len(saved.results)
        if external and os.getenv("SOLVIO_TEST_RECOVERY"):
            assert len({r["usage"]["alias"] for r in saved.results}) >= 2
            assert any("disconnected" in event["note"] for event in saved.events), saved.events
            assert all(event["attempt"] == 1 for event in saved.events)
    if external:
        assert all(result["usage"]["alias"] for result in saved.results)
    page.goto(url)
    panel.get_by_text("Verified multivariable investigation", exact=True).wait_for()
    assert "95% interval" in download(page, "Download illustrated report")
    if public:
        # Independent vanilla R fit with listwise deletion, used for numerical validation only.
        expected = subprocess.check_output(
            [
                "Rscript",
                "--vanilla",
                "-e",
                "m=lm(Ozone~Temp+Wind+Solar.R,data=airquality); cat(nobs(m),sprintf('%.14g',coef(m)[2]))",
            ],
            text=True,
        )
        assert saved.results[0]["output"]["series"][0][1:3] == pytest.approx(
            list(map(float, expected.split()))
        )
        assert any(s.get("test") == "available" for s in saved.plan["steps"])
    if stored:
        assert not downloads
    if example == "continuous":
        panel.get_by_text("Treat that pattern as unresolved.", exact=False).first.wait_for()
    page.set_viewport_size({"width": 1450, "height": 1800})
    report = (
        panel.get_by_role("article").filter(has_text="Verified multivariable investigation").first
    )
    report.get_by_role("button", name="Crude · same rows", exact=False).click()
    report.get_by_text("Crude · same rows · n =", exact=False).wait_for()
    report.screenshot(path=tmp_path / "project-regression.png")
    with page.expect_download(timeout=30000) as archive:
        panel.get_by_role("button", name="Reproduce · ZIP with numeric inputs").click()
    folder = tmp_path / "replay"
    with zipfile.ZipFile(archive.value.path()) as zipped:
        zipped.extractall(folder)
    assert "Crude" in (folder / "exposure-estimates.svg").read_text()
    if stored:
        assert (folder / "storage_regression.py").is_file()
    if os.getenv("SOLVIO_TEST_REPLAY"):
        cmd = [
            "uv",
            "run",
            "--offline",
            "--no-project",
            "--with",
            "numpy",
            "--with",
            "scipy",
            "replay.py",
        ]
        assert "All steps reproduced" in subprocess.check_output(cmd, cwd=folder, text=True)
    panel.get_by_text("Steps and numeric inputs", exact=False).first.click()
    panel.get_by_role("button", name="Save step 2 as project CSV").click()
    panel.get_by_text("Saved a separate CSV", exact=False).first.wait_for()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
def test_streaming_cohorts(chat, tmp_path, monkeypatch):
    """A first-use chat question, interrupted scan, R comparison and reusable CSV."""
    import shutil
    import subprocess
    import zipfile
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connections

    from solvio import compute_service, stream_jobs
    from solvio.models import LabComputation

    page, posts = chat
    downloads = []
    page.on(
        "request",
        lambda req: (
            downloads.append(req.url) if re.search(r"/api/files/versions/[^/]+$", req.url) else None
        ),
    )
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    n = 1_000_000
    paths = []
    for j, name in enumerate(["first.csv", "second.csv"]):
        path = tmp_path / name
        paths.append(path)
        with path.open("w") as f:
            f.write("score,dose,age,baseline,notes\n")
            for i in range(n):
                age = i % 47 + 18
                x = (i % 11) + age // 4
                score = (2 - j * 3) * x + age + (i % 13) + (i % 23)
                base = i % 23 if i % 10 else "NA"
                f.write(f"{score},{x},{age},{base},unselected\n")
        page.get_by_label("Upload library file").set_input_files(path)
        page.get_by_text(name, exact=True).first.wait_for(timeout=30000)
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Does dose predict score after adjusting for age and baseline across @project2/first.csv and @project2/second.csv?"
    )
    box.press("Enter")
    panel = page.get_by_role("region", name="Project computations")
    try:
        panel.get_by_role("button", name="Approve and run in project").click(timeout=20000)
        panel.get_by_text("Approved and queued", exact=False).first.wait_for()
    except Exception:
        print(page.locator("body").inner_text()[-1200:])
        raise
    assert len(posts) == 1 and "unselected" not in str(posts)
    url = page.url
    page.goto("about:blank")

    def run():
        try:
            real = stream_jobs.commit

            def interrupt(*args):
                r = real(*args)
                if r and len(r.inputs[0]) == 3:
                    return None
                return r

            with monkeypatch.context() as m:
                m.setattr(stream_jobs, "commit", interrupt)
                compute_service.cycle()
            assert LabComputation.objects.get().plan["stream"]["counts"] == [150000, 0]
            connections.close_all()
            compute_service.cycle()
            compute_service.cycle()
            saved = LabComputation.objects.get()
            assert saved.state == "complete", saved.note
            assert [len(g) for g in saved.inputs] == [20, 20]
            return saved.plan["stream"]["report"]
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        report = pool.submit(run).result()
    for i, c in enumerate(report["cohorts"]):
        assert c["complete"] == 900000 and c["total"] == n
        if shutil.which("Rscript"):
            reference = subprocess.check_output(
                [
                    "Rscript",
                    "--vanilla",
                    "-e",
                    'd=read.csv(commandArgs(TRUE)[1]);m=lm(score~dose+age+baseline,data=d);cat(sprintf("%.16g",summary(m)$coef[2,1:2]))',
                    str(paths[i]),
                ],
                text=True,
            )
            fit = c["tests"]["primary"]
            assert [fit["estimate"], fit["se"]] == pytest.approx(
                list(map(float, reference.split())), rel=1e-8
            )
    page.goto(url)
    panel.get_by_text("Difference in slopes", exact=False).first.wait_for()
    assert not downloads
    page.set_viewport_size({"width": 1350, "height": 1500})
    panel.get_by_role("article").first.screenshot(path=tmp_path / "stream.png")
    (tmp_path / "stream.html").write_text(download(page, "Download illustrated report"))
    with page.expect_download() as exported:
        panel.get_by_role("button", name="Reproduce from batch statistics").click()
    replay = tmp_path / "replay"
    exported.value.save_as(tmp_path / "stream.zip")
    with zipfile.ZipFile(tmp_path / "stream.zip") as z:
        z.extractall(replay)
    assert "All estimates reproduced" in subprocess.check_output(
        ["uv", "run", "--offline", "--no-project", "replay.py"], cwd=replay, text=True
    )
    panel.get_by_role("button", name=re.compile("^Save A")).click()
    panel.get_by_text("Saved complete rows", exact=False).first.wait_for(timeout=45000)
    mention = panel.locator("code").filter(has_text="@project2/analysis-").first.inner_text()
    box.fill(f"What is the correlation between dose and score in {mention}?")
    box.press("Enter")
    panel.get_by_role("button", name="Approve and run in project").click(timeout=20000)
    panel.get_by_text("Approved and queued", exact=False).first.wait_for()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(compute_service.cycle).result()
    page.reload()
    panel.get_by_text("All rows were complete.", exact=False).first.wait_for(timeout=20000)
    assert panel.get_by_role("strong").filter(has_text="Pearson r =").count() == 1
    assert len(posts) == 2 and not downloads


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
@pytest.mark.parametrize(
    "kind,question,title",
    [
        (
            "outcomes",
            "Investigate all outcomes by arm adjusting for age",
            "Multi-outcome investigation",
        ),
        (
            "cox",
            "Fit a Cox model for survival by arm using days and event adjusted for age",
            "Cox regression",
        ),
        (
            "mixed",
            "Fit a mixed-effects model for score over week by participant id",
            "Random intercept",
        ),
        ("trajectory", "Do score trajectories differ by arm", "Longitudinal investigation"),
        ("confirmation", "Do score trajectories differ by arm", "Longitudinal investigation"),
        ("binary", "Compare response rates by arm after adjusting for age", "Binary outcome"),
        ("survival", "Compare survival by arm using days and event", "Kaplan–Meier survival"),
        (
            "longitudinal",
            "How does score change over week for each participant id",
            "Within-participant change",
        ),
    ],
)
def test_clinical_stream(chat, settings, tmp_path, request, kind, question, title):
    """Browser to persistent clinical stages, optional agent pool and offline replay."""
    import subprocess
    import zipfile
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connections

    from solvio import compute_service
    from solvio.models import ComputeAgent, LabComputation

    page, posts = chat
    file = tmp_path / "outcomes.csv"
    size = 3000 if kind in ("mixed", "cox") else 1_000_000
    files = [file]
    if kind in ("trajectory", "confirmation"):
        import random

        size = 100_000
        file = tmp_path / "first.csv"
        files = [file, tmp_path / "second.csv"]
        if kind == "confirmation" or not os.getenv("SOLVIO_TEST_AGENTS"):
            files.append(tmp_path / "third.csv")
        for i, path in enumerate(files):
            rng = random.Random(99 + i)
            with path.open("w") as f:
                f.write("id,week,score,arm,age\n")
                for pid in range(size // 5):
                    a = pid % 2
                    age = 40 + pid % 31
                    slope = rng.gauss(0.5, 0.35)
                    base = (
                        rng.gauss(10, 2)
                        + slope
                        + age * 0.04
                        + (3 if kind == "confirmation" and i else i)
                    )
                    for t in (0, 1, 3, 4, 7):
                        y = base + t * (slope + 0.25 * a) - a * 0.12 * t * t + rng.gauss(0, 1)
                        score = "" if t >= 4 and slope > 0.8 else round(y, 4)
                        f.write(f"{pid},{t},{score},{a},{age}\n")
    if kind == "outcomes":
        visits = tmp_path / "visits.csv"
        files.append(visits)
        with visits.open("w") as f:
            f.write("id,week,score,arm,age\n")
            for i in range(size):
                pid, t = divmod(i, 3)
                t = t * t
                arm = pid % 2
                score = 15 + pid % 7 + t * (1 + arm) + i % 5 if i % 43 else ""
                f.write(f"{pid},{t},{score},{arm},{20 + pid % 53}\n")
    if kind not in ("trajectory", "confirmation"):
        with file.open("w") as f:
            if kind in ("longitudinal", "mixed"):
                f.write("id,week,score\n")
                for i in range(size):
                    t = i % 3
                    f.write(f"{i // 3},{t * t},{15 + (i // 3) % 7 + t * (i % 5)}\n")
            else:
                f.write("response,arm,age,days,event\n")
                for i in range(size):
                    arm = i % 2
                    age = 20 + i % 53
                    response = int(i % 17 < 2 + arm + age // 12)
                    if kind == "outcomes" and i % 13 == 0:
                        response = ""
                    days = 1 + i % (97 if kind == "outcomes" else 353) + arm * 30
                    f.write(f"{response},{arm},{age},{days},{int(i % 7 > 1)}\n")
    external = os.getenv("SOLVIO_TEST_AGENTS")
    if external:
        configure_test_pool(settings, tmp_path, request, [f.read_bytes() for f in files])

    def process():
        try:
            for _ in range(400):
                compute_service.cycle()
                run = LabComputation.objects.latest("created")
                if run.state not in compute_service.ACTIVE:
                    assert run.state == "complete", run.note
                    return run.plan["stream"]
                if external:
                    time.sleep(0.25)
            pytest.fail("Timed out waiting for clinical stages")
        finally:
            connections.close_all()

    def online():
        try:
            for _ in range(150):
                if ComputeAgent.objects.filter(seen__isnull=False).count() >= 1:
                    return
                time.sleep(0.2)
            pytest.fail("No test agent online")
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        if external:
            pool.submit(online).result()
        page.get_by_role("button", name="Data library").click()
        page.get_by_label("Save files to").select_option(label="Shared project · Project2")
        for source in files:
            page.get_by_label("Upload library file").set_input_files(source)
            page.get_by_text(source.name, exact=True).first.wait_for(timeout=30000)
        page.get_by_role("button", name="Close library").click()
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill(
            question
            + (
                " across @project2/first.csv, @project2/second.csv and @project2/third.csv? Test the correction in the third cohort."
                if kind == "confirmation"
                else " across @project2/first.csv and @project2/second.csv? Try natural cubic splines, multiple imputation and participant-level cross-validation. Investigate why findings fail to generalize across cohorts."
                if kind == "trajectory"
                else " across @project2/outcomes.csv and @project2/visits.csv and write a unified report."
                if kind == "outcomes"
                else " in @project2/outcomes.csv?"
            )
        )
        box.press("Enter")
        panel = page.get_by_role("region", name="Project computations")
        try:
            panel.get_by_role("button", name="Approve and run in project").click(timeout=12000)
            panel.get_by_text("Approved and queued", exact=False).first.wait_for()
        except Exception:
            print(page.locator("body").inner_text()[-1200:])
            raise
        url = page.url
        page.goto("about:blank")
        info = pool.submit(process).result()
    if kind == "trajectory" and not external:
        files.pop()
    assert len(posts) == 1 and info["counts"] == [size] * len(files)
    assert (
        info["batches"] == ((size + 49999) // 50000) * len(files)
        and len(info["verified"]) == info["stageCount"]
    )
    if external:
        print(
            "Clinical workers",
            [stage["usage"]["alias"] for stage in info["verified"] if "usage" in stage],
        )
    page.goto(url)
    panel.get_by_role("heading", name=re.compile(title)).first.wait_for(timeout=15000)
    if kind == "outcomes":
        c, v = info["report"]["cohorts"]
        assert info["stageCount"] == 7
        assert c["endpoints"][0]["complete"] == 923076
        assert c["endpoints"][1]["complete"] == 1_000_000
        assert c["endpoints"][1]["cox"]["periods"]["late"]["effect"]
        page.set_viewport_size({"width": 1440, "height": 2200})
        assert v["endpoints"][0]["mixed"]["effect"]["estimate"] == pytest.approx(1, abs=0.001)
        for axis in ["Hazard ratio", "Odds ratio", "Slope difference"]:
            panel.get_by_role("article").first.get_by_text(axis, exact=False).first.wait_for(
                timeout=3000
            )
    if kind == "confirmation":
        assert info["stageCount"] == 13
        confirmation = info["report"]["confirmation"]
        assert confirmation["protocol"] == info["protocol"]
        assert confirmation["verdict"] == "supported"
        assert confirmation["check"]["people"] == 20000
        panel.get_by_role(
            "img", name="Third cohort prediction error before and after correction"
        ).first.wait_for()
        page.set_viewport_size({"width": 1440, "height": 5100})
    elif kind == "trajectory":
        assert info["stageCount"] == 12
        transfer = info["report"]["transfer"]
        import math

        # Missing later visits depend on the participant slope. Check the observed
        # errors directly rather than assuming the population shift is the bias.
        chosen = transfer["selected"]
        fitted = info["report"]["cohorts"][0]["endpoints"][0][chosen]
        errors = []
        with files[1].open() as source:
            for row in csv.DictReader(source):
                if not row["score"]:
                    continue
                z = (float(row["week"]) - 3.5) / 3.5
                basis = [1, z]
                if chosen == "quadratic":
                    basis.append(z * z)
                if chosen == "spline":
                    basis.extend(
                        (max(0, z - k) ** 3 / (1 - k) - max(0, z - 1 / 3) ** 3 / (1 - 1 / 3))
                        for k in (-1, -1 / 3)
                    )
                prediction = math.sumprod(
                    fitted["beta"], basis + [float(row["arm"]) * v for v in basis]
                )
                errors.append(float(row["score"]) - prediction)
        assert transfer["scores"][chosen]["bias"] == pytest.approx(math.fsum(errors) / len(errors))
        assert transfer["scores"][chosen]["rmse"] == pytest.approx(
            math.sqrt(math.sumprod(errors, errors) / len(errors))
        )
        assert transfer["reference"] < transfer["scores"][transfer["selected"]]["rmse"]
        panel.get_by_text("Participant cross-validation", exact=False).first.wait_for()
        panel.get_by_text("Multiple imputation", exact=False).first.wait_for()
        v = info["report"]["validation"]
        assert v["linear"] > v["quadratic"] > 0
        for cohort in info["report"]["cohorts"]:
            result = cohort["endpoints"][0]
            assert result["retained"]["people"] < result["linear"]["people"]
            assert result["impute"]["draws"] == 20
            assert result["cv"]["people"] == 20000
            assert "spline" in result["cv"]["rmse"]
        panel.get_by_role("slider").first.press("ArrowLeft")
        page.set_viewport_size({"width": 1440, "height": 4300})
    elif kind == "survival":
        panel.get_by_role("slider").press("End")
        panel.get_by_text("Beyond observed follow-up.", exact=False).first.wait_for()
    else:
        panel.get_by_role("article").first.get_by_role("button").last.click()
    panel.get_by_role("article").first.screenshot(path=tmp_path / (kind + ".png"))
    (tmp_path / (kind + ".html")).write_text(download(page, "Download illustrated report"))
    with page.expect_download() as exported:
        panel.get_by_role("button", name="Reproduce from batch statistics").click()
    replay = tmp_path / "replay"
    exported.value.save_as(tmp_path / (kind + ".zip"))
    with zipfile.ZipFile(tmp_path / (kind + ".zip")) as z:
        z.extractall(replay)
    assert "All estimates reproduced" in subprocess.check_output(
        ["uv", "run", "--offline", "--no-project", "replay.py"], cwd=replay, text=True
    )

    if kind == "trajectory" and not external:
        assert info["decision"] and info["report"]["proposal"]["selected"] != "unchanged"
        box = page.get_by_role("textbox", name="Ask Solvio")
        box.fill("Test the correction on @project2/third.csv")
        box.press("Enter")
        try:
            panel.get_by_role("button", name="Approve and run in project").click(timeout=7500)
            panel.get_by_text("Approved and queued", exact=False).first.wait_for(timeout=7500)
        except Exception:
            print(page.locator("body").inner_text()[-1500:])
            raise
        with ThreadPoolExecutor(max_workers=1) as pool:
            checked = pool.submit(process).result()
        assert checked["expectedLock"] == info["decision"]
        assert checked["report"]["confirmation"]["protocol"] == info["report"]["proposal"]
        page.reload()
        panel.get_by_text("Independent test · third.csv", exact=False).first.wait_for(timeout=12500)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["shared-files"], indirect=True)
def test_library_discovery(chat, tmp_path):
    page, posts = chat
    page.set_viewport_size({"width": 1280, "height": 940})
    box = page.get_by_role("textbox", name="Ask Solvio")
    result = page.get_by_role("region", name="Library results")
    opened = []
    page.on(
        "request", lambda req: opened.append(req.url) if "/api/files/versions/" in req.url else None
    )

    def ask(text):
        box.fill(text)
        box.press("Enter")

    ask("Upload my files")
    page.get_by_label("Save files to").select_option(label="Shared project · Project2")
    data = b"id,arm,CRP,age\n1001,A,2,52\n1002,A,4,63\n1003,A,5,41\n1004,B,6,30\n1005,B,9,50\n1006,B,11,60\n"
    page.get_by_label("Upload library file").set_input_files(
        [
            {"name": "study.csv", "mimeType": "text/csv", "buffer": data},
            {"name": "archive.csv", "mimeType": "text/csv", "buffer": b"id,arm,stage\n1,A,5\n"},
        ]
    )
    page.get_by_text("2 of 2 uploads confirmed", exact=False).wait_for()
    page.get_by_role("button", name="Close library").click()
    ask("What datasets do we have?")
    result.get_by_text("2 matching files", exact=False).wait_for()
    ask("Which ones contain age and CRP?")
    result.get_by_text("1 matching file", exact=False).wait_for()
    assert "archive.csv" not in result.inner_text()
    ask("Describe that file as Prevention cohort at baseline")
    result.get_by_role("button", name="Save description").click()
    result.get_by_text("Description saved.").wait_for()
    page.reload()
    ask("Search my library for prevention")
    result.get_by_text("@project2/study.csv").wait_for()
    assert not opened and not posts
    ask("Rename it to baseline.csv")
    result.get_by_role("button", name="Confirm rename").click()
    result.get_by_text("@project2/baseline.csv").wait_for()
    ask("Show versions of @project2/baseline.csv")
    result.get_by_role("button", name="Use v1").wait_for()
    with page.expect_download() as dl:
        ask("Download @project2/baseline.csv#v1")
    assert dl.value.path().read_bytes() == data
    ask("Delete @project2/archive.csv")
    result.get_by_role("button", name="Cancel").click()
    ask("List my files")
    result.get_by_text("2 matching files", exact=False).wait_for()
    ask("Delete @project2/archive.csv")
    result.get_by_role("button", name="Delete all versions").click()
    result.get_by_text("Deleted archive.csv", exact=False).wait_for()
    ask("Which datasets contain CRP and arm?")
    result.get_by_text("1 matching file", exact=False).wait_for()
    page.screenshot(path=tmp_path / "discovery.png")
    assert not posts
    ask("Plot CRP by arm using that file")
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    assert len(posts) == 1 and posts[0]["attachment"]["figure"]["kind"] == "grouped"
    assert "Prevention cohort" not in json.dumps(posts)
    page.screenshot(path=tmp_path / "result.png")


@pytest.mark.django_db(transaction=True)
def test_library_discover_plot(chat):
    page, posts = chat
    page.set_viewport_size({"width": 390, "height": 844})
    box = page.get_by_role("textbox", name="Ask Solvio")
    data = b"id,arm,CRP,age\n1,A,2,52\n2,A,4,63\n3,A,5,41\n4,B,6,30\n5,B,9,50\n6,B,11,60\n"
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Upload library file").set_input_files(
        [
            {"name": "first.csv", "mimeType": "text/csv", "buffer": data},
            {"name": "other.csv", "mimeType": "text/csv", "buffer": data.replace(b"CRP", b"score")},
        ]
    )
    page.get_by_text("2 of 2 uploads confirmed", exact=False).wait_for()
    page.get_by_label("Find a file").fill("CRP")
    assert page.get_by_role("button", name="Use in chat", exact=True).count() == 1
    page.get_by_role("button", name="Close library").click()
    opened = []
    page.on("request", lambda r: opened.append(r.url) if "/api/files/versions/" in r.url else None)
    box.fill("Plot age by arm using my data")
    box.press("Enter")
    result = page.get_by_role("region", name="Library results")
    result.get_by_text("Choose the file for this plot", exact=False).wait_for()
    assert not posts and not opened
    assert result.get_by_role("button", name="Use for plot").count() == 2
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    box.fill("Using my data, plot CRP by arm")
    box.press("Enter")
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    assert len(posts) == 1 and len(opened) == 1
    assert posts[0]["attachment"]["figure"]["kind"] == "grouped"
    assert "@me/first.csv#v1" in posts[0]["question"]


@pytest.mark.django_db(transaction=True)
def test_library_semantic(chat, tmp_path):
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    data = ["participant_id,baseline_crp_mg_L,baseline_IL6,treatment_response,age"]
    rng = random.Random(621)
    for i in range(120):
        data.append(
            f"{i},{rng.randrange(20)},{rng.randrange(50)},{rng.randrange(2)},{30 + i % 30 if i else ''}"
        )
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Upload library file").set_input_files(
        [{"name": "cohort.csv", "mimeType": "text/csv", "buffer": "\n".join(data).encode()}]
    )
    page.get_by_role("button", name="Use in chat", exact=True).first.wait_for()
    page.get_by_role("button", name="Close library").click()
    opened = []
    page.on("request", lambda r: opened.append(r.url) if "/api/files/versions/" in r.url else None)

    def ask(question):
        box.fill(question)
        box.press("Enter")

    reply = page.get_by_role("region", name="Library results")
    ask("Using my data, does baseline CRP predict treatment response after adjusting for smoking?")
    reply.get_by_text("lacks smoking", exact=False).wait_for()
    ask(
        "Do we have sufficient data to investigate whether baseline inflammation predicts treatment response, adjusting for age?"
    )
    reply.get_by_text("2. baseline_IL6", exact=False).wait_for()
    assert not posts and not opened
    reply.screenshot(path=tmp_path / "options.png")
    ask("Use CRP")
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    assert len(posts) == len(opened) == 1
    assert "@me/cohort.csv#v1" in posts[0]["question"]
    result = posts[0]["attachment"]
    assert result["figure"]["kind"] == "regression" and result["figure"]["n"] == 119
    assert result["run"]["settings"]["plan"]["exposure"] == "c2"
    assert result["run"]["files"][0]["number"] == 1
    page.screenshot(path=tmp_path / "result.png")
    ask(
        "Do we have enough data to test if baseline C-reactive protein predicts treatment response, adjusting for age?"
    )
    reply.get_by_text("119 of 120 complete rows", exact=False).wait_for()
    assert len(posts) == 1
    ask("Run it")
    page.get_by_text("Saved in chat · No model call", exact=True).nth(1).wait_for()
    assert posts[1]["attachment"]["run"] == result["run"]
    ask("Using my data, does baseline IL-6 predict treatment response?")
    page.get_by_text("Saved in chat · No model call", exact=True).nth(2).wait_for()
    assert posts[2]["attachment"]["run"]["settings"]["plan"]["exposure"] == "c3"
    ask("Do we have data to test whether baseline CRP predicts treatment response?")
    reply.get_by_text("120 of 120 complete rows", exact=False).wait_for()
    page.get_by_role("button", name="Data library").click()
    page.get_by_text("@me/cohort.csv · Versions", exact=False).click()
    page.get_by_label("New version of cohort.csv").set_input_files(
        {"name": "cohort.csv", "mimeType": "text/csv", "buffer": "\n".join(data[:-1]).encode()}
    )
    page.get_by_role("button", name="Download v2").wait_for()
    page.get_by_role("button", name="Close library").click()
    before = len(opened)
    ask("Run it")
    page.get_by_text("This study plan changed", exact=False).wait_for()
    assert len(posts) == 3 and len(opened) == before
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").first.click()
    page.get_by_role("button", name="Recalculate in browser").first.click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("case", ["air", "births"])
def test_library_semantic_public(chat, tmp_path, case):
    """Discover a saved dataset from its fields and compare the chat result with R."""
    import shutil
    import subprocess

    if not shutil.which("Rscript"):
        pytest.skip("Independent reference requires R")
    subprocess.run(
        ["Rscript", "--vanilla", "benchmarks/stored_public.R", str(tmp_path)], check=True
    )
    page, posts = chat
    question = (
        "Using my data, does temp predict ozone after adjusting for wind speed?"
        if case == "air"
        else "Is smoking associated with low birth weight, adjusting for maternal age in my data?"
    )
    library_question(page, case + ".csv", (tmp_path / (case + ".csv")).read_bytes(), question)
    page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    assert len(posts) == 1
    with (tmp_path / (case + "-reference.csv")).open() as stream:
        expected = next(csv.DictReader(stream))
    figure = posts[0]["attachment"]["figure"]
    assert figure["n"] == int(expected["used"])
    term = figure["intervals"][0]
    assert [term[k] for k in ("estimate", "lower", "upper")] == pytest.approx(
        [float(expected[k]) for k in ("value", "low", "high")], rel=1e-5
    )


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "chat",
    [
        "mock",
        pytest.param(
            "live",
            marks=pytest.mark.skipif(
                os.getenv("SOLVIO_TEST_LIVE_COMPUTATION") != "1", reason="Opt in to cloud planning"
            ),
        ),
    ],
    indirect=True,
)
def test_library_schema_interpretation(chat, tmp_path, request, settings, monkeypatch):
    import shutil
    import subprocess

    from solvio.catalog import routes

    if not shutil.which("Rscript"):
        pytest.skip("Public reference fit needs R")
    live = request.node.callspec.params["chat"] == "live"
    if live:
        target = routes()["default"]
        assert (
            target.cloud and target.provider == "anthropic" and target.model == "claude-haiku-5-5"
        )
        assert target.base_url == "https://api.anthropic.com/v1"
        settings.API_KEY = os.environ["ANTHROPIC_API_KEY"]
    else:

        async def propose(prompt, payload, planner, route, effort):
            assert planner.id == "plan_schema"
            assert set(payload) == {"question", "columns"}
            return json.dumps(
                dict(
                    exposure=dict(phrase="smoking during pregnancy", column="c3"),
                    outcome=dict(phrase="birth weight", column="c2"),
                    adjustments=[]
                    if len(calls) == 1
                    else [dict(phrase="maternal age", column="c4")],
                )
            )

        monkeypatch.setattr("solvio.analysis_plans.request_plan", propose)
    expected = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
        d=with(MASS::birthwt,data.frame(patientID=seq_along(bwt),bwt,smoke,age,lwt))
        write.csv(d,"study.csv",row.names=FALSE)
        m=lm(bwt~smoke+age,d)
        options(digits=15)
        cat(nobs(m),coef(m)[2],confint(m)[2,])
    """,
        ],
        cwd=tmp_path,
        text=True,
    )
    page, posts = chat
    calls = []
    page.on(
        "request",
        lambda r: calls.append(r.post_data_json) if r.url.endswith("/api/analysis/plan") else None,
    )
    question = "Using my data, how does birth weight vary with smoking during pregnancy, adjusting for maternal age?"
    library_question(page, "study.csv", (tmp_path / "study.csv").read_bytes(), question)
    reply = page.get_by_role("region", name="Library results")
    button = reply.get_by_role("button", name="Match headings with AI")
    button.wait_for()
    assert not calls and not posts
    if not live:
        opened = []
        page.on(
            "request", lambda r: opened.append(r.url) if "/api/files/versions/" in r.url else None
        )
        button.click()
        reply.get_by_text("The proposed adjustments differ", exact=False).wait_for()
        assert not opened and not posts and len(calls) == 1
    expected_calls = 1 if live else 2
    with page.expect_response(
        lambda r: r.url.endswith("/api/analysis/plan"), timeout=60000
    ) as pending:
        if live:
            button.click()
        else:
            box = page.get_by_role("textbox", name="Ask Solvio")
            box.fill("Match headings with AI")
            box.press("Enter")
    response = pending.value
    assert response.ok, response.status
    assert len(calls) == expected_calls and calls[0]["target"] == "schema"
    assert calls[0]["question"] == question
    assert calls[0]["columns"] == [
        dict(id=f"c{i}", label=c) for i, c in enumerate(["bwt", "smoke", "age", "lwt"], 2)
    ]
    assert "study.csv" not in str(calls) and "patientID" not in str(calls)
    reply.get_by_text("189 of 189 complete rows", exact=False).wait_for()
    assert not posts
    reply.screenshot(path=tmp_path / "mapping.png")
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill("Run it")
    box.press("Enter")
    page.get_by_text(
        "Saved in chat · Model-assisted plan · Local calculation", exact=True
    ).first.wait_for()
    assert len(posts) == 1 and len(calls) == expected_calls
    saved = posts[0]["attachment"]
    assert saved["run"]["planning"]["method"] == "linear"
    assert saved["run"]["files"][0]["number"] == 1
    assert "study.csv#v1" in posts[0]["question"]
    figure = saved["figure"]
    term = figure["intervals"][0]
    assert [figure["n"], term["estimate"], term["lower"], term["upper"]] == pytest.approx(
        [float(v) for v in expected.split()], rel=1e-6
    )
    page.screenshot(path=tmp_path / "analysis.png")
    page.reload()
    page.get_by_role("button", name="Reproduce analysis").first.click()
    page.get_by_role("button", name="Recalculate in browser").first.click()
    page.get_by_text("Result fingerprint and saved values match", exact=False).wait_for()
    assert len(calls) == expected_calls


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "chat",
    [
        "mock",
        pytest.param(
            "live",
            marks=pytest.mark.skipif(
                os.getenv("SOLVIO_TEST_LIVE_COMPUTATION") != "1", reason="Opt in to cloud planning"
            ),
        ),
    ],
    indirect=True,
)
def test_library_linked_schema(isolated_inventory, chat, tmp_path, request, settings, monkeypatch):
    import shutil
    import subprocess

    from solvio.catalog import routes

    if not shutil.which("Rscript"):
        pytest.skip("Public reference fit needs R")
    live = request.node.callspec.params["chat"] == "live"
    if live:
        target = routes()["default"]
        assert (
            target.cloud and target.provider == "anthropic" and target.model == "claude-haiku-5-5"
        )
        assert target.base_url == "https://api.anthropic.com/v1"
        settings.API_KEY = os.environ["ANTHROPIC_API_KEY"]
    else:

        async def propose(prompt, payload, planner, route, effort):
            assert planner.id == "plan_schema"
            fields = {c["label"]: c["id"] for c in payload["columns"]}
            return json.dumps(
                dict(
                    exposure=dict(phrase="smoking during pregnancy", column=fields["p1"]),
                    outcome=dict(phrase="birth weight", column=fields["q2"]),
                    adjustments=[dict(phrase="maternal age", column=fields["p3"])],
                )
            )

        monkeypatch.setattr("solvio.analysis_plans.request_plan", propose)

    values = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
      d=MASS::birthwt
      ids=paste0("hidden-",seq_len(nrow(d)))
      write.csv(data.frame(participant_id=ids,p1=d$smoke,p3=d$age),"intake.csv",row.names=FALSE)
      write.csv(data.frame(participant_id=ids,q1=d$lwt,q2=d$bwt)[nrow(d):1,],"delivery.csv",row.names=FALSE)
      m=lm(bwt~smoke+age,d)
      options(digits=15)
      cat(nobs(m),coef(m)[2],confint(m)[2,])
    """,
        ],
        cwd=tmp_path,
        text=True,
    )
    (tmp_path / "dictionary.csv").write_text(
        "table,variable,definition,unit,notes\n"
        "intake,p1,Smoking during pregnancy,,private note\n"
        "intake,p3,Maternal age,years,private note\n"
        "delivery,q1,Maternal weight before pregnancy,lb,private note\n"
        "delivery,q2,Birth weight,g,private note\n"
    )
    page, posts = chat
    calls = []
    reads = []
    page.on(
        "request",
        lambda r: calls.append(r.post_data_json) if r.url.endswith("/api/analysis/plan") else None,
    )
    page.on(
        "request",
        lambda r: (
            reads.append(r.url) if "/api/files/versions/" in r.url and r.method == "GET" else None
        ),
    )
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Upload library file").set_input_files(
        [tmp_path / n for n in ["delivery.csv", "intake.csv", "dictionary.csv"]]
    )
    page.get_by_text("3 of 3 uploads confirmed", exact=False).wait_for()
    page.get_by_role("button", name="Close library").click()
    box = page.get_by_role("textbox", name="Ask Solvio")

    def say(q):
        box.fill(q)
        box.press("Enter")

    question = "Using my data, how does birth weight vary with smoking during pregnancy, adjusting for maternal age?"
    reply = page.get_by_role("region", name="Library results")
    if live:
        say(question)
        reply.get_by_text("Possible match on participant_id", exact=False).wait_for()
        assert not calls and not reads
        say("Review set 1")
    else:
        question = question.split(", ", 1)[1].rstrip("?")
        say("Using @me/intake.csv, @me/delivery.csv and @me/dictionary.csv, " + question + "?")
    reply.get_by_text("Birth weight · g", exact=False).wait_for()
    assert len(reads) == 1 and not calls
    reply.screenshot(path=tmp_path / "review.png")
    with page.expect_response(
        lambda r: r.url.endswith("/api/analysis/plan"), timeout=60000
    ) as pending:
        say("Match headings with AI")
    assert pending.value.ok
    assert len(calls) == 1 and calls[0]["question"] == question
    assert {c["table"] for c in calls[0]["columns"]} == {"A", "B"}
    assert not any(s in str(calls) for s in ("hidden-", "participant_id", ".csv", "private note"))
    reply.get_by_text("Confirm both tables", exact=False).wait_for()
    assert not posts
    reply.screenshot(path=tmp_path / "plan.png")
    say("Run it")
    page.get_by_text(
        "Saved in chat · Model-assisted plan · Storage runner", exact=True
    ).first.wait_for(timeout=45000)
    assert len(posts) == len(calls) == len(reads) == 1
    assert "dictionary.csv#v1" in posts[0]["question"] and question in posts[0]["question"]
    saved = posts[0]["attachment"]
    plan, fit = saved["storedPlan"], saved["storedFit"]
    assert (
        "birth weight (q2, g)" in saved["text"] and "smoking during pregnancy (p1)" in saved["text"]
    )
    assert (
        plan["key"] == "participant_id"
        and plan["field"] == "q2"
        and plan["predictors"] == ["p1", "p3"]
    )
    term = fit["terms"][0]
    assert [fit["used"], term["value"], term["low"], term["high"]] == pytest.approx(
        [float(v) for v in values.split()], rel=1e-6
    )
    assert "hidden-" not in str(posts)
    page.screenshot(path=tmp_path / "result.png")


@pytest.mark.django_db(transaction=True)
def test_preparation_recipe_chat(chat, tmp_path):
    """Validate two waves, replay after reload and reject an out-of-protocol value."""
    page, posts = chat
    transfers = []
    page.on(
        "request",
        lambda r: (
            transfers.append(r.url)
            if r.method == "GET" and re.search(r"/api/files/versions/[^/]+$", r.url)
            else None
        ),
    )
    box = page.get_by_role("textbox", name="Ask Solvio")
    files = {
        "dictionary.csv": b"variable,type,missing,coding,min,max,required\nscore,numeric,-77|NR,,0,100,no\narm,binary,,A=control|B=intervention,,,yes\n",
        "intake.csv": b"id,arm,score\np1,control,19\np2,B,NR\np3,A,27\np4,intervention,42",
        "followup.csv": b"arm,id,score\nA,p1,15\nintervention,p2,34\ncontrol,p3,-77",
        "invalid.csv": b"arm,id,score\ncontrol,p1,105\nB,p2,NR",
    }
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Upload library file").set_input_files(
        [dict(name=name, mimeType="text/csv", buffer=buf) for name, buf in files.items()]
    )
    page.get_by_text("4 of 4 uploads confirmed.", exact=False).wait_for()
    page.locator("article").filter(has_text="intake.csv").get_by_role(
        "button", name="Use in chat"
    ).click()
    review = page.get_by_role("region", name="Data preparation")
    audit = page.get_by_role("region", name="Preparation audit")

    def ask(question):
        box.fill(question)
        box.press("Enter")

    try:
        ask("Clean @me/intake.csv using @me/dictionary.csv")
        review.get_by_text("2 labels must be encoded", exact=False).wait_for(timeout=7000)
        assert review.get_by_role("checkbox").count() == 2
        review.get_by_role("button", name="Save cleaned copy").click()
        page.get_by_role("button", name="View preparation audit").click(timeout=7000)
        audit.get_by_text("No violations of the declared rules.").wait_for(timeout=6000)
        with page.expect_download() as report:
            audit.get_by_role("button", name="Download audit JSON").click()
        report.value.save_as(tmp_path / "intake.audit.json")
        record = json.loads((tmp_path / "intake.audit.json").read_text())
        assert {s["field"]: s["sourceRows"] for s in record["steps"]} == {
            "arm": [1, 4],
            "score": [2],
        }
        audit.get_by_role("button", name="Replay and verify").click()
        audit.get_by_text("matched the saved file byte for byte", exact=False).wait_for(
            timeout=6000
        )
        pin = "@me/" + record["output"]["name"] + "#v1"
        page.reload()
        ask("Show the audit trail for " + pin)
        audit.get_by_text("No violations of the declared rules.").wait_for(timeout=7000)
        ask("Reuse that recipe on @me/followup.csv")
        review.get_by_text("Saved recipe", exact=False).wait_for(timeout=6000)
        assert review.get_by_role("checkbox").first.is_disabled()
        review.get_by_role("button", name="Save cleaned copy").click()
        page.get_by_role("button", name="View preparation audit").click(timeout=7000)
        with page.expect_download() as report:
            audit.get_by_role("button", name="Download audit JSON").click()
        report.value.save_as(tmp_path / "followup.audit.json")
        replay = json.loads((tmp_path / "followup.audit.json").read_text())
        assert replay["recipe"] == record["output"]
        assert {s["field"]: s["sourceRows"] for s in replay["steps"]} == {
            "arm": [2, 3],
            "score": [3],
        }
        ask("Apply recipe from " + pin + " to @me/invalid.csv")
        review.get_by_text("1 outside bounds", exact=False).wait_for(timeout=6000)
        assert review.get_by_role("button", name="Save cleaned copy").is_disabled()
        assert not transfers and not posts
    except Exception:
        print(page.locator("body").inner_text()[-1000:])
        raise


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("inline", [True, False])
def test_orthodont_study_releases(isolated_inventory, chat, tmp_path, inline):
    """Controlled early exits on public repeated measurements, with an independent R fit."""
    import shutil
    import subprocess
    from zipfile import ZipFile

    if not shutil.which("Rscript"):
        pytest.skip("Independent reference requires R")
    expected = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
        library(nlme)
        library(sandwich)
        options(digits=16)
        data(Orthodont)
        obs=with(Orthodont,data.frame(participant_id=as.character(Subject),month=12*(age-8),distance))
        people=unique(with(Orthodont,data.frame(participant_id=as.character(Subject),sex=as.integer(Sex=="Male"))))
        people$final_month=72
        write.csv(people,"roster.csv",row.names=FALSE)
        write.csv(obs,"visits.csv",row.names=FALSE)
        people$final_month[1:5]=48
        obs=subset(obs,month<72 | !participant_id %in% people$participant_id[1:5])
        obs$month[obs$month==24]=23
        write.csv(people,"new-roster.csv",row.names=FALSE)
        write.csv(obs,"new-visits.csv",row.names=FALSE)
        write.csv(obs[-2,],"gap-visits.csv",row.names=FALSE)
        d=merge(obs,people)
        fit=lm(distance~month+sex,d)
        v=vcovCL(fit,cluster=~participant_id,type="HC1")
        cat(nobs(fit),coef(fit)[2],coef(fit)[2]+qt(c(.025,.975),26)*sqrt(v[2,2])," ")
        d$month[d$month==23]=24
        target=lm(distance~month+sex,d)
        v=vcovCL(target,cluster=~participant_id,type="HC1")
        cat(nobs(target),coef(target)[2],coef(target)[2]+qt(c(.025,.975),26)*sqrt(v[2,2]))
        """,
        ],
        cwd=tmp_path,
        text=True,
    )
    (tmp_path / "calendar.csv").write_text(
        "table,visit,expected,window,eligible_through\nvisits.csv,month,0|24|48|72,1,final_month\n"
    )

    def source(name, prefix=""):
        return dict(
            name=name, mimeType="text/csv", buffer=(tmp_path / (prefix + name)).read_bytes()
        )

    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")

    def ask(prompt):
        box.fill(prompt)
        box.press("Enter")

    page.get_by_role("button", name="Data library").click()
    names = ["visits.csv", "roster.csv"] if inline else ["visits.csv", "roster.csv", "calendar.csv"]
    page.get_by_label("Upload library file").set_input_files([source(name) for name in names])
    page.get_by_text(f"{len(names)} of {len(names)} uploads confirmed.", exact=False).wait_for()
    page.locator("article").filter(has_text="roster.csv").get_by_role(
        "button", name="Use in chat"
    ).click()
    try:
        ask(
            "Using @me/visits.csv and @me/roster.csv, how does distance change over time after adjusting for sex? Include a report."
        )
        saved = page.get_by_text("Saved in chat · No model call", exact=True)
        saved.first.wait_for(timeout=25000)
        panel = page.get_by_role("region", name="Background study")
        ask(
            "Monitor study releases with visits at months 0, 24, 48 and 72 within 1 month through final_month, alert me on a change of at least 0.0019"
            if inline
            else "Monitor study releases using @me/calendar.csv, alert me on a change of at least 0.00001"
        )
        panel.locator("summary").click(timeout=8000)
        if inline:
            panel.get_by_text("Months 0, 24, 48, 72 ± 1", exact=False).wait_for(timeout=5000)
            page.reload()
            panel.locator("summary").click(timeout=7000)
            panel.get_by_text("Through final_month", exact=False).wait_for(timeout=5000)
        for label, prefix in [("gap", "gap-"), ("revised", "new-")]:
            panel.get_by_label("Release label").fill(label)
            panel.get_by_label("Add release files").set_input_files(
                [source("visits.csv", prefix), source("roster.csv", "new-")]
            )
            if label == "gap":
                page.get_by_text("Missing scheduled visits · 1", exact=False).first.wait_for(
                    timeout=35000
                )
                assert saved.count() == 1
                if not panel.get_by_label("Release label").is_visible():
                    panel.locator("summary").click()
        from playwright.sync_api import expect

        expect(panel.get_by_label("Release label")).to_have_value("", timeout=10000)
        origin = page.url.split("#")[0].rstrip("/")
        page.goto("about:blank")
        for _ in range(100):
            inbox = page.request.get(origin + "/api/notifications").json()
            if any(i.get("release") == "revised" for i in inbox["items"]):
                break
            time.sleep(0.5)
        notice = next(i for i in inbox["items"] if i.get("release") == "revised")
        assert "Change threshold reached" in notice["studyHint"]
        assert "final_month" not in str(inbox) and "0.0019" not in str(inbox)
        page.goto(origin)
        page.get_by_role("button", name=re.compile(r"^Notifications")).click(timeout=7000)
        entry = page.locator(".alert-open").filter(has_text="revised")
        entry.wait_for(timeout=6000)
        hint = (
            "No alert at scheduled visit times" if inline else "Same rules at scheduled visit times"
        )
        assert hint in entry.inner_text()
        entry.click()
        saved.nth(1).wait_for(timeout=10000)
        assert page.locator("#run-" + notice["id"]).is_visible()
        page.reload()
        saved.nth(1).wait_for()
        ask("Which scheduled visits were missed across study releases?")
        history = page.locator("details[data-study-history]")
        checks = history.locator("details[data-visits]")
        checks.locator("p").last.wait_for(timeout=7000)
        text = checks.inner_text()
        assert "1 missing of 103 visits due" in text and "0 missing of 103 visits due" in text
        assert "5 outside follow-up" in text and "27 off target within window" in text
        with page.expect_download() as audit:
            history.get_by_role("button", name="Download history JSON").click()
        records = json.loads(audit.value.path().read_text())
        assert [a["status"] for a in records["attempts"]] == ["failed", "complete"]
        row = records["groups"][0]["entries"][0]
        timing = row["timing"]
        assert row["alert"] and row["alertReview"]["recorded"] == ["threshold"]
        assert row["alertReview"]["scheduled"] == ([] if inline else ["threshold"])
        note = "The alert depends on visit timing" if inline else "The same alert rules hold"
        assert note in row["alertReview"]["timingNote"]
        assert timing["shifted"] == [0, 27]
        assert timing["targets"] == ["0", "24", "48", "72"]
        numeric = []
        for fit in (row, timing["rows"][1]):
            term = fit["term"]
            numeric.extend([fit["n"], term["value"], term["low"], term["high"]])
        assert numeric == pytest.approx(list(map(float, expected.split())), rel=1e-6)
        assert timing["contrast"] == pytest.approx(numeric[5] - numeric[1])
        history.locator("summary").first.click()
        ask("What triggered the release alert?")
        reasons = history.locator("details[data-alerts]")
        reasons.locator("ol").wait_for(timeout=5000)
        assert note in reasons.inner_text()
        assert "The absolute shift reached the selected threshold" in reasons.inner_text()
        history.locator("summary").first.click()
        ask(
            "Would the alert still trigger at scheduled visit times?"
            if inline
            else "Could visit timing explain the shift across study releases?"
        )
        timing_check = history.locator("details[data-timing]")
        timing_check.locator("svg").wait_for(timeout=5000)
        assert note in timing_check.inner_text()
        assert "Shift using scheduled times" in timing_check.inner_text()
        assert "Release · target" in timing_check.inner_text()
        with page.expect_download() as report:
            history.get_by_role("button", name="Download history report").click()
        report.value.save_as(tmp_path / "scheduled-release-history.html")
        html = (tmp_path / "scheduled-release-history.html").read_text()
        assert "0 missing of 103 visits due" in html and "1 missing of 103 visits due" in html
        if inline:
            assert "calendar.csv" not in html and "Through final_month" in html
            for a in records["attempts"]:
                assert a["schedule"]["times"] == ["0", "24", "48", "72"]
                assert a["binding"]["clock"] == "month"
        else:
            assert "calendar.csv" in html
        assert "M01" not in html and len(posts) == 1
        assert "Shift using scheduled times" in html and "Release · target" in html and note in html
        assert html.count("<svg") == 2
        assert "103 visits from 27 participants" in html
        assert "108 visits from 27 participants" in html
        history.locator("summary").first.click()
        ask("Reproduce our release results in R")
        history.get_by_role("button", name="Download R replay without data").wait_for(timeout=7000)
        with page.expect_download() as code:
            history.get_by_role("button", name="Download R replay without data").click()
        with ZipFile(code.value.path()) as archive:
            assert set(archive.namelist()) == {"study.json", "verify.R", "README.txt"}
            manifest = archive.read("study.json")
            assert b"M01" not in manifest
            assert b"sandwich" in archive.read("README.txt")
        with page.expect_download() as private:
            history.get_by_role("button", name="Download private ZIP with study data").click()
        replay = tmp_path / "replay"
        with ZipFile(private.value.path()) as archive:
            assert archive.read("study.json") == manifest
            assert set(archive.namelist()) == {
                "study.json",
                "verify.R",
                "README.txt",
                "inputs/0-1.csv",
                "inputs/0-2.csv",
                "inputs/1-1.csv",
                "inputs/1-2.csv",
            }
            archive.extractall(replay)
        check = subprocess.run(
            ["Rscript", "--vanilla", "verify.R"], cwd=replay, text=True, capture_output=True
        )
        assert check.returncode == 0, check.stderr
        assert "Verified 103 visits from 27 participants" in check.stdout
        assert "Verified 108 visits from 27 participants" in check.stdout
        assert "Verified visit timing sensitivity for revised" in check.stdout
        assert "Verified scheduled-time alert rules for revised" in check.stdout
        assert "Verified recorded alert rules for revised" in check.stdout
        tampered = json.loads(manifest)
        tampered["releases"][0]["alertReview"]["scheduled"] = ["threshold"] if inline else []
        (replay / "study.json").write_text(json.dumps(tampered))
        rejected = subprocess.run(
            ["Rscript", "--vanilla", "verify.R"], cwd=replay, text=True, capture_output=True
        )
        assert rejected.returncode and "Alert decision mismatch" in rejected.stderr
        tampered = json.loads(manifest)
        tampered["releases"][0]["timing"]["rows"][1]["term"]["value"] += 0.01
        (replay / "study.json").write_text(json.dumps(tampered))
        rejected = subprocess.run(
            ["Rscript", "--vanilla", "verify.R"], cwd=replay, text=True, capture_output=True
        )
        assert rejected.returncode and "Reproduction mismatch" in rejected.stderr
        assert "Verified input hashes" in check.stdout and len(posts) == 1
    except Exception:
        print(page.locator("body").inner_text()[-1700:])
        raise


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("mode", ["file", "chat", "followup"])
def test_study_visit_coverage_chat(chat, tmp_path, mode):
    page, posts = chat
    files = {
        "roster.csv": b"id,final_day\nprivate-1,14\nprivate-2,4\nprivate-3,8",
        "visits.csv": b"id,day,score\nprivate-1,0,8\nprivate-1,6,9\nprivate-1,14,7\nprivate-2,0,4\nprivate-3,0,3\nprivate-3,8,5",
        "schedule.csv": b"table,expected,window,eligible_through\nvisits.csv,0|7|14,1,final_day",
    }
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Upload library file").set_input_files(
        [dict(name=name, mimeType="text/csv", buffer=data) for name, data in files.items()]
    )
    page.get_by_text("3 of 3 uploads confirmed.", exact=False).wait_for()
    page.locator("article").filter(has_text="roster.csv").get_by_role(
        "button", name="Use in chat"
    ).click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    goal = "Were any scheduled visits missed in @me/roster.csv and @me/visits.csv"
    clause = "Expect visits on days 0, 7 and 14 within 1 day through final_day"
    box.fill(
        goal + {"file": " using @me/schedule.csv?", "chat": "? " + clause, "followup": "?"}[mode]
    )
    box.press("Enter")
    report = page.get_by_role("region", name="Study validation")
    report.wait_for(timeout=10000)
    if mode == "followup":
        assert "No visit schedule supplied" in report.inner_text()
        # Another upload lands while the researcher is specifying the schedule.
        # The reply must check the displayed versions, not silently move to v2.
        origin = page.url.split("#")[0].rstrip("/")
        inventory = page.request.get(origin + "/api/files").json()
        pin = next(f["versions"][0] for f in inventory["files"] if f["name"] == "visits.csv")
        token = next(c["value"] for c in page.context.cookies() if c["name"] == "solvio_csrf")
        update = page.request.post(
            origin + "/api/files",
            headers={"X-CSRFToken": token},
            multipart={
                "previous": pin["id"],
                "file": {
                    "name": "visits.csv",
                    "mimeType": "text/csv",
                    "buffer": b"id,day,score\nprivate-1,0,2",
                },
            },
        )
        assert update.ok
        box.fill("Days 0, 7 and 14 within 1 day through final_day")
        box.press("Enter")
    if mode != "file":
        report.get_by_text("Schedule from chat", exact=False).wait_for(timeout=8000)
    text = report.inner_text()
    assert "Study checks passed" in text and "0 missing of 6 visits due" in text
    assert "day 7 · 0 missing of 2 · 1 outside follow-up · 2 off target within window" in text
    with page.expect_download() as audit:
        report.get_by_role("button", name="Download study checks").click()
    audit.value.save_as(tmp_path / "visit-coverage.json")
    raw = (tmp_path / "visit-coverage.json").read_text()
    table = json.loads(raw)["tables"][1]
    if mode == "followup":
        assert json.loads(raw)["sources"][1]["id"] == pin["id"]
    if mode != "file":
        assert json.loads(raw)["binding"]["visits"] == "visits.csv"
        assert json.loads(raw)["schedule"]["window"] == "1"
    assert table["coverage"]["eligible_through"] == "final_day"
    assert [s["expected"] for s in table["schedule"]] == [3, 2, 1]
    assert "private-" not in raw and not posts


@pytest.mark.django_db(transaction=True)
def test_study_validation_chat(chat, tmp_path):
    page, posts = chat
    files = {
        "participants.csv": b"id,enrollment_date\nprivate-1,2024-01-01\nprivate-2,2024-02-01",
        "visits.csv": b"id,day,visit_date,total,responders\nprivate-1,0,2023-12-31,4,6\nprivate-1,7,2024-01-08,5,3\nprivate-1,7.0,2024-01-08,6,3",
        "schedule.csv": b"table,visit,expected,left,operator,right\nvisits.csv,day,0|7,responders,<=,total",
    }
    page.get_by_role("button", name="Data library").click()
    page.get_by_label("Upload library file").set_input_files(
        [dict(name=name, mimeType="text/csv", buffer=data) for name, data in files.items()]
    )
    page.get_by_text("3 of 3 uploads confirmed.", exact=False).wait_for()
    page.locator("article").filter(has_text="participants.csv").get_by_role(
        "button", name="Use in chat"
    ).click()
    box = page.get_by_role("textbox", name="Ask Solvio")
    box.fill(
        "Can you validate my study across @me/participants.csv and @me/visits.csv using @me/schedule.csv?"
    )
    box.press("Enter")
    report = page.get_by_role("region", name="Study validation")
    report.wait_for(timeout=10000)
    text = report.inner_text()
    assert "Missing scheduled visits · 2" in text and "Conflicting observations" in text
    assert "Failed visit_date >=" in text and "Failed responders <= total" in text
    with page.expect_download() as audit:
        report.get_by_role("button", name="Download study checks").click()
    audit.value.save_as(tmp_path / "study-checks.json")
    raw = (tmp_path / "study-checks.json").read_text()
    assert not json.loads(raw)["passed"] and "private-" not in raw and not posts
