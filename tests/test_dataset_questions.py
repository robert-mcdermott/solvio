"""Groups of a public study from the proposal to the answer: access, budget, confirmation, follow-ups."""

import io
import json
import zipfile
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from asgiref.sync import sync_to_async
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from solvio import code_files, dataset_questions, research_tasks, suggested_files
from solvio import dataset_groups as groups
from solvio.catalog import routes
from solvio.meter import Meter
from solvio.models import (
    CodeInput,
    LabBudget,
    LabEvent,
    LabUsage,
    LibraryVersion,
    Membership,
    Project,
    Turn,
)
from solvio.outbound import before_inference, before_request
from solvio.providers import ProviderError
from solvio.sources import GEO, UNIPROT
from tests.test_code_chat import desk, final, native_pool, program, result, shared  # noqa: F401
from tests.test_file_spaces import store  # noqa: F401
from tests.test_research_tasks import block, lead, planned  # noqa: F401

pytestmark = pytest.mark.django_db
STUDY = "GSE900001"
SAMPLES = b"""sample,title,source,organism,platform,smoking,sex
GSM1,Patient 1,Airway,Homo sapiens,GPL570,current,female
GSM2,Patient 2,Airway,Homo sapiens,GPL570,current,male
GSM3,Patient 3,Airway,Homo sapiens,GPL570,current,female
GSM4,Patient 4,Airway,Homo sapiens,GPL570,never,female
GSM5,Patient 5,Airway,Homo sapiens,GPL570,never,male
GSM6,Patient 6,Airway,Homo sapiens,GPL570,former,male
"""
VALUES = b"""probe,gene,GSM1,GSM2,GSM3,GSM4,GSM5,GSM6
p1,CYP1A1,9.1,8.7,9.4,4.1,4.4,5.2
p2,ACTB,12.1,12.0,12.2,12.1,12.3,12.2
"""
QUESTION = "Which genes differ between current and never smokers?"


def rules(**more):
    def one(name, value):
        return {"name": name, "all": [{"fact": "smoking", "test": "is", "values": [value]}]}

    return {
        "groups": [one("current smokers", "current"), one("never smokers", "never")],
        "every": [],
        "compare": 1,
        "person": None,
        "beside": ["sex"],
        **more,
    }


@pytest.fixture
def table(desk, store, monkeypatch):  # noqa: F811
    d = desk
    d.said, d.asked = [], []

    def save(name, data, kind, folder="Public data/" + STUDY, **origin):
        form = {"file": SimpleUploadedFile(name, data), "folder": folder}
        answer = d.client.post("/api/files", form)
        assert answer.status_code == 200, answer.json()
        version = LibraryVersion.objects.order_by("-created").first()
        version.origin = {
            "kind": "dataset",
            "accession": STUDY,
            "title": "Airways of smokers",
            "platform": "GPL570",
            "table": kind,
            **({"low": 4.1, "high": 12.3} if kind == "values" else {}),
            **origin,
        }
        version.save(update_fields=["origin"])
        return str(version.pk)

    async def generate(system, messages, **options):
        d.asked.append([m["content"] for m in messages])
        meter = Meter(options["route"], options["stage"])
        item = d.said.pop(0)
        if isinstance(item, Exception):
            raise item
        yield json.dumps({"kind": "groups", "why": "", **item})
        meter.report(1000, 100)

    monkeypatch.setattr(groups, "generate", generate)
    d.save = save
    d.samples = save(STUDY + "_samples.csv", SAMPLES, "samples")
    d.values = save(STUDY + "_values.csv", VALUES, "values")

    def ask(files=None, question=QUESTION, headers=None, client=None, **more):
        body = {
            "question": question,
            "files": files or [d.samples, d.values],
            "route": "default",
            "modelVersion": routes()["default"].fingerprint,
            **more,
        }
        return (client or d.client).post(
            "/api/public-datasets/groups", body, content_type="application/json", **(headers or {})
        )

    def attach(*versions):
        return [
            d.client.post(
                "/api/code/inputs", {"version": v}, content_type="application/json"
            ).json()["id"]
            for v in versions
        ]

    d.groups, d.attach = ask, attach
    return d


def confirmed(card, **changes):
    sizes = [g["samples"] for g in card["groups"]]
    return {"samples": card["samples"], "rules": card["rules"], "sizes": sizes, **changes}


