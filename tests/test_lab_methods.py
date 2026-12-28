import base64
import json

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User

from solvio import code_chat, code_checks, code_contract, lab_methods, worker
from solvio.catalog import routes
from solvio.models import CodeInput, CodeRun, ComputeAgent, LabMethod, Membership, Turn
from tests.test_code_chat import (  # noqa: F401
    FENCE,
    IMAGE,
    TABLE,
    desk,
    final,
    native_pool,
    program,
    result,
    shared,
)

pytestmark = pytest.mark.django_db
NAME = "Mean change, B minus A"
PROGRAM = 'import pandas\nd = d[d.arm.isin(["A", "B"])]'
EXAMPLE = "arm,change\n" + "".join(f"{'AB'[i % 2]},{i % 2 * 5 + i % 3}\n" for i in range(60))


def draft(**changes):
    described = dict(
        name="Welch comparison of two arms",
        question="Does the change differ between two arms?",
        about="Use it for one independent measurement per participant in two arms.",
        inputs=[
            dict(
                file="trial.csv",
                about="One row per participant",
                columns=dict(arm="Treatment arm", change="Change from baseline"),
                values=dict(arm=["A", "B"]),
            )
        ],
        expected=[dict(name=NAME, value=5.0)],
    )
    described.update(changes)
    return f"{FENCE}json\n{json.dumps(described)}\n{FENCE}\n{program('make()')}"


def on_example(value=5.1):
    return result(
        rows=[dict(file="trial.csv", read=60, used=60)],
        estimates=[dict(name=NAME, value=value, low=value - 0.4, high=value + 0.4, null=0)],
        groups=[
            dict(label="arm A", file="trial.csv", where=dict(arm="A"), n=30),
            dict(label="arm B", file="trial.csv", where=dict(arm="B"), n=30),
        ],
        files=[],
    )


@pytest.fixture
def bench(desk, monkeypatch):  # noqa: F811
    """A lab chat with a finished analysis, and the steps that turn it into a method."""
    d = desk
    d.headers = {"HTTP_X_SOLVIO_LAB": str(d.lab.pk)}
    real = code_chat.generate

    async def generate(system, messages, **options):
        d.systems.append(system)
        async for chunk in real(code_chat.PROMPT, messages, **options):
            yield chunk

    d.systems = []
    monkeypatch.setattr(code_chat, "generate", generate)

    def body(**extra):
        return dict(route="default", modelVersion=routes()["default"].fingerprint, **extra)

    def post(path, headers=None, **data):
        return d.client.post(
            "/api/code/" + path, data, content_type="application/json", **(headers or {})
        )

    def analysis(headers=None, **changes):
        turn = Turn.objects.get(pk=d.ask(headers=headers, requirements=[]).json()["id"])
        d.script = [program(PROGRAM), final("B exceeded A by 3.0.")]
        d.step()
        d.run(result(files=[], **changes))
        d.step()
        turn.refresh_from_db()
        assert turn.status == "complete", turn.notice
        return turn

    def prepare(turn, headers=None, **extra):
        return post(
            "methods/prepare", headers, **body(turn=turn.pk, thread=turn.thread_id, **extra)
        )

    def save(headers=None, **extra):
        made = prepare(analysis(headers), headers, **extra)
        assert made.status_code == 202, made.content
        d.script = [draft()]
        d.step()
        d.run(files={"trial.csv": EXAMPLE.encode()})
        d.step()
        d.run(on_example())
        d.step()
        turn = Turn.objects.get(pk=made.json()["id"])
        assert turn.status == "complete", turn.notice
        return LabMethod.objects.get(pk=turn.plan["generated"]["saved"]), turn

    def use(method, data=TABLE, name="trial.csv", headers=None, check=False, thread=None, **fit):
        file = d.upload(name, data, **(headers or {})).json()["id"]
        extra = dict(thread=thread) if thread else {}
        return post(
            f"methods/{method.pk}/run",
            headers,
            **body(files=[dict(id=file, **fit)], check=check, **extra),
        )

    def act(method, action, headers=None, **extra):
        return post(f"methods/{method.pk}", headers, action=action, **extra)

    d.body, d.post, d.analysis, d.prepare = body, post, analysis, prepare
    d.save, d.use, d.act = save, use, act
    return d


