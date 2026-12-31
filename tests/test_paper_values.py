"""Values that a later step of a research task takes from papers."""

import json
import re
from types import SimpleNamespace

import pytest

from solvio import paper_values, papers, research_report, research_tasks
from solvio.code_contract import BadReply
from solvio.models import Preference, Turn
from solvio.sources import PUBMED
from tests.test_code_chat import (  # noqa: F401
    TABLE,
    desk,
    final,
    native_pool,
    program,
    result,
    shared,
)
from tests.test_research_tasks import (  # noqa: F401
    MAIN,
    PAPERS,
    block,
    lead,
    look,
    one_by_one,
    reported,
)

pytestmark = pytest.mark.django_db
NEED = "cut-off for low adherence"
SPLIT = (
    "In trial.csv, does change differ between low and high adherence? Use the published cut-off."
)
QUOTE = "Low adherence was defined as taking less than 80% of the prescribed doses"
SOURCES = [
    dict(
        title="Adherence and outcome",
        kind=PUBMED,
        key="PMID 1",
        url="https://pubmed.ncbi.nlm.nih.gov/1/",
        authors="Smith J, Jones A",
        detail="A Journal · 2019",
        excerpt="We studied 412 adults.",
    ),
    dict(
        title="Doses that are missed",
        kind=PUBMED,
        key="PMID 2",
        url="https://pubmed.ncbi.nlm.nih.gov/2/",
        authors="Lee K",
        detail="Other Journal · 2021",
        excerpt="We asked 90 adults. People who missed three or more doses a week did worse. It was small.",
    ),
]


def note(n, quote, where="Methods", **extra):
    return dict(
        {"id": n, "p": n, "where": where, "label": where, "kind": "text", "quote": quote},
        says="",
        text=quote + ".",
        **extra,
    )


READING = dict(
    step=2,
    papers=[
        dict(
            source=1,
            state="whole",
            notes=[
                note(1, "We enrolled 412 adults"),
                note(2, QUOTE),
                note(3, "Change was 2.9 units"),
            ],
        ),
        dict(source=2, state="abstract", why="closed"),
    ],
    cites={"1": [3]},
)


def plan(*needs, order=("literature", "analysis")):
    steps = dict(
        literature=dict(title="Published cut-offs", question=PAPERS, kind="literature", after=[]),
        analysis=dict(title="Change by adherence", question=SPLIT, needs=list(needs)),
    )
    first = dict(title="Main comparison", question=MAIN, after=[])
    return block(approach="Follow published work.", steps=[first, *(steps[k] for k in order)])


def begin(d, *replies, **extra):
    made = d.start(**extra)
    assert made.status_code == 202, made.content
    d.script = list(replies)
    d.step()
    return Turn.objects.get(pk=made.json()["id"])


def searched(root):
    """End the literature step as a search that read one of two papers whole."""
    step = next(s for s in look(root)["steps"] if s["kind"] == "literature")
    turn = Turn.objects.get(pk=step["turn"])
    turn.plan["reading"] = READING
    Turn.objects.filter(pk=turn.pk).update(
        status="complete",
        plan=turn.plan,
        answer="Change was 2.9 units [1]. Missed doses matter [2].",
        sources=SOURCES,
    )
    research_tasks.sweep()
    return turn


def ready(d):
    """A task whose analysis waits for a value, with both other steps finished."""
    root = begin(d, plan(NEED))
    d.script = [program(), final("B exceeded A by 3.0 (95% interval −1.2 to 7.2).")]
    d.step()
    d.run(result(files=[]))
    d.step()
    return root, searched(root)


