"""The two ends of an interval stay the right way round in what a model writes."""

import json

import pytest

from solvio import code_chat, interval_ends
from solvio.models import Turn
from solvio.providers import ProviderError
from tests.test_code_chat import (  # noqa: F401
    desk,
    final,
    native_pool,
    program,
    result,
    shared,
)
from tests.test_research_tasks import block, lead, look, reported  # noqa: F401

pytestmark = pytest.mark.django_db
NAME = "Mean pain, control minus treated (Welch)"
PAIN = dict(name=NAME, value=-0.31, low=-1.87, high=1.24, p=0.69, null=0, shuffle=["change"])
RIGHT = "The interval allows the treatment to lower pain by up to 1.2 or to raise it by up to 1.9."
SWAPPED = (
    "The interval allows the treatment to lower pain by up to 1.9 or to raise it by up to 1.2."
)
TREATED = "treated: from 1.24 lower to 1.87 higher than control"


def claim(lower, higher, group="treated", sentence=1, comparison=1):
    return dict(
        sentence=sentence, comparison=comparison, group=group, lower_by=lower, higher_by=higher
    )


def said(*claims):
    return block(claims=list(claims))


def verdict(text, estimates, *claims):
    asked = interval_ends.questions([text], estimates)
    return interval_ends.swapped(interval_ends.Claims(claims=list(claims)), asked)


# In words


def test_a_difference_is_put_in_words_both_ways_round():
    assert interval_ends.lines([PAIN]) == [
        "control: from 1.87 lower to 1.24 higher than treated",
        TREATED,
    ]
    assert TREATED in interval_ends.told([PAIN])


def test_a_ratio_is_put_in_words_one_way():
    ratio = dict(name="Hazard ratio, yes vs no", value=0.9, low=0.74, high=1.1, null=1)
    assert interval_ends.lines([ratio]) == ["yes: from 26% lower than no to 10% higher"]
    wide = dict(ratio, high=7.3)
    assert interval_ends.lines([wide]) == ["yes: from 26% lower than no to 7.3 times it"]


@pytest.mark.parametrize(
    "changes",
    [
        dict(low=0.2, high=1.2),  # It excludes no effect.
        dict(low=None),
        dict(null=None),
        dict(name="Mean pain at one hour"),
        dict(name="Odds ratio per 10 units (low vs normal)"),
        dict(name="Interaction, (treated minus control) in men minus women"),
        dict(name="Arm difference in men minus arm difference in women (treated minus control)"),
    ],
)
def test_other_estimates_are_left_out(changes):
    assert interval_ends.lines([PAIN | changes]) == []
    assert interval_ends.told([PAIN | changes]) == ""


# Which sentences are worth a question


@pytest.mark.parametrize(
    "text",
    [
        "Pain was 0.31 lower with control (95% CI -1.87 to 1.24; p = 0.69).",
        "The 95% confidence interval was -1.87 to 1.24, so it allows no clear answer.",
        "No clear difference was found, and a modest benefit is still possible.",
        "Pain rose by 1.9 points between the first and the second visit.",
        "The interval allows a benefit of up to 5 points.",
    ],
)
def test_most_sentences_need_no_question(text):
    assert interval_ends.questions([text], [PAIN]) is None


def test_even_intervals_cannot_be_swapped():
    even = PAIN | dict(low=-1.5, high=1.52)
    assert interval_ends.questions([SWAPPED.replace("1.9", "1.5")], [even]) is None


def test_a_semicolon_in_brackets_does_not_split_a_sentence():
    text = "The difference was -0.31 (95% CI -1.87 to 1.24; Welch p = 0.69), so " + SWAPPED[4:]
    assert interval_ends.questions([text], [PAIN])["sentences"] == [text]


# Solvio compares what the sentence says with the interval


