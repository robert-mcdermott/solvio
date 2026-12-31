import hashlib
import io
import json
import zipfile
from datetime import timedelta

import pytest
from django.utils import timezone

from solvio import code_chat, code_runs, reproduce
from solvio.catalog import routes
from solvio.models import CodeInput, CodeRun, LibraryFile, Turn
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

pytestmark = pytest.mark.django_db
CSV = b"arm,mean\nA,1.9571\nB,5.0\n"


@pytest.fixture
def bench(desk):  # noqa: F811
    d = desk

    def analysis(output=None, files=None, **k):
        turn = Turn.objects.get(pk=d.ask(requirements=[], **k).json()["id"])
        d.script = [program(), final("B exceeded A by 3.0.")]
        d.step()
        d.run(
            output or result(), files={"plot.png": png(), "t.csv": CSV} if files is None else files
        )
        d.step()
        turn.refresh_from_db()
        assert turn.status == "complete", turn.notice
        return turn

    def again(turn, **extra):
        body = dict(
            turn=str(turn.pk),
            thread=str(turn.thread_id),
            route="default",
            modelVersion=routes()["default"].fingerprint,
        )
        return d.client.post(
            "/api/code/reproduce", {**body, **extra}, content_type="application/json"
        )

    def finish(turn, output=None, **k):
        """Reproduce an answer and return the finished chat entry."""
        made = again(turn)
        assert made.status_code == 202, made.content
        d.step()
        job = d.run(output, **k)
        d.step()
        entry = Turn.objects.get(pk=made.json()["id"])
        return entry, entry.plan["generated"], job

    d.analysis, d.again, d.finish = analysis, again, finish
    return d


def checks(plan):
    return {c["name"]: c for c in plan["checks"]}


def test_a_result_is_reproduced_without_a_model(bench):
    d = bench
    turn = d.analysis()
    calls = len(d.sent)
    entry, plan, job = d.finish(turn, result(), files={"plot.png": png(), "t.csv": CSV})
    assert (entry.status, plan["label"], plan["passed"]) == ("complete", "Reproduced", True)
    assert len(d.sent) == calls and entry.usage == []
    # The same program read the same bytes.
    first = turn.code_runs.get()
    assert job["program"] == first.program
    assert entry.code_runs.get().plan["files"] == first.plan["files"]
    assert set(checks(plan)) == {
        "Estimates",
        "Rows and group sizes",
        "Tables",
        "Figures",
        "Analysis image",
    }
    assert plan["compared"] == [
        dict(name="Mean change, B minus A", first="3 (-1.2 to 7.2)", second="3 (-1.2 to 7.2)")
    ]
    assert entry.answer.startswith("**Reproduced.** Solvio ran the saved program of “Does change")
    assert "No model was used" in entry.answer
    # The first answer stays as it was, and its author is still named for the program.
    before = turn.plan
    turn.refresh_from_db()
    assert turn.plan == before
    listed = d.client.get(f"/api/code/analyses/{entry.pk}").json()["attempts"]
    assert [a["model"] for a in listed] == [turn.model]


def test_rounding_small_and_real_differences_are_told_apart(bench):
    d = bench
    turn = d.analysis()
    estimate = result()["estimates"][0]

    def with_value(**changes):
        return result(estimates=[{**estimate, **changes}])

    same = {"plot.png": png(), "t.csv": CSV}
    _, plan, _ = d.finish(turn, with_value(value=3.0000000001), files=same)
    assert plan["label"] == "Reproduced"
    entry, plan, _ = d.finish(turn, with_value(low=-1.25), files=same)
    assert plan["label"] == "Reproduced, with small differences" and plan["passed"]
    assert plan["compared"][0]["differs"] == "small difference"
    assert "**Estimates** · Small differences. 1 of 1 moved" in entry.answer
    entry, plan, _ = d.finish(turn, with_value(value=4.5), files=same)
    assert (entry.status, plan["label"], plan["passed"]) == ("complete", "Not reproduced", False)
    assert checks(plan)["Estimates"]["problems"] == [
        "Mean change, B minus A: 3 (-1.2 to 7.2) before, 4.5 (-1.2 to 7.2) now."
    ]
    _, plan, _ = d.finish(turn, with_value(p=0.03), files=same)
    assert plan["label"] == "Not reproduced"


def test_counts_tables_and_missing_files_are_compared(bench):
    d = bench
    turn = d.analysis()
    rows = [dict(file="trial.csv", read=5, used=3, excluded=[dict(reason="missing", n=2)])]
    changed = CSV.replace(b"5.0", b"6.0")
    _, plan, _ = d.finish(turn, result(rows=rows), files={"t.csv": changed})
    found = checks(plan)
    assert found["Rows and group sizes"]["problems"] == [
        "trial.csv: used 4 of 5 before, used 3 of 5 now."
    ]
    assert found["Tables"]["problems"] == ["t.csv: 1 of 6 entries differ."]
    assert found["Figures"]["problems"] == ["plot.png was not written this time."]
    # A last digit, or a figure drawn on another machine, is no difference in the result.
    close = CSV.replace(b"1.9571", b"1.95710000001")
    _, plan, _ = d.finish(turn, result(), files={"t.csv": close, "plot.png": png(5, 3)})
    assert plan["label"] == "Reproduced"
    assert checks(plan)["Figures"]["skipped"]
    assert "Compare by eye" in checks(plan)["Figures"]["note"]


