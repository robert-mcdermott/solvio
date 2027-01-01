import asyncio
import base64
import gzip
import hashlib
import io
import json
import struct
import zipfile
import zlib
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from solvio import code_chat, code_contract, code_runs, worker
from solvio.catalog import routes
from solvio.meter import Meter
from solvio.models import (
    CodeInput,
    CodeRun,
    ComputeAgent,
    Conversation,
    Lab,
    LabBudget,
    LabUsage,
    LibraryFile,
    Membership,
    Turn,
)
from solvio.outbound import before_inference
from solvio.providers import (
    IncompleteResponse,
    LostConnection,
    ProviderError,
    Rejected,
    Unreachable,
)
from tests.test_lab_compute import native_pool, shared  # noqa: F401

pytestmark = pytest.mark.django_db
IMAGE = "sha256:" + "c" * 64
TABLE = b"arm,change,sex\nA,1.4142,F\nA,2.5,M\nB,4.0,F\nB,6.0,M\nB,,F\n"
FENCE = "```"


def png(width=4, height=3):
    def chunk(kind, data):
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    head = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = zlib.compress(b"".join(b"\0" + b"\0" * width for _ in range(height)))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", rows) + chunk(b"IEND", b"")


def result(**changes):
    base = dict(
        status="answered",
        method="Welch two-sample t-test",
        rows=[
            dict(file="trial.csv", read=5, used=4, excluded=[dict(reason="missing change", n=1)])
        ],
        estimates=[
            dict(
                name="Mean change, B minus A",
                value=3.0,
                low=-1.2,
                high=7.2,
                p=0.0871,
                null=0,
                statistic=dict(name="t", value=2.68),
            ),
        ],
        groups=[
            dict(label="arm A", file="trial.csv", where=dict(arm="A"), n=2),
            dict(label="arm B", file="trial.csv", where=dict(arm="B"), n=2),
        ],
        requirements=[dict(asked="Mann-Whitney", done=True, how="also ran the rank test")],
        assumptions=["rows are independent"],
        files=[dict(path="plot.png", caption="Change by arm")],
    )
    return {**base, **changes}


def program(text="print('hello')", tag="python"):
    return f"{FENCE}{tag}\n{text}\n{FENCE}"


def final(text):
    return f"{FENCE}json\n{json.dumps(dict(answer=text))}\n{FENCE}"


@pytest.fixture
def desk(native_pool, client, monkeypatch, settings):  # noqa: F811
    p = native_pool
    policy = json.loads(p.cfg.read_text())
    policy.update(code_images=[IMAGE], code_workspaces=["users", f"lab:{p.shared.lab.pk}"])
    p.cfg.write_text(json.dumps(policy))
    ready = dict(HTTP_X_SOLVIO_PARTS="1", HTTP_X_SOLVIO_CODE=IMAGE)
    d = SimpleNamespace(
        pool=p, policy=policy, client=client, script=[], sent=[], stages=[], ready=ready
    )
    # Figures sent with each call, and whether the model can see them.
    d.images, d.sees = [], False
    d.user, d.lab = p.shared.editor, p.shared.lab
    # This worker ran generated code a few minutes ago.
    ComputeAgent.objects.update(code_image=IMAGE, seen=timezone.now() - timedelta(minutes=5))
    d.lab.policy = {"default": dict(fingerprint=routes()["default"].fingerprint, levels=[])}
    d.lab.save(update_fields=["policy"])

    async def generate(system, messages, **options):
        d.sent.append([m["content"] for m in messages])
        d.images.append([data for m in messages for data in m.get("images", ())])
        assert system == code_chat.PROMPT
        d.stages.append(options["stage"])
        # Reserve and record each call as the real one does.
        await before_inference(options["stage"])
        meter = Meter(options["route"], options["stage"])
        item = d.script.pop(0)
        if isinstance(item, Exception):
            raise item
        for i in range(0, len(item), 40):
            yield item[i : i + 40]
        meter.report(1000, 100)

    async def sees(route):
        assert route.id == "default"
        return d.sees

    monkeypatch.setattr(code_chat, "generate", generate)
    monkeypatch.setattr(code_chat, "sees", sees)

    def upload(name="trial.csv", data=TABLE, **headers):
        return client.post("/api/code/inputs", {"file": SimpleUploadedFile(name, data)}, **headers)

    def ask(question="Does change differ by arm? Use Mann-Whitney", files=None, headers=None, **k):
        ids = files if files is not None else [upload(**(headers or {})).json()["id"]]
        route = routes()["default"]
        body = dict(question=question, route="default", modelVersion=route.fingerprint, files=ids)
        return client.post(
            "/api/code/analyses",
            {**body, "requirements": ["Mann-Whitney"], "check": False, **k},
            content_type="application/json",
            **(headers or {}),
        )

    def step():
        """One pass of the research worker."""
        turn = async_to_sync(worker.claim)()
        if turn:
            async_to_sync(worker.execute)(turn)
        return turn

    def run(output=None, *, reason="ok", stdout="", stderr="", files=()):
        """One complete visit from a remote worker."""
        offer = p.poll(**ready)
        assert offer["X-Solvio-Action"] == "part", offer["X-Solvio-Action"]
        job = json.loads(gzip.decompress(offer.content))
        written = {"result.json": json.dumps(output).encode()} if output is not None else {}
        written.update(files)
        data = dict(
            request=offer["X-Solvio-Checksum"],
            run=job["key"],
            exit=0 if reason == "ok" else 1,
            reason=reason,
            seconds=2.0,
            stdout=stdout,
            stderr=stderr,
            files=[
                dict(
                    name=n,
                    size=len(b),
                    sha256=hashlib.sha256(b).hexdigest(),
                    data=base64.b64encode(b).decode(),
                )
                for n, b in written.items()
            ],
            rejected=[],
        )
        done = p.poll(offer["X-Solvio-Key"], "complete", json.dumps(data).encode(), **ready)
        assert done["X-Solvio-Action"] == "ack"
        return job

    d.upload, d.ask, d.step, d.run = upload, ask, step, run
    return d


def test_a_question_is_answered_with_checked_generated_code(desk):
    d = desk
    seen = d.upload().json()
    assert (seen["rows"], [c["type"] for c in seen["columns"]]) == (5, ["text", "number", "text"])
    assert seen["columns"][1]["blank"] == 1 and "1.4142" not in json.dumps(seen)
    accepted = d.ask(files=[seen["id"]])
    assert accepted.status_code == 202 and accepted["Cache-Control"] == "no-store"
    d.script = [program(), final("B exceeded A by 3.0 (95% interval −1.2 to 7.2, p = 0.087).")]
    d.step()
    turn = Turn.objects.get(pk=accepted.json()["id"])
    assert (turn.status, turn.stage) == ("running", "Waiting for a worker")
    # Nothing holds the question while its program is queued or running.
    assert d.step() is None
    first = d.sent[0][0]
    assert '"must_cover": ["Mann-Whitney"]' in first and "in/trial.csv" in first
    assert "1.4142" not in first and "pandas" in first
    job = d.run(result(), stdout="n=4", files={"plot.png": png(), "table.csv": b"a,b\n1,2\n"})
    assert (
        base64.b64decode(job["files"][0]["data"]) == TABLE and job["program"] == "print('hello')\n"
    )
    turn.refresh_from_db()
    assert turn.started is None
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert turn.status == "complete" and turn.unread_since
    assert plan["passed"] and plan["label"] == "Generated code · partly checked"
    assert plan["prose"].startswith("B exceeded A") and plan["runs"] == 1
    assert [o["kind"] for o in plan["outputs"]] == ["figure", "table"]
    assert (plan["outputs"][0]["width"], plan["outputs"][0]["caption"]) == (4, "Change by arm")
    # Every reader of the text sees the label first.
    assert turn.answer.startswith(
        f"**Generated code · partly checked.** {turn.model} wrote this program for the question."
    )
    listed = d.client.get(f"/api/code/analyses/{turn.pk}").json()["attempts"]
    assert [a["model"] for a in listed] == [turn.model]
    assert "used 4 of 5. Excluded 1 (missing change)." in turn.answer
    assert "**Group sizes** · arm A 2, arm B 2." in turn.answer
    assert "cannot see a number with the wrong label" in d.sent[1][2]
    assert "**Figures, shown in the original chat** · Change by arm" in turn.answer
    assert [c["stage"] for c in turn.usage] == ["code1", "code2"] and "n=4" in d.sent[1][2]
    CodeRun.objects.get(state="complete")


