"""Reading open-access articles. Every article here is made up."""

import pytest

from solvio.article_text import MAX_CELLS, NotReadable, articles


def wrap(body, *, uid="PMC1234", meta="", back=""):
    return f"""<pmc-articleset><article article-type="research-article"
      xmlns:xlink="http://www.w3.org/1999/xlink"><front>
      <journal-meta><journal-title-group><journal-title>Example Journal</journal-title>
      </journal-title-group></journal-meta>
      <article-meta><article-id pub-id-type="pmcid">{uid}</article-id>
      <article-id pub-id-type="pmid">987</article-id>
      <article-id pub-id-type="doi">10.1234/example</article-id>
      <title-group><article-title>Calls after <italic>quitting</italic></article-title></title-group>
      <contrib-group><contrib contrib-type="author"><name><surname>Rivera</surname>
      <given-names>Ana Maria</given-names></name></contrib></contrib-group>
      <pub-date><year>2023</year></pub-date>{meta}
      <abstract><title>Abstract</title><p>We tested support calls.</p></abstract>
      </article-meta></front>{body}{back}</article></pmc-articleset>""".encode()


def read(body, **more):
    return articles(wrap(f"<body>{body}</body>", **more))["PMC1234"]


def texts(content, kind="p"):
    return [b["t"] for b in content["blocks"] if b["k"] == kind]


def test_details_sections_and_order():
    content = read(
        """<sec><label>2</label><title>Results</title><p>First.</p>
        <sec><title>Adherence</title><p>Second <bold>part</bold>.</p></sec></sec>""",
        meta="""<permissions><license><license-p>Under <ext-link
        xlink:href="https://creativecommons.org/licenses/by-nc/4.0/">this license</ext-link>.
        </license-p></license></permissions>""",
    )
    assert content["title"] == "Calls after quitting"
    assert content["authors"] == "Rivera AM" and content["year"] == 2023
    assert content["journal"] == "Example Journal" and content["license"] == "CC BY-NC 4.0"
    assert content["pmid"] == "987" and content["doi"] == "10.1234/example"
    assert not content["manuscript"]
    heads = [(b["d"], b["t"]) for b in content["blocks"] if b["k"] == "h"]
    assert heads == [(1, "Abstract"), (1, "2 Results"), (2, "Adherence")]
    assert texts(content) == ["We tested support calls.", "First.", "Second part."]
    numbers = [b["n"] for b in content["blocks"] if "n" in b]
    assert numbers == sorted(set(numbers)) == list(range(1, len(numbers) + 1))


def test_raised_numbers_references_and_footnote_letters():
    content = read(
        """<p>About 10<sup>5</sup> cells and 25 kg/m<sup>2</sup> in 40%<xref ref-type="bibr"
        rid="b1"><sup>12</sup></xref> of people<xref ref-type="bibr" rid="b2">[3]</xref>. The
        5<sup>th</sup> visit was 12.1<xref ref-type="fn" rid="f1"><sup>1</sup></xref> points and
        the rate<sup>a</sup> fell (<xref ref-type="bibr" rid="b1">1</xref><xref ref-type="bibr"
        rid="b2">2</xref>; <xref ref-type="bibr" rid="b3">3</xref>).</p>"""
    )
    assert texts(content)[1] == (
        "About 10⁵ cells and 25 kg/m² in 40% [12] of people[3]. The 5th visit was 12.1 ¹ points "
        "and the rateᵃ fell (1, 2; 3)."
    )


