"""Results that are saved as files, and the record of what made them."""

import json
import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from solvio.models import Conversation, LibraryVersion, Membership, Project, Turn
from tests.test_code_chat import (  # noqa: F401
    TABLE,
    desk,
    final,
    native_pool,
    png,
    program,
    result,
    shared,
)
from tests.test_file_spaces import store  # noqa: F401
from tests.test_lab_methods import bench  # noqa: F401
from tests.test_research_tasks import (  # noqa: F401
    ANSWER,
    BUILD,
    GOAL,
    PEOPLE,
    READS,
    build,
    lead,
    linking,
    look,
    reported,
)

pytestmark = pytest.mark.django_db
OUT = {"plot.png": png(), "means.csv": b"arm,mean\nA,1.96\nB,5.0\n"}
SHOWN = [
    dict(path="plot.png", caption="Change by arm"),
    dict(path="means.csv", caption="Means of each arm"),
]


@pytest.fixture
def files(desk, store):  # noqa: F811
    """A chat with a finished question about a file from the library."""
    d = desk

    def call(method, path, data=None, headers=None, client=None):
        extra = {"content_type": "application/json"} if data is not None else {}
        send = getattr(client or d.client, method)
        return send("/api/files" + path, data or {}, **extra, **(headers or {}))

    def add(name="trial.csv", data=TABLE, headers=None, **form):
        made = d.client.post(
            "/api/files", {"file": SimpleUploadedFile(name, data), **form}, **(headers or {})
        )
        assert made.status_code == 200, made.content
        return listed(headers)[name]

    def listed(headers=None, client=None):
        return {f["name"]: f for f in call("get", "", None, headers, client).json()["files"]}

    def attach(file, headers=None):
        made = d.client.post(
            "/api/code/inputs",
            {"version": file["versions"][0]["id"]},
            content_type="application/json",
            **(headers or {}),
        )
        assert made.status_code == 200, made.content
        return made.json()["id"]

    def answer(file=None, headers=None, **changes):
        ids = [attach(file or add(headers=headers), headers)]
        turn = Turn.objects.get(pk=d.ask(files=ids, headers=headers, requirements=[]).json()["id"])
        d.script = [program(), final("B exceeded A by 3.0.")]
        d.step()
        d.run(result(files=SHOWN, **changes), files=OUT)
        d.step()
        turn.refresh_from_db()
        assert turn.status == "complete", turn.notice
        return turn

    def save(turn, file="means.csv", headers=None, client=None, **changes):
        data = dict(turn=str(turn.pk), file=file, name=file, folder="Results", **changes)
        return call("post", "/results", data, headers, client)

    def origin(name, headers=None, client=None):
        version = listed(headers, client)[name]["versions"][0]["id"]
        return call("get", f"/versions/{version}/origin", None, headers, client)

    d.call, d.add, d.listed, d.attach = call, add, listed, attach
    d.answer, d.save, d.origin = answer, save, origin
    return d


def test_a_saved_table_leads_back_to_what_made_it(files):
    d = files
    turn = d.answer()
    saved = d.save(turn)
    assert saved.status_code == 200, saved.content
    assert saved.json()["number"] == 1 and saved.json()["mention"].endswith("/Results/means.csv")
    kept = d.listed()
    file = kept["means.csv"]
    assert (file["folder"], file["description"]) == ("Results", "Means of each arm")
    assert file["columns"] == ["arm", "mean"] and file["id"] == saved.json()["file"]
    # The list says only which result it is.
    assert file["versions"][0]["made"] == dict(turn=str(turn.pk), file="means.csv")
    assert "made" not in kept["trial.csv"]["versions"][0]
    download = d.call("get", "/versions/" + file["versions"][0]["id"])
    assert download.content == OUT["means.csv"]
    found = d.origin("means.csv").json()
    assert found["kind"] == "result" and found["asked"] == turn.question
    assert found["thread"] == str(turn.thread_id) and found["turn"] == str(turn.pk)
    (made,) = found["programs"]
    assert made["program"] == "print('hello')\n" and made["language"] == "python"
    assert made["model"] == turn.model and made["label"].startswith("Generated code")
    assert made["ran"] and isinstance(made["warnings"], list)
    (item,) = made["inputs"]
    trial = kept["trial.csv"]
    assert item["name"] == "trial.csv" and item["sha256"] == trial["versions"][0]["sha256"]
    assert (item["version"], item["number"]) == (trial["versions"][0]["id"], 1)
    assert (item["file"], item["mention"], item["newest"]) == (trial["id"], trial["mention"], 1)
    # An uploaded file has no such record.
    assert d.origin("trial.csv").status_code == 404


