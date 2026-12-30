import base64
import io
import json
import zipfile
from datetime import timedelta
from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.utils import timezone

from solvio import (
    code_chat,
    code_checks,
    code_contract,
    code_runs,
    code_tables,
    directions,
    research_tasks,
    worker,
)
from solvio.catalog import routes
from solvio.models import CodeInput, Preference, Turn
from solvio.providers import ProviderError
from solvio.sources import PUBMED
from tests.test_code_chat import (  # noqa: F401
    FENCE,
    TABLE,
    desk,
    final,
    native_pool,
    program,
    result,
    shared,
)
from tests.test_lab_methods import bench  # noqa: F401

pytestmark = pytest.mark.django_db
GOAL = "Did the treatment work, and how sure can we be?"
MAIN = "In trial.csv, does change differ between arm A and arm B? Use a Welch t-test."
ROBUST = "In trial.csv, does change differ by arm with a Mann-Whitney test?"
PAPERS = "What do trials report about change after this treatment?"
ANSWER = "B exceeded A by 3.0 (95% interval −1.2 to 7.2)."


def block(**data):
    return f"{FENCE}json\n{json.dumps(data)}\n{FENCE}"


def planned(*steps, **extra):
    chosen = steps or (("Main comparison", MAIN), ("Rank test", ROBUST))
    listed = [
        dict(title=s[0], question=s[1], kind=s[2] if len(s) > 2 else "analysis") for s in chosen
    ]
    return block(approach="Compare the arms, then test the result.", steps=listed, **extra)


def reported(**changes):
    base = dict(
        answer="Change was higher in arm B by 3.0, but the interval includes no effect.",
        findings=[dict(text="B exceeded A by 3.0 (−1.2 to 7.2).", steps=[1])],
        unsettled=["Four participants are too few for a firm answer."],
        next=["In trial.csv, does change differ by sex?"],
    )
    return block(**{**base, **changes})


def one_by_one(n):
    """Sort each test as a question of its own, the first as the main one."""
    return block(
        questions=[
            dict(asks=f"Question number {i}?", main=i == 1, test=f"t{i}") for i in range(1, n + 1)
        ]
    )


@pytest.fixture
def lead(desk, monkeypatch):  # noqa: F811
    """A chat where a task is planned, run and reported with scripted replies."""
    d = desk
    real = code_chat.generate

    async def generate(system, messages, **options):
        if system == directions.READ and not d.readings:
            # A report is read once more for its directions. Most tests aren't about that.
            yield block(read=[])
            return
        if system == directions.READ:
            d.read_back.append(json.loads(messages[0]["content"]))
            yield d.readings.pop(0)
            return
        d.systems.append(system)
        async for chunk in real(code_chat.PROMPT, messages, **options):
            yield chunk

    d.systems, d.readings, d.read_back = [], [], []
    monkeypatch.setattr(code_chat, "generate", generate)

    def step():
        turn = async_to_sync(worker.claim)()
        if turn:
            async_to_sync(worker.work)(turn)
        return turn

    def start(headers=None, **extra):
        file = d.upload(**(headers or {})).json()["id"]
        data = dict(
            question=GOAL,
            route="default",
            modelVersion=routes()["default"].fingerprint,
            files=[file],
            check=False,
        )
        data.update(extra)
        return d.client.post(
            "/api/code/tasks", data, content_type="application/json", **(headers or {})
        )

    def begin(*steps, headers=None, **extra):
        made = start(headers, **extra)
        assert made.status_code == 202, made.content
        d.script = [planned(*steps)]
        step()
        return Turn.objects.get(pk=made.json()["id"])

    def act(root, action, **extra):
        return d.client.post(
            f"/api/code/tasks/{root.pk}", dict(action=action, **extra), "application/json"
        )

    def analysis(answer=ANSWER, **changes):
        """The program, its run and its answer."""
        d.script.append(program())
        step()
        d.run(result(files=[], **changes))
        d.script.append(final(answer))
        step()

    def decide(**reply):
        d.script.append(block(**reply))
        step()

    d.step, d.start, d.begin, d.act = step, start, begin, act
    d.analysis, d.decide = analysis, decide
    return d


def look(root):
    root.refresh_from_db()
    return root.plan["task"]


def states(task):
    return [(s["title"], s["state"]) for s in task["steps"]]


def test_a_task_plans_runs_adapts_and_reports(lead):
    d = lead
    root = d.begin()
    task = look(root)
    assert d.systems == [research_tasks.PLAN]
    assert '"goal": "Did the treatment work' in d.sent[0][0] and '"literature": ' in d.sent[0][0]
    assert root.status == "complete" and "1. Main comparison: In trial.csv" in root.answer
    # The first step starts at once, without another decision.
    assert states(task) == [("Main comparison", "running"), ("Rank test", "pending")]
    first = Turn.objects.get(pk=task["turn"])
    assert (first.question, first.status) == (MAIN, "running")
    assert first.plan["task"] == dict(root=str(root.pk), step="s1")
    d.analysis()
    assert '"goal": "Did the treatment work' in d.sent[1][0]
    first.refresh_from_db()
    task = look(root)
    assert first.status == "complete" and first.unread_since is None
    assert task["steps"][0]["state"] == "done" and task["steps"][0]["finding"] == ANSWER
    assert task["steps"][0]["outcome"] == "Generated code · partly checked"
    # A result can add a step that was not planned. It runs before the planned one.
    d.decide(
        next=dict(
            title="Change by sex",
            question="In trial.csv, does change differ by sex? Use a Welch t-test.",
            why="Step 1 left an interval that includes no effect.",
        )
    )
    assert d.systems[-1] == research_tasks.DECIDE
    seen = json.loads(d.sent[-1][0])
    assert seen["finished_steps"][0]["result"]["estimates"][0]["value"] == 3.0
    assert seen["planned_steps"] == [
        dict(step=2, title="Rank test", kind="analysis", question=ROBUST)
    ]
    task = look(root)
    assert states(task)[1:] == [("Change by sex", "running"), ("Rank test", "pending")]
    assert task["steps"][1]["added"] and task["steps"][1]["why"].startswith("Step 1 left")
    second = Turn.objects.get(pk=task["turn"])
    assert second.question.endswith("Use a Welch t-test.") and second.status == "running"
    d.analysis("Women exceeded men by 3.0.")
    # Earlier answers reach the next program, so that it can keep the same rules.
    assert ANSWER[:20] in d.sent[-2][0] and "keep the exclusions" in d.sent[-2][0]
    d.decide(next=dict(step=3, question=ROBUST + " Exclude blanks.", why="Step 1 had a blank."))
    task = look(root)
    assert task["steps"][2]["planned"] == ROBUST and task["steps"][2]["changed"]
    d.analysis()
    d.decide(next="report")
    task = look(root)
    last = Turn.objects.get(pk=task["turn"])
    assert last.plan["generated"]["kind"] == "report" and last.status == "running"
    d.script = [one_by_one(3), reported()]
    d.step()
    task = look(root)
    last.refresh_from_db()
    assert task["state"] == "done" and task["report"] == str(last.pk) and last.unread_since
    report = last.plan["generated"]["report"]
    assert report["tests"] == 3 and report["removed"] == 0
    assert "| 2. Change by sex | added | Generated code · partly checked |" in last.answer
    assert "| 3. Rank test | changed |" in last.answer
    assert "The 2 further questions are corrected" in last.answer
    assert d.step() is None
    # Nothing but the report asks for attention.
    assert Turn.objects.filter(unread_since__isnull=False).count() == 1
    packed = d.client.get(f"/api/code/tasks/{root.pk}/bundle.zip")
    names = zipfile.ZipFile(io.BytesIO(packed.content)).namelist()
    assert "REPORT.md" in names and "step-2-change-by-sex/analysis.py" in names
    assert last.answer.startswith(
        f"**Research report.** {root.model} planned the steps and wrote this summary."
    )
    words = zipfile.ZipFile(io.BytesIO(packed.content)).read("REPORT.md").decode()
    assert f"Planned by {root.model}." in words
    # The report can lead to another question about the same files.
    again = d.ask("Does change differ by sex?", files=[], thread=root.thread_id, parent=last.pk)
    assert again.status_code == 202, again.content