def test_an_analysis_becomes_a_method_that_found_a_known_answer(bench):
    d = bench
    method, turn = d.save(d.headers)
    plan = turn.plan["generated"]
    assert (method.state, method.lab, method.author) == ("own", d.lab, d.user)
    assert method.program.strip() == PROGRAM and method.version == 1
    assert [s["text"] for s in plan["steps"]] == ["Made example data", "Found the known answer"]
    assert plan["found"] == [dict(name=NAME, planted="5", found="5.1 (4.7 to 5.5)")]
    assert "planted 5, found 5.1" in turn.answer and "draft" not in plan
    arm, change = method.inputs[0]["columns"]
    assert arm == dict(name="arm", about="Treatment arm", type="text", values=["A", "B"])
    assert change["type"] == "number" and "values" not in change
    assert method.example["files"][0]["data"] == EXAMPLE and method.images == [IMAGE]
    # The model that prepares it sees the program and names, never a value from the result.
    told = d.sent[-1][0]
    assert d.systems[-1] == lab_methods.PROMPT and "pandas" in told and NAME in told
    assert "0.0871" not in told and "3.0" not in told
    trial = CodeRun.objects.order_by("created").last()
    assert trial.plan["purpose"] == "trial" and trial.program.strip() == PROGRAM
    assert plan["writer"] == method.origin["model"] == turn.model
    assert not Turn.objects.filter(status="running").exists()
    # Personal and lab methods stay apart.
    assert d.client.get("/api/code/methods").json()["methods"] == []


def test_a_program_that_misses_the_known_answer_is_not_saved(bench):
    d = bench
    turn = Turn.objects.get(pk=d.prepare(d.analysis()).json()["id"])
    d.script = [draft() for _ in range(3)]
    for _ in range(3):
        d.step()
        d.run(files={"trial.csv": EXAMPLE.encode()})
        d.step()
        d.run(on_example(-5.1))
    d.step()
    turn.refresh_from_db()
    assert turn.status == "failed" and "5 was planted and the program found -5.1" in turn.notice
    assert "Check the original analysis" in turn.notice and not LabMethod.objects.exists()
    assert "keep your expected value" in d.sent[-1][2]


def test_a_poor_example_goes_back_to_the_model(bench):
    d = bench
    turn = Turn.objects.get(pk=d.prepare(d.analysis()).json()["id"])
    wrong = draft(expected=[dict(name="Something else", value=1)])
    d.script = [wrong, "no blocks", draft()]
    d.step()
    assert "not in reported_estimates" in d.sent[-2][-1] and "one json block" in d.sent[-1][-1]
    d.run(files={"trial.csv": b"arm,change,sex\nA,1,F\n"})
    d.script = [draft()]
    d.step()
    assert "It needs exactly arm, change" in d.sent[-1][-1]
    d.run(files={"trial.csv": EXAMPLE.replace("B", "C").encode()})
    d.script = [draft()]
    d.step()
    assert "no row has arm equal to B" in d.sent[-1][-1]
    d.run(files={"trial.csv": EXAMPLE.encode()})
    d.step()
    d.run(on_example())
    d.step()
    turn.refresh_from_db()
    assert turn.status == "complete" and LabMethod.objects.count() == 1


