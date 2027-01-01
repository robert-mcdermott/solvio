"""A finding from one public study, looked for and repeated in another one."""

import json
from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync
from django.test import Client
from django.utils import timezone

from solvio import dataset_fit, dataset_questions, geo_records, repeats, research_tasks
from solvio.catalog import routes
from solvio.models import LibraryFile, LibraryVersion, Project, PublicDataset, Turn
from solvio.sources import GEO
from tests.test_code_chat import desk, final, native_pool, program, result, shared  # noqa: F401
from tests.test_dataset_questions import confirmed, rules, table  # noqa: F401
from tests.test_file_spaces import store  # noqa: F401
from tests.test_research_tasks import block, lead  # noqa: F401
from tests.test_studies import reported

pytestmark = pytest.mark.django_db
ASKED = "Is CYP1A1 (p1) higher in current than in never smokers?"
NAME = "CYP1A1 (p1), current minus never smokers, log2"


def tables(start, n=16, sex=True):
    """A study whose samples are numbered from start, half of them from current smokers."""
    names = [f"GSM{start + i}" for i in range(n)]
    smoking = ["current" if i % 2 else "never" for i in range(n)]
    lines = ["sample,title,source,organism,platform,smoking"]
    lines += [
        f"{name},Patient {i},Airway,Homo sapiens,GPL570,{smoking[i]}"
        for i, name in enumerate(names)
    ]
    values = [",".join(["probe", "gene", *names])]
    values += [
        ",".join([probe, gene, *(f"{at + i % 3 + 4 * (i % 2) * up:.1f}" for i in range(n))])
        for probe, gene, at, up in [
            ("p1", "CYP1A1", 5, 1),
            ("p1_x", "CYP1A1", 3, 0),
            ("p2", "ACTB", 9, 0),
        ]
    ]
    return "\n".join(lines).encode(), "\n".join(values).encode()


def found(low=2.0, high=4.0, groups=(8, 8), study="GSE900010"):
    value = (low + high) / 2
    left = 16 - sum(groups)
    shared_ones = [dict(reason="in the first data", n=left)] if left else []
    return result(
        rows=[
            dict(file=f"{study}_samples.csv", read=16, used=16 - left, excluded=shared_ones),
            dict(
                file=f"{study}_values.csv",
                read=3,
                used=1,
                excluded=[dict(reason="other probes", n=2)],
            ),
        ],
        estimates=[
            dict(name=NAME, value=value, low=low, high=high, p=0.001 if low > 0 else 0.8, null=0)
        ],
        groups=[
            dict(label=name, file="groups.csv", where=dict(group=name), n=n)
            for name, n in zip(("current smokers", "never smokers"), groups, strict=True)
        ],
        files=[],
    )


READS = program(
    'import pandas as pd\ngroups = pd.read_csv("in/groups.csv")\n'
    'values = pd.read_csv("in/GSE900010_values.csv")'
)


@pytest.fixture
def smokers(table, lead):  # noqa: F811
    d = table
    d.project = Project.objects.create(owner=d.user, title="Smokers")

    def study(accession, start, **more):
        samples, values = tables(start, **more)
        origin = dict(
            folder="Public data/" + accession,
            accession=accession,
            title="Made up",
            samples=[line.split(",")[0] for line in samples.decode().splitlines()[1:]],
        )
        return (
            d.save(accession + "_samples.csv", samples, "samples", **origin),
            d.save(accession + "_values.csv", values, "values", **origin),
        )

    def without_sex(**more):
        return rules(beside=[], **more)

    def propose(files, **more):
        d.said[:] = [without_sex(**more.pop("said", {}))] * 2
        answer = d.groups(files=list(files), **more)
        assert answer.status_code == 200, answer.json()
        return answer.json()

    d.study, d.propose = study, propose
    d.one = study("GSE900010", 100)
    card = propose(d.one, question=ASKED)["groups"]
    d.script[:] = [READS, final("Current smokers exceeded never smokers by 3.0.")]
    asked = d.ask(ASKED, d.attach(*d.one), groups=confirmed(card), project=str(d.project.pk))
    assert asked.status_code == 202, asked.json()
    d.step()
    d.run(found())
    d.step()
    d.first = Turn.objects.get(pk=asked.json()["id"])
    assert d.first.plan["generated"]["passed"], d.first.plan["generated"]["checks"]
    shown = d.client.get(f"/api/projects/{d.project.pk}/study").json()
    [d.entry] = shown["entries"]
    [offer] = d.entry["findings"]
    d.wanted = {"entry": d.entry["id"], "step": offer["step"], "estimate": offer["estimate"]}

    def begin(files, card=None, **more):
        body = dict(
            question=NAME,
            route="default",
            modelVersion=routes()["default"].fingerprint,
            files=d.attach(*files),
            project=str(d.project.pk),
            repeat=d.wanted,
            check=False,
            **({"groups": confirmed(card)} if card else {}),
            **more,
        )
        return d.client.post("/api/code/tasks", body, content_type="application/json")

    d.again = {"project": str(d.project.pk), **d.wanted}
    d.start_repeat = begin
    return d


