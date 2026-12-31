"""Files that the planner of a research task asks for, and what the researcher approves."""

import json

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from solvio import research_tasks, suggested_files
from solvio.models import (
    CodeInput,
    LabEvent,
    LibraryFile,
    LibraryVersion,
    Project,
    ProjectRestriction,
    Turn,
)
from tests.test_code_chat import TABLE, desk, native_pool, shared  # noqa: F401
from tests.test_file_spaces import store  # noqa: F401
from tests.test_research_tasks import block, lead, look, planned  # noqa: F401

pytestmark = pytest.mark.django_db
AGES = b"participant,age\n1,40\n2,51\n"
WHY = "It holds the age of each participant."


@pytest.fixture
def shelf(lead, store):  # noqa: F811
    d = lead

    def keep(name, data=AGES, headers=None, **form):
        about = form.pop("description", "")
        made = d.client.post(
            "/api/files", {"file": SimpleUploadedFile(name, data), **form}, **(headers or {})
        )
        assert made.status_code == 200, made.content
        version = LibraryVersion.objects.select_related("file").order_by("-created").first()
        LibraryFile.objects.filter(pk=version.file_id).update(description=about)
        return version

    def attach(version, headers=None):
        made = d.client.post(
            "/api/code/inputs",
            {"version": str(version.pk)},
            content_type="application/json",
            **(headers or {}),
        )
        assert made.status_code == 200, made.content
        return made.json()["id"]

    def propose(*files, headers=None, **extra):
        """Start a task and let the model ask for files."""
        root = Turn.objects.get(pk=d.start(headers, suggest=True, **extra).json()["id"])
        d.script = [block(suggest=[dict(file=f, why=WHY) for f in files])]
        d.step()
        root.refresh_from_db()
        return root

    d.keep, d.attach, d.propose = keep, attach, propose
    d.seen = lambda n=-1: json.loads(d.sent[n][0])
    return d


def names(turn):
    turn.refresh_from_db()
    return [f["name"] for f in turn.plan["generated"]["files"]]


def test_a_suggested_file_is_used_only_after_approval(shelf):
    d = shelf
    ages = d.keep("ages.csv", folder="Baseline", description="Ages at the first visit")
    d.keep("notes.txt", b"plain text")
    root = d.propose("@me/Baseline/ages.csv")
    seen = d.seen()
    assert seen["other_files"] == [
        dict(
            file="@me/Baseline/ages.csv",
            description="Ages at the first visit",
            columns=["participant", "age"],
        )
    ]
    assert seen["rules_for_other_files"] == suggested_files.RULES
    # Names and columns, and nothing from inside the file.
    assert "51" not in json.dumps(seen["other_files"])
    task = look(root)
    assert task["state"] == "paused" and root.status == "complete" and root.unread_since
    (pick,) = task["suggested"]
    assert (pick["version"], pick["name"], pick["why"]) == (str(ages.pk), "ages.csv", WHY)
    assert (pick["size"], pick["columns"]) == (len(AGES), 2)
    assert pick["place"] == "My files / Baseline"
    assert "@me/Baseline/ages.csv: " + WHY in root.answer
    # The file has not been opened, and the task waits.
    assert not CodeInput.objects.filter(version=ages.pk).exists() and d.step() is None
    assert d.act(root, "continue").status_code == 400
    assert d.act(root, "continue", text="Use it").status_code == 400
    assert names(root) == ["trial.csv"]
    added = d.act(root, "continue", files=[d.attach(ages)])
    assert added.status_code == 200 and added.json()["state"] == "planning", added.content
    assert names(root) == ["trial.csv", "ages.csv"]
    d.script = [planned()]
    d.step()
    seen = d.seen()
    assert "other_files" not in seen and [f["path"] for f in seen["files"]] == names(root)
    assert seen["files_you_suggested"] == [dict(file="ages.csv", answer="added")]
    task = look(root)
    assert task["state"] == "running" and "suggested" not in task
    assert [(f["name"], f["added"]) for f in task["offered"]] == [("ages.csv", True)]
    first = Turn.objects.get(pk=task["turn"])
    assert names(first) == ["trial.csv", "ages.csv"]
    assert first.plan["generated"]["files"][1]["version"] == str(ages.pk)


