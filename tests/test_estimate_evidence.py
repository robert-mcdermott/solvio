"""Offline checks with invented study passages."""

import pytest

from solvio import estimate_evidence as e
from solvio import evidence
from solvio.correlation import correlation, ranks
from solvio.sources import PUBMED

PAIR = ["smoking", "stroke"]
TEXT = "Smoking was associated with stroke (OR 0.6, 95% CI 0.4 to 0.8)."


def article(n, passage=TEXT):
    return dict(kind=PUBMED, key=f"PMID {n}", title="Prospective cohort", excerpt=passage)


def analysis(x="smoking", event=1):
    raw = dict(
        kind="regression",
        exposure=x,
        outcome="stroke",
        n=60,
        odds=dict(events=20, eventIndex=event),
        intervals=[dict(label=x, estimate=2.0, lower=1.2, upper=3.0)],
    )
    return dict(e.resolve(dict(figure=raw), 0), publicTerms=PAIR)


@pytest.mark.parametrize(
    ("effect", "label"),
    [
        ("aOR 0.6 [95% CI, 0.4–0.8]", "odds ratio"),
        ("adjusted hazard ratio (HR) = 0.6; 95% CI: 0.4, 0.8", "hazard ratio"),
        ("β = −0.6, 95% CI −0.8 to −0.4", "beta"),
        ("Pearson r = .6, 95% CI .4-.8", "Pearson r"),
        ("Spearman’s ρ 0.6, 95% CI .4 to .8", "Spearman rho"),
        ("mean difference 0.6, 95% CI 0.4-0.8", "mean difference"),
        ("r 0.6, 95% CI 0.4-0.8", "unspecified r"),
    ],
)
def test_label_and_interval(effect, label):
    v = e.extract(f"Smoking was associated with stroke ({effect}).", PAIR)
    assert v and v["measure"] == label and not v["qualified"]


@pytest.mark.parametrize(
    "text",
    [
        TEXT.replace("95%", "90%"),
        TEXT.replace("0.4", "0.7"),
        TEXT.replace("0.4", "-0.4"),
        TEXT.replace("OR", "Pearson r").replace("0.8", "1.8"),
        TEXT.replace("0.6,", "0.6, RR 0.5,"),
        TEXT.replace("was", "could be"),
        TEXT.replace("0.6,", "0.6, adjusted for age,"),
        TEXT.replace("stroke", "stroke and mortality"),
        "After adjusting for smoking and stroke (OR 0.6, 95% CI 0.4 to 0.8).",
        "Stroke was associated with smoking (OR 0.6, 95% CI 0.4 to 0.8).",
    ],
)
def test_no_attribution(text):
    assert e.extract(text, PAIR) is None


def test_contrasts_exclusions_and_followup():
    ref = analysis()
    rows = [
        article(1),
        article(2, TEXT.replace("0.8", "1.0")),
        article(3, TEXT.replace("OR", "HR")),
        article(4, TEXT.replace("stroke", "ischemic stroke")),
        article(5, TEXT + " " + TEXT),
        dict(article(6, "Results: " + TEXT), publicationAlerts=["withdrawn"]),
        article(7, "Study: " + TEXT),
        article(8, TEXT.replace("0.6", "1.6").replace("0.4", "1.4").replace("0.8", "1.8")),
    ]
    records = e.compare(ref, PAIR, rows, ["7"])
    assert {r["source"]: r["relation"] for r in records} == {
        1: e.OPPOSITE,
        2: e.UNCLEAR,
        3: e.DIFFERENT,
        4: e.DIFFERENT,
        8: e.SAME,
    }
    assert e.choose(ref, PAIR, rows, [], set()) == ("prospective cohort", "conflicting", "PMID 1")
    assert e.choose(ref, PAIR, rows, [], {"prospective cohort"})[0] == "sensitivity analysis"
    assert e.choose(ref, PAIR, rows[-1:], [], set())[0] == "meta analysis"
    assert e.choose(ref, PAIR, [], [], set())[0] == "logistic regression"
    assert e.choose(ref, PAIR, [], [], {"logistic regression"})[0] == "reported association"
    for fit in (analysis("smoking (no vs yes)"), analysis(event=0), analysis("another label")):
        assert e.compare(fit, PAIR, rows[:1], [])[0]["relation"] == e.DIFFERENT
    trace = {"abstractScreen": {}, "excludedPmids": ["1", "7"]}
    assert e.retain(ref, rows, [rows[-1]], trace, [])[0] == rows[-1]
    trace["excludedPmids"] = ["7"]
    assert e.retain(ref, rows, [rows[-1]], trace, [rows[-1]]) == rows[:1]
    assert trace["abstractScreen"]["promoted"] == 1


