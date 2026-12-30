"""What a project remembers across chats: earlier answers, repeated questions and every test."""

import json
from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from solvio import research_tasks, studies
from solvio.models import Conversation, Project, StudyRecord, Turn
from solvio.providers import ProviderError
from tests import test_research_tasks
from tests.test_code_chat import desk, final, native_pool, program, result, shared  # noqa: F401
from tests.test_lab_methods import bench  # noqa: F401
from tests.test_research_tasks import MAIN, block, lead  # noqa: F401

pytestmark = pytest.mark.django_db
NOW = timezone.now()
SEX = "Does change differ between women and men?"


def reported(**changes):
    found = [dict(text="B exceeded A by 3.0 (0.4 to 5.6).", steps=[1])]
    return test_research_tasks.reported(**{"findings": found, **changes})


def entry(name, *questions, at=0, seen=None, file="trial.csv", same=None, **extra):
    """An answer given `at` minutes from the start. Each question is (text, p) or (text, p, main)."""
    rows = [
        dict(key=f"{name}:{i}", asks=q[0], p=q[1], main=q[2] if len(q) > 2 else True)
        for i, q in enumerate(questions)
    ]
    return dict(
        id=name,
        thread="t-" + name,
        asked=questions[0][0] if questions else name,
        started=NOW + timedelta(minutes=at),
        seen=NOW + timedelta(minutes=at + 5 if seen is None else seen),
        files=[dict(name=file, sha256=file * 2)],
        steps=["s-" + name],
        questions=rows,
        left=0,
        same=same or {},
        next=[],
        answer="Yes.",
        **extra,
    )


def verdicts(rows):
    return {r["asks"]: (r["main"], r["result"], r["shown"][1]) for r in rows}


# Counting


def test_a_later_chat_is_corrected_for_the_tests_of_earlier_ones():
    a = entry("a", ("Does it work?", 0.03), ("By sex?", 0.04, False))
    b = entry("b", ("By age?", 0.02), at=60)
    [alone] = studies.ledger([a])
    # The first question was asked before any result. One further question has nothing beside it.
    assert verdicts(alone["rows"]) == {
        "Does it work?": (True, "holds", "0.03"),
        "By sex?": (False, "holds", "0.04"),
    }
    [both] = studies.ledger([a, b])
    # The main question of the second chat came after a result, so it is a further one.
    assert verdicts(both["rows"]) == {
        "Does it work?": (True, "holds", "0.03"),
        "By sex?": (False, "holds", "0.04"),
        "By age?": (False, "holds", "0.04"),
    }
    c = entry("c", ("By site?", 0.045), at=90)
    [three] = studies.ledger([a, b, c])
    assert [r["result"] for r in three["rows"]] == ["holds", "lost", "lost", "lost"]
    assert "4 questions have been tested on trial.csv." in three["summary"]
    assert "stands on its own" in three["summary"]
    assert "these results don’t hold up" in three["summary"]


def test_two_chats_started_before_any_result_both_keep_their_main_question():
    a = entry("a", ("Does it lower pain?", 0.03), at=0, seen=10)
    b = entry("b", ("Does it lower fever?", 0.2), at=5, seen=15)
    [group] = studies.ledger([a, b])
    assert [r["main"] for r in group["rows"]] == [True, True]
    assert [r["shown"][1] for r in group["rows"]] == ["0.06", "0.20"]
    assert "2 main questions were asked before any result" in group["summary"]


def test_a_question_asked_twice_counts_once_and_a_different_answer_shows():
    a = entry("a", ("Does pain differ by arm?", 0.01))
    b = entry("b", ("Is pain lower with the drug?", 0.4), at=60, same={"b:0": "a:0"})
    [group] = studies.ledger([a, b])
    [row] = group["rows"]
    # The first p-value stays, whatever the second one is.
    assert (row["entry"], row["again"], row["p"], row["other"]) == ("a", ["b"], 0.01, 0.4)
    assert row["result"] == "split"
    # Word for word needs no model.
    c = entry("c", ("does pain differ by arm", 0.012), at=90)
    [row] = studies.ledger([a, c])[0]["rows"]
    assert row["again"] == ["c"] and row["result"] == "holds" and "other" not in row


def test_a_smaller_p_value_from_a_repeat_never_replaces_the_first():
    a = entry("a", ("Does pain differ by arm?", 0.3))
    b = entry("b", ("Does pain differ by arm?", 0.001), at=60)
    [row] = studies.ledger([a, b])[0]["rows"]
    assert (row["p"], row["other"], row["result"]) == (0.3, 0.001, "none")