def figure_check(turn):
    turn.refresh_from_db()
    checks = turn.plan["generated"].get("checks", [])
    return next((c for c in checks if c["name"] == code_chat.FIGURES), None)


def test_the_model_looks_at_its_figures_and_can_redraw_them(desk):
    d = desk
    d.sees = True
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program("first"), program("redrawn"), final("B exceeded A by 3.0.")]
    d.step()
    d.run(result(), files={"plot.png": png(), "extra.png": png(5, 5)})
    d.step()
    # The main figure goes first. The text says which is which and what to look for.
    assert d.images == [[], [png(), png(5, 5)]]
    assert "this run saved: plot.png, extra.png." in d.sent[1][2]
    assert "Take no numbers from an image" in d.sent[1][2]
    d.run(result(), files={"plot.png": png(9, 9)})
    d.step()
    # Only the figures of the latest run are shown again.
    assert d.images[2] == [png(9, 9)]
    assert figure_check(turn)["note"] == "1 figure, before it answered."
    assert turn.status == "complete" and turn.plan["generated"]["passed"]
    assert "**Also checked** · The model looked at its figures." in turn.answer
    # The images themselves are not kept with the question.
    assert "images" not in json.dumps(turn.plan)


def test_figures_stay_back_when_the_model_cannot_see(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    d.run(result(), files={"plot.png": png()})
    d.step()
    assert d.images == [[], []] and "images above" not in d.sent[1][2]
    found = figure_check(turn)
    assert found["skipped"] and found["note"] == "This model can’t see images."
    assert turn.plan["generated"]["passed"]


def test_a_result_without_figures_says_nothing_about_them(desk):
    d = desk
    d.sees = True
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    d.run(result(files=[]), files={"table.csv": b"a,b\n1,2\n"})
    d.step()
    assert d.images == [[], []] and figure_check(turn) is None and turn.status == "complete"


def test_large_and_surplus_figures_are_left_out(desk, monkeypatch):
    d = desk
    d.sees = True
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    more = {f"f{i}.png": png(4, 4 + i) for i in range(4)}
    d.run(result(), files={"plot.png": png(9000, 1), **more})
    d.step()
    assert d.images[1] == list(more.values())
    assert figure_check(turn)["note"] == "4 of 5 figures, before it answered."


def test_an_oversized_figure_alone_is_not_sent(desk, monkeypatch):
    d = desk
    d.sees = True
    monkeypatch.setattr(code_chat, "MAX_IMAGE", 10)
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    d.run(result(), files={"plot.png": png()})
    d.step()
    assert d.images[1] == [] and figure_check(turn)["note"] == "They are too large to send."


def test_refused_images_do_not_cost_the_answer(desk):
    d = desk
    d.sees = True
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program(), Rejected("No images."), final("B exceeded A by 3.0.")]
    d.step()
    d.run(result(), files={"plot.png": png()})
    d.step()
    assert [len(i) for i in d.images] == [0, 1, 0] and "images above" not in d.sent[2][2]
    assert figure_check(turn)["note"] == "The provider didn’t accept the images."
    assert turn.status == "complete"


def test_a_refused_request_without_images_still_fails(desk):
    d = desk
    d.sees = True
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [Rejected("Too long.")]
    d.step()
    turn.refresh_from_db()
    assert (turn.status, turn.notice) == ("failed", "Too long.")