def test_a_second_person_reviews_and_reuses_it(bench):
    d = bench
    method, _ = d.save(d.headers)
    listed = d.client.get("/api/code/methods", **d.headers).json()["methods"][0]
    assert listed["can"] == ["run", "edit", "share", "delete"] and "program" not in listed
    d.client.force_login(d.lab.owner)
    assert d.client.get("/api/code/methods", **d.headers).json()["methods"] == []
    assert d.client.get(f"/api/code/methods/{method.pk}", **d.headers).status_code == 404
    d.client.force_login(d.user)
    assert d.act(method, "edit", d.headers, name="Two arms", about="Welch test for two arms.")
    assert d.act(method, "share", d.headers).json()["method"]["state"] == "proposed"
    # Nobody approves their own method.
    refused = d.act(method, "approve", d.headers)
    assert refused.status_code == 403 and "Someone else" in refused.json()["error"]
    d.client.force_login(d.lab.owner)
    seen = d.client.get(f"/api/code/methods/{method.pk}", **d.headers).json()["method"]
    assert seen["program"].strip() == PROGRAM and seen["example"]["found"][0]["planted"] == "5"
    assert seen["name"] == "Two arms" and "review" in seen["can"] and "edit" not in seen["can"]
    assert d.act(method, "approve", d.headers).json()["method"]["label"] == (
        f"Lab method · reviewed by {d.lab.owner.username}"
    )
    assert d.act(method, "approve", d.headers).status_code == 409
    calls = len(d.sent)
    accepted = d.use(method, headers=d.headers)
    assert accepted.status_code == 202, accepted.content
    turn = Turn.objects.get(pk=accepted.json()["id"])
    assert turn.question == method.question and turn.thread.owner == d.lab.owner
    d.step()
    job = d.run(result(files=[]))
    assert job["program"].strip() == PROGRAM
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert turn.status == "complete" and len(d.sent) == calls and not turn.usage
    assert plan["label"] == f"Lab method · reviewed by {d.lab.owner.username}"
    assert turn.answer.startswith(f"**{plan['label']}.** This is the saved method “Two arms”")
    assert "No model was used" in turn.answer and "for the question" not in turn.answer
    # The answer still names the model that wrote the program that was saved.
    assert f"{method.origin['model']} wrote its program." in turn.answer
    assert plan["prose"] == (
        f"{NAME}: 3 (95% interval -1.2 to 7.2, p = 0.0871). The interval includes no effect."
    )
    actions = list(d.lab.events.order_by("id").values_list("action", flat=True))
    assert actions[-3:] == ["Lab method proposed", "Lab method approved", "Lab method run"]


def test_columns_and_entries_are_matched_to_the_method(bench):
    d = bench
    method, _ = d.save()
    data = b"id;Group;delta;arm\n1;drug;1.5;x\n2;placebo;2;x\n3;drug;;x\n4;Placebo;3;x\n"
    fit = dict(
        columns=dict(arm="Group", change="delta"),
        values=dict(arm=dict(A="placebo", B="drug")),
    )
    refused = d.use(method, data, "new.csv")
    assert refused.status_code == 409 and "no single column “change”" in refused.json()["error"]
    refused = d.use(method, data, "new.csv", columns=fit["columns"])
    assert "no single entry “A” under “Group”" in refused.json()["error"]
    refused = d.use(method, data, "new.csv", columns=dict(arm="Group", change="Group"))
    assert "different column" in refused.json()["error"]
    refused = d.use(
        method, data, "new.csv", columns=dict(arm="delta", change="Group"), values=fit["values"]
    )
    assert refused.status_code == 409
    turn = Turn.objects.get(pk=d.use(method, data, "new.csv", **fit).json()["id"])
    d.step()
    sent = {f["name"]: base64.b64decode(f["data"]) for f in d.run(result())["files"]}
    # The method reads the names it was reviewed with.
    assert sent == {
        "trial.csv": b"id,arm,change,arm (not used)\n1,B,1.5,x\n2,A,2,x\n3,B,,x\n4,Placebo,3,x\n"
    }
    plan = turn.plan["generated"]
    assert plan["files"][0]["original"] == "new.csv" and plan["files"][0]["rows"] == 4
    assert plan["method"]["matched"] == ["arm = Group", "change = delta", "A = placebo", "B = drug"]
    # “Placebo” may be another group than “placebo”. The method says so and does not guess.
    assert plan["method"]["unknown"] == ["Group: Placebo"]
    assert "wasn’t tested with: Group: Placebo" in code_chat.provenance(plan, turn.model)