def test_a_chain_or_a_circle_of_repeats_ends():
    same = {"c:0": "b:0", "b:0": "a:0"}
    assert studies.lead_of("c:0", same) == "a:0"
    assert studies.lead_of("x", {"x": "y", "y": "x"}) in ("x", "y")
    a = entry("a", ("One?", 0.01))
    b = entry("b", ("Two?", 0.02), at=20)
    c = entry("c", ("Three?", 0.03), at=40, same=same)
    assert [r["again"] for r in studies.ledger([a, b, c])[0]["rows"]] == [["b", "c"]]


def test_other_data_are_counted_apart_until_a_table_joins_them():
    a = entry("a", ("One?", 0.03))
    b = entry("b", ("Two?", 0.03), at=60, file="cohort.csv")
    groups = studies.ledger([a, b])
    assert [g["files"] for g in groups] == [["cohort.csv"], ["trial.csv"]]
    assert all(r["result"] == "holds" and r["main"] for g in groups for r in g["rows"])
    # A table that a step of the first chat made holds the same people.
    b["files"][0]["made"] = "s-a"
    [group] = studies.ledger([a, b])
    assert [r["main"] for r in group["rows"]] == [True, False]
    # An edited copy under the same name is the same data.
    c = entry("c", ("Three?", 0.03), at=60)
    c["files"][0]["sha256"] = "other"
    assert len(studies.ledger([a, c])) == 1


def test_a_repeat_on_other_data_is_a_test_of_its_own():
    a = entry("a", ("Does pain differ by arm?", 0.01))
    b = entry("b", ("Does pain differ?", 0.02), at=60, file="new.csv", same={"b:0": "a:0"})
    groups = studies.ledger([a, b])
    assert [(r["asks"], r["result"]) for g in groups for r in g["rows"]] == [
        ("Does pain differ?", "holds"),
        ("Does pain differ by arm?", "holds"),
    ]


def test_repeats_of_a_question_on_new_data_count_once_there_too():
    a = entry("a", ("Does pain differ by arm?", 0.01))
    b = entry("b", ("Does pain differ?", 0.02), at=60, file="new.csv", same={"b:0": "a:0"})
    c = entry("c", ("Is pain lower?", 0.03), at=90, file="new.csv", same={"c:0": "a:0"})
    new, old = studies.ledger([a, b, c])
    assert [(r["asks"], r["again"]) for r in new["rows"]] == [("Does pain differ?", ["c"])]
    assert [r["again"] for r in old["rows"]] == [[]]


def test_tests_that_nothing_sorted_are_mentioned_and_not_guessed_at():
    results = {n: dict(estimates=[dict(name="d", value=1, p=p)]) for n, p in ((1, 0.6), (2, 0.01))}
    assert studies.questions_of("k", "Q?", None, results, "task") == ([], 2)
    [row], left = studies.questions_of("k", "Q?", None, results, "analysis")
    assert (row["p"], left) == (0.6, 1)


def test_the_effect_of_a_new_report_names_what_no_longer_holds():
    a = entry("a", ("Main?", 0.001), ("By sex?", 0.03, False))
    now = entry("b", ("By age?", 0.04), at=60)
    now["questions"][0]["result"] = "holds"
    found = studies.effect(now, [a], {})
    assert found["questions"] == 3 and found["earlier"] == 2
    assert found["lost"] == ["By age?"] and found["lost_main"]
    assert found["earlier_lost"] == ["By sex?"]
    text = studies.effect_text(found)
    assert "has now tested 3 questions on trial.csv, counting earlier chats." in text
    assert "this result doesn’t hold up: “By age?”." in text
    assert "an earlier result doesn’t hold up any longer: “By sex?”." in text
    # The first chat on some data, or one on other data, changes nothing.
    assert studies.effect(now, [], {}) == {}
    assert studies.effect(entry("c", ("X?", 0.01), file="x.csv"), [a], {}) == {}


def test_a_pair_must_name_real_questions_and_uses_each_once():
    fresh = {"b:0": {}, "b:1": {}}
    earlier = {"a:0": {}, "a:1": {}}
    said = [("n1", "e2"), ("n2", "e2"), ("n9", "e1"), ("n1", "e1"), ("n2", "e7")]
    found = studies.Matches(same=[dict(new=n, earlier=e) for n, e in said])
    assert studies.matched(found, fresh, earlier) == {"b:0": "a:1"}


# Tasks in a project