def test_an_analysis_uses_a_value_from_a_paper_and_links_to_it(lead):  # noqa: F811
    d = lead
    root = begin(d, plan(NEED))
    assert json.loads(d.sent[0][0])["papers_read_whole"] is True
    task = look(root)
    # The search runs beside the first analysis. The step that needs a value waits for it.
    assert [s["state"] for s in task["steps"]] == ["running", "running", "pending"]
    assert task["steps"][2]["needs"] == [NEED] and "alone" not in task["steps"][2]
    search = Turn.objects.get(pk=task["steps"][1]["turn"])
    assert search.plan["task"]["wanted"] == [NEED] and papers.wanted(search) == [NEED]
    assert papers.limit(search) == 6
    d.script = [program(), final("B exceeded A by 3.0 (95% interval −1.2 to 7.2).")]
    d.step()
    d.run(result(files=[]))
    d.step()
    searched(root)
    assert look(root)["steps"][1]["outcome"] == "2 papers from PubMed, 1 read whole"
    taken = dict(what=NEED, value="less than 80% of the prescribed doses", passage="2:1:2")
    said = SPLIT.replace("the published cut-off", "below 80% of doses as low")
    d.script = [
        block(next=dict(step=3)),
        block(next=dict(step=3, from_papers=[dict(taken, value="less than 75%")])),
        block(next=dict(step=3, question=said, from_papers=[taken])),
    ]
    d.step()
    shown = json.loads(d.sent[-1][0])
    assert shown["planned_steps"][0]["needs"] == [NEED]
    passages = shown["finished_steps"][1]["result"]["passages"]
    assert [p["id"] for p in passages] == ["2:1:3", "2:1:1", "2:1:2", "2:2:0"]
    assert f"needs this from the papers: {NEED}" in d.sent[-1][2]
    assert "doesn’t have the number 75" in d.sent[-1][4]
    step = look(root)["steps"][2]
    # Giving what the plan left open is not a change after the results.
    assert "changed" not in step and step["question"] == said
    [value] = step["values"]
    assert value == dict(
        what="Cut-off for low adherence",
        value="less than 80% of the prescribed doses",
        turn=str(search.pk),
        source=1,
        note=2,
        paper="Adherence and outcome",
        by="Smith J et al. · A Journal · 2019".replace("Smith J", "Smith"),
        url="https://pubmed.ncbi.nlm.nih.gov/1/",
        where="Methods",
        quote=QUOTE,
    )
    turn = Turn.objects.get(pk=step["turn"])
    assert turn.plan["generated"]["paper_values"] == [value]
    d.script = [program(), final("Change was 3.0 higher below 80% adherence (−1.2 to 7.2).")]
    d.step()
    assert QUOTE in d.sent[-1][0] and "Use them exactly as given" in d.sent[-1][0]
    d.run(result(files=[]))
    d.step()
    turn.refresh_from_db()
    # The answer may repeat the number of the paper, which no program reported.
    assert turn.status == "complete" and "below 80%" in turn.answer
    d.decide(next="report")
    finding = dict(text="Below the published 80% cut-off, change was 3.0 higher.", steps=[3])
    d.script = [
        one_by_one(2),
        reported(
            findings=[
                dict(finding, passages=["2:1:2"]),
                dict(text="A paper found 2.9 in 412 adults.", steps=[2], passages=["2:1:1"]),
            ]
        ),
        reported(
            findings=[
                finding,
                dict(text="A paper found 2.9 in 412 adults.", steps=[2], passages=["2:1:1"]),
            ]
        ),
    ]
    while Turn.objects.filter(plan__task__step="report", status="running").exists():
        d.step()
    made = Turn.objects.get(pk=look(root)["report"])
    report = made.plan["generated"]["report"]
    assert report["removed"] == 0 and "passages" not in report["findings"][0]
    [place] = report["findings"][1]["passages"]
    assert (place["turn"], place["source"], place["note"]) == (str(search.pk), 1, 1)
    assert "_known" not in place
    [used] = report["record"]["values"]
    assert (used["step"], used["found"], used["value"]) == (3, 2, value["value"])
    assert "**Values from papers**" in made.answer and f"“{QUOTE}”" in made.answer
    assert "(step 2; Smith et al. · A Journal · 2019, Methods)" in made.answer


def test_a_step_can_do_without_a_value_that_no_paper_gives(lead):  # noqa: F811
    d = lead
    root, _ = ready(d)
    other = "In trial.csv, is adherence as a number linked to change? Use a linear model."
    d.script = [
        block(next=dict(step=3, question=other)),
        block(next=dict(step=3, question=other, why="Step 2 found no cut-off for these drugs.")),
    ]
    d.step()
    assert "which result calls for the change" in d.sent[-1][2]
    step = look(root)["steps"][2]
    assert step["changed"].startswith("Step 2") and "values" not in step
    assert "paper_values" not in Turn.objects.get(pk=step["turn"]).plan["generated"]


def test_another_number_in_the_question_is_a_change(lead):  # noqa: F811
    d = lead
    root, _ = ready(d)
    taken = dict(what=NEED, value="80%", passage="2:1:2")
    d.script = [
        block(next=dict(step=3, question=SPLIT + " Leave out the 5 oldest.", from_papers=[taken])),
        block(next=dict(step=3, question=SPLIT + " Low is below 80%.", from_papers=[taken])),
    ]
    d.step()
    assert "which result calls for the change" in d.sent[-1][2]
    assert "changed" not in look(root)["steps"][2]


def test_a_value_can_come_from_an_abstract(lead):  # noqa: F811
    d = lead
    root, search = ready(d)
    taken = dict(what=NEED, value="3 or more missed doses a week", passage="[2:2:0]")
    d.decide(next=dict(step=3, from_papers=[taken]))
    [value] = look(root)["steps"][2]["values"]
    assert (value["where"], value["source"], "note" in value) == ("Abstract", 2, False)
    assert value["quote"] == "People who missed three or more doses a week did worse."