def proposed(d, **more):
    d.said += [rules(), rules()]
    answer = d.groups(**more)
    assert answer.status_code == 200, answer.json()
    return answer.json()["groups"]


# The card


def test_a_gene_that_was_not_saved_is_offered_before_a_model_is_asked(table):
    d, tumors = table, "blca_made_2020"
    origin = {"accession": tumors, "collection": "cBioPortal", "chosen": ["TP53"]}
    text = b"sample,Patient,TP53 mutated\nS1,P1,yes\nS2,P2,no\nS3,P3,no\nS4,P4,yes\n"
    saved = d.save(tumors + "_samples.csv", text, "samples", "Public data/" + tumors, **origin)
    asking = {"files": [saved], "question": "Do tumors with FGFR3 or HER2 changes differ by TP53?"}
    answer = d.groups(**asking).json()
    assert (answer["kind"], answer["genes"], answer["study"]) == (
        "genes",
        ["FGFR3", "ERBB2"],
        tumors,
    )
    assert answer["place"] == {"project": None, "folder": "Public data/" + tumors}
    assert answer["why"].startswith("The saved study doesn’t have FGFR3 and ERBB2 yet.")
    assert not d.asked
    # The researcher can go on without it.
    one = {"name": "mutated", "all": [{"fact": "TP53 mutated", "test": "is", "values": ["yes"]}]}
    two = {"name": "other", "all": [{"fact": "TP53 mutated", "test": "is", "values": ["no"]}]}
    d.said = [{"groups": [one, two]}] * 2
    card = d.groups(**asking, withoutGenes=True).json()["groups"]
    assert [g["samples"] for g in card["groups"]] == [2, 2]
    # Whose tumor it is comes from the collection and not from the model.
    assert card["person"]["how"] == "Patient"


def test_groups_are_proposed_from_the_saved_tables(table):
    d = table
    d.said = [rules(), rules()]
    answer = d.groups().json()
    card = answer["groups"]
    assert (answer["kind"], [g["samples"] for g in card["groups"]]) == ("groups", [3, 2])
    assert (card["samples"], card["add"]) == (d.samples, [])
    assert "log-transformed already" in card["scale"]
    assert [c["stage"] for c in answer["usage"]] == ["datasetGroups", "groupsCheck"]
    # The model gets what was recorded and none of the values.
    assert "9.1" not in d.asked[0][0] and "CYP1A1" not in d.asked[0][0]


def test_the_other_table_of_the_study_comes_along(table):
    d = table
    card = proposed(d, files=[d.values])
    assert card["samples"] == d.samples
    assert [(a["name"], a["version"]) for a in card["add"]] == [(STUDY + "_samples.csv", d.samples)]
    card = proposed(d, files=[d.samples])
    assert [a["version"] for a in card["add"]] == [d.values]


def test_other_files_need_no_groups_and_no_model(table):
    d = table
    d.client.post("/api/files", {"file": SimpleUploadedFile("own.csv", b"a,b\n1,2\n")})
    own = LibraryVersion.objects.get(file__name="own.csv")
    assert d.groups(files=[str(own.pk)]).json()["kind"] == "none"
    other = d.save("GSE900002_samples.csv", SAMPLES, "samples", accession="GSE900002")
    answer = d.groups(files=[d.samples, other]).json()
    assert (answer["kind"], answer["groups"]) == ("several", None)
    assert not d.asked


def test_changes_on_the_card_are_applied_without_a_model(table):
    d = table
    card = proposed(d)
    former = next(k for k in card["left"] if k["has"][0]["value"] == "former")
    asked = len(d.asked)
    changed = d.groups(rules={**card["rules"], "moves": {former["id"]: 1}, "compare": 0}).json()
    assert [g["samples"] for g in changed["groups"]["groups"]] == [3, 3]
    assert changed["groups"]["rules"]["compare"] == 0
    assert len(d.asked) == asked and not changed["usage"]
    wrong = d.groups(rules={**card["rules"], "moves": {"0" * 12: 1}})
    assert wrong.status_code == 409