@pytest.mark.parametrize(
    "claims",
    [
        [claim(1.2, 1.9)],
        [claim(1.9, 1.2, "control")],
        [claim(1.9, 1.9)],  # “In either direction”
        [claim(1.2, None)],
        [claim(None, None)],
        [claim(5, 7)],  # It is about something else.
        [claim(1.9, 1.2, "placebo")],
        [claim(1.9, 1.2, sentence=9), claim(1.9, 1.2, comparison=9), claim(1.9, 1.2, comparison=0)],
    ],
)
def test_a_right_or_unclear_reading_is_accepted(claims):
    assert verdict(RIGHT, [PAIN], *claims) == []


@pytest.mark.parametrize(
    "claims",
    [
        [claim(1.9, 1.2)],
        [claim(1.9, None)],
        [claim(None, 1.24)],
        [claim(-1.9, 1.2, " Treated ")],
        [claim(1.2, 1.9, "control")],
    ],
)
def test_swapped_ends_are_noticed(claims):
    (found,) = verdict(SWAPPED, [PAIN], *claims)
    assert found["text"] == SWAPPED and found["why"].startswith(f"The interval for “{NAME}” allows")


def test_a_proportion_may_be_given_in_percentage_points():
    rescue = dict(name="Rescue, control minus treated", value=0.2, low=-0.03, high=0.41, null=0)
    text = "The interval allows the treatment to cut rescue by up to 3 points or raise it by 41."
    assert verdict(text, [rescue], claim(3, 41)) and not verdict(text, [rescue], claim(41, 3))


def test_a_ratio_is_compared_only_as_it_was_reported():
    ratio = dict(name="Hazard ratio, yes vs no", value=0.9, low=0.74, high=1.1, null=1)
    text = "The interval allows a hazard that is up to 10% lower or 26% higher."
    assert verdict(text, [ratio], claim(10, 26, "yes"))
    assert not verdict(text, [ratio], claim(26, 10, "yes"))
    assert not verdict(text, [ratio], claim(26, 10, "no"))


def test_a_sentence_may_mean_another_estimate_of_the_same_groups():
    turned = dict(name="Median pain, control minus treated", value=0.3, low=-1.2, high=1.9, null=0)
    assert verdict(SWAPPED, [PAIN], claim(1.9, 1.2))
    assert not verdict(SWAPPED, [PAIN, turned], claim(1.9, 1.2))
    # It has to fit with both sizes.
    half = turned | dict(low=-0.7)
    assert verdict(SWAPPED, [PAIN, half], claim(1.9, 1.2))


# An answer


@pytest.fixture
def reader(desk, monkeypatch):  # noqa: F811
    """Replies to the question what a sentence says, apart from the other replies."""
    d = desk
    real = code_chat.generate
    d.claims, d.asked = [], []

    async def generate(system, messages, **options):
        if system != interval_ends.CLAIMS:
            async for chunk in real(system, messages, **options):
                yield chunk
            return
        d.asked.append(json.loads(messages[0]["content"]))
        item = d.claims.pop(0)
        if isinstance(item, Exception):
            raise item
        yield item

    monkeypatch.setattr(code_chat, "generate", generate)
    return d


def answered(d, *replies, claims=()):
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script, d.claims = [program(), *replies], list(claims)
    d.step()
    d.run(result(files=[], estimates=[PAIN]))
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete" and not d.script and not d.claims
    return turn, turn.plan["generated"]


def warned(plan):
    return [c["warning"] for c in plan["checks"] if c["name"] == interval_ends.CHECK]


def test_the_writer_corrects_swapped_ends(reader):
    d = reader
    turn, plan = answered(
        d, final(SWAPPED), final(RIGHT), claims=[said(claim(1.9, 1.2)), said(claim(1.2, 1.9))]
    )
    assert plan["prose"] == RIGHT and not warned(plan)
    # The writer had the ends in words before it answered.
    assert TREATED in d.sent[1][2]
    assert f"“{SWAPPED}”" in d.sent[2][-1] and TREATED in d.sent[2][-1]
    first = d.asked[0]
    assert first["question"] == turn.question and first["sentences"][0]["text"] == SWAPPED
    assert first["comparisons"] == [dict(comparison=1, name=NAME, groups=["control", "treated"])]
    # The reader isn't told what the interval allows, so that it reports what the text says.
    assert TREATED not in json.dumps(d.asked, ensure_ascii=False)


