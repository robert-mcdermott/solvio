import httpx
import pytest

from solvio import discovery, evidence, investigation_report, pathway_articles, pathway_review
from solvio.ncbi import NCBI
from solvio.outbound import AccessChanged
from solvio.search_http import EUROPE
from solvio.sources import PMC, PUBMED

SERVICES = {PUBMED: NCBI, PMC: EUROPE}
BRIEF = dict(
    topics=[dict(label="R1 · Keratinization")],
    comparisons=[dict(shared=3, mixed=1, passing=[True, False])],
)
METHOD = "We enrolled patients in a prospective cohort."
SCORE = "In cases versus controls, keratinization was enriched (NES = −1.8, FDR q-value < 0.02)."
PAPER = dict(
    kind=PUBMED,
    key="PMID 21",
    pmcid="PMC22",
    title="Tissue comparison",
    doi="10.1234/example",
    excerpt="Keratinization in skin was measured.",
)


def xml(sentence=SCORE, identifiers=""):
    return f"""<pmc-articleset><article article-type="research-article"><front><article-meta>
    <article-id pub-id-type="pmid">21</article-id>
    <article-id pub-id-type="pmc">22</article-id>{identifiers}
    </article-meta></front><body>
    <sec sec-type="methods"><p>{METHOD}</p></sec>
    <sec><title>Results</title><sec><title>Analysis</title>
    <p>{sentence.replace("< ", "&lt; ")}</p>
    <p>Unrelated findings from a different analysis.</p>
    <fig><caption><p>Keratinization was measured in the figure.</p></caption></fig>
    </sec><sec><title>Discussion</title><p>Keratinization was found in other work.</p></sec></sec>
    </body></article></pmc-articleset>""".encode()


def test_candidates_and_linked_identity():
    samples = [
        dict(PAPER, pmcid="PMC1", excerpt="Keratinization genes were measured."),
        dict(PAPER, publicationAlerts=["correction"], pmcid="PMC2"),
        dict(PAPER, pmcid="PMC3&foo"),
        dict(PAPER, pmcid="PMC4", excerpt="A different topic."),
        PAPER,
        dict(PAPER, key="PMID 31", pmcid="PMC32"),
    ]
    assert pathway_articles.candidates(BRIEF, samples) == {"PMC22": 5, "PMC32": 6}
    assert not pathway_articles.candidates(BRIEF, [PAPER, PAPER])
    assert (
        evidence.publication(
            {"pmid": "21", "title": "Example", "abstractText": "Details", "pmcid": "PMC22"}
        )["pmcid"]
        == "PMC22"
    )
    (article,) = pathway_articles.parse(xml(), {"PMC22": 1}, [PAPER], BRIEF)
    assert article["excerpt"] == f"METHODS: {METHOD} RESULTS: {SCORE}"
    refs, mapping = investigation_report.index_sources(
        [dict(sources=[PAPER, article], searches=[])]
    )
    assert len(refs) == 1 and mapping == [{1: 1, 2: 1}]


@pytest.mark.parametrize(
    "raw",
    [
        xml().replace(b">21<", b">31<"),
        xml().replace(b">22<", b">32<"),
        xml().replace(b"research-article", b"review-article"),
        xml(identifiers='<article-id pub-id-type="doi">10.1234/other</article-id>'),
        xml("Keratinization was enriched (NES=1.2, FDR=10<sup>-3</sup>)."),
        xml("Other processes were measured."),
        xml("Keratinization was measured but truncated"),
    ],
)
def test_do_not_import_unbound_or_incomplete_results(raw):
    assert not pathway_articles.parse(raw, {"PMC22": 1}, [PAPER], BRIEF)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [True, False])
