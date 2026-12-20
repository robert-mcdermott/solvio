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


HEADER = "<tr><th>Gene set</th><th>NES</th><th>FDR</th></tr>"
UP = '<tr><td colspan="3">Upregulated gene sets</td></tr>'
DOWN = '<tr><td colspan="3">Downregulated gene sets</td></tr>'
POSITIVE = "<tr><td>HALLMARK_DNA_REPAIR</td><td>1.10</td><td>0.001</td></tr>"
NEGATIVE = POSITIVE.replace("1.10", "-1.50")


def blocks(header, rows):
    return (
        "<table-wrap><label>Table 2</label><table>"
        + (f"<thead>{header}</thead>" if header else "")
        + f"<tbody>{rows}</tbody></table></table-wrap>"
    )


@pytest.mark.parametrize("body_only", [True, False])
def test_grouped_blocks_preserve_physical_row_and_contrast(body_only):
    group = UP.replace("Upregulated gene sets", "Group one")
    other = DOWN.replace("Downregulated gene sets", "Group two")
    rows = HEADER + POSITIVE + other + HEADER + NEGATIVE
    (article,) = parse(blocks("", group + rows) if body_only else blocks(group, rows))
    assert [(r["group"], r["row"], r["score"]) for r in article["pathwayRows"]] == [
        ("Group one", 2 + body_only, "1.10"),
        ("Group two", 5 + body_only, "-1.50"),
    ]
    for bad in [
        other + NEGATIVE,
        other + HEADER.replace("NES", "ES") + NEGATIVE,
        other + HEADER.replace("NES</th><th>FDR", "FDR</th><th>NES") + NEGATIVE,
        other + HEADER,
        other,
        other.replace('colspan="3"', 'colspan="2"') + HEADER + NEGATIVE,
    ]:
        assert not parse(blocks(group, HEADER + POSITIVE + bad))


def test_body_only_table_requires_explicit_columns():
    (article,) = parse(blocks("", HEADER + NEGATIVE))
    assert article["pathwayRows"][0]["row"] == 2
    assert not parse(blocks("", POSITIVE + NEGATIVE))


def test_full_width_direction_sections_never_flip_a_score():
    (article,) = parse(blocks(HEADER, UP + POSITIVE + DOWN + NEGATIVE))
    assert [r["group"] for r in article["pathwayRows"]] == [
        "Upregulated gene sets",
        "Downregulated gene sets",
    ]
    assert not parse(blocks(HEADER, UP + NEGATIVE + DOWN + POSITIVE))
    swapped = HEADER.replace("NES</th><th>FDR", "FDR</th><th>NES")
    assert not parse(blocks(HEADER, POSITIVE + swapped + NEGATIVE))
    assert not parse(
        blocks(HEADER, UP + POSITIVE + DOWN.replace("Downregulated gene sets", "Footer") + NEGATIVE)
    )


def test_point_comparison_uses_only_selected_library_and_source():
    from solvio import published_points

    (article,) = parse()
    sources = [PAPER, article]
    topics = pathway_review.reconcile(BRIEF, [], articles={"7": (2, article)})
    published_points.identify(topics, sources)
    point = topics[0]["tableRows"][1]["point"]
    published_points.identify(topics, sources)
    attachment, records = published_points.selection(topics, sources, point)
    assert "KEGG_DNA_REPAIR" in attachment["text"]
    assert len(records) == 1 and "HALLMARK" not in str(records)
    assert "HALLMARK" in article["excerpt"]
    assert not pathway_tables.prose(records[0])
    assert published_points.selection(topics, sources, "0" * 64) is None
    article["publicationAlerts"] = ["alert"]
    assert published_points.selection(topics, sources, point) is None


def test_prose_point_preserves_adjustment_and_endpoint():
    from solvio import published_points

    quotes = [
        "DNA repair was associated with survival (adjusted HR 1.31, 95% CI 1.12–1.65).",
        "DNA repair was associated with survival (adjusted HR 1.20, 95% CI 1.10–1.41).",
    ]
    quotes.extend([quotes[0].replace("adjusted ", ""), quotes[1].replace("survival", "recurrence")])
    sources = [
        dict(PAPER, key=f"PMID {i}", excerpt="RESULTS: " + q) for i, q in enumerate(quotes, 1)
    ]
    links = [(q, i, s, [[q]]) for i, (q, s) in enumerate(zip(quotes, sources, strict=True), 1)]
    topics = pathway_review.reconcile(BRIEF, links, compare=True, quantitative=True)
    published_points.identify(topics, sources)
    point = topics[0]["estimates"][1]["point"]
    attachment, records = published_points.selection(topics, sources, point)
    assert quotes[1] in attachment["text"] and "Citation-checked" in attachment["text"]
    assert [r["key"] for r in records] == ["PMID 2", "PMID 1"]
