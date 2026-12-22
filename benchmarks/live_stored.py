"""Explicit opt-in only. Drive two public-data investigations through an empty chat."""

import csv
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from benchmarks.chat_journey import chat as chat
from benchmarks.chat_journey import django_db_modify_db_settings as django_db_modify_db_settings
from benchmarks.chat_journey import isolated_inventory as isolated_inventory
from solvio.catalog import routes
from solvio.management.commands.replay_investigation import verified_replay
from solvio.meter import Meter

MODEL = "claude-haiku-5-5"
CASES = {
    "births": (
        "Does smoking increase the odds of low birth weight after accounting for maternal age?",
        "How does this compare with published studies? Investigate disagreements and include an integrated report.",
        ["smoking", "low birth weight"],
        "3212ce6a4a8ba04aca893e2706090db590a3dbb8c6a6e4a68ae72cf9c92fe7de",
    ),
    "air": (
        "How much does ozone change with temperature after adjusting for wind speed?",
        "Is this consistent with published research? Include a report and discuss limitations.",
        ["temperature", "ozone"],
        "66171cccca82423b4787a0251721ca8aad031dbf4b1aadd9af6bc82747ec2cd5",
    ),
}


@pytest.mark.skipif(
    os.getenv("SOLVIO_LIVE_STORED") != "1", reason="uses live PubMed, Podman and paid Anthropic"
)
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["live"], indirect=True)
@pytest.mark.parametrize("name", CASES)
def test_public_model(isolated_inventory, chat, settings, monkeypatch, tmp_path, name):
    question, comparison, terms, sha = CASES[name]
    folder = Path(os.environ["SOLVIO_CHAT_OUTPUT"]) / name
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    subprocess.run(
        ["Rscript", "--vanilla", str(Path(__file__).with_name("stored_public.R")), str(tmp_path)],
        check=True,
        env={"PATH": os.environ["PATH"]},
    )
    source = tmp_path / (name + ".csv")
    assert hashlib.sha256(source.read_bytes()).hexdigest() == sha
    settings.API_KEY = os.environ["ANTHROPIC_API_KEY"]
    target = routes()["default"]
    assert settings.CLOUD_ONLY and target.cloud and bool(target.api_key)
    assert (target.provider, target.base_url, target.model) == (
        "anthropic",
        "https://api.anthropic.com/v1",
        MODEL,
    )
    page, posts = chat
    models = []
    observe = Meter.observe

    def meter(self, event):
        if event.get("type") == "message_start":
            models.append(event["message"]["model"])
            (folder / "models.json").write_text(json.dumps(models))
            print("API", models[-1], self.entry["stage"], flush=True)
        return observe(self, event)

    monkeypatch.setattr(Meter, "observe", meter)

    def permit(route):
        data = route.request.post_data_json
        posts.append(data)
        if (
            len(posts) == 1
            and data.get("attachment", {}).get("storedPlan")
            and data.get("mode") == "chat"
        ):
            return route.continue_()
        if (
            len(posts) == 2
            and data.get("findingRef", {}).get("stored")
            and "attachment" not in data
            and data.get("route") == "default"
            and data.get("initialTerms") == terms
            and data["question"] == comparison
            and data["discovery"] == dict(priority="conflicts", limit=3, review=False)
        ):
            return route.continue_()
        return route.abort()

    page.route("**/api/chat", permit)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    box = page.get_by_role("textbox", name="Ask Solvio")
    try:
        button("Data library").click()
        page.get_by_label("Upload library file").set_input_files(source)
        page.get_by_role("button", name=re.compile("^(Use|Reference) in chat$")).click(
            timeout=25000
        )
        mention = box.input_value().strip()
        assert mention == "@me/" + source.name
        box.fill(mention + " " + question)
        box.press("Enter")
        button("Run from storage").click()
        page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for(timeout=45000)
        assert not models and len(posts) == 1
        result = posts[0]["attachment"]
        plan = result["storedPlan"]
        assert plan["sha256"] == sha
        assert plan["field"] == terms[1].replace(" ", "_")
        assert plan["predictors"] == [
            terms[0],
            "maternal_age" if name == "births" else "wind_speed",
        ]
        assert plan.get("family") == ("logistic" if name == "births" else None)
        fit = result["storedFit"]
        if name == "births":
            assert fit["investigation"]["diagnostics"]["events"] == 59
            assert fit["investigation"]["coding"] == [
                dict(field="smoking", reference="0", comparison="1")
            ]
        (folder / "fit.json").write_text(json.dumps(result, indent=2))
        with (tmp_path / (name + "-reference.csv")).open() as f:
            expected = next(csv.DictReader(f))
        for key in ("used", "missing"):
            assert fit[key] == int(expected[key])
        for key in ("value", "low", "high"):
            assert fit["terms"][0][key] == pytest.approx(float(expected[key]), rel=1e-5)
        print("R matched", fit["terms"][0], flush=True)
        box.fill(comparison)
        box.press("Enter")
        approve = button("Approve investigation")
        approve.wait_for(timeout=20000)
        assert not models and len(posts) == 2
        print("Approving", terms, flush=True)
        with page.expect_response("**/api/runs/*/report?analysis=*", timeout=480000) as saved:
            approve.click()
        assert saved.value.ok
        report = saved.value.json()
        path = folder / "replay.json"
        path.write_text(json.dumps(report["replay"], indent=2))
        (folder / "report.md").write_text(report["markdown"])
        assert verified_replay(path) == report
        turn = report["replay"]["snapshot"]["rounds"][0]
        assert turn["sources"] and all(s["kind"] == "PubMed" for s in turn["sources"])
        assert all(step["terms"][:2] == terms for step in turn["plan"]["steps"])
        assert 1 <= len(turn["plan"]["steps"]) <= 3
        assert models and set(models) == {MODEL}
        assert report["replay"]["snapshot"]["analyses"][0]["storedFit"]["terms"] == fit["terms"]
        with page.expect_download() as exported:
            button("HTML").last.click()
        exported.value.save_as(folder / "report.html")
        html = (folder / "report.html").read_text()
        assert "with 95% confidence intervals" in html and "PMID" in html
        check_passages(turn)
        print(len(turn["sources"]), "papers", turn["plan"]["stopReason"], flush=True)
    except Exception:
        (folder / "failure.txt").write_text(page.locator("body").inner_text()[-4000:])
        (folder / "requests.json").write_text(json.dumps(posts, indent=2))
        raise


def check_passages(turn):
    supported = [
        check
        for assessment in turn["assessments"]
        for check in assessment["checks"]
        if check["verdict"] == "support"
    ]
    assert supported, "No literature claim passed citation review"
    for check in supported:
        assert 1 <= check["source"] <= len(turn["sources"])
        excerpt = turn["sources"][check["source"] - 1]["excerpt"]
        parts = check.get("passages") or [check["quote"]]
        assert " […] ".join(parts) == check["quote"]
        assert all(part and part in excerpt for part in parts)


@pytest.mark.skipif(not os.getenv("SOLVIO_REPLAY_STORED"), reason="requires saved public reports")
@pytest.mark.parametrize("name", CASES)
def test_replay_public_report(name):
    folder = Path(os.environ["SOLVIO_REPLAY_STORED"]) / name
    report = verified_replay(folder / "replay.json")
    assert report["markdown"] == (folder / "report.md").read_text()
    assert set(json.loads((folder / "models.json").read_text())) == {MODEL}
    check_passages(report["replay"]["snapshot"]["rounds"][0])
