"""Single-cell files: previews, which worker opens them, what a model is told, and people or cells."""

import json
from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from solvio import (
    code_cells,
    code_contract,
    code_files,
    code_runs,
    large_files,
    methods,
    research_tasks,
)
from solvio.models import CodeRun, ComputeAgent, LibraryFile, LibraryVersion, Turn
from tests.test_code_chat import desk, final, native_pool, program, result, shared  # noqa: F401
from tests.test_worker_files import bench, digest, given  # noqa: F401

pytestmark = pytest.mark.django_db
FILE = b"\x89HDF\r\n\x1a\n" + b"cells" * 400
ABOUT = dict(
    rows=600,
    columns=[
        dict(name="donor_id", type="text", blank=0, distinct=10),
        dict(name="disease", type="text", blank=0, distinct=2),
        dict(name="cell_type", type="text", blank=0, distinct=2),
    ],
    cells=dict(
        genes=300,
        gene_ids=["ENSG1"],
        symbols="feature_name",
        matrices=[dict(path="raw/X", kind="raw counts", genes=300, filled=9000)],
        counts="raw/X",
        loads=72000,
        maps=["X_umap"],
        results=[],
        patient="donor_id",
        patients=10,
        of_patient=["disease"],
        labels=dict(
            disease=[["asthma", 300, 5], ["normal", 300, 5]],
            cell_type=[["B cell", 250, 10], ["T cell", 350, 10]],
        ),
    ),
)


@pytest.fixture
def lung(bench, django_capture_on_commit_callbacks):  # noqa: F811
    """A worker that can open single-cell files, and one such file."""
    d = bench
    d.ready["HTTP_X_SOLVIO_CELLS"] = "1"
    ComputeAgent.objects.update(cells=True)

    def add(name="lung.h5ad", data=FILE, **more):
        with django_capture_on_commit_callbacks(execute=True):
            return d.save(name, data, **more)

    def look(file, method="get", client=None, **headers):
        path = f"/api/files/versions/{file['versions'][0]['id']}/preview"
        return getattr(client or d.client, method)(path, **headers)

    def tell(about=ABOUT):
        offer = d.fetch()
        asked = given(offer, "solvio_describe.json")
        found = {k: about for k in asked}
        d.finish(offer, {"files.json": json.dumps(found).encode()})
        return asked

    d.add, d.look, d.tell_about = add, look, tell
    return d


def test_a_new_file_is_described_at_once(lung):
    d = lung
    file = d.add()
    run = CodeRun.objects.get()
    assert run.turn is None and run.program == large_files.READER.read_text()
    assert d.look(file).json() == dict(kind="reading", stage="Waiting for a worker")
    # Asking again while a worker reads it starts nothing new.
    assert d.look(file, "post").json()["kind"] == "reading" and CodeRun.objects.count() == 1
    assert d.tell_about() == {digest(FILE): ["file.h5ad", "/files/" + digest(FILE)]}
    shown = d.look(file).json()
    assert shown["kind"] == "cells" and shown["rows"] == 600 and shown["genes"] == 300
    assert shown["columns"] == ["donor_id", "disease", "cell_type"]
    assert shown["patient"] == "donor_id" and shown["labels"]["disease"][0] == ["asthma", 300, 5]
    assert shown["fits"] and shown["memory"] == 8
    version = LibraryVersion.objects.get(file__name="lung.h5ad")
    assert version.columns == ["donor_id", "disease", "cell_type"]
    # The same contents are known, wherever they are saved.
    assert d.look(d.add("copy.h5ad")).json()["kind"] == "cells" and CodeRun.objects.count() == 1


def test_other_files_get_no_run(lung):
    lung.add("table.csv")
    lung.add("table.parquet")
    assert not CodeRun.objects.exists()