def test_table_keeps_cells_groups_notes_and_line_breaks():
    content = read(
        """<sec><title>Results</title><p>See <xref ref-type="table" rid="t1">Table 1</xref>.
        <table-wrap id="t1"><label>Table 1.</label><caption><p>Smoke-free by group</p></caption>
        <table><thead><tr><th rowspan="2">Visit</th><th colspan="2">Group</th></tr>
        <tr><th>Calls</th><th>Usual<break/>care</th></tr></thead>
        <tbody><tr><td colspan="3">All people</td></tr>
        <tr><td>6 months<xref ref-type="table-fn" rid="n1">
        <sup>b</sup>
        </xref></td><td>64<xref ref-type="table-fn" rid="n2">
        <sup>a</sup>
        </xref>/206 (31)</td><td>45</td></tr><tr><td/><td/><td/></tr></tbody></table>
        <table-wrap-foot><fn id="n2"><label>a</label><p>Confirmed by a breath test.</p></fn>
        <p>Missing people count as smoking.</p></table-wrap-foot></table-wrap>
        The rest follows.</p></sec>"""
    )
    table = next(b for b in content["blocks"] if b["k"] == "t")
    assert (table["label"], table["caption"]) == ("Table 1", "Smoke-free by group")
    assert [[c["t"] for c in row] for row in table["head"]] == [
        ["Visit", "Group"],
        ["Calls", "Usual\ncare"],
    ]
    assert table["head"][0][0]["r"] == 2 and table["head"][0][1]["c"] == 2
    # A line break in the file isn't one in the table, and an empty row says nothing.
    assert [[c["t"] for c in row["c"]] for row in table["rows"]] == [
        ["All people"],
        ["6 monthsᵇ", "64ᵃ/206 (31)", "45"],
    ]
    assert [n["t"] for n in table["notes"]] == [
        "a Confirmed by a breath test.",
        "Missing people count as smoking.",
    ]
    assert texts(content)[1:] == ["See Table 1.", "The rest follows."]


def test_picture_table_figure_and_lists():
    content = read(
        """<sec><title>Methods</title>
        <table-wrap><label>Table 2</label><caption><title>Doses</title></caption>
        <graphic xlink:href="t2.jpg"/></table-wrap>
        <fig><label>Figure 1.</label><caption><title>Flow.</title><p>People in the trial.</p>
        </caption><graphic xlink:href="f1.jpg"><alt-text>Not shown</alt-text></graphic></fig>
        <list><list-item><p>Adults</p></list-item><list-item><p>Smokers</p></list-item></list>
        </sec>"""
    )
    table = next(b for b in content["blocks"] if b["k"] == "t")
    assert table["picture"] and table["rows"] == []
    figure = next(b for b in content["blocks"] if b["k"] == "f")
    assert (figure["label"], figure["t"]) == ("Figure 1", "Flow. People in the trial.")
    items = [(b["item"], b["t"]) for b in content["blocks"] if b.get("item")]
    assert items == [("•", "Adults"), ("•", "Smokers")]


def test_formula_is_read_once():
    content = read(
        """<p>The rate was <inline-formula><alternatives>
        <mml:math xmlns:mml="http://www.w3.org/1998/Math/MathML"><mml:mfrac><mml:mi>a</mml:mi>
        <mml:mi>b</mml:mi></mml:mfrac></mml:math><tex-math>\\frac{a}{b}</tex-math>
        </alternatives></inline-formula> per year.</p>"""
    )
    assert texts(content)[1] == "The rate was a/b per year."


def test_reviews_and_reference_lists_are_left_out():
    content = articles(
        wrap(
            "<body><p>Our finding.</p></body>",
            back="""<back><ack><p>We thank the readers.</p></ack><ref-list><ref><mixed-citation>
            Someone else’s 99% result</mixed-citation></ref></ref-list></back>
            <sub-article><body><p>The reviewer disagrees.</p></body></sub-article>""",
        )
    )["PMC1234"]
    words = " ".join(texts(content))
    assert "Our finding." in words and "We thank" in words
    assert "99%" not in words and "reviewer" not in words


def test_closed_article_has_no_text():
    # PubMed Central sends the details of such an article, but not its body.
    assert articles(wrap("")) == {"PMC1234": None}