def test_a_column_of_words_cannot_stand_in_for_numbers(bench):
    d = bench
    method, _ = d.save()
    refused = d.use(method, b"arm,change\nA,low\nB,high\n")
    assert refused.status_code == 409 and "must hold numbers" in refused.json()["error"]


def test_entries_can_trade_places():
    wanted = dict(
        name="t.csv", mark=",", columns=[dict(name="arm", type="text", values=["A", "B"])]
    )
    data, changes, problems, _ = lab_methods.fitted(
        "t.csv", b"arm\nA\nB\nA\n", wanted, {}, dict(arm=dict(A="B", B="A"))
    )
    assert data == b"arm\nB\nA\nB\n" and changes == ["A = B", "B = A"] and not problems
    # Columns too, and a file that already fits is sent as it is.
    two = dict(name="t.csv", mark=",", columns=[dict(name="x"), dict(name="y")])
    raw = b"x,y\r\n1,2\r\n"
    assert lab_methods.fitted("t.csv", raw, two, {}, {}) == (raw, [], [], [])
    swapped = lab_methods.fitted("t.csv", raw, two, dict(x="y", y="x"), {})
    assert swapped[0] == b"y,x\n1,2\n"


def test_a_new_image_reruns_the_reviewed_example(bench):
    d = bench
    method, _ = d.save()
    LabMethod.objects.update(images=["sha256:" + "0" * 64])
    turn = Turn.objects.get(pk=d.use(method, check=True).json()["id"])
    d.step()
    d.run(result(files=[]))
    d.step()
    turn.refresh_from_db()
    assert turn.plan["generated"]["label"] == "Your method · checking"
    waiting = CodeRun.objects.filter(turn=turn, state="queued").order_by("created")
    assert [r.plan["purpose"] for r in waiting] == ["repeat", "example"]
    d.run(reason="error")
    job = d.run(on_example())
    sent = {f["name"]: base64.b64decode(f["data"]) for f in job["files"]}
    assert sent == {"trial.csv": EXAMPLE.encode()} and job["program"].strip() == PROGRAM
    d.step()
    turn.refresh_from_db()
    checks = {c["name"]: c for c in turn.plan["generated"]["checks"]}
    assert not checks[code_checks.EXAMPLE]["problems"] and code_checks.SECOND not in checks
    assert turn.status == "complete" and turn.plan["generated"]["passed"]
    method.refresh_from_db()
    assert method.images == ["sha256:" + "0" * 64, IMAGE]


def test_a_method_that_changed_its_answer_says_so(bench):
    d = bench
    method, _ = d.save()
    LabMethod.objects.update(images=[])
    turn = Turn.objects.get(pk=d.use(method, check=True).json()["id"])
    d.step()
    d.run(result(files=[]))
    d.step()
    d.run(reason="error")
    d.run(on_example(2.0))
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert plan["label"] == "Your method · checks failed" and not plan["passed"]
    assert "5.1 when reviewed, 2 here" in turn.answer
    method.refresh_from_db()
    assert not method.images


