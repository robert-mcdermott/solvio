import json

import pytest

from benchmarks import research_tasks as bench

QUESTIONS = json.loads((bench.HERE / "research_tasks.json").read_text())


def test_every_question_has_its_files_and_a_known_answer(tmp_path):
    written = set(bench.make(tmp_path))
    assert {f for q in QUESTIONS for f in q["files"]} == written
    assert len({q["id"] for q in QUESTIONS}) == len(QUESTIONS)
    for q in QUESTIONS:
        assert all(q[k] for k in ("goal", "truth", "problem", "wrong"))
    # The same data every time, so that rounds can be compared.
    first = {f: (tmp_path / f).read_bytes() for f in written}
    bench.make(tmp_path)
    assert first == {f: (tmp_path / f).read_bytes() for f in written}


def record():
    report = dict(
        answer="B did better.", findings=[dict(text="By 3.", steps=[1])], unsettled=["Age"]
    )
    steps = [
        dict(state="done", title="Main", kind="analysis", turn="b"),
        dict(state="failed", title="More", kind="analysis", added=True, why="A pattern"),
        dict(state="skipped", title="Extra", kind="literature"),
    ]
    usage = [dict(output=100)]
    return dict(
        seconds=90,
        turns=[
            dict(
                id="a",
                status="complete",
                usage=usage,
                plan=dict(task=dict(state="done", steps=steps)),
            ),
            dict(id="b", status="complete", plan=dict(generated=dict(label="Generated code"))),
            dict(
                id="c",
                status="complete",
                usage=usage,
                plan=dict(generated=dict(kind="report", report=report), task=dict(root="a")),
            ),
        ],
    )


def test_reports_are_shown_beside_the_truth_and_scored_by_verdict(tmp_path):
    question = QUESTIONS[0]
    (tmp_path / f"{question['id']}.json").write_text(json.dumps(record()))
    text = bench.show(question, record())
    assert question["truth"] in text and "ANSWER  B did better." in text
    assert "2. [failed] More" in text and "changed or added: A pattern" in text
    totals = bench.score(QUESTIONS, tmp_path)
    assert (totals["asked"], totals["finished"], totals["steps"], totals["failed"]) == (1, 1, 2, 1)
    # Nothing counts as right until someone has read it.
    assert totals["answers"] == {"not read": 1} and totals["median_output"] == 200
    review = dict(answer="right", problem="found", needless=1, why="Adjusted for severity")
    (tmp_path / "reviews.json").write_text(json.dumps({question["id"]: review}))
    totals = bench.score(QUESTIONS, tmp_path)
    assert (totals["answers"], totals["problems_found"], totals["needless"]) == ({"right": 1}, 1, 1)
    (tmp_path / "reviews.json").write_text(json.dumps({question["id"]: {**review, "why": ""}}))
    with pytest.raises(ValueError, match="reason"):
        bench.score(QUESTIONS, tmp_path)