def test_a_file_from_before_is_read_when_someone_looks(lung):
    d = lung
    file = d.save("old.h5ad", FILE)
    assert d.look(file).json() == dict(kind="unread") and not CodeRun.objects.exists()
    assert d.look(file, "post").json()["kind"] == "reading"
    offer = d.fetch()
    assert d.look(file).json() == dict(kind="reading", stage="Reading the file on a worker")
    d.finish(offer, {"files.json": json.dumps({digest(FILE): ABOUT}).encode()})
    assert d.look(file).json()["kind"] == "cells"


def test_the_same_contents_under_another_name_are_read_again(lung):
    d = lung
    file = d.save("old.h5ad", FILE)
    LibraryVersion.objects.update(profile=dict(rows=3, columns=ABOUT["columns"]))
    assert d.look(file).json() == dict(kind="unread")
    assert d.look(file, "post").json()["kind"] == "reading"


def test_an_older_worker_keeps_the_file_without_a_preview(lung):
    d = lung
    del d.ready["HTTP_X_SOLVIO_CELLS"]
    d.pool.poll(**d.ready)
    assert not ComputeAgent.objects.get().cells
    file = d.add()
    assert not CodeRun.objects.exists()
    shown = d.look(file, "post").json()
    assert shown["kind"] is None and "update a worker" in shown["why"]
    refused = d.attach(file)
    assert refused.status_code == 409 and refused.json()["error"] == large_files.NO_CELLS
    assert d.client.get("/api/workspace").json()["generatedCode"]["cells"] == 0
    # It still answers questions about other files.
    assert d.attach(d.save()).status_code == 200


def test_a_job_waits_for_a_worker_that_can_open_the_file(lung):
    d = lung
    d.add()
    run = CodeRun.objects.get()
    agent = ComputeAgent.objects.get()
    images = [agent.code_image]
    assert large_files.suits(agent, run, images)
    agent.cells = False
    assert not large_files.suits(agent, run, images)


def test_a_damaged_file_is_named_and_can_be_tried_again(lung):
    d = lung
    file = d.add()
    d.tell_about(dict(unreadable="This isn’t a single-cell file."))
    shown = d.look(file).json()
    assert shown == dict(kind=None, why="This isn’t a single-cell file.", again=True)
    assert not LibraryVersion.objects.filter(profile__isnull=False).exists()
    assert d.look(file, "post").json()["kind"] == "reading" and CodeRun.objects.count() == 2


def test_a_worker_that_stops_is_named_too(lung):
    d = lung
    file = d.add()
    offer = d.fetch()
    d.pool.poll(offer["X-Solvio-Key"], "failed", b"", **d.ready)
    shown = d.look(file).json()
    assert shown["again"] and shown["why"].startswith("The worker couldn’t read the files.")


def test_questions_go_before_previews(lung):
    d = lung
    d.add()
    CodeRun.objects.update(created=timezone.now() - timedelta(minutes=5))
    turn = d.ask().json()["id"]
    d.script = [program("question")]
    d.step()
    offer = d.fetch()
    assert CodeRun.objects.get(state="running").turn_id is not None
    d.finish(offer, {})
    Turn.objects.filter(pk=turn).update(status="stopped")
    d.fetch()
    assert CodeRun.objects.get(state="running").turn_id is None


def test_only_people_who_can_open_the_file_see_it(lung):
    d = lung
    file = d.add()
    d.tell_about()
    assert d.look(file, client=Client()).status_code == 404
    assert d.look(file, "post", **d.in_lab).status_code == 404


def test_deleting_the_file_ends_its_preview(lung):
    d = lung
    d.add()
    LibraryFile.objects.update(deleted=timezone.now())
    d.pool.poll(**d.ready)
    run = CodeRun.objects.get()
    assert run.state == "failed" and run.note == large_files.DELETED


def test_finished_previews_are_removed_after_a_day(lung):
    d = lung
    file = d.add()
    d.tell_about()
    code_runs.tidy(timezone.now() + timedelta(hours=1))
    assert CodeRun.objects.count() == 1
    code_runs.tidy(timezone.now() + timedelta(hours=25))
    assert not CodeRun.objects.exists() and d.look(file).json()["kind"] == "cells"


