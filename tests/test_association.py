import pytest

from solvio.chat_figures import FIGURE, question_attachment
from solvio.report_analysis import Result, calculations


def figure():
    v = dict(name="test-1", chr=1, bp=1024, ea="A", other="C", rank=1, p=2e-10, n=1200, effect=0.2)
    return dict(
        kind="association",
        total=3,
        tested=2,
        initial=1,
        build="GRCh38",
        measure="beta",
        variants=[v, dict(v, name="test-2", chr=23, p=0.2, rank=2)],
    )


def test_variant_selection_and_report_keep_scope():
    chart = dict(
        title="Variant associations",
        axis="observed",
        synthetic=True,
        rows=[dict(label="test-2", value=0.69897)],
    )
    saved = dict(figure=figure(), chart=chart, name="analysis.txt", text="Summary")
    attachment = question_attachment(saved, 1)
    assert "test-1" not in str(attachment)
    assert attachment["selection"]["label"] == "test-2"
    assert "GRCh38 · X:1024" in attachment["selection"]["detail"]
    assert "rank 2 of 2" in attachment["selection"]["detail"]
    r = Result(
        id="a659b950-441d-4dc9-90ac-f0f056cc69c8",
        created="now",
        text="Summary",
        figure=figure(),
        chart=chart,
    )
    assert "3 input rows" in calculations(r)[0]


@pytest.mark.parametrize(
    "change",
    [
        dict(p=0),
        dict(p=1.5),
        dict(p=1e-12),
        dict(rank=3),
        dict(ea="C"),
        dict(chr=1),
        dict(bp=156040896),
        dict(n=1.5),
        dict(rawSample="private"),
        dict(name="TEST-1"),
    ],
)
def test_invalid_variant_snapshot(change):
    data = figure()
    data["variants"][1].update(change)
    with pytest.raises(ValueError):
        FIGURE.validate_python(data)


def test_view_keeps_full_ranks_and_extra_selection():
    f = figure()
    f.update(total=1147, tested=1147, initial=51)
    # A stride of two after the first 50, plus saved rank 52.
    ranks = sorted([*range(1, 51), *range(51, 1148, 2), 52])
    f["variants"] = [dict(f["variants"][0], rank=i, bp=i, name=f"ID-{i}") for i in ranks]
    assert FIGURE.validate_python(f).select(51)[0] == "ID-52"
    f["variants"][52]["rank"] = 54
    with pytest.raises(ValueError):
        FIGURE.validate_python(f)


def test_variant_mentions_require_a_complete_public_identifier():
    from solvio.finding_evidence import mentions

    ref = {"kind": "association", "observation": {"label": "rs1234567"}}
    records = [
        {"title": "RS1234567 and outcome", "excerpt": ""},
        {"title": "Different rs12345670", "excerpt": "also xrs1234567"},
        {"title": "Related gene", "excerpt": "Alleles (rs1234567)."},
    ]
    assert mentions(ref, records) == [1, 3]
    assert mentions(ref | {"kind": "summary"}, records) is None
    assert mentions(ref | {"observation": {"label": "nonstandard"}}, records) is None


def test_regional_scope_survives_report_without_genome_wide_threshold():
    r = Result(
        id="a659b950-441d-4dc9-90ac-f0f056cc69c8",
        created="now",
        text="Regional",
        figure=figure() | dict(regional=True),
        chart=dict(
            title="Regional", axis="Score", synthetic=False, rows=[dict(label="Selected", value=1)]
        ),
    )
    lines = calculations(r)
    assert "regional extract only" in lines[1] and "Bonferroni" not in lines[0]


@pytest.mark.parametrize("size", [500_000, 2_000_000])
def test_large_studies_still_require_correct_bounded_saved_ranks(size):
    f = figure()
    ranks = sorted(
        {*range(1, 51), *(51 + int(i * (size - 51) / 548 + 0.5) for i in range(549)), 52}
    )
    f.update(total=size, tested=size, initial=51)
    f["variants"] = [dict(f["variants"][0], rank=i, bp=i, name=f"v{i}") for i in ranks]
    assert len(ranks) == 600
    assert FIGURE.validate_python(f).select(51)[0] == "v52"
    with pytest.raises(ValueError):
        FIGURE.validate_python(f | dict(total=2_000_001))
