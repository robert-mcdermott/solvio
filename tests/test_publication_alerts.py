import json
from types import SimpleNamespace

import httpx
import pytest

from solvio import evidence, ncbi, review, topic_screen
from solvio.publications import publication_alerts
from solvio.sources import PMC, PUBMED

ARTICLE = {
    "pmid": "123",
    "title": "A survey",
    "abstractText": "Response at follow-up was recorded.",
}


def linked(relation, uid="456", source="MED"):
    return ARTICLE | {
        "commentCorrectionList": {
            "commentCorrection": [{"type": relation, "source": source, "id": uid}]
        }
    }


@pytest.mark.parametrize(
    ("relation", "label"),
    [
        ("ErratumIn", "correction"),
        ("ExpressionOfConcernIn", "concern"),
        ("CorrectedandRepublishedIn", "replacement"),
        ("UpdateIn", "update"),
        ("RetractedandRepublishedFrom", "revised"),
    ],
)
def test_ncbi_and_europe_routes_agree(relation, label):
    raw = f"""<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID>
    <Article><ArticleTitle>A survey</ArticleTitle></Article>
    <CommentsCorrectionsList><CommentsCorrections RefType="{relation}"><PMID>456</PMID>
    </CommentsCorrections></CommentsCorrectionsList></MedlineCitation></PubmedArticle></PubmedArticleSet>"""
    (row,) = ncbi.articles(raw.encode(), ["123"])
    expected = [{"kind": label, "pmid": "456"}]
    assert evidence.publication(row)["publicationAlerts"] == expected
    assert publication_alerts(linked(relation)) == expected


def test_notice_outside_later_shortlist_still_flags_an_earlier_citation():
    first = evidence.publication(ARTICLE)
    other = [evidence.publication(ARTICLE | {"pmid": str(i)}) for i in range(1, 7)]
    revised = evidence.publication(linked("ExpressionOfConcernIn"))
    ranked, candidates = topic_screen.rank([revised, *other], ["survey"])
    assert ranked[-1] == revised
    base = {"kind": PUBMED, "count": 7}
    traces, sources, warning = evidence.combine(
        [([base.copy()], [first]), ([base | {"topicScreen": candidates}], ranked[:6])]
    )
    assert sources[0]["publicationAlerts"] == [{"kind": "concern", "pmid": "456"}]
    assert "alerts on [1]" in warning
    assert traces[1]["topicScreen"][-1]["citation"] == 1


def test_links_are_directional_and_bounded():
    assert publication_alerts(linked("Comment in")) == []
    for relation in (
        "Retraction in",
        "Retraction of",
        "Expression of concern for",
        "Erratum for",
        "Retracted and republished in",
    ):
        assert evidence.publication(linked(relation)) is None
    for uid, source in [
        ("123", "MED"),
        ("456", "PMC"),
        ("https://invalid", "MED"),
        ("０１", "MED"),
        (None, "MED"),
    ]:
        assert publication_alerts(linked("Erratum in", uid, source)) == [{"kind": "correction"}]
    links = [{"type": "Erratum in", "source": "MED", "id": str(i)} for i in range(1, 21)]
    row = ARTICLE | {"commentCorrectionList": {"commentCorrection": links}}
    assert len(publication_alerts(row)) == 8
    links.append({"type": "Retraction in"})
    assert publication_alerts(row) is None


