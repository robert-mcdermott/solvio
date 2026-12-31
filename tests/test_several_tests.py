"""Allowing for the number of tests that a research task ran."""

import json

import pytest

from solvio import several_tests
from solvio.code_contract import BadReply
from solvio.models import Turn
from tests.test_code_chat import desk, native_pool, shared  # noqa: F401
from tests.test_research_tasks import GOAL, MAIN, ROBUST, block, lead, look, reported  # noqa: F401


def as_table(allowance):
    header, rows, _ = several_tests.table_of(allowance)
    return ["| " + " | ".join(row) + " |" for row in (header, *rows)]


def estimate(name, p=None, **more):
    return dict(name=name, value=1.0, p=p, null=0, **more)


def made(*rows, steps=None):
    """Tests named t1, t2 … with these p-values, all in step 1 unless told otherwise."""
    return [
        dict(id=f"t{i}", step=(steps or {}).get(i, 1), name=f"Test {i}", how="", p=p, count=False)
        for i, p in enumerate(rows, 1)
    ]


def sort(found, tested, open_steps=(1,), last=False):
    placed = several_tests.placed(several_tests.Sorted.model_validate(found), tested, last)
    return several_tests.allow(*placed, set(open_steps))


def asked(name, test, main=False, again=()):
    return dict(asks=f"Is there an effect of {name}?", test=test, main=main, again=list(again))


def results(allowance):
    return [(r["main"], r["result"], round(r["corrected"], 4)) for r in allowance["rows"]]


def test_holm_agrees_with_a_published_example():
    # Holm's procedure as in R: p.adjust(c(0.01, 0.02, 0.03, 0.04), "holm")
    assert several_tests.holm([0.01, 0.02, 0.03, 0.04]) == pytest.approx([0.04, 0.06, 0.06, 0.06])
    assert several_tests.holm([0.04, 0.01, 0.9]) == pytest.approx([0.08, 0.03, 0.9])
    assert several_tests.holm([]) == []


def test_the_main_question_is_not_corrected_and_the_others_are():
    found = dict(
        questions=[
            asked("the drug", "t1", main=True, again=["t2"]),
            asked("age", "t3"),
            asked("sex", "t4"),
            asked("smoking", "t5"),
        ],
        checks=["t6"],
    )
    allowance = sort(found, made(0.03, 0.02, 0.001, 0.03, 0.4, 0.001))
    assert results(allowance) == [
        (True, "holds", 0.03),
        (False, "lost", 0.06),
        (False, "holds", 0.003),
        (False, "none", 0.4),
    ]
    text = several_tests.summary(allowance)
    assert "main question stands on its own" in text and "3 further questions" in text
    assert "This result doesn’t hold up" in text and "effect of sex" in text
    assert allowance["checks"] == 1
    table = "\n".join(as_table(allowance))
    assert "| Is there an effect of the drug? (main) | 1 | 0.03 | 0.03 | Holds up |" in table
    assert "| Is there an effect of sex? | 1 | 0.03 | 0.06 | Doesn’t hold up |" in table


def test_several_main_questions_are_corrected_for_one_another():
    found = dict(questions=[asked(n, f"t{i}", main=True) for i, n in enumerate("ab", 1)])
    allowance = sort(found, made(0.03, 0.04))
    assert results(allowance) == [(True, "lost", 0.06), (True, "lost", 0.06)]
    assert "2 main questions" in several_tests.summary(allowance)


def test_the_summary_says_when_no_test_is_the_main_one():
    found = dict(questions=[asked("a", "t1"), asked("b", "t2")])
    text = several_tests.summary(sort(found, made(0.3, 0.4)))
    assert text.startswith("No single test answers the main question. The 2 further questions")


def test_a_test_chosen_after_results_cannot_be_the_main_one():
    tested = made(0.3, 0.01, 0.02, steps={2: 2, 3: 3})
    # The planned test takes the place of the later one, however small its p-value is.
    found = dict(questions=[asked("the drug", "t2", main=True, again=["t1"]), asked("sex", "t3")])
    allowance = sort(found, tested)
    row = allowance["rows"][0]
    assert (row["p"], row["steps"], row["result"], row["other"]) == (0.3, [1], "none", 0.01)
    assert "another way gave a different picture" in several_tests.summary(allowance)
    # Without a planned test, it is one of the further questions.
    found = dict(questions=[asked("the drug", "t2", main=True), asked("sex", "t3", again=["t1"])])
    allowance = sort(found, tested)
    assert allowance["late"] and not any(r["main"] for r in allowance["rows"])
    assert "chosen after results were seen" in several_tests.summary(allowance)