@pytest.fixture
def project(lead):  # noqa: F811
    d = lead
    owner = User.objects.get(pk=d.client.session["_auth_user_id"])
    d.project = Project.objects.create(owner=owner, title="Pain trial")

    def finish(goal, question=MAIN, *, replies=None, report=None, **options):
        """A task of one step in a chat of its own, up to its report."""
        root = d.begin(
            ("Main comparison", question), question=goal, project=str(d.project.pk), **options
        )
        planned = d.sent[-1][0]
        d.analysis(
            "B exceeded A by 3.0 (95% interval 0.4 to 5.6).",
            estimates=[dict(name="Difference", value=3.0, low=0.4, high=5.6, p=0.03, null=0)],
        )
        d.decide(next="report")
        d.script = [
            *(replies or []),
            report or reported(answer="Change was higher in arm B by 3.0 on average."),
        ]
        d.step()
        root.refresh_from_db()
        turn = Turn.objects.get(pk=root.plan["task"]["report"])
        return root, turn, json.loads(planned)

    d.finish = finish
    d.study = lambda **data: (
        d.client.post(f"/api/projects/{d.project.pk}/study", data, "application/json")
        if data
        else d.client.get(f"/api/projects/{d.project.pk}/study")
    )
    return d


def test_a_new_task_reads_earlier_answers_and_the_report_compares(project):
    d = project
    d.project.instructions = "Leave out participant 7."
    d.project.save()
    first, report, planned = d.finish("Did the treatment work?")
    assert "earlier_in_this_project" not in planned
    assert planned["project_instructions"] == "Leave out participant 7."
    assert "earlier" in report.plan["generated"]["report"]
    assert "study" not in report.plan["generated"]["report"]

    fits = [dict(entry=1, fit="Agrees", text="Both favour arm B in the same files.")]
    root, report, planned = d.finish(
        SEX,
        "In trial.csv, does change differ by sex? Use a Welch t-test.",
        replies=[block(same=[])],
        report=reported(answer="Change was higher in women by 3.0 on average.", earlier=fits),
    )
    [before] = planned["earlier_in_this_project"]
    assert before["question"] == "Did the treatment work?"
    assert before["answer"].startswith("Change was higher in arm B by 3.0")
    assert before["same_files_as_now"] is True and before["files"] == ["trial.csv"]
    assert research_tasks.PLAN in d.systems and studies.MATCH in d.systems
    # The model that compares questions sees no result.
    compared = json.loads(d.sent[-2][0])
    assert compared["new"] == [dict(id="n1", question=SEX, goal=SEX)]
    assert "0.03" not in d.sent[-2][0]
    writer = json.loads(d.sent[-1][0])
    assert writer["earlier_in_this_project"][0]["entry"] == 1
    assert writer["earlier_in_this_project"][0]["same_files"] is True
    assert "2 questions on trial.csv" in writer["across_the_project"]
    made = report.plan["generated"]["report"]
    assert made["earlier"][0]["fit"] == "agrees"
    assert made["earlier"][0]["thread"] == str(first.thread_id)
    assert made["study"]["effect"]["questions"] == 2
    assert "**Compared with earlier answers**" in report.answer
    assert "**Across this project**" in report.answer
    assert root.plan["task"]["study"]["read"][0]["asked"] == "Did the treatment work?"
    # The rules of the project reach the writer and the program too.
    assert writer["project_instructions"] == "Leave out participant 7."
    step = Turn.objects.get(pk=root.plan["task"]["steps"][0]["turn"])
    background = step.plan["generated"]["background"]
    assert background["rules_of_the_researcher_for_this_project"] == "Leave out participant 7."


def test_a_repeated_question_is_found_and_counted_once(project):
    d = project
    d.finish("Did the treatment work?")
    _, report, _ = d.finish(
        "Is the change larger with treatment?", replies=[block(same=[dict(new="n1", earlier="e1")])]
    )
    assert len(report.plan["generated"]["report"]["study"]["same"]) == 1
    [tests] = d.study().json()["tests"]
    [row] = tests["rows"]
    assert row["asks"] == "Did the treatment work?" and row["again"] == [str(report.pk)]


def test_word_for_word_repeats_need_no_model(project):
    d = project
    d.finish("Did the treatment work?")
    d.systems.clear()
    d.finish("did the treatment work")
    assert studies.MATCH not in d.systems


def test_a_report_is_written_if_the_comparison_fails(project):
    d = project
    d.finish("Did the treatment work?")
    _, report, _ = d.finish(SEX, replies=[ProviderError("Busy.")])
    made = report.plan["generated"]["report"]
    # The question then counts as a new one.
    assert made["study"]["same"] == {} and made["study"]["effect"]["questions"] == 2


