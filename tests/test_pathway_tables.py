from types import SimpleNamespace

import pytest

from solvio import pathway_articles, pathway_review, pathway_tables, review, tool_registry
from solvio.ncbi import NCBI
from solvio.sources import PMC, PUBMED

PAPER = dict(kind=PUBMED, key="PMID 7", pmcid="PMC8", title="Test", excerpt="We performed GSEA.")
BRIEF = dict(
    topics=[dict(label="Pathway · DNA repair")],
    comparisons=[dict(shared=2, mixed=0, passing=[True, False])],
)
TABLE = """<table-wrap><label>Table 3</label><caption><title>Scores by cohort</title></caption>
<alternatives><table><thead><tr><th>Cohort</th><th>Pathway</th><th>ES</th><th>NES</th><th><bold>NOM</bold><break/><bold>p-val</bold></th><th>FDR <italic>q</italic>-value</th></tr></thead>
<tbody>
<tr><td rowspan="2">A</td><td>HALLMARK_DNA_REPAIR</td><td>0.22</td><td>−1.21</td><td>0.002</td><td>&lt; 0.010</td></tr>
<tr><td>KEGG_DNA_REPAIR</td><td>0.24</td><td>1.22</td><td>0.003</td><td>2e-3</td></tr>
<tr><td>B</td><td>OTHER_DNA_REPAIR</td><td>0.42</td><td>1.32</td><td>0.001</td><td>0.000</td></tr>
</tbody></table></alternatives></table-wrap>"""


def parse(table=TABLE, prose=""):
    raw = f"""<pmc-articleset><article article-type="research-article">
    <front><article-meta><article-id pub-id-type="pmid">7</article-id>
    <article-id pub-id-type="pmcid">PMC8</article-id></article-meta></front>
    <body><sec><title>Results</title><p>{prose}</p>{table}</sec></body>
    </article></pmc-articleset>"""
    return pathway_articles.parse(raw.encode(), {"PMC8": 1}, [PAPER], BRIEF)


def test_row_pairing_review_and_identity():
    assert pathway_articles.candidates(BRIEF, [PAPER]) == {"PMC8": 1}
    (article,) = parse()
    tool_registry.validate_result(PMC, NCBI, 1, [article])
    with pytest.raises(ValueError):
        tool_registry.validate_result(PUBMED, NCBI, 1, [dict(article, kind=PUBMED)])
    trace = dict(archiveLinks=[dict(abstract=1, article=2)], citations=[2])

    def linked(paper, record):
        return pathway_review.linked_context([trace], [paper, record], {1: 1, 2: 2})

    assert not linked(dict(PAPER, publicationAlerts=["alert"]), article)
    with pytest.raises(ValueError):
        linked(PAPER, dict(article, pmid="9"))
    (topic,) = pathway_review.reconcile(BRIEF, [], articles=linked(PAPER, article))
    assert not topic["refs"] and "estimates" not in topic
    assert [
        (r["ref"], r["row"], r["geneSet"], r["group"], r["score"], r["fdr"])
        for r in topic["tableRows"]
    ] == [
        (2, 1, "HALLMARK_DNA_REPAIR", "Cohort · A", "−1.21", "< 0.010"),
        (2, 2, "KEGG_DNA_REPAIR", "Cohort · A", "1.22", "2e-3"),
    ]
    # A replay with altered fields must not introduce a new score.
    article["pathwayRows"][0]["score"] = "2.01"
    assert [
        r["row"]
        for r in pathway_tables.for_topic(
            linked(PAPER, article), pathway_review.phrase("DNA repair")
        )
    ] == [2]


def test_only_prose_can_supply_citation_evidence():
    for sentence in ["", "DNA repair was enriched in this sample."]:
        (article,) = parse(prose=sentence)
        turn = SimpleNamespace(sources=[article], answer="DNA repair was enriched [1].")
        pairs, sources, _, checks, excerpts = review.review_inputs(turn)
        assert pairs and bool(checks) == bool(sentence)
        assert sources[0]["excerpt"] == ("RESULTS: " + sentence if sentence else "")
        assert "1.22" not in str(excerpts) and "1.22" in article["excerpt"]


@pytest.mark.parametrize(
    "change",
    [
        ("<th>ES</th>", "<th>NES</th>"),
        ("FDR <italic>q</italic>-value", "p-value"),
        ("Cohort", "Unknown"),
        ('rowspan="2"', 'rowspan="4"'),
        ('rowspan="2"', 'colspan="2"'),
        (">A</td>", "></td>"),
        ("<td>1.22", '<td rowspan="2">1.22'),
        ("</thead>", "<tr><th>Totals</th></tr></thead>"),
    ],
)
def test_ambiguous_columns_or_spans_reject_table(change):
    assert not parse(TABLE.replace(*change))


@pytest.mark.parametrize(
    "value", ["1.02", "−0.1", "0<break/>1", "<p>0</p><p>1</p>", "10<sup>−3</sup>", ""]
)
def test_ambiguous_values_do_not_borrow_from_neighbor(value):
    (article,) = parse(TABLE.replace("&lt; 0.010", value))
    assert [r["row"] for r in article["pathwayRows"]] == [2]


def test_duplicate_label_and_article_limit():
    assert not parse(TABLE * 2)
    (article,) = parse("".join(TABLE.replace("Table 3", f"Table {i}") for i in range(1, 6)))
    assert len(article["pathwayRows"]) == pathway_tables.LIMIT
    assert "Table 4" not in article["excerpt"]
