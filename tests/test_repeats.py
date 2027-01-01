"""Repeat one finding on other data, with a plan that is fixed before any result."""

import json
from types import SimpleNamespace

import pytest

from solvio import code_chat, repeats, research_report, research_tasks, studies
from solvio.models import CodeRun, Turn
from tests.test_code_chat import desk, final, native_pool, program, result, shared  # noqa: F401
from tests.test_research_tasks import MAIN, block, lead  # noqa: F401
from tests.test_studies import project, reported  # noqa: F401

pytestmark = pytest.mark.django_db
SECOND = (
    "person,group,delta\n" + "\n".join(f"p{i},{'AB'[i % 2]},{i * 1.7 % 5:.1f}" for i in range(12))
).encode()
QUESTION = "In site2.csv, does delta differ between group B and group A? Use a Welch t-test."
NAME = "Difference"


def estimate(value, low, high, null=0, **extra):
    return dict(name=NAME, value=value, low=low, high=high, null=null, **extra)


FIRST = estimate(3.0, 0.4, 5.6)
ODDS = estimate(2.31, 1.29, 4.15, null=1)


# The verdict


@pytest.mark.parametrize(
    "first, now, verdict",
    [
        (FIRST, estimate(2.5, 0.5, 4.5), "repeated"),
        (FIRST, estimate(-2.5, -4.5, -0.5), "opposite"),
        # No effect fits, and so does one that the first data could have shown.
        (FIRST, estimate(1.5, -1.0, 4.0), "unclear"),
        # It leaves out the first estimate, but a smaller effect of note still fits.
        (FIRST, estimate(0.9, -0.9, 2.7), "unclear"),
        (dict(ODDS), estimate(1.39, 0.87, 2.23, null=1), "unclear"),
        # No effect fits, and nothing that the first data could have shown does.
        (FIRST, estimate(0.2, -0.8, 1.2), "smaller"),
        (estimate(0.6, 0.4, 0.9, null=1), estimate(0.7, 0.5, 0.95, null=1), "repeated"),
        (estimate(0.6, 0.4, 0.9, null=1), estimate(1.5, 1.1, 2.0, null=1), "opposite"),
        (estimate(0.6, 0.4, 0.9, null=1), estimate(1.0, 0.85, 1.2, null=1), "smaller"),
        (dict(ODDS), estimate(1.1, 0.9, 1.35, null=1), "smaller"),
        (FIRST, None, "none"),
        # The first size means nothing in another unit.
        (dict(FIRST, unit="kg"), estimate(0.2, -0.8, 1.2, unit="lb"), "unclear"),
    ],
)
def test_the_verdict_follows_the_fixed_rule(first, now, verdict):
    assert repeats.judge(first, now) == verdict
    assert repeats.verdict_text(verdict, first, now)


def test_the_plan_states_the_limit_that_the_verdict_uses():
    # With an interval this wide, one third of studies would find an effect of this size.
    assert repeats.slight(ODDS) == 1.58 and repeats.slight(FIRST) == 2.03
    assert "lies fully below 1.58" in repeats.rule_text(ODDS)
    assert repeats.power(dict(FIRST, value=2.03, rows=80), 80) == pytest.approx(1 / 3, abs=0.01)
    protective = estimate(0.6, 0.4, 0.9, null=1)
    assert "lies fully above 0.729" in repeats.rule_text(protective)
    # It depends on how precise the first data were, and not on how large the estimate was.
    assert repeats.slight(estimate(5.0, 2.4, 7.6)) == repeats.slight(FIRST)


def test_an_effect_that_is_lost_among_other_questions_is_not_repeated():
    assert repeats.judge(FIRST, estimate(2.5, 0.5, 4.5), corrected=False) == "weak"
    assert repeats.judge(FIRST, estimate(0.2, -0.8, 1.2), corrected=False) == "smaller"