def test_errors_and_failed_checks_go_back_to_the_model(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    wrong = result(
        rows=[dict(file="trial.csv", read=9, used=4)],
        estimates=[
            dict(name="B minus A", value=-3, null=0, statistic=dict(name="t value", value=2.68))
        ],
        requirements=[dict(asked="compare arms", done=True, how="t-test")],
    )
    d.script = [
        program("bad"),
        program("import pandas"),
        program("better"),
        final("B exceeded A by 3."),
    ]
    d.step()
    d.run(reason="error", stderr="Traceback\nKeyError: 'arms'")
    d.step()
    assert "KeyError: 'arms'" in d.sent[1][2] and '"runs_left": 3' in d.sent[1][2]
    assert "bad" in d.sent[1][1]
    d.run(wrong)
    d.step()
    told = d.sent[2][2]
    for part in ("It has 5", "is not 9 read", "opposite directions", "“Mann-Whitney”", "plot.png"):
        assert part in told
    assert "KeyError" in told and "trial.csv" in told
    d.run(result(), files={"plot.png": png()})
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete" and turn.plan["generated"]["runs"] == 3
    steps = [s["text"] for s in turn.plan["generated"]["steps"]]
    assert steps == [
        "The program stopped with an error",
        "Checks found 6 problems",
        "Checks passed",
    ]
    listed = d.client.get(f"/api/code/analyses/{turn.pk}").json()["attempts"]
    assert [a["program"].strip() for a in listed] == ["bad", "import pandas", "better"]
    assert (
        listed[0]["stderr"].endswith("'arms'")
        and listed[1]["problems"]
        and not listed[2]["problems"]
    )


def test_long_group_labels_get_a_line_each(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program(), final("There are two clusters.")]
    d.step()
    named = [dict(label="Cluster 1: high CD4, CD3", n=2), dict(label="Cluster 2: low CD4", n=2)]
    d.run(result(groups=named), files={"plot.png": png()})
    d.step()
    turn.refresh_from_db()
    listed = "**Group sizes**\n\n- Cluster 1: high CD4, CD3 (2)\n- Cluster 2: low CD4 (2)"
    assert turn.status == "complete" and listed in turn.answer


def test_how_a_sheet_was_read_reaches_the_model_and_the_answer(desk):
    d = desk
    notes = ["Sheet “Visits” of trial.xlsx · 5 rows.", "2 rows above  the names\nwere left out."]
    sheet = SimpleUploadedFile("trial_Visits.csv", TABLE)
    form = dict(file=sheet, notes=json.dumps([*notes, 7, " "]))
    seen = d.client.post("/api/code/inputs", form).json()
    clean = [notes[0], "2 rows above the names were left out."]
    assert seen["notes"] == clean
    turn = Turn.objects.get(pk=d.ask(files=[seen["id"]]).json()["id"])
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    assert json.dumps(clean, ensure_ascii=False) in d.sent[0][0]
    name = turn.plan["generated"]["files"][0]["name"]
    d.run(
        result(
            rows=[result()["rows"][0] | dict(file=name)],
            groups=[g | dict(file=name) for g in result()["groups"]],
        ),
        files={"plot.png": png()},
    )
    d.step()
    turn.refresh_from_db()
    assert f"**Read from Excel** · {name}: {' '.join(clean)}" in turn.answer
    packed = d.client.get(f"/api/code/analyses/{turn.pk}/bundle.zip").content
    readme = zipfile.ZipFile(io.BytesIO(packed)).read("README.md").decode()
    assert "\n  - " + clean[1] in readme
    # Anything else in the field is ignored, and a plain table has no notes.
    for odd in ("not json", '{"a": 1}', "[]"):
        form = dict(file=SimpleUploadedFile("trial.csv", TABLE), notes=odd)
        assert "notes" not in d.client.post("/api/code/inputs", form).json()


def test_notes_about_a_sheet_never_break_an_answer(desk):
    # Half of a character can't be stored, and neither can a list without an end.
    for notes, kept in (
        (json.dumps(["Percentages in “group \ud835"]), ["Percentages in “group"]),
        ("[" * 100_000, None),
        (json.dumps([f"Note {n}." for n in range(40)]), [f"Note {n}." for n in range(24)]),
    ):
        form = dict(file=SimpleUploadedFile("trial.csv", TABLE), notes=notes)
        seen = desk.client.post("/api/code/inputs", form)
        assert seen.status_code == 200, seen.content
        assert seen.json().get("notes") == kept


def test_a_shuffle_column_the_program_made_is_advice_and_not_a_failure(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    named = result()
    named["estimates"][0]["shuffle"] = ["is_population"]
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    d.run(named, files={"plot.png": png()})
    d.step()
    # The model is told what to name instead, and may answer all the same.
    told = d.sent[1][2]
    assert "shuffle names “is_population”, which is not a column of the file" in told
    assert "The result needs one more thing" in told
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert turn.status == "complete" and plan["passed"] and "checks failed" not in turn.answer
    assert not [c for c in plan["checks"] if c["problems"]]


def test_a_result_that_still_fails_its_checks_says_so_first(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    wrong = result(rows=[dict(file="trial.csv", read=7, used=7)], files=[])
    d.script = [program(str(i)) for i in range(4)] + [program("one more"), final("B was higher.")]
    for _ in range(4):
        d.step()
        d.run(wrong)
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete" and CodeRun.objects.count() == 4
    assert turn.plan["generated"]["passed"] is False
    assert turn.answer.startswith("**Generated code · checks failed.**")
    assert turn.answer.index("Failed checks") < turn.answer.index("B was higher")


def test_a_program_that_never_works_ends_without_a_number(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program(str(i)) for i in range(4)]
    for _ in range(4):
        d.step()
        d.run(reason="timeout")
    d.step()
    turn.refresh_from_db()
    assert turn.status == "failed" and "after 4 attempts" in turn.notice and not turn.answer
    assert not d.script and turn.plan["generated"]["run"]


def test_the_model_can_decline(desk):
    d = desk
    first = Turn.objects.get(pk=d.ask("Compare smokers").json()["id"])
    d.script = [f"{FENCE}json\n" + '{"cannot_answer": "No smoking column."}' + f"\n{FENCE}"]
    d.step()
    first.refresh_from_db()
    assert first.status == "complete" and not CodeRun.objects.exists()
    assert first.answer == "**These files can’t answer the question.** No smoking column."
    second = Turn.objects.get(pk=d.ask("Is it unusual?").json()["id"])
    d.script = [program()]
    d.step()
    d.run(dict(status="cannot_answer", reason="Only one participant."))
    # The program may only have looked at the file, so the model confirms before anyone reads it.
    d.script = [f"{FENCE}json\n" + '{"cannot_answer": "One participant."}' + f"\n{FENCE}"]
    d.step()
    second.refresh_from_db()
    assert d.sent[-1][-1].endswith(code_chat.CONFIRM)
    assert second.plan["generated"]["declined"] == "One participant."


def test_a_first_look_is_not_a_refusal(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program()]
    d.step()
    d.run(dict(status="cannot_answer", reason="Inspection run only."))
    d.script = [program()]
    d.step()
    turn.refresh_from_db()
    assert turn.status == "running" and CodeRun.objects.count() == 2
    d.run(result(), files={"plot.png": png()})
    d.script = [final("No clear difference was found.")]
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete" and turn.plan["generated"]["passed"]


def test_a_model_that_runs_out_of_room_gets_one_more_chance(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [IncompleteResponse("The model reached its output limit."), program()]
    d.step()
    turn.refresh_from_db()
    assert turn.stage == "Waiting for a worker" and d.sent[1][2] == code_chat.LONG
    Turn.objects.all().delete()
    code_runs.sweep()
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [IncompleteResponse("limit"), IncompleteResponse("limit")]
    d.step()
    turn.refresh_from_db()
    assert turn.status == "failed" and "without finishing" in turn.notice


def test_prose_cannot_add_a_number(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [
        program(),
        final("B was 42% higher."),
        final("B was 41% higher."),
        final("B exceeded A by 3.0. That is a 42% rise. The interval includes no difference."),
    ]
    d.step()
    d.run(result(), files={"plot.png": png()})
    d.step()
    turn.refresh_from_db()
    assert "42%" in d.sent[2][4] and "not in result.json" in d.sent[2][4]
    plan = turn.plan["generated"]
    assert plan["prose"] == "B exceeded A by 3.0. The interval includes no difference."
    assert plan["removed"] == 1 and "42" not in turn.answer
    assert d.stages == ["code1", "code2", "code3", "code4"]


def test_an_answer_that_loses_its_finding_is_not_shown():
    parsed = code_contract.Result.model_validate(result())
    text = "B was 42% higher. The interval still allows no difference."
    assert code_contract.without_strays(text, parsed) == ("", 2)


def test_a_table_read_sideways_fails_its_checks(desk):
    # Counts of women and men, reported as counts of the two arms.
    d = desk
    data = b"arm,sex\n" + b"control,F\n" * 33 + b"control,M\n" * 33
    data += b"treatment,F\n" * 31 + b"treatment,M\n" * 23
    turn = Turn.objects.get(
        pk=d.ask(files=[d.upload("arms.csv", data).json()["id"]], requirements=[]).json()["id"]
    )

    def arms(control, treatment):
        return result(
            rows=[dict(file="arms.csv", read=120, used=120, excluded=[dict(reason="none", n=0)])],
            groups=[
                dict(label=name, where=dict(arm=name), n=n)
                for name, n in (("control", control), ("treatment", treatment))
            ],
            files=[],
        )

    d.script = [program("sideways()"), program("fixed()"), final("B exceeded A by 3.0.")]
    d.step()
    d.run(arms(64, 56))
    d.step()
    assert "“control” has 64 rows. arms.csv has 66 where arm is control" in d.sent[1][2]
    d.run(arms(66, 54))
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert plan["passed"] and [s["text"] for s in plan["steps"]][0] == "Checks found 2 problems"
    assert plan["result"]["rows"][0]["excluded"] == []
    listed = d.client.get(f"/api/code/analyses/{turn.pk}").json()["attempts"]
    assert "64 rows" in listed[0]["problems"][0] and not listed[1]["problems"]


def test_groups_are_counted_in_the_file():
    data = b"arm,sex,dose\nA,F,1.0\nA,M,1\nB,F,2\n"
    base = dict(rows=[dict(file="in/t.csv", read=3, used=3)], estimates=[dict(name="x", value=1)])

    def problems(*groups, **extra):
        parsed = code_contract.Result.model_validate(
            dict(status="answered", groups=list(groups), **{**base, **extra})
        )
        return code_contract.check_groups(parsed, {"t.csv": data})

    fine = [
        dict(label="A", where=dict(arm="a"), n=2),
        dict(label="women on A", file="in/t.csv", where=dict(arm="A", sex="F"), n=1),
        dict(label="dose 1", where=dict(dose=1), n=2),
        dict(label="over 60", n=1),
    ]
    assert problems(*fine) == []
    assert "add the missing conditions" in problems(dict(label="A", where=dict(arm="A"), n=1))[0]
    kept = [dict(file="t.csv", read=3, used=2, excluded=[dict(reason="blank", n=1)])]
    assert problems(dict(label="A", where=dict(arm="A"), n=1), rows=kept) == []
    assert "does not have" in problems(dict(label="A", where=dict(group="A"), n=1))[0]
    assert "own values" in problems(dict(label="A", where=dict(arm="drug"), n=1))[0]
    assert (
        "names no input file"
        in problems(dict(label="A", file="u.csv", where=dict(arm="A"), n=2))[0]
    )
    assert "groups is empty" in problems(estimates=[dict(name="x", value=1, null=0)])[0]


def test_a_part_of_a_confirmed_group_is_counted_in_the_table_that_divides_it():
    files = {
        "groups.csv": b"sample,group\na,tumors\nb,tumors\nc,tumors\n",
        "s_samples.csv": b"sample,BAP1,months\na,yes,5\nb,yes,\nc,no,7\nd,,9\n",
    }

    def problems(**group):
        rows = [dict(file="groups.csv", read=3, used=2, excluded=[dict(reason="blank", n=1)])]
        rows += [dict(file="s_samples.csv", read=4, used=2, excluded=[dict(reason="blank", n=2)])]
        parsed = code_contract.Result.model_validate(
            dict(
                status="answered",
                rows=rows,
                estimates=[dict(name="x", value=1)],
                groups=[dict(label="mutated", n=1, **group)],
            )
        )
        return code_contract.check_groups(parsed, files)

    whole = dict(file="groups.csv", where=dict(group="tumors"))
    assert "give in file the table with the column that divides it" in problems(**whole)[0]
    told = problems(**whole, without_blanks_in=["months"])[0]
    assert "s_samples.csv has it. Give that file" in told
    assert problems(file="s_samples.csv", where=dict(BAP1="yes")) == []


def test_a_confirmed_group_can_be_counted_in_people():
    """Two polyps of one person are two rows, and the program compares people."""
    data = b"sample,group,person\n1,adenoma,a\n2,adenoma,a\n3,adenoma,b\n4,serrated,c\n"

    def problems(n, name="groups.csv"):
        group = dict(label="adenoma", n=n, file=name, where=dict(group="adenoma"))
        parsed = code_contract.Result.model_validate(
            dict(
                status="answered",
                rows=[dict(file=name, read=4, used=4)],
                estimates=[dict(name="x", value=1)],
                groups=[group],
            )
        )
        return code_contract.check_groups(parsed, {name: data})

    assert problems(3) == problems(2) == []
    # The condition has to stay, because every confirmed group must be listed.
    (told,) = problems(1)
    assert 'keep where and add each="person"' in told and "leave where empty" not in told
    assert "leave where empty" in problems(2, "mine.csv")[0]


def test_an_extra_part_of_the_people_needs_no_condition():
    data = b"group,person\nill,a\nill,b\nwell,c\nwell,a\n"

    def problems(*groups):
        parsed = code_contract.Result.model_validate(
            dict(
                status="answered",
                rows=[dict(file="t.csv", read=4, used=4)],
                estimates=[dict(name="x", value=1)],
                groups=[dict(each="person", **g) for g in groups],
            )
        )
        return code_contract.check_groups(parsed, {"t.csv": data})

    ill, part = dict(label="ill", where=dict(group="ill"), n=2), dict(label="ill, not in both", n=1)
    assert problems(ill, part) == []
    assert len(problems(part)) == 1 and len(problems(ill, part | dict(n=4))) == 1


def recount(*groups, estimates=(), rows=None, data=None):
    """What the check says about groups of a file where two outcomes have different blanks."""
    data = data or (
        b"arm,sex,pump_24h,pump_48h,dose level,note\n"
        b"A,F,1,,1,x\nA,M,2,5,1,\nA,M,NA,6,2,\nA,F,4,,,\nB,F,5,7,1,\nB,M,,8,2,\nB,M,7,9,2,\n"
    )
    count = data.count(b"\n") - 1
    parsed = code_contract.Result.model_validate(
        dict(
            status="answered",
            rows=[rows or dict(file="t.csv", read=count, used=count)],
            estimates=[dict(name="x", value=1), *estimates],
            groups=[dict(where=dict(arm="A")) | g for g in groups],
        )
    )
    return code_contract.check_groups(parsed, {"t.csv": data})


def test_each_outcome_may_have_its_own_blanks():
    both = [dict(name="Median", value=1, shuffle=[c]) for c in ("pump_24h", "pump_48h")]
    # The label names the column, or an estimate does.
    assert recount(dict(label="A, pump_24h", n=3), dict(label="A, pump_48h", n=2)) == []
    assert recount(dict(label="A, day 1", n=3), dict(label="A, day 2", n=2), estimates=both) == []
    assert recount(dict(label="A", n=2), estimates=[dict(name="Pump_48h, median", value=1)]) == []
    how = [dict(name="Effect", value=1, how="Adjusted for dose level.")]
    assert recount(dict(label="A", n=3), estimates=how) == []
    # A model that uses both columns keeps only the rows where both are filled in.
    joint = [dict(name="Slope", value=1, shuffle=["pump_24h", "pump_48h"])]
    assert recount(dict(label="A", n=1), estimates=joint) == []
    # Every group of the file, not only the first.
    b = dict(label="B, pump_24h", where=dict(arm="B"), n=2)
    assert recount(dict(label="A, pump_24h", n=3), b) == []


@pytest.mark.parametrize(
    "group,said",
    [
        # No column that the result names has this many.
        (dict(label="A", n=3), "list the columns in without_blanks_in"),
        (dict(label="A, note", n=2), "A, note” has 2 rows. t.csv has 4 where arm is A"),
        # A label that names one outcome isn't measured by the blanks of another.
        (dict(label="A, pump_24h", n=2), "4 where arm is A"),
        (dict(label="A, pump_48h", n=3), "4 where arm is A"),
        # More than the file holds, or the size of the other arm.
        (dict(label="A, pump_24h", n=5), "4 where arm is A"),
        (dict(label="B, pump_48h", where=dict(arm="B"), n=2), "3 where arm is B"),
    ],
)
def test_a_wrong_group_size_is_still_noticed(group, said):
    both = [dict(name="Median", value=1, shuffle=[c]) for c in ("pump_24h", "pump_48h")]
    found = recount(group, estimates=both if "," in group["label"] else ())
    assert len(found) == 1 and said in found[0]


def test_a_program_can_say_which_blanks_it_left_out():
    def said(columns, n, **extra):
        return recount(dict(label="A", without_blanks_in=columns, n=n), **extra)

    assert said(["pump_24h"], 3) == [] and said(["pump_24h", "pump_48h"], 1) == []
    # R writes a list of one as the name itself.
    assert said("pump_48h", 2) == [] and said({}, 4) == []
    assert "has 3 where arm is A and pump_24h is filled in" in said(["pump_24h"], 2)[0]
    # Other rows were excluded as well.
    fewer = dict(file="t.csv", read=7, used=6, excluded=[dict(reason="duplicate", n=1)])
    assert said(["pump_24h"], 2, rows=fewer) == []
    assert "Name the file’s own columns" in said(["pump"], 2)[0]
    # What fits without it never fails because of it.
    assert said(["pump_24h"], 4) == [] and said(["pump"], 4) == []


def test_blanks_follow_the_same_rules_as_elsewhere():
    # Among words, “none” is a group. Among numbers it is a blank.
    data = b"arm,drug,score\nA,none,none\nA,statin,2\nA,,3\nA,none,4\n"
    assert recount(dict(label="A, drug", n=3), data=data) == []
    assert recount(dict(label="A, score", n=3), data=data) == []
    assert recount(dict(label="A, drug", n=1), data=data)
    # A short row has no entry in the last column.
    assert recount(dict(label="A, score", n=1), data=b"arm,drug,score\nA,x,1\nA,y\n") == []


def test_a_follow_up_revises_the_saved_program(desk):
    d = desk
    data = d.ask().json()
    d.script = [program("original()"), final("B exceeded A by 3.0.")]
    d.step()
    d.run(result(), files={"plot.png": png()})
    d.step()
    change = d.ask(
        "Women only", files=[], thread=data["thread"], parent=data["id"], requirements=[]
    )
    assert change.status_code == 202, change.content
    d.script = [program("revised()")]
    d.step()
    assert "original()" in d.sent[-1][0] and "Mean change, B minus A" in d.sent[-1][0]
    turn = Turn.objects.get(pk=change.json()["id"])
    assert turn.plan["generated"]["parent"] == data["id"]
    # One question at a time in a chat.
    assert d.ask(thread=data["thread"], files=[], parent=data["id"]).status_code == 409


def test_stop_withdraws_the_program_and_ignores_its_result(
    desk, django_capture_on_commit_callbacks
):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program()]
    d.step()
    offer = d.pool.poll(**d.ready)
    turn.refresh_from_db()
    assert turn.stage == "Running the program · attempt 1"
    with django_capture_on_commit_callbacks(execute=True):
        assert d.client.post(f"/api/runs/{turn.pk}/stop").status_code == 200
    key = offer["X-Solvio-Key"]
    assert d.pool.poll(key, "running", **d.ready)["X-Solvio-Action"] == "cancel"
    assert d.pool.poll(key, "cancelled", **d.ready)["X-Solvio-Action"] == "ack"
    turn.refresh_from_db()
    assert turn.status == "stopped" and CodeRun.objects.get().state == "cancelled"
    assert d.step() is None


def test_deleting_the_chat_stops_and_removes_everything(desk):
    d = desk
    data = d.ask().json()
    d.script = [program()]
    d.step()
    key = d.pool.poll(**d.ready)["X-Solvio-Key"]
    assert d.client.delete(f"/api/conversations/{data['thread']}").status_code == 200
    code_runs.sweep()
    assert d.pool.poll(key, "running", **d.ready)["X-Solvio-Action"] == "cancel"
    d.pool.poll(key, "cancelled", **d.ready)
    code_runs.sweep()
    assert not CodeRun.objects.exists() and not Turn.objects.filter(pk=data["id"]).exists()


def test_waiting_survives_and_ends(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program()]
    d.step()
    long_ago = timezone.now() - timedelta(minutes=20)
    Turn.objects.filter(pk=turn.pk).update(started=long_ago)
    worker.expire.func()
    turn.refresh_from_db()
    assert turn.status == "running"
    CodeRun.objects.update(created=timezone.now() - timedelta(minutes=31))
    worker.expire.func()
    d.step()
    turn.refresh_from_db()
    assert turn.status == "failed" and "No worker was free" in turn.notice and not d.script
    # A crash while the model writes is reported, never silently repeated.
    lost = Turn.objects.get(pk=d.ask().json()["id"])
    Turn.objects.filter(pk=lost.pk).update(started=long_ago)
    worker.expire.func()
    lost.refresh_from_db()
    assert lost.status == "failed"


def test_uploads_expire_after_a_day_unless_in_use(desk):
    d = desk
    old = d.upload().json()["id"]
    turn = d.ask()
    CodeInput.objects.update(created=timezone.now() - timedelta(hours=25))
    code_runs.sweep()
    assert not CodeInput.objects.filter(pk=old).exists() and CodeInput.objects.count() == 1
    Turn.objects.filter(pk=turn.json()["id"]).update(status="stopped")
    code_runs.sweep()
    assert not CodeInput.objects.exists()
    again = d.ask(files=[], thread=turn.json()["thread"], parent=turn.json()["id"])
    assert again.status_code == 409 and "Attach them again" in again.json()["error"]


def test_a_lab_question_records_and_pays_for_every_call(desk, monkeypatch):
    d = desk
    lab = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}
    route = replace(routes()["default"], rates=(Decimal(1), Decimal(10)))
    for module in (worker, code_chat):
        monkeypatch.setattr(module, "routes", lambda: {"default": route})
    LabBudget.objects.create(
        lab=d.lab, allowance=1_000_000, reserve=50_000, day=timezone.now().date()
    )
    turn = Turn.objects.get(pk=d.ask(headers=lab).json()["id"])
    d.script = [
        program(),
        final("B was 42% higher."),
        final("B was 41% higher."),
        final("B exceeded A by 3.0."),
    ]
    d.step()
    d.run(result(), files={"plot.png": png()})
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete" and turn.plan["generated"]["passed"]
    stages = LabUsage.objects.filter(run_id=turn.pk).values_list("stage", flat=True)
    assert sorted(stages) == ["code1", "code2", "code3", "code4"]
    budget = LabBudget.objects.get(lab=d.lab)
    assert (budget.held, budget.spent) == (0, 8000)


def test_only_listed_workspaces_and_roles_can_use_it(desk, client, settings):
    d = desk
    lab = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}

    def offered(**headers):
        return client.get("/api/workspace", **headers).json()["generatedCode"]

    waiting = [{"name": "first", "state": "offline"}]
    assert offered() == {
        "online": False,
        "workers": waiting,
        "seconds": 600,
        "space": 0,
        "cells": 0,
        "enabled": True,
    } and offered(**lab)
    d.pool.poll(**d.ready)
    assert offered()["online"]
    turn = Turn.objects.get(pk=d.ask(headers=lab).json()["id"])
    assert turn.thread.lab == d.lab
    Lab.objects.filter(pk=d.lab.pk).update(policy={})
    assert d.ask(headers=lab).status_code == 403
    d.lab.save(update_fields=["policy"])
    # Personal uploads and lab uploads don't mix.
    assert d.ask(files=[d.upload().json()["id"]], headers=lab).status_code == 409
    reader = User.objects.create_user("reader")
    Membership.objects.create(lab=d.lab, user=reader, role="reader")
    client.force_login(reader)
    assert offered(**lab) is None and d.upload(**lab).status_code == 403
    mine = d.upload().json()["id"]
    client.force_login(d.user)
    assert d.ask(files=[mine]).status_code == 409
    other = Lab.objects.create(name="Other", owner=d.user)
    assert offered(HTTP_X_SOLVIO_LAB=str(other.pk)) is None
    d.policy["code_workspaces"] = ["user:someone"]
    d.pool.cfg.write_text(json.dumps(d.policy))
    assert offered() is None and d.upload().status_code == 403
    d.policy["code_workspaces"] = ["user:" + d.user.username]
    d.pool.cfg.write_text(json.dumps(d.policy))
    assert offered() and offered(**lab) is None
    guest = User.objects.create_user("guest-1")
    client.force_login(guest)
    d.policy["code_workspaces"] = ["users"]
    d.pool.cfg.write_text(json.dumps(d.policy))
    assert offered() is None and d.upload().status_code == 403
    client.logout()
    assert offered() is None and d.upload().status_code == 403


def test_it_is_on_wherever_a_worker_can_run_it(desk, client):
    d = desk
    lab = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}

    def offered(**headers):
        return client.get("/api/workspace", **headers).json()["generatedCode"]

    # Nobody has to be listed. A list only narrows it.
    del d.policy["code_workspaces"]
    d.pool.cfg.write_text(json.dumps(d.policy))
    assert offered() and offered(**lab) and d.ask().status_code == 202
    Membership.objects.filter(lab=d.lab, user=d.user).update(role="reader")
    assert offered(**lab) is None
    client.force_login(User.objects.create_user("guest-1"))
    assert offered() is None
    client.force_login(d.user)
    d.policy["code_workspaces"] = []
    d.pool.cfg.write_text(json.dumps(d.policy))
    assert offered() is None
    del d.policy["code_workspaces"]
    d.pool.cfg.write_text(json.dumps(d.policy))
    ComputeAgent.objects.update(seen=timezone.now() - timedelta(days=2))
    assert offered() is None
    ComputeAgent.objects.update(seen=timezone.now(), code_image="")
    assert offered() is None


def test_people_see_which_workers_are_connected(desk, client):
    d = desk
    now = timezone.now()

    def workers():
        found = client.get("/api/code/settings").json()["generatedCode"]
        return found["online"], {w["name"]: w["state"] for w in found["workers"]}

    first = ComputeAgent.objects.get()
    image = first.code_image
    for name, seen, code in (
        ("second", now - timedelta(minutes=5), image),
        ("long-gone", now - timedelta(days=2), image),
        ("no-code", now, ""),
    ):
        ComputeAgent.objects.create(
            lab=d.lab, alias=name, image=first.image, code_image=code, seen=seen, token_hash=name
        )
    ComputeAgent.objects.create(
        lab=d.lab, alias="revoked", code_image=image, seen=now, token_hash="r", enabled=False
    )
    ComputeAgent.objects.filter(pk=first.pk).update(seen=now)
    assert workers() == (True, {first.alias: "ready", "second": "offline"})
    d.ask()
    d.script = [program()]
    d.step()
    d.pool.poll(**d.ready)
    assert workers() == (True, {first.alias: "busy", "second": "offline"})
    ComputeAgent.objects.filter(pk=first.pk).update(seen=now - timedelta(minutes=2))
    assert workers() == (False, {first.alias: "offline", "second": "offline"})
    # Names and states only, and only for people who can use them.
    text = client.get("/api/code/settings").content.decode()
    assert image not in text and "token" not in text
    client.force_login(User.objects.create_user("guest-1"))
    assert client.get("/api/code/settings").json()["generatedCode"] is None
    client.logout()
    assert client.get("/api/code/settings").json()["generatedCode"] is None


def test_each_person_can_switch_it_off(desk, client):
    d = desk

    def switch(enabled, **headers):
        return client.post(
            "/api/code/settings", {"enabled": enabled}, content_type="application/json", **headers
        )

    running = Turn.objects.get(pk=d.ask().json()["id"])
    ready = d.upload().json()["id"]
    assert switch("no").status_code == 400
    assert switch(False).json()["generatedCode"]["enabled"] is False
    assert client.get("/api/workspace").json()["generatedCode"]["enabled"] is False
    assert d.upload().status_code == 403 and d.ask(files=[ready]).status_code == 403
    # A question that was already approved goes on.
    d.script = [program()]
    d.step()
    assert d.pool.poll(**d.ready)["X-Solvio-Action"] == "part"
    running.refresh_from_db()
    assert running.status == "running"
    # It is a personal choice.
    client.force_login(d.lab.owner)
    assert client.get("/api/workspace").json()["generatedCode"]["enabled"] is True
    client.force_login(d.user)
    assert switch(True).json()["generatedCode"]["enabled"] is True
    assert d.ask(files=[ready]).status_code == 202
    client.logout()
    assert switch(False).status_code == 403


def test_losing_access_stops_the_next_program(desk):
    d = desk
    lab = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}
    turn = Turn.objects.get(pk=d.ask(headers=lab).json()["id"])
    d.script = [program()]
    d.step()
    d.pool.shared.member.role = "reader"
    d.pool.shared.member.save()
    assert d.pool.poll(**d.ready)["X-Solvio-Action"] == "idle"
    assert CodeRun.objects.get().state == "failed"
    d.step()
    turn.refresh_from_db()
    assert turn.status in ("failed", "stopped") and not turn.answer


