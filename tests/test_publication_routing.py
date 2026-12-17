from datetime import date

import pytest

from solvio import evidence, publication_dates, pubmed_inventory
from solvio.ncbi import NCBI
from solvio.search_http import EUROPE
from solvio.sources import PMC, PUBMED

QUESTION = (
    "What articles were published by researchers from the Example Cancer Center in the past year?"
)
PROPOSAL = {"affiliation": "Example Cancer Center", "topics": []}


@pytest.mark.parametrize(
    "question,expected",
    [
        ("Recent papers in the past year", ["2023-02-28", "2024-02-29"]),
        ("Papers published last year", ["2023-01-01", "2023-12-31"]),
        ("Articles from the last 12 months", ["2023-02-28", "2024-02-29"]),
        ("Studies published over the last 30 days", ["2024-01-31", "2024-02-29"]),
        ("Papers on patients diagnosed in the past year", None),
        ("How many grants in the past year?", None),
        ("Summarize the last year of symptoms", None),
    ],
)
def test_publication_period(question, expected):
    assert publication_dates.window(question, date(2024, 2, 29)) == expected


def test_annual_inventory_recognizes_rolling_window_without_relaxing_scope():
    spec = pubmed_inventory.scope(PROPOSAL, QUESTION, [])
    assert spec["dates"] == publication_dates.window(QUESTION)
    assert pubmed_inventory.describe(spec).endswith("[dp]")
    for changes in [
        {"dates": ["a[dp]", "b"]},
        {"years": [2024, 2025]},
        {"dates": ["2025-02-01", "2025-01-01"]},
    ]:
        with pytest.raises(ValueError):
            pubmed_inventory.validate(spec | changes)


async def test_reviewed_affiliation_keeps_field_and_date_on_both_services(monkeypatch):
    async def proposal(prompt, question, previous, route):
        return PROPOSAL

    monkeypatch.setattr(evidence, "proposal", proposal)
    available = {PUBMED: NCBI, PMC: EUROPE}
    plan = await evidence.prepare("research", QUESTION, [], list(available), None)
    queries = evidence.preview_search(plan, available)
    assert all("retry" not in q for q in queries)
    ncbi, europe = (q["query"] for q in queries)
    assert '"Example Cancer Center"[Affiliation]' in ncbi and "[dp]" in ncbi
    assert 'AFF:"Example Cancer Center"' in europe and "FIRST_PDATE:" in europe
    seen = []

    async def run(self):
        seen.append(self.query)
        return 0, []

    monkeypatch.setattr(evidence.PublicSearch, "run", run)
    assert len([result async for result in evidence.collect(plan, {})]) == 2
    assert sorted(seen) == sorted([ncbi, europe])
    assert not await evidence.prepare("papers", QUESTION.replace("Example", "Other"), [], [], None)


async def test_topic_retry_uses_frozen_bounds_and_only_filters_publications(monkeypatch):
    async def plan(*args):
        return ["artificial intelligence", "medical imaging", "segmentation"], False

    monkeypatch.setattr(evidence, "plan", plan)
    planned = await evidence.prepare(
        "papers", "What papers on medical imaging were published in the past year?", [], [], None
    )
    planned["publicationDates"] = ["2024-06-01", "2025-06-01"]
    (preview,) = evidence.preview_search(planned, {PUBMED: NCBI})
    queries = []

    async def run(self):
        queries.append(self.query)
        return 0, []

    monkeypatch.setattr(evidence.PublicSearch, "run", run)
    results = [r async for r in evidence.collect(planned, {})]
    assert len(results) == 1 and queries == [preview["query"], preview["retry"]]
    assert all(q.endswith("2024/06/01:2025/06/01[dp]") for q in queries)


@pytest.mark.parametrize(
    "question,expected",
    [
        (QUESTION, True),
        ("Papers from Example University on hospital readmission", True),
        ("Research papers from University of Example", True),
        ("Recent articles by Example Institute researchers", True),
        ("Find papers from the past year on foundation models", False),
        ("Studies of hospital stays by age group", False),
        ("Find new articles on readmissions by hospital", False),
    ],
)
def test_author_organization_is_separate_from_topic(question, expected):
    assert pubmed_inventory.institution_request(question) is expected