def test_a_repeated_effect_of_another_size_is_named():
    first, now = estimate(8.0, 6.0, 10.0), estimate(2.0, 1.0, 3.0)
    assert repeats.judge(first, now) == "repeated"
    assert "clearly smaller than at first" in repeats.verdict_text("repeated", first, now)
    alike = repeats.verdict_text("repeated", first, estimate(7.0, 5.0, 9.0))
    assert "clearly" not in alike
    ratio = estimate(0.8, 0.7, 0.9, null=1), estimate(0.3, 0.2, 0.45, null=1)
    assert "clearly larger" in repeats.verdict_text("repeated", *ratio)
    failed = repeats.verdict_text("repeated", first, now, failed=True)
    assert "Checks of the new analysis failed" in failed


def test_the_planned_estimate_is_found_and_never_guessed():
    other = dict(estimate(1.0, 0.5, 1.5), name="Adjusted difference")
    found = lambda *e: repeats.measured(FIRST, dict(estimates=list(e)))  # noqa: E731
    same = dict(estimate(2.0, 1.0, 3.0), name="difference ")
    assert found(other, same) == same
    assert found(other) == other
    # Neither of two others is the planned one.
    assert found(other, dict(other, name="Median difference")) is None
    assert found(estimate(2.0, 1.5, 3.0, null=1)) is None
    assert found(estimate(2.0, 1.0, 3.0, level=90)) is None
    assert found(dict(name=NAME, value=2.0, p=0.01)) is None


def test_units_that_are_written_differently_are_the_same():
    one = lambda u: dict(FIRST, unit=u)  # noqa: E731
    assert repeats.same_unit(one("mm Hg"), one("mmHg")) and repeats.same_unit(one(None), FIRST)
    assert not repeats.same_unit(one("%"), one("kg"))
    # A program that leaves the unit out kept it, but a share could be meant as a percentage.
    assert repeats.same_unit(FIRST, one("hours")) and not repeats.same_unit(FIRST, one("%"))


def test_the_chance_to_see_the_effect_grows_with_the_rows():
    first = dict(FIRST, rows=100, read=100)
    small, same, large = (repeats.power(first, n) for n in (20, 100, 1000))
    assert small < same < large and 0.55 < same < 0.7
    said = repeats.chance_text(first, 100)
    assert "about 60%" in said and "all 100 rows can be used" in said
    assert "more than 95%" in repeats.chance_text(first, 1000)
    assert repeats.power(dict(FIRST, rows=0), 100) is None
    assert repeats.chance_text(dict(FIRST, rows=0, read=0), 100) == ""


def test_the_chance_on_a_public_study_uses_the_sizes_of_its_groups():
    def plan(*sizes, several=0):
        groups = [dict(samples=n, people=None) for n in sizes]
        return dict(
            grouping=dict(
                groups=groups, person=dict(known=False, several=several, count=sum(sizes))
            )
        )

    first = dict(FIRST, rows=100, read=100, sizes=[50, 50])
    even, uneven = repeats.chance_of(first, plan(50, 50)), repeats.chance_of(first, plan(95, 5))
    assert "about 60%" in even and "the 100 samples in the confirmed groups" in even
    # As many samples tell less if nearly all of them are in one group.
    assert "about 15%" in uneven
    assert "with themselves" not in even
    # Each person was their own comparison, which this study can't do.
    before = dict(first, paired=True)
    assert "with themselves, and this study can’t" in repeats.chance_of(before, plan(50, 50))
    assert "with themselves" not in repeats.chance_of(before, plan(50, 50, several=50))


def test_the_chance_counts_only_the_rows_that_can_be_used():
    # A survey of thousands, in which the finding is about the few with one disease.
    first = dict(FIRST, rows=200, read=5000)
    assert repeats.expected_rows(first, 5000) == 200
    said = repeats.chance_text(first, 5000)
    assert "about 60%" in said and "about 200 of the 5,000 rows" in said
    # The rows come from the file that most of them were used from.
    rows = [dict(used=20, read=900), dict(used=206, read=5719)]
    assert repeats.used_of(dict(rows=rows)) == dict(rows=206, read=5719)
    # Repeats that were planned before this was kept say nothing.
    assert repeats.chance_text(dict(FIRST, rows=200), 5000) == ""