def answer(groups, **changes):
    estimate = dict(name="Share of B cells", value=-20, low=-30, high=-10, p=0.001, null=0)
    rows = [dict(file="lung.h5ad", read=600, used=600, excluded=[])]
    return result(**{**dict(rows=rows, groups=groups, estimates=[estimate], files=[]), **changes})


def people(n=5, **more):
    return [
        dict(label=v, file="lung.h5ad", where=dict(disease=v), each="donor_id", n=n, **more)
        for v in ("asthma", "normal")
    ]


CELLS = [
    dict(label=v, file="lung.h5ad", where=dict(disease=v), n=300) for v in ("asthma", "normal")
]


def counts(groups, right=None):
    found = [
        dict(where=g["where"], each=g.get("each", ""), least=1, alike=right or g["n"],
             exact=right or g["n"])
        for g in groups
    ]  # fmt: skip
    return {code_files.COUNTS: json.dumps({"lung.h5ad": found}).encode()}


def asked(d, script, *outputs, language="r"):
    """Ask about the file and let the worker answer each program."""
    file = d.add()
    d.tell_about()
    item = d.attach(file).json()
    turn = Turn.objects.get(pk=d.ask(files=[item["id"]], language=language).json()["id"])
    d.script = script
    for groups, right in outputs:
        d.step()
        d.finish(
            d.fetch(), {"result.json": json.dumps(answer(groups)).encode(), **counts(groups, right)}
        )
    d.step()
    turn.refresh_from_db()
    return turn, turn.plan["generated"]


def test_a_model_learns_what_the_file_holds_and_people_are_counted(lung):
    d = lung
    turn, plan = asked(d, [program("one"), final("B cells were fewer.")], (people(), None))
    told = d.sent[0][0]
    # R can't open the file, so the program is in Python whatever was chosen.
    assert (
        plan["language"] == "python" and methods.CELLS in told and "R can’t open the file" in told
    )
    assert '"cell_type": [["B cell", 250, 10], ["T cell", 350, 10]]' in told
    assert "one value for each donor_id" in told and "read_h5ad" in told and "loads" not in told
    assert "Large files" not in told
    assert turn.status == "complete" and plan["passed"], plan["checks"]
    checks = {c["name"]: c for c in plan["checks"]}
    assert checks[code_cells.NAME]["note"] == code_cells.CONFIRMED
    assert not checks["Group sizes match the file"]["problems"]


def test_a_wrong_number_of_people_is_noticed(lung):
    d = lung
    _, plan = asked(d, [program("one"), program("two"), final("B cells were fewer.")],
                    (people(6), 5), (people(), None))  # fmt: skip
    assert "has 6. lung.h5ad has 5 different values of donor_id" in d.sent[1][2]
    assert plan["passed"]


def test_comparing_cells_is_questioned_once_and_then_said(lung):
    d = lung
    _, plan = asked(d, [program("one"), final("B cells were fewer.")], (CELLS, None))
    assert "treat the cells of one donor_id as independent" in d.sent[1][2]
    check = next(c for c in plan["checks"] if c["name"] == code_cells.NAME)
    assert "10 values of donor_id" in check["warning"] and not check["problems"]


def judged(groups, text="", patient="donor_id", estimate=None, **about):
    cells = {**ABOUT["cells"], "patient": patient, **about}
    files = [dict(name="lung.h5ad", cells=cells)]
    changes = dict(estimates=[estimate]) if estimate else {}
    found = code_contract.Result.model_validate(answer(groups, **changes))
    return code_cells.check(text, found, files)


def test_when_cells_may_be_compared():
    kinds = [dict(label="B", file="lung.h5ad", where=dict(cell_type="B cell"), n=250)]
    # Cell types within the same people, and numbers without a test.
    assert judged(kinds) is None
    assert judged(CELLS, estimate=dict(name="Cells", value=300)) is None
    assert "warning" in judged(CELLS)
    # A treatment that differs within people is no cell type.
    dose = [dict(label="a", file="lung.h5ad", where=dict(dose="high"), n=9)]
    assert "warning" in judged(dose)
    # Groups that no column defines: look at what the program reads.
    free = [dict(label="a", file="lung.h5ad", where={}, n=9)]
    assert "warning" in judged(free, "obs['disease']")
    assert judged(free, "obs.groupby('donor_id')['disease']") is None
    alone = judged(CELLS, patient="", patients=0, of_patient=[])
    assert "The file names no donors" in alone["warning"]


