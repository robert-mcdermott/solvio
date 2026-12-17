"""Public matched RNA–protein measurements, two browser analyses and one report."""

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

from benchmarks.chat_journey import chat as chat
from benchmarks.chat_journey import django_db_modify_db_settings as django_db_modify_db_settings
from benchmarks.chat_journey import download
from benchmarks.public_research import button

OUTPUT = Path("output/playwright/paired")
SOURCE = OUTPUT / "breast.TCGA.rda"
DIGEST = "0812db063ceee018470b59249a27289e8231909b9ec858c9b3e8fc9ead67af48"
LIVE = os.getenv("SOLVIO_TEST_LIVE_RESEARCH") == "1"


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(not SOURCE.exists(), reason="download the public mixOmics data first")
def test_paired_report(chat, monkeypatch):
    from solvio.catalog import routes
    from solvio.management.commands.replay_investigation import verified_replay

    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == DIGEST
    subprocess.run(
        ["Rscript", "--vanilla", str(Path(__file__).with_suffix(".R")), str(OUTPUT)], check=True
    )
    reference = json.loads((OUTPUT / "reference.json").read_text())
    page, posts = chat
    page.set_default_timeout(15000)
    if LIVE:
        target = routes()["default"]
        assert target.cloud and target.model == "ergo:cloud"
    else:

        async def columns(prompt, payload, planner, *args):
            assert planner.id == "plan_browser"
            return '{"operation":"scatter","x":"c1","y":"c2","missing":"blank"}'

        monkeypatch.setattr("solvio.analysis_plans.request_plan", columns)

    def ask(question):
        box = page.get_by_label("Ask Solvio")
        box.fill(question)
        if "report" in question:
            page.get_by_title("Preview report from saved results").wait_for()
        if question.startswith("Investigate"):
            page.get_by_text("Auto investigation ·", exact=False).first.wait_for()
        if question.startswith("Plot"):
            button(page, "Preview plan").wait_for()
        page.locator(".composer button.send").click()

    for i, (name, ref) in enumerate(reference.items()):
        ask(
            f"Plot the correlation between {ref['x']} mRNA and {ref['y']} protein in my CSV, then compare with published studies."
        )
        page.get_by_label("Planned analysis table").set_input_files(OUTPUT / f"{name}.csv")
        button(page, "Send for planning").click()
        button(page, "Run analysis").click(timeout=45000)
        button(page, "Save chart and settings").click()
        page.locator(".chat-figure").nth(i).wait_for()
        assert len(posts) == i + 1
        saved = posts[i]["attachment"]
        assert len(saved["figure"]["pairs"]) == ref["n"]
        assert [row["value"] for row in saved["chart"]["rows"]] == pytest.approx(
            [ref["pearson"], ref["spearman"]], abs=1e-10
        )
        page.reload()
        page.locator(".chat-figure").nth(i).wait_for()
    if LIVE:
        question = (
            "Investigate how proliferation markers are evaluated across breast cancer subtypes. "
            "Compare published cohort studies and identify conflicting findings."
        )

        def allow(route):
            data = route.request.post_data_json
            assert data["question"] == question and data["mode"] == "investigation"
            assert data["orchestrated"] and not data.get("attachment")
            posts.append(data)
            route.continue_()

        page.route("**/api/chat", allow)
        ask(question)
        button(page, "Approve investigation").click(timeout=45000)
        button(page, "Investigation report").wait_for(timeout=180000)
    prefix = "cited" if LIVE else "paired"
    ask(
        "Prepare a "
        + ("cited " if LIVE else "")
        + "research report with methods and figures from both saved analyses."
    )
    preview = page.get_by_role("region", name="Report preview")
    preview.locator(".investigation-plot svg").nth(1).wait_for()
    for format, ext in [("HTML", "html"), ("Markdown", "md"), ("Replay JSON", "json")]:
        (OUTPUT / f"{prefix}.{ext}").write_text(download(page, format))
    replay = verified_replay(OUTPUT / f"{prefix}.json")
    md = (OUTPUT / f"{prefix}.md").read_text()
    assert replay["markdown"] == md
    assert len(replay["replay"]["snapshot"]["analyses"]) == 2
    assert md.count("Recalculated from 150 complete pairs") == 2
    assert len(posts) == 2 + int(LIVE)
    if LIVE:
        assert "## Supporting passages" in md and "https://pubmed.ncbi.nlm.nih.gov/" in md
    page.context.set_offline(True)
    page = page.context.new_page()
    page.goto((OUTPUT / f"{prefix}.html").resolve().as_uri())
    assert page.locator(".investigation-plot svg").count() == 2
    assert page.locator("script").count() == 0
    assert all(page.get_by_text(ref["x"], exact=False).count() for ref in reference.values())
    page.locator(".investigation-plot").first.screenshot(path=OUTPUT / f"{prefix}.png")
