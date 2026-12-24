"""Synthetic JATS with independently controlled exposure, outcome and group contrasts."""

from copy import deepcopy

import pytest

from solvio import (
    discovery,
    estimate_tables,
    evidence,
    pathway_articles,
)
from solvio import estimate_extraction as extraction
from solvio.ncbi import NCBI
from solvio.search_http import EUROPE
from solvio.sources import PMC, PUBMED
from solvio.tool_registry import validate_result

REF = dict(
    publicTerms=["exposure", "stroke"],
    quantitative=dict(
        terms=["internal field", "private label"],
        measure="odds ratio",
        bounds=[1.2, 1.4],
        groups=[],
    ),
)
PAPER = dict(
    kind=PUBMED,
    key="PMID 1",
    pmcid="PMC2",
    title="Exposure and stroke",
    excerpt="Study of exposure and stroke.",
)
TABLE = """<table-wrap><label>Table 3</label><caption>Exposure and stroke</caption>
<table><thead>
<tr><th rowspan="2">Subgroup</th><th colspan="2">Crude</th><th colspan="2">Adjusted<xref ref-type="fn" rid="note">a</xref></th></tr>
<tr><th>OR</th><th>95% CI</th><th>OR</th><th>95% CI</th></tr></thead>
<tbody><tr><td colspan="5">Incident stroke</td></tr>
<tr><td>Women</td><td>1.1</td><td>0.8–2.1</td><td>0.6</td><td>0.4–0.9</td></tr>
<tr><td>Men</td><td>1.6</td><td>1.1–1.9</td><td>1.8</td><td>1.5–2.1</td></tr>
</tbody></table></table-wrap>"""


def records(table=TABLE, prose=""):
    raw = f"""<pmc-articleset><article article-type="research-article"><front><article-meta>
    <article-id pub-id-type="pmid">1</article-id><article-id pub-id-type="pmc">2</article-id>
    </article-meta></front><body><sec><title>Results</title><p>{prose}</p>{table}</sec>
    </body></article></pmc-articleset>"""
    items = pathway_articles.parse(
        raw.encode(), {"PMC2": 1}, [PAPER], None, terms=REF["publicTerms"]
    )
    validate_result(PMC, NCBI, len(items), items)
    return [deepcopy(PAPER), *items]


def history():
    return [
        dict(kind=PUBMED, citations=[1]),
        dict(kind=PMC, archiveLinks=[dict(abstract=1, article=2)], citations=[2]),
    ]


def pool(rows):
    return extraction.candidates(REF, rows, history(), [])


def test_group_and_column_binding():
    rows = records()
    items = pool(rows)
    assert len(items) == 4
    assert [(r["strata"], r["adjustment"], r["estimate"], r["bounds"]) for r in items.values()] == [
        (["Women"], "Adjusted", 0.6, [0.4, 0.9]),
        (["Men"], "Adjusted", 1.8, [1.5, 2.1]),
        (["Women"], "Crude", 1.1, [0.8, 2.1]),
        (["Men"], "Crude", 1.6, [1.1, 1.9]),
    ]
    assert "Table 3 row 2" in items["1"]["passage"] and "Incident stroke" in items["1"]["passage"]
    assert "footnotes" in items["1"]["passage"]
    assert not extraction.valid_group(items["1"], None)
    assert not extraction.valid_group(items["1"], "Men")
    assert extraction.valid_group(items["1"], "Women")


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('colspan="2">Crude', 'colspan="3">Crude'),
        ('rowspan="2"', 'rowspan="1"'),
        ("<td>Women", '<td rowspan="2">Women'),
        ("95% CI", "90% CI"),
        ("95% CI", "p-value"),
        (">Adjusted<", ">Crude<"),
        ("<td>0.6</td>", ""),
        (">Exposure and stroke<", ">Age and stroke<"),
    ],
)
def test_ambiguous_table_abstains(before, after):
    assert not pool(records(TABLE.replace(before, after)))


@pytest.mark.parametrize(
    "value", ["0.3", "2.0", "−1.2", "0.6*", "0.6<sup>2</sup>", "0.6 (estimated)", "1e999"]
)
def test_bad_point_is_not_replaced_by_next_column(value):
    items = pool(records(TABLE.replace("<td>0.6</td>", f"<td>{value}</td>")))
    assert len(items) == 3 and all(v["estimate"] != 0.6 for v in items.values())


def test_paired_inline_cells_and_signed_bounds():
    table = """<table-wrap><label>Table 1</label><caption>Stroke</caption>
    <table><thead><tr><th>Predictor</th><th>Adjusted beta [95% CI]</th></tr></thead>
    <tbody><tr><td>Exposure</td><td>−2.1 [−3.0 to −1.2]</td></tr></tbody></table></table-wrap>"""
    item = pool(records(table))["1"]
    assert item["measure"] == "beta" and item["bounds"] == [-3, -1.2]
    assert not pool(records(table + table))