def test_the_report_may_only_use_reported_numbers(lead):
    d = lead
    root = d.begin(("Main comparison", MAIN))
    d.analysis()
    d.decide(next="report")
    invented = dict(text="The effect was 41.5 units.", steps=[1])
    d.script = [
        reported(findings=[invented]),
        reported(findings=[dict(text="Nothing.", steps=[4])]),
        reported(findings=[invented, dict(text="B exceeded A by 3.0.", steps=[1])]),
    ]
    d.step()
    turn = Turn.objects.get(pk=look(root)["report"])
    assert "41.5" in d.sent[-2][2] and "Step 4 has no result" in d.sent[-1][4]
    report = turn.plan["generated"]["report"]
    assert [f["text"] for f in report["findings"]] == ["B exceeded A by 3.0."]
    assert report["removed"] == 1 and "41.5" not in turn.answer


def test_a_plan_can_be_reviewed_and_edited_first(lead):
    d = lead
    root = d.begin(review=True)
    task = look(root)
    assert task["state"] == "ready" and d.step() is None and root.unread_since
    assert d.act(root, "note", text="Hurry").status_code == 409
    assert d.act(root, "start", steps=[dict(question="short")]).status_code == 400
    first, second = task["steps"]
    edited = [
        dict(id=second["id"], question=second["question"]),
        dict(question="In trial.csv, does change depend on sex?"),
    ]
    assert d.act(root, "start", steps=edited).json()["state"] == "running"
    task = look(root)
    assert [s["question"] for s in task["steps"]] == [ROBUST, edited[1]["question"]]
    # Changes before any result are part of the plan.
    assert not any(s.get("added") or s.get("changed") for s in task["steps"])
    assert Turn.objects.get(pk=task["turn"]).question == ROBUST
    assert d.act(root, "start").status_code == 409


def test_stop_guide_and_continue(lead):
    d = lead
    root = d.begin()
    turn = Turn.objects.get(pk=look(root)["turn"])
    assert d.client.post(f"/api/runs/{turn.pk}/stop").status_code == 200
    task = look(root)
    assert (task["state"], task["notice"]) == ("paused", "You paused this task.")
    assert task["steps"][0]["state"] == "pending" and task["steps"][0]["past"] == [str(turn.pk)]
    assert d.step() is None
    # Without guidance the same step starts again.
    assert d.act(root, "continue").json()["state"] == "running"
    task = look(root)
    assert "notice" not in task and Turn.objects.get(pk=task["turn"]).question == MAIN
    d.analysis()
    # Guidance reaches the decision that is already waiting, and only once as new.
    assert d.act(root, "note", text="Look at sex as well").json()["state"] == "running"
    d.decide(next=dict(step=2), reply="I run the rank test first. trial.csv has no sex column.")
    assert json.loads(d.sent[-1][0])["new_guidance"] == ["Look at sex as well"]
    assert look(root)["notes"][0]["reply"].endswith("no sex column.")
    assert d.act(root, "stop").json()["state"] == "paused"
    assert Turn.objects.filter(status="running").count() == 0
    assert d.act(root, "report").json()["state"] == "running"
    d.script = [reported()]
    d.step()
    task = look(root)
    assert task["state"] == "done" and states(task)[1] == ("Rank test", "pending")
    # A step that never ran is shown as such.
    assert "| 2. Rank test | planned | Not run |" in Turn.objects.get(pk=task["report"]).answer
    assert d.act(root, "continue").status_code == 409


def test_guidance_is_never_passed_over(lead, monkeypatch):
    d = lead
    root = d.begin()
    d.analysis()
    # Guidance sent while the model was deciding is read before anything else runs.
    real = research_tasks.apply

    def late(turn, decision, seen):
        if not look(root)["notes"]:
            assert d.act(root, "note", text="How does change vary with age?").status_code == 200
        return real(turn, decision, seen)

    monkeypatch.setattr(research_tasks, "apply", late)
    d.decide(next="report")
    task = look(root)
    assert states(task)[1] == ("Rank test", "pending") and not task["notes"][0].get("used")
    assert Turn.objects.get(pk=task["turn"]).stage == "Reading your guidance"
    # A decision has to say what happens with it.
    d.script = [block(next="report"), block(next="report", reply="No column holds age.")]
    d.step()
    assert "what you will do about new_guidance" in d.sent[-1][2]
    assert look(root)["notes"][0] == dict(
        text="How does change vary with age?", after=1, used=True, reply="No column holds age."
    )
    # The report is being written now, so a new note would go unread.
    refused = d.act(root, "note", text="One more thing")
    assert refused.status_code == 409 and "Send this as a question" in refused.json()["error"]
    d.script = [reported()]
    d.step()
    assert look(root)["state"] == "done"
    assert '"your_reply": "No column holds age."' in d.sent[-1][0]


def test_the_model_can_ask_the_researcher(lead):
    d = lead
    made = d.start()
    root = Turn.objects.get(pk=made.json()["id"])
    d.script = [block(ask="Which outcome matters most?")]
    d.step()
    task = look(root)
    assert task["state"] == "paused" and task["asked"] == root.answer and root.unread_since
    assert d.act(root, "continue").status_code == 400
    d.act(root, "continue", text="Use change")
    d.script = [planned()]
    d.step()
    assert "Which outcome matters most?" in d.sent[-1][0] and "Use change" in d.sent[-1][0]
    d.analysis()
    d.decide(ask="Should blanks count as zero?")
    task = look(root)
    asked = Turn.objects.get(pk=task["turn"])
    assert task["state"] == "paused" and asked.answer == "Should blanks count as zero?"
    assert asked.status == "complete" and asked.unread_since and d.step() is None
    d.act(root, "continue", text="No, leave them out")
    d.script = [block(ask="Are you sure?"), block(next=dict(step=2), reply="Blanks are left out.")]
    d.step()
    task = look(root)
    assert "asked" not in task and states(task)[1] == ("Rank test", "running")