def test_tables_of_another_shape():
    shift = reproduce.table_shift
    assert shift(b"a,b\n1,2\n", b"a,b\n1,2\n3,4\n") == (
        "it has another shape, with 1 rows before and 2 rows now.",
        0,
    )
    assert shift(b"a\n1\n", b"a\n1.001\n") == ("", 1)
    assert shift(b"a\nx\n", b"a\ny\n") == ("1 of 2 entries differ.", 0)
    assert "can’t be read" in shift(b"a\n1\n", b"\xff\xfe\n")[0]


def test_a_program_that_fails_this_time_is_not_reproduced(bench):
    d = bench
    turn = d.analysis()
    entry, plan, _ = d.finish(turn, reason="error", stderr="Traceback\nKeyError: 'arm'")
    assert (entry.status, plan["label"]) == ("complete", "Not reproduced")
    assert plan["checks"][0]["problems"] == ["The program stopped with an error. KeyError: 'arm'"]
    _, plan, _ = d.finish(turn, dict(status="cannot_answer", reason="No"))
    assert "gave no result" in checks(plan)["Estimates"]["problems"][0]


def test_another_image_is_named(bench):
    d = bench
    turn = d.analysis()
    run = turn.code_runs.get()
    run.plan["worker"]["image"] = "sha256:" + "d" * 64
    run.save(update_fields=["plan"])
    _, plan, _ = d.finish(turn, result(), files={"plot.png": png(), "t.csv": CSV})
    assert plan["label"] == "Reproduced" and checks(plan)["Analysis image"]["skipped"]


def test_files_removed_after_a_day_are_asked_for_and_must_be_the_same(bench):
    d = bench
    turn = d.analysis()
    CodeInput.objects.update(created=timezone.now() - timedelta(hours=30))
    code_runs.tidy(timezone.now())
    assert not CodeInput.objects.exists()
    asked = d.again(turn)
    assert asked.status_code == 200
    digest = hashlib.sha256(TABLE).hexdigest()
    missing = dict(name="trial.csv", size=len(TABLE), sha256=digest)
    assert asked.json() == {"missing": [missing]}
    d.upload("trial.csv", TABLE.replace(b"6.0", b"6.1"))
    refused = d.again(turn, attached=True)
    assert (
        refused.status_code == 409 and "isn’t the same file as trial.csv" in refused.json()["error"]
    )
    # Another name is fine. The contents decide.
    d.upload("renamed.csv", TABLE)
    assert d.again(turn, attached=True).status_code == 202
    d.step()
    assert d.run(result())["files"][0]["name"] == "trial.csv"
    # Asking for the file and refusing the wrong one left nothing in the chat.
    assert turn.thread.turns.count() == 2


def test_only_finished_answers_can_be_reproduced(bench):
    d = bench
    turn = d.analysis()
    entry, _, _ = d.finish(turn, result())
    assert d.again(entry).status_code == 409
    # A later question starts from the analysis and never from its reproduction.
    ids = dict(thread=str(turn.thread_id), files=[])
    assert d.ask(parent=str(entry.pk), **ids).status_code == 409
    assert d.client.get(f"/api/code/analyses/{entry.pk}/bundle.zip").status_code == 404
    assert d.again(turn, thread=str(entry.pk)).status_code == 404
    waiting = d.again(turn)
    assert waiting.status_code == 202 and d.again(turn).status_code == 409
    CodeRun.objects.all().delete()
    d.step()
    assert "removed" in Turn.objects.get(pk=waiting.json()["id"]).notice


def test_other_people_cannot_reproduce_a_result(bench, client):
    d = bench
    turn = d.analysis()
    client.force_login(d.pool.shared.owner)
    assert d.again(turn).status_code in (403, 404)


def test_the_download_has_a_notebook_with_the_saved_outputs(bench):
    d = bench
    turn = d.analysis()
    data = d.client.get(f"/api/code/analyses/{turn.pk}/bundle.zip").content
    packed = zipfile.ZipFile(io.BytesIO(data))
    assert json.loads(packed.read("saved_result.json")) == result()
    book = json.loads(packed.read("analysis.ipynb"))
    assert (book["nbformat"], book["metadata"]["kernelspec"]["name"]) == (4, "python3")
    source = [c["source"] for c in book["cells"]]
    assert source[0].startswith("# Does change differ by arm?") and turn.answer in source[0]
    assert "print('hello')" in source and hashlib.sha256(TABLE).hexdigest() in source[2]
    pictures = [o for c in book["cells"] for o in c.get("outputs", ()) if "data" in o]
    assert len(pictures) == 1 and "image/png" in pictures[0]["data"]
    readme = packed.read("README.md").decode()
    assert "analysis.ipynb" in readme and "--with pandas==" in readme


def test_project_files_come_back_from_the_library(bench, monkeypatch):
    d = bench
    turn = d.analysis()
    item = CodeInput.objects.get()
    library = LibraryFile.objects.create(owner=d.user, name="trial.csv")
    version = library.versions.create(
        number=1, uploader=d.user.pk, size=len(TABLE), sha256=item.sha256, store="s", suffix=".csv"
    )
    plan = turn.plan
    plan["generated"]["files"][0]["version"] = str(version.pk)
    turn.save(update_fields=["plan"])
    item.delete()
    monkeypatch.setattr(code_chat.storage, "read", lambda v: TABLE)
    assert d.again(turn).status_code == 202
    assert CodeInput.objects.get().sha256 == item.sha256