# The groups of the second study


def test_the_record_names_the_study_behind_a_finding(smokers):
    files = {f["name"]: f.get("study") for f in smokers.entry["files"]}
    # The small table of the confirmed groups isn't a file that a researcher would look for.
    assert files == {"GSE900010_samples.csv": "GSE900010", "GSE900010_values.csv": "GSE900010"}


def test_samples_of_the_first_data_are_left_out_of_the_groups(smokers):
    d = smokers
    # Two of its sixteen samples have the numbers of samples in the first data.
    two = d.study("GSE900011", 114)
    answer = d.propose(two, repeat=d.again, said={"why": "Here they are airway cells too."})
    assert (answer["kind"], answer["same"].split(" are ")[0]) == (
        "groups",
        "2 of the 16 samples in this study",
    )
    assert answer["why"] == "Here they are airway cells too."
    card = answer["groups"]
    assert [(g["samples"], g["shared"]) for g in card["groups"]] == [(7, 1), (7, 1)]
    assert card["rules"]["shared"] == ["GSM114", "GSM115"]
    told = json.loads(d.asked[-1][0])
    assert told["first_finding"]["name"] == NAME and "9.0" not in d.asked[-1][0]
    # They stay out, also if someone sends the rules without them.
    changed = {**card["rules"], "shared": [], "compare": 0}
    applied = d.groups(files=list(two), repeat=d.again, rules=changed).json()
    assert [g["shared"] for g in applied["groups"]["groups"]] == [1, 1]


@pytest.mark.parametrize("known", [True, False])
def test_shared_samples_are_found_after_the_first_tables_were_deleted(smokers, known):
    d = smokers
    two = d.study("GSE900011", 114)
    if known:
        own = [{"sample": f"GSM{n}", "title": "", "facts": {}} for n in range(100, 116)]
        content = geo_records.pack({"facts": [], "samples": own})
        PublicDataset.objects.create(pk="GSE900010", content=content, used=timezone.now())
    for file in LibraryFile.objects.filter(versions__in=d.one):
        answer = d.client.delete(
            f"/api/files/{file.pk}",
            {"previous": str(file.versions.first().pk)},
            content_type="application/json",
        )
        assert answer.status_code == 200, answer.json()
    answer = d.propose(two, repeat=d.again)
    if known:
        # The record of the study still says which samples it had.
        assert answer["same"].startswith("2 of the 16 samples in this study are also")
        assert answer["groups"]["rules"]["shared"] == ["GSM114", "GSM115"]
    else:
        assert answer["same"].startswith(
            "The first data were from GSE900010, and its tables are no"
        )
        assert "your own data" not in answer["same"]


def test_what_a_model_counted_is_not_shown(smokers):
    d = smokers
    two = d.study("GSE900011", 200)
    said = {"why": "This study has 4711 smokers. It doesn’t say who smoked before."}
    assert d.propose(two, repeat=d.again, said=said)["why"] == "It doesn’t say who smoked before."
    # Without a repeat there is nothing to compare the groups with.
    assert d.propose(two, said={"why": "Other people."})["why"] == ""


def test_a_study_with_the_same_people_is_refused(smokers):
    d = smokers
    two = d.study("GSE900011", 106, n=14)
    answer = d.propose(two, repeat=d.again)
    assert (answer["kind"], answer["groups"]) == ("same", None)
    assert "10 of the 14 samples" in answer["why"] and "too few for a repeat" in answer["why"]
    answer = d.propose(d.one, repeat=d.again)
    assert (answer["kind"], answer["why"]) == ("same", repeats.SAME)


def test_a_change_that_leaves_too_few_people_can_be_undone(smokers):
    d = smokers
    two = d.study("GSE900011", 114)
    card = d.propose(two, repeat=d.again)["groups"]
    never = card["groups"][1]["kinds"][0]["id"]
    small = {**card["rules"], "moves": {never: 0}}
    answer = d.groups(files=list(two), repeat=d.again, rules=small).json()
    # The groups stay with the reason, and the next change starts from them.
    assert answer["kind"] == "groups" and "too few for a repeat" in answer["few"]
    assert [g["samples"] for g in answer["groups"]["groups"]] == [14, 0]
    back = {**answer["groups"]["rules"], "moves": {}}
    answer = d.groups(files=list(two), repeat=d.again, rules=back).json()
    assert "few" not in answer and [g["samples"] for g in answer["groups"]["groups"]] == [7, 7]