@pytest.mark.parametrize(
    "words, open_unit",
    [
        ("wt is the birth weight in grams; convert to grams first if it is not in grams.", True),
        ("Birth weight, assumed to be in grams, convert first if it is in ounces.", True),
        ("If wt is not in kilograms, convert it.", True),
        ("If wt.1 isn’t in pounds, convert it to pounds.", True),
        ("Convert the weight if needed.", True),
        ("wt is in ounces. Multiply it by 28.3495 to get grams.", False),
        ("Convert sleep_min to hours by dividing by 60, so the estimate is in hours.", False),
        ("If the model does not converge, use a Poisson model.", False),
        ("Drop rows if smoke is blank. Convert wt from ounces to grams (times 28.3495).", False),
    ],
)
def test_a_plan_may_not_leave_a_unit_to_the_program(words, open_unit):
    plan = repeats.RepeatPlan(
        question="Compare the groups. " + words, columns=[dict(first="bwt", now="wt")]
    )
    assert bool(repeats.undecided(plan)) == open_unit
    noted = repeats.RepeatPlan(question=QUESTION, columns=[dict(now="wt", note=words)])
    assert bool(repeats.undecided(noted)) == open_unit


def nodes(question, **changes):
    """Whether a plan leaves in the patients without affected nodes, whom the first study didn't have."""
    pairs = [dict(first="nodes", now="nodes"), dict(first="time", now="rtime")]
    plan = dict(question=question, columns=pairs, outcome=["rtime"], **changes)
    before = dict(nodes=[1.0, 2.0, 5.0, 51.0], time=[8.0, 2600.0])
    now = dict(nodes=[0.0, 0.0, 1.0, 3.0], rtime=[100.0, 5000.0])
    return repeats.strangers(repeats.RepeatPlan(**plan), before, now)


def test_people_whom_the_first_study_did_not_include_are_noticed():
    [found] = nodes("Compare all women with a Cox model adjusted for nodes and age.")
    assert repeats.stranger_text(found) == (
        "50% of the new rows have a value of nodes outside the range of the first data (1 to 51)."
    )
    # A plan that limits the column has settled it. A longer follow-up is no other kind of people.
    for kept in ("Keep only rows with nodes >= 1.", "Keep women whose nodes is at least 1."):
        assert not nodes(kept)
    pairs = [dict(first="bwt", now="wt")]
    plan = repeats.RepeatPlan(question=QUESTION, columns=pairs, outcome=["other"])
    # All values differ if the unit does, and a few always do.
    assert not repeats.strangers(plan, dict(bwt=[2500.0, 3500.0]), dict(wt=[100.0, 120.0]))
    few = dict(wt=[*[3000.0] * 95, *[4000.0] * 5])
    assert not repeats.strangers(plan, dict(bwt=[2500.0, 3500.0]), few)
    # Nobody may be left out for how they fared, so an unknown outcome stops the check.
    unknown = repeats.RepeatPlan(question=QUESTION, columns=pairs)
    assert not repeats.strangers(unknown, dict(bwt=[1.0, 2.0]), dict(wt=[1.0, 5.0]))


def test_a_patient_number_says_nothing_about_who_was_included(monkeypatch):
    rows = [[str(i), str(i % 3), str(i + 0.5)] for i in range(1, 30)]
    monkeypatch.setattr(repeats, "contents", lambda files: dict(f=(["pid", "nodes", "bmi"], rows)))
    columns = [dict(name=n, type="number") for n in ("pid", "nodes", "bmi")]
    assert set(repeats.values_of([dict(input="f", columns=columns)])) == {"nodes", "bmi"}


def test_typical_values_show_the_unit():
    assert repeats.quartiles([str(v) for v in range(1, 100)]) == [25.0, 50.0, 75.0]
    assert repeats.quartiles(["2523", "NA", "2551", "nan", "2557", *["3000"] * 6])[2] == 3000
    assert repeats.quartiles(["1", "2", "3"]) is None
    assert repeats.quartiles(["a", "b"] * 9 + ["4"] * 8) is None


