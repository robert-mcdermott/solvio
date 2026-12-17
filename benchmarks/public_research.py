"""Browser comparisons with independent R calculations. Live literature is opt-in."""

import hashlib
import json
import os
import subprocess
from pathlib import Path
from xml.etree import ElementTree

import pytest

from benchmarks.chat_journey import chat as chat
from benchmarks.chat_journey import django_db_modify_db_settings as django_db_modify_db_settings
from benchmarks.chat_journey import download

OUTPUT = Path("output/playwright/public")
GOAL = (
    "Were ozone levels higher on hotter days? Plot the Spearman correlation between daily high temperature and afternoon ozone "
    "in my CSV, treating NA as missing. Compare with published evidence."
)


@pytest.fixture(scope="module")
def reference():
    OUTPUT.mkdir(exist_ok=True, parents=True)
    subprocess.run(
        ["Rscript", "--vanilla", str(Path(__file__).with_suffix(".R")), str(OUTPUT)], check=True
    )
    return json.loads((OUTPUT / "reference.json").read_text())


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def save(page, name, path):
    text = download(page, name)
    (OUTPUT / path).write_text(text)
    return text


def report(page, name):
    from solvio.investigation_report import render

    html = save(page, "HTML", f"{name}-report.html")
    md = save(page, "Markdown", f"{name}-report.md")
    replay = json.loads(save(page, "Replay JSON", f"{name}-replay.json"))
    assert hashlib.sha256(md.encode()).hexdigest() == replay["sha256"]
    snapshot = replay["snapshot"]
    # Re-rendering also checks that excerpts come from the cited records.
    assert render(snapshot)[0] == md
    investigation = snapshot["rounds"][0]
    assert investigation["sources"]
    for record in investigation["sources"]:
        assert record["url"] in md and record["url"] in html
    assert "https://pubmed.ncbi.nlm.nih.gov/" in md and "## Open questions and limitations" in md
    return html, md, snapshot