def test_the_log_names_only_files_that_were_added(shelf, monkeypatch):
    d = shelf
    ages = d.keep("ages.csv")
    root = d.propose("@me/ages.csv")
    item = d.attach(ages)
    other = Turn.objects.create(thread=root.thread, question="Meanwhile", status="running")
    assert d.act(root, "continue", files=[item]).status_code == 409
    other.delete()
    monkeypatch.setattr(research_tasks, "refusal", lambda *a: "No worker is ready.")
    assert d.act(root, "continue", files=[item]).status_code == 409
    monkeypatch.undo()
    assert names(root) == ["trial.csv"]
    assert not LabEvent.objects.filter(action="Suggested files added").exists()


def test_going_on_without_a_suggested_file(shelf):
    d = shelf
    d.keep("ages.csv")
    root = d.propose("@me/ages.csv")
    assert d.act(root, "continue", files=[]).status_code == 200
    d.script = [block(suggest=[dict(file="@me/ages.csv", why=WHY)]), planned()]
    d.step()
    # It may ask only once.
    assert "Reply with a plan for the attached files now." in d.sent[-1][2]
    seen = json.loads(d.sent[-1][0])
    assert "other_files" not in seen
    assert seen["files_you_suggested"][0]["answer"] == "The researcher left it out."
    task = look(root)
    assert task["state"] == "running" and names(root) == ["trial.csv"]
    assert task["offered"][0]["added"] is False


def test_only_suggested_files_can_be_added(shelf):
    d = shelf
    d.keep("ages.csv")
    other = d.keep("other.csv", b"participant,weight\n1,70\n")
    root = d.propose("@me/ages.csv")
    refused = d.act(root, "continue", files=[d.attach(other)])
    assert refused.status_code == 409 and "suggested" in refused.json()["error"]
    upload = d.upload("ages.csv", AGES).json()["id"]
    assert d.act(root, "continue", files=[upload]).status_code == 409
    assert look(root)["state"] == "paused" and look(root)["suggested"]
    assert names(root) == ["trial.csv"]
    # Files can't be added to a task that didn't ask for any.
    plain = Turn.objects.get(pk=d.start(suggest=True).json()["id"])
    d.script = [block(ask="Which outcome?")]
    d.step()
    assert d.act(plain, "continue", text="Change", files=[upload]).status_code == 409


def test_the_model_has_to_choose_from_the_list(shelf):
    d = shelf
    d.keep("ages.csv")
    for n in range(5):
        d.keep(f"more{n}.csv", b"participant,x%d\n1,2\n" % n)
    root = Turn.objects.get(pk=d.start(suggest=True).json()["id"])
    d.script = [
        block(suggest=[dict(file="@me/secret.csv", why="It may help.")]),
        block(suggest=[dict(file=f"@me/more{n}.csv", why="More.") for n in range(5)]),
        block(suggest=["@ME/AGES.csv", dict(file="@me/ages.csv", why="Again")]),
    ]
    d.step()
    assert "@me/secret.csv isn’t in “other_files”" in d.sent[-2][2]
    assert "Suggest at most 4 files" in d.sent[-1][4]
    assert [f["name"] for f in look(root)["suggested"]] == ["ages.csv"]


def test_without_the_option_or_other_files_nothing_is_offered(shelf):
    d = shelf
    root = Turn.objects.get(pk=d.start(suggest=True).json()["id"])
    d.script = [planned()]
    d.step()
    assert "other_files" not in d.seen() and look(root)["state"] == "running"
    d.keep("ages.csv")
    # Only the person can switch it on.
    Turn.objects.update(status="stopped")
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [block(suggest=[dict(file="@me/ages.csv", why=WHY)]), planned()]
    d.step()
    assert "ages.csv" not in d.sent[-1][0] and look(root)["state"] == "running"