def test_a_wish_goes_to_the_model_and_moves_stay_where_they_fit(table):
    d = table
    card = proposed(d)
    former = next(k for k in card["left"] if k["has"][0]["value"] == "former")
    moves = {**card["rules"], "moves": {former["id"]: 1}}
    d.said = [rules(), rules()]
    same = d.groups(rules=moves, comment="Are you sure?").json()["groups"]
    assert [g["samples"] for g in same["groups"]] == [3, 3] and not same["note"]
    women = {"every": [{"fact": "sex", "test": "is", "values": ["female"]}]}
    d.said = [rules(**women), rules(**women)]
    fewer = d.groups(rules=moves, comment="Women only").json()["groups"]
    assert [g["samples"] for g in fewer["groups"]] == [2, 1]
    assert fewer["note"] == dataset_questions.MOVED


def test_a_model_that_fails_leaves_a_clear_message(table):
    d = table
    d.said = [ProviderError("away")]
    assert d.groups().status_code == 502
    d.said = [{"groups": []}] * 3
    answer = d.groups().json()
    assert answer["kind"] == "unclear" and answer["why"]


def test_a_study_belongs_to_the_people_who_can_open_it(table, client):
    from django.test import Client

    d = table
    other = Client()
    assert d.groups(client=other).status_code == 401
    other.force_login(User.objects.create_user("stranger"))
    # A file of someone else is not found, and nothing is said about it.
    assert d.groups(client=other).json()["kind"] == "none"
    assert not d.asked


def test_a_lab_pays_and_keeps_a_record(table):
    d = table
    headers = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}
    form = {"file": SimpleUploadedFile("s.csv", SAMPLES), "project": "lab"}
    assert d.client.post("/api/files", form, **headers).status_code == 200
    version = LibraryVersion.objects.order_by("-created").first()
    version.origin = {"kind": "dataset", "accession": STUDY, "platform": "", "table": "samples"}
    version.save(update_fields=["origin"])
    d.said = [rules(), rules()]
    assert d.groups([str(version.pk)], headers=headers).json()["kind"] == "groups"
    event = LabEvent.objects.get(action="Groups of a study requested")
    assert event.detail["study"] == STUDY
    d.lab.daily_limit = 0
    d.lab.save(update_fields=["daily_limit"])
    assert d.groups([str(version.pk)], headers=headers).status_code == 429


# The question


@pytest.fixture
def paying(table, monkeypatch):
    """A lab with a budget, its tables of a study, and calls that keep to it as real ones do."""
    d = table
    route = replace(routes()["default"], rates=(Decimal(1), Decimal(10)))
    monkeypatch.setattr(dataset_questions, "routes", lambda: {"default": route})
    today = timezone.now().date()
    LabBudget.objects.create(lab=d.lab, allowance=100_000, reserve=10_000, day=today)
    d.headers = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}
    d.during = None

    async def generate(system, messages, **options):
        await before_inference(options["stage"])
        await before_request()
        d.asked.append(options["stage"])
        meter = Meter(options["route"], options["stage"])
        if d.during:
            await sync_to_async(d.during)()
        yield json.dumps({"kind": "groups", "why": "", **d.said.pop(0)})
        meter.report(1000, 100)

    monkeypatch.setattr(groups, "generate", generate)

    def save(name, data, **origin):
        form = {"file": SimpleUploadedFile(name, data), "project": "lab", "folder": "a"}
        answer = d.client.post("/api/files", form, **d.headers)
        assert answer.status_code == 200, answer.json()
        version = LibraryVersion.objects.order_by("-created").first()
        version.origin = {"kind": "dataset", "accession": STUDY, "title": "Airways", **origin}
        version.save(update_fields=["origin"])
        return str(version.pk)

    def budget():
        d.lab.refresh_from_db()
        row = LabBudget.objects.get(lab=d.lab)
        return {"held": row.held, "spent": row.spent, "requests": d.lab.usage_count}

    d.put, d.budget = save, budget
    return d


def test_nothing_is_paid_when_no_model_is_asked(paying):
    d, tumors = paying, "blca_made_2020"
    saved = d.put(
        "t.csv",
        b"sample,Patient,TP53 mutated\nS1,P1,yes\nS2,P2,no\n",
        table="samples",
        accession=tumors,
        collection="cBioPortal",
        chosen=["TP53"],
    )
    asking = {"files": [saved], "question": "Do tumors with FGFR3 changes differ?"}
    assert d.groups(**asking, headers=d.headers).json()["kind"] == "genes"
    lonely = d.put("v.csv", VALUES, table="values", low=1, high=2)
    assert d.groups([lonely], headers=d.headers).json()["kind"] == "unclear"
    assert d.budget() == {"held": 0, "spent": 0, "requests": 0} and not d.asked