def test_correlation_and_welch():
    x = [1, 2, 3, 4, 5]
    y = [2, 4, 4, 6, 5]
    data = dict(
        figure=dict(kind="scatter", x="X", y="Y", pairs=list(zip(x, y, strict=True))),
        chart=dict(
            rows=[
                dict(label="Pearson r", value=correlation(x, y)),
                dict(label="Spearman ρ", value=correlation(ranks(x), ranks(y))),
            ]
        ),
    )
    assert e.resolve(data, 0)["quantitative"]["bounds"][1] < 1
    assert e.resolve(data, 1)["quantitative"]["bounds"] is None
    data["chart"]["rows"][1]["value"] = 0
    with pytest.raises(ValueError):
        e.resolve(data, 0)
    raw = dict(
        kind="grouped",
        measure="score",
        groupBy="arm",
        missingRule="common",
        groups=[
            dict(
                value=name,
                observed=10,
                count=10,
                statistics=dict(min=0, q1=1, median=2, q3=3, max=5),
            )
            for name in ["usual", "active"]
        ],
        welch=dict(means=[1, 3], sd=[1, 1], lower=1.0604391, upper=2.9395609),
    )
    ref = e.resolve(dict(figure=raw), 0)
    assert ref["quantitative"]["estimate"] == 2
    report = (
        "Arm was associated with score (mean difference 2, 95% CI 1 to 3) for active versus usual."
    )
    assert [
        m["relation"]
        for m in e.compare(
            ref,
            ["arm", "score"],
            [
                article(1, report),
                article(2, report.replace("active versus usual", "usual versus active")),
            ],
            [],
        )
    ] == [e.SAME, e.DIFFERENT]


def test_conflicting_prose_and_interval_are_held():
    rows = [
        article(1, TEXT.replace("was", "was not")),
        article(2, TEXT.replace("was associated with", "increased")),
    ]
    assert all(m["relation"] == e.DIFFERENT for m in e.compare(analysis(), PAIR, rows, []))
    assert e.choose(analysis(), PAIR, rows, [], set())[1] == "methods"
    assert e.extract(TEXT.replace("0.8", "1,200"), PAIR) is None


def test_reordered_ratio_requires_exact_direction():
    passage = "The summary OR of stroke associated with smoking was 2.17 (95% CI (confidence interval): 1.98-2.39)."
    assert e.extract(passage, PAIR)["measure"] == "odds ratio"
    assert e.extract(passage, PAIR[::-1]) is None
    assert e.extract(TEXT + " It disappeared after adjustment.", PAIR)["qualified"]
    assert (
        e.compare(
            analysis(), PAIR, [article(1), dict(article(2), publicationAlerts=["flagged"])], []
        )
        == []
    )


def test_widen_empty_method_search_only():
    read = dict(kind=PUBMED, focus="Study methods · logistic regression", count=0)

    def next_term(row):
        return e.choose(analysis(), PAIR, [], [row], {"logistic regression"})[0]

    assert next_term(read) == "reported intervals"
    assert next_term(dict(read, failure="timeout")) == "reported association"
    assert next_term(dict(read, count=20)) == "reported association"
    query = evidence.interval_query([*PAIR, next_term(read)], "NCBI")
    assert '"smoking"[Title/Abstract] AND "stroke"[Title/Abstract]' in query
    assert "confidence interval" in query and "hasabstract" in query


def test_interval_search_and_context():
    assert '"stroke"[Title]' in evidence.interval_query([*PAIR, "logistic regression"], "NCBI")
    assert '"smoking was not associated with stroke"' in evidence.interval_query(
        [*PAIR, "reported association"], "NCBI"
    )
    with pytest.raises(ValueError):
        evidence.interval_query([*PAIR, "off topic"], "NCBI")
    text = TEXT.replace("stroke", "stroke and mortality")
    report = e.render(
        analysis(),
        [article(1, text), dict(article(2), publicationAlerts=["warning"])],
        {},
        [],
        str,
        str,
    )
    assert "comparison remains open" in report and "Related passages" in report and text in report
    assert e.OPPOSITE not in report