def test_an_answer_without_ends_needs_no_further_call(reader):
    turn, plan = answered(reader, final("No clear difference was found (−1.87 to 1.24)."))
    assert not reader.asked and len(turn.usage) == 2 and not warned(plan)


def test_the_reader_is_told_if_it_stays_swapped(reader):
    twice = [said(claim(1.9, 1.2))] * 2
    turn, plan = answered(reader, final(SWAPPED), final(SWAPPED), claims=twice)
    assert plan["prose"] == SWAPPED and TREATED in warned(plan)[0]
    assert "**Check before using this result** · The answer may give" in turn.answer
    # It is a doubt about the wording. The numbers passed their checks.
    assert plan["passed"]


@pytest.mark.parametrize(
    "reply",
    ["Sorry.", ProviderError("Busy."), program("again"), final("Pain fell by 77.7 points.")],
)
def test_a_correction_that_cannot_be_used_keeps_the_answer(reader, reply):
    turn, plan = answered(reader, final(SWAPPED), reply, claims=[said(claim(1.9, 1.2))])
    assert plan["prose"] == SWAPPED and warned(plan) and plan["runs"] == 1


@pytest.mark.parametrize("reply", ["No idea.", "{}", "{broken}", ProviderError("Busy.")])
def test_a_reading_that_cannot_be_used_changes_nothing(reader, reply):
    turn, plan = answered(reader, final(SWAPPED), claims=[reply])
    assert plan["prose"] == SWAPPED and not warned(plan)


# A report


def finish(d, monkeypatch, *replies, claims):
    real = code_chat.generate
    asked, claims = [], list(claims)

    async def generate(system, messages, **options):
        if system != interval_ends.CLAIMS:
            async for chunk in real(system, messages, **options):
                yield chunk
            return
        asked.append(json.loads(messages[0]["content"]))
        yield claims.pop(0)

    monkeypatch.setattr(code_chat, "generate", generate)
    root = d.begin(("Main comparison", "In trial.csv, does change differ between the arms?"))
    d.analysis("No clear difference was found.", estimates=[PAIN])
    d.decide(next="report")
    d.script = list(replies)
    d.step()
    turn = Turn.objects.get(pk=look(root)["report"])
    assert turn.status == "complete" and not claims and not d.script
    return turn, turn.plan["generated"]["report"], asked


def report(text):
    return reported(answer="No clear difference was found.", findings=[dict(text=text, steps=[1])])


def test_swapped_ends_in_a_report_go_back_to_the_writer(lead, monkeypatch):  # noqa: F811
    d = lead
    turn, made, asked = finish(
        d,
        monkeypatch,
        report(SWAPPED),
        report(RIGHT),
        claims=[said(claim(1.9, 1.2)), said(claim(1.2, 1.9))],
    )
    assert made["findings"][0]["text"] == RIGHT and "doubts" not in made
    assert f"“{SWAPPED}”" in d.sent[-1][2] and TREATED in d.sent[-1][2]
    assert asked[0]["question"].startswith("Did the treatment work")
    # The writer had the ends in words.
    assert TREATED in d.sent[-2][0]


def test_the_reader_of_a_report_is_told_too(lead, monkeypatch):  # noqa: F811
    turn, made, _ = finish(
        lead,
        monkeypatch,
        report(SWAPPED),
        report(SWAPPED),
        claims=[said(claim(1.9, 1.2))] * 2,
    )
    assert [d["text"] for d in made["doubts"]] == [SWAPPED]
    assert "**Check the direction**" in turn.answer and TREATED in turn.answer


def test_one_sentence_is_doubted_once(lead, monkeypatch):  # noqa: F811
    d = lead
    d.readings = [block(read=[dict(sentence=2, right=False, why="It is the other way round.")])] * 2
    _, made, _ = finish(
        d, monkeypatch, report(SWAPPED), report(SWAPPED), claims=[said(claim(1.9, 1.2))] * 2
    )
    assert [x["why"] for x in made["doubts"]] == ["It is the other way round."]