def test_failures_pause_only_when_a_person_is_needed(lead):
    d = lead
    root = d.begin()
    # A program that never works is a result, and the task can go around it.
    d.script = [program()] * code_chat.MAX_RUNS
    for _ in range(code_chat.MAX_RUNS):
        d.step()
        d.run(reason="error", stderr="ValueError: no")
    d.step()
    task = look(root)
    assert task["state"] == "running" and states(task)[0] == ("Main comparison", "failed")
    # There is nothing to report yet.
    d.script = [block(next="report"), block(next=dict(step=2))]
    d.step()
    assert "No step has a result yet" in d.sent[-1][2]
    d.script = [ProviderError("The model is overloaded.")]
    d.step()
    task = look(root)
    assert (task["state"], task["notice"]) == ("paused", "The model is overloaded.")
    assert states(task)[1] == ("Rank test", "pending")
    Preference.objects.create(user=root.thread.owner, generated_code=False)
    d.act(root, "continue")
    task = look(root)
    assert task["state"] == "paused" and "switched off" in task["notice"]


def test_a_literature_step_searches_and_keeps_file_names_out(lead):
    d = lead
    made = d.start()
    root = Turn.objects.get(pk=made.json()["id"])
    leaky = ("Published trials", "Do trials like trial.csv report the same?", "literature")
    d.script = [
        planned(("Main comparison", MAIN), leaky),
        planned(("Main comparison", MAIN), ("Published trials", PAPERS, "literature")),
    ]
    d.step()
    assert "names “trial.csv” from the files" in d.sent[-1][2]
    d.analysis()
    d.decide(next=dict(step=2))
    task = look(root)
    turn = Turn.objects.get(pk=task["turn"])
    assert (turn.mode, turn.tools, turn.question) == ("research", [PUBMED], PAPERS)
    assert "generated" not in turn.plan and turn.plan["fresh"] and turn.status == "running"
    # The search lost its place in the plan. The sweep still finds the task.
    Turn.objects.filter(pk=turn.pk).update(
        status="complete",
        plan=dict(policy=turn.plan["policy"]),
        answer="## Bottom line\nA trial of 412 people found a gain of 2.9 units [1].",
        sources=[dict(title="A trial", kind="PubMed")],
    )
    research_tasks.sweep()
    task = look(root)
    assert task["steps"][1]["outcome"] == "1 paper from PubMed"
    assert task["steps"][1]["finding"] == "A trial of 412 people found a gain of 2.9 units."
    d.decide(next="report")
    d.script = [reported(findings=[dict(text="One trial of 412 found 2.9.", steps=[2])])]
    d.step()
    assert "412" in Turn.objects.get(pk=look(root)["report"]).answer


def test_a_search_that_finds_nothing_says_what_it_looked_for(lead):
    d = lead
    root = d.begin(("Main comparison", MAIN), ("Published trials", PAPERS, "literature"))
    d.analysis()
    d.decide(next=dict(step=2))
    turn = Turn.objects.get(pk=look(root)["turn"])
    turn.plan["terms"] = ["change after treatment", "trial", "older adults"]
    Turn.objects.filter(pk=turn.pk).update(
        status="failed", plan=turn.plan, notice="No usable PubMed records found."
    )
    research_tasks.sweep()
    assert look(root)["steps"][1]["state"] == "failed"
    d.decide(next="report")
    found = json.loads(d.sent[-1][0])["finished_steps"][1]["result"]
    assert found["searched_for_all_of"] == turn.plan["terms"]
    assert found["notice"] == "No usable PubMed records found."


def test_steps_end_at_the_limit_and_literature_can_be_off(lead, monkeypatch):
    d = lead
    monkeypatch.setattr(research_tasks, "MAX_STEPS", 1)
    root = d.begin(literature=False)
    assert '"literature": false' in d.sent[0][0] and look(root)["literature"] is False
    d.analysis()
    # The report follows without another decision.
    turn = Turn.objects.get(pk=look(root)["turn"])
    assert turn.plan["generated"]["kind"] == "report"
    with pytest.raises(code_chat.BadReply, match="not available"):
        research_tasks.check_step(
            research_tasks.Step(title="Papers", kind="literature", question=PAPERS), look(root), []
        )


def test_a_task_uses_a_saved_method_that_fits(bench, monkeypatch):  # noqa: F811
    d = bench
    method, _ = d.save(d.headers)
    file = d.upload(**d.headers).json()["id"]
    made = d.post("tasks", d.headers, **d.body(question=GOAL, files=[file], check=False))
    root = Turn.objects.get(pk=made.json()["id"])
    steps = [dict(title="Compare the arms", kind="method", method="m1", question="")]
    d.script = [block(approach="", steps=steps)]
    async_to_sync(worker.work)(async_to_sync(worker.claim)())
    task = look(root)
    assert task["methods"][0]["id"] == str(method.pk) and method.name in d.sent[-1][0]
    turn = Turn.objects.get(pk=task["turn"])
    assert turn.plan["generated"]["method"]["id"] == str(method.pk)
    assert turn.question == method.question
    calls = len(d.sent)
    async_to_sync(worker.work)(async_to_sync(worker.claim)())
    d.run(result(files=[]))
    async_to_sync(worker.work)(async_to_sync(worker.claim)())
    assert len(d.sent) == calls and look(root)["steps"][0]["outcome"].startswith("Your method")


def test_a_task_belongs_to_one_person_and_its_files_expire(lead):
    d = lead
    root = d.begin()
    d.client.force_login(User.objects.create_user("someone-else"))
    assert d.act(root, "stop").status_code == 404
    assert d.client.get(f"/api/code/tasks/{root.pk}/bundle.zip").status_code == 404
    d.client.force_login(root.thread.owner)
    d.act(root, "stop")
    code_runs.CodeInput.objects.update(created=timezone.now() - code_runs.KEEP_INPUTS * 2)
    code_runs.tidy(timezone.now())
    d.act(root, "continue")
    assert "removed after 24 hours" in look(root)["notice"]


def test_a_step_without_a_summary_shows_its_main_numbers(lead):
    """A summary that quotes unknown numbers is withheld. The label would be no finding."""
    d = lead
    root = d.begin()
    d.script.append(program())
    d.step()
    d.run(result(files=[]))
    # Solvio asks again twice before it withholds the summary.
    d.script += [final("B exceeded A by 47.3 in 912 people.")] * 3
    d.step()
    step = look(root)["steps"][0]
    generated = Turn.objects.get(pk=step["turn"]).plan["generated"]
    assert generated["prose"] == "" and generated["removed"] == 1
    first = generated["result"]["estimates"][0]
    assert step["state"] == "done" and "wrote this program" not in step["finding"]
    assert step["finding"].startswith(first["name"] + ": 3 (-1.2 to 7.2).")