def test_files_are_private_and_served_safely(desk, client):
    d = desk
    data = d.ask().json()
    page = b"<script>alert(1)</script>"
    d.script = [program("fit()"), final("B exceeded A by 3.0.")]
    d.step()
    d.run(result(), stdout="n=4", files={"plot.png": png(), "page.html": page, "fake.txt": b"x"})
    d.step()
    base = f"/api/code/analyses/{data['id']}"
    image = client.get(base + "/files/plot.png")
    assert image["Content-Type"] == "image/png" and "sandbox" in image["Content-Security-Policy"]
    assert "attachment" in client.get(base + "/files/plot.png?download=1")["Content-Disposition"]
    html = client.get(base + "/files/page.html")
    assert html["Content-Type"] == "application/octet-stream" and html.content == page
    assert (
        "attachment" in html["Content-Disposition"] and html["X-Content-Type-Options"] == "nosniff"
    )
    assert client.get(base + "/files/missing.png").status_code == 404
    packed = zipfile.ZipFile(io.BytesIO(client.get(base + "/bundle.zip").content))
    assert set(packed.namelist()) >= {"README.md", "analysis.py", "out/plot.png", "uv.lock"}
    readme = packed.read("README.md").decode()
    assert hashlib.sha256(TABLE).hexdigest() in readme and IMAGE in readme
    assert "partly checked" in readme and "trial.csv" not in " ".join(packed.namelist())
    client.force_login(d.pool.shared.owner)
    for path in ("", "/files/plot.png", "/bundle.zip"):
        assert client.get(base + path).status_code == 404