def test_each_call_has_its_own_place_in_the_budget(paying):
    d = paying
    saved = d.put("s.csv", SAMPLES, table="samples", platform="GPL570")
    d.said = [rules(), rules(compare=0), rules()]
    assert d.groups([saved], headers=d.headers).json()["kind"] == "groups"
    assert d.asked == list(groups.STAGES)
    assert d.budget() == {"held": 0, "spent": 6000, "requests": 1}
    # What is left is enough for one call and not for the one that checks it.
    LabBudget.objects.update(allowance=17_000)
    d.said = [rules(), rules()]
    answer = d.groups([saved], headers=d.headers)
    assert answer.status_code == 429 and "Insufficient lab budget" in answer.json()["error"]
    assert d.budget() == {"held": 0, "spent": 8000, "requests": 2}


def test_what_was_used_is_recorded_for_somebody_who_was_removed(paying, client):
    d = paying
    saved = d.put("s.csv", SAMPLES, table="samples", platform="GPL570")
    bob = User.objects.create_user("bob")
    seat = Membership.objects.create(lab=d.lab, user=bob, role="editor")
    client.force_login(bob)
    d.said, d.during = [rules(), rules()], lambda: seat.pk and seat.delete()
    answer = d.groups([saved], client=client, headers=d.headers)
    assert answer.status_code == 403
    # The second call was not made any more.
    assert d.asked == ["datasetGroups"] and LabUsage.objects.count() == 1
    assert d.budget() == {"held": 0, "spent": 2000, "requests": 1}


def test_a_refused_search_is_not_counted(paying):
    d = paying
    LabBudget.objects.update(allowance=None)
    project = Project.objects.create(lab=d.lab, owner=d.user, title="Airways")
    asking = {
        "project": str(project.pk),
        "entry": str(uuid4()),
        "step": 1,
        "estimate": "x",
        "question": "Does it hold?",
        "route": "default",
        "modelVersion": routes()["default"].fingerprint,
    }
    answer = d.client.post(
        "/api/public-datasets/search", asking, content_type="application/json", **d.headers
    )
    assert answer.status_code == 404, answer.json()
    assert d.budget()["requests"] == 0


def test_a_gene_that_the_study_did_not_test_is_told(table):
    d, tumors = table, "blca_made_2020"
    origin = {"accession": tumors, "collection": "cBioPortal", "chosen": ["TP53", "FGFR3"]}
    text = b"sample,Patient,TP53 mutated\nS1,P1,yes\nS2,P2,no\n"
    saved = d.save(tumors + "_samples.csv", text, "samples", **origin, unmeasured=["FGFR3"])
    asking = {"files": [saved], "question": "Do tumors with FGFR3 changes differ by TP53?"}
    answer = d.groups(**asking).json()
    assert (answer["kind"], answer["genes"]) == ("genes", ["FGFR3"])
    # Adding it once more would change nothing, so that isn't offered.
    assert "no values for FGFR3" in answer["why"] and "place" not in answer


def answered(**changes):
    """A result that rests on the confirmed groups."""
    sizes = {"current smokers": 3, "never smokers": 2, **changes}
    former = dict(reason="former smoker", n=1)
    return result(
        rows=[
            dict(file=STUDY + "_samples.csv", read=6, used=5, excluded=[former]),
            dict(file=STUDY + "_values.csv", read=2, used=2, excluded=[]),
        ],
        groups=[
            dict(label=n.capitalize(), file="groups.csv", where=dict(group=n), n=size)
            for n, size in sizes.items()
        ],
        files=[],
    )


READS = program("import pandas\nx = pandas.read_csv('in/groups.csv')")