def test_a_plan_puts_the_search_before_the_step_that_needs_it(lead):  # noqa: F811
    d = lead
    root = begin(d, plan(NEED, order=("analysis", "literature")), plan(NEED))
    assert "a literature step must come before it" in d.sent[-1][2]
    assert [s["kind"] for s in look(root)["steps"]][1:] == ["literature", "analysis"]


def test_a_task_without_whole_papers_says_so(lead):  # noqa: F811
    d = lead
    Preference.objects.create(user=d.user, whole_papers=False)
    root = begin(d, plan())
    assert "papers_read_whole" not in json.loads(d.sent[0][0])
    search = Turn.objects.get(pk=look(root)["steps"][1]["turn"])
    assert papers.limit(search) == 0 and "wanted" not in search.plan["task"]


def test_the_researchers_own_wording_no_longer_waits_for_a_paper(lead):  # noqa: F811
    d = lead
    made = d.start(review=True)
    d.script = [plan(NEED)]
    d.step()
    root = Turn.objects.get(pk=made.json()["id"])
    steps = [dict(id=s["id"], question=s["question"]) for s in look(root)["steps"]]
    steps[2]["question"] = "In trial.csv, does change differ below and above 90% adherence?"
    assert d.act(root, "start", steps=steps).status_code == 200
    assert "needs" not in look(root)["steps"][2]


def test_numbers_are_read_as_words_and_figures():
    assert paper_values.numbers("At least two drinks, or 1,200 mg twice") >= {2.0, 1200.0}
    words = "Forty‑three of two hundred and six, then fifteen, ninety and one thousand, two hundred"
    assert paper_values.numbers(words) == {43.0, 206.0, 15.0, 90.0, 1200.0}
    turn = SimpleNamespace(pk="t", plan=dict(reading=READING), sources=SOURCES, answer="[2]")
    for value in ("80%", "80 percent", "less than 80% of doses"):
        [kept] = paper_values.settled(
            [paper_values.Taken(what="a.", value=value, passage="1:1:2")], {1: turn}
        )
        assert kept["value"] == value and kept["what"] == "A"
    for wrong in ("2:1:2", "1:1:9", "1:3:1", "1:2", ""):
        with pytest.raises(BadReply, match="There is no passage"):
            paper_values.settled([paper_values.Taken(value="80%", passage=wrong)], {1: turn})


def test_a_value_keeps_the_sign_that_the_paper_gives():
    lower = note(1, "Pain changed by -3.2 points with exercise and by +1.4 points without")
    reading = dict(READING, papers=[dict(source=1, state="whole", notes=[lower])])
    turn = SimpleNamespace(pk="t", plan=dict(reading=reading), sources=SOURCES, answer="[1]")

    def take(value):
        taken = paper_values.Taken(what="Change in pain", value=value, passage="1:1:1")
        return paper_values.settled([taken], {1: turn})[0]["value"]

    for value in ("−3.2 points", "3.2 points lower", "1.4 points", "+1.4 points"):
        assert take(value) == value
    for value, right in (("3.2 points", "−3.2"), ("-1.4 points", "+1.4")):
        with pytest.raises(BadReply, match=re.escape(f"has {right}. Give the value with the sign")):
            take(value)


def test_a_changed_question_can_drop_the_values_it_had(lead):  # noqa: F811
    d = lead
    root, search = ready(d)
    root.refresh_from_db()
    search.refresh_from_db()
    taken = paper_values.Taken(what=NEED, value="80%", passage="2:1:2")
    held = paper_values.settled([taken], {2: search})
    root.plan["task"]["steps"][2]["values"] = held
    root.save(update_fields=["plan"])
    other = "In trial.csv, is adherence as a number linked to change? Use a linear model."
    d.decide(
        next=dict(step=3, question=other, from_papers=[], why="Step 2 found no clear cut-off.")
    )
    step = look(root)["steps"][2]
    assert step["question"] == other and not step.get("values")
    assert "paper_values" not in Turn.objects.get(pk=step["turn"]).plan["generated"]


def test_long_papers_leave_room_for_every_paper():
    entries = [
        dict(
            source=s, state="whole", notes=[note(n, f"{s}-{n} " + "x" * 600) for n in range(1, 15)]
        )
        for s in range(1, 4)
    ]
    turn = SimpleNamespace(
        pk="t", plan=dict(reading=dict(papers=entries, cites={"3": [9]})), sources=[], answer=""
    )
    ids = [row["id"] for row in paper_values.listed(4, turn)]
    assert ids[:4] == ["4:3:9", "4:1:1", "4:2:1", "4:3:1"] and 15 < len(ids) < 30


def test_files_name_the_paper_behind_a_value():
    value = dict(
        what="Dose", value="2 g", by="Smith · 2019", where="Methods", quote="We gave 2 g", url="u"
    )
    assert paper_values.lines([value]) == ["Dose: 2 g. Smith · 2019, Methods: “We gave 2 g” u"]
    assert research_report.basis(dict(steps=[1, 2])) == "steps 1 and 2"