def test_cox_estimate_and_replay_of_followup():
    from math import exp

    term = dict(
        name="smoking",
        estimate=0.4,
        se=0.2,
        hr=exp(0.4),
        lower=exp(0.4 - 1.959963984540054 * 0.2),
        upper=exp(0.4 + 1.959963984540054 * 0.2),
        p=0.045500263896,
    )
    curve = dict(
        name="Cohort",
        n=40,
        events=10,
        median=None,
        steps=[
            dict(time=3, risk=40, events=10, censored=30, survival=0.75, lower=None, upper=None)
        ],
    )
    fig = dict(
        kind="survival",
        origin="entry",
        endpoint="stroke",
        unit="years",
        initial=0,
        curves=[curve],
        hazards=[dict(model="cox", terms=[term], ph=[None, None])],
    )
    ref = dict(e.resolve(dict(figure=fig), 0), publicTerms=PAIR)
    assert ref["quantitative"]["measure"] == "hazard ratio"
    history = [
        dict(citations=[1]),
        dict(focus="Counterevidence · prospective cohort", citations=[1]),
        dict(focus="Counterevidence · sensitivity analysis", failure="timeout"),
    ]
    report = e.render(ref, [article(1, TEXT.replace("OR", "HR"))], {}, history, str, str)
    assert "No new eligible estimate" in report and "Search unavailable" in report
    assert "Review the proportional hazards" in report
    assert "Review time dependence" in report and e.OPPOSITE not in report
    assert "Challenges the direction provisionally" not in report
    from solvio.estimate_reconciliation import propose

    cohort = "We enrolled participants aged 40 to 70 years. "
    hr = TEXT.replace("OR", "HR")
    assert propose(ref, [article(1, cohort + hr)], [])[0]["changes"] == {
        "age": {"low": 40, "high": 70}
    }
    assert not propose(ref, [article(1, cohort + TEXT)], [])
    for label in ["time-dependent", "cause-specific", "post-morbid and pre-morbid"]:
        assert not propose(ref, [article(1, cohort + "In the " + label + " model, " + hr)], [])
    clue = "After adjustment for age, sex, and weight, HR was 1.4 (95% CI 1.1-1.8)."
    paper = article(7, "Smoking and stroke. " + clue)
    (probe,) = propose(ref, [paper], [])
    assert probe["probe"] == "baseline" and "published" not in probe
    low = article(9, "Background.")
    trace = {"abstractScreen": {}}
    assert e.retain(ref, [low, paper], [low], trace, [low]) == [paper]
    trace["topicScreen"] = [dict(pmid="7", flagged=False, screen=dict(fit="unrelated"))]
    assert e.retain(ref, [low, paper], [low], trace, [low]) == [low]
    assert probe["passage"] == clue and probe["changes"] == {"adjust": ["age", "sex"]}
    for modified in [
        "No association. " + clue,
        "Smoking and stroke. " + clue.replace("sex,", "sex interaction,"),
        "Smoking and stroke. " + clue.replace("After", "Without"),
        "Smoking and stroke. " + clue.replace("HR", "OR"),
    ]:
        assert not propose(ref, [article(7, modified)], [])
    assert not propose(ref, [dict(paper, publicationAlerts=["correction"])], [])
    assert not propose(ref, [paper], [{"excludedPmids": ["7"]}])
    assert not propose(dict(ref, publicTerms=["tobacco", "stroke"]), [paper], [])
    (direct,) = propose(ref, [paper, article(2, cohort + hr)], [])
    assert direct["source"] == 2 and "published" in direct
    methods = e.render(ref, [paper], {}, [], str, str)
    assert "An adjustment to investigate" in methods
    assert "An adjustment to investigate" not in e.render(
        ref, [paper], {}, [], str, str, methods_context=False
    )
    term["hr"] = 3
    with pytest.raises(ValueError):
        e.resolve(dict(figure=fig), 0)


def test_grouped_context_keeps_categories_and_withholds_alerts():
    result = "HRs were 1.3 (95% CI 1.1-1.5) and 0.8 (95% CI 0.7-0.9) across quartiles."
    rows = [article(i, f"Smoking and stroke in cohort {i}. {result}") for i in (1, 2)]
    context = e.grouped_hazards(rows, PAIR, [], str, str)
    assert len(context) == 4 and result in context[-1]
    assert not e.grouped_hazards(rows, PAIR, ["1"], str, str)
    assert not e.grouped_hazards(rows, ["other", "stroke"], [], str, str)
    rows[1]["publicationAlerts"] = ["correction"]
    assert not e.grouped_hazards(rows, PAIR, [], str, str)