def test_the_program_reads_the_confirmed_groups(table):
    d = table
    card = proposed(d)
    d.script = [READS, final("Current smokers exceeded never smokers by 3.0.")]
    answer = d.ask(QUESTION, d.attach(d.samples, d.values), groups=confirmed(card))
    assert answer.status_code == 202, answer.json()
    turn = d.step()
    job = d.run(answered())
    sent = {f["name"]: f for f in job["files"]}
    assert "groups.csv" in sent
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert not [p for c in plan["checks"] for p in c["problems"]]
    assert turn.status == "complete" and plan["passed"]
    assert "Subtract “never smokers” from “current smokers”" in d.sent[0][0]
    file = plan["files"][-1]
    assert (file["name"], file["groups"], file["rows"]) == ("groups.csv", True, 5)
    text = bytes(CodeInput.objects.get(pk=file["input"]).data)
    assert text
    assert "**Groups you confirmed** · GSE900001" in turn.answer
    assert "- never smokers: 2 samples, which the others are compared with." in turn.answer
    assert "Left out: 1 of 6 samples." in turn.answer
    names = [c["name"] for c in plan["checks"]]
    assert groups.USED in names
    # Nobody else has the confirmed samples, so the download brings them along.
    packed = d.client.get(f"/api/code/analyses/{turn.pk}/bundle.zip").content
    with zipfile.ZipFile(io.BytesIO(packed)) as archive:
        assert archive.read("in/groups.csv") == code_files.contents(
            CodeInput.objects.get(pk=file["input"])
        )
        assert "Only `groups.csv`" in archive.read("README.md").decode()
        assert not [n for n in archive.namelist() if "samples" in n or "values" in n]


def test_a_program_with_its_own_groups_has_to_correct_them(table):
    d = table
    card = proposed(d)
    d.script = [program("x = 1"), READS, final("Current smokers exceeded never smokers by 3.0.")]
    d.ask(QUESTION, d.attach(d.samples, d.values), groups=confirmed(card))
    turn = d.step()
    d.run(answered())
    d.step()
    assert "doesn’t read in/groups.csv" in d.sent[1][-1]
    # A size that isn't the confirmed one goes back as well.
    d.script.insert(0, READS)
    d.run(answered(**{"never smokers": 3}))
    d.step()
    assert "“Never smokers” has 3 rows" in d.sent[2][-1]
    d.run(answered())
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete" and turn.plan["generated"]["passed"]


def test_only_what_was_on_the_screen_can_start(table):
    d = table
    card = proposed(d)
    files = d.attach(d.samples, d.values)
    assert d.ask(QUESTION, files, groups=confirmed(card, sizes=[3, 3])).status_code == 409
    unknown = {**card["rules"], "moves": {"0" * 12: 1}}
    assert d.ask(QUESTION, files, groups=confirmed(card, rules=unknown)).status_code == 409
    # The samples table has to be one of the files, or one that the card added.
    assert d.ask(QUESTION, d.attach(d.values), groups=confirmed(card)).status_code == 409
    unknown = confirmed(card, add=["00000000-0000-4000-8000-000000000000"])
    assert d.ask(QUESTION, d.attach(d.values), groups=unknown).status_code == 409
    assert not Turn.objects.filter(question=QUESTION).exists()


def test_the_table_that_the_card_added_is_attached(table):
    d = table
    card = proposed(d, files=[d.values])
    chosen = confirmed(card, add=[a["version"] for a in card["add"]])
    assert d.ask(QUESTION, d.attach(d.values), groups=chosen).status_code == 202
    files = Turn.objects.latest("created").plan["generated"]["files"]
    assert [f["name"] for f in files] == [
        STUDY + "_values.csv",
        STUDY + "_samples.csv",
        "groups.csv",
    ]
    assert [f.get("study") for f in files] == [STUDY, STUDY, None]


def test_going_on_without_groups_is_said(table):
    d = table
    d.script = [program("x = 1"), final("B exceeded A by 3.0.")]
    d.ask(QUESTION, d.attach(d.samples, d.values), unconfirmed=True)
    turn = d.step()
    sizes = [
        dict(label=n, file=STUDY + "_samples.csv", where=dict(smoking=n), n=k)
        for n, k in (("current", 3), ("never", 2))
    ]
    d.run(answered() | dict(groups=sizes))
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete"
    assert groups.CHOSEN in turn.answer


