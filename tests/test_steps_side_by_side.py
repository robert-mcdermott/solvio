"""Steps of a research task that don't need each other run at the same time."""

import json

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from solvio import research_tasks, worker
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
from tests.test_lab_methods import bench  # noqa: F401
from tests.test_research_tasks import (  # noqa: F401
    ANSWER,
    MAIN,
    PAPERS,
    ROBUST,
    block,
    lead,
    look,
    one_by_one,
    reported,
    states,
)

pytestmark = pytest.mark.django_db
SEX = "In trial.csv, does change differ by sex? Use a Welch t-test."
DOSE = "In trial.csv, is dose linked to change? Use a linear model."
ALONE = [("Main comparison", MAIN), ("Rank test", ROBUST), ("Change by sex", SEX)]


def plan(*steps):
    """A plan whose steps give what they wait for as a third item."""
    listed = [
        dict(
            title=s[0],
            question=s[1],
            kind="literature" if s[1] == PAPERS else "analysis",
            after=s[2] if len(s) > 2 else [],
            **(dict(saves=s[3]) if len(s) > 3 else {}),
        )
        for s in steps
    ]
    return block(approach="Compare the arms, then test the result.", steps=listed)


@pytest.fixture
def crew(lead):  # noqa: F811
    d = lead

    def begin(*steps, **extra):
        made = d.start(**extra)
        assert made.status_code == 202, made.content
        d.script = [plan(*steps)]
        d.step()
        return Turn.objects.get(pk=made.json()["id"])

    def write(n):
        """Let n waiting steps write their programs, and run those."""
        for _ in range(n):
            d.script.append(program())
            assert d.step()
        for _ in range(n):
            d.run(result(files=[]))

    def answer(text=ANSWER):
        d.script.append(final(text))
        return d.step()

    d.begin, d.write, d.answer = begin, write, answer
    return d


def running(root):
    turns = Turn.objects.filter(thread=root.thread_id, status="running")
    return {t.question: t.lane for t in turns}


def test_steps_that_need_nothing_run_together(crew):
    d = crew
    root = d.begin(*ALONE, ("Dose", DOSE))
    task = look(root)
    # Three at once, and the fourth when there is room.
    assert [s["state"] for s in task["steps"]] == ["running"] * 3 + ["pending"]
    assert running(root) == {MAIN: 0, ROBUST: 1, SEX: 2}
    assert len({s["turn"] for s in task["steps"][:3]}) == 3
    d.write(3)
    # Each program knows what the others are asked, and that their results are not there yet.
    sent = d.sent[1][0]
    assert '"at_the_same_time": ["' + ROBUST in sent and MAIN not in sent.split('same_time"')[1]
    assert "their results are not known" in sent
    # Two of them may report the same quantity, so they have to define it the same way.
    assert "average it over the rows analysed" in sent
    # The second one ends first. It keeps its number, and the next step takes its place.
    second = Turn.objects.get(question=ROBUST)
    Turn.objects.exclude(pk=second.pk).filter(started=None, status="running").update(
        started=timezone.now()
    )
    d.answer("The rank test agrees. B exceeded A by 3.0.")
    task = look(root)
    assert states(task) == [
        ("Main comparison", "running"),
        ("Rank test", "done"),
        ("Change by sex", "running"),
        ("Dose", "running"),
    ]
    assert running(root) == {MAIN: 0, SEX: 2, DOSE: 1}
    second.refresh_from_db()
    assert second.unread_since is None and task["steps"][1]["finding"].startswith("The rank test")
    # Nothing is decided while steps still run.
    assert research_tasks.DECIDE not in d.systems
    Turn.objects.filter(question__in=[MAIN, SEX]).update(started=None)
    Turn.objects.filter(question=DOSE).update(started=timezone.now())
    d.answer()
    # The chat stays taken, whichever step ends first.
    assert running(root) == {SEX: 0, DOSE: 1} or running(root) == {SEX: 2, DOSE: 0}
    d.answer("Women exceeded men by 3.0.")
    assert running(root) == {DOSE: 0} and research_tasks.DECIDE not in d.systems
    Turn.objects.filter(question=DOSE).update(started=None)
    d.write(1)
    d.answer("Dose was linked to change, by 3.0.")
    d.decide(next="report")
    seen = json.loads(d.sent[-1][0])
    assert [s["title"] for s in seen["finished_steps"]] == [
        "Main comparison", "Rank test", "Change by sex", "Dose",
    ]  # fmt: skip
    d.script = [one_by_one(4), reported()]
    d.step()
    assert look(root)["state"] == "done" and d.step() is None