def test_a_method_that_stops_can_be_adapted_and_becomes_the_next_version(bench):
    d = bench
    d.headers = d.headers
    method, _ = d.save(d.headers)
    d.act(method, "share", d.headers)
    turn = Turn.objects.get(pk=d.use(method, headers=d.headers).json()["id"])
    d.step()
    d.run(reason="error", stderr="ValueError: singular")
    d.step()
    turn.refresh_from_db()
    assert turn.status == "failed" and "have a model adapt it" in turn.notice
    adapted = d.ask(
        "Use a robust estimate", files=[], headers=d.headers, thread=turn.thread_id, parent=turn.pk
    )
    assert adapted.status_code == 202, adapted.content
    after = Turn.objects.get(pk=adapted.json()["id"])
    assert after.plan["generated"]["base"] == str(method.pk)
    d.script = [program("robust()"), final("B exceeded A by 3.0.")]
    d.step()
    assert PROGRAM in d.sent[-1][0] and "singular" in d.sent[-1][0]
    d.run(result(files=[]))
    d.step()
    made = d.prepare(after, d.headers, replaces=True)
    d.script = [draft()]
    d.step()
    d.run(files={"trial.csv": EXAMPLE.encode()})
    d.step()
    d.run(on_example())
    d.step()
    saved = Turn.objects.get(pk=made.json()["id"]).plan["generated"]["saved"]
    newer = LabMethod.objects.get(pk=saved)
    assert (newer.version, newer.replaces) == (2, method)
    d.act(newer, "share", d.headers)
    d.client.force_login(d.lab.owner)
    assert d.act(newer, "approve", d.headers).status_code == 200
    method.refresh_from_db()
    assert (method.state, method.review_note) == ("retired", "Replaced by version 2")


def test_who_can_see_run_and_change_methods(bench):
    d = bench
    method, _ = d.save(d.headers)
    assert d.use(method).status_code == 404  # another workspace
    d.act(method, "share", d.headers)
    reader = User.objects.create_user("reader")
    Membership.objects.create(lab=d.lab, user=reader, role="reader")
    d.client.force_login(reader)
    assert d.client.get("/api/code/methods", **d.headers).json()["methods"][0]["can"] == []
    assert d.act(method, "approve", d.headers).status_code == 409
    d.client.force_login(d.lab.owner)
    back = d.act(method, "return", d.headers, note="Say what to do about ties.").json()
    assert back["method"] is None
    d.client.force_login(d.user)
    mine = d.client.get("/api/code/methods", **d.headers).json()["methods"][0]
    assert (mine["state"], mine["note"], mine["reviewer"]) == (
        "own",
        "Say what to do about ties.",
        d.lab.owner.username,
    )
    d.act(method, "share", d.headers)
    turn = Turn.objects.get(pk=d.use(method, headers=d.headers).json()["id"])
    d.client.force_login(d.lab.owner)
    assert d.act(method, "retire", d.headers).status_code == 200
    d.step()
    turn.refresh_from_db()
    assert turn.status == "failed" and "retired" in turn.notice
    assert d.client.get("/api/code/methods", **d.headers).json()["methods"] == []
    d.client.logout()
    assert d.client.get("/api/code/methods").status_code == 401


def test_only_a_sound_generated_analysis_can_be_saved(bench):
    d = bench
    turn = d.analysis()
    plan = turn.plan
    plan["generated"]["passed"] = False
    Turn.objects.filter(pk=turn.pk).update(plan=plan)
    assert "failed checks" in d.prepare(turn).json()["error"]
    plan["generated"].update(passed=True, base=None)
    Turn.objects.filter(pk=turn.pk).update(plan=plan)
    assert d.prepare(turn, replaces=True).status_code == 409
    made = d.prepare(turn).json()
    # The preparation can't itself be saved, changed or run again as an analysis.
    Turn.objects.filter(pk=made["id"]).update(status="complete")
    assert d.prepare(Turn.objects.get(pk=made["id"])).status_code == 409
    again = d.ask("Change it", files=[], thread=turn.thread_id, parent=made["id"])
    assert again.status_code == 409
    d.client.post("/api/code/settings", {"enabled": False}, content_type="application/json")
    assert d.prepare(turn).status_code == 403


def test_deleting_the_original_stops_the_preparation(bench):
    d = bench
    source = d.analysis()
    turn = Turn.objects.get(pk=d.prepare(source).json()["id"])
    source.delete()
    d.step()
    turn.refresh_from_db()
    assert turn.status == "failed" and "removed" in turn.notice