def test_lab_images_accept_the_workspace_in_the_address(desk, client):
    d = desk
    lab = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}
    data = d.ask(headers=lab).json()
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    d.run(result(), files={"plot.png": png()})
    d.step()
    path = f"/api/code/analyses/{data['id']}/files/plot.png"
    assert client.get(path).status_code == 404
    assert client.get(path + f"?lab={d.lab.pk}").status_code == 200
    client.force_login(User.objects.create_user("outsider"))
    assert client.get(path + f"?lab={d.lab.pk}").status_code == 404


def test_rejected_requests(desk, client):
    d = desk
    for name, data in (
        ("notes.txt", b"a,b\n1,2\n"),
        ("empty.csv", b""),
        ("header.csv", b"a,b\n"),
        ("binary.csv", b"a,b\n\0,1\n"),
        ("large.csv", b"a\n" + b"1\n" * 25_000_000),
    ):
        assert d.upload(name, data).status_code in (400, 413), name
    assert d.ask(files=[]).status_code == 409
    assert d.ask(question="  ").status_code == 400
    assert d.ask(modelVersion="0" * 64).status_code == 409
    assert d.ask(requirements=["x" * 81]).status_code == 400
    assert not Conversation.objects.filter(turns__plan__has_key="generated").exists()


def test_different_entries_are_counted_to_show_whether_an_id_repeats(monkeypatch):
    rows = "".join(f"P{i // 2},R{i},{i % 3}\n" for i in range(300))
    columns = code_contract.profile("d.csv", f"patient,record,arm\n{rows}".encode())["columns"]
    assert [c["distinct"] for c in columns] == [150, 300, 3]
    # Files with a great many entries are counted up to a point.
    monkeypatch.setattr(code_contract, "MAX_SEEN", 600)
    columns = code_contract.profile("d.csv", f"patient,record,arm\n{rows}".encode())["columns"]
    assert [c["distinct"] for c in columns] == [150, "over 200", 3]