@pytest.mark.parametrize("after", [(None, None), ([], [1]), (None, [1])])
def test_a_plan_with_an_order_runs_one_by_one(crew, after):
    root = crew.begin(("Main comparison", MAIN, after[0]), ("Rank test", ROBUST, after[1]))
    assert running(root) == {MAIN: 0}


@pytest.mark.parametrize(
    "question",
    [
        "In trial.csv, repeat step 1 with ranks in place of the values.",
        "In trial.csv, does the main result hold without the blanks? Use a Welch t-test.",
        "In trial.csv, does sex explain the difference that the main analysis found?",
        "In trial.csv, add age to the main model's covariates if that model showed a difference.",
        "In people.csv, does change differ by sex? Use a Welch t-test.",
    ],
)
def test_a_question_about_another_step_waits_whatever_the_plan_says(crew, question):
    d = crew
    build = (
        "From trial.csv, build people.csv with one row per person and the columns arm and change."
    )
    root = d.begin(("One table", build, [], "people.csv"), ("Second", question), ("Sex", SEX))
    # The one after it may still go first.
    assert running(root) == {build: 0, SEX: 1}


def test_a_question_may_repeat_the_main_model(crew):
    again = "In trial.csv, fit the same model as the main model (change on arm) with arm by sex."
    root = crew.begin(("Main comparison", MAIN), ("Change by sex", again))
    assert running(root) == {MAIN: 0, again: 1}


def test_a_decision_can_start_several_steps(crew):
    d = crew
    build = (
        "From trial.csv, build people.csv with one row per person and the columns arm and change."
    )
    main = "In people.csv, does change differ between the arms? Use a Welch t-test."
    ranks = "In people.csv, does change differ between the arms? Use a Mann-Whitney test."
    root = d.begin(
        ("One table", build, [], "people.csv"),
        ("Main comparison", main, [1]),
        ("Rank test", ranks, [1]),
        ("Papers", PAPERS, [2]),
    )
    d.script.append(program())
    d.step()
    files = [dict(path="people.csv", caption="One row per person")]
    d.run(result(files=files), files={"people.csv": b"arm,change\nA,1\nA,2\nB,4\nB,5\n"})
    d.answer("The table has 4 people.")
    # Step 9 isn't there, step 2 is the next one already, and neither is a reason to ask again.
    d.decide(next=dict(step=2), also=[3, 9, 2])
    assert not d.script and running(root) == {main: 0, ranks: 1}
    task = look(root)
    assert states(task)[1:3] == [("Main comparison", "running"), ("Rank test", "running")]
    for turn in Turn.objects.filter(question__in=[main, ranks]):
        assert [f["name"] for f in turn.plan["generated"]["files"]] == ["people.csv"]
        assert "The table has 4 people." in json.dumps(turn.plan["generated"]["background"])
    assert not any(s.get("changed") for s in task["steps"])


def test_a_step_that_cannot_run_yet_is_left_in_the_plan(crew):
    d = crew
    build = (
        "From trial.csv, build people.csv with one row per person and the columns arm and change."
    )
    reads = "In people.csv, does change differ between the arms? Use a Welch t-test."
    root = d.begin(
        ("Main comparison", MAIN), ("One table", build, [1], "people.csv"), ("On it", reads, [2])
    )
    d.write(1)
    d.answer()
    d.decide(next=dict(step=2), also=[3])
    assert running(root) == {build: 0} and look(root)["steps"][2]["state"] == "pending"