def test_the_comparison_with_earlier_answers_has_no_numbers(project):
    d = project
    d.finish("Did the treatment work?")
    wrong = [dict(entry=1, fit="agrees", text="Both are near 3.0.")]
    missing = [dict(entry=4, fit="agrees", text="Both favour arm B.")]
    report = [reported(answer="Change was higher by 3.0.", earlier=e) for e in (wrong, missing)]
    _, turn, _ = d.finish(SEX, replies=[block(same=[]), *report], report=report[1])
    assert "Leave numbers out" in d.sent[-1][2]
    assert turn.plan["generated"]["report"]["earlier"] == []


def test_a_task_can_start_without_the_record_but_is_still_counted(project):
    d = project
    d.project.instructions = "Leave out participant 7."
    d.project.save()
    d.finish("Did the treatment work?")
    root, report, planned = d.finish(SEX, replies=[block(same=[])], remember=False)
    assert "earlier_in_this_project" not in planned and "project_instructions" not in planned
    assert "study" not in root.plan["task"]
    assert "earlier_in_this_project" not in json.loads(d.sent[-1][0])
    assert report.plan["generated"]["report"]["study"]["effect"]["questions"] == 2


def test_a_chat_outside_a_project_keeps_no_record(project):
    d = project
    root = d.begin(("Main comparison", MAIN))
    assert "study" not in root.plan["task"]
    assert "earlier_in_this_project" not in d.sent[0][0]


def test_names_from_earlier_files_stay_out_of_public_searches(project):
    d = project
    d.finish(
        "Did the treatment work?", report=reported(answer="Change was higher by 3.0 with ZX_4471x.")
    )
    root = Turn.objects.get(plan__generated__kind="task")
    step = Turn.objects.get(pk=root.plan["task"]["steps"][0]["turn"])
    step.plan["generated"]["result"]["groups"][0]["where"] = dict(arm="ZX_4471x")
    step.save(update_fields=["plan"])
    made = Turn.objects.get(plan__generated__kind="report")
    made.plan["generated"]["report"]["answer"] = "Change was higher with ZX_4471x."
    made.save(update_fields=["plan"])
    started = d.start(question=SEX, project=str(d.project.pk), literature=True)
    asked = block(
        approach="Search, then test.",
        steps=[
            dict(title="Sex", question="In trial.csv, does change differ by sex?", kind="analysis"),
            dict(
                title="Known",
                question="What is known about ZX_4471x and change?",
                kind="literature",
            ),
        ],
    )
    d.script = [asked] * 3
    d.step()
    turn = Turn.objects.get(pk=started.json()["id"])
    assert "names “ZX_4471x” from the files" in d.sent[-1][-1]
    assert turn.status == "failed"


# The record of a project


def test_the_record_lists_answers_tests_and_open_questions(project):
    d = project
    root, report, _ = d.finish("Did the treatment work?")
    record = d.study().json()
    [item] = record["entries"]
    assert item["id"] == str(report.pk) and item["thread"] == str(root.thread_id)
    assert item["asked"] == "Did the treatment work?" and item["kind"] == "task"
    assert record["tests"][0]["summary"].startswith("One question has been tested on trial.csv")
    [suggested] = record["open"]
    assert suggested["text"] == "In trial.csv, does change differ by sex?" and not suggested["own"]
    assert suggested["files"][0]["name"] == "trial.csv"
    # A question of one's own comes first. A dismissed one stays away.
    record = d.study(action="add", text="Does age matter?").json()
    assert [q["text"] for q in record["open"]] == ["Does age matter?", suggested["text"]]
    assert "entry" not in record["open"][0]
    record = d.study(action="dismiss", text=suggested["text"]).json()
    assert [q["text"] for q in record["open"]] == ["Does age matter?"]
    record = d.study(action="dismiss", text="Does age matter?").json()
    assert record["open"] == []
    assert d.study(action="add", text="   ").status_code == 400
    assert d.study(action="jump").status_code == 400


def test_only_the_last_report_on_each_dataset_suggests_questions():
    a = entry("a", ("One?", 0.03)) | dict(next=["Old?"], moved=False)
    b = entry("b", ("Two?", 0.03), at=60) | dict(next=["New?", "Mine?"], moved=False)
    c = entry("c", ("Three?", 0.03), at=30, file="new.csv") | dict(next=["Other?"], moved=False)
    record = StudyRecord(added=[dict(text="mine?")])
    assert [q["text"] for q in studies.open_questions([a, c, b], record)] == [
        "mine?",
        "New?",
        "Other?",
    ]
    # An answer that was set aside suggests nothing, so the one before it does.
    record.aside = {"b": ""}
    assert [q["text"] for q in studies.open_questions([a, c, b], record)] == [
        "mine?",
        "Other?",
        "Old?",
    ]