def test_planted_effects_are_found_within_their_uncertainty():
    def check(expected, **estimate):
        base = dict(name="Difference", value=5.0, low=4.0, high=6.0, null=0)
        parsed = code_contract.Result.model_validate(result(estimates=[{**base, **estimate}]))
        return code_checks.planted([dict(name="difference", value=expected)], parsed)[1]

    assert not check(5) and not check(3.2)
    assert "3 to 8" in check(0.2, value=5.5, low=3, high=8)[0]
    assert check(-5) and check(8)
    # An effect that the method can't tell from nothing proves little.
    assert "too uncertain" in check(0.5, value=0.4, low=-0.6, high=1.4)[0]
    exact = dict(low=None, high=None, null=None)
    assert not check(5, **exact) and not check(6, **exact) and check(7, **exact)
    # One loose estimate doesn't hide a clear one.
    loose = dict(name="Plateau", value=6.2, low=3.6, high=8.8)
    clear = dict(name="Difference", value=5.0, low=4.0, high=6.0, null=0)
    parsed = code_contract.Result.model_validate(result(estimates=[loose, clear]))
    expected = [dict(name="Plateau", value=5), dict(name="Difference", value=5)]
    assert not code_checks.planted(expected, parsed)[1]
    assert code_checks.planted(expected[:1], parsed)[1]


def test_group_labels_in_a_result_must_exist_in_every_file():
    source = dict(
        program="levels = sorted(d.arm.unique())",
        estimates=[dict(name="Mean score, treated minus control")],
        groups=[
            dict(where=dict(arm=v, sex="F"), file="in/t.csv") for v in ("treated", "control", "rol")
        ],
        files=[dict(name="t.csv", columns=[dict(name=n, type="text") for n in ("arm", "sex")])],
    )
    item = dict(file="t.csv", columns=dict(arm="Arm", sex="Sex"))
    # Only labels that the program or the result spells out.
    assert lab_methods.named_entries(source, item) == [("arm", "treated"), ("arm", "control")]
    inputs = [dict(item, values=dict(arm=["control"]))]
    reply = draft(inputs=inputs, expected=[dict(name="Mean score, treated minus control", value=2)])
    parsed, _ = lab_methods.parse_draft(reply, source)
    assert parsed["inputs"][0]["values"] == dict(arm=["control", "treated"])


def test_an_interrupted_check_keeps_the_answer(bench):
    d = bench
    method, _ = d.save()
    turn = Turn.objects.get(pk=d.use(method, check=True).json()["id"])
    d.step()
    d.run(result(files=[]))
    d.step()
    d.client.post(f"/api/runs/{turn.pk}/stop")
    turn.refresh_from_db()
    assert turn.status == "complete" and turn.plan["generated"]["label"] == "Your method"
    assert "You stopped the checks." in turn.answer
    ComputeAgent.objects.update(code_run=None)
    assert async_to_sync(worker.claim)() is None


ARMS = dict(
    name="t.csv",
    mark=",",
    columns=[
        dict(name="arm", type="text", values=["treated", "control"]),
        dict(name="y", type="number"),
    ],
)


def fit(raw, wanted=ARMS, columns=None, **arm):
    return lab_methods.fitted("t.csv", raw, wanted, columns or {}, dict(arm=arm))


def test_fitting_a_file_never_merges_two_groups():
    raw = b"arm,y\nDrug,1\nPlacebo,2\ncontrol,9\n"
    # “control” is a third arm here, so Placebo can't take its name.
    problems = fit(raw, treated="Drug", control="Placebo")[2]
    assert "“control” under “arm” is already another group" in problems[0]
    assert "only one group" in fit(raw, treated="Drug", control="Drug")[2][0]
    # Another arm that the method never saw is named.
    data, _, problems, unknown = fit(raw, treated="Drug", control="control")
    assert data == b"arm,y\ntreated,1\nPlacebo,2\ncontrol,9\n"
    assert not problems and unknown == ["arm: Placebo"]
    # “Bb” and “bb” can be genotypes. One spelling that differs only in case still fits.
    genes = dict(ARMS, columns=[dict(name="geno", type="text", values=["BB", "WT"])])
    raw = b"geno\nWT\nBB\nBb\nbb\nNA\n"
    assert fit(raw, genes) == (raw, [], [], ["geno: Bb, bb"])
    assert "no single entry" in fit(b"geno\nWT\nBb\nbb\n", genes)[2][0]
    assert fit(b"arm,y\nTreated,1\nCONTROL,2\n")[0] == b"arm,y\ntreated,1\ncontrol,2\n"