def test_steps_count_as_planned_until_a_test_has_a_result():
    from solvio.research_tasks import before_results

    steps = [
        dict(state="done", changed="The file has two sheets."),
        dict(state="done"),
        dict(state="done", added=True),
        dict(state="skipped"),
        dict(state="done"),
    ]
    assert before_results(dict(steps=steps), {1, 2}) == {1, 2, 4}
    # Step 1 gave no test, so the change to step 2 can't have followed one.
    steps[1]["changed"] = "Step 1 failed."
    assert before_results(dict(steps=steps), {2}) == {1, 2, 4}


@pytest.mark.parametrize(
    ("count", "corrected", "expected"),
    # The count's own p-value, the smallest corrected one, or Simes' over all that were tested.
    [(True, ["t3"], 0.02), (False, ["t1", "t3"], 0.02), (False, [], 0.01)],
)
def test_a_wide_comparison_counts_once(count, corrected, expected):
    tested = made(0.02, 0.0001, 0.5, 0.03)
    tested[0]["count"] = count
    for t in tested:
        t["how"] = "Adjusted for age. q-value over 100 genes."
    wide = dict(
        asks="Which genes differ?", main=True, tests=["t1-t3"], tested=100, corrected=corrected
    )
    allowance = sort(dict(wide=[wide], questions=[asked("age", "t4")]), tested)
    assert allowance["rows"][0]["p"] == pytest.approx(expected)
    assert len(allowance["rows"]) == 2 and allowance["rows"][0]["tested"] == 100


def test_an_uncorrected_p_value_never_stands_for_a_wide_comparison():
    # A real run listed eight outcomes twice, each with its own p-value and then its q-value.
    tested = made(0.19, 0.4, 0.006, 0.047, 0.047, 0.03)
    for i in (1, 3, 4):
        tested[i]["name"] += ", Benjamini-Hochberg adjusted p-value"
    wide = dict(asks="Which outcomes differ?", tests=["t1-t5"], corrected=["t2", "t4-t5"])
    allowance = sort(dict(wide=[wide], questions=[asked("age", "t6", main=True)]), tested)
    row = allowance["rows"][1]
    assert (row["p"], row["tested"], row["result"]) == (0.047, 2, "holds")
    assert several_tests.for_writer(allowance)[1]["comparisons"] == 2
    assert "Which outcomes differ? Covers 2 comparisons." in "\n".join(as_table(allowance))


def test_a_p_value_counts_as_corrected_only_if_its_definition_says_so():
    tested = made(0.0064, 0.3)
    tested[0]["how"] = "Least squares, adjusted for age and height."
    wide = dict(asks="Which are linked?", tests=["t1-t2"], tested=12, corrected=["t1-t2"])
    row = sort(dict(wide=[wide]), tested)["rows"][0]
    assert (round(row["p"], 4), row["result"]) == (0.0768, "none")


def test_a_quoted_corrected_p_value_does_not_make_the_own_one_corrected():
    # A real run gave 22 uncorrected p-values and quoted each corrected one in the definition.
    tested = made(*[0.045 + i / 50 for i in range(22)])
    for t in tested:
        t["how"] = "Odds per 10 Gy; Holm-adjusted p over 22 measures = 1.000."
    wide = dict(asks="Is any linked?", main=True, tests=["t1-t22"], corrected=["t1-t22"])
    row = sort(dict(wide=[wide]), tested)["rows"][0]
    assert (row["result"], row["tested"]) == ("none", 22) and row["p"] > 0.4
    assert "1.000" not in several_tests.hidden(tested[0]["how"])


def test_the_largest_p_value_of_a_set_does_not_stand_for_it():
    """A Benjamini-Hochberg correction leaves it as it is, so it looks corrected beside the others."""
    shares = [(0.0034, 0.048), (0.051, 0.28), (0.061, 0.28), (0.89, 0.89)]
    estimates = [
        estimate(f"Share {i}", p, how=f"Corrected p = {q} for 14 cell types.")
        for i, (p, q) in enumerate(shares)
    ]
    tested = several_tests.tests_in({1: dict(estimates=estimates)})
    wide = dict(
        asks="Which shares differ?", main=True, tests=["t1-t4"], tested=14, corrected=["t1-t4"]
    )
    assert results(sort(dict(wide=[wide]), tested)) == [(True, "holds", 0.0476)]