def test_a_follow_up_keeps_the_groups_or_takes_new_ones(table):
    d = table
    card = proposed(d)
    d.script = [READS, final("Current smokers exceeded never smokers by 3.0.")]
    d.ask(QUESTION, d.attach(d.samples, d.values), groups=confirmed(card))
    turn = d.step()
    d.run(answered())
    d.step()
    turn.refresh_from_db()
    # After a day the server has none of the files any more. The library still does.
    CodeInput.objects.all().delete()
    again = dict(thread=str(turn.thread_id), parent=str(turn.pk))
    assert d.ask("Use a log scale", [], **again).status_code == 202
    kept = Turn.objects.latest("created").plan["generated"]
    assert kept["grouping"] == turn.plan["generated"]["grouping"]
    assert [f["name"] for f in kept["files"]].count("groups.csv") == 1
    Turn.objects.filter(pk=Turn.objects.latest("created").pk).delete()
    women = {**card["rules"], "every": [{"fact": "sex", "test": "is", "values": ["female"]}]}
    fewer = d.groups(rules=women).json()["groups"]
    assert d.ask("Women only", [], groups=confirmed(fewer), **again).status_code == 202
    made = Turn.objects.latest("created").plan["generated"]["grouping"]
    assert [g["samples"] for g in made["groups"]] == [2, 1]


def test_running_an_answer_again_makes_its_groups_again(table):
    d = table
    card = proposed(d)
    d.script = [READS, final("Current smokers exceeded never smokers by 3.0.")]
    d.ask(QUESTION, d.attach(d.samples, d.values), groups=confirmed(card))
    turn = d.step()
    d.run(answered())
    d.step()
    turn.refresh_from_db()
    CodeInput.objects.all().delete()
    body = dict(
        turn=str(turn.pk),
        thread=str(turn.thread_id),
        route="default",
        modelVersion=routes()["default"].fingerprint,
    )
    answer = d.client.post("/api/code/reproduce", body, content_type="application/json")
    assert answer.status_code == 202 and "missing" not in answer.json(), answer.json()


def test_a_task_plans_with_the_groups_and_gives_them_to_its_steps(table, lead, monkeypatch):  # noqa: F811
    d = table
    card = proposed(d)
    files = d.attach(d.samples, d.values)
    route = routes()["default"]
    body = dict(
        question=QUESTION,
        route="default",
        modelVersion=route.fingerprint,
        files=files,
        groups=confirmed(card),
        check=False,
        literature=False,
    )
    answer = d.client.post("/api/code/tasks", body, content_type="application/json")
    assert answer.status_code == 202, answer.json()
    root = Turn.objects.get(plan__generated__kind="task")
    plan = root.plan["generated"]
    assert [f.get("study") for f in plan["files"]] == [STUDY, STUDY, None]
    told = groups.for_planner(plan)
    assert told["confirmed_groups"]["at"] == "never smokers"
    assert "groups.csv" in told["rules_for_confirmed_groups"]
    # A step that names only the values gets the groups as well.
    step = research_tasks.Next(
        title="Genes", question="Which genes in the values differ?", files=[STUDY + "_values.csv"]
    )
    chosen = research_tasks.reads(step, step.question, plan["files"], [], [])
    assert chosen == [STUDY + "_values.csv", "groups.csv"]
    fields = research_tasks.step_fields(
        root, {"id": "s1", "kind": "analysis", "question": step.question, "files": chosen}
    )
    assert fields["plan"]["generated"]["grouping"]["groups"][0]["samples"] == 3
    # A search for studies to check the result in knows which one the task used.
    look = {
        "id": "s2",
        "kind": "lookup",
        "question": "Which studies?",
        "names": ["lung", "smoking"],
    }
    fields = research_tasks.step_fields(root, {**look, "database": GEO})
    assert fields["plan"]["analysed"] == [STUDY]
    fields = research_tasks.step_fields(root, {**look, "database": UNIPROT})
    assert "analysed" not in fields["plan"]


def test_a_task_never_suggests_a_study_by_itself(table):
    d = table
    d.client.post("/api/files", {"file": SimpleUploadedFile("own.csv", b"a,smoking\n1,2\n")})
    d.ask(QUESTION, d.attach(d.samples))
    root = Turn.objects.latest("created")
    names = [record["name"] for _, record in suggested_files.offered(root)]
    assert names == ["own.csv"]


def test_old_tables_of_groups_are_removed_like_other_uploads(table):
    from solvio import code_runs

    d = table
    card = proposed(d)
    d.ask(QUESTION, d.attach(d.samples, d.values), groups=confirmed(card))
    Turn.objects.update(status="complete")
    CodeInput.objects.update(created=timezone.now() - timedelta(days=2))
    code_runs.tidy(timezone.now())
    assert not CodeInput.objects.exists()