def test_none_is_a_group_among_words_and_a_blank_among_numbers():
    data = b"dose,score,note\nnone,1\nlow,none\nhigh,3\nnone,\n"
    dose, score, note = code_contract.profile("d.csv", data)["columns"]
    assert (dose["type"], dose["blank"], dose["distinct"]) == ("text", 0, 3)
    assert dose["note"] == "none is an entry here and not a blank."
    assert (score["type"], score["blank"], "note" in score) == ("number", 2, False)
    assert note["type"] == "empty"
    capital = code_contract.profile("d.csv", b"dose\nNone\nlow\n")["columns"][0]
    assert "keep_default_na=False" in capital["note"]
    assert code_contract.filled({"none", "low", "NA", ""}) == {"none", "low"}
    assert code_contract.filled({"none", "1.5", "2"}) == {"1.5", "2"}


def test_profiles_describe_columns_without_values():
    data = "\ufeffid;when;dose;note\n1;2024-01-02;<5;x\n2;2024-02-03;7.5;\n3;2024-03-01;8;y\n\n"
    p = code_contract.profile("a b.csv", data.encode())
    assert p["rows"] == 3
    assert [c["type"] for c in p["columns"]][:2] == ["number", "date"]
    assert p["columns"][2]["type"] == "mixed, 1 of 3 entries are not plain numbers"
    assert p["columns"][3]["blank"] == 1
    quoted = code_contract.profile("q.csv", b'a,b\n"x\ny",2\n"p,q",3\n')
    assert quoted["rows"] == 2
    assert code_contract.profile("t.tsv", b"a\tb\n1\t2\n")["columns"][1]["name"] == "b"


