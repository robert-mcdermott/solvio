"""Reading a finished report once more for the direction of its results."""

import json

import pytest

from solvio import directions
from solvio.models import Turn
from tests.test_code_chat import desk, native_pool, shared  # noqa: F401
from tests.test_research_tasks import ANSWER, GOAL, block, lead, look, reported  # noqa: F401

pytestmark = pytest.mark.django_db
BACKWARDS = "B was below A by 3.0 (−1.2 to 7.2), which counts against the treatment."
WHY = "The difference B minus A is 3.0, so B is higher."


def reading(*rows):
    return block(read=[dict(sentence=n, right=right, why=why) for n, right, why in rows])


def finish(d, *replies, readings):
    root = d.begin(("Main comparison", "In trial.csv, does change differ between the arms?"))
    d.analysis()
    d.decide(next="report")
    d.script, d.readings = list(replies), list(readings)
    d.step()
    turn = Turn.objects.get(pk=look(root)["report"])
    assert turn.status == "complete"
    return turn, turn.plan["generated"]["report"]


def backwards():
    return reported(findings=[dict(text=BACKWARDS, steps=[1])])


def test_a_backwards_finding_goes_back_to_the_writer(lead):  # noqa: F811
    d = lead
    turn, report = finish(
        d, backwards(), reported(), readings=[reading((2, False, WHY)), reading((2, True, ""))]
    )
    assert report["findings"][0]["text"].startswith("B exceeded A")
    assert "doubts" not in report and "Check the direction" not in turn.answer
    asked = d.read_back[0]
    assert asked["goal"] == GOAL and asked["steps"][0]["estimates"][0]["value"] == 3.0
    assert asked["sentences"][1] == dict(sentence=2, text=BACKWARDS, steps=[1])
    # The answer of the step could repeat the mistake, so only its numbers are shown.
    assert ANSWER not in json.dumps(asked, ensure_ascii=False)
    assert WHY in d.sent[-1][2] and f"“{BACKWARDS}”" in d.sent[-1][2]


def test_the_reader_is_told_what_stays_in_doubt(lead):  # noqa: F811
    twice = [reading((2, False, WHY))] * 2
    turn, report = finish(lead, backwards(), backwards(), readings=twice)
    assert report["doubts"] == [dict(text=BACKWARDS, why=WHY)]
    assert "**Check the direction**" in turn.answer and f"“{BACKWARDS}” {WHY}" in turn.answer


def test_a_correction_that_fails_keeps_the_first_report(lead):  # noqa: F811
    turn, report = finish(
        lead, backwards(), "Sorry.", "No.", "Still no.", readings=[reading((2, False, WHY))]
    )
    assert report["findings"][0]["text"] == BACKWARDS
    assert report["doubts"][0]["why"] == WHY


def test_a_reading_that_cannot_be_used_changes_nothing(lead):  # noqa: F811
    turn, report = finish(lead, reported(), readings=["No idea."] * 3)
    assert "doubts" not in report and len(lead.read_back) == 3


def test_only_sentences_of_the_report_count():
    report = dict(answer="", findings=[dict(text="A is higher.", steps=[1])], unsettled=["Few."])
    rows = [(0, "x"), (1, "x"), (2, "Lower."), (2, "Again."), (3, ""), (9, "x")]
    found = directions.Read(read=[dict(sentence=n, right=False, why=w) for n, w in rows])
    # The answer was left out, one reason is missing, and there are no sentences 0 and 9.
    assert directions.wrong(found, report) == [dict(text="A is higher.", why="Lower.")]


def test_a_report_without_estimates_is_not_read():
    steps = [dict(step=1, question="What is known?", result=dict(answer="Little."))]
    report = dict(answer="Little is known.", findings=[], unsettled=[])
    assert directions.payload("Goal", steps, report)["steps"] == []