def test_a_small_table_can_count_people_too():
    table = b"who,arm,x\n" + b"".join(
        b"p%d,%s,1\n" % (i % 6, b"AB"[i % 2 : i % 2 + 1]) for i in range(24)
    )
    table += b",A,1\nNA,A,1\n"

    def problems(**group):
        base = dict(label="g", file="t.csv", where=dict(arm="A"), each="who")
        rows = [dict(file="t.csv", read=26, used=26, excluded=[])]
        found = answer([base | group], rows=rows)
        return code_contract.check_groups(
            code_contract.Result.model_validate(found), {"t.csv": table}
        )

    assert problems(n=3) == [] and problems(n=3, least=4) == []
    assert "3 different values of who where arm is A" in problems(n=12)[0]
    assert "with at least 5 rows" in problems(n=3, least=5)[0] or problems(n=3, least=5)
    assert "does not have" in problems(n=3, each="nobody")[0]


def test_a_question_can_ask_for_both_cells_and_donors():
    donors = [dict(g, label=g["label"] + ", donors", each="donor_id", n=5) for g in CELLS]
    assert judged(donors)["note"] == code_cells.CONFIRMED
    note = judged(donors + CELLS)["note"]
    assert f"Some groups count cells: {CELLS[0]['label']}, {CELLS[1]['label']}." in note
    assert "warning" not in judged(donors + CELLS)
    # The number of cells of one type says nothing about a comparison of donors.
    kinds = [dict(label="B", file="lung.h5ad", where=dict(cell_type="B cell"), n=250)]
    assert judged(donors + kinds)["note"] == code_cells.CONFIRMED


def test_the_second_program_learns_the_fewest_cells_of_a_donor():
    def told(groups):
        found = code_contract.Result.model_validate(answer(groups))
        return code_cells.second(found, [ABOUT])

    assert told(people() + CELLS) == code_cells.SECOND
    kind = [dict(g, where=dict(g["where"], cell_type="B cell"), least=10, n=4) for g in people()]
    text = told(kind + people())
    assert (
        text.endswith("in a comparison of genes: cell_type “B cell”: 10.") and "asthma" not in text
    )


def test_a_result_that_is_too_certain_for_its_donors_is_questioned():
    """A model of numbers of cells can name donors as its groups and still count cells."""

    def seen(**estimate):
        return judged(people(), estimate=dict(name="Share of B cells", null=0, **estimate))

    sound = dict(value=-12.7, low=-20.9, high=-4.5, p=0.003)
    assert seen(**sound)["note"] == code_cells.CONFIRMED
    assert "10 donors allow" in seen(value=-0.13, low=-0.14, high=-0.12, p=1e-107)["warning"]
    assert "10 donors allow" in seen(value=-0.13, low=-0.131, high=-0.129)["warning"]
    # Tests of many genes learn from the other genes how much donors vary.
    assert "warning" not in seen(value=-8.7, low=-9.2, high=-8.2, p=1e-33, how="edgeR.")
    found = code_contract.Result.model_validate(
        answer(people(), estimates=[dict(name="Share", value=1.0, null=0, p=1e-60)])
    )
    assert "one value for each donor" in code_cells.advice("", found, [ABOUT | {"name": "l"}])[0]


def test_the_planner_knows_the_methods_for_cells():
    single = [dict(name="lung.h5ad", mounted=True)]
    rules = research_tasks.cells_rules(single)["rules_for_single_cells"]
    assert "one value for each donor" in rules
    assert not research_tasks.cells_rules([dict(name="trial.csv")])