@pytest.mark.django_db(transaction=True)
def test_trial(chat, reference):
    page, posts = chat
    page.get_by_label("Ask Solvio").fill(
        "Plot survival by treatment arm for my trial and compare the curves with a log-rank test."
    )
    page.get_by_label("Choose a skill table").set_input_files(OUTPUT / "trial.csv")
    page.get_by_label("Time origin").fill("Randomization")
    page.get_by_label("Event of interest").fill("Death")
    page.get_by_label("Time unit").select_option("days")
    page.get_by_label("Event code").select_option("1")
    page.get_by_label("Right-censored code").select_option("0")
    assert page.get_by_role("checkbox", name="Global log-rank test").is_checked()
    page.get_by_role("checkbox", name="I checked the time origin").check()
    button(page, "Estimate survival").click()
    button(page, "Survival curves").click()
    page.get_by_role("checkbox", name="Show 95% intervals").check()
    result = json.loads(save(page, "Run JSON", "trial-run.json"))
    svg = save(page, "Export SVG", "trial.svg")
    description = ElementTree.fromstring(svg).findtext("{*}desc")
    assert "first time estimated survival reaches 50%" in description
    assert "Number at risk" in svg and "Standard" in svg and "Test" in svg
    assert "SYNTHETIC" not in svg
    for curve, expected in zip(result["curves"], reference["curves"], strict=True):
        assert curve["name"] == expected["name"]
        assert curve["median"] == expected["first"]
        if expected["first"] != expected["midpoint"]:
            note = f"midpoint convention gives {expected['midpoint']} days"
            assert note in description
            page.locator("p").filter(has_text=note).first.wait_for()
        for step, actual in zip(curve["steps"], expected["steps"], strict=True):
            for field in ("risk", "time", "events", "censored"):
                assert step[field] == actual[field]
            assert step["survival"] == pytest.approx(actual["survival"], abs=1e-10)
            if 0 < actual["survival"] < 1:
                for field in ("lower", "upper"):
                    assert step[field] == pytest.approx(actual[field], abs=1e-10)
    test = result["inference"]["logRank"]["result"]
    for key in ("statistic", "p"):
        assert test[key] == pytest.approx(reference[key], abs=1e-10)
    assert not posts


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(os.getenv("SOLVIO_TEST_LIVE_RESEARCH") != "1", reason="live model and PubMed")
def test_air_quality(chat, reference):
    from solvio.catalog import routes

    target = routes()["default"]
    assert target.cloud and target.model == "ergo:cloud"
    page, posts = chat

    def allow(route):
        data = route.request.post_data_json
        if data.get("evidencePlan"):
            assert data["question"] == GOAL
        else:
            assert data["initialTerms"] == ["ground level ozone", "air temperature"]
            assert data["findingRef"]["statistic"] and "attachment" not in data
        posts.append(data)
        route.continue_()

    page.route("**/api/chat", allow)
    page.set_default_timeout(20000)
    box = page.get_by_label("Ask Solvio")
    box.fill(GOAL)
    box.press("Enter")
    page.get_by_label("Planned analysis table").set_input_files(OUTPUT / "air.csv")
    button(page, "Send for planning").click()
    button(page, "Run analysis").click(timeout=45000)
    svg = save(page, "Figure SVG", "air.svg")
    root = ElementTree.fromstring(svg)
    meta = json.loads(root.findtext("{*}metadata"))
    assert "°F" in root.findtext("{*}desc") and "ppb" in root.findtext("{*}desc")
    for field in ("pearson", "spearman"):
        assert meta[field] == pytest.approx(reference[field], abs=1e-10)
    assert meta["missing"] == reference["excluded"]
    assert meta["completePairs"] == reference["complete"]
    assert meta["sha256"] == hashlib.sha256((OUTPUT / "air.csv").read_bytes()).hexdigest()
    button(page, "Save chart and settings").click()
    page.get_by_label("Statistic for comparison").wait_for()
    attachment = posts[0]["attachment"]
    assert [r["value"] for r in attachment["chart"]["rows"]] == pytest.approx(
        [reference["pearson"], reference["spearman"]], abs=1e-10
    )
    assert str(reference["excluded"]) + " missing" in attachment["text"]
    page.reload()
    assert page.get_by_label("Statistic for comparison").input_value() == "1"
    page.get_by_label("Fixed topic").fill("ground level ozone")
    page.get_by_label("Initial search term").fill("air temperature")
    page.get_by_label("Study context for the model").fill(
        "New York, May–September 1973. Daily high temperature (F) and afternoon ozone (ppb) at different sites. Unadjusted association across days."
    )
    page.get_by_label("Search limit").select_option("2")
    button(page, "Review investigation").click()
    button(page, "Approve investigation").click()
    combined = button(page, "Report with goal and analysis summary")
    combined.click(timeout=180000)
    dialog = page.get_by_role("dialog", name="Investigation report")
    dialog.locator(".investigation-data select").first.select_option("figure")
    dialog.locator(".investigation-plot svg").first.wait_for()
    html, md, snapshot = report(page, "air")
    assert len(posts) == 2
    assert "<svg" in html and "Spearman" in html
    assert "Recalculated from 116 complete pairs" in md
    assert snapshot["analyses"][0]["figure"]["kind"] == "scatter"
    investigation = snapshot["rounds"][0]
    assert investigation["analysisOrigin"]["index"] == 1
    assert investigation["searches"]
    for search in investigation["searches"]:
        assert all(term in search["query"] for term in posts[1]["initialTerms"])


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(
    os.getenv("SOLVIO_TEST_LIVE_RESEARCH") != "1", reason="live model and research sources"
)
def test_screening_participation(chat):
    from solvio.catalog import routes
    from solvio.investigation_report import index_sources

    OUTPUT.mkdir(exist_ok=True, parents=True)
    target = routes()["default"]
    assert target.cloud and target.model == "ergo:cloud"
    page, posts = chat
    question = (
        "Investigate whether mailing HPV self-sampling kits increases cervical screening "
        "participation among underscreened women. Compare randomized trials and identify "
        "conflicting findings."
    )

    def allow(route):
        data = route.request.post_data_json
        assert data["question"] == question and data["mode"] == "investigation"
        assert data["orchestrated"] and not data.get("attachment")
        posts.append(data)
        route.continue_()

    page.route("**/api/chat", allow)
    page.get_by_label("Ask Solvio").fill(question)
    page.get_by_label("Ask Solvio").press("Enter")
    approve = button(page, "Approve investigation")
    approve.wait_for(timeout=45000)
    assert len(posts) == 1
    assert "hpv" in page.locator(".search-review").inner_text().lower()
    approve.click()
    button(page, "Investigation report").click(timeout=180000)
    page.get_by_role("dialog", name="Investigation report").wait_for()
    _, md, snapshot = report(page, "screening")
    investigation = snapshot["rounds"][0]
    assert len(investigation["searches"]) >= 2
    assert len(investigation["sources"]) >= 2
    assert "## Supporting passages" in md and "[Passages](#p1)" in md
    # At least one primary trial must make it into the checked findings.
    # A review or a pilot alone cannot answer the comparison question.
    evidence = md.split("### Published evidence", 1)[1].split("\n##", 1)[0]
    _, mapping = index_sources(snapshot["rounds"])
    assert any(
        record["key"] in {"PMID 38015219", "PMID 35313763"}
        and f"[E{mapping[0][i]}](#e{mapping[0][i]})" in evidence
        for i, record in enumerate(investigation["sources"], 1)
    ), evidence


