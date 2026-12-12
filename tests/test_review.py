import json

import pytest

from solvio import evidence, review


@pytest.mark.parametrize(
    ("quote", "index", "verdict", "expected"),
    [
        ("The publication included thirty participants.", 0, "support", "support"),
        ("An invented quotation lacking a source.", 0, "support", "unclear"),
        ("The publication included thirty participants.", 1, "support", "unclear"),
        ("The publication included thirty participants.", 0, "conflict", "conflict"),
        ("thirty", 0, "conflict", "unclear"),
        ("The publication included thirty participants.", 0, "suggestion", "unclear"),
    ],
)
def test_quote_matching(quote, index, verdict, expected):
    rows = review.validate_review(
        review.cited_claims("Thirty participants were included [1]."),
        [{"excerpt": "The publication included thirty participants."}],
        json.dumps([dict(index=index, quote=quote, verdict=verdict)]),
    )
    assert rows[0]["verdict"] == expected
    assert bool(rows[0]["quote"]) == (expected != "unclear")


def test_duplicate_and_failed_sources():
    item = dict(doi="10.1111/example", key="one")
    traces, records, warning = evidence.combine(
        [
            ([dict(kind="A", count=1)], [item]),
            ([dict(kind="B", count=1)], [dict(key="two", doi="10.1111/EXAMPLE")]),
            ([dict(kind="C", count=None, error="Rate limited")], []),
        ]
    )
    assert [s["citations"] for s in traces] == [[1], [1], []]
    assert records == [item] and traces[1]["duplicates"] == 1 and "Rate limited" in warning


async def test_explicit_plan(monkeypatch):
    async def fake(*args):
        return ["BRCA1", "breast cancer"], True

    monkeypatch.setattr(evidence, "plan", fake)
    assert (await evidence.prepare("deep", "example", [], [], None))["sources"] == [
        "PubMed Central",
        "PubMed",
        "ClinicalTrials.gov",
    ]
    assert (await evidence.prepare("research", "example", [], ["Ensembl"], None))["sources"] == [
        "Ensembl"
    ]


async def test_pmc_restricts_excerpts():
    import httpx

    from solvio.sources import PMC

    xml = b"<article><body><sec><title>Methods</title><p>Excluded.</p></sec><sec><title>Results</title><p>Retained.</p></sec></body></article>"

    def mock(req):
        if req.url.path.endswith("/search"):
            return httpx.Response(
                200,
                json={
                    "hitCount": 2,
                    "resultList": {
                        "result": [
                            {"pmcid": "untrusted/url", "isOpenAccess": "Y"},
                            {
                                "pmcid": "PMC1234",
                                "pmid": "234",
                                "pubYear": "2018",
                                "title": "Paper",
                                "isOpenAccess": "Y",
                            },
                        ]
                    },
                },
            )
        assert req.url.path.endswith("/PMC1234/fullTextXML")
        return httpx.Response(200, content=xml)

    async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
        trace, (row,) = await evidence.search(client, PMC, ["example"])
        assert trace["requests"] == 2
    assert row["publicationYear"] == 2018 and row["pmid"] == "234"
    assert row["excerpt"] == "Results — Retained."


async def test_reviewer_rejects_invented_text(monkeypatch):
    from types import SimpleNamespace

    async def false_quote(*args, **kwargs):
        yield '[{"index":0,"verdict":"support","quote":"A fabricated passage in a record."}]'

    monkeypatch.setattr(review, "generate", false_quote)
    claims, notice = await review.assess(
        SimpleNamespace(answer="Claim [1]", sources=[{"kind": "study", "excerpt": "Other data"}]),
        SimpleNamespace(levels=[]),
    )
    assert not notice and claims[0]["verdict"] == "unclear" and not claims[0]["quote"]