def test_shared_rows_are_counted_only_where_rows_can_be_told_apart():
    head = b"id,age,pain\n"
    rows = [f"{i},{40 + i},{i % 7}".encode() for i in range(20)]
    more = [f"{i},{70 + i},{i % 5}".encode() for i in range(20)]
    share = lambda a, b: repeats.shared_rows(("a.csv", a), ("b.csv", b))  # noqa: E731
    assert share(head + b"\n".join(rows), head + b"\n".join(rows[:10] + more[:10])) == 0.5
    assert share(head + b"\n".join(rows), head + b"\n".join(more)) == 0
    # Two shared columns can't tell people apart, and neither can columns with few entries.
    assert share(b"id,age\n1,2", b"id,age\n1,2") is None
    few = b"arm,sex,quit\n" + b"\n".join([b"A,f,1", b"B,m,0"] * 10)
    assert share(few, few + b"\nA,f,1") is None


# From the record to the report


@pytest.fixture
def again(project):  # noqa: F811
    d = project
    d.first, d.first_report, _ = d.finish("Did the treatment work?")

    def begin(file=SECOND, name="site2.csv", plan=None, **extra):
        item = d.upload(name, file).json()["id"]
        [entry] = [e for e in d.study().json()["entries"] if e["id"] == str(d.first_report.pk)]
        chosen = {k: entry["findings"][0][k] for k in ("step", "estimate")}
        made = d.start(
            question="ignored",
            files=[item],
            project=str(d.project.pk),
            repeat=dict(entry=entry["id"], **chosen),
            # A repeat reads the chosen files and no others.
            suggest=True,
            **extra,
        )
        if made.status_code != 202 or plan is False:
            return made
        columns = [
            dict(first="arm", now="group"),
            dict(first="change", now="delta", note="Same scale"),
        ]
        planned = dict(approach="Compare the groups.", question=QUESTION, columns=columns)
        d.script = [block(**{**planned, "differs": ["Another clinic."], **(plan or {})})]
        d.step()
        return Turn.objects.get(pk=made.json()["id"])

    def run(root, value=2.5, low=0.5, high=4.5, p=0.02, report=None, replies=(), **changes):
        d.act(root, "start")
        d.analysis(
            f"B exceeded A by {value} (95% interval {low} to {high}).",
            estimates=[dict(estimate(value, low, high), p=p)],
            **changes,
        )
        d.script = [
            *replies,
            report or reported(answer=f"In the new data B exceeded A by {value}."),
        ]
        d.step()
        root.refresh_from_db()
        assert root.plan["task"]["state"] == "done", root.plan["task"].get("notice")
        return Turn.objects.get(pk=root.plan["task"]["report"])

    d.repeat, d.test = begin, run
    return d


def test_the_record_offers_clear_findings_with_their_interval(again):
    d = again
    [entry] = d.study().json()["entries"]
    assert entry["findings"] == [dict(step=1, estimate=NAME, shown="3.0 (0.4 to 5.6)", main=True)]


def test_a_finding_is_repeated_with_a_plan_that_was_fixed_first(again):
    d = again
    root = d.repeat()
    planned = json.loads(d.sent[-1][0])
    first = planned["first_analysis"]
    assert d.systems[-1] == repeats.PLAN
    [new] = planned["files"]
    shown = {c["name"]: c.get("entries") for c in new["columns"]}
    # It sees how the groups are labelled, and no values of other columns.
    assert shown == dict(person=None, group=["A", "B"], delta=None)
    assert first["question"] == MAIN and first["program"] and first["result_was"] == "above 0"
    # The planner doesn't learn how large the first effect was.
    assert not any(n in d.sent[-1][0] for n in ("5.6", "0.03", "3.0 ("))
    task = root.plan["task"]
    assert task["state"] == "ready" and not task["literature"] and not task["databases"]
    assert len(task["steps"]) == 1 and "fixed" not in task["repeat"]
    assert task["suggest"] is False
    assert (
        "lies fully above 0" in task["repeat"]["rule"] and "chance of" in task["repeat"]["chance"]
    )
    assert root.question == f"Does this repeat in new data? {NAME}"

    turn = d.test(root)
    root.refresh_from_db()
    assert root.plan["task"]["repeat"]["fixed"]
    # After the program ran, the report came next. No model chose another step.
    assert research_tasks.DECIDE not in d.systems[-4:]
    assert [s["state"] for s in root.plan["task"]["steps"]] == ["done"]
    writer = json.loads(d.sent[-1][0])
    assert writer["repeat"]["verdict"] == "Repeated"
    found = turn.plan["generated"]["report"]
    assert found["repeat"]["verdict"] == "repeated"
    assert [r["shown"] for r in found["repeat"]["rows"]] == ["3.0 (0.4 to 5.6)", "2.5 (0.5 to 4.5)"]
    assert [r["source"] for r in found["chart"]["rows"]] == ["trial.csv", "site2.csv"]
    assert turn.answer.index("**Repeated.**") < turn.answer.index("In the new data")
    assert "Fixed on" in turn.answer and "Another clinic." in turn.answer

    entries = d.study().json()["entries"]
    [before] = [e for e in entries if e["id"] == str(d.first_report.pk)]
    assert [(r["label"], r["files"]) for r in before["repeats"]] == [("Repeated", ["site2.csv"])]