@pytest.mark.django_db(transaction=True)
def test_table_first(chat, reference):
    page, posts = chat
    plans = []
    page.route("**/api/analysis/plan", lambda r: (plans.append(True), r.abort()))

    def upload(name):
        button(page, "Tools").click()
        button(page, "Data").click()
        page.get_by_label("Choose file", exact=True).set_input_files(OUTPUT / name)
        return page.get_by_role("region", name="Table review").inner_text()

    sleep = upload("sleep.csv")
    assert "Repeated values in ID" in sleep and "Compare extra" not in sleep
    page.get_by_label("Ask about this table").fill("Compare extra by group")
    button(page, "Ask model to plan").click()
    assert page.get_by_label("Label for c3", exact=True).input_value() == ""
    button(page, "Keep in browser").click()
    button(page, "Close analysis").click()
    trial = upload("trial.csv")
    assert "Review survival analysis" in trial and "protein" not in trial.lower()
    page.get_by_label("Ask about this table").fill("Can you analyze this?")
    page.get_by_label("Ask about this table").press("Enter")
    page.get_by_label("Time origin").wait_for()
    button(page, "Close analysis").click()
    upload("air-full.csv")
    page.get_by_label("Primary measurement").select_option("3")
    page.get_by_label("Second measurement").select_option("0")
    air = page.get_by_role("region", name="Table review").inner_text()
    assert "116 of 153 complete pairs" in air
    page.locator(".dataset-body").screenshot(path=OUTPUT / "air-guide.png")
    page.get_by_role("button", name="Summarize and plot both measurements").click()
    page.get_by_text("I reviewed all steps", exact=False).click()
    button(page, "Run 3 steps").click()
    button(page, "Save chart and settings").click()
    page.locator(".chat-figure").first.wait_for()
    assert len(posts) == 1 and not plans
    result = posts[0]["attachment"]
    assert result["run"]["settings"]["kind"] == "workflow"
    assert len(result["figure"]["pairs"]) == reference["complete"]
    assert [r["value"] for r in result["chart"]["rows"]] == pytest.approx(
        [reference["pearson"], reference["spearman"]], abs=1e-10
    )
    box = page.get_by_label("Ask Solvio")
    box.fill("Prepare a report with methods and figures from my latest result.")
    page.get_by_title("Preview report from saved results").wait_for()
    box.press("Enter")
    page.get_by_role("region", name="Report preview").locator(".investigation-plot svg").wait_for()
    html = save(page, "HTML", "air-local-report.html")
    assert "Recalculated from 116 complete pairs" in html and "<svg" in html
    assert not plans and len(posts) == 1


@pytest.mark.django_db(transaction=True)
def test_file_then_literature_question(chat, reference):
    page, posts = chat
    button(page, "Tools").click()
    button(page, "Data").click()
    page.get_by_label("Choose file", exact=True).set_input_files(OUTPUT / "air.csv")
    box = page.get_by_label("Ask about this table")
    goal = (
        "Plot ozone against temperature and treat NA as missing. Compare with published evidence."
    )
    box.fill(goal)
    box.press("Enter")
    button(page, "Remove evidence step").wait_for()
    assert not posts
    button(page, "Run analysis").click()
    button(page, "Save chart and settings").click()
    page.get_by_label("Statistic for comparison").wait_for()
    assert len(posts) == 1 and posts[0]["evidencePlan"] and posts[0]["question"] == goal
    assert len(posts[0]["attachment"]["figure"]["pairs"]) == reference["complete"]
    page.reload()
    page.get_by_label("Statistic for comparison").wait_for()
    assert len(posts) == 1