@pytest.mark.parametrize(
    ("p", "how", "corrected"),
    [
        (0.986, "Holm-adjusted p over 22 measures = 0.9859.", True),
        (0.0273, "p is the smallest BH-adjusted p", True),
        (1.0, "Holm adjustment across six p-values (unadjusted p = 0.97)", True),
        (0.0012, "Moderated model; adjusted p = 0.0273; p not adjusted", False),
        (3.5e-12, "Adjusted p (BH) = 2.1e-08", False),
        (0.0032, "BH q from ols_bh_q = 0.06867.", False),
        (0.003, "Benjamini-Hochberg adjusted p < 0.05", True),
    ],
)
def test_whether_a_p_value_is_corrected_goes_by_the_quoted_one(p, how, corrected):
    test = dict(name="Difference", how=how, p=p)
    assert several_tests.says_corrected(test) is corrected


def test_every_test_needs_exactly_one_place():
    tested = made(0.01, 0.02, 0.03)
    found = dict(questions=[asked("a", "t1", again=["t9"]), asked("b", "t1")], checks=["t2"])
    with pytest.raises(BadReply) as refused:
        sort(found, tested)
    for part in ("no test t9", "t1 is in two places", "no place: t3"):
        assert part in str(refused.value)
    # The last reply is used, and a test without a place counts as a question.
    allowance = sort(found, tested, last=True)
    assert [r["asks"] for r in allowance["rows"]] == ["Is there an effect of a?", "Test 3"]


def test_the_sorting_model_sees_no_result():
    result = dict(
        estimates=[
            estimate(
                "Difference in pain",
                0.0123,
                how="Welch. Adjusted p = 1.6e-16, p = 0.01, FDR < 0.05.",
            ),
            estimate("Mean of arm A"),
            dict(name="Ratio", value=2.0, low=1.5, high=2.7, null=1),
        ]
    )
    found = several_tests.tests_in({2: result})
    assert [(t["id"], t["step"], t["name"]) for t in found] == [
        ("t1", 2, "Difference in pain"),
        ("t2", 2, "Ratio"),
    ]
    # An interval without a p-value is a test too.
    assert found[1]["p"] == pytest.approx(4e-6, rel=0.5)
    sent = json.dumps(several_tests.shown(found, {2: dict(question="Compare the arms.")}))
    assert (
        "0.0123" not in sent and "1.6e-16" not in sent and "0.01" not in sent and "2.7" not in sent
    )
    assert "FDR < 0.05" in sent and "Compare the arms." in sent


@pytest.mark.parametrize(
    ("p", "text"),
    [
        (3e-9, "< 0.0001"),
        (0.0123, "0.012"),
        (0.0504, "0.05"),
        (0.04996, "0.04996"),
        (0.25, "0.25"),
    ],
)
def test_a_p_value_is_never_rounded_across_the_line(p, text):
    assert several_tests.p_text(p) == text


def test_near_misses_do_not_count_as_disagreement():
    assert not several_tests.disagree(0.04, 0.06) and not several_tests.disagree(0.001, 0.04)
    assert several_tests.disagree(0.001, 0.4) and several_tests.disagree(0.3, 0.04)


@pytest.mark.parametrize(
    "name",
    [
        "Change in Harrell's C-index, with CLR minus baseline",
        "Net reclassification improvement at 5 years",
        "Gain in AUC",
        "R² added by the marker",
        "Likelihood ratio, quartile terms beyond the linear term",
    ],
)
def test_a_test_of_something_else_is_no_contradiction(name):
    tested = made(0.0002, 0.27)
    found = dict(questions=[asked("the marker", "t1", main=True, again=["t2"])])
    (row,) = sort(found, tested)["rows"]
    assert row["other"] == 0.27
    tested[1]["name"] = name
    allowance = sort(found, tested)
    assert "other" not in allowance["rows"][0]
    assert "different picture" not in several_tests.summary(allowance)


def test_the_number_of_features_is_not_made_up():
    """Beside a count of genes, a step lists only the ten clearest."""
    tested = [dict(t, name=f"Gene {i}") for i, t in enumerate(made(*[0.001] * 11))]
    tested[0].update(name="Genes with FDR below 0.05", count=True)
    wide = dict(asks="Which genes differ?", main=True, tests=["t1-t11"])
    for said, shown in ((10, "many comp"), (None, "many comp"), (19434, "19,434 comp")):
        allowance = sort(dict(wide=[dict(wide, tested=said)]), tested)
        assert shown in several_tests.summary(allowance)
        assert f"Covers {shown}" in "\n".join(as_table(allowance))
        assert ("tested" in allowance["rows"][0]) is (said == 19434)
    assert several_tests.for_writer(allowance)[0]["comparisons"] == 19434