def test_attached_files_and_what_no_program_can_read_are_left_out(shelf, monkeypatch):
    d = shelf
    trial = d.keep("trial.csv", TABLE)
    d.keep("copy of trial.csv", TABLE)
    d.keep("book.xlsx", b"PK")
    d.keep("cells.h5ad", b"\x89HDF\r\n\x1a\n")
    gone = d.keep("gone.csv")
    LibraryFile.objects.filter(pk=gone.file_id).update(deleted=gone.created)
    d.keep("weights.csv", b"participant,weight\n1,70\n")
    monkeypatch.setattr(suggested_files.large_files, "refused", lambda workers, files: "No worker")
    root = Turn.objects.get(pk=d.start(suggest=True, files=[d.attach(trial)]).json()["id"])
    offered = suggested_files.offered(root)
    assert [record["name"] for _, record in offered] == ["weights.csv"]


def test_the_most_fitting_files_come_first(shelf):
    d = shelf
    for n in range(4):
        d.keep(f"unrelated{n}.csv", b"alpha,beta\n1,2\n")
    d.keep("wide.csv", ",".join(f"g{n}" for n in range(60)).encode() + b",treatment\n")
    d.keep("arms.csv", b"arm,site\nA,1\n")
    root = Turn.objects.get(pk=d.start(suggest=True).json()["id"])
    offered = suggested_files.offered(root)
    # The question speaks of the treatment, and “arm” is a column of the attached file.
    assert [record["name"] for _, record in offered][:2] == ["wide.csv", "arms.csv"]
    wide = offered[0][0]
    assert wide["columns"][0] == "treatment" and len(wide["columns"]) == suggested_files.COLUMNS
    assert wide["more_columns"] == 61 - suggested_files.COLUMNS
    assert offered[0][1]["columns"] == 61


def test_only_the_spaces_of_the_chat_are_offered(shelf):
    d = shelf
    lab = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}
    here = Project.objects.create(owner=d.lab.owner, lab=d.lab, title="Trial")
    other = Project.objects.create(owner=d.lab.owner, lab=d.lab, title="Other")
    d.keep("mine.csv")
    d.keep("shared.csv", headers=lab, project="lab")
    d.keep("here.csv", b"participant,sex\n1,F\n", headers=lab, project=str(here.pk))
    d.keep("other.csv", b"participant,site\n1,F\n", headers=lab, project=str(other.pk))
    root = Turn.objects.get(pk=d.start(lab, suggest=True, project=str(here.pk)).json()["id"])
    offered = [record["mention"] for _, record in suggested_files.offered(root)]
    assert sorted(offered) == ["@lab/shared.csv", "@trial/here.csv"]
    places = [record["place"] for _, record in suggested_files.offered(root)]
    assert sorted(places) == ["Lab files", "Trial"]
    # Without a project, only the files of the lab. In the personal workspace, only one's own.
    root = Turn.objects.get(pk=d.start(lab, suggest=True).json()["id"])
    assert [r["mention"] for _, r in suggested_files.offered(root)] == ["@lab/shared.csv"]
    root = Turn.objects.get(pk=d.start(suggest=True).json()["id"])
    assert [r["mention"] for _, r in suggested_files.offered(root)] == ["@me/mine.csv"]
    # The lab's record says that files were added, without their names.
    Turn.objects.update(status="stopped")
    file = LibraryVersion.objects.get(file__name="shared.csv")
    root = Turn.objects.get(pk=d.start(lab, suggest=True).json()["id"])
    d.script = [block(suggest=[dict(file="@lab/shared.csv", why=WHY)])]
    d.step()
    path, data = (
        f"/api/code/tasks/{root.pk}",
        dict(action="continue", files=[d.attach(file, lab)]),
    )
    made = d.client.post(path, data, "application/json", **lab)
    assert made.status_code == 200, made.content
    event = LabEvent.objects.get(action="Suggested files added")
    assert event.detail == dict(run=str(root.pk), mode="chat", files=1)


def test_a_member_kept_out_of_a_project_is_not_offered_its_files(shelf):
    d = shelf
    lab = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}
    project = Project.objects.create(owner=d.lab.owner, lab=d.lab, title="Trial")
    d.keep("here.csv", headers=lab, project=str(project.pk))
    root = Turn.objects.get(pk=d.start(lab, suggest=True, project=str(project.pk)).json()["id"])
    assert len(suggested_files.offered(root)) == 1
    # Access can end while the plan waits.
    ProjectRestriction.objects.create(project_id=project.pk, lab=d.lab)
    assert suggested_files.offered(root) == []
