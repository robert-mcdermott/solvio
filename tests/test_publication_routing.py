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
        return ["artificial intelligence", "medical imaging", "segmentation"], None, []

    monkeypatch.setattr(evidence, "plan", plan)
    planned = await evidence.prepare(
        "papers",
        "What papers on artificial intelligence and medical imaging were published in the past year?",
        [],
        [],
        None,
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


TOPIC = "Which recent studies examined transportation barriers to colorectal cancer screening?"
TERMS = ["colorectal cancer screening", "screening adherence", "transportation barriers"]


@pytest.mark.parametrize(
    "question",
    [
        "Find papers on transportation barriers and colorectal cancer screening adherence",
        "Find studies on transportation barriers to colorectal cancer screening in rural clinics",
        "Find articles on transportation barriers to colorectal cancer screening without reminders",
        "Find studies on transportation barriers to colorectal cancer screening after 2022",
        "Find studies on travel obstacles to colorectal cancer screening",
        "Find papers on transportation barriers OR colorectal cancer screening",
        "Which of those studies measured adherence?",
    ],
)
def test_no_automatic_term_removal_for_unresolved_scope(question):
    assert not evidence.optional_concept(question, TERMS)


@pytest.mark.parametrize("count", [None, 0, 1, 2, 3, 80])
async def test_sparse_topic_search_keeps_originals_and_bounds(monkeypatch, count):
    async def plan(*args):
        return TERMS, None, []

    calls = []

    async def run(self):
        calls.append(self.query)
        if count is None:
            raise TimeoutError
        if len(calls) == 1:
            ids = range(1, min(count, 6) + 1)
        else:
            # Deliberately put a duplicate at the end, after the chat limit.
            ids = [3, 4, 5, 6, 7, 1]
        return count if len(calls) == 1 else 14, [
            dict(pmid=str(uid), title="Example study", abstractText="Example findings")
            for uid in ids
        ]

    monkeypatch.setattr(evidence, "plan", plan)
    monkeypatch.setattr(evidence.PublicSearch, "run", run)
    planned = await evidence.prepare("research", TOPIC, [], [], None)
    planned["publicationDates"] = ["2024-06-01", "2025-06-01"]
    (preview,) = evidence.preview_search(planned, {PUBMED: NCBI})
    assert preview["retryAtMost"] == 2
    assert preview["retry"] == (
        "(colorectal cancer screening AND transportation barriers) AND hasabstract"
        " AND 2024/06/01:2025/06/01[dp]"
    )
    result = [batch async for _, batch in evidence.collect(planned, {})]
    traces, sources, notice = evidence.combine(result)
    if count is None or count > 2:
        assert calls == [preview["query"]]
        assert bool(notice) == (count is None)
        return
    assert calls == [preview["query"], preview["retry"]]
    assert not notice and len(sources) == len({r["key"] for r in sources}) == 6
    assert [r["key"] for r in sources[:count]] == [f"PMID {i + 1}" for i in range(count)]
    assert [t["kept"] for t in traces] == [count, 6 - count]
    assert traces[-1]["duplicates"] == int(count > 0)
    assert traces[-1]["additionalRecords"] == list(range(count + 1, 7))
    assert traces[-1]["expandedWithout"] == "screening adherence"
    assert not [item async for item in evidence.collect(planned, {PUBMED: result[0]})]


async def test_explicit_third_term_is_required_even_at_zero(monkeypatch):
    async def plan(*args):
        return TERMS, None, []

    calls = []

    async def run(self):
        calls.append(self.query)
        return 0, []

    monkeypatch.setattr(evidence, "plan", plan)
    monkeypatch.setattr(evidence.PublicSearch, "run", run)
    question = "Find papers on colorectal cancer screening, screening adherence and transportation barriers"
    planned = await evidence.prepare("papers", question, [], [], None)
    (preview,) = evidence.preview_search(planned, {PUBMED: NCBI})
    assert "retry" not in preview
    assert len([item async for item in evidence.collect(planned, {})]) == 1
    assert calls == [preview["query"]]


async def test_broader_search_outage_keeps_original_evidence(monkeypatch):
    async def run(self):
        if "adherence" not in self.query:
            raise TimeoutError
        return 1, [dict(pmid="123", title="Original study", abstractText="Original abstract")]

    monkeypatch.setattr(evidence.PublicSearch, "run", run)
    result = await evidence.retrieve(PUBMED, TERMS, optional=TERMS[1])
    traces, sources, notice = evidence.combine([result])
    assert [t["count"] for t in traces] == [1, None]
    assert [t["citations"] for t in traces] == [[1], []]
    assert [r["key"] for r in sources] == ["PMID 123"]
    assert "broader" in notice and "unknown" in notice


def test_exclusions_from_broader_lookup_apply_to_originals():
    attempts = [
        dict(kind=PUBMED, count=2),
        dict(
            kind=PUBMED,
            count=10,
            initialRecords=2,
            completeTextMatches=3,
            expandedWithout="access",
            excludedPmids=["1"],
        ),
    ]
    records = [dict(key=f"PMID {i}") for i in (1, 2, 3, 2)]
    traces, sources, _ = evidence.combine([(attempts, records)])
    assert [r["key"] for r in sources] == ["PMID 2", "PMID 3"]
    assert traces[0]["excludedMatches"] == 1
    assert traces[1]["additionalRecords"] == [2]
    assert traces[1]["citations"] == [2, 1]


async def test_literal_coverage_prioritizes_new_papers_and_marks_partial_matches(monkeypatch):
    async def run(self):
        if "adherence" in self.query:
            return 1, [dict(pmid="1", title="First paper", abstractText="Original evidence")]
        return 8, [
            dict(pmid=str(uid), title="Colorectal cancer screening", abstractText=abstract)
            for uid, abstract in [
                (2, "Transport across a membrane barrier"),
                (3, "Transportation costs were barriers"),
                (4, "Travel time"),
                (5, "Barriers include transportation"),
                (6, "Screening uptake"),
                (7, "Transportation barriers"),
            ]
        ]

    monkeypatch.setattr(evidence.PublicSearch, "run", run)
    result = await evidence.retrieve(PUBMED, TERMS, optional=TERMS[1])
    traces, sources, _ = evidence.combine([result])
    assert [row["key"] for row in sources] == [f"PMID {i}" for i in (1, 3, 5, 7, 2, 4)]
    assert traces[1]["partialTextMatches"] == [5, 6]