def test_pause_stops_every_step_and_continue_starts_them_again(crew):
    d = crew
    root = d.begin(*ALONE)
    assert d.act(root, "stop").json()["state"] == "paused"
    task = look(root)
    assert running(root) == {} and [s["state"] for s in task["steps"]] == ["pending"] * 3
    assert all(len(s["past"]) == 1 for s in task["steps"]) and d.step() is None
    assert d.act(root, "continue").json()["state"] == "running"
    assert running(root) == {MAIN: 0, ROBUST: 1, SEX: 2}
    # Stopping one step in the chat pauses the task, so nothing runs on unseen.
    one = Turn.objects.get(question=SEX, status="running")
    assert d.client.post(f"/api/runs/{one.pk}/stop").status_code == 200
    task = look(root)
    assert (task["state"], task["notice"]) == ("paused", research_tasks.PAUSED)
    assert running(root) == {}


def test_guidance_waits_for_the_steps_that_run(crew):
    d = crew
    root = d.begin(*ALONE, ("Dose", DOSE))
    assert d.act(root, "note", text="Look at age as well").status_code == 200
    d.write(3)
    d.answer()
    # The fourth step doesn't start before the guidance was read.
    assert set(running(root)) == {ROBUST, SEX}
    d.answer()
    d.answer()
    assert d.systems.count(research_tasks.DECIDE) == 0
    d.decide(next=dict(step=4), reply="No column holds age.")
    assert json.loads(d.sent[-1][0])["new_guidance"] == ["Look at age as well"]
    assert running(root) == {DOSE: 0}


def test_a_step_without_a_result_does_not_stop_the_others(crew):
    d = crew
    root = d.begin(*ALONE)
    d.script.append(ProviderError("The model is overloaded."))
    d.step()
    task = look(root)
    # What others find is worth waiting for, and nothing new starts.
    assert task["state"] == "running" and task["held"] == "The model is overloaded."
    assert set(running(root)) == {ROBUST, SEX} and 0 in running(root).values()
    d.write(2)
    d.answer()
    assert look(root)["state"] == "running"
    last = d.answer()
    task = look(root)
    assert (task["state"], task["notice"]) == ("paused", "The model is overloaded.")
    assert "held" not in task and states(task)[2] == ("Main comparison", "pending")
    last.refresh_from_db()
    assert last.unread_since
    assert d.act(root, "continue").json()["state"] == "running"
    d.decide(next=dict(step=3))
    assert running(root) == {MAIN: 0}


def test_an_analysis_that_fails_is_a_result(crew, monkeypatch):
    d = crew
    root = d.begin(*ALONE[:2])
    first = Turn.objects.get(question=MAIN)
    Turn.objects.filter(pk=first.pk).update(
        status="failed", notice="No program worked.", plan=first.plan | {"generated": {
            **first.plan["generated"], "label": "No result"}},
    )  # fmt: skip
    # It ended outside a worker, so the sweep has to find it while the other still runs.
    research_tasks.sweep()
    task = look(root)
    assert states(task)[0] == ("Main comparison", "failed") and "held" not in task
    assert running(root) == {ROBUST: 0}


def test_the_sweep_leaves_healthy_tasks_alone(crew, monkeypatch):
    d = crew
    d.begin(*ALONE)
    monkeypatch.setattr(research_tasks, "move_on", lambda *a, **k: pytest.fail("Nothing ended."))
    research_tasks.sweep()