def test_author_manuscript():
    content = read(
        "<p>Text.</p>",
        meta="""<article-id pub-id-type="manuscript">NIHMS1</article-id><permissions><license>
        <license-p>This file is available for text mining.</license-p></license></permissions>""",
    )
    assert content["manuscript"] and content["license"] == "Available for text mining"


@pytest.mark.parametrize(
    "raw",
    [
        b"<html>Service unavailable",
        b'<!DOCTYPE a [<!ENTITY x "y">]><article>&x;</article>',
        wrap("<body><p>A</p></body>").replace(
            b"</pmc-articleset>",
            wrap("<body><p>B</p></body>").split(b"<pmc-articleset>")[1],
        ),
    ],
    ids=["not XML", "entities", "same ID twice"],
)
def test_unusable_replies(raw):
    with pytest.raises(NotReadable):
        articles(raw)


def test_limits_on_size():
    row = "<tr>" + "<td>1</td>" * 100 + "</tr>"
    table = f"<table-wrap><table>{row * (MAX_CELLS // 100 + 1)}</table></table-wrap>"
    with pytest.raises(NotReadable):
        read(table)


def test_text_before_the_first_heading_is_not_part_of_the_abstract():
    first = "<p>Hearts of zebrafish can regrow.</p>"
    methods = "<sec><title>Methods</title><p>We cut 20% of the ventricle.</p></sec>"
    for body, names in (
        (first + methods, ["Abstract", "Article", "Methods"]),
        (methods, ["Abstract", "Methods"]),
        ("<sec>" + first + "</sec>" + methods, ["Abstract", "Article", "Methods"]),
    ):
        content = articles(wrap(f"<body>{body}</body>"))["PMC1234"]
        assert [b["t"] for b in content["blocks"] if b["k"] == "h"] == names


def grid(head, *rows):
    def line(cells):
        return "<tr>" + "".join(f"<td{a}>{t}</td>" for t, a in cells) + "</tr>"

    top = f"<thead>{line(head)}</thead>" if head else ""
    return (
        f"<table-wrap><label>Table 1</label><table>{top}<tbody>"
        + "".join(line([(t, "") for t in row]) for row in rows)
        + "</tbody></table></table-wrap>"
    )


@pytest.mark.parametrize(
    ("table", "heads", "first"),
    [
        # The second heading row stands among the values.
        (
            grid(
                [("", ""), ("Before", ' colspan="2"'), ("After", ' colspan="2"')],
                ["", "4% cream (n=10)", "Placebo (n=10)", "4% cream (n=10)", "Placebo (n=10)"],
                ["Score", "15.4 ± 6.7", "9.1 ± 1.4", "10.4 ± 5.1", "7.1 ± 1.2"],
            ),
            2,
            "Score",
        ),
        (
            grid(
                [("Measure", ' rowspan="2"'), ("Calls", ' colspan="2"')],
                ["Mean", "P value"],
                ["Weight", "71", "0.2"],
            ),
            2,
            "Weight",
        ),
        # No heading is marked at all.
        (grid(None, ["Visit", "Calls", "Usual care"], ["3 months", "34%", "25%"]), 1, "3 months"),
        # Rows of values and tables of words stay as they are.
        (grid([("Visit", ""), ("Calls", "")], ["", "34 (17%)"], ["6 months", "31%"]), 1, ""),
        (grid([("Item", ""), ("Text", "")], ["Aim", "Stop"], ["Way", "Calls"]), 1, "Aim"),
        (grid(None, ["Aim", "Stop smoking"], ["Way", "Phone calls"]), 0, "Aim"),
        (grid(None, ["Weight", "71 kg"], ["Height", "170 cm"]), 0, "Weight"),
    ],
)
def test_heading_rows_among_the_values(table, heads, first):
    block = read(table)["blocks"][-1]
    assert len(block["head"]) == heads and block["rows"][0]["c"][0]["t"] == first
