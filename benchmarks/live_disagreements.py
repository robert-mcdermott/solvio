"""Opt-in paid check from a public CSV through actual retrieval and report replay."""

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

from benchmarks.chat_journey import chat as chat
from benchmarks.chat_journey import django_db_modify_db_settings as django_db_modify_db_settings
from benchmarks.chat_journey import download
from solvio.access import Attachment
from solvio.catalog import routes
from solvio.management.commands.replay_investigation import verified_replay
from solvio.meter import Meter

MODEL = "claude-haiku-5-5"

QUESTIONS = {
    "mortality": (
        "Fit a Cox model for obesity in my CSV.",
        "Compare our result with published studies on obesity and mortality. "
        "Our cohort included adults with fatty liver disease. We defined obesity as BMI ≥30 kg/m2. "
        "Investigate disagreements and test possible explanations.",
        ["obesity", "mortality"],
    ),
    "births": (
        "Regress low birth weight on smoking adjusting for age.",
        "Does our result agree with published studies on smoking and low birth weight? "
        "We measured smoking during pregnancy. Investigate conflicting evidence.",
        ["smoking", "low birth weight"],
    ),
    "heart": (
        "Regress disease on pulse adjusting for age and sex, then validate on a second cohort.",
        "Compare our result with published studies on maximum heart rate and coronary artery disease. "
        "Investigate disagreements across our two cohorts.",
        ["maximum heart rate", "coronary artery disease"],
    ),
}


def public_data(name, root):
    if name == "heart":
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
                root,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            env={"PATH": os.environ["PATH"]},
        )
        return root / "heart" / "train.csv"
    case = (
        """
    library(survival)
    d<-subset(nafld1,id==case.id & !is.na(bmi))
    x<-data.frame(id=seq_len(nrow(d)),weeks=ceiling(d$futime/7),status=d$status,
        obesity=as.integer(d$bmi>=30),age=d$age,sex=d$male)
    stopifnot(nrow(x)==2989,sum(x$status)==297)
    """
        if name == "mortality"
        else """
    d<-MASS::birthwt
    x<-data.frame(low_birth_weight=d$low,smoking=d$smoke,age=d$age)
    stopifnot(nrow(x)==189)
    """
    )
    path = root / (name + ".csv")
    path.write_bytes(
        subprocess.check_output(
            ["Rscript", "--vanilla", "-e", case + "\nwrite.csv(x,row.names=FALSE)"],
            env={"PATH": os.environ["PATH"]},
        )
    )
    return path


def verify_fit(name, source, fig):
    """Fit the uploaded bytes independently, including the held-out predictions."""
    script = """
    args <- commandArgs(trailingOnly=TRUE)
    d <- read.csv(args[2])
    if (args[1]=="mortality") {
        library(survival)
        f <- coxph(Surv(weeks,status)~obesity,d,ties="efron")
        i <- 1
        stopifnot(cox.zph(f)$table[1,"p"] < .05)
    } else {
        formula <- if(args[1]=="births") low_birth_weight~smoking+age else disease~pulse+age+sex
        f <- glm(formula, data=d, family=binomial)
        i <- 2
    }
    options(digits=16)
    cat(exp(coef(f)[i] + c(0, qnorm(c(.025, .975)))*sqrt(vcov(f)[i,i])))
    if(args[1]=="heart"){
        v <- na.omit(read.csv(file.path(dirname(args[2]),"calibration.csv")))
        cat(" ", nrow(v), mean(v$disease), mean(predict(f,v,type="response")))
    }
    """
    expected = subprocess.check_output(
        ["Rscript", "--vanilla", "-e", script, name, source], env={"PATH": os.environ["PATH"]}
    )
    if name == "mortality":
        term = fig["hazards"][0]["terms"][0]
        estimate = term["hr"]
    else:
        term = fig["intervals"][0]
        estimate = term["estimate"]
    values = [estimate, term["lower"], term["upper"]]
    if name == "heart":
        ext = fig["external"]
        values.extend([ext["n"], ext["observed"], ext["predicted"]])
        assert ext["n"] == 293 and fig["n"] == 303
    assert values == pytest.approx(list(map(float, expected.split())), abs=1e-6)
    return estimate