# In a research task


SORTED = dict(questions=[asked("arm", "t1", main=True), asked("rank", "t2")])


def finish(d, *replies):
    d.analysis()
    d.decide(next=dict(step=2))
    d.analysis()
    d.decide(next="report")
    d.script = list(replies)
    d.step()


@pytest.mark.django_db
def test_the_report_shows_the_correction(lead):  # noqa: F811
    d = lead
    root = d.begin()
    finish(d, block(**SORTED), reported())
    turn = Turn.objects.get(pk=look(root)["report"])
    assert d.systems[-2:] == [several_tests.SORT, d.systems[-1]]
    sent = json.loads(d.sent[-2][0])
    assert sent["goal"] == GOAL and [s["question"] for s in sent["steps"]] == [MAIN, ROBUST]
    assert '"p"' not in d.sent[-2][0]
    told = json.loads(d.sent[-1][0])["number_of_tests"]
    assert [t["main"] for t in told] == [True, False]
    report = turn.plan["generated"]["report"]
    assert report["allowance"]["summary"].startswith("The main question stands on its own")
    assert "Allowing for the number of tests" in turn.answer
    assert "not adjusted for one another" not in turn.answer


@pytest.mark.django_db
def test_a_report_without_a_usable_sorting_says_that_nothing_was_corrected(lead):  # noqa: F811
    d = lead
    root = d.begin()
    finish(d, "No idea.", "Still none.", "Sorry.", reported())
    turn = Turn.objects.get(pk=look(root)["report"])
    assert turn.status == "complete" and "allowance" not in turn.plan["generated"]["report"]
    assert "not adjusted for one another" in turn.answer


@pytest.mark.django_db
def test_a_report_must_say_which_result_does_not_hold_up(lead, monkeypatch):  # noqa: F811
    d = lead
    root = d.begin()
    allowed = several_tests.allow

    def allow(*given):
        found = allowed(*given)
        found["rows"][1].update(result="lost", verdict="Doesn’t hold up", shown=["0.03", "0.217"])
        return found

    monkeypatch.setattr(several_tests, "allow", allow)
    honest = "The rank test doesn't hold up after correction (corrected p 0.217)."
    finish(d, block(**SORTED), reported(), reported(unsettled=[honest]))
    assert "doesn't hold up after allowing" in d.sent[-1][2]
    # The corrected p-value isn't in any step, but the report may quote it.
    turn = Turn.objects.get(pk=look(root)["report"])
    assert turn.plan["generated"]["report"]["unsettled"] == [honest]


def test_a_result_that_another_analysis_does_not_find_is_not_said_to_hold_up():
    # Before adjusting for how ill people were p was 0.018, and afterwards 0.37.
    found = dict(questions=[asked("weight", "t1", main=True, again=["t2"])])
    allowance = sort(found, made(0.018, 0.37))
    assert results(allowance) == [(True, "split", 0.018)]
    assert "| 0.018 | 0.018 | The analyses disagree |" in as_table(allowance)[-1]
    told = several_tests.for_writer(allowance)[0]
    assert (told["after_correction"], told["another_way_gave_p"]) == (
        "The analyses disagree",
        "0.37",
    )
    # Two analyses that agree, and one without a clear effect to begin with, stay as they were.
    assert results(sort(found, made(0.018, 0.03)))[0][1] == "holds"
    assert results(sort(found, made(0.37, 0.018)))[0][1] == "none"


@pytest.mark.django_db
def test_a_report_must_say_that_the_analyses_disagree(lead, monkeypatch):  # noqa: F811
    d = lead
    root = d.begin()
    allowed = several_tests.allow

    def allow(*given):
        found = allowed(*given)
        found["rows"][0].update(result="split", verdict="The analyses disagree", other=0.37)
        return found

    monkeypatch.setattr(several_tests, "allow", allow)
    honest = "The link was no longer clear after adjusting for illness."
    finish(d, block(**SORTED), reported(), reported(unsettled=[honest]))
    assert "must say that the analyses disagree about this" in d.sent[-1][2]
    turn = Turn.objects.get(pk=look(root)["report"])
    assert turn.plan["generated"]["report"]["unsettled"] == [honest]
