import httpx
import pytest

from solvio import evidence
from solvio.agent import check_markers


@pytest.mark.parametrize("comparison", ["P<0.001", "P < 0.05", "P&lt;0.05", "age <18"])
def test_abstract_comparisons_preserve_results_and_registration(comparison):
    from html import unescape

    abstract = (
        f'<h4 class="section">Results</h4>{comparison}. Scores >10 were recorded. '
        "NCT12345678. <br/><h4>Conclusions</h4>More research is needed."
    )
    paper = evidence.publication({"pmid": "42", "title": "Example", "abstractText": abstract})
    assert paper["excerpt"] == (
        f"Results {unescape(comparison)}. Scores >10 were recorded. "
        "NCT12345678. Conclusions More research is needed."
    )
    assert evidence.trial_link([paper])[0]["id"] == "NCT12345678"


def test_identifiers_and_untrusted_text():
    paper = {"pmid": "123", "title": "Title", "abstractText": "<b>Statement</b> &amp; more."}
    assert evidence.publication(paper)["excerpt"] == "Statement & more."
    assert evidence.publication({**paper, "pmid": "//invalid"}) is None
    assert (
        evidence.publication({**paper, "pubTypeList": {"pubType": ["Retracted Publication"]}})
        is None
    )
    assert (
        evidence.trial(
            {"protocolSection": {"identificationModule": {"nctId": "x", "briefTitle": "Bad"}}}
        )
        is None
    )
    assert check_markers("Supported [1]", 1) == ""
    assert check_markers("Unknown [4]", 2)
    assert check_markers("Unsupported", 2)
    code = "Use `x[3]` here.\n```r\nexpression(log[2](fc)~log[10](p))\n```"
    assert check_markers(code, 0) == ""
    assert check_markers(code + "\nResult [1]", 1) == ""
    assert check_markers(code + "\nResult [2]", 1)


@pytest.mark.parametrize("response", ["no terms", '{"terms":["link://bad"]}', '{"terms":42}'])
async def test_invalid_planner_output(monkeypatch, response):
    async def generate(*args, **kwargs):
        yield response

    monkeypatch.setattr(evidence, "generate", generate)
    assert not await evidence.prepare("research", "never forward this", [], [], None)


async def test_relax_once_and_trace(monkeypatch):
    async def search(client, kind, terms):
        return {"count": 0, "kind": kind, "terms": terms}, []

    monkeypatch.setattr(evidence, "search", search)
    attempts, records = await evidence.retrieve(evidence.PUBMED, ["a", "b", "c"])
    assert [x["terms"] for x in attempts] == [["a", "b", "c"], ["a", "b"]]
    assert not records


async def test_sources_isolated_and_outage(monkeypatch):
    def respond(request):
        if "ebi.ac.uk" in request.url.host:
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={
                "totalCount": 1,
                "studies": [
                    {
                        "protocolSection": {
                            "identificationModule": {"nctId": "NCT00001234", "briefTitle": "Study"},
                            "descriptionModule": {"briefSummary": "A study."},
                        }
                    }
                ],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, empty = await evidence.search(client, evidence.PUBMED, ["example"])
        assert trace["count"] is None and not empty
        trace, items = await evidence.search(client, evidence.TRIALS, ["example"])
        assert trace["kept"] == 1 and items[0]["key"] == "NCT00001234"


@pytest.mark.parametrize(
    ("raw", "year"),
    [(2024, 2024), (" 1899 ", 1899), ("2021-22", None), ("0000", None), (None, None)],
)
def test_publication_year_uses_only_provider_metadata(raw, year):
    from solvio.sources import ALEX, SEMANTIC, literature

    record = evidence.publication({"pmid": "42", "title": "Results 2009", "pubYear": raw})
    assert record["publicationYear"] == year
    _, (work,) = literature(
        ALEX,
        {
            "meta": {"count": 1},
            "results": [
                {"id": "W123", "title": "Title", "cited_by_count": 2003, "publication_year": raw}
            ],
        },
        3,
    )
    _, (paper,) = literature(
        SEMANTIC,
        {"total": 1, "data": [{"paperId": "a" * 40, "year": raw, "citationCount": 2004}]},
        3,
    )
    assert work["publicationYear"] == paper["publicationYear"] == year