def test_a_plan_with_an_open_unit_is_written_again(again):
    d = again
    root = d.repeat(plan=False).json()["id"]
    columns = [dict(first="change", now="delta")]
    vague = dict(question=QUESTION + " Convert delta to kg if it is not in kg.", columns=columns)
    settled = dict(question=QUESTION + " delta is in kg, as before.", columns=columns)
    d.script = [block(**vague), block(**settled)]
    d.step()
    task = Turn.objects.get(pk=root).plan["task"]
    assert task["state"] == "ready" and task["steps"][0]["question"].endswith("as before.")


def test_a_plan_with_other_people_is_questioned_once_and_then_marked(again, monkeypatch):
    d = again
    monkeypatch.setattr(
        repeats, "strangers", lambda plan, **_: [dict(name="age", low=60, high=90, share=0.4)]
    )
    root = d.repeat(plan=False).json()["id"]
    plan = dict(question=QUESTION, columns=[dict(first="change", now="delta")])
    d.script = [block(**plan), block(**plan)]
    d.step()
    task = Turn.objects.get(pk=root).plan["task"]
    assert task["state"] == "ready" and not d.script
    assert "40% of the new rows have a value of age" in d.sent[-1][-1]
    assert "Check whether the plan should leave them out." in task["repeat"]["notes"][0]


def test_the_planner_sees_typical_values_of_both_files(again):
    d = again
    rows = [f"q{i},{'AB'[i % 2]},{100 + i / 10}" for i in range(20)]
    d.repeat(file=("person,group,delta\n" + "\n".join(rows)).encode())
    planned = json.loads(d.sent[-1][0])
    [new] = planned["files"]
    [delta] = [c for c in new["columns"] if c["name"] == "delta"]
    assert delta["quartiles"] == [100.0, 101.0, 101.0] and "entries" not in delta
    [old] = planned["first_analysis"]["files"]
    assert any("entries" in c for c in old["columns"])


def test_the_program_gets_the_first_program_and_the_name_of_the_estimate(again):
    d = again
    root = d.repeat()
    d.act(root, "start")
    d.script = [program()]
    d.step()
    asked = d.sent[-1][0]
    assert "Its plan was fixed before anyone saw a result" in asked
    assert '"name": "Difference"' in asked
    assert (
        CodeRun.objects.filter(turn=d.first.plan["task"]["steps"][0]["turn"]).last().program
        in asked
    )
    assert "3.0" not in asked and "5.6" not in asked
    step = Turn.objects.get(pk=Turn.objects.get(pk=root.pk).plan["task"]["steps"][0]["turn"])
    assert "background" not in step.plan["generated"]
    # A second program is written without seeing the first one of either study.
    alone = code_chat.task(step, None, first=False)
    assert (
        "This is the program of the first analysis" not in alone and '"name": "Difference"' in alone
    )