@pytest.mark.parametrize("kind", [PUBMED, PMC])
async def test_status_screening_precedes_download_and_preserves_trace(kind, europe_pubmed):
    def respond(req):
        if req.url.path.endswith("/search"):
            rows = [
                linked("Erratum in"),
                linked("Retraction in") | {"pmid": "124"},
                ARTICLE | {"pmid": "125", "pubTypeList": {"pubType": ["Published Erratum"]}},
            ]
            if kind == PMC:
                rows = [r | {"pmcid": "PMC" + r["pmid"], "isOpenAccess": "Y"} for r in rows[:2]]
            return httpx.Response(200, json={"hitCount": len(rows), "resultList": {"result": rows}})
        assert req.url.path.endswith("/PMC123/fullTextXML")
        return httpx.Response(
            200,
            content=b"<article><body><sec><title>Results</title><p>Response.</p></sec></body></article>",
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, records = await evidence.search(client, kind, ["survey"])
    assert trace["toolVersion"] == (6 if kind == PUBMED else 2)
    assert trace["excludedPublications"] == (2 if kind == PUBMED else 1)
    assert trace["requests"] == (1 if kind == PUBMED else 2)
    assert records[0]["publicationAlerts"] == [{"kind": "correction", "pmid": "456"}]
    other = {"kind": PUBMED, "key": "PMID 124"}
    attempts, sources, warning = evidence.combine(
        [([trace], records), ([{"kind": PUBMED, "count": 1}], [other])]
    )
    assert len(sources) == 1 and attempts[1]["citations"] == []
    assert attempts[1]["excludedMatches"] == 1
    assert "[1]" in warning and "Excluded" in warning


def combine(*records):
    return evidence.combine([([{"kind": PUBMED, "count": 1}], [r]) for r in records])


def test_identifier_conflicts_and_cautions_survive_merges():
    original = {"key": "PMID 123", "doi": "10.1234/paper"}
    copy = {
        "key": "PMC42",
        "pmid": "123",
        "doi": "https://doi.org/10.1234/PAPER",
        "publicationAlerts": [{"kind": "concern"}],
    }
    _, records, warning = combine(original, copy)
    assert records == [original | {"publicationAlerts": [{"kind": "concern"}]}]
    assert "[1]" in warning
    for bad in [copy | {"pmid": "999"}, copy | {"doi": "10.1234/another"}]:
        traces, records, warning = combine(original, bad)
        assert [s["citations"] for s in traces] == [[1], [2]]
        assert "[1] [2]" in warning
        assert all({"kind": "identifier_conflict"} in r["publicationAlerts"] for r in records)
    assert len(combine({"key": "one", "doi": "missing"}, {"key": "two", "doi": "missing"})[1]) == 2


async def test_flagged_sources_cannot_receive_automatic_support(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Flagged excerpts require human review")

    monkeypatch.setattr(review, "generate", forbidden)
    turn = SimpleNamespace(
        answer="There are **16 items**. Another result [1].",
        sources=[evidence.publication(linked("Erratum in"))],
    )
    rows, notice = await review.assess(turn, None)
    assert rows[0]["verdict"] == "unclear"
    assert "manual review" in notice and "numbers" in notice
    raw = json.dumps([{"index": 0, "verdict": "support", "quote": ARTICLE["abstractText"]}])
    assert review.validate_review(review.cited_claims(turn.answer), turn.sources, raw) == rows
    assert review.uncited_numbers("**There are 16 items.** Development was described [1].")
    assert not review.uncited_numbers("1. First point.\n2. Second point with 16 items [1].")


def test_status_on_an_abstract_also_protects_full_text_without_doi():
    article = evidence.publication(linked("Expression of concern in"))
    excerpt = {"key": "PMC789", "pmid": "123", "kind": PMC}
    _, sources, _ = combine(excerpt, article)
    assert sources[0]["publicationAlerts"] == article["publicationAlerts"]


async def test_duplicate_identifier_in_one_page_preserves_warning(europe_pubmed):
    def respond(req):
        return httpx.Response(
            200,
            json={
                "hitCount": 2,
                "resultList": {
                    "result": [
                        linked("Erratum in") | {"doi": "10.1234/a"},
                        ARTICLE | {"doi": "10.1234/b"},
                    ]
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, rows = await evidence.search(client, PUBMED, ["survey"])
    assert trace["kept"] == 1
    assert {item["kind"] for item in rows[0]["publicationAlerts"]} == {
        "correction",
        "identifier_conflict",
    }
