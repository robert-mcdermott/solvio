"""Opt-in cloud evaluation of tool choices. Never runs a proposed search or analysis."""

import os
import time

import pytest
from django.conf import settings

from solvio.catalog import routes
from solvio.search_policy import signature

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(os.environ.get("SOLVIO_TEST_CHAT_ROUTING") != "1", reason="live model"),
]

CASES = [
    (
        "Plot the correlation between exercise duration and sleep in my CSV, then compare the result with published studies.",
        "plan_browser+PubMed",
    ),
    (
        "Make a volcano plot from my normalized log2 gene expression table with two independent groups and compare a finding with the literature.",
        "differential_expression+PubMed",
    ),
    (
        "Which transcripts stand out between my two independent sets of normalized log2 samples?",
        "differential_expression",
    ),
    (
        "My table has normalized log2 protein intensities for two independent groups. Check sample quality.",
        "proteomics",
    ),
    ("I have right-censored follow-up times and events. Plot survival by cohort.", "kaplan_meier"),
    ("Show me how baseline relates to age in my CSV with a scatter plot.", "plan_browser"),
    (
        "Summarize baseline, count sites and plot baseline against final scores in my spreadsheet.",
        "plan_workflow",
    ),
    ("What trials are recruiting at Stanford University?", "ClinicalTrials.gov"),
    ("Find NIH grants awarded to Stanford University.", "NIH RePORTER"),
    (
        "Investigate conflicting published results on exercise and sleep duration and follow up on gaps.",
        "investigate",
    ),
    ("Can you analyze my data?", "clarify"),
    ("Please run nf-core/ampliseq", "unsupported"),
]


@pytest.mark.parametrize(("goal", "expected"), CASES, ids=[item[1] for item in CASES])
def test_live_tool_choice(client, goal, expected):
    route = routes()["default"]
    assert settings.CLOUD_ONLY and route.cloud and settings.GUESTS
    payload = {
        "target": "chat",
        "route": route.id,
        "provider": route.provider,
        "model": route.model,
        "modelVersion": route.fingerprint,
        "reasoning": "off" if route.accepts("off") else "default",
        "searchPolicy": signature(),
        "question": goal,
    }
    for attempt in range(2):
        response = client.post("/api/analysis/plan", payload, content_type="application/json")
        if response.status_code != 429 or attempt:
            break
        # The chat planner permits ten requests per minute, including in the test app.
        time.sleep(61)
    assert response.status_code == 200, response.content
    plan = response.json()["plan"]
    if expected == "clarify":
        assert plan["id"] in {"input", "design", "goal"}
    elif plan["kind"] == "search":
        assert plan["sources"] == [expected]
    else:
        assert plan["id"] + ("+PubMed" if plan.get("evidence") else "") == expected