def audit(folder):
    """Summarize observed coverage after verification, without exporting rows or abstracts."""
    report = verified_replay(folder / "replay.json")
    assert (folder / "report.md").read_text() == report["markdown"]
    turn = report["replay"]["snapshot"]["rounds"][0]
    name = folder.name
    _, question, terms = QUESTIONS[name]
    assert turn["question"] == question
    ref = turn["analysisOrigin"]["estimateRef"]
    assert ref["publicTerms"] == terms
    saved = json.loads((folder / "fit.json").read_bytes())
    figure = Attachment.model_validate(saved).figure.model_dump(exclude_unset=True)
    expected = hashlib.sha256(
        json.dumps(figure, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    assert ref["quantitative"]["digest"] == expected
    models = json.loads((folder / "models.json").read_bytes())
    assert models and set(models) == {MODEL}
    pmids = [s["key"].removeprefix("PMID ") for s in turn["sources"] if s["kind"] == "PubMed"]
    searches = [s for s in turn["searches"] if s["kind"] == "PubMed"]
    assert pmids and all(p.isdigit() for p in pmids)
    assert 1 <= len(searches) <= 3 and all(not s.get("failure") for s in turn["searches"])
    assert all("https://pubmed.ncbi.nlm.nih.gov/" + p + "/" in report["markdown"] for p in pmids)
    return {
        "case": name,
        "started": searches[0]["time"],
        "snapshot_sha256": report["replay"]["sha256"],
        "screening_model": MODEL,
        "responses": len(models),
        "pubmed_hits": [s["count"] for s in searches],
        "screened_by_search": [s.get("abstractScreen", {}).get("screened", 0) for s in searches],
        "retained_pmids": pmids,
        "local_supplement": (folder / "checks.txt").exists(),
    }


@pytest.mark.skipif(
    os.getenv("SOLVIO_LIVE_DISAGREEMENTS") != "1", reason="requires live PubMed and paid inference"
)
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("chat", ["live"], indirect=True)
@pytest.mark.parametrize("name", QUESTIONS)
def test_complete_investigation(chat, settings, monkeypatch, tmp_path, name):
    settings.API_KEY = os.environ["ANTHROPIC_API_KEY"]
    target = routes()["default"]
    assert settings.CLOUD_ONLY and target.cloud and bool(target.api_key)
    assert (target.provider, target.base_url, target.model) == (
        "anthropic",
        "https://api.anthropic.com/v1",
        MODEL,
    )
    question, comparison, terms = QUESTIONS[name]
    folder = Path(os.environ["SOLVIO_CHAT_OUTPUT"]) / name
    folder.mkdir(parents=True, mode=0o700, exist_ok=False)
    source = public_data(name, tmp_path)
    page, posts = chat
    box = page.get_by_role("textbox", name="Ask Solvio")
    models = []
    observe = Meter.observe

    def meter(self, event):
        if event.get("type") == "message_start":
            models.append(event["message"]["model"])
            print(name, models[-1], self.entry["stage"], flush=True)
            (folder / "models.json").write_text(json.dumps(models))
        return observe(self, event)

    monkeypatch.setattr(Meter, "observe", meter)
    if name == "mortality":
        box.fill(question)
        page.get_by_label("Choose a skill table").set_input_files(source)
        page.get_by_label("Time origin", exact=True).fill("Index date")
        page.get_by_label("Event of interest", exact=True).fill("Mortality")
        for label, value in [
            ("Time unit", "weeks"),
            ("Event code", "1"),
            ("Right-censored code", "0"),
        ]:
            page.get_by_role("combobox", name=label, exact=True).select_option(value)
        page.get_by_role("checkbox", name="I checked the time origin").check()
        for label in ("Estimate survival", "Survival curves", "Save chart and settings"):
            page.get_by_role("button", name=label, exact=True).click()
        page.get_by_role("button", name="Reproduce analysis").wait_for()
    else:
        with page.expect_file_chooser() as picker:
            page.get_by_role("button", name="Attach a public", exact=False).click()
        picker.value.set_files(source)
        goal = page.get_by_role("textbox", name="Ask about this table")
        goal.fill(question)
        goal.press("Enter")
        if name == "heart":
            page.get_by_label("Validation table").set_input_files(
                source.with_name("calibration.csv")
            )
        page.get_by_text("Saved in chat · No model call", exact=True).first.wait_for()
    assert len(posts) == 1 and not models
    saved = posts[0]["attachment"]
    (folder / "fit.json").write_text(json.dumps(saved))
    assert saved["run"]["input"] == hashlib.sha256(source.read_bytes()).hexdigest()
    value = verify_fit(name, source, saved["figure"])
    print(name, "saved", value, flush=True)

    def allow(route):
        body = route.request.post_data_json
        posts.append(body)
        if (
            len(posts) == 2
            and body.get("question") == comparison
            and body.get("route") == "default"
            and (body.get("findingRef") or {}).get("quantitative")
            and body.get("initialTerms") == terms
            and (body.get("discovery") or {}).get("limit") == 3
            and not body.get("attachment")
        ):
            return route.continue_()
        return route.abort()

    page.route("**/api/chat", allow)
    box.fill(comparison)
    box.press("Enter")
    try:
        button = page.get_by_role("button", name="Integrated research report", exact=True)
        for i in range(400):
            page.wait_for_timeout(750)
            if button.is_visible():
                break
            if i % 12 == 0:
                (folder / "progress.txt").write_text(page.locator("body").inner_text()[-3000:])
            if i > 8 and len(posts) != 2:
                pytest.fail("Investigation did not start")
        probe = page.get_by_role("heading", name="How sensitive is this result to adjustment?")
        if probe.is_visible():
            supplement = download(page, "Download sensitivity checks")
            (folder / "checks.txt").write_text(supplement)
            assert name == "mortality" and "Refit · 0.94839" in supplement
            assert "interval includes 1" in supplement and "Time dependence flagged" in supplement
        button.click(timeout=10000)
        with page.expect_download() as event:
            page.get_by_role("button", name="Replay JSON", exact=True).click()
        path = folder / "replay.json"
        event.value.save_as(path)
        report = verified_replay(path)
        (folder / "report.md").write_text(report["markdown"])
        turn = report["replay"]["snapshot"]["rounds"][0]
        print(
            name,
            "searches",
            len(turn["searches"]),
            "records",
            len(turn["sources"]),
            "calls",
            len(models),
            flush=True,
        )
        coverage = audit(folder)
        (folder / "coverage.json").write_text(json.dumps(coverage, indent=2) + "\n")
        assert len(posts) == 2
        assert "Saved analysis" in report["markdown"]
        if "### An adjustment to investigate" in report["markdown"]:
            assert (folder / "checks.txt").exists()
        if name == "heart" and coverage["pubmed_hits"][1:2] == [0]:
            assert any(
                s.get("focus") == "Study methods · reported intervals" for s in turn["searches"]
            )
        if name == "mortality":
            if {"33566870", "23280227"}.issubset(coverage["retained_pmids"]):
                assert "Why results can appear to disagree" in report["markdown"]
            assert "Review the proportional hazards" in report["markdown"]
            assert "Challenges the direction provisionally" not in report["markdown"]
            assert "Supports the direction provisionally" not in report["markdown"]
    finally:
        (folder / "final.txt").write_text(page.locator("body").inner_text()[-7000:])