@pytest.mark.parametrize(
    "text,strays",
    [
        ("B exceeded A by 3.0 (95% interval −1.2 to 7.2, p = 0.087).", []),
        ("B was higher (p < 0.1) in 2 groups using 4 of 5 rows.", []),
        ("The difference was 3 units, about 3.1 on average.", ["3.1"]),
        ("There was a 42% rise and 1,000 patients.", ["42%", "1,000"]),
        ("IL6 and CD4 rose at week 8.", []),
        ("The statistic was 2.7 and later 2.68.", []),
        ("It fell to 1.2 × 10⁻³.", ["1.2 × 10⁻³"]),
    ],
)
def test_numbers_in_prose(text, strays):
    parsed = code_contract.Result.model_validate(result())
    assert code_contract.stray_numbers(text, parsed) == strays


def test_a_ratio_may_be_described_as_a_percent_change():
    ratio = dict(name="Ratio of IL-6, drug / placebo", value=0.7152, low=0.5001, high=1.023)
    parsed = code_contract.Result.model_validate(result(estimates=[ratio]))
    text = "IL-6 was 28% lower. The interval allows a 50% reduction. Another drug gave 41%."
    assert code_contract.stray_numbers(text, parsed) == ["41%"]
    ratio["name"] = "Mean change"
    parsed = code_contract.Result.model_validate(result(estimates=[ratio]))
    assert "28%" in code_contract.stray_numbers(text, parsed)


def test_result_contract_explains_what_to_fix():
    read = code_contract.read_result
    assert "NaN is not allowed" in read(b'{"status": "answered", "estimates": [NaN]}')[1][0]
    parsed, problems = read(json.dumps(result(estimates=[dict(name="x", value="high")])).encode())
    assert parsed is None and "estimates.0.value" in problems[0]
    odd = result(estimates=[dict(name="ratio", value=2, low=2.5, high=3, p=0.6, null=1)])
    checks = code_contract.check(
        code_contract.Result.model_validate(odd),
        [dict(name="trial.csv", rows=5)],
        ["rank test"],
        {"plot.png": 1},
    )
    failed = {c["name"]: c["problems"] for c in checks if c["problems"]}
    assert "outside its interval" in str(failed) and "p-value and the interval" in str(failed)
    assert len(failed) == 2


def test_replies_are_read_strictly():
    parse = code_contract.parse_reply
    assert parse(program("x = 1", "py")) == ("program", ("python", "x = 1\n"))
    assert parse("Here it is:\n" + program("x <- 1", "R")) == ("program", ("r", "x <- 1\n"))
    assert parse('{"answer": "Yes."}') == ("answer", "Yes.")
    # Solvio's own prompt shows JSON on the same line as the fence.
    refusal = '{"cannot_answer": "No control group."}'
    for text in (f"{FENCE}json {refusal}\n{FENCE}", f"{FENCE}json {refusal} {FENCE}"):
        assert parse(text) == ("cannot_answer", "No control group.")
    # The end of a tool call after the program goes. The same text inside it stays.
    left = program("x = 1\n</parameter>\n</invoke>\n")
    assert parse(left) == ("program", ("python", "x = 1\n"))
    kept = 's = """\n</parameter>\n"""\n'
    assert parse(program(kept)) == ("program", ("python", kept))
    # A program whose end is written like a JSON string, also in place of the last line break.
    meant = 'x = "a\\tb"\nif x:\n    print("one\\ntwo")\n    print(f"{x}")\n'
    first, rest = meant.split("if x:\n")
    end = json.dumps(rest)[1:-1]
    assert parse(f"{FENCE}python\n{first}if x:\n{end}{FENCE}") == ("program", ("python", meant))
    mixed = first + "if x:\n" + rest.replace("\\n", "\\\\n").replace('"', '\\"')
    assert parse(program(mixed)) == ("program", ("python", meant))
    # A quote that belongs to a sound program stays, and so does a program that can't be repaired.
    for kept in ('print("a \\"b\\" c\\n")\n', 'x = (1,\nprint(\\"a")\n'):
        assert parse(program(kept)) == ("program", ("python", kept))
    # A program right behind a sentence counts, and not the output that the model made up after it.
    made_up = f'{FENCE}json\n{{"answer": "B exceeded A."}}\n{FENCE}'
    for tag in ("python", "r"):
        glued = f"I look at the data first.{program('x = 1', tag)}\n{made_up}\nThat looks odd."
        assert parse(glued) == ("program", (tag, "x = 1\n"))
    nested = program('s = """\n```json\n"""', "python")
    assert parse(nested + "\n")[0] == "program"
    for bad in ("", "no code", f'{FENCE}json\n{{"answer": ""}}\n{FENCE}', program("rm", "bash")):
        with pytest.raises(code_contract.BadReply):
            parse(bad)
    with pytest.raises(code_contract.BadReply):
        parse(program("x = 1"), "r")


def test_a_program_that_cannot_be_read_goes_back_without_a_run(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program("x = (1]\n"), program("x = 1\n")]
    d.step()
    assert CodeRun.objects.get(turn=turn).program == "x = 1\n"
    assert code_contract.slip("python", "x = 1\nd.loc(a].copy()\n").startswith(
        "Python can't read line 2 of your program: d.loc(a].copy()"
    )
    spec = 'print(f"{x[0]:>{w}} {{ ] {d!r}", {1: [2]})  # (]\n'
    for language, code in (("python", 's = "a ] b"\n'), ("python", spec), ("r", "x <- (1]\n")):
        assert not code_contract.slip(language, code)


def test_long_decimals_in_an_answer_are_rounded():
    short = code_contract.shortened
    assert short("12,005.1234567 and 1,234,567.12345678 cells") == short(
        "12005.1234567 and 1234567.12345678 cells"
    )
    assert short("0.17952541633609737, p=0.0000111627908, -0.1964779005524862.") == (
        "0.1795, p=1.116e-05, -0.1965."
    )
    for kept in ("2.63 and 0.000123", "doi 10.12345678/abc", "v1.12345678.2"):
        assert short(kept) == kept


def test_workspace_settings_leave_built_in_jobs_alone(desk):
    from solvio.compute_backend import PolicyError
    from solvio.worker_pool import Pool, load

    before = Pool(load(desk.pool.cfg)).environment()
    desk.policy["code_workspaces"] = ["user:a"]
    desk.pool.cfg.write_text(json.dumps(desk.policy))
    assert Pool(load(desk.pool.cfg)).environment() == before
    desk.policy["code_workspaces"] = ["everyone"]
    desk.pool.cfg.write_text(json.dumps(desk.policy))
    with pytest.raises(PolicyError):
        load(desk.pool.cfg)
    assert ComputeAgent.objects.get()