def test_nothing_changes_a_plan_once_it_is_fixed(again):
    d = again
    root = d.repeat()
    step = root.plan["task"]["steps"][0]["id"]
    two = [dict(id=step, question=QUESTION), dict(question="Does delta differ by person?")]
    assert d.act(root, "start", steps=two).status_code == 400
    assert d.act(root, "start", steps=[dict(question=QUESTION)]).status_code == 400
    # The researcher may still change the question before anything has run.
    mine = QUESTION + " Leave out p3."
    assert d.act(root, "start", steps=[dict(id=step, question=mine)]).status_code == 200
    root.refresh_from_db()
    assert root.plan["task"]["steps"][0]["question"] == mine
    refused = d.act(root, "note", text="Use the median instead.")
    assert refused.status_code == 409 and "is fixed" in refused.json()["error"]
    d.act(root, "stop")
    assert d.act(root, "continue", text="Try a rank test.").status_code == 409
    assert d.act(root, "continue").status_code == 200
    root.refresh_from_db()
    assert root.plan["task"]["notes"] == []
    current = Turn.objects.get(pk=root.plan["task"]["steps"][0]["turn"])
    assert current.question == mine


def test_a_plan_without_a_result_may_run_again_unchanged(again):
    d = again
    root = d.repeat()
    d.act(root, "start")
    d.script = [block(cannot_answer="No column holds the outcome.")]
    d.step()
    root.refresh_from_db()
    task = root.plan["task"]
    assert task["state"] == "paused" and "couldn’t be tested" in task["notice"]
    assert research_tasks.DECIDE not in d.systems[-2:]
    assert d.act(root, "continue").status_code == 200
    root.refresh_from_db()
    [step] = root.plan["task"]["steps"]
    assert step["state"] == "running" and len(step["past"]) == 1 and step["question"] == QUESTION


def test_a_finding_that_does_not_repeat_is_called_that(again):
    d = again
    turn = d.test(
        d.repeat(),
        0.2,
        -0.8,
        1.2,
        p=0.7,
        # The first try calls it confirmed.
        replies=[reported(answer="In the new data B exceeded A by 0.2, as expected.")],
        report=reported(answer="In the new data B did not clearly exceed A, by 0.2."),
    )
    found = turn.plan["generated"]["report"]
    assert found["repeat"]["label"] == "Not repeated" and "did not clearly" in found["answer"]
    assert "too small for the first data to show it reliably" in turn.answer


def test_the_same_data_are_refused_and_shared_rows_are_named(again):
    d = again
    from tests.test_code_chat import TABLE as CSV

    refused = d.repeat(CSV, "renamed.csv", plan=False)
    assert refused.status_code == 409 and "the finding came from" in refused.json()["error"]
    # A newer export of the same people is not new either.
    refused = d.repeat(CSV.rstrip() + b"\n" + CSV.splitlines()[1] + b"\n", "newer.csv", plan=False)
    assert (
        refused.status_code == 409 and "rows are also in the first data" in refused.json()["error"]
    )


def test_a_file_with_the_same_name_counts_as_other_data(again):
    d = again
    root = d.repeat(name="trial.csv")
    d.test(root)
    groups = d.study().json()["tests"]
    assert len(groups) == 2 and [len(g["rows"]) for g in groups] == [1, 1]


def test_a_second_repeat_on_the_same_data_says_that_results_were_seen(again):
    d = again
    d.test(d.repeat())
    root = d.repeat()
    assert "already repeated on these data" in root.plan["task"]["repeat"]["notes"][0]
    other = dict(root.plan["task"]["repeat"], seen=["Does age matter?"])
    assert "Another question was already tested on these data" in repeats.data_text(other)[0]


def test_a_repeat_starts_from_its_project_with_a_finding_that_exists(again):
    d = again
    item = d.upload("site2.csv", SECOND).json()["id"]
    chosen = dict(entry=str(d.first_report.pk), step=1, estimate="Something else")
    start = lambda **extra: d.start(files=[item], **extra)  # noqa: E731
    assert start(repeat=chosen, project=str(d.project.pk)).status_code == 404
    assert start(repeat=dict(chosen, estimate=NAME)).status_code == 400
    assert not Turn.objects.filter(plan__task__has_key="repeat").exists()