def test_a_finding_that_is_gone_can_not_be_repeated(smokers):
    d = smokers
    two = d.study("GSE900011", 200)
    d.said[:] = [rules(beside=[])] * 2
    gone = d.groups(files=list(two), repeat={**d.again, "estimate": "Another one"})
    assert gone.status_code == 404
    Project.objects.create(owner=d.user, title="Other")
    other = {**d.again, "project": str(Project.objects.get(title="Other").pk)}
    assert d.groups(files=list(two), repeat=other).status_code == 404


# The task


def test_a_repeat_on_a_study_needs_confirmed_groups_of_other_people(smokers):
    d = smokers
    two = d.study("GSE900011", 114)
    refused = d.start_repeat(two)
    assert (refused.status_code, refused.json()["error"]) == (409, research_tasks.GROUPS_FIRST)
    # Groups that were confirmed without the check, as for a question of its own.
    card = d.propose(two)["groups"]
    refused = d.start_repeat(two, card)
    assert (refused.status_code, refused.json()["error"]) == (409, dataset_questions.CHANGED)
    assert not Turn.objects.filter(plan__generated__kind="task").exists()


@pytest.mark.parametrize(
    "low, high, verdict", [(1.0, 3.0, "Repeated"), (-0.4, 0.5, "Not repeated")]
)
def test_a_finding_is_repeated_on_another_study(smokers, low, high, verdict):
    d = smokers
    two = d.study("GSE900011", 114)
    card = d.propose(two, repeat=d.again)["groups"]
    made = d.start_repeat(two, card)
    assert made.status_code == 202, made.json()
    question = (
        "In GSE900011_values.csv, is p1 higher in current than in never smokers of groups.csv? Take "
        "the values as they are, because they are log2 already. Use a Welch t-test."
    )
    d.script[:] = [
        block(
            approach="Compare the groups.",
            question=question,
            columns=[dict(first="smoking", now="group", note="As confirmed")],
            differs=["Another platform."],
        )
    ]
    d.step()
    root = Turn.objects.get(pk=made.json()["id"])
    task = root.plan["task"]
    assert task["state"] == "ready", (root.notice, task)
    told = json.loads(d.sent[-1][0])
    # The planner fixes one probe before it sees a result, so it gets all of them, highest first.
    rows = told["rows_for_the_finding"]
    assert (
        "p1" in json.dumps(rows) and "p1_x" in json.dumps(rows) and "ACTB" not in json.dumps(rows)
    )
    assert "confirmed" in d.systems[-1] and told["values_go"]
    assert "2 of the 16 samples" in task["repeat"]["notes"][0]
    assert "14 samples in the confirmed groups, against 16 in the first" in task["repeat"]["chance"]

    d.act(root, "start")
    d.script[:] = [READS.replace("GSE900010", "GSE900011")]
    d.step()
    d.run(found(low, high, (7, 7), "GSE900011"))
    d.script[:] = [
        final(f"The difference was {(low + high) / 2} (95% interval {low} to {high})."),
        reported(
            # A report has to say so if the finding did not repeat.
            answer=f"The finding was {verdict.lower()} in the new study.",
            findings=[dict(text=f"The difference was {(low + high) / 2}.", steps=[1])],
        ),
    ]
    d.step()
    d.step()
    root.refresh_from_db()
    assert root.plan["task"]["state"] == "done", root.plan["task"]
    report = Turn.objects.get(pk=root.plan["task"]["report"])
    again = report.plan["generated"]["report"]["repeat"]
    assert again["label"] == verdict
    assert (again["used"], again["counted"]) == ([16, 14], "Samples")
    assert again["files"] == [["GSE900010"], ["GSE900011"]]
    assert "Samples used" in report.answer and "GSE900011" in report.answer
    assert "2 of them because the first data have them too" in report.answer


# Looking for a study


@pytest.fixture
def finds(smokers):
    d = smokers

    def search(question="Which other public dataset could show this?", client=None, **more):
        body = dict(
            question=question,
            route="default",
            modelVersion=routes()["default"].fingerprint,
            **{**d.again, **more},
        )
        return (client or d.client).post(
            "/api/public-datasets/search", body, content_type="application/json"
        )

    d.search = search
    return d