def test_a_failed_improvement_keeps_the_last_sound_result(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    for _ in range(code_chat.MAX_RUNS - 1):
        d.script = [program()]
        d.step()
        d.run(result(files=[]))
    d.script = [program("worse()")]
    d.step()
    d.run(reason="error", stderr="KeyError: 'arms'")
    d.script = [final("B exceeded A by 3.0.")]
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert turn.status == "complete" and plan["prose"] == "B exceeded A by 3.0."
    runs = list(turn.code_runs.order_by("created"))
    assert plan["run"] == str(runs[-2].pk) and plan["runs"] == code_chat.MAX_RUNS
    assert "worse()" not in d.sent[-1][1] and "the last sound result" in d.sent[-1][2]
    assert "stopped with an error" in d.sent[-1][2]


def test_a_result_that_was_being_corrected_is_not_published_in_silence(desk):
    d = desk

    def fail_corrections():
        turn = Turn.objects.get(pk=d.ask(requirements=[]).json()["id"])
        d.script = [program("first()")]
        d.step()
        d.run(result(files=[]))
        for i in range(code_chat.MAX_RUNS - 1):
            d.script = [program(f"fix{i}()")]
            d.step()
            d.run(reason="error", stderr="KeyError")
        return turn

    # The model keeps sending programs, so nobody stands behind the first result.
    turn = fail_corrections()
    d.script = [program("again()")] * 3
    d.step()
    turn.refresh_from_db()
    assert (turn.status, turn.plan["generated"]["label"]) == ("failed", "No result")
    assert "didn’t confirm" in turn.notice and "result" not in turn.plan["generated"]
    # It answers from the first result, and the answer says that a later version failed.
    turn = fail_corrections()
    d.script = [final("B exceeded A by 3.0.")]
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete"
    assert "A later version of the program: It failed" in turn.answer


def test_groups_that_differ_only_in_case_are_counted_either_way():
    raw = b"geno,y\nBB,1\nBb,2\nbb,3\n"
    group = lambda n: code_contract.Group(  # noqa: E731
        label="BB", file="t.csv", where=dict(geno="BB"), n=n
    )
    assert code_contract.count_groups("t.csv", raw, [group(1), group(3), group(2)]) == [1, 3, 3]


def test_values_written_the_way_r_writes_them_are_read():
    raw = result(
        assumptions="rows are independent",
        estimates=[
            dict(name="Difference", value=[3.0], low={}, high="NA", p=[], shuffle="change"),
            dict(name="Median survival, arm B", value={}),
        ],
    )
    read, problems = code_contract.read_result(json.dumps(raw).encode())
    assert not problems and len(read.estimates) == 1
    first = read.estimates[0]
    assert (first.value, first.low, first.high, first.p) == (3.0, None, None, None)
    assert first.shuffle == ["change"]
    assert read.assumptions == ["rows are independent"]
    assert read.missing == ["Median survival, arm B"]
    # A test without its effect size is a mistake that the program must correct.
    raw["estimates"].append(dict(name="Log-rank test", value=None, p=0.0002))
    assert code_contract.read_result(json.dumps(raw).encode())[0] is None
    # A result with no value at all still goes back to the model.
    raw["estimates"] = [dict(name="Difference", value=None)]
    assert code_contract.read_result(json.dumps(raw).encode())[0] is None


@pytest.mark.parametrize("lost", [Unreachable("Could not reach the model."), LostConnection()])
def test_a_lost_connection_is_tried_again(desk, monkeypatch, lost):
    d = desk
    monkeypatch.setattr(code_chat, "WAITS", (0, 0))
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [lost, lost, program(), lost, final("B exceeded A by 3.0.")]
    d.step()
    # The same request goes out again. It isn't told that its reply was too long.
    assert d.sent[0] == d.sent[1] == d.sent[2]
    d.run(result(), files={"plot.png": png()})
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete" and turn.plan["generated"]["prose"] == "B exceeded A by 3.0."
    assert turn.plan["generated"]["runs"] == 1
    # The provider may charge for a lost call, so each one is on record.
    assert len(turn.usage) == 5 and sum(u["output"] is None for u in turn.usage) == 3


def test_a_connection_that_stays_lost_ends_the_question(desk, monkeypatch):
    d = desk
    monkeypatch.setattr(code_chat, "WAITS", (0, 0))
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [Unreachable("Could not reach the model.")] * 4
    d.step()
    turn.refresh_from_db()
    assert (turn.status, turn.notice) == ("failed", "Could not reach the model.")
    assert len(d.script) == 1


def test_other_model_errors_are_not_tried_again(desk):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [ProviderError("Model access denied."), program()]
    d.step()
    turn.refresh_from_db()
    assert (turn.status, turn.notice) == ("failed", "Model access denied.") and len(d.sent) == 1


def test_a_question_stopped_during_the_wait_stays_stopped(desk, monkeypatch):
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])

    async def stop(seconds):
        await Turn.objects.filter(pk=turn.pk).aupdate(status="stopped")

    monkeypatch.setattr(code_chat, "asyncio", SimpleNamespace(**{**vars(asyncio), "sleep": stop}))
    d.script = [Unreachable("Could not reach the model."), program()]
    d.step()
    turn.refresh_from_db()
    assert turn.status == "stopped" and not CodeRun.objects.exists()


REPEATED = b"arm,change,sex\nA,1.4142,F\nA,1.4142,F\nB,4.0,F\nB,6.0,M\nB,6.5,F\n"


def dropped(n=1, **kept):
    base = result(files=[])
    left = [dict(reason="duplicate records", n=n)]
    rows = [dict(file="trial.csv", read=5, used=5 - n, excluded=left)]
    groups = [dict(g, where={}) for g in base["groups"]]
    return {**base, "rows": rows, "groups": groups, "estimates": [base["estimates"][0] | kept]}


def test_a_program_that_removes_duplicates_shows_the_result_with_them(desk):
    d = desk
    seen = d.upload(data=REPEATED).json()
    turn = Turn.objects.get(pk=d.ask(files=[seen["id"]]).json()["id"])
    d.script = [program("one"), program("two"), final("B exceeded A by 3.0, or 5.5 with the copy.")]
    d.step()
    d.run(dropped())
    d.step()
    told = d.sent[1][2]
    assert "1 row of trial.csv was removed as duplicates." in told and "with_duplicates" in told
    assert "The result needs one more thing" in told
    d.run(dropped(with_duplicates=5.5))
    d.step()
    assert "5.5 instead of 3" in d.sent[2][2] and "one more thing" not in d.sent[2][2]
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert plan["passed"] and plan["label"] == "Generated code · partly checked, with a warning"
    warning = next(c["warning"] for c in plan["checks"] if c.get("warning"))
    assert "Mean change, B minus A: 5.5 instead of 3." in warning
    assert "**Check before using this result** · 1 row of trial.csv" in turn.answer
    assert plan["prose"].endswith("5.5 with the copy.")


def test_a_program_that_never_shows_it_still_gets_a_warning(desk):
    d = desk
    seen = d.upload(data=REPEATED).json()
    turn = Turn.objects.get(pk=d.ask(files=[seen["id"]]).json()["id"])
    d.script = [program(), final("B exceeded A by 3.0.")]
    d.step()
    d.run(dropped())
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete" and turn.plan["generated"]["label"].endswith("with a warning")
    assert "didn’t work out every result with them kept" in turn.answer


def test_a_lab_file_in_a_folder_can_be_used_by_a_program(desk, tmp_path, settings):
    settings.LIBRARY_ROOT = tmp_path / "library"
    lab = {"HTTP_X_SOLVIO_LAB": str(desk.lab.pk)}
    form = {"file": SimpleUploadedFile("trial.csv", TABLE), "folder": "Baseline", "project": "lab"}
    listed = desk.client.post("/api/files", form, **lab).json()["files"]
    saved = next(f for f in listed if f["name"] == "trial.csv")
    assert saved["mention"] == "@lab/Baseline/trial.csv"
    version = {"version": saved["versions"][0]["id"]}

    def use(**headers):
        return desk.client.post(
            "/api/code/inputs", version, content_type="application/json", **headers
        )

    assert use(**lab).json()["name"] == "trial.csv"
    # The lab's files stay in the lab, and a deleted file is not used again.
    assert use().status_code in (403, 404)
    file = LibraryFile.objects.get(pk=saved["id"])
    file.deleted = timezone.now()
    file.save(update_fields=["deleted"])
    assert use(**lab).status_code == 404