async def test_one_authorized_request_by_identifier_only(settings, monkeypatch, failure):
    settings.SEARCH_SERVICES = SERVICES
    policy = pathway_articles.disclosure(SERVICES)
    with pytest.raises(ValueError):
        pathway_articles.disclosure({PUBMED: NCBI})
    calls = []

    async def send(self, request, **kwargs):
        calls.append(request)
        assert request.url.host == "eutils.ncbi.nlm.nih.gov"
        assert request.url.params["id"] == "22" and request.url.params["db"] == "pmc"
        assert "Keratinization" not in str(request.url)
        if failure:
            raise httpx.ReadTimeout("test")
        return httpx.Response(200, content=xml(), request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    trace, articles = await pathway_articles.read({"PMC22": 1}, [PAPER], BRIEF, policy)
    assert len(calls) == trace["requests"] == 1
    if failure:
        assert not articles and trace["failure"] and not trace["archiveLinks"]
    else:
        assert len(articles) == 1 and trace["archiveLinks"] == [dict(abstract=1, article=2)]
    settings.SEARCH_SERVICES = {PUBMED: NCBI}
    with pytest.raises(AccessChanged):
        await pathway_articles.read({"PMC22": 1}, [PAPER], BRIEF, policy)
    assert len(calls) == 1


def checked(n, text, method=METHOD, **source):
    return (
        text,
        n,
        dict(kind=PUBMED, key=f"PMID {n}", excerpt=f"METHODS: {method} RESULTS: {text}", **source),
        [[text]],
    )


def compare(*links):
    return pathway_review.reconcile(BRIEF, links, compare=True, quantitative=True)[0]


def test_score_signs_require_compatible_ordered_comparisons():
    first = checked(1, SCORE)
    other = SCORE.replace("−1.8", "1.23")
    row = compare(first, checked(2, other))
    assert "opposite signs" in row["interpretation"]
    assert "reversals in individual gene effects" in row["interpretation"]
    assert row["estimates"][0]["label"] == "cases versus controls · NES -1.8 · FDR < 0.02"
    for second in [
        checked(2, other.replace("cases versus controls", "controls versus cases")),
        checked(2, other, "We used cell lines in vitro."),
        checked(2, other, "No sample description."),
        checked(2, other.replace("In cases versus controls, k", "K")),
    ]:
        assert "opposite signs" not in compare(first, second)["interpretation"]
    overlap = compare(checked(1, SCORE, doi="10.1234/same"), checked(2, other, doi="10.1234/same"))
    assert "overlap" in overlap["interpretation"]


def test_abstract_and_body_remain_one_publication():
    abstract = checked(21, SCORE)
    (body,) = pathway_articles.parse(xml(), {"PMC22": 1}, [PAPER], BRIEF)
    row = compare(abstract, (SCORE, 2, body, [[SCORE]]))
    assert len(row["methods"]) == len(row["estimates"]) == 1
    assert row["estimates"][0]["ref"] == 2
    assert "Only one checked record" in row["text"]
    scope = discovery.search_scope(
        type(
            "Turn",
            (),
            dict(
                plan={},
                sources=[PAPER, body],
                searches=[
                    dict(citations=[1]),
                    dict(citations=[2], archiveLinks=[dict(abstract=1, article=2)]),
                ],
            ),
        )()
    )
    assert scope["retainedByFirstAppearance"] == [1]


def test_require_single_reported_result_in_all_checked_passages():
    result = "Keratinization was associated with survival (adjusted HR 1.31, 95% CI 1.12–1.65)."
    assert (
        compare(checked(1, result))["estimates"][0]["label"]
        == "survival · Adjusted hazard ratio 1.31 · 95% CI 1.12–1.65"
    )
    for variant in [
        result.replace("1.31", "2.12"),
        result.replace("95% ", ""),
        SCORE.replace("keratinization", "keratinization and proliferation"),
        SCORE.replace("0.02", "2"),
        SCORE.replace("q-value", "range"),
        SCORE.replace("enriched", "upregulated"),
        SCORE.replace("FDR", "p"),
    ]:
        assert "estimates" not in compare(checked(1, variant))
    claim, n, source, reviews = checked(1, SCORE)
    assert "estimates" not in compare(
        (claim, n, source, [*reviews, ["keratinization was enriched"]])
    )
    assert "estimates" not in compare(
        (claim, n, dict(source, excerpt="BACKGROUND: " + SCORE), reviews)
    )


def test_opposing_body_passages_are_for_inspection_and_cannot_create_new_checked_claims():
    up = "Keratinization was upregulated in group A versus group B."
    down = "Keratinization was downregulated in group A compared to group C."
    (article,) = pathway_articles.parse(xml(up + " " + down), {"PMC22": 1}, [PAPER], BRIEF)
    trace = dict(archiveLinks=[dict(abstract=1, article=2)], citations=[2])
    mapping = {1: 1, 2: 2}
    articles = pathway_review.linked_context([trace], [PAPER, article], mapping)
    link = (PAPER["excerpt"], 1, PAPER, [[PAPER["excerpt"]]])
    (row,) = pathway_review.reconcile(
        BRIEF, [link], compare=True, quantitative=True, articles=articles
    )
    assert row["contrasts"] == [dict(ref=2, quotes=[up, down])]
    assert row["refs"] == [1] and row["methods"][0]["ref"] == 2
    assert "Only one checked record" in row["text"] and "estimates" not in row
    assert "contrasts" not in pathway_review.reconcile(BRIEF, [], articles=articles)[0]
    with pytest.raises(ValueError):
        pathway_review.linked_context([trace], [PAPER, dict(article, pmid="87")], mapping)