def test_a_task_goes_on_after_the_worker_restarts(crew):
    d = crew
    root = d.begin(*ALONE)
    from asgiref.sync import async_to_sync

    jobs = [async_to_sync(worker.claim)() for _ in range(3)]
    for job in jobs:
        async_to_sync(worker.shutdown_job)(job)
    turns = Turn.objects.filter(status="running", thread=root.thread_id)
    assert turns.count() == 3 and not turns.exclude(started=None).exists()
    d.write(3)
    for _ in range(3):
        d.answer()
    assert [s["state"] for s in look(root)["steps"]] == ["done"] * 3


def test_a_chat_still_does_one_thing_at_a_time(crew):
    d = crew
    root = d.begin(*ALONE)
    refused = d.ask(files=[], thread=root.thread_id, parent=root.pk)
    assert refused.status_code in (400, 409, 429)
    first = Turn.objects.get(question=MAIN)
    with pytest.raises(IntegrityError), transaction.atomic():
        Turn.objects.create(thread=root.thread, question="Another", mode="chat")
    first.refresh_from_db()
    # Three steps of one task take one of the three places a person has.
    assert d.ask().status_code == 202 and d.ask().status_code == 202
    assert d.ask().status_code == 429


def test_the_limit_counts_steps_that_run(crew, monkeypatch):
    d = crew
    monkeypatch.setattr(research_tasks, "MAX_STEPS", 2)
    root = d.begin(*ALONE)
    assert running(root) == {MAIN: 0, ROBUST: 1}
    d.write(2)
    d.answer()
    d.answer()
    turn = Turn.objects.get(pk=look(root)["turn"])
    assert turn.plan["generated"]["kind"] == "report"


def test_a_lab_at_its_limit_finishes_what_runs(crew, monkeypatch):
    d = crew
    calls = []

    def refusal(root, lab):
        calls.append(1)
        return "The lab has reached its daily request limit." if len(calls) > 2 else ""

    monkeypatch.setattr(research_tasks, "refusal", refusal)
    root = d.begin(*ALONE)
    assert running(root) == {MAIN: 0, ROBUST: 1}
    d.write(2)
    d.answer()
    assert look(root)["state"] == "running"
    d.answer()
    task = look(root)
    assert task["state"] == "paused" and task["notice"].startswith("The lab has reached")


def test_an_edited_question_waits_its_turn(crew):
    d = crew
    root = d.begin(*ALONE, review=True)
    steps = [dict(id=s["id"], question=s["question"]) for s in look(root)["steps"]]
    steps[1]["question"] = "In trial.csv, does change differ by arm if blanks count as zero?"
    assert d.act(root, "start", steps=steps).json()["state"] == "running"
    assert running(root) == {MAIN: 0, SEX: 1}


def test_a_lookup_without_names_waits():
    step = dict(kind="lookup", names=[], question="What does it do?", alone=True)
    assert not research_tasks.free({}, step)
    assert research_tasks.free({}, dict(step, names=["IL6"]))
    assert not research_tasks.free({}, dict(step, names=["IL6"], alone=False))


def test_two_chats_do_not_mix(crew):
    d = crew
    one = d.begin(*ALONE[:2])
    # Another worker has the steps of the first chat.
    Turn.objects.filter(status="running").update(started=timezone.now())
    two = d.begin(*ALONE[:2])
    assert running(one) == running(two) == {MAIN: 0, ROBUST: 1}
    d.act(one, "stop")
    assert running(one) == {} and running(two) == {MAIN: 0, ROBUST: 1}


def test_an_old_task_without_lanes_goes_on(crew):
    """A task that was under way before steps could run side by side."""
    task = dict(
        turn="b",
        steps=[
            dict(state="done", turn="a"),
            dict(state="running", turn="b"),
            dict(state="pending", past=["c"]),
        ],
    )
    assert research_tasks.unsettled(task) == ["b"]
    assert research_tasks.unsettled(dict(task, turn="d")) == ["b", "d"]
    assert research_tasks.unsettled(dict(task, turn="c")) == ["b"]