def test_a_search_for_a_finding_starts_a_chat_in_its_project(finds):
    d = finds
    made = d.search()
    assert made.status_code == 202, made.json()
    turn = Turn.objects.get(pk=made.json()["id"])
    assert (turn.mode, turn.tools, turn.thread.project_id) == ("research", [GEO], d.project.pk)
    assert turn.thread.title.startswith("Public data for: CYP1A1")
    kept = turn.plan["finding"]
    assert (kept["name"], kept["studies"], kept["titles"]) == (NAME, ["GSE900010"], ["Made up"])
    # The title tells which tissue to look in. It is public, and the numbers of the finding stay here.
    asked = dataset_questions.for_search(turn)
    assert "“Made up”" in asked and "GSE900010" not in asked


def test_a_search_needs_a_question_a_finding_and_geo(finds):
    d = finds
    assert d.search(question="  ").status_code == 400
    assert d.search(estimate="Another one").status_code == 404
    # Someone else doesn't learn that the project exists.
    assert d.search(client=Client()).status_code == 404


async def terms(turn, words):
    return await dataset_questions.public_terms(turn, turn.plan["finding"], words)


@pytest.mark.django_db(transaction=True)
def test_names_from_own_files_are_not_searched_for(finds):
    d = finds
    turn = Turn.objects.get(pk=d.search().json()["id"])
    made = d.first.plan["generated"]
    made["files"].append(dict(made["files"][0], name="own_KX771_cohort.csv"))
    d.first.save(update_fields=["plan"])
    words = ["cigarette smoking", "own_KX771_cohort"]
    assert async_to_sync(terms)(turn, words) == ["cigarette smoking"]


def test_the_rows_of_a_study_are_read_once_more_for_every_repeat(smokers):
    """Nothing about the comparison is taken from what the page sends."""
    d = smokers
    two = d.study("GSE900011", 114)
    card = d.propose(two, repeat=d.again)["groups"]
    version = LibraryVersion.objects.get(pk=two[0])
    assert version.origin["accession"] == "GSE900011"
    card["rules"]["shared"] = ["GSM114"]
    assert d.start_repeat(two, card).status_code == 409


def test_only_shared_samples_of_the_groups_make_them_too_small():
    """The start decides as the card did, so that nobody is sent back to groups that look right."""
    same = dict(numbers=["GSM1", "GSM2"], values=[], total=20)

    def plan(both):
        groups = [
            dict(name="smokers", samples=4, people=None, shared=both),
            dict(name="never smokers", samples=9, people=None, shared=0),
        ]
        return dict(grouping=dict(groups=groups, shared=2, rules=dict(shared=["GSM1", "GSM2"])))

    # Both are among those that the rules left out, such as people who stopped smoking.
    research_tasks.settled(plan(0), same)
    with pytest.raises(research_tasks.Refused) as refused:
        research_tasks.settled(plan(2), same)
    assert "too few for a repeat" in json.loads(refused.value.response.content)["error"]
    with pytest.raises(research_tasks.Refused):
        research_tasks.settled(plan(0), dict(same, numbers=["GSM1"]))


# Studies that a research task found


def listed(accession, **more):
    groups = [dict(name="current smokers", samples=30), dict(name="never smokers", samples=20)]
    study = dict(source=1, accession=accession, title="Airway cells", state="ready", samples=60)
    return {**study, "fit": "yes", "groups": groups, "why": "With age", "note": "", **more}


def test_a_report_lists_the_studies_that_a_step_found():
    studies = [
        listed("GSE1", fit="no"),
        listed("GSE2", fit="partly"),
        listed("GSE3"),
        listed("GSE4", first=True),
        listed("GSE5", state="failed"),
        listed("GSE6"),
    ]
    looked = SimpleNamespace(pk="t2", plan={"datasets": {"studies": studies}})
    other = SimpleNamespace(pk="t1", plan={})
    steps = [
        dict(id="s1", state="done", turn="t1"),
        dict(id="s2", state="done", turn="t2"),
        dict(id="s3", state="skipped"),
    ]
    files = [dict(name="own.csv"), dict(name="GSE6_values.csv.gz", study="GSE6")]
    found = research_tasks.public_studies(dict(steps=steps), {"t1": other, "t2": looked}, files)
    # Those that fit come first. The first data, what the task analysed itself and what can't be used
    # are left out.
    assert [(s["accession"], s["step"], s["turn"]) for s in found] == [
        ("GSE3", 2, "t2"),
        ("GSE2", 2, "t2"),
    ]
    line = dataset_fit.line(found[0])
    assert "GSE3" in line and "30" in line and "20" in line