def test_an_asked_question_is_no_longer_open(project):
    d = project
    d.finish("Did the treatment work?")
    d.study(action="add", text=SEX)
    d.finish(
        SEX, replies=[block(same=[])], report=reported(answer="Change was higher by 3.0.", next=[])
    )
    assert SEX not in [q["text"] for q in d.study().json()["open"]]


def test_an_answer_set_aside_is_not_read_again_but_its_tests_count(project):
    d = project
    _, report, _ = d.finish("Did the treatment work?")
    record = d.study(action="aside", entry=str(report.pk), text="Wrong outcome").json()
    assert record["entries"][0]["aside"] == "Wrong outcome" and record["open"] == []
    _, later, planned = d.finish(SEX, replies=[block(same=[])])
    assert "earlier_in_this_project" not in planned
    assert later.plan["generated"]["report"]["study"]["effect"]["questions"] == 2
    record = d.study(action="include", entry=str(report.pk)).json()
    assert all("aside" not in e for e in record["entries"])
    assert d.study(action="aside", entry="nothing").status_code == 404


def test_single_analyses_belong_to_the_record(project):
    d = project
    made = d.ask("Does change differ by arm?", project=str(d.project.pk))
    assert made.status_code == 202, made.content
    d.script = [program()]
    d.step()
    d.run(result(files=[]))
    d.script = [final("B exceeded A by 3.0 (95% interval −1.2 to 7.2).")]
    d.step()
    [item] = d.study().json()["entries"]
    assert item["kind"] == "analysis" and item["answer"].startswith("B exceeded A")
    assert d.study().json()["tests"][0]["rows"][0]["shown"][0] == "0.087"
    # The steps of a task are part of its report and not entries of their own.
    d.finish(SEX, replies=[block(same=[])])
    assert [e["kind"] for e in d.study().json()["entries"]] == ["task", "analysis"]


def test_a_deleted_or_moved_chat_takes_its_findings_along(project):
    d = project
    first, _, _ = d.finish("Did the treatment work?")
    second, _, _ = d.finish(SEX, replies=[block(same=[])])
    Conversation.objects.filter(pk=first.thread_id).update(project=None)
    assert [e["asked"] for e in d.study().json()["entries"]] == [SEX]
    second.thread.delete()
    assert d.study().json()["entries"] == [] and d.study().json()["tests"] == []
    d.project.delete()
    assert not StudyRecord.objects.exists()


def test_the_record_is_private_in_a_shared_lab_project(project, client):
    d = project
    lab = d.lab
    shared_project = Project.objects.create(owner=lab.owner, lab=lab, title="Shared")
    d.finish("Did the treatment work?")
    Conversation.objects.update(project=shared_project, lab=lab, owner=d.user)
    here = dict(HTTP_X_SOLVIO_LAB=str(lab.pk))
    path = f"/api/projects/{shared_project.pk}/study"
    client.force_login(d.user)
    assert len(client.get(path, **here).json()["entries"]) == 1
    client.force_login(lab.owner)
    assert client.get(path, **here).json()["entries"] == []
    stranger = User.objects.create_user("stranger", password="x")
    client.force_login(stranger)
    assert client.get(f"/api/projects/{d.project.pk}/study").status_code == 404
    client.logout()
    assert client.get(f"/api/projects/{d.project.pk}/study").status_code in (401, 404)


def test_a_single_analysis_follows_the_instructions_unless_switched_off(project):
    d = project
    d.project.instructions = "Leave out participant 7."
    d.project.save()
    for remember in (True, False):
        made = d.ask("Does change differ by arm?", project=str(d.project.pk), remember=remember)
        assert made.status_code == 202, made.content
        d.script = [program()]
        d.step()
        assert ("Leave out participant 7." in d.sent[-1][0]) is remember
        d.run(result(files=[]))
        d.script = [final("B exceeded A by 3.0 (95% interval −1.2 to 7.2).")]
        d.step()


def test_a_chat_moved_from_elsewhere_offers_its_question_without_its_files(project):
    d = project
    root, _, _ = d.finish("Did the treatment work?")
    Turn.objects.filter(thread=root.thread_id).update(project_origin=None)
    [suggested] = d.study().json()["open"]
    assert "entry" not in suggested and "files" not in suggested