def test_the_record_outlives_the_chat_and_its_inputs(files):
    d = files
    turn = d.answer()
    assert d.save(turn).status_code == 200
    trial = d.listed()["trial.csv"]
    d.add(data=TABLE + b"A,3.0,F\n", previous=trial["versions"][0]["id"])
    (item,) = d.origin("means.csv").json()["programs"][0]["inputs"]
    assert (item["number"], item["newest"]) == (1, 2)
    trial = d.listed()["trial.csv"]
    gone = d.call("delete", "/" + trial["id"], {"previous": trial["versions"][0]["id"]})
    assert gone.status_code == 200
    Conversation.objects.filter(pk=turn.thread_id).delete()
    found = d.origin("means.csv").json()
    assert "thread" not in found and found["asked"] == turn.question
    (made,) = found["programs"]
    assert made["program"] == "print('hello')\n"
    # The input is still named, without a place to open it.
    assert made["inputs"][0]["name"] == "trial.csv" and "file" not in made["inputs"][0]
    assert made["inputs"][0]["number"] == 1


def test_saving_again_asks_for_the_version_it_follows(files):
    d = files
    turn = d.answer()
    assert d.save(turn).status_code == 200
    assert d.save(turn).status_code == 409
    first = d.listed()["means.csv"]["versions"][0]["id"]
    again = d.save(turn, previous=first)
    assert again.status_code == 200 and again.json()["number"] == 2
    assert len(d.listed()["means.csv"]["versions"]) == 2
    assert d.save(turn, previous=first).status_code == 409


def test_only_shown_results_can_be_saved_under_a_name_that_fits(files):
    d = files
    turn = d.answer()
    assert d.save(turn, "result.json").status_code == 404
    assert d.save(turn, "nothing.csv").status_code == 404
    assert d.save(turn, "report.pdf").status_code == 404

    def named(name, **changes):
        data = dict(turn=str(turn.pk), file="plot.png", name=name, folder="Results")
        return d.call("post", "/results", {**data, **changes})

    refused = named("plot.csv")
    assert refused.status_code == 400 and "Keep .png" in refused.json()["error"]
    assert named("../plot.png").status_code == 400
    assert named("plot.png", folder="../up").status_code == 400
    assert named("plot.png", extra=1).status_code == 400
    assert named("plot.png", turn="nonsense").status_code == 400
    assert named("plot.png", turn=str(uuid.uuid4())).status_code == 404
    assert named("plot.png", project=str(uuid.uuid4())).status_code == 404
    assert "plot.png" not in d.listed()
    assert named("Change by arm.png").status_code == 200
    assert d.listed()["Change by arm.png"]["description"] == "Change by arm"


def test_a_result_with_problems_keeps_them(files):
    d = files
    turn = d.answer()
    plan = turn.plan
    plan["generated"]["checks"] = [
        dict(title="Rows", problems=["It read 5 rows, not 9."]),
        dict(title="Data", problems=[], warning="One value is blank."),
    ]
    turn.save(update_fields=["plan"])
    assert d.save(turn).status_code == 200
    (made,) = d.origin("means.csv").json()["programs"]
    assert made["warnings"] == ["It read 5 rows, not 9.", "One value is blank."]