def test_a_third_group_is_reported_where_the_program_reads_names_from_the_file(bench):
    d = bench
    source = dict(groups=[dict(file="t.csv", where=dict(arm=v, day=1)) for v in ("x", "y")])
    assert lab_methods.pairs(source, "t.csv") == {"arm"}
    wanted = dict(ARMS, columns=[dict(name="arm", type="text", groups=2)])
    assert fit(b"arm\nx\ny\nNA\n", wanted)[3] == []
    assert fit(b"arm\nx\ny\nz\n", wanted)[3] == ["3 groups under arm"]
    # The program's own reason is shown.
    method, _ = d.save()
    turn = Turn.objects.get(pk=d.use(method, check=False).json()["id"])
    d.step()
    d.run(reason="error", stderr="Traceback\n  line 3\nAssertionError: need exactly two arms\n")
    d.step()
    turn.refresh_from_db()
    assert "with this message: AssertionError: need exactly two arms." in turn.notice


def test_a_repeated_column_name_is_not_read_in_place_of_the_chosen_one():
    wanted = dict(ARMS, columns=[dict(name="change", type="number")])
    data = fit(b"change,change,delta\n1,2,3\n", wanted, dict(change="delta"))[0]
    assert data == b"change (not used),change (not used),change\n1,2,3\n"


def test_a_follow_up_reads_the_file_as_it_was_attached(bench):
    d = bench
    method, _ = d.save()
    swapped = d.use(method, TABLE, "mine.csv", values=dict(arm=dict(A="B", B="A")))
    turn = Turn.objects.get(pk=swapped.json()["id"])
    d.step()
    d.run(result(files=[], groups=[]))
    d.step()
    after = d.ask("What is the mean in arm A?", files=[], thread=turn.thread_id, parent=turn.pk)
    file = Turn.objects.get(pk=after.json()["id"]).plan["generated"]["files"][0]
    assert file["original"] == "mine.csv" and "source" not in file
    assert bytes(CodeInput.objects.get(pk=file["input"]).data) == TABLE


def test_an_estimate_that_the_reviewer_saw_must_have_a_value(bench):
    d = bench
    method, _ = d.save()
    turn = Turn.objects.get(pk=d.use(method, check=False).json()["id"])
    d.step()
    d.run(
        result(files=[], estimates=[dict(name=NAME, value="NA"), dict(name="Mean, A", value=2.0)])
    )
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert plan["passed"] is False and plan["label"] == "Your method · checks failed"
    assert f"The method gave no value for “{NAME}”." in turn.answer
    assert f"**No value could be calculated for** {NAME}." in turn.answer
    # Names that come from the data, such as compounds, can't be compared with the test.
    other = lab_methods.complete(
        method, code_contract.Result(status="answered", estimates=[dict(name="IC50, X", value=1)])
    )
    assert other["skipped"] and not other["problems"]


def test_a_reader_cannot_retire_a_lab_method(bench):
    d = bench
    method, _ = d.save(d.headers)
    d.act(method, "share", d.headers)
    d.client.force_login(d.lab.owner)
    assert d.act(method, "approve", d.headers).status_code == 200
    Membership.objects.filter(lab=d.lab, user=d.user).update(role="reader")
    d.client.force_login(d.user)
    assert d.act(method, "retire", d.headers).status_code == 409
    method.refresh_from_db()
    assert method.state == "approved"
