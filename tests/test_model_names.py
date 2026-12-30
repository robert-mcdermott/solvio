"""Everything a model made for a researcher says which model made it."""

from types import SimpleNamespace

from solvio.code_chat import provenance, writer
from solvio.research_report import blocks, markdown


def asked(reviewer=None, **plan):
    return SimpleNamespace(model="model-a", reviewer=reviewer, plan={"generated": plan})


def test_each_program_names_the_model_that_wrote_it():
    turn = asked(reviewer={"model": "model-b"})
    assert [writer(turn, p) for p in ("", "repeat", "second")] == ["model-a", "model-a", "model-b"]
    assert writer(asked(), "second") == "model-a"
    # Preparing a method: this model made the example, another one wrote the saved program.
    turn = asked(kind="method", writer="model-c")
    assert [writer(turn, p) for p in ("example", "trial")] == ["model-a", "model-c"]
    # A saved method runs without the model that is selected now.
    turn = asked(method={"writer": "model-c"})
    assert [writer(turn, p) for p in ("", "repeat")] == ["model-c", "model-c"]
    # Results saved before this was recorded name nobody and never the wrong model.
    assert writer(asked(method={})) == "" and writer(asked(kind="method"), "trial") == ""


def test_the_text_of_an_answer_names_the_model():
    assert provenance({}, "model-a") == (
        "model-a wrote this program for the question. No person has reviewed it."
    )
    method = dict(name="Two arms", version=2)
    old = provenance({"method": method}, "model-a")
    assert old.endswith("version 2. No model was used for this answer.") and "model-a" not in old
    new = provenance({"method": method | {"writer": "model-c"}}, "model-a")
    assert "model-c wrote its program. No model was used for this answer." in new


def test_a_report_names_who_planned_and_who_wrote():
    report = dict(answer="B did better.", findings=[], unsettled=[], next=[], tests=0, removed=0)
    task = dict(steps=[], notes=[], approach="")
    same = markdown(blocks(report, task, "model-a", "model-a"))
    assert "model-a planned the steps and wrote this summary." in same
    two = markdown(blocks(report, task, "model-a", "model-b"))
    assert "model-a planned the steps and model-b wrote this summary." in two