def test_the_planner_can_say_that_the_files_do_not_fit(again):
    d = again
    root = d.repeat(plan=dict(ask="No column holds the change in pain. Is it delta?"))
    task = root.plan["task"]
    assert task["state"] == "paused" and task["asked"].startswith("No column")
    d.script = [block(question=QUESTION, columns=[dict(first="change", now="missing")])]
    d.script += [block(question=QUESTION, columns=[dict(first="change", now="delta")])]
    assert d.act(root, "continue", text="Yes, delta.").status_code == 200
    d.step()
    root.refresh_from_db()
    task = root.plan["task"]
    assert task["state"] == "ready" and task["repeat"]["columns"][0]["now"] == "delta"
    assert json.loads(d.sent[-2][0])["guidance_from_the_researcher"] == ["Yes, delta."]


def test_rules_of_the_project_reach_the_plan_and_the_program(again):
    d = again
    d.project.instructions = "Leave out participant 7."
    d.project.save()
    root = d.repeat()
    assert json.loads(d.sent[-1][0])["project_instructions"] == "Leave out participant 7."
    d.act(root, "start")
    root.refresh_from_db()
    step = Turn.objects.get(pk=root.plan["task"]["steps"][0]["turn"])
    assert step.plan["generated"]["instructions"] == "Leave out participant 7."


def test_a_repeat_outlives_the_chat_of_the_first_finding(again):
    d = again
    root = d.repeat()
    d.first.thread.delete()
    turn = d.test(root)
    assert turn.plan["generated"]["report"]["repeat"]["verdict"] == "repeated"
    assert len(d.study().json()["entries"]) == 1


def test_later_plans_learn_how_a_finding_fared_elsewhere(again):
    d = again
    d.test(d.repeat())
    d.begin(("Other", MAIN), question="What else matters?", project=str(d.project.pk))
    told = json.loads(d.sent[-1][0])["earlier_in_this_project"]
    [first] = [e for e in told if e["question"] == "Did the treatment work?"]
    assert first["tried_on_other_data"] == [f"Repeated: {NAME}"]


def test_only_sound_and_clear_results_are_offered():
    def turn(passed, *estimates):
        rows = [dict(file="a.csv", read=9, used=9, excluded=[])]
        made = dict(passed=passed, result=dict(estimates=list(estimates), rows=rows))
        return SimpleNamespace(pk="t", question="?", plan=dict(generated=made))

    entry = dict(questions=[dict(main=True, p=0.02, steps=[2])])
    vague = dict(estimate(1.0, -1.0, 3.0), name="Vague")
    main = dict(estimate(2.0, 1.0, 3.0), name="Main", p=0.02)
    side = dict(estimate(5.0, 1.0, 9.0), name="Side", p=0.01)
    twice = dict(estimate(5.0, 1.0, 9.0), name="Twice")
    turns = {1: turn(True, side, vague), 2: turn(True, main, twice, twice), 3: turn(False, side)}
    found = repeats.offered(entry, turns)
    assert [(f["step"], f["estimate"]["name"], f["main"]) for f in found] == [
        (2, "Main", True),
        (1, "Side", False),
    ]


def test_a_repeat_draws_both_results_only_if_they_are_measured_alike():
    rows = [dict(FIRST, source="First data", step=1), dict(FIRST, source="New data", step=1)]
    files = [["a.csv"], ["b.csv"]]
    drawn = repeats.chart(dict(rows=rows, files=files))
    assert [r["name"] for r in drawn["rows"]] == ["First data", "New data"]
    assert drawn["caption"].startswith("Difference, at first and in the new data.")
    ratio = {**estimate(2.0, 1.5, 3.0, null=1), "name": "Odds ratio for quitting"}
    odds = [{**r, **ratio} for r in rows]
    odds = repeats.chart(dict(rows=odds, files=files))
    assert research_report.scale(odds["rows"][0]) == (1, "odds", "")
    from solvio.report_files import estimates_png

    assert estimates_png(drawn)[:4] == b"\x89PNG"
    rows[0]["unit"], rows[1]["unit"] = "hours", "minutes"
    assert repeats.chart(dict(rows=rows, files=files)) is None
    assert research_report.shown_figures(dict(chart=drawn))
    assert studies.repeated([]) == {}
