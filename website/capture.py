"""Named scenes for documentation. Never accept a server URL or existing browser profile."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE = ROOT / "output/website-captures"
SIZES = {"desktop": (1340, 990)}
SCENES = {
    "curves": (
        "chat-analysis",
        "Three dose–response curves with the fitted IC50 of each compound, under a label that says the checks passed.",
        "Claude Sonnet 5.5 wrote the program for this question. The label says what was checked and that no person has reviewed the code. The data are made up.",
    ),
    "approve": (
        "chat-analysis",
        "The approval card shows the question, the file that will be sent, the limits and the choice to check the answer.",
        "Nothing runs until you approve it. Choose one analysis or several steps, and pick a second model for the check if you like.",
    ),
    "workbook": (
        "chat-analysis",
        "An Excel workbook attached to a chat, with three of its sheets listed as tables and two named as not read.",
        "Solvio reads each visible sheet in your browser and names whatever it left out, here a page of text and a hidden sheet. The trial is made up.",
    ),
    "wholepaper": (
        "search",
        "An answer about exercise and fatigue beside a paper, with the table row that one of its citations rests on highlighted.",
        "Claude Sonnet 5.5 read three open papers whole and used the abstracts of three others. The citation opens the row in the paper of Hiensch and colleagues (Nature Medicine 2024, CC BY 4.0).",
    ),
    "papertable": (
        "search",
        "A table of eight papers on exercise and fatigue in breast cancer, with columns for the design, the people, the exercise and the result.",
        "Claude Sonnet 5.5 chose the columns and filled in the table. Select a value to see the passage behind it, and mark it once you have checked it.",
    ),
    "ownpaper": (
        "data-library",
        "A page of a PDF beside an answer about it, with the passage behind a citation outlined on the page.",
        "Claude Sonnet 5.5 answered from the whole PDF. A citation opens the page and outlines the passage. The paper is made up.",
    ),
    "datasets": (
        "search",
        "A question about BAP1 mutations in kidney cancer, with a list of public studies, their groups and how well each one fits.",
        "Solvio counted the groups in each study’s own records. Open a study to read more, and save it to your Files to ask about it.",
    ),
    "samples": (
        "chat-analysis",
        "A card proposes two groups of kidney tumors, 42 with a BAP1 mutation and 384 without one, and lists what was left out.",
        "Claude Sonnet 5.5 proposed the rules, and a program applied them to every sample. Nothing runs until you confirm the groups.",
    ),
    "publicstudy": (
        "chat-analysis",
        "Survival curves of patients with and without a BAP1 mutation in their kidney tumor, with the hazard ratio.",
        "Claude Sonnet 5.5 wrote the program. The data are public and come from TCGA (Nature 2013) through cBioPortal.",
    ),
    "papervalue": (
        "generated-analysis",
        "A research task takes 20 meters as the smallest change that matters from a published paper and uses it in its analysis.",
        "Claude Haiku 5.5 looked up the value in open papers, and its program used it on a made-up file. The link opens the sentence in the paper.",
    ),
    "trial": (
        "chat-analysis",
        "Pain fell about 2 points more in the active arm of a synthetic trial, with a figure of every patient’s change.",
        "Claude Sonnet 5.5 joined two sheets that write patient numbers differently and listed the rows it left out. The data were made with a difference of about 2 points.",
    ),
    "workers": (
        "chat-analysis",
        "The Tools menu lists two workers. One is ready and the other is not connected.",
        "See whether a server can run your question before you ask. The list updates while it is open.",
    ),
    "fleet": (
        "workers",
        "The Workers page lists three workers. One is ready, one is being set up and one is not connected.",
        "Administrators see every worker here, and add one with the button at the bottom. These workers are examples.",
    ),
    "addworker": (
        "workers",
        "The form for a new worker asks for its name, how it reaches Solvio, its SSH login and what it runs.",
        "This worker connects over SSH, for a Solvio that runs on your own computer. The name and login are examples.",
    ),
    "workercommand": (
        "workers",
        "Three steps to set up the new worker, with one command to copy and a line that says Solvio is waiting for it.",
        "The code in the command works once. This one is an example. The page follows the setup until the worker is ready.",
    ),
    "checks": (
        "chat-analysis",
        "The list of checks on the trial answer, and a table comparing its estimates with a second program.",
        "The model looked at its figure. Solvio then ran the program again, removed half of the rows, shuffled the outcome and compared the estimates with a second program.",
    ),
    "task": (
        "chat-analysis",
        "A research task on a synthetic trial with a finding for each of its three steps. The last is marked checks failed.",
        "Each step says what it found and whether its checks passed. Here a second program gave slightly different numbers for the third step, and the report says so.",
    ),
    "together": (
        "chat-analysis",
        "A research task on a synthetic trial while it runs. One step shows its finding and two others are still running.",
        "Steps that don’t need each other run at the same time. A finding appears as soon as its step ends, before the report weighs them together.",
    ),
    "report": (
        "chat-analysis",
        "The report on a synthetic trial opens with a short answer, its certainty and a chart of the main estimates.",
        "The report opens with a plain answer and says how certain it is. Solvio draws the chart from the saved results. Download it all as Word or PDF.",
    ),
    "lookup": (
        "chat-analysis",
        "A research task on synthetic skin proteins, with the six names that its last step looked up in UniProt.",
        "After the comparison, a step reads what the six proteins normally do. UniProt received only their names.",
    ),
    "counted": (
        "generated-analysis",
        "A table in a research report. The south region has p = 0.022, or 0.41 after correction, and doesn’t hold up.",
        "The drug does nothing in these made-up data. One region looked promising by chance, and the report says that it doesn’t hold up.",
    ),
    "repeated": (
        "chat-analysis",
        "A report says that behavioural support also helped people quit smoking in a second synthetic study, with both results side by side.",
        "The plan was fixed before the new result was known. A rule gives the verdict, not a model. Both studies are made up.",
    ),
    "record": (
        "chat-analysis",
        "The study record of a project lists three answers about support for quitting smoking, one of which was repeated on new data.",
        "The record gathers what you asked in a project, how certain each answer is and how many questions you have tested.",
    ),
    "noticed": (
        "generated-analysis",
        "A report on a synthetic trial notes four ages of 999, and results that are missing more often in one group.",
        "Solvio looked at the file before anything was planned. It found a code for a missing age, and that far more people in one group had no result.",
    ),
    "method": (
        "chat-analysis",
        "A saved dose–response method gives new IC50 estimates for a repeat experiment without a model.",
        "The program from the first experiment runs unchanged on a second file. No model receives anything.",
    ),
    "genes": (
        "generated-analysis",
        "Volcano plot of 8,441 genes from six synthetic donors, with 80 genes higher and 65 lower after interferon.",
        "The program used Solvio’s tested method for sequencing counts, with edgeR and an adjustment for donor. The counts are simulated.",
    ),
    "cells": (
        "accuracy",
        "A warning above an answer about blood cells says that one program found seven groups and a second found four.",
        "The simulated table holds six cell types. One program found seven groups and a second found four, so the answer carries a warning and a failed label.",
    ),
    "filespage": (
        "data-library",
        "The Files page of a lab, with folders, tables, a single-cell file and the space in use.",
        "Everyone in the lab can use these files, and owners and editors can add more. All of them are made up.",
    ),
    "bigupload": (
        "data-library",
        "A file of 1.1 GiB is partly uploaded, with a button to pause it.",
        "Large files go up in the background while you work. After a lost connection or a restart, the upload goes on from where it stopped.",
    ),
    "cellfile": (
        "chat-analysis",
        "The details of a single-cell file list 32,142 cells from 24 donors, with the cells and donors of each type.",
        "After an upload, Solvio lists what the file holds. This one is synthetic. Check the donor column first, because answers compare donors and not cells.",
    ),
    "donors": (
        "chat-analysis",
        "A chart of nine cell types in the airways, with a dot for every donor. The answer says that smokers have more goblet cells and fewer ciliated cells.",
        "The program compared 24 donors and not their 32,142 cells. The file is synthetic, and the two differences found are the two that were built into it.",
    ),
    "picture": (
        "data-library",
        "A made-up micrograph in a chat. The answer counts 22 nuclei, 8 of them with the red marker.",
        "Claude Haiku 5.5 counted the nuclei in this made-up picture, and both numbers are right. Counts by eye are rough, so check the ones you need.",
    ),
    "origin": (
        "data-library",
        "The details of a saved figure name the question, the step, the versions of two tables and the model that wrote the program.",
        "Months later, you can still see what a saved figure answers, which data it used and which program drew it. The trial is made up.",
    ),
    "suggested": (
        "chat-analysis",
        "A research task waits. The model suggests two other files, one with ages and one with CRP, and gives a reason for each.",
        "Claude Sonnet 5.5 chose these from the names, descriptions and column names. Nothing reads them before you add them.",
    ),
    "files": (
        "data-library",
        "Asking which datasets we have lists five files with their descriptions and columns.",
        "Ask for files by name, description or column. The search reads only their names, notes and headings, and calls no model.",
    ),
    "gwas": (
        "research",
        "Manhattan plot of 600 synthetic variants with two regions above the significance line.",
        "Select a variant to see its alleles, estimate and p-value. The plot shows 600 synthetic tests.",
    ),
    "protein": (
        "research",
        "Sample quality and abundance differences for 79 synthetic proteins in two groups of four samples.",
        "Check how many proteins each sample detected before reading the differences. Sample B4 detected fewer than the others.",
    ),
    "evidence": (
        "research",
        "The Sources panel displays the synthetic study protocol for citation one.",
        "Select a reference to read its source. The two teaching records in this example are fictional.",
    ),
    "review": (
        "research",
        "Review of baseline and week 8 fatigue scores before calculating correlation.",
        "Check the axes and the rule for missing values before choosing Run analysis.",
    ),
    "figure": (
        "research",
        "Week 8 fatigue plotted against baseline fatigue in a synthetic oncology cohort.",
        "Thirteen of the 16 participants have both measurements. Select a dot to find its source row.",
    ),
    "expression": (
        "research",
        "Volcano plot of 600 synthetic genes with adjusted p-values and individual GATA3 measurements in two groups of six breast tumor profiles.",
        "Select a gene to inspect individual measurements. The analysis compares synthetic basal-like and luminal profiles. All 600 tests enter the adjustment.",
    ),
    "cohort": (
        "chat-analysis",
        "Visit coverage bars and a baseline characteristics table for 16 synthetic participants.",
        "Nine people had scores at all three visits. Although 38 of 48 scores were recorded, four people missed week 8. Compare the baseline groups below.",
    ),
    "nfcore": (
        "hpc-testing",
        "A local shortlist compares two nf-core releases by research task, reviewed inputs, release date and source revision.",
        "Use /nfcore to compare candidate workflows in chat. The shortlist contains public metadata. No pipeline runs.",
    ),
    "nfcoreplot": (
        "hpc-testing",
        "The saved differentialabundance comparison shows a synthetic volcano plot and a link to its verification record.",
        "This example compares Luminal with Basal. Positive log₂ fold changes indicate higher expression in Luminal. Open Verified run to inspect the revision and download the record.",
    ),
    "workflow": (
        "chat-analysis",
        "Three reviewed analyses show week 8 fatigue, a site comparison and a scatter plot of 13 complete pairs.",
        "Fourteen participants have a week 8 score. Only 13 also have a baseline score. Check the denominator on each step before comparing results.",
    ),
    "rerun": (
        "chat-analysis",
        "Side-by-side week 8 fatigue scores, missing values and site means from two synthetic tables.",
        "The second table calls the week 8 score “Follow-up score”. West appears only in the second table. An absent site has no estimate.",
    ),
    "donorchat": (
        "anndata",
        "A saved AnnData chart compares changes in synthetic fluorescence measurements and shows the selected cohort’s median and quartiles.",
        "Nine of ten paired donors in Cohort A had usable measurements. In Cohort B, all seven contributed. Select a cohort to discuss its values in the same chat.",
    ),
    "resultchat": (
        "research",
        "Interactive volcano plot with controls to save the chart or just the summary in this conversation.",
        "Review the contrast, adjusted results and labels before saving. A text model can discuss the estimates without seeing an image.",
    ),
    "genechat": (
        "research",
        "A saved volcano plot in chat highlights ESR1 in 600 synthetic gene expression results, with the selected gene attached to a follow-up question.",
        "Select a point and choose Ask about selection. The model receives a summary and the selected values as text when you send the question.",
    ),
    "results": (
        "research",
        "A search for ESR1 in a saved volcano plot shows its effect estimate and adjusted p-value above a draft question.",
        "Type @result to find a gene in this chat. Choose Ask about selection to include its values with the saved summary in your next question.",
    ),
    "skillchat": (
        "research",
        "A question in the main chat opens a differential expression suggestion with options to use synthetic data or choose a table.",
        "Describe an analysis in chat or type / for shortcuts. Review the input and assumptions before running a calculation.",
    ),
    "cox": (
        "research",
        "Global log-rank test, observed and expected events and age-adjusted Cox hazard ratios for two fictional oncology cohorts.",
        "Compare the unadjusted test with the fitted hazard ratios. The cohort interval spans 1. Check the proportional hazards diagnostics before interpreting the model.",
    ),
    "survival": (
        "research",
        "Kaplan–Meier survival curves for two synthetic oncology cohorts with censor marks, pointwise confidence intervals and numbers at risk.",
        "At 12 months, 9 participants remain at risk in cohort A and 12 in cohort B. Inspect the event counts and uncertainty before comparing curves.",
    ),
    "forest": (
        "research",
        "Six reported risk ratios for moderate or severe fatigue at week 12 with 95% confidence intervals.",
        "Select a study to check its source. One of seven fictional studies lacks confidence bounds and stays in the review table.",
    ),
    "paired": (
        "research",
        "Baseline and week 8 fatigue scores for 13 synthetic participants, linked to their individual changes and a bootstrap interval.",
        "Nine scores fell, three rose and one stayed the same. The mean change was −7.92 points. Three participants lacked a complete pair.",
    ),
    "prompts": (
        "research",
        "Solvio’s prompt library with literature, variant evidence, clinical trial and study design questions.",
        "Choose a starting question, specify the population and outcome, then check which sources can support the answer.",
    ),
    "groups": (
        "analysis",
        "Two box plots show the distributions of week 8 fatigue by enrollment site.",
        "The boxes cover the middle half of each group. The lines inside them mark the medians. Check the number of observed scores before comparing groups.",
    ),
    "regression": (
        "chat-analysis",
        "Adjusted and unadjusted CRP differences with 95% confidence intervals in a synthetic cohort.",
        "Compare treatment arms on 21 complete rows. Inspect the robust interval and see how each adjustment changes the estimate.",
    ),
    "fit": (
        "chat-analysis",
        "A fitted line through 13 paired fatigue scores and the corresponding residuals below.",
        "Check the trend and inspect where the line misses individual observations. The linked panels use the same complete pairs.",
    ),
    "bootstrap": (
        "chat-analysis",
        "A dot plot shows 14 observations, the sample mean and a 95% bootstrap interval.",
        "The browser resamples 14 observed week 8 scores 2,000 times. Download the notebook and numeric input separately to reproduce the result.",
    ),
    "timeline": (
        "search",
        "Horizontal bars show the number of records by publication year from 2019 through 2024.",
        "Choose a year to filter the retrieved records. This fictional collection shows the years represented in one search result.",
    ),
    "papers": (
        "search",
        "Two teaching records appear side by side with publication details and excerpts.",
        "Compare study methods and denominators while keeping citation numbers visible. Both records are fictional.",
    ),
    "proof": (
        "search",
        "A printable chart summarizes the distribution of publication years.",
        "Review the print width and labels before exporting the figure as SVG. Counts come from fictional records.",
    ),
    "saved": (
        "chat-analysis",
        "The Oncology outcomes project lists a group comparison and the earlier scatter plot.",
        "Reopen either version to recalculate it from the saved table. Both versions use the same 16 synthetic participants.",
    ),
    "appearance": (
        "system",
        "The workspace in dark mode with the Violet palette selected.",
        "Use the display settings on this browser or follow the operating system as the light changes.",
    ),
    "adjudication": (
        "research",
        "Two reviewers selected different passages for the sample size in a fictional fatigue study.",
        "Decide which population answers the question. Preserve both original selections and explain the final choice.",
    ),
    "reviewed": (
        "search",
        "An evidence table shows the verified number of paired observations and a reviewer note.",
        "In this fictional cohort, 96 of 120 enrolled adults contributed paired scores. Keep that distinction next to the source passage.",
    ),
    "branding": (
        "system",
        "An administrator previews a research center’s name and custom colors against light and dark backgrounds.",
        "Check the contrast of each accent before applying organization defaults to the workspace.",
    ),
    "screening": (
        "search",
        "A researcher selects a paired fatigue study and excludes a survey completion study.",
        "Read the abstracts before committing to a comparison. These fictional cohorts report different outcomes.",
    ),
    "synthesis": (
        "search",
        "Preview of a research synthesis comparing fatigue changes across three fictional oncology cohorts.",
        "Follow each reference to its selected passages. Compare treatment timing and missing data before presenting the results at a lab meeting.",
    ),
    "comparison": (
        "search",
        "Two fictional oncology cohorts report opposite changes in mean fatigue at week 8.",
        "Compare treatment timing and eligibility in the original excerpts. A third cohort reports a later visit and stays separate.",
    ),
    "outcomes": (
        "search",
        "Methods checks link the enrollment and analysis counts to their passages in a fictional fatigue study.",
        "Compare the 120 enrolled participants with the 96 contributing paired scores. Open the excerpt to check why the counts differ.",
    ),
    "studyreview": (
        "search",
        "An investigation compares participant counts and eligibility in two fictional oncology abstracts.",
        "Check which participants contributed to the estimate. Switch fields to trace the methods or outcomes back to each abstract.",
    ),
    "skills": (
        "research",
        "The skill picker offers study comparison, forest plots, differential expression, survival curves and paired outcomes with an optional question for the selected model.",
        "Choose a skill directly or review the question before asking for a suggestion. The next step always waits for your input.",
    ),
    "studies": (
        "research",
        "An evidence table comparing fatigue measures, denominators and outcomes across two fictional oncology studies.",
        "Trace each review to a passage. These two fictional cohorts report different outcomes, fatigue change and survey completion.",
    ),
    "fields": (
        "research",
        "Custom questions about the follow-up denominator and assessment timing across two fictional oncology cohorts.",
        "Specify the denominator and time point you want to compare. Review the excerpts before sending them to a model or select passages manually.",
    ),
    "templates": (
        "research",
        "The evidence template library shows two questions about change in fatigue scores and the scale used to measure them.",
        "Review the questions before reusing them. Each paper keeps its own passage selections, reviewer notes and decisions.",
    ),
    "library": (
        "research",
        "A project library with two teaching records selected for a question.",
        "Choose which excerpts to share with the model. The rest of the project library stays out of the question.",
    ),
    "reviewer": (
        "models",
        "A Deep research question uses a separate citation reviewer with its own reasoning level.",
        "The reviewer receives cited claims and source excerpts. Check the destination before sending. This example uses a fictional study and simulated settings.",
    ),
    "models": (
        "models",
        "The model selector lists models from Ollama, OpenAI and Anthropic and shows answer reasoning options.",
        "An example configuration offers several model routes. The selected route determines which reasoning levels are available.",
    ),
    "sample": (
        "chat-analysis",
        "Data Chat shows the synthetic table’s four columns and suggested questions.",
        "Start with a suggested question or write your own. Solvio asks you to check its interpretation before calculating.",
    ),
    "table": (
        "analysis",
        "An on-screen preview of participant IDs, baseline and week 8 fatigue scores, and sites.",
        "Inspect the input before choosing columns. A blank cell and the text NA can represent the same missing value.",
    ),
    "distribution": (
        "analysis",
        "A histogram and summary statistics show the spread of week 8 fatigue scores.",
        "Inspect a bar to trace the count to individual rows. Two participants lack a week 8 score.",
    ),
    "python": (
        "chat-analysis",
        "The bootstrap review displays editable Python source and the proposed browser execution.",
        "Check the script, measurement and random seed. Reviewing the code does not start a calculation.",
    ),
    "history": (
        "analysis",
        "The Artifacts panel lists the first scatter plot and a follow-up group comparison.",
        "Switch between analyses of the same table. Download any versions you want to keep before leaving Data Chat.",
    ),
    "citations": (
        "search",
        "A flagged fatigue estimate appears beside the fictional abstract reporting week 8.",
        "The summary turns an association at week 8 into a causal claim at month 8. Compare both statements before quoting the study.",
    ),
    "sitecontext": (
        "search",
        "Citation review shows a fatigue score mismatch and a neighboring sentence about missing clinic surveys.",
        "The fictional summary gives fatigue the value for pain. The next sentence in the abstract also shows which clinics did not respond.",
    ),
    "watches": (
        "search",
        "A weekly PubMed watch shows newly found fictional abstracts for a cancer survivorship project.",
        "Open Coverage history to find an earlier partial check, then read the new abstracts and save relevant papers. These are fictional teaching records.",
    ),
    "grantpapers": (
        "search",
        "PubMed preview with publication years and a filter for papers shared by two projects.",
        "Seven fictional records illustrate the workflow. The chart covers the entire preview. Shared only narrows the list to three papers linked to both projects.",
    ),
    "funding": (
        "search",
        "Three fictional awards with recipients, contact investigators, fiscal years and reported amounts.",
        "Review fiscal-year amounts and choose Find papers to check publications linked to a core project. These awards are fictional.",
    ),
    "web": (
        "search",
        "A research answer distinguishes a PubMed citation from an unverified web snippet.",
        "The study supplies the sample size. The web result points to a page to inspect. Both records in this example are fictional.",
    ),
    "sources": (
        "search",
        "The source picker pairs PubMed with web search and shows the destination for each query.",
        "Use PubMed for study findings and web search for recent announcements. Verify dates on the original pages.",
    ),
}


def sources():
    files = (
        subprocess.check_output(
            [
                "git",
                "ls-files",
                "-z",
                "--",
                "solvio",
                "deploy/analysis",
                "deploy/worker",
                "docs/examples/synthetic-*.csv",
                "LICENSE",
                "manage.py",
                "frontend/src",
                "frontend/public",
                "frontend/browser-python",
                "frontend/index.html",
                "frontend/vite.config.ts",
                "frontend/package*.json",
                "frontend/tsconfig.json",
            ],
            cwd=ROOT,
        )
        .decode()
        .split("\0")
    )
    return [
        name
        for name in files
        if name
        and (
            name.startswith(
                (
                    "frontend/",
                    "solvio/fonts/",
                    "solvio/templates/",
                    "solvio/references/",
                    "solvio/examples/differentialabundance/",
                )
            )
            or name.endswith((".py", ".R"))
            or name.startswith("docs/examples/synthetic-")
            or name
            in (
                "LICENSE",
                "solvio/pdf_reader.mjs",
                "deploy/analysis/uv.lock",
                "solvio/nfcore.json",
                "solvio/chromosome_lengths.json",
            )
        )
    ]


def stamp():
    digest = hashlib.sha256()
    saved = sorted(str(f.relative_to(ROOT)) for f in (HERE / "answers").iterdir())
    fixed = ["website/demo.py", "website/answers.py", "website/capture.py", "uv.lock"]
    fixed += ["docs/examples/synthetic-dose-response.csv", "docs/examples/synthetic-trial.xlsx"]
    fixed += sorted(str(f.relative_to(ROOT)) for f in (HERE / "files").iterdir())
    for name in [*sources(), *saved, *fixed]:
        digest.update(name.encode())
        digest.update((ROOT / name).read_bytes())
    return digest.hexdigest()


def followup_table():
    return {
        "name": "synthetic-followup.csv",
        "mimeType": "text/csv",
        "buffer": (
            b"Site,Follow-up score,Baseline fatigue,Unused\n"
            b"North,30,48,X\nWest,21,32,Y\nNorth,19,25,Z\nWest,NA,55,Z\nWest,37,48,W\n"
        ),
    }


def check_table_manifest(page):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    page.locator(".manifest-results summary").click()
    with page.expect_download() as downloaded:
        button("Download workflow manifest").click()
    original = downloaded.value.path().read_bytes()
    receipt = json.loads(original)
    assert [step["observed"] for step in receipt["reports"]] == [14, 14, 13]
    assert b"North" not in original and b"South" not in original
    for same in (True, False):
        page.reload()
        # Wait for the original thread before opening Data, as in scene().
        page.locator("button.cite").first.wait_for()
        button("Tools").click()
        button("Data").click()
        if same:
            page.get_by_text("Example datasets", exact=True).click()
            page.get_by_role("button", name="Try sample data").click()
        else:
            page.get_by_label("Choose file", exact=True).set_input_files(followup_table())
            page.get_by_text("All analysis methods and replay options", exact=True).click()
        with page.expect_file_chooser() as upload:
            button("Reuse workflow").click()
        upload.value.set_files(
            {"name": "workflow.json", "mimeType": "application/json", "buffer": original}
        )
        review = button("Review mapped steps")
        review.wait_for()
        field = page.get_by_role("combobox", name="Week 8 fatigue")
        if same:
            assert field.is_disabled()
        else:
            assert review.is_disabled()
            field.select_option(label="Follow-up score")
        review.click()
        assert button("Run 3 steps").is_disabled()
        page.get_by_role("checkbox", name="I reviewed all steps").check()
        button("Run 3 steps").click()
        panel = page.locator(".manifest-results")
        panel.get_by_text(
            "All 3 steps verified" if same else "New table · compare coverage"
        ).wait_for()
        if not same:
            assert "13 / 16" in panel.inner_text() and "4 / 5" in panel.inner_text()
        with page.expect_download() as saved:
            button("Download workflow manifest").click()
        child = json.loads(saved.value.path().read_bytes())
        assert child["parent"] == receipt["checksum"]
        assert (child["input"] == receipt["input"]) == same


def compare_workflow_runs(page, button, start):
    title = "Eight-week fatigue"
    button("Save workflow to project").click()
    page.get_by_label("Workflow name").fill(title)
    with page.expect_request(
        lambda req: req.method == "POST" and req.url.endswith("/artifacts")
    ) as save:
        button("Save workflow").click()
    payload = save.value.post_data_json
    assert payload["kind"] == "workflow"
    assert set(payload["snapshot"]["labels"]) == {"c2", "c3", "c4"}
    page.get_by_text("Saved · " + title, exact=False).wait_for()
    button("Oncology outcomes").click()
    page.reload()
    button("Artifacts").click()
    page.get_by_role("button", name=title + " v1").click()
    page.get_by_label("Original or new table").set_input_files(followup_table())
    review = button("Review mapped steps")
    review.wait_for()
    assert review.is_disabled()
    page.get_by_role("combobox", name="Week 8 fatigue").select_option(label="Follow-up score")
    review.click()
    page.get_by_text("4 of 5 complete pairs").wait_for()
    page.get_by_role("checkbox", name="I reviewed all steps").check()
    button("Run 3 steps").click()
    button("Save version").click()
    button("Save version 2").click()
    page.get_by_text("Saved · " + title + " · v2", exact=False).wait_for()
    button("Oncology outcomes").click()
    button("Artifacts").click()
    page.get_by_role("button", name=title + " v2").click()
    page.get_by_role("combobox", name="Compare with").select_option(index=1)
    page.get_by_text("Different files", exact=False).wait_for()
    assert page.get_by_role("cell", name="Absent").count() == 4
    page.get_by_role("cell", name="24.5", exact=True).wait_for()
    start(".workflow-review .workflow-estimates")


# The scenes on the Workers page, which only administrators can open.
WORKERS = ("fleet", "addworker", "workercommand")


# The scenes of the researcher who keeps files in Solvio.
STORED = (
    *("filespage", "bigupload", "cellfile", "donors", "picture", "origin", "suggested"),
    *("wholepaper", "papertable", "ownpaper"),
    *("datasets", "samples", "publicstudy"),
)
# Parts of 16 MiB that arrive before the upload in the picture is held.
ARRIVED = 30


def stored(page, name, folder):
    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    if name in {"donors", "picture", "suggested"}:
        chat = "smoking" if name == "donors" else name
        saved = json.loads((HERE / f"answers/{chat}.json").read_text())
        button(saved["title"]).click()
        page.get_by_title("Model and reasoning").filter(
            has_text=saved["turns"][0]["model"]
        ).wait_for()
        if name == "suggested":
            asked = page.get_by_role("region", name="Suggested files")
            asked.get_by_text("Nothing has read these files yet.", exact=False).wait_for()
            assert asked.get_by_role("checkbox").count() == 2
            asked.get_by_role("button", name="Add and continue").wait_for()
            return
        if name == "donors":
            answer = page.get_by_role("region", name="Result from generated code")
            answer.locator(".code-figure img").evaluate_all(
                "all => Promise.all(all.map(img => { img.loading = 'eager'; return img.decode() }))"
            )
            answer.evaluate("el => el.scrollIntoView({block: 'start'})")
            return
        page.wait_for_function(
            """() => {
                const shown = [...document.querySelectorAll('.question img')]
                return shown.length && shown.every((img) => img.complete && img.naturalWidth)
            }"""
        )
        page.locator(".question").first.evaluate("el => el.scrollIntoView({block: 'start'})")
        return

    if name in {"wholepaper", "papertable", "ownpaper"}:
        paper_scene(page, name)
        return
    if name in {"datasets", "samples", "publicstudy"}:
        study_scene(page, name)
        return

    def entry(label):
        """A file or folder in the list. Its button also holds the description."""
        return page.locator(".file-name").filter(has_text=label)

    button("Files").first.click()
    page.get_by_role("heading", name="Files", exact=True).wait_for()
    entry("trial.csv").wait_for()
    if name == "filespage":
        page.get_by_text("Everyone in Prevention lab can use these.", exact=False).wait_for()
        assert page.locator(".file-name").count() == 7
        return
    if name == "bigupload":
        # A sparse file, so that it takes no space here. Its last parts are never sent.
        large = folder / "activity_monitors.parquet"
        with large.open("wb") as file:
            file.truncate(1_200_000_000)
        sent = []

        def part(route):
            sent.append(route)
            if len(sent) <= ARRIVED:
                route.continue_()

        page.route(re.compile(r"/api/files/uploads/[^/]+/\d+"), part)
        page.get_by_label("Upload files").set_input_files(large)
        bar = page.get_by_role("progressbar", name=large.name)
        # The bar moves in steps, so it can stop one or two parts short.
        share = (ARRIVED - 2) * (16 << 20) * 100 // large.stat().st_size
        page.wait_for_function(
            "([bar, share]) => +bar.getAttribute('aria-valuenow') >= share",
            arg=[bar.element_handle(), share],
            timeout=60000,
        )
        return
    if name == "cellfile":
        entry("airway_cells.h5ad").click()
        details = page.get_by_role("dialog", name="airway_cells.h5ad")
        details.get_by_text("donors or samples in", exact=False).wait_for()
        details.get_by_role("combobox").select_option("cell_type")
        details.get_by_role("cell", name="basal cell").wait_for()
        return
    entry("Results").click()
    entry("pain_by_arm.png").click()
    details = page.get_by_role("dialog", name="pain_by_arm.png")
    origin = details.get_by_role("heading", name="Where it came from")
    details.get_by_text("Python program by", exact=False).wait_for()
    assert details.get_by_role("button", name="demographics.csv").count() == 1
    origin.evaluate("el => el.scrollIntoView({block: 'center'})")


def paper_scene(page, name):
    """An answer from papers, beside the passage or page that one of its citations opens."""
    chat = "messages" if name == "ownpaper" else "fatigue"
    saved = json.loads((HERE / f"answers/{chat}.json").read_text())
    page.get_by_role("button", name=saved["title"], exact=True).click()
    page.get_by_title("Model and reasoning").filter(has_text=saved["turns"][0]["model"]).wait_for()
    # Give the answer and the paper the width of the window.
    page.get_by_title("Collapse sidebar").click()
    if name == "papertable":
        table = page.get_by_role("region", name="Comparison of 8 papers")
        table.locator(".table-value").first.wait_for()
        table.evaluate("el => el.scrollIntoView({block: 'start'})")
        return
    # The row that gives the main result, or the paragraph about the people who really stopped.
    wanted = "Open paper 6, Table 2" if name == "wholepaper" else "Open paper 1, Table 1"
    link = page.locator(".transcript").get_by_role("button", name=wanted).first
    link.click()
    reader = page.get_by_role("complementary", name="Paper ")
    reader.get_by_text("matches the paper", exact=False).first.wait_for()
    if name == "wholepaper":
        reader.locator(".used").first.wait_for()
    else:
        reader.locator(".pdf-page canvas").first.wait_for()
        reader.locator(".pdf-mark").first.wait_for()
    link.evaluate("el => el.scrollIntoView({block: 'center'})")


def study_scene(page, name):
    """One question about public data, from the search for a study to the answer."""
    saved = json.loads((HERE / "answers/kidney.json").read_text())
    search, analysis = saved["turns"]
    if name == "samples":
        # The groups come from a model, so the card shows the ones it really proposed.
        card = (HERE / "files/kidney_groups.json").read_text()
        page.route(
            "**/api/public-datasets/groups",
            lambda route: route.fulfill(body=card, content_type="application/json"),
        )
        page.get_by_role("button", name="New chat").first.click()
        page.get_by_title("Model and reasoning").click()
        page.get_by_role("button", name=analysis["model"]).first.click()
        page.get_by_role("button", name="Use model", exact=True).click()
        question = page.get_by_label("Ask Solvio")
        question.press_sequentially("@kirc")
        files = page.get_by_role("group", name="Chat shortcuts")
        files.get_by_role("button", name="kirc_tcga_pub_samples.csv").click()
        question.press_sequentially(" " + analysis["question"])
        question.press("Enter")
        groups = page.get_by_role("region", name="Samples to confirm")
        groups.get_by_text("Check the groups").wait_for()
        groups.evaluate("el => el.scrollIntoView({block: 'center'})")
        return
    page.get_by_role("button", name=saved["title"], exact=True).click()
    page.get_by_title("Model and reasoning").filter(has_text=analysis["model"]).wait_for()
    if name == "datasets":
        found = page.get_by_role("region", name="Public datasets")
        found.get_by_text("In Files", exact=True).first.wait_for()
        page.locator(".question").filter(has_text=search["question"]).evaluate(
            "el => el.scrollIntoView({block: 'start'})"
        )
        return
    answer = page.get_by_role("region", name="Result from generated code")
    answer.locator(".code-figure img").evaluate_all(
        "all => Promise.all(all.map(img => { img.loading = 'eager'; return img.decode() }))"
    )
    answer.evaluate("el => el.scrollIntoView({block: 'start'})")


def around(dialog):
    """Show only the dialog, so that its text can be read at the width of a guide."""
    box = dialog.bounding_box()
    return dict(
        x=box["x"] - 24, y=box["y"] - 24, width=box["width"] + 48, height=box["height"] + 48
    )


# The scenes that show a saved answer, with the chat each one opens.
ANSWERS = {
    "curves": "curves",
    "trial": "trial",
    "checks": "trial",
    "task": "task",
    "together": "together",
    "report": "task",
    "lookup": "lookup",
    "counted": "counted",
    "noticed": "noticed",
    "repeated": "repeated",
    "method": "method",
    "genes": "genes",
    "cells": "cells",
    "papervalue": "walking",
}


def saved_answer(page, name):
    chat = ANSWERS[name]
    saved = json.loads((HERE / f"answers/{chat}.json").read_text())
    first = saved["turns"][0]
    page.get_by_title(saved["title"], exact=True).click()
    page.locator(".question").filter(has_text=first["question"]).wait_for()
    # The header must name the model that wrote the answer.
    page.get_by_title("Model and reasoning").filter(has_text=first["model"]).wait_for()
    if "task" in first["plan"]:
        task = page.get_by_role("region", name="Research task")
        steps = first["plan"]["task"]["steps"]
        shown = [s["state"] for s in steps]
        assert [
            row.get_attribute("data-state") for row in task.locator(".research-steps > li").all()
        ] == shown
        if name == "together":
            assert shown == ["done", "running", "running"]
            page.locator(".transcript").evaluate("el => el.scrollTo(0, 0)")
            return
        assert set(shown) <= {"done", "skipped"}
        if name == "lookup":
            # Show the names of the last step rather than the start of the plan.
            task.locator(".research-steps > li").last.evaluate(
                "el => el.scrollIntoView({block: 'end'})"
            )
            return
        if name == "task":
            page.locator(".transcript").evaluate("el => el.scrollTo(0, 0)")
            return
        if name == "papervalue":
            task.locator(".paper-values").first.evaluate(
                "el => el.scrollIntoView({block: 'center'})"
            )
            return
        task.get_by_role("button", name="Go to the report").click()
        report = page.get_by_role("region", name="Research report")
        report.get_by_role("heading", name="Findings").wait_for()
        report.locator(".code-figure img").evaluate_all(
            "all => Promise.all(all.map(img => { img.loading = 'eager'; return img.decode() }))"
        )
        if name == "noticed":
            notes = report.get_by_role("note", name="Check in the data")
            notes.get_by_text("999").wait_for()
            # The button above scrolls smoothly, so let it arrive before moving on.
            page.wait_for_function(
                """() => {
                    const list = document.querySelector('.transcript')
                    const still = window.lastTop === list.scrollTop
                    window.lastTop = list.scrollTop
                    return still
                }""",
                polling=250,
            )
            notes.evaluate("el => el.scrollIntoView({block: 'center'})")
            return
        if name == "counted":
            heading = report.get_by_role("heading", name="Allowing for the number of tests")
            report.get_by_role("cell", name="Doesn’t hold up").wait_for()
            heading.evaluate("el => el.scrollIntoView({block: 'start'})")
            return
        report.evaluate("el => el.scrollIntoView({block: 'start'})")
        return
    result = page.get_by_role("region", name="Result from generated code")
    result.get_by_text(first["plan"]["generated"]["label"], exact=True).wait_for()
    # A missing figure would leave a blank space that a screenshot can't explain.
    page.wait_for_function(
        """() => {
            const shown = [...document.querySelectorAll('.code-figure img')]
            shown.forEach((img) => (img.loading = 'eager'))
            return shown.length && shown.every((img) => img.complete && img.naturalWidth)
        }"""
    )
    if name == "checks":
        page.get_by_text("How this was checked", exact=False).click()
        table = result.get_by_role("table").filter(has_text="Second program")
        table.wait_for()
        page.get_by_text("How this was checked", exact=False).evaluate(
            "el => el.scrollIntoView({block: 'start'})"
        )
    elif name == "trial":
        # Show the whole figure and the estimates below it.
        result.locator(".code-figure").evaluate("el => el.scrollIntoView({block: 'start'})")
    else:
        page.locator(".question").first.evaluate("el => el.scrollIntoView({block: 'start'})")


def scene(page, name, folder):
    if name in STORED:
        return stored(page, name, folder)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def start(selector):
        page.locator(selector).first.evaluate("el=>el.scrollIntoView({block:'start'})")

    if name in WORKERS:
        page.get_by_role("button", name="New chat").first.click()
        page.get_by_text("What are you researching?").wait_for()
        button("Tools").click()
        page.get_by_role("button", name="Add or change the servers").click()
        dialog = page.get_by_role("dialog", name="Workers")
        dialog.get_by_text("Checking containment", exact=False).wait_for()
        for state in ("Ready", "Setting up", "Not connected"):
            assert dialog.get_by_text(state, exact=True).count() == 1
        if name == "fleet":
            return
        dialog.get_by_role("button", name="Add a worker").click()
        dialog.get_by_label("Name").fill("lab-server-2")
        dialog.get_by_label("SSH login of the worker").fill("me@lab-server-2")
        if name == "addworker":
            return

        def example(route):
            """Show the usual port and a code that is plainly an example."""
            if route.request.method != "POST":
                return route.continue_()
            answer = route.fetch()
            text = re.sub(r"--code [0-9a-f]{32}", "--code " + "0123456789abcdef" * 2, answer.text())
            route.fulfill(response=answer, body=re.sub(r" --port \d+", "", text))

        page.route("**/api/workers", example)
        dialog.get_by_role("button", name="Get the setup command").click()
        dialog.get_by_text("Waiting for the setup command").wait_for()
        return
    if name == "branding":
        page.get_by_role("button", name="Appearance").click()
        with page.expect_popup() as popup:
            page.get_by_role("link", name="Organization branding").click()
        editor = popup.value
        editor.locator("#id_organization").fill("Example Research Center")
        editor.locator("#id_palette").select_option("blue")
        editor.locator("#id_light_accent").fill("#204e96")
        editor.locator("#id_dark_accent").fill("#93beff")
        editor.locator("#preview-dark strong").get_by_text("Example Research Center").wait_for()
        assert editor.locator(".identity-preview output").filter(has_text="Pass").count() == 2
        return editor
    page.locator("button.cite").first.wait_for()
    if name in ANSWERS:
        saved_answer(page, name)
        return
    if name == "record":
        page.get_by_title("Model and reasoning").click()
        page.get_by_role("button", name="claude-sonnet-5-5 Anthropic").click()
        button("Use model").click()
        page.get_by_role("button", name="Quitting smoking", exact=False).first.click()
        button("Study record").click()
        # Open questions come first. Show the answers and the count of tests below them.
        page.get_by_role("region", name="Answers so far").evaluate(
            "el => el.scrollIntoView({block: 'start'})"
        )
        page.get_by_text("Repeated", exact=True).first.wait_for()
        return
    if name in {"approve", "workbook"}:
        page.get_by_role("button", name="New chat").first.click()
        page.get_by_text("What are you researching?").wait_for()
        # Ask with the model that wrote the saved answers to these questions.
        page.get_by_title("Model and reasoning").click()
        page.get_by_role("button", name="claude-sonnet-5-5 Anthropic").click()
        button("Use model").click()
    if name == "approve":
        table = ROOT / "docs/examples/synthetic-dose-response.csv"
        page.locator(".composer input[type=file]").last.set_input_files(table)
        question = page.get_by_placeholder("What would you like to find out?")
        question.fill(
            "Fit a four-parameter logistic curve of viability on dose for each compound and report the IC50 with a 95% confidence interval."
        )
        question.press("Enter")
        card = page.get_by_role("form", name="Write code for this question")
        card.get_by_text("synthetic-dose-response.csv (2 KB)", exact=False).wait_for()
        assert card.get_by_role("radio", name="One analysis").is_checked()
        assert card.get_by_role("checkbox", name="Check the answer").is_checked()
        assert not card.get_by_role("alert").count()
        card.get_by_text("claude-sonnet-5-5 writes a program", exact=False).wait_for()
        button("Write and run code").wait_for()
        return
    if name == "workbook":
        workbook = ROOT / "docs/examples/synthetic-trial.xlsx"
        page.locator(".composer input[type=file]").last.set_input_files(workbook)
        page.get_by_text("80 rows and 6 columns", exact=False).wait_for()
        page.get_by_text("Not read:", exact=False).wait_for()
        page.get_by_text("How this sheet was read", exact=True).first.click()
        page.get_by_placeholder("What would you like to find out?").fill(
            "Does the change in pain score from baseline to week 12 differ between the arms? Leave out patients who withdrew."
        )
        return
    if name == "workers":
        page.get_by_role("button", name="New chat").first.click()
        page.get_by_text("What are you researching?").wait_for()
        button("Tools").click()
        shown = page.get_by_role("list", name="Workers")
        shown.get_by_text("analysis-worker ready").wait_for()
        shown.get_by_text("gpu-worker not connected").wait_for()
        return
    if name == "files":
        page.get_by_role("button", name="New chat").first.click()
        page.get_by_text("What are you researching?").wait_for()
        question = page.get_by_label("Ask Solvio")
        question.fill("Which datasets do we have?")
        question.press("Enter")
        page.get_by_text("5 matching files", exact=False).wait_for()
        page.get_by_text("CRP in mg/L by treatment arm, with age and BMI").wait_for()
        return
    if name in {"gwas", "protein"}:
        button("Tools").click()
        button("Research skills").click()
        skill = "Variant associations" if name == "gwas" else "Protein abundance"
        page.locator(".skill-item").filter(has_text=skill).click()
        if name == "gwas":
            button("Try synthetic association results").click()
            page.get_by_role("checkbox", name="This table contains the full test set").check()
            button("Plot associations").click()
            page.get_by_text("6 at p ≤ 0.05 / 600", exact=False).first.wait_for()
        else:
            button("Try synthetic protein intensities").click()
            page.get_by_role("checkbox", name="Normalized log").check()
            page.locator("button.primary").last.click()
            page.get_by_text("79 of 80 proteins tested", exact=False).first.wait_for()
        start(".transcript .analysis-draft h2")
        return
    if name == "nfcoreplot":
        draft = page.get_by_label("Ask Solvio")
        draft.fill("/nfcore differentialabundance")
        draft.press("Enter")
        page.get_by_label("Comparison direction").select_option(label="Luminal vs Basal")
        page.locator(".nf-example").filter(has_text="39 higher and 38 lower").wait_for()
        # This disposable server has no worker. Check the request and use the
        # completed turn seeded from the same verified tables for the capture.
        page.route(
            "**/api/chat",
            lambda route: route.fulfill(status=409, json={"error": "Demo capture only"}),
            times=1,
        )
        with page.expect_request("**/api/chat") as sent:
            button("Add precomputed plot to chat").click()
        payload = sent.value.post_data_json
        assert "attachment" not in payload and payload["thread"]
        assert payload["expressionResult"]["comparison"] == "reverse"
        page.get_by_text("Demo capture only").wait_for()
        page.locator(".nf-catalog").get_by_role("button", name="Close", exact=True).click()
        button("Synthetic expression results").click()
        page.reload()
        page.locator(".pipeline-record summary").click()
        with page.expect_download() as record:
            button("Run record JSON").click()
        assert (
            hashlib.sha256(record.value.path().read_bytes()).hexdigest()
            == payload["expressionResult"]["digest"]
        )
        page.get_by_label("Find gene in chart").fill("KRT5")
        with page.expect_download() as plot:
            button("Volcano SVG").click()
        svg = plot.value.path().read_text()
        assert "KRT5" in svg and "Luminal vs Basal" in svg and "SYNTHETIC" in svg
        page.locator(".pipeline-record summary").click()
        start(".result-figure")
        return
    if name == "nfcore":
        draft = page.get_by_label("Ask Solvio")
        draft.fill("/nfcore differential expression")
        draft.press("Enter")
        button("Shortlist differentialabundance").click()
        page.get_by_role("searchbox", name="Search pipelines").fill("rnaseq")
        button("Shortlist rnaseq").click()
        button("Shortlist (2/3)").click()
        page.get_by_role("region", name="Compare pipeline releases").wait_for()
        with page.expect_download() as download:
            button("Save JSON").click()
        items = json.loads(download.value.path().read_text())["pipelines"]
        assert [item["name"] for item in items] == ["differentialabundance", "rnaseq"]
        assert all(item["execution"] == "disabled" for item in items)
        assert [item["validation"] for item in items] == ["adapted-synthetic-example", "untested"]
        assert "600 synthetic genes" in items[0]["moduleCheck"]
        assert "moduleCheck" not in items[1]
        page.get_by_text(items[0]["workflowCheck"], exact=True).wait_for()
        start(".nf-catalog")
        return
    if name == "donorchat":
        button("Paired fluorescence changes").click()
        button("Cohort B 7 of 7 pairs -3").click()
        page.get_by_text("median -3, Q1 -4, Q3 -2.5", exact=False).wait_for()
        button("Ask about selection").click()
        page.get_by_label("Ask Solvio").fill(
            "What does the median change in Cohort B tell us? Explain the contribution of the seven paired donors and the limits of this comparison."
        )
        return
    if name == "appearance":
        button("Appearance").click()
        button("Dark").click()
        button("Violet").click()
        page.locator("html[data-mode=dark]").wait_for()
        assert (
            page.locator("html").evaluate("el => el.style.getPropertyValue('--accent')")
            == "#cea6ff"
        )
        return
    if name == "adjudication":
        page.get_by_title("Switch or manage workspaces").click()
        button("Outcomes lab").click()
        button("Fatigue follow-up").click()
        page.locator(".project-tabs button").filter(has_text="Library").click()
        page.get_by_role("checkbox", name="Select").first.check()
        button("Evidence table").click()
        page.get_by_text("Awaiting second review", exact=True).click()
        assert not page.get_by_text("Enrollment count at baseline.").count()
        page.get_by_role("radio").nth(2).check()
        page.locator(".study-review textarea").fill("Analysis count for paired change.")
        button("Submit second review").click()
        page.get_by_text("Disagreement", exact=True).click()
        page.get_by_text("Enrollment count at baseline.").wait_for()
        page.get_by_role("radio").nth(2).check()
        assert button("Resolve disagreement").is_disabled()
        page.locator(".study-review textarea").fill(
            "Use 96 paired observations for change at week 8. Record 120 separately for enrollment."
        )
        return
    if name == "reviewed":
        page.emulate_media(color_scheme="dark")
        page.locator("html[data-mode=dark]").wait_for()
        button("Follow-up denominators").click()
        sample = page.get_by_role("region", name="Study review")
        sample.get_by_role("button", name="Save to project").click()
        page.get_by_label("Destination project").select_option(label="Oncology outcomes")
        button("Save and review evidence").click()
        table = page.locator(".study-scroll")
        analyzed = table.locator("tbody tr").filter(has_text="Analyzed").first
        analyzed.get_by_role("button").first.click()
        note = "Use the 96 paired observations at week 8. The enrollment total was 120."
        page.locator(".study-review textarea").fill(note)
        button("Save review").click()
        table.get_by_text("Verified · §3").wait_for()
        with page.expect_download() as download:
            button("Printable brief").click()
        brief = download.value.path().read_text()
        assert note in brief and "1 of 16 fields reviewed" in brief
        table.evaluate("el => el.scrollTop = 0")
        return
    if name == "evidence":
        page.locator("button.cite").first.click()
        page.locator(".record.selected .excerpt").wait_for()
    elif name == "screening":
        page.get_by_title("Screen fatigue studies", exact=True).click()
        screen = page.get_by_role("region", name="Screen studies")
        submit = screen.get_by_role("button", name="Save decisions and synthesize")
        assert submit.is_disabled()
        screen.get_by_role("textbox").fill(
            "Adults receiving cancer care with paired fatigue scores at baseline and week 8."
        )
        screen.get_by_label("Decision for record 1").select_option("Include")
        assert submit.is_disabled()
        screen.get_by_label("Decision for record 2").select_option("Outcome")
        assert submit.is_enabled()
        screen.locator("summary").first.click()
        screen.get_by_text("Of 120 enrolled", exact=False).wait_for()
        screen.evaluate("el => el.scrollIntoView({block:'center'})")
    elif name == "synthesis":
        button("Compare fatigue trajectories").click()
        button("Synthesis report").click()
        dialog = page.get_by_role("dialog", name="Research synthesis")
        dialog.locator(".sr-totals").wait_for()
        assert dialog.locator(".sr-record").count() == 3
        assert dialog.locator(".sr-pair").count() == 3
    elif name == "comparison":
        button("Compare fatigue trajectories").click()
        panel = page.locator(".cross-study")
        panel.get_by_text("Opposite directions · mean fatigue").wait_for()
        picker = panel.get_by_role("combobox", name="Study pair")
        picker.select_option("1")
        panel.get_by_text("Reported visits differ.", exact=False).wait_for()
        picker.select_option("0")
        panel.locator(".pair-context summary").click()
        panel.get_by_text("64 participants", exact=False).wait_for()
        panel.locator(".pair-context summary").click()
        with page.expect_download() as exported:
            button("Pairs CSV").click()
        csv = exported.value.path().read_text()
        assert (
            len(csv.splitlines()) == 4
            and '"Opposite directions"' in csv
            and '"Check comparability"' in csv
        )
        start(".cross-study")
    elif name == "outcomes":
        button("Follow-up denominators").click()
        sample = page.get_by_role("region", name="Study review")
        sample.get_by_role("button", name="Missing data").click()
        sample.get_by_text("No passage selected").wait_for()
        sample.get_by_text("complete-case analysis", exact=False).wait_for()
        sample.get_by_role("button", name="Analyzed").click()
        sample.locator(".sample-row").get_by_text("96 participants", exact=False).wait_for()
        methods = sample.locator(".methods-checks")
        methods.locator("summary").click()
        methods.get_by_role("button", name="[2] Survey completion").click()
        methods.get_by_text("78 returned", exact=False).wait_for()
        methods.get_by_role("button", name="[2] Missing data").click()
        methods.get_by_text("No passage selected", exact=True).wait_for()
        methods.get_by_role("button", name="[1] Enrollment and analysis").click()
        assert "120 adults" in methods.inner_text() and "96 participants" in methods.inner_text()
        with page.expect_download() as download:
            sample.get_by_role("button", name="CSV").click()
        log = download.value.path().read_text()
        assert "Enrolled §1 · Analyzed §3" in log and "Missing data (no selection)" in log
        assert '"Analyzed","3"' in log and '"No passage selected","Planned endpoint"' in log
        sample.get_by_text("Outcomes & follow-up", exact=True).wait_for()
        start(".outcome-fields")
    elif name == "studyreview":
        button("Fatigue study review").click()
        sample = page.get_by_role("region", name="Study review")
        sample.get_by_role("button", name="Limitations").click()
        sample.get_by_text("No passage selected").wait_for()
        sample.get_by_role("button", name="Sample size").click()
        with page.expect_download() as download:
            sample.get_by_role("button", name="CSV").click()
        assert "Of 120 enrolled, 96 provided paired scores." in download.value.path().read_text()
        sample.evaluate("el => el.scrollIntoView({block:'center'})")
    elif name in {"skillchat", "expression", "resultchat", "results", "genechat"}:
        page.get_by_label("Ask Solvio").fill(
            "Create a volcano plot comparing basal-like and luminal breast tumor profiles."
        )
        page.get_by_role("group", name="Suggested skill").wait_for()
        if name != "skillchat":
            button("Try synthetic data").click()
            assert button("Analyze expression").is_disabled()
            page.get_by_role("checkbox", name="I checked independent").check()
            button("Analyze expression").click()
            page.locator(".de-focus h3").filter(has_text="GATA3").wait_for()
            assert "600 tested" in page.locator(".de-count").inner_text()
            if name in {"results", "genechat"}:
                page.route(
                    "**/api/chat",
                    lambda route: route.fulfill(status=400, json={"error": "Demo capture only"}),
                )
                with page.expect_request("**/api/chat") as sent:
                    button("Save chart to chat").click()
                result = sent.value.post_data_json
                saved_plot_history(page, result["thread"], result["attachment"])
                page.reload()
                page.get_by_text("Saved in chat · No model call", exact=False).wait_for()
                results, _ = find_saved_gene(page)
                if name == "genechat":
                    results.get_by_role("button", name="Ask about selection").click()
                    page.locator(".composer .file").filter(has_text="ESR1").wait_for()
                    page.get_by_label("Ask Solvio").fill(
                        "How large is the difference in ESR1 expression between these groups? How does the adjusted p-value compare with the cutoff?"
                    )
                    start(".result-figure")
                    plot = page.locator(".chat-figure svg").first.bounding_box()
                    assert (
                        plot["y"] + plot["height"] <= page.locator(".composer").bounding_box()["y"]
                    )
                return
            if name == "resultchat":
                button("Save chart to chat").wait_for()
                assert page.locator(".transcript .analysis-draft .de-focus").count() == 1
                assert not page.get_by_role("dialog").count()
                start(".de-focus")
    elif name in {"survival", "cox"}:
        button("Tools").click()
        button("Research skills").click()
        page.locator(".skill-item").filter(has_text="Kaplan–Meier survival").click()
        button("Try 36 synthetic participants").click()
        page.get_by_role("table", name="Cohort preview").wait_for()
        assert button("Estimate survival").is_disabled()
        if name == "cox":
            page.get_by_role("checkbox", name="Global log-rank test").check()
            page.get_by_role("checkbox", name="Cox proportional hazards").check()
            page.get_by_role("checkbox", name="Age (years)").check()
        page.get_by_role("checkbox", name="I checked the time origin").check()
        button("Estimate survival").click()
        if name == "cox":
            page.get_by_role("table", name="Cox coefficients").wait_for()
            page.get_by_text("Global score χ²(2) = 0.411", exact=False).wait_for()
        else:
            page.get_by_role("checkbox", name="Show 95% intervals").check()
            page.get_by_role("textbox", name="Follow-up time").fill("12")
            page.get_by_text("52.4%", exact=True).wait_for()
            page.get_by_text("76.3%", exact=True).wait_for()
            # Editing the time scrolls to the controls. Keep the complete plot in the capture.
            curves = page.get_by_role("img", name="Kaplan–Meier curves for")
            curves.evaluate("el => el.scrollIntoView({block:'center'})")
            assert curves.evaluate("""el => {
                const box = el.getBoundingClientRect()
                return box.top >= 0 && box.bottom <= innerHeight
            }""")
    elif name == "forest":
        button("Tools").click()
        button("Research skills").click()
        page.locator(".skill-item").filter(has_text="Forest plot").click()
        button("Try seven synthetic studies").click()
        page.get_by_text("Missing estimate or interval", exact=True).wait_for()
        assert button("Create forest plot").is_disabled()
        page.get_by_role("checkbox", name="I checked the included sources").check()
        button("Create forest plot").click()
        page.get_by_role("button", name="Cedar 2022 · 1.08").click()
        page.locator(".forest-detail").filter(has_text="Fictional report C").wait_for()
    elif name == "skills":
        button("Tools").click()
        button("Research skills").click()
        page.get_by_role("textbox", name="Research question").fill(
            "What was the mean change in fatigue from baseline to week 8 for the same participants?"
        )
    elif name == "prompts":
        button("Prompt library").click()
        page.get_by_text("Variant evidence", exact=True).first.wait_for()
    elif name in {"timeline", "papers", "proof"}:
        button("Fatigue outcome reporting").click()
        page.get_by_text("Publication timeline", exact=True).click()
        page.locator(".timeline-body").wait_for()
        if name == "papers":
            button("Compare papers").click()
            page.get_by_role("table", name="Publication comparison").wait_for()
        elif name == "proof":
            button("Figure").click()
            page.get_by_label("Figure preview").wait_for()
        else:
            start(".timeline")
    elif name in {"library", "studies", "fields", "templates"}:
        button("Oncology outcomes").click()
        page.locator(".project-tabs button").filter(has_text="Library").click()
        choices = page.get_by_role("checkbox", name="Select")
        choices.nth(0).check()
        choices.nth(1).check()
        if name == "templates":
            button("Evidence table").click()
            button("Add fields").click()
            page.get_by_label("Field name", exact=True).fill("Fatigue score change")
            page.get_by_label("What to look for", exact=True).fill(
                "What change from baseline did the authors report? Include direction, units and time point."
            )
            button("Add another field").click()
            page.get_by_label("Field name", exact=True).last.fill("Measurement scale")
            page.get_by_label("What to look for", exact=True).last.fill(
                "Which questionnaire measured fatigue, and do higher scores indicate more severe symptoms?"
            )
            button("Save as template").click()
            page.get_by_label("Template name").fill("Fatigue outcomes after treatment")
            button("Save template").click()
            page.get_by_role("heading", name="Fatigue outcomes after treatment").wait_for()
            button("Back to comparison").click()
            button("Templates").click()
            button("Use questions").wait_for()
        if name == "fields":
            button("Evidence table").click()
            button("Add fields").click()
            page.get_by_label("Field name", exact=True).fill("Follow-up denominator")
            page.get_by_label("What to look for", exact=True).fill(
                "How many participants contributed paired scores or were eligible for the follow-up survey?"
            )
            button("Add another field").click()
            page.get_by_label("Field name", exact=True).last.fill("Assessment timing")
            page.get_by_label("What to look for", exact=True).last.fill(
                "When did the investigators measure fatigue or record survey completion?"
            )
            button("Preview extraction").click()
            page.get_by_text("Review excerpts before sending", exact=True).wait_for()
            page.locator(".study-table summary").first.click()
            page.locator(".study-table").get_by_text(
                "96 provided paired scores", exact=False
            ).wait_for()
            button("Edit fields").click()
            button("Save for manual review").wait_for()
        if name == "studies":
            button("Evidence table").click()
            table = page.locator(".study-scroll")
            for field in range(6):
                for column in range(2):
                    cell = table.locator("tbody tr").nth(field).get_by_role("button").nth(column)
                    cell.click()
                    page.get_by_role("radio").nth(field).check()
                    if field == 2 and column == 0:
                        page.locator(".study-review textarea").fill("Use 96 pairs for change.")
                    button("Save review").click()
                    table.wait_for()
            page.get_by_role("dialog", name="Evidence table").get_by_title("Close").click()
            button("Evidence table").click()
            page.get_by_text("Use 96 pairs for change.", exact=True).wait_for()
            with page.expect_download() as exported:
                button("CSV").click()
            assert "Use 96 pairs for change." in exported.value.path().read_text()
            table.wait_for()
    elif name == "reviewer":
        button("Check clinic coverage").click()
        page.locator(".reviewer-detail").filter(has_text="claude-haiku-5-5").wait_for()
        button("Search options").click()
        page.get_by_role("button", name="Deep research").click()
        reviewer = page.get_by_role("combobox", name="Citation reviewer")
        assert reviewer.input_value() == "default"
        reviewer.select_option("openai")
        effort = page.get_by_role("combobox", name="Reviewer reasoning")
        effort.select_option("high")
        page.locator(".dock").get_by_text("Reviewer rates apply.", exact=False).wait_for()
        button("Reset").click()
        assert reviewer.input_value() == "default"
        reviewer.select_option("openai")
        effort.select_option("medium")
        page.get_by_label("Ask Solvio").fill(
            "Compare fatigue changes by clinic. Which sites contributed follow-up data?"
        )
        page.get_by_label("Ask Solvio").blur()
    elif name == "models":
        page.get_by_title("Model and reasoning").click()
        page.get_by_role("button", name="gpt-6.2-sol").click()
        button("Medium").click()
    elif name == "citations":
        button("Check assessment timing").click()
        panel = page.locator(".claim-review")
        panel.locator(":scope > summary").click()
        panel.get_by_text("Check the units for 8", exact=False).wait_for()
        panel.get_by_text("Check causality.", exact=False).wait_for()
        assert "at month 8" in panel.locator(".claim-comparison").inner_text()
        assert "at week 8" in panel.locator(".claim-comparison").inner_text()
        with page.expect_download() as exported:
            button("Citation CSV").click()
        csv = exported.value.path().read_text()
        assert (
            '"Needs review","","Attendance was associated with a 4-point drop in fatigue at week 8."'
            in csv
        )
        assert "Interpretation checks" in csv and "Check causality." in csv
        assert '"Possible support"' in csv and "DEMO-02" in csv
        panel.evaluate(
            "el=>{el.style.scrollMarginTop='152px'; el.scrollIntoView({block:'center'})}"
        )
    elif name == "sitecontext":
        button("Check clinic coverage").click()
        panel = page.locator(".claim-review")
        panel.locator(":scope > summary").click()
        panel.get_by_text("Adjacent site context", exact=True).wait_for()
        panel.get_by_text("Check the outcome.", exact=False).wait_for()
        panel.get_by_text("Check site coverage.", exact=False).wait_for()
        with page.expect_download() as exported:
            button("Citation CSV").click()
        csv = exported.value.path().read_text()
        assert '"anthropic","anthropic","claude-haiku-5-5","medium"' in csv
        assert '"Adjacent site context"' in csv
        assert '"Satellite clinics did not return follow-up surveys."' in csv
        assert "Check the outcome." in csv and "Check site coverage." in csv
        panel.evaluate(
            "el=>{el.style.scrollMarginBottom='48px'; el.scrollIntoView({block:'center'})}"
        )
    elif name == "cohort":
        button("Tools").click()
        button("Data").click()
        page.get_by_text("Example datasets", exact=True).click()
        page.get_by_role("button", name="Try cohort review").click()
        button("Run cohort review").click()
        chart = page.locator(".cohort-chart")
        chart.get_by_text("38 of 48", exact=True).wait_for()
        assert chart.locator(".coverage-totals b").first.inner_text() == "9"
        week = chart.locator(".coverage-row").nth(1)
        assert "4/16 missing" in week.inner_text()
        week.click()
        start(".cohort-chart")
    elif name == "watches":
        page.locator(".notification-bell").click()
        page.locator(".inbox-row.watch .alert-open").filter(has_text="2 new matches").click()
        page.get_by_text("2 new", exact=True).wait_for()
        page.get_by_text("Read abstract", exact=True).first.click()
    elif name == "grantpapers":
        button("Shared publications").click()
        button("Shared only").click()
        assert page.locator(".pubmed-inventory li").count() == 3
        start(".pubmed-inventory")
    elif name == "funding":
        button("Research funding").click()
        page.locator(".funding summary").click()
        assert page.locator(".award-scroll tbody tr").count() == 3
        assert page.get_by_role("button", name="Find papers for R01XX000001").is_enabled()
        assert page.locator(".award-scroll th").first.bounding_box()["width"] > 220
        with page.expect_download() as export:
            button("Award CSV").click()
        csv = export.value.path().read_text()
        assert "R01XX000001" in csv and "DEMO-01" in csv and "285000" in csv and '"2025",""' in csv
        assert page.locator(".timeline:not(.funding)").count() == 0
        start(".question")
    elif name == "regression":
        button("Tools").click()
        button("Data").click()
        page.get_by_label("Choose file", exact=True).set_input_files(
            ROOT / "docs/examples/synthetic-crp.csv"
        )
        field = page.get_by_label("Ask about this table")
        field.fill("Regress CRP on treatment arm, adjusting for age and BMI.")
        field.press("Enter")
        page.get_by_text("21 of 24 complete rows", exact=False).wait_for()
        button("Confirm independent rows and fit model").click()
        page.get_by_label("Inspect fit").wait_for()
        page.locator(".chart-choice").get_by_text("0.31903", exact=False).wait_for()
        start(".result-card:has(.chat-figure)")
    elif name == "web":
        button("Check source types").click()
        page.get_by_role("button", name="Open PubMed source 1").wait_for()
        page.get_by_role("button", name="Open Web source 2").click()
        page.get_by_text("Unverified web snippet", exact=False).wait_for()
        button("Search options").click()
        assert page.locator(".web-toggle").get_attribute("aria-pressed") == "false"
        button("Search options").click()
    elif name == "sources":
        button("Search options").click()
        toggle = page.locator(".web-toggle")
        assert toggle.get_attribute("aria-pressed") == "false"
        toggle.click()
        # A personal chat searches when the message is sent, so no review is offered.
        button("Web on").click()
        toggle.click()
        page.locator("button.mode").last.click()
        assert toggle.get_attribute("aria-pressed") == "false"
        page.get_by_title("Choose research sources").click()
        page.get_by_text("Searches send generated", exact=False).wait_for()
        choices = page.locator(".source-choices")
        choices.get_by_role("button", name="PubMed").first.click()
        choices.get_by_role("button", name="Web search").click()
        page.get_by_text("Web searches send", exact=False).wait_for()
        choices.evaluate("el => el.scrollTop = 0")
    else:
        button("Tools").click()
        button("Data").click()
        page.get_by_text("Example datasets", exact=True).click()
        page.get_by_role("button", name="Try sample data").click()
        field = page.get_by_role("textbox", name="Ask about this table")
        field.wait_for()
        if name == "sample":
            page.get_by_text("What would you like to explore?").wait_for()
        elif name in {"workflow", "rerun"}:
            button("Build workflow").click()
            run = button("Run 3 steps")
            assert run.is_disabled()
            steps = page.get_by_role("group", name="Analysis steps")
            assert steps.get_by_role("button").count() == 3
            assert steps.get_by_text("14 of 16 observed rows").count() == 2
            steps.get_by_text("13 of 16 complete pairs").wait_for()
            page.get_by_role("checkbox", name="I reviewed all steps").check()
            run.click()
            page.locator(".scatter-surface").wait_for()
            page.get_by_text("All 3 summaries", exact=False).wait_for()
            if name == "rerun":
                compare_workflow_runs(page, button, start)
        elif name == "paired":
            button("Review paired change").click()
            button("Review browser run").click()
            button("Approve & run in browser").click()
            chart = page.locator(".paired-figure")
            chart.wait_for(timeout=30000)
            assert chart.locator("[data-pair]").count() == 13
            chart.focus()
            page.keyboard.press("ArrowRight")
            assert chart.locator(".selected").get_attribute("data-pair") == "1"
            page.keyboard.press("ArrowLeft")
            assert chart.locator(".selected").get_attribute("data-pair") == "16"
            page.mouse.move(1, 1)
            chart.evaluate("el => el.blur()")
            start(".dataset-badge")
        elif name == "fit":
            button("Fit line").click()
            button("Approve and run fit").click()
            page.get_by_role("img", name="Ordinary least squares fit and residuals").wait_for(
                timeout=30000
            )
            start(".fit-view")
        elif name == "table":
            button("View data").click()
            page.get_by_role("table", name="Dataset preview").wait_for()
        elif name in {"bootstrap", "python"}:
            button("Bootstrap").click()
            page.get_by_role("combobox", name="Measurement").select_option("c3")
            page.get_by_role("combobox", name="Missing values").select_option("common")
            page.get_by_role("textbox", name="Unit", exact=True).fill("points")
            button("Review browser run").click()
            approve = button("Approve & run in browser")
            approve.wait_for()
            if name == "bootstrap":
                approve.click()
                button("Notebook ZIP").wait_for(timeout=30000)
                start(".boot-result")
            else:
                start(".python-draft textarea")
        else:
            if name == "distribution":
                field.fill("Summarize Week 8 fatigue. Treat NA as missing.")
            else:
                button(
                    "Compare Week 8 fatigue by Site. Treat NA as missing."
                    if name == "groups"
                    else "Plot Week 8 fatigue versus Baseline fatigue. Treat NA as missing."
                ).click()
            field.press("Enter")
            run = button("Run analysis")
            run.wait_for()
            if name == "review":
                run.scroll_into_view_if_needed()
            else:
                run.click()
                page.locator(
                    {"groups": ".comparison-table", "distribution": ".analysis-chart"}.get(
                        name, ".scatter-surface"
                    )
                ).wait_for()
                start(".inline-analysis h3")
                if name == "saved":
                    button("Save to project").click()
                    button("Save analysis").click()
                    page.get_by_text("Saved in Oncology outcomes", exact=False).wait_for()
                if name in {"history", "saved"}:
                    field.fill("Compare by Site")
                    field.press("Enter")
                    run.click()
                    page.locator(".comparison-table").wait_for()
                if name == "saved":
                    button("Save version").click()
                    button("Save version 2").click()
                    page.get_by_text("Saved in Oncology outcomes", exact=False).wait_for()
                    button("Oncology outcomes").click()
                    page.reload()
                    button("Artifacts").click()
                    page.get_by_text("Earlier versions (1)").click()
                    page.locator(".saved-analysis details button").click()
                    page.get_by_text(
                        "Table fingerprint and recalculated results match", exact=False
                    ).wait_for()
                    button("Back to project").click()
                    page.get_by_text("Earlier versions (1)").click()
                if name == "history":
                    page.get_by_role("button", name="Artifacts").click()
                    button("History").click()
    page.mouse.move(1, 1)
    page.evaluate(
        "async()=>{await document.fonts.ready; await Promise.all(document.getAnimations().filter(a=>a.effect.getTiming().iterations!==Infinity).map(a=>a.finished.catch(()=>{}))) }"
    )


def check_synthesis(page):
    dialog = page.get_by_role("dialog", name="Research synthesis")
    preview = dialog.locator(".synthesis-preview")
    preview.locator('a[href="#paper-2"]').first.click()
    assert preview.evaluate("el => el.scrollTop") > 0
    dialog.locator(".synthesis-notes summary").click()
    dialog.locator("textarea").fill("Separate follow-up visits. <b>Keep this literal</b>")
    save = dialog.get_by_role("button", name="Download HTML")
    with page.expect_download() as saved:
        save.click()
    content = saved.value.path().read_text()
    assert "&lt;b&gt;Keep this literal&lt;/b&gt;" in content
    assert "<script" not in content and "Content-Security-Policy" in content
    assert "Researcher assessment" in content and "Evidence snapshot" in content
    assert "Opposite directions" in content and "Mean fatigue rose by 2 points" in content
    offline = page.context.new_page()
    offline.set_content(content)
    assert offline.locator(".sr-record").count() == 3
    assert offline.locator(".sr-pair").count() == 3
    offline.emulate_media(media="print")
    assert offline.pdf(format="A4").startswith(b"%PDF")
    offline.close()
    dialog.locator("textarea").fill(
        "Keep the two week 8 cohorts separate until treatment timing and scoring direction have been verified."
    )
    with page.expect_download() as example:
        save.click()
    shutil.copyfile(example.value.path(), CACHE / "synthesis-example.html")

    def changed(route):
        response = route.fetch()
        route.fulfill(response=response, json={**response.json(), "digest": "different"})

    page.route("**/synthesis", changed, times=1)
    save.click()
    dialog.get_by_role("alert").filter(has_text="The review changed").wait_for()
    page.route(
        "**/synthesis", lambda route: route.fulfill(status=404, json={"error": "Access ended"})
    )
    save.click()
    dialog.get_by_role("alert").filter(has_text="Could not verify").wait_for()


def saved_plot_history(page, thread, chart):
    """Show the synthetic chart computed by the browser in a completed chat turn."""

    def history(route):
        response = route.fetch()
        data = response.json()
        result = dict(
            data["turns"][0],
            id="00000000-0000-0000-0000-000000000001",
            project_origin=None,
            mode="chat",
            sources=[],
            review=[],
            searches=[],
            question="Differential expression",
            answer="",
            notice="",
            plan={"savedAnalysis": True},
            attachment=chart,
            status="complete",
        )
        data["turns"].append(result)
        route.fulfill(response=response, json=data)

    page.route("**/api/conversations/" + thread, history)


def find_saved_gene(page):
    draft = page.get_by_label("Ask Solvio")
    draft.fill("Show ESR1 on the volcano plot")
    draft.press("Enter")
    page.locator(".chart-choice strong").filter(has_text="ESR1").wait_for()
    assert not draft.input_value()
    draft.fill("Which group has lower expression? @result")
    draft.press("Enter")
    results = page.get_by_role("region", name="Results in this chat")
    lookup = results.get_by_role("searchbox", name="Search saved results")
    lookup.fill("ESR1")
    results.get_by_role("button", name="Ask about selection").wait_for()
    return results, lookup


def check_plot_recall(page, thread, summary, plot, record):
    """Exercise old summary-only turns and modern figures without running a model."""
    chart = summary.copy()
    saved_plot_history(page, thread, chart)
    for stored in (False, True):
        if stored:
            chart["figure"] = plot
            chart["run"] = record
        page.reload()
        page.get_by_text("Saved in chat · No model call", exact=False).wait_for()
        draft = page.get_by_label("Ask Solvio")
        draft.fill("create a differential expression volcano plot")
        draft.press("Enter")
        search = page.get_by_role("searchbox", name="Find gene in chart")
        search.fill("ESR1")
        page.locator(".chart-choice strong").filter(has_text="ESR1").wait_for()
        search.fill("")
        page.get_by_text("600 of 600 genes").wait_for()
        assert not page.get_by_role("dialog").count()
        if not stored:
            page.get_by_text("Rebuilt from the built-in", exact=False).wait_for()

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    # Use the whole saved figure, even when the gene isn't among the summary rows.
    search.fill("GATA3")
    results, lookup = find_saved_gene(page)
    results.get_by_role("button", name="Ask about selection").click()
    assert draft.input_value().strip() == "Which group has lower expression?"
    page.locator(".composer .file").filter(has_text="ESR1").wait_for()
    with page.expect_request("**/api/chat") as sent:
        draft.press("Enter")
    payload = sent.value.post_data_json
    assert payload["analysisRef"] == "00000000-0000-0000-0000-000000000001"
    assert payload["analysisFocus"] == next(
        i for i, g in enumerate(plot["genes"]) if g["name"] == "ESR1"
    )
    assert payload["thread"] == thread and payload["mode"] == "chat" and "attachment" not in payload
    page.reload()
    button("Results in this chat · 1").click()
    lookup.fill("GATA3")
    lookup.press("Enter")
    page.locator(".chart-choice strong").filter(has_text="GATA3").wait_for()
    assert not results.count()
    button("Ask about this result").click()
    draft.fill("Change the log2 fold-change cutoff to 2")
    draft.press("Enter")
    button("Use built-in example").click()
    button("Verify and preview change").click()
    button("Save revision to chat").wait_for()
    assert not page.get_by_role("dialog").count()
    button("Cancel").click()
    page.reload()
    page.get_by_text("Saved in chat · No model call", exact=False).wait_for()
    button("Tools").click()
    button("Data").click()
    page.get_by_role("heading", name="Add data to this chat").wait_for()
    assert page.url.endswith("#" + thread)
    assert not button("Analyze data").count()
    page.get_by_text("Example datasets", exact=True).click()
    page.get_by_role("button", name="Try cohort review").wait_for()
    page.get_by_role("button", name="Try sample data").click()
    button("Choose columns manually").click()
    page.get_by_role("group", name="Columns").get_by_role("button", name="Baseline fatigue").click()
    button("Run summary").click()
    button("Save summary only").wait_for()
    assert not page.get_by_role("dialog").count()
    assert page.locator(".transcript .analysis-draft .analysis-counts").count() == 1
    with page.expect_download() as report:
        button("Analysis JSON").click()
    button("Back to table").click()
    with page.expect_file_chooser() as picker:
        button("Replay analysis").click()
    picker.value.set_files(
        {
            "name": "summary.json",
            "mimeType": "application/json",
            "buffer": report.value.path().read_bytes(),
        }
    )
    button("Recalculate").click()
    page.get_by_text("Table fingerprint and recalculated results match", exact=False).wait_for()
    with page.expect_request("**/api/chat") as sent:
        button("Save summary only").click()
    payload = sent.value.post_data_json
    assert payload["thread"] == thread
    assert payload["attachment"]["run"]["settings"]["kind"] == "table"


def check_skill_workflow(page, name):
    """Save an aggregate, reopen it after a reload and verify the original locally."""

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    expression = name == "expression"
    title = "Breast tumor contrast" if expression else "Overall survival"
    button("Save workflow to project").click()
    page.get_by_label("Workflow name").fill(title)
    with page.expect_request(
        lambda req: req.method == "POST" and req.url.endswith("/artifacts")
    ) as save:
        button("Save workflow").click()
    snapshot = save.value.post_data_json["snapshot"]
    if expression:
        assert snapshot["higher"] == 38 and snapshot["lower"] == 39
        assert set(snapshot["labels"]) == {"c1"} and "GATA3" not in json.dumps(snapshot)
    else:
        assert snapshot["plan"]["comparison"]["covariates"] == [4]
        assert "steps" not in json.dumps(snapshot) and "S36" not in json.dumps(snapshot)
    page.get_by_text("Saved · " + title, exact=False).wait_for()
    button("Oncology outcomes").click()
    page.reload()
    button("Artifacts").click()
    page.get_by_role("button", name=title + " v1").click()
    button("Use built-in example").click()
    button("Review mapped settings").click()
    run = button("Analyze expression" if expression else "Estimate survival")
    run.wait_for()
    assert run.is_disabled()
    page.get_by_role(
        "checkbox", name="I checked independent" if expression else "I checked the time origin"
    ).check()
    run.click()
    page.get_by_text("Original result verified").click()
    page.get_by_role("table", name="Workflow estimates").wait_for()
    button("Save version").click()
    button("Save version 2").click()
    page.get_by_text("Saved · " + title + " · v2", exact=False).wait_for()
    button("Back to project").click()
    page.get_by_role("button", name=title + " v2").click()
    page.get_by_role("combobox", name="Compare with").select_option(index=1)
    page.get_by_text("Same file fingerprint.", exact=False).wait_for()


def check_expression(page):
    """Follow a result to the table and back to a reviewed replay in the same thread."""

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    page.get_by_role("searchbox", name="Search genes").fill("krt5")
    button("KRT5").click()
    assert page.locator(".de-focus h3").inner_text() == "KRT5"
    assert "3.839" in page.locator(".de-focus").inner_text()
    page.get_by_label("Filter direction").select_option("Higher")
    page.get_by_role("spinbutton", name="|log₂ FC|").fill("4")
    button("Apply cutoffs").click()
    assert "0 higher" in page.locator(".de-count").inner_text()
    assert "2.44e" in page.locator(".de-focus").inner_text()
    with page.expect_download() as figure:
        button("Volcano SVG").click()
    svg = figure.value.path().read_text()
    assert "SYNTHETIC EXAMPLE" in svg and "KRT5" in svg
    with page.expect_download() as csv:
        button("All results CSV").click()
    assert len(csv.value.path().read_text().splitlines()) == 601
    with page.expect_download() as run:
        button("Run JSON").click()
    data = run.value.path().read_bytes()
    assert json.loads(data)["counts"]["Other"] == 600
    button("Review settings").click()
    page.locator(".expression input[type=file]").set_input_files(
        {"name": "run.json", "mimeType": "application/json", "buffer": data}
    )
    page.get_by_text("File fingerprint and counts match", exact=False).wait_for()
    assert button("Analyze expression").is_disabled()
    button("Close analysis").click()
    draft = page.get_by_label("Ask Solvio")
    assert draft.input_value().startswith("Create a volcano plot")
    button("Use regular chat").click()
    button("Send message").wait_for()
    draft.fill("/surv")
    draft.press("Enter")
    button("Start Kaplan–Meier survival").wait_for()
    draft.fill("/context")
    draft.press("Enter")
    page.get_by_role("dialog", name="Chat context").wait_for()
    page.keyboard.press("Escape")
    draft.fill("Check the denominator @d")
    draft.press("Enter")
    page.get_by_role("heading", name="Add data to this chat").wait_for()
    assert not page.get_by_role("dialog").count()
    button("Cancel").click()
    assert draft.input_value().strip() == "Check the denominator"

    draft.fill("")
    button("Oncology outcomes").click()
    button("Add project context").wait_for()
    draft.fill("Review the endpoints @p")
    draft.press("Enter")
    page.get_by_role("dialog", name="Project context").wait_for()
    page.keyboard.press("Escape")
    assert draft.input_value().strip() == "Review the endpoints"


def check_cox(page):
    """Check the fitted model, export, curve navigation and review on replay."""
    results = page.locator(".km-inference")
    assert "0.1491" in results.inner_text()
    with page.expect_download() as figure:
        results.get_by_role("button", name="Hazard ratios SVG").click()
    svg = figure.value.path().read_text()
    assert "SYNTHETIC EXAMPLE" in svg and "0.525 [0.214, 1.291]" in svg
    with page.expect_download() as events:
        results.get_by_role("button", name="Comparisons CSV").click()
    csv = events.value.path().read_text()
    assert "Age (years)" in csv and "Log-rank" in csv and "PH score" in csv
    with page.expect_download() as run:
        results.get_by_role("button", name="Run JSON").click()
    data = run.value.path().read_bytes()
    assert json.loads(data)["plan"]["comparison"]["covariates"] == [4]
    page.get_by_role("button", name="Survival curves").click()
    page.get_by_role("table", name="Follow-up summary").wait_for()
    page.get_by_role("button", name="Review settings").click()
    page.get_by_role("checkbox", name="Age (years)").uncheck()
    page.locator(".survival input[type=file]").set_input_files(
        {"name": "model.json", "mimeType": "application/json", "buffer": data}
    )
    page.get_by_text("Recalculation matches", exact=False).wait_for()
    assert page.get_by_role("checkbox", name="Age (years)").is_checked()
    assert page.get_by_role("button", name="Estimate survival").is_disabled()


def check_survival(page):
    """Inspect follow-up between events, export the curve and replay the same file."""
    time = page.get_by_role("textbox", name="Follow-up time")
    time.fill("12.5")
    table = page.get_by_role("table", name="Survival at selected follow-up")
    assert table.locator("tbody tr").first.locator("td").all_text_contents()[:5] == [
        "Cohort A",
        "8",
        "0",
        "0",
        "52.4%",
    ]
    time.fill("25")
    page.get_by_text("Enter a follow-up time", exact=False).wait_for()
    page.get_by_role("slider", name="Inspect follow-up").press("End")
    assert time.input_value() == "24"
    with page.expect_download() as figure:
        page.get_by_role("button", name="Export SVG").click()
    svg = figure.value.path().read_text()
    assert "Number at risk" in svg and "SYNTHETIC EXAMPLE" in svg and "<circle" not in svg
    with page.expect_download() as events:
        page.get_by_role("button", name="Event table CSV").click()
    csv = events.value.path().read_text()
    assert '"Cohort B","24","2","0","2"' in csv and "S36" not in csv
    with page.expect_download() as saved:
        page.get_by_role("button", name="Run JSON").click()
    data = saved.value.path().read_bytes()
    assert [c["median"] for c in json.loads(data)["curves"]] == [14, 22]
    page.get_by_role("button", name="Review settings").click()
    page.locator(".survival input[type=file]").set_input_files(
        {"name": "survival.json", "mimeType": "application/json", "buffer": data}
    )
    page.get_by_text("Recalculation matches", exact=False).wait_for()
    assert page.get_by_role("button", name="Estimate survival").is_disabled()


def check_forest(page):
    """Confirm the figure, row review and replay agree on the same subset."""
    page.get_by_role("checkbox", name="Include row 4").uncheck()
    page.locator(".forest svg text").filter(has_text="5 of 7 studies shown").wait_for()
    with page.expect_download() as figure:
        page.get_by_role("button", name="Export SVG").click()
    svg = figure.value.path().read_text()
    assert svg.count("<circle") == 5 and "SYNTHETIC EXAMPLE" in svg
    assert "Elm 2023" not in svg and "Willow 2025" not in svg
    with page.expect_download() as audit:
        page.get_by_role("button", name="Row review CSV").click()
    csv = audit.value.path().read_text()
    assert "Omitted by reviewer" in csv and "Missing estimate or interval" in csv
    with page.expect_download() as saved:
        page.get_by_role("button", name="Replay JSON").click()
    report = saved.value.path().read_bytes()
    assert json.loads(report)["omitted"] == [4]
    page.get_by_role("button", name="Review settings").click()
    page.get_by_role("checkbox", name="Include row 4").check()
    page.locator(".forest input[type=file]").set_input_files(
        {"name": "forest.json", "mimeType": "application/json", "buffer": report}
    )
    page.get_by_text("Results match this file", exact=False).wait_for()
    assert not page.get_by_role("checkbox", name="Include row 4").is_checked()
    assert page.get_by_role("button", name="Create forest plot").is_disabled()


def check_skills(page):
    """Exercise the two direct paths without model access or external requests."""
    page.locator(".skill-item").filter(has_text="Compare studies").click()
    page.get_by_role("combobox", name="Project", exact=True).select_option(
        label="Oncology outcomes"
    )
    page.get_by_role("checkbox", name="Select").first.check()
    page.get_by_role("button", name="Open evidence table").click()
    table = page.get_by_role("dialog", name="Evidence table")
    table.get_by_text("Compare studies · v1").wait_for()
    with page.expect_download() as evidence:
        table.get_by_role("button", name="CSV").click()
    assert "compare_studies v1" in evidence.value.path().read_text()
    table.get_by_title("Close").click()
    page.get_by_role("button", name="All skills").click()
    page.locator(".skill-item").filter(has_text="Check paired outcomes").click()
    page.get_by_role("button", name="Try 16 synthetic oncology participants").click()
    page.get_by_text("16 unique participant IDs", exact=False).wait_for()
    review = page.get_by_role("button", name="Review browser run")
    assert review.is_disabled()
    confirm = page.locator(".skill-confirm input")
    confirm.check()
    assert review.is_enabled()
    participant = page.get_by_role("combobox", name="Participant ID")
    participant.select_option("c4")
    page.get_by_text("Repeated participant ID", exact=False).wait_for()
    assert review.is_disabled() and not confirm.is_checked()
    participant.select_option("c1")
    confirm.check()
    review.click()
    page.get_by_role("button", name="Approve & run in browser").click()
    chart = page.locator(".paired-figure")
    chart.wait_for(timeout=30000)
    assert chart.locator("[data-pair]").count() == 13
    page.get_by_text("16 unique participant IDs checked", exact=False).wait_for()
    with page.expect_download() as download:
        page.get_by_role("button", name="Run JSON", exact=True).click()
    run = json.loads(download.value.path().read_text())
    assert run["skill"] == dict(id="paired_outcomes", version=1, participants=16, idColumn=0)
    assert run["selection"]["included"] == 13 and run["selection"]["excluded"] == 3


def capture(names):
    CACHE.mkdir(parents=True, exist_ok=True)
    fingerprint = stamp()
    with tempfile.TemporaryDirectory(prefix="solvio-demo-") as tmp:
        root = Path(tmp)
        for name in sources():
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        (root / ".demo-root").touch()
        shutil.copyfile(HERE / "demo.py", root / "demo.py")
        shutil.copyfile(HERE / "answers.py", root / "answers.py")
        shutil.copytree(HERE / "answers", root / "answers")
        shutil.copytree(HERE / "files", root / "files")
        (root / "frontend/node_modules").symlink_to(
            ROOT / "frontend/node_modules", target_is_directory=True
        )
        env = {
            "PATH": os.environ["PATH"],
            "HOME": tmp,
            "SOLVIO_CLOUD_ONLY": "1",
            "SOLVIO_INLINE_WORKER": "0",
            "SOLVIO_BASE_URL": "http://127.0.0.1:1",
            "PYTHON_DOTENV_DISABLED": "1",
            "npm_config_update_notifier": "false",
            "UV_CACHE_DIR": str(root / "uv-cache"),
        }
        subprocess.run(
            ["npm", "run", "build", "--prefix", "frontend"],
            cwd=root,
            env=env,
            check=True,
        )
        process = subprocess.Popen(
            ["uv", "run", "--offline", "--no-project", "--python", sys.executable, "demo.py"],
            cwd=root,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
        )
        try:
            first = process.stdout.readline()
            if not first:
                raise RuntimeError("Demo application failed to start")
            port, thread, session, admin_session, analyst, lab = json.loads(first)
            origin = f"http://127.0.0.1:{port}"
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                # Save new project records, submit screening and change defaults after other
                # scenes. An unfinished upload stays in the list of files, so it comes last.
                order = {
                    "expression": 8,
                    "cox": 8,
                    "rerun": 1,
                    "templates": 1,
                    "fields": 2,
                    "reviewed": 3,
                    "screening": 4,
                    "watches": 5,
                    "sitecontext": 6,
                    "bigupload": 7,
                    "branding": 9,
                    "workercommand": 10,
                }
                for name in sorted(names, key=lambda item: order.get(item, 0)):
                    images = {}
                    for size, (w, h) in SIZES.items():
                        context = browser.new_context(
                            viewport={"width": w, "height": h},
                            locale="en-US",
                            timezone_id="UTC",
                            reduced_motion="reduce",
                            service_workers="block",
                        )
                        context.route(
                            "**/*",
                            lambda route: (
                                route.continue_()
                                if route.request.url.startswith(origin + "/")
                                else route.abort()
                            ),
                        )
                        context.add_cookies(
                            [
                                {
                                    "url": origin,
                                    "name": "solvio_session",
                                    "value": analyst
                                    if name in STORED
                                    else admin_session
                                    if name in ("branding", *WORKERS)
                                    else session,
                                }
                            ]
                        )
                        page = context.new_page()
                        page.set_default_timeout(10000)
                        page.on("pageerror", lambda err: print(err, file=sys.stderr))
                        if name in STORED:
                            # The page of a lab, or the researcher's own workspace.
                            page.goto(origin + (f"/?lab={lab}" if name == "filespage" else "/"))
                        else:
                            page.goto(origin + "/#" + thread)
                        try:
                            editor = scene(page, name, root)
                        except Exception:
                            print(page.locator("body").inner_text()[-900:], file=sys.stderr)
                            raise
                        path = CACHE / f"{name}-{size}.png"
                        target = editor if name == "branding" else page
                        data = target.screenshot(
                            path=path,
                            animations="disabled",
                            caret="hide",
                            clip=around(page.get_by_role("dialog")) if name in WORKERS else None,
                        )
                        if name == "donorchat":
                            page.route(
                                "**/api/chat",
                                lambda route: route.fulfill(
                                    status=400, json={"error": "Demo capture only"}
                                ),
                            )
                            with page.expect_request("**/api/chat") as sent:
                                page.get_by_title("Send message").click()
                            payload = sent.value.post_data_json
                            assert payload["analysisFocus"] == 1 and payload["analysisRef"]
                            assert "attachment" not in payload
                            page.reload()
                            page.get_by_role("group", name="Paired change chart").wait_for()
                            draft = page.get_by_label("Ask Solvio")
                            draft.fill("Show the paired change chart again")
                            draft.press("Enter")
                            assert (
                                not draft.input_value() and not page.get_by_role("dialog").count()
                            )
                        if name == "resultchat":
                            page.route(
                                "**/api/chat",
                                lambda route: route.fulfill(
                                    status=400, json={"error": "Demo capture only"}
                                ),
                            )
                            page.get_by_text("Review summary and settings").click()
                            replay = page.get_by_role("checkbox", name="Save settings for replay")
                            assert replay.is_checked()
                            replay.uncheck()
                            with page.expect_request("**/api/chat") as sent:
                                page.get_by_role("button", name="Save summary only").click()
                            payload = sent.value.post_data_json
                            assert payload["mode"] == "chat" and payload["thread"] == thread
                            attachment = payload["attachment"]
                            assert set(attachment) == {"name", "chart", "text"}
                            assert attachment["name"] == "analysis.txt"
                            assert len(attachment["chart"]["rows"]) == 5
                            assert attachment["chart"]["synthetic"]
                            assert "GATA3" in attachment["text"]
                            assert "38 higher · 39 lower" in attachment["text"]
                            replay.check()
                            page.get_by_text("Review summary and settings").click()
                            with page.expect_request("**/api/chat") as sent:
                                page.get_by_role("button", name="Save chart to chat").click()
                            record = sent.value.post_data_json["attachment"]["run"]
                            assert set(record) == {"input", "output", "settings", "version"}
                            assert record["version"] == "solvio.chat-run.v1"
                            assert record["settings"]["kind"] == "expression"
                            assert len(record["input"]) == len(record["output"]) == 64
                            plot = sent.value.post_data_json["attachment"]["figure"]
                            assert plot["kind"] == "volcano" and len(plot["genes"]) == 600
                            assert set(plot["genes"][0]) == {"name", "effect", "p", "adjusted"}
                            check_plot_recall(page, thread, attachment, plot, record)
                        if name == "reviewer":
                            # Inspect the browser payload without starting a job.
                            page.route(
                                "**/api/chat",
                                lambda route: route.fulfill(
                                    status=400, json={"error": "Demo capture only"}
                                ),
                            )
                            with page.expect_request("**/api/chat") as sent:
                                page.get_by_title("Send message").click()
                            payload = sent.value.post_data_json
                            selection = payload["reviewer"]
                            assert payload["route"] == "default" and payload["mode"] == "deep"
                            assert (
                                selection["route"] == "openai"
                                and selection["reasoning"] == "medium"
                            )
                            assert len(selection["version"]) == 64
                        if name == "branding":
                            with editor.expect_response(
                                lambda response: response.request.method == "POST"
                            ) as saved:
                                editor.locator('input[name="_save"]').click()
                            assert saved.value.status == 302
                            assert saved.value.request.headers.get("origin") == origin
                            editor.wait_for_url(origin + "/admin/solvio/branding/", timeout=5000)
                            page.reload()
                            page.locator(".brand").filter(
                                has_text="Example Research Center"
                            ).wait_for()
                            page.emulate_media(color_scheme="dark")
                            page.locator("html[data-mode=dark]").wait_for()
                            assert (
                                page.locator("html").evaluate(
                                    "el => el.style.getPropertyValue('--accent')"
                                )
                                == "#93beff"
                            )
                        if name == "appearance":
                            page.reload()
                            page.locator("html[data-mode=dark]").wait_for()
                            assert (
                                page.locator("html").evaluate(
                                    "el => el.style.getPropertyValue('--accent')"
                                )
                                == "#cea6ff"
                            )
                        if name == "templates":
                            page.get_by_role("button", name="Use questions").click()
                            page.get_by_role(
                                "button", name="Preview extraction", exact=True
                            ).click()
                            page.locator(".study-questions").get_by_text(
                                "Measurement scale", exact=True
                            ).wait_for()
                            page.get_by_role("button", name="Edit fields").click()
                            page.get_by_role("button", name="Save for manual review").click()
                            page.locator(".study-scroll").get_by_text(
                                "Fatigue score change", exact=False
                            ).first.wait_for()
                            page.get_by_role("button", name="Templates", exact=True).click()
                            page.get_by_role(
                                "button", name="Remove Fatigue outcomes after treatment"
                            ).click()
                            page.get_by_role("button", name="Remove template", exact=True).click()
                            page.get_by_text("Template removed.", exact=False).wait_for()
                            page.get_by_role("button", name="Back to comparison").click()
                            with page.expect_download() as download:
                                page.get_by_role("button", name="CSV", exact=True).click()
                            assert (
                                download.value.path()
                                .read_text()
                                .count('"Fatigue outcomes after treatment"')
                                == 4
                            )
                        if name == "fields":
                            page.get_by_role("button", name="Save for manual review").click()
                            row = page.locator(".study-scroll tbody tr").filter(
                                has_text="Follow-up denominator"
                            )
                            row.get_by_role("button").first.click()
                            page.get_by_role("radio").nth(2).check()
                            page.get_by_role("button", name="Save review").click()
                            row.get_by_text("Verified · §3").wait_for()
                            with page.expect_download() as download:
                                page.get_by_role("button", name="CSV", exact=True).click()
                            csv = download.value.path().read_text()
                            assert "contributed paired scores" in csv and "Assessment timing" in csv
                            assert (
                                '"Follow-up denominator","Verified","3","Of 120 enrolled, 96 provided paired scores."'
                                in csv
                            )
                        if name == "watches":

                            def watch_button(label, page=page):
                                return page.get_by_role("button", name=label, exact=True)

                            history = page.locator(".watch-history")
                            summary = history.locator(":scope > summary")
                            assert "1 partial" in summary.inner_text()
                            summary.click()
                            history.get_by_text("All matches checked", exact=True).wait_for()
                            earlier = history.locator(".coverage-partial")
                            earlier.get_by_text("1 of 4 checked", exact=False).wait_for()
                            earlier.locator("summary").click()
                            assert "[crdt]" in earlier.locator("code").inner_text()
                            with page.expect_download() as exported:
                                watch_button("Coverage CSV").click()
                            csv = exported.value.path().read_text()
                            assert '"partial","4","1"' in csv and '"checked","3","3"' in csv
                            assert "cancer survivorship AND fatigue" in csv and "DEMO-" not in csv
                            page.get_by_text("2 new", exact=True).wait_for()
                            summary.click()
                            watch_button("Add to library").first.click()
                            page.get_by_text("In library", exact=True).first.wait_for()
                            watch_button("Mark seen").click()
                            page.get_by_text("Digest marked as seen", exact=False).wait_for()
                            watch_button("Pause").click()
                            watch_button("Resume").click()
                            assert watch_button("Resume watch").is_disabled()
                            page.get_by_role("checkbox", name="I approve these recurring").check()
                            watch_button("Resume watch").click()
                            page.get_by_text("Watch resumed.", exact=False).wait_for()
                            watch_button("New watch").click()
                            page.get_by_label("Search terms", exact=True).fill(
                                "oncology, fatigue, missing data"
                            )
                            page.get_by_label("Check frequency").select_option("1")
                            assert watch_button("Start watch").is_disabled()
                            page.get_by_role("checkbox", name="I approve these recurring").check()
                            watch_button("Start watch").click()
                            page.get_by_text("First check queued.", exact=True).wait_for()
                            page.get_by_text(
                                "oncology AND fatigue AND missing data", exact=True
                            ).wait_for()
                        if name == "sitecontext":
                            # Exercise the real queue only in the disposable, workerless demo.
                            page.get_by_label("Ask Solvio").fill("Draft for lab meeting")
                            recheck = page.locator(".recheck")
                            recheck.locator("summary").click()
                            picker = recheck.get_by_label("Citation reviewer")
                            assert picker.input_value() == "anthropic"
                            picker.select_option("openai")
                            recheck.get_by_label("Reviewer reasoning").select_option("high")
                            with page.expect_response("**/recheck") as response:
                                recheck.get_by_role("button", name="Run citation check").click()
                            assert response.value.status == 202
                            payload = response.value.request.post_data_json
                            assert set(payload) == {"latest", "reviewer"}
                            assert (
                                payload["reviewer"]["route"] == "openai"
                                and payload["reviewer"]["reasoning"] == "high"
                            )
                            page.get_by_role("button", name="View original answer").click()
                            assert (
                                page.get_by_label("Ask Solvio").input_value()
                                == "Draft for lab meeting"
                            )
                        if name in ("citations", "sitecontext"):
                            page.get_by_role(
                                "button", name="Inspect PubMed source 1", exact=True
                            ).click()
                            page.locator(".record.selected .excerpt").filter(
                                has_text="at week 8" if name == "citations" else "Satellite clinics"
                            ).wait_for()
                        if name == "synthesis":
                            check_synthesis(page)
                        if name == "comparison":
                            page.locator(".cross-study").get_by_role(
                                "button", name="Open excerpt [2]"
                            ).click()
                            page.locator(".record.selected .excerpt").filter(
                                has_text="64 participants"
                            ).wait_for()
                        if name == "outcomes":
                            page.get_by_role("button", name="Open excerpt [1]").click()
                            page.locator(".record.selected .excerpt").filter(
                                has_text="120 adults"
                            ).wait_for()
                        if name == "funding":
                            page.locator(".award-scroll tbody button").first.click()
                            page.locator(".record.selected").filter(has_text="DEMO-01").wait_for()
                        if name == "sources":
                            page.get_by_role("button", name="Apply sources").click()
                            page.get_by_role("button", name="Web on", exact=True).wait_for()
                        if name == "adjudication":
                            page.get_by_role("button", name="Resolve disagreement").click()
                            page.get_by_text("Resolved · Verified · §3").wait_for()
                            with page.expect_download() as download:
                                page.get_by_role("button", name="Printable brief").click()
                            html = download.value.path().read_text()
                            assert (
                                "Enrollment count at baseline." in html
                                and "Analysis count for paired change." in html
                            )
                        if name == "workflow":
                            check_table_manifest(page)
                        if name == "expression":
                            check_expression(page)
                        if name == "cox":
                            check_cox(page)
                        if name in {"expression", "cox"}:
                            page.goto(origin + "/#" + thread)
                            page.reload()
                            scene(page, name, root)
                            check_skill_workflow(page, name)
                        if name == "survival":
                            check_survival(page)
                        if name == "forest":
                            check_forest(page)
                        if name == "skills":
                            check_skills(page)
                        if name == "prompts":
                            page.get_by_role("button", name="Outcomes & follow-up").click()
                            assert (
                                page.get_by_role(
                                    "combobox", name="Extraction template"
                                ).input_value()
                                == "outcomes"
                            )
                            assert page.get_by_label(
                                "Screen studies before extraction"
                            ).is_checked()
                        if name == "screening":
                            # The disposable server has no worker. Only save the decision.
                            page.get_by_role("button", name="Save decisions and synthesize").click()
                            page.get_by_text("Study screening ·", exact=False).click()
                            with page.expect_download() as download:
                                page.get_by_role("button", name="Screening log CSV").click()
                            log = download.value.path().read_text()
                            assert '"Included"' in log and '"Excluded","Outcome"' in log
                        images[size] = hashlib.sha256(data).hexdigest()
                        print("Captured", path.name, flush=True)
                        context.close()
                    (CACHE / f"{name}.json").write_text(
                        json.dumps(dict(source=fingerprint, images=images, page=SCENES[name][0]))
                    )
                browser.close()
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("scenes", nargs="*")
    parser.add_argument(
        "--readme", action="store_true", help="Refresh the README with the dose–response answer"
    )
    args = parser.parse_args()
    if set(args.scenes) - SCENES.keys():
        parser.error("Choose from " + ", ".join(SCENES))
    if args.readme and args.scenes:
        parser.error("Use --readme on its own")
    capture(["curves"] if args.readme else args.scenes or SCENES)
    if args.readme:
        shutil.copyfile(CACHE / "curves-desktop.png", ROOT / "docs/images/solvio.png")