def test_lab_members_see_the_record_but_not_the_chat(files, client):
    from django.contrib.auth.models import User
    from django.test import Client

    d = files
    lab = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}
    turn = d.answer(d.add(headers=lab, project="lab"), headers=lab)
    # A result of a lab chat stays in the lab, and in its own workspace.
    assert d.save(turn, headers=lab).status_code == 400
    assert d.save(turn).status_code == 404
    saved = d.save(turn, headers=lab, project="lab")
    assert saved.status_code == 200 and saved.json()["mention"] == "@lab/Results/means.csv"
    assert d.origin("means.csv", lab).json()["thread"] == str(turn.thread_id)
    people = {}
    for role in ("reader", "editor"):
        user = User.objects.create_user("another-" + role)
        Membership.objects.create(user=user, lab=d.lab, role=role)
        people[role] = Client()
        people[role].force_login(user)
    for other in people.values():
        found = d.origin("means.csv", lab, other).json()
        assert "thread" not in found and found["asked"] == turn.question
        assert found["programs"][0]["inputs"][0]["mention"] == "@lab/trial.csv"
        # Nobody saves from the chat of another person.
        assert d.save(turn, "plot.png", lab, other, project="lab").status_code in (403, 404)
    assert "plot.png" not in d.listed(lab)
    outsider = Client()
    outsider.force_login(User.objects.create_user("outsider"))
    version = d.listed(lab)["means.csv"]["versions"][0]["id"]
    path = f"/versions/{version}/origin"
    assert d.call("get", path, None, None, outsider).status_code == 404
    assert d.call("get", path, None, lab, outsider).status_code in (403, 404)


def test_inputs_are_named_only_to_those_who_can_open_them(files):
    d = files
    lab = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}
    project = Project.objects.create(owner=d.lab.owner, lab=d.lab, title="Trial")
    source = d.add(headers=lab, project=str(project.pk))
    turn = d.answer(source, headers=lab)
    assert d.save(turn, headers=lab, project="lab").status_code == 200
    (item,) = d.origin("means.csv", lab).json()["programs"][0]["inputs"]
    assert item["mention"] == source["mention"]
    # A copy among the person's own files keeps the record. The lab's file is not reachable there.
    version = d.listed(lab)["means.csv"]["versions"][0]["id"]
    assert d.call("post", f"/versions/{version}/copy", {}, lab).status_code == 200
    found = d.origin("means.csv").json()
    (item,) = found["programs"][0]["inputs"]
    assert item["name"] == "trial.csv" and "mention" not in item and "file" not in item
    assert "thread" not in found
    # The copy counts as its own version of the same result.
    assert LibraryVersion.objects.filter(origin__turn=str(turn.pk)).count() == 2


def test_the_steps_behind_a_table_are_kept(lead, store):  # noqa: F811
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    d.script = [linking()]
    d.step()
    build(d)
    d.decide(next=dict(step=2, files=["people.csv"]))
    second = Turn.objects.get(pk=look(root)["turn"])
    d.script = [program("print('compare')")]
    d.step()
    d.run(
        result(
            files=[dict(path="means.csv", caption="Means")],
            rows=[dict(file="people.csv", read=4, used=4, excluded=[])],
        ),
        files={"means.csv": OUT["means.csv"]},
    )
    d.script = [final(ANSWER)]
    d.step()
    d.decide(next="report")
    d.script = [reported(findings=[dict(text="B exceeded A by 3.0 (−1.2 to 7.2).", steps=[2])])]
    d.step()
    task = look(root)
    assert task["state"] == "done", task

    def save(turn, file, name):
        data = dict(turn=str(turn.pk), file=file, name=name, folder="Results")
        return d.client.post("/api/files/results", data, content_type="application/json")

    def record(name):
        return LibraryVersion.objects.get(file__name=name).origin

    assert save(second, "means.csv", "means.csv").status_code == 200
    kept = record("means.csv")
    assert (kept["goal"], kept["asked"]) == (GOAL, READS)
    # The table that it read was made by a program too.
    last, first = kept["programs"]
    assert last["program"] == "print('compare')\n" and first["asked"] == BUILD
    assert last["inputs"][0]["made"] == dict(turn=first["turn"], file="people.csv")
    assert first["program"] == "print('hello')\n" and first["inputs"][0]["name"] == "trial.csv"
    # The report rests on both.
    for name in ("report.docx", "report.pdf"):
        assert save(root, name, "Trial " + name).status_code == 200
    kept = record("Trial report.docx")
    assert kept["kind"] == "report" and kept["asked"] == GOAL and kept["planner"] == root.model
    assert {p["asked"] for p in kept["programs"]} == {BUILD, READS}
    # Only a finished task has a report.
    assert save(second, "report.pdf", "second.pdf").status_code == 404
    assert save(root, "means.csv", "other.csv").status_code == 404
    file = LibraryVersion.objects.get(file__name="Trial report.pdf").file
    assert file.description and PEOPLE not in json.dumps(kept).encode()