def test_a_finding_keeps_column_names_and_drops_markup():
    text = "**Result**\nThe *drug* arm had lower il6_pg_ml, `crp` and __age__ [2, 3]. It was 0.7."
    assert research_tasks.headline(text) == (
        "The drug arm had lower il6_pg_ml, crp and age. It was 0.7."
    )


def test_a_method_step_names_its_file_and_keeps_its_question(bench, lead):  # noqa: F811
    d = lead
    method, _ = bench.save(bench.headers)
    other = TABLE.replace(b"6.0", b"60.0")
    files = [
        d.upload(n, t, **d.headers).json()["id"] for n, t in (("b1.csv", TABLE), ("b2.csv", other))
    ]
    made = d.start(d.headers, files=files)
    root = Turn.objects.get(pk=made.json()["id"])
    asked = "In b2.csv, among women only, does change differ between arms A and B?"
    d.script = [
        block(
            approach="", steps=[dict(title="Batch 2", kind="method", method="m2", question=asked)]
        )
    ]
    d.step()
    shown = json.loads(d.sent[-1][0])["methods"]
    assert [(m["key"], m["reads"]) for m in shown] == [("m1", ["b1.csv"]), ("m2", ["b2.csv"])]
    turn = Turn.objects.get(pk=look(root)["turn"])
    assert turn.question == method.question + " (Reads b2.csv.)"
    assert turn.plan["generated"]["files"][0]["original"] == "b2.csv"


def test_a_method_that_could_swap_two_files_is_not_offered(bench, lead):  # noqa: F811
    d = lead
    method, _ = bench.save(bench.headers)
    wanted = method.inputs[0]
    method.inputs = [dict(wanted, name="before.csv"), dict(wanted, name="after.csv")]
    method.save()

    def offered(*names):
        files = [d.upload(n, TABLE + n.encode() + b",9\n", **d.headers).json()["id"] for n in names]
        root = Turn.objects.get(pk=d.start(d.headers, files=files).json()["id"])
        return async_to_sync(research_tasks.usable_methods)(root)

    # An extra arm keeps the method away too, since nobody confirms the match.
    assert offered("x.csv", "y.csv") == []
    TABLES = [d.upload(n, TABLE, **d.headers).json()["id"] for n in ("after.csv", "before.csv")]
    Turn.objects.filter(status="running").update(status="stopped")
    root = Turn.objects.get(pk=d.start(d.headers, files=TABLES).json()["id"])
    found = async_to_sync(research_tasks.usable_methods)(root)
    assert [m["reads"] for m in found] == [["before.csv", "after.csv"]]
    Turn.objects.filter(status="running").update(status="stopped")
    same = [d.upload(n, TABLE, **d.headers).json()["id"] for n in ("one.csv", "two.csv")]
    root = Turn.objects.get(pk=d.start(d.headers, files=same).json()["id"])
    assert async_to_sync(research_tasks.usable_methods)(root) == []


def test_a_report_cannot_slip_in_small_numbers(lead):
    d = lead
    root = d.begin(("Main comparison", MAIN))
    d.analysis()
    d.decide(next="report")
    d.script = [
        reported(
            answer="B exceeded A by 3.0. That is 9 points, an 8% lower risk of relapse.",
            findings=[
                dict(text="B exceeded A by 3.0 in 1 of 2 analyses (step 1).", steps=[1]),
                dict(text="Symptoms fell 9 points.", steps=[1]),
            ],
        )
    ] * 3
    d.step()
    assert "9" in d.sent[-1][2] and "8%" in d.sent[-1][2]
    report = Turn.objects.get(pk=look(root)["report"]).plan["generated"]["report"]
    assert report["answer"] == "B exceeded A by 3.0." and report["removed"] == 2
    assert [f["text"] for f in report["findings"]] == [
        "B exceeded A by 3.0 in 1 of 2 analyses (step 1)."
    ]


def test_a_published_number_must_be_called_published():
    papers = "A trial of 412 people found a gain of 2.9 units."
    nothing = code_contract.Result(status="answered")
    find = research_tasks.strays_in(papers)
    assert find("Published trials found a gain of 2.9 units.", nothing, "") == []
    assert find("Treatment raised the score by 2.9 units.", nothing, "") == ["2.9"]


def test_a_task_outlives_a_search_approval_that_nobody_answered(lead):
    d = lead
    root = d.begin(("Main comparison", MAIN), ("Published trials", PAPERS, "literature"))
    d.analysis()
    d.decide(next=dict(step=2))
    then = timezone.now() - timedelta(hours=24, seconds=1)
    Turn.objects.filter(pk=look(root)["turn"]).update(status="awaiting", started=then)
    Turn.objects.filter(pk=root.pk).update(created=then - timedelta(hours=1))
    async_to_sync(worker.expire)()
    task = look(root)
    assert task["state"] == "paused" and "approval expired" in task["notice"]


def test_a_search_keeps_out_codes_from_the_files():
    files = [dict(name="smith_unpublished.csv", columns=[dict(name="arm"), dict(name="il6_pg")])]
    results = [dict(groups=[dict(where=dict(arm=v)) for v in ("KX-4471", "Placebo", "rs429358")])]
    task = dict(literature=True, methods=[])

    def ask(question, said=""):
        step = research_tasks.Step(title="Papers", kind="literature", question=question)
        return research_tasks.check_step(step, task, files, said=said, results=results)

    for leak in ("the smith_unpublished results", "il6_pg in sepsis", "KX-4471 in melanoma"):
        with pytest.raises(code_chat.BadReply, match="from the files"):
            ask(f"What is known about {leak}?")
    assert ask("What do trials report about KX-4471 in melanoma?", said="How does KX-4471 act?")
    assert ask("What is known about rs429358 and placebo response?")