def test_linked_identity_exclusions_and_provenance():
    rows = records()
    assert extraction.targets(REF, rows[:1], []) == {"PMC2": 1}
    assert extraction.targets(REF, [PAPER, PAPER], []) == {}
    assert extraction.targets(REF, rows[:1], [dict(excludedPmids=["1"])]) == {}
    assert not extraction.candidates(REF, rows, [], [])
    assert not extraction.candidates(REF, rows, history(), ["1"])
    for i, patch in [
        (0, dict(publicationAlerts=["alert"])),
        (1, dict(pmid="33")),
        (1, dict(key="PMC33")),
        (1, dict(excerpt="changed")),
    ]:
        altered = deepcopy(rows)
        altered[i].update(patch)
        assert not pool(altered)


async def test_model_only_chooses_verified_evidence_and_replay_rechecks():
    rows = records()

    async def choose(prompt, payload, route, stage, model, **kw):
        assert "internal field" not in str(payload) and "private label" not in str(payload)
        assert stage == extraction.STAGE and kw["passages"]
        return dict(
            selections=[
                dict(id="1", group="Women"),
                dict(id="2", group="Women"),
                dict(id="3", group="Women", estimate=9),
                dict(id="100", group=None),
            ]
        )

    h = history()
    result = h[0]["estimateReview"] = await extraction.review(
        pool(rows), REF["publicTerms"], None, choose
    )
    assert result["rejected"] == 3 and len(result["picks"]) == 1

    def render():
        return " ".join(extraction.render(REF, rows, h, [], str, str)[0])

    assert "odds ratio 0.6 (95% CI 0.4 to 0.9)" in render()
    assert "odds ratio 1.8" not in render()
    rows[1]["estimateRows"][1]["cells"][1] = "0.7"
    assert "odds ratio" not in render()
    rows[1]["excerpt"] = rows[1]["excerpt"].replace("0.6", "0.7")
    assert "odds ratio" not in render()


async def test_missing_model_and_adjusted_prose():
    sentence = (
        "Among women, exposure was a predictor of stroke (adjusted OR 1.8, 95% CI 1.2 to 2.1)."
    )
    items = pool(records("", sentence))
    assert items["1"]["adjustment"] == "Adjusted" and items["1"]["location"] == "Results"
    assert not extraction.valid_group(items["1"], None)
    assert extraction.valid_group(items["1"], "women")

    async def unavailable(*args, **kwargs):
        raise TimeoutError

    result = await extraction.review(items, REF["publicTerms"], None, unavailable)
    assert result["unavailable"] and result["picks"] == {}


def test_screen_out_other_endpoints_and_incomplete_clauses():
    for sentence in [
        "Exposure awareness among stroke cases (OR 1.2, 95% CI 1.1 to 2.0).",
        "Income increased stroke risk after adjusting for exposure (OR 1.2, 95% CI 1.1 to 2.0).",
        "Exposure and stroke (OR 1.2, 95% CI 1.1 to 2.0; OR 1.5, 95% CI 1.4 to 1.6).",
    ]:
        assert not list(extraction.prose(sentence, REF["publicTerms"]))


def test_scope_and_preview():
    plan = dict(
        findingRef=REF,
        steps=[dict(terms=REF["publicTerms"], focus="Initial evidence")],
        sources=[PUBMED],
        discovery=dict(limit=3, priority="conflicts", review=False, estimateFullText=True),
        orchestrated=True,
    )
    assert discovery.destinations(plan["discovery"]) == [PUBMED, PMC]
    query = evidence.preview_search(plan, {PUBMED: NCBI, PMC: EUROPE})[0]
    assert (
        query["estimateArchive"]["tableRowLimit"] == estimate_tables.LIMIT
        and query["estimateExtraction"]
    )
    with pytest.raises(ValueError):
        evidence.preview_search(plan, {PUBMED: NCBI})
    plan["discovery"].pop("estimateFullText")
    assert "estimateArchive" not in evidence.preview_search(plan, {PUBMED: NCBI})[0]


@pytest.mark.parametrize(
    "selection",
    [
        [{"id": "1", "group": "Women"}, {"id": "1", "group": "Women"}],
        [{"id": "1", "group": "Men"}],
        [{"id": "1", "group": None, "estimate": 99}],
        [{"id": 1, "group": "Women"}],
    ],
)
async def test_invalid_selection_never_changes_numbers(selection):
    async def ask(*args, **kwargs):
        return {"selections": selection}

    result = await extraction.review(pool(records()), REF["publicTerms"], None, ask)
    assert result["picks"] == {} and result["rejected"] == len(selection)


def test_caption_does_not_override_an_unrelated_predictor():
    table = (
        TABLE.replace("Subgroup", "Predictor").replace("Women", "Exposure").replace("Men", "Age")
    )
    items = pool(records(table))
    assert len(items) == 2
    assert all("Predictor: Exposure" in r["passage"] for r in items.values())