def test_an_answer_waits_while_another_question_runs(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [block(ask="Which outcome matters most?")]
    d.step()
    assert d.ask("Does change differ by sex?", thread=root.thread_id).status_code == 202
    refused = d.act(root, "continue", text="Use change")
    assert refused.status_code == 409 and "still running" in refused.json()["error"]


BUILD = "In trial.csv, build one row per participant with arm and change, without blanks."
READS = "In people.csv, does change differ between arm A and arm B? Use a Welch t-test."
PEOPLE = b"arm,change\nA,1.4142\nA,2.5\nB,4.0\nB,6.0\n"


def linking(*later):
    first = dict(title="Build the table", question=BUILD, saves="people.csv")
    later = later or (dict(title="Main comparison", question=READS),)
    return block(approach="Build one table, then compare the arms.", steps=[first, *later])


def build(d, table=PEOPLE, **extra):
    """The first step of a plan, up to its answer."""
    d.script.append(program())
    d.step()
    kept = dict(
        result(files=[dict(path="people.csv", caption="One row per participant")]), estimates=[]
    )
    d.run(kept, files={"people.csv": table, **extra})
    d.script.append(final("The table has four participants."))
    d.step()


def test_a_later_step_reads_a_table_that_an_earlier_step_made(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [linking()]
    d.step()
    task = look(root)
    assert task["steps"][0]["saves"] == "people.csv" and "saves" not in task["steps"][1]
    # The program is told to save the table, and a run without it isn't accepted.
    d.script = [program()]
    d.step()
    assert "Save the table that the question describes as out/people.csv" in d.sent[-1][0]
    d.run(result(files=[]))
    d.script = [program()]
    d.step()
    assert "out/people.csv was not written" in d.sent[-1][2]
    d.run(
        dict(result(files=[dict(path="people.csv", caption="One row per participant")])),
        files={"people.csv": PEOPLE, "notes.txt": b"x", "odd.csv": b"only,names\n"},
    )
    d.script = [final(ANSWER)]
    d.step()
    # The next decision sees the table, its columns and who made it, and never its values.
    d.script = [block(next=dict(step=2, files=["people.csv"]))]
    d.step()
    seen = json.loads(d.sent[-1][0])
    (made,) = seen["files_made"]
    assert (made["path"], made["rows"], made["holds"]) == (
        "people.csv",
        4,
        "One row per participant",
    )
    assert made["made_by"] == "step 1 of this research, “Build the table”"
    assert [c["name"] for c in made["columns"]] == ["arm", "change"] and "1.4142" not in str(made)
    task = look(root)
    assert task["steps"][1]["from"] == [dict(name="people.csv", step=1)]
    turn = Turn.objects.get(pk=task["turn"])
    assert [f["name"] for f in turn.plan["generated"]["files"]] == ["people.csv"]
    d.script = [program()]
    d.step()
    asked = d.sent[-1][0]
    assert (
        "in/people.csv" in asked and "in/trial.csv" not in asked and "Save the table" not in asked
    )
    job = d.run(
        result(
            files=[],
            rows=[dict(file="people.csv", read=4, used=4, excluded=[])],
            groups=[dict(label="arm A", file="people.csv", where=dict(arm="A"), n=2)],
        )
    )
    assert [(f["name"], base64.b64decode(f["data"])) for f in job["files"]] == [
        ("people.csv", PEOPLE)
    ]
    d.script = [final(ANSWER)]
    d.step()
    turn.refresh_from_db()
    assert "**Made by an earlier step** · people.csv: From step 1, “Build the table”" in turn.answer
    assert "start from that table" in turn.answer
    d.decide(next="report")
    d.script = [one_by_one(2), reported()]
    d.step()
    packed = d.client.get(f"/api/code/tasks/{root.pk}/bundle.zip")
    archive = zipfile.ZipFile(io.BytesIO(packed.content))
    readme = archive.read("step-2-main-comparison/README.md").decode()
    assert "From step 1, “Build the table”" in readme
    assert archive.read("step-1-build-the-table/out/people.csv") == PEOPLE
    # A question about that step still finds its table.
    again = d.ask("Does change differ by arm?", files=[], thread=root.thread_id, parent=turn.pk)
    assert again.status_code == 202, again.content
    follow = Turn.objects.get(pk=again.json()["id"]).plan["generated"]["files"]
    assert [f["name"] for f in follow] == ["people.csv"] and follow[0]["made"]["step"] == 1


def test_a_step_gets_only_tables_that_exist(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [linking()]
    d.step()
    build(d, **{"trial.csv": PEOPLE})
    # A name that no file has is refused, and a table named in the question needs no list.
    d.script = [
        block(next=dict(step=2, files=["cohort.csv"])),
        block(next=dict(step=2)),
    ]
    d.step()
    assert (
        "no file named “cohort.csv”. These can be read: people.csv, trial_2.csv, trial.csv"
        in (d.sent[-1][2])
    )
    task = look(root)
    # The researcher's own file stays out, because the question doesn't name it.
    assert task["steps"][1]["files"] == ["people.csv"]
    d.act(root, "stop")
    d.act(root, "continue", text="Compare with the raw file")
    both = "Join people.csv to trial.csv by arm. Does change differ between arm A and arm B?"
    d.decide(next=dict(step=2, question=both, why="Asked to."), reply="I will.")
    task = look(root)
    files = Turn.objects.get(pk=task["turn"]).plan["generated"]["files"]
    # An output with the name of an uploaded file never takes its place.
    assert [f["name"] for f in files] == ["people.csv", "trial.csv"] and "made" not in files[1]


def test_a_table_that_was_never_made_is_not_promised(lead):
    d = lead
    root = Turn.objects.get(pk=d.start(review=True).json()["id"])
    d.script = [
        linking(dict(title="Main comparison", question=READS), dict(title="Again", question=MAIN))
    ]
    d.step()
    # The researcher removes the step that builds the table, so the next one is chosen again.
    kept = [dict(id=s["id"], question=s["question"]) for s in look(root)["steps"][1:]]
    assert d.act(root, "start", steps=kept).status_code == 200
    d.script = [
        block(next=dict(step=1)),
        block(next=dict(step=1, question=MAIN, why="No table was built.")),
    ]
    d.step()
    assert "no finished step made that table" in d.sent[-1][2]
    task = look(root)
    assert task["steps"][0]["question"] == MAIN and "files" not in task["steps"][0]


def test_a_plan_cannot_reuse_the_name_of_a_file(lead):
    d = lead
    d.start()
    taken = linking().replace("people.csv", "trial.csv")
    d.script = [taken, linking()]
    d.step()
    assert "A file is already named trial.csv" in d.sent[-1][2]


def test_the_columns_of_a_made_table_stay_out_of_a_search(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [linking()]
    d.step()
    build(d, b"arm,il6_ratio\nA,1\nB,2\n")
    leak = dict(
        title="Literature", kind="literature", question="What is known about il6_ratio?", why="Ask."
    )
    d.script = [block(next=leak), block(next=dict(step=2))]
    d.step()
    assert "names “il6_ratio” from the files" in d.sent[-1][2]
    assert look(root)["steps"][1]["state"] == "running"


CLEAN = "Save people.csv from trial.csv with one row per participant, arm and change."


def test_a_step_that_builds_a_table_may_name_it_and_come_second(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    first = dict(title="Check the data", question=MAIN)
    d.script = [
        block(
            approach="Check, build, compare.",
            steps=[
                first,
                dict(title="Build the table", question=CLEAN, saves="people.csv"),
                dict(title="Main comparison", question=READS),
            ],
        )
    ]
    d.step()
    d.analysis()
    d.decide(next=dict(step=2))
    payload = json.loads(d.sent[-1][0])
    assert [s.get("saves") for s in payload["planned_steps"]] == ["people.csv", None]
    task = look(root)
    assert [s["state"] for s in task["steps"]] == ["done", "running", "pending"]
    assert Turn.objects.get(pk=task["turn"]).plan["generated"]["saves"] == "people.csv"


def test_a_table_for_later_steps_must_be_readable(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [linking()]
    d.step()
    # Row counts are enough for a step that builds a table, but the table has to be there.
    for table, why in (
        (b"arm,change\n", "can’t be read"),
        (b"2.5,2\n2,3\n", "has no column names"),
    ):
        d.script.append(program())
        d.step()
        d.run(dict(result(files=[]), estimates=[]), files={"people.csv": table})
        d.script = [program()]
        d.step()
        assert why in d.sent[-1][2] and "estimates is empty" not in d.sent[-1][2]
        d.run(dict(result(files=[]), estimates=[]), files={"people.csv": table})
    # The table never got its column names, so the answer is not one that passed.
    d.script = [final("The table has four participants.")] * 2
    d.step()
    step = look(root)["steps"][0]
    plan = Turn.objects.get(pk=step["turn"]).plan["generated"]
    assert plan["label"] == "Generated code · checks failed" == step["outcome"]
    (bad,) = [c for c in plan["checks"] if c["problems"]]
    assert bad["name"] == code_chat.SAVED
    large = SimpleNamespace(size=10_000_001)
    assert "larger than 10 MB" in code_chat.saved_table("a.csv", large)["problems"][0]
    # A table with a column for each week is fine.
    weeks = SimpleNamespace(size=20, content=lambda: b"person,0,12\nP1,2,3\n")
    assert not code_chat.saved_table("a.csv", weeks)["problems"]


def test_a_missing_table_is_reported_to_the_next_decision(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [linking()]
    d.step()
    build(d)
    turn = Turn.objects.get(pk=look(root)["steps"][0]["turn"])
    assert look(root)["steps"][0]["saved"] is True
    assert turn.plan["generated"]["checks"][-2]["name"] == code_chat.SAVED
    assert research_tasks.tables_made(root, {str(turn.pk): turn})[0]["name"] == "people.csv"
    # A step whose table is gone can't be read, and the model is told.
    root.plan["task"]["steps"][0]["saves"] = "other.csv"
    root.plan["task"]["promised"] = ["other.csv"]
    root.save(update_fields=["plan"])
    d.script = [block(next=dict(step=2, question=MAIN, why="No table was saved."))]
    d.step()
    assert json.loads(d.sent[-1][0])["tables_missing"] == ["other.csv"]


def test_a_promised_name_belongs_to_the_step_that_promised_it(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    twice = dict(title="Build it again", question=CLEAN, saves="People.csv")
    steps = [
        dict(title="Check the data", question=MAIN),
        dict(title="Build the table", question=BUILD, saves="people.csv"),
        dict(title="Main comparison", question=READS),
    ]
    d.script = [linking(twice), block(approach="Check, build, compare.", steps=steps)]
    d.step()
    assert "Another step saves People.csv" in d.sent[-1][2]
    # The first step happens to write a file with that name, among many others.
    d.script = [program()]
    d.step()
    many = {f"extra_{n}.csv": b"a,b\n1,2\n" for n in range(15)}
    d.run(result(files=[]), files={"PEOPLE.csv": b"x\n9\n", **many})
    d.script = [final(ANSWER)]
    d.step()
    # It can't be taken for the table that the second step builds.
    d.script = [
        block(next=dict(step=3)),
        block(next=dict(step=2)),
    ]
    d.step()
    assert "no finished step made that table" in d.sent[-1][2]
    # That step also writes another file whose name differs only in case.
    build(d, **{"People.csv": b"x\n1\n"}, **{f"more_{n}.csv": b"a,b\n1,2\n" for n in range(12)})
    made = research_tasks.tables_made(look(root) and root, research_tasks.turns_of(root))
    assert len(made) == 20 and made[0]["name"] == "people.csv" and made[0]["data"] == PEOPLE
    assert "PEOPLE_2.csv" in [f["name"] for f in made]
    d.decide(next=dict(step=3))
    shown = json.loads(d.sent[-1][0])["files_made"]
    # Only the table that was asked for lists its columns.
    assert "columns" in shown[0]
    assert all("columns" not in f and f["number_of_columns"] for f in shown[1:])
    turn = Turn.objects.get(pk=look(root)["turn"])
    assert [f["name"] for f in turn.plan["generated"]["files"]] == ["people.csv"]


def test_a_step_reads_every_file_that_its_question_names(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    both = "Join people.csv to trial.csv by arm. Does change differ between arm A and arm B?"
    d.script = [linking(dict(title="Main comparison", question=both))]
    d.step()
    build(d)
    d.decide(next=dict(step=2, files=["people.csv"]))
    assert look(root)["steps"][1]["files"] == ["people.csv", "trial.csv"]
    # The step is stopped, and then reads only the researcher's file.
    d.act(root, "stop")
    assert look(root)["steps"][1]["from"]
    d.act(root, "continue", text="Leave the new table out")
    d.decide(next=dict(step=2, question=MAIN, why="Asked to."), reply="I will use trial.csv only.")
    step = look(root)["steps"][1]
    assert step["state"] == "running" and not {"files", "from"} & set(step)


def test_a_changed_step_can_save_under_another_name(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [
        block(
            approach="Check, build, compare.",
            steps=[
                dict(title="Check the data", question=MAIN),
                dict(title="Build the table", question=BUILD, saves="people.csv"),
                dict(title="Main comparison", question=READS),
            ],
        )
    ]
    d.step()
    d.analysis()
    change = dict(question=BUILD + " Leave out arm C.", why="Arm C is empty.")
    d.decide(next=dict(step=2, saves="two_arms.csv", **change))
    task = look(root)
    assert task["steps"][1]["saves"] == "two_arms.csv"
    assert task["promised"] == ["people.csv", "two_arms.csv"]
    assert Turn.objects.get(pk=task["turn"]).plan["generated"]["saves"] == "two_arms.csv"


def test_table_names_are_plain_and_questions_follow(lead):
    names = {
        "patients.csv": "patients.csv",
        "patients": "patients.csv",
        "week 12 table.tsv": "week_12_table.csv",
        "out/patients.csv.gz": "patients.csv",
    }
    assert {n: research_tasks.table_name(n) for n in names} == names
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [
        linking(dict(title="Main", question=READS)).replace("people.csv", "all people.tsv"),
    ]
    d.step()
    task = look(root)
    assert task["steps"][0]["saves"] == task["promised"][0] == "all_people.csv"
    assert "In all_people.csv, does change differ" in task["steps"][1]["question"]


def test_a_planned_search_is_checked_against_new_tables(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    search = dict(
        title="Literature", kind="literature", question="What is known about pain_score in trials?"
    )
    d.script = [linking(search)]
    d.step()
    build(d, b"arm,pain_score\nA,1\nB,2\n")
    better = dict(step=2, question="What is known about pain in trials?", why="Plain words.")
    d.script = [block(next=dict(step=2)), block(next=better)]
    d.step()
    assert "names “pain_score” from the files" in d.sent[-1][2]
    # Words that the researcher wrote may go into the search.
    assert look(root)["steps"][1]["question"] == better["question"]


def test_made_tables_are_kept_once_and_come_back(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [linking()]
    d.step()
    build(d)
    d.decide(next=dict(step=2, files=["people.csv"]))
    turn = Turn.objects.get(pk=look(root)["turn"])
    item = turn.plan["generated"]["files"][0]["input"]
    d.act(root, "stop")
    d.act(root, "continue", text="Go on")
    d.decide(next=dict(step=2, files=["people.csv"]), reply="Going on.")
    turn = Turn.objects.get(pk=look(root)["turn"])
    assert turn.plan["generated"]["files"][0]["input"] == item
    assert CodeInput.objects.filter(profile__has_key="made").count() == 1
    d.act(root, "stop")
    # The copies are gone after a day. The step that made the table still has it.
    CodeInput.objects.filter(pk=item).delete()
    again = d.ask("Does change differ?", files=[], thread=root.thread_id, parent=turn.pk)
    assert again.status_code == 202, again.content
    (file,) = Turn.objects.get(pk=again.json()["id"]).plan["generated"]["files"]
    assert file["input"] != item and file["made"]["before"] is True
    assert bytes(CodeInput.objects.get(pk=file["input"]).data) == PEOPLE


def test_copies_of_made_tables_have_their_own_room(lead, monkeypatch):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    thread = root.thread
    monkeypatch.setattr(code_chat, "MAX_KEPT", 100)
    about = dict(rows=1, columns=[], made=dict(step=1))
    kept = [
        code_chat.keep_table(thread.owner, thread.lab, f"t{n}.csv", bytes([65 + n]) * 40, about)
        for n in range(3)
    ]
    left = CodeInput.objects.filter(profile__has_key="made").values_list("name", flat=True)
    assert set(left) == {"t1.csv", "t2.csv"} and kept[2].name == "t2.csv"
    # The upload of the running task is no copy and stays.
    assert CodeInput.objects.count() == 3


def test_a_task_can_start_from_a_table_of_an_earlier_task(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [linking()]
    d.step()
    build(d)
    d.decide(next=dict(step=2, files=["people.csv"]))
    used = dict(
        rows=[dict(file="people.csv", read=4, used=4, excluded=[])],
        groups=[dict(label="arm A", file="people.csv", where=dict(arm="A"), n=2)],
    )
    d.analysis(**used)
    source = look(root)["steps"][1]["turn"]
    d.decide(next="report")
    d.script = [reported(findings=[dict(text="B exceeded A by 3.0.", steps=[2])])]
    d.step()
    body = dict(files=[], thread=str(root.thread_id), parent=str(source))
    after = d.start(**body)
    assert after.status_code == 202, after.content
    second = Turn.objects.get(pk=after.json()["id"])
    d.script = [
        block(approach="Compare.", steps=[dict(title="Main comparison", question=READS)] * 2)
    ]
    d.step()
    asked = json.loads(d.sent[-1][0])["files"][0]
    assert asked["made_by"].startswith("step 1 of an earlier task in this chat")
    assert "from" not in look(second)["steps"][0]
    d.analysis(**used)
    answer = Turn.objects.get(pk=look(second)["steps"][0]["turn"]).answer
    assert "From step 1 of an earlier task, “Build the table”" in answer


def test_a_task_gets_back_a_table_of_an_earlier_task(lead, monkeypatch):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [linking()]
    d.step()
    build(d)
    d.decide(next=dict(step=2, files=["people.csv"]))
    source = look(root)["turn"]
    d.act(root, "stop")
    after = d.start(files=[], thread=str(root.thread_id), parent=source)
    second = Turn.objects.get(pk=after.json()["id"])
    d.script = [block(approach="Compare.", steps=[dict(title="Compare", question=READS)] * 2)]
    d.step()
    d.act(second, "stop")
    # The copy is gone while the task waits, but the step that made the table still has it.
    CodeInput.objects.filter(profile__has_key="made").delete()
    d.act(second, "continue")
    task = look(second)
    assert task["state"] == "running" and "notice" not in task
    kept = second.plan["generated"]["files"][0]["input"]
    assert CodeInput.objects.filter(pk=kept).exists()


def test_a_name_for_a_table_is_refused_only_with_a_way_out(lead):
    files = [dict(name="trial.tsv", columns=[])]
    task = dict(literature=False, methods=[])

    def save(name, **extra):
        step = research_tasks.Step(title="Build", question=BUILD, saves=name, **extra)
        return research_tasks.check_step(step, task, files).saves

    # The researcher's own file, even if the name would become another one.
    with pytest.raises(code_chat.BadReply, match="already named trial.tsv"):
        save("trial.tsv")
    with pytest.raises(code_chat.BadReply, match="plain letters and digits"):
        save("患者.csv")
    assert save("trial.csv") == "trial.csv"
    # Some models fill in every key.
    assert save(None, method=None, why=None) == ""
    assert research_tasks.Next.model_validate(dict(step=2, files=None, saves=None)).files == []


def test_a_new_name_for_a_table_reaches_its_question(lead):
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    steps = [
        dict(title="Check the data", question=MAIN),
        dict(title="Build the table", question=CLEAN, saves="people.csv"),
        dict(title="Main comparison", question=READS),
    ]
    d.script = [block(approach="Check, build, compare.", steps=steps)]
    d.step()
    d.analysis()
    # Another case is the same name.
    d.decide(next=dict(step=2, saves="People.csv"))
    task = look(root)
    assert task["steps"][1]["saves"] == "people.csv" and task["promised"] == ["people.csv"]
    d.act(root, "stop")
    d.act(root, "continue", text="Call it cohort")
    d.decide(next=dict(step=2, saves="cohort.csv"), reply="It is called cohort.csv now.")
    step = look(root)["steps"][1]
    assert step["state"] == "running" and step["saves"] == "cohort.csv"
    assert step["question"].startswith("Save cohort.csv from trial.csv")


def test_a_file_that_does_not_fit_is_not_dropped_in_silence(lead):
    files = [dict(name="trial.csv", size=45_000_000)]
    made = [dict(name="people.csv", size=8_000_000)]
    step = research_tasks.Next(step=2, files=["people.csv"])
    both = "Join people.csv to trial.csv by participant."
    with pytest.raises(code_chat.BadReply, match="also names trial.csv"):
        research_tasks.reads(step, both, files, made, [])
    assert research_tasks.reads(step, both, files, made, [], last=True) == ["people.csv"]
    assert research_tasks.reads(step, READS, files, made, []) == ["people.csv"]


def test_a_rewritten_step_no_longer_owes_a_table(lead):
    d = lead
    root = Turn.objects.get(pk=d.start(review=True).json()["id"])
    d.script = [linking()]
    d.step()
    first, second = look(root)["steps"]
    kept = [dict(id=first["id"], question=ROBUST), dict(id=second["id"], question=MAIN)]
    assert d.act(root, "start", steps=kept).status_code == 200
    step = look(root)["steps"][0]
    assert "saves" not in step
    assert "saves" not in Turn.objects.get(pk=step["turn"]).plan["generated"]
    # It still does if a later step reads the table.
    plan = dict(steps=[first, second], made=2)
    kept = [
        research_tasks.EditedStep(id=first["id"], question=BUILD + " Skip arm C."),
        research_tasks.EditedStep(id=second["id"], question=READS),
    ]
    assert research_tasks.edited(plan, kept)[0]["saves"] == "people.csv"


@pytest.mark.parametrize(
    ("text", "bad"),
    [
        ("P1,A,1.4\nP2,B,2.5\nP3,A,3.5\n", True),
        ("1.5,NA,3\n2,4,1\n", True),
        ("1.5,2,0.5\n2,4,1\n", True),
        ("1,A\n2,A\n3,B\n", True),
        ("person,arm\nP1,A\nP2,B\n", False),
        ("2019,2020,2021\n4,5,6\n", False),
        (",0,12\nP1,4,5\n", False),
        ("E1,E2\n4,5\n", False),
        ("gene1,gene2\n4,5\n", False),
        ("arm\nA\nB\n", False),
    ],
)
def test_a_table_without_column_names_is_found(text, bad):
    assert code_contract.headerless("t.csv", text.encode()) is bad


BOTH = b"id,arm,change\np1,A,1.4142\np2,A,2.5\np3,B,4.0\np4,B,6.0\n"
AGAIN = b"change,arm,id\n6,B,p4\n4,B,p3\n2.5,A,p2\n1.4142,A,p1\n"


def checking_a_table(d, table=BOTH, **changes):
    """A step that builds a table, answered, with its two checks queued."""
    root = Turn.objects.get(pk=d.start(check=True).json()["id"])
    d.script = [linking(), program()]
    d.step()
    d.step()
    kept = result(
        files=[dict(path="people.csv", caption="One row per participant. It keeps 4 of them.")],
        **changes,
    )
    d.run(kept, files={"people.csv": table})
    d.script = [final("The table has four participants."), program("print('second')")]
    d.step()
    return root, Turn.objects.get(pk=look(root)["steps"][0]["turn"]), kept


def table_check(turn):
    turn.refresh_from_db()
    (found,) = [c for c in turn.plan["generated"]["checks"] if c["name"] == code_tables.MATCHES]
    return turn.plan["generated"], found


@pytest.mark.parametrize("numbers", [{}, dict(estimates=[])])
def test_a_table_is_compared_with_one_that_a_second_program_made(lead, numbers):
    d = lead
    _, turn, kept = checking_a_table(d, **numbers)
    # The second program is told the columns and what a row is, and never an entry or a count.
    asked = d.sent[-1][0]
    assert "out/people.csv, a CSV with one header row and exactly these columns" in " ".join(
        asked.split()
    )
    assert '["id", "arm", "change"]. About its rows: One row per participant.' in asked
    assert "1.4142" not in asked and "It keeps" not in asked and "print('hello')" not in asked
    d.run()
    d.run(kept, files={"people.csv": AGAIN})
    d.step()
    plan, found = table_check(turn)
    assert not found["problems"] and not found.get("skipped")
    assert found["note"] == "4 rows and 3 columns compared, matched by id."
    # The first run of these checks gave no report, so only a table without numbers is checked.
    label = "partly checked" if not numbers else "checks passed"
    assert plan["label"] == "Generated code · " + label


def test_a_wrong_join_fails_the_step_and_the_next_decision_sees_why(lead):
    d = lead
    root, turn, kept = checking_a_table(d, BOTH.replace(b"2.5", b"4.1").replace(b"4.0", b"2.5"))
    d.run()
    d.run(kept, files={"people.csv": AGAIN})
    d.step()
    plan, found = table_check(turn)
    said = "change differs in 2 of 4 rows. For id p2 it is 4.1 here and 2.5 in the second table."
    assert found["problems"] == [said] and plan["passed"] is False
    # The numbers agree, which is why counts alone would have passed.
    (numbers,) = [c for c in plan["checks"] if c["name"] == code_checks.SECOND]
    assert not numbers["problems"] and not numbers.get("skipped")
    assert said in turn.answer and plan["label"] == "Generated code · checks failed"
    d.script = [block(next=dict(step=2, files=["people.csv"]))]
    d.step()
    seen = json.loads(d.sent[-1][0])
    assert seen["files_made"][0]["checks_of_that_step"] == "checks failed"
    assert said in json.dumps(seen["finished_steps"], ensure_ascii=False)


def test_a_missing_second_table_is_asked_for(lead):
    d = lead
    _, turn, kept = checking_a_table(d)
    d.run()
    d.run(dict(kept, files=[]))
    d.script = [program("print('with a table')")]
    d.step()
    assert "out/people.csv was not written" in d.sent[-1][2]
    # Its corrections fail. The numbers of the sound run still count.
    d.run(reason="error", stderr="KeyError: 'id'")
    d.script = [program("print('once more')")]
    d.step()
    assert "KeyError" in d.sent[-1][2]
    d.run(reason="error", stderr="KeyError: 'id'")
    d.step()
    plan, found = table_check(turn)
    assert turn.status == "complete" and plan["passed"] and not d.script
    assert found["skipped"] and found["note"] == "The second program didn’t save its table."
    assert plan["second"]["rows"][0]["second"] and plan["label"].endswith("partly checked")


@pytest.mark.parametrize(
    "reply", [ProviderError("Overloaded."), final("Done."), block(cannot_answer="No such column.")]
)
def test_a_second_program_that_cannot_add_the_table_keeps_its_numbers(lead, reply):
    d = lead
    _, turn, kept = checking_a_table(d)
    d.run()
    d.run(kept, files={"people.csv": b"id,arm\np1,A\n"})
    d.script = [reply]
    d.step()
    plan, found = table_check(turn)
    assert "has no column named change" in d.sent[-1][2]
    # Its first table is compared as far as it goes.
    assert "people.csv has 4 rows here and 1" in found["problems"][0]
    assert plan["second"]["rows"] and "No such column" not in turn.answer


def test_a_second_program_without_a_result_leaves_the_table_untested(lead):
    d = lead
    _, turn, _ = checking_a_table(d)
    d.run()
    d.script = [program("print(2)"), program("print(3)")]
    for _ in range(3):
        d.run(reason="error", stderr="KeyError: 'id'")
        d.step()
    plan, found = table_check(turn)
    assert found["skipped"] and found["note"] == "It had no sound result after 3 runs."
    assert plan["passed"]
