"""Sequential decisions must be reproducible from the data available at that time."""

import hashlib
import json

import pytest

from solvio import hypothesis_rule as rule


def result(value):
    return dict(
        finding=dict(reasons=["median"]),
        decision=dict(status="refit"),
        output=dict(metrics=[[value, 0, 0, value]]),
    )


class Path:
    def __init__(self, method="groups", count=1):
        self.steps, self.inputs, self.results, self.rounds = [], [], [], []
        self.start = count
        for k in range(count):
            rows = [[i, i % 2 if method == "groups" else i + 5 * k] for i in range(30)]
            payload = json.dumps(rows, separators=(",", ":"))
            step = dict(
                selection=dict(method=method, excluded=0),
                sha256=hashlib.sha256(payload.encode()).hexdigest(),
            )
            if count > 1:
                step["cohort"] = "AB"[k]
            self.steps.append(step)
            self.inputs.append(payload)
            self.results.append(result(1 - 2 * k))

    def menu(self):
        return rule.menu(self.steps, self.inputs, self.results)

    def advance(self, name, *values):
        options, jobs = self.menu()
        choice = [o["test"] for o in options].index(name) + 1 if name else 0
        decision = dict(
            options=options,
            choice=choice,
            status="selected" if choice else "stop" if options else "ineligible",
        )
        self.rounds.append(decision)
        chosen = rule.select(options, jobs, decision, len(self.rounds))
        for (step, data), v in zip(chosen, values, strict=True):
            self.steps.append(step)
            self.inputs.append(data)
            self.results.append(result(v))

    def replay(self):
        return rule.reconstruct(
            self.steps, self.inputs, self.results, self.start, self.rounds, complete=True
        )


def test_followup_evidence_and_independent_tails():
    p = Path()
    p.advance("cap", -1)
    options, _ = p.menu()
    assert [o["test"] for o in options] == ["upper_cap", "lower_cap"]
    assert options[0]["prior"] == [dict(test="cap", outcomes=["reversed"])]
    p.advance("upper_cap", -1)
    assert [o["test"] for o in p.menu()[0]] == ["lower_cap"]
    p.advance("lower_cap", 2)
    assert len(p.replay()) == 3 and p.menu() == ([], [])
    assert json.loads(p.inputs[2])[0] == [0, 0]
    assert json.loads(p.inputs[3])[-1] == [29, 1]
    p.results[1] = result(1)
    with pytest.raises(ValueError, match="Different investigation round"):
        p.replay()
    p.results[1] = result(-1)
    p.rounds.pop()
    with pytest.raises(ValueError, match="Missing investigation round"):
        p.replay()


@pytest.mark.parametrize("v", [1, 0, 1e-15])
def test_no_tail_chasing_without_reversal(v):
    p = Path()
    p.advance("cap", v)
    assert p.menu() == ([], [])
    p.advance(None)
    assert p.rounds[-1]["status"] == "ineligible"
    assert len(p.replay()) == 1
    p.rounds.append(p.rounds[-1])
    with pytest.raises(ValueError, match="Premature"):
        p.replay()


def test_cohort_checks_must_finish_before_next_decision():
    p = Path("curve", 2)
    p.advance("interior", -1, 0)
    options, _ = p.menu()
    assert {o["test"] for o in options} == {"upper_range", "lower_range", "cap", "overlap"}
    assert options[0]["prior"][0]["outcomes"] == ["reversed", "unresolved"]
    p.advance("upper_range", 1, -1)
    p.advance("overlap", 1, -1)
    assert len(p.replay()) == 6
    assert [s["parent"] for s in p.steps[2:]] == [0, 1] * 3
    assert [len(json.loads(s)) for s in p.inputs[2:]] == [24, 24, 27, 27, 25, 25]
    p.results = p.results[:5]
    with pytest.raises(ValueError, match="Premature"):
        p.replay()


def test_rounds_are_bounded_and_optional():
    p = Path("curve")
    p.advance("cap", 1)
    p.advance(None)
    assert len(p.replay()) == 1 and p.rounds[-1]["status"] == "stop"
    p.rounds[-1]["choice"] = False
    with pytest.raises(ValueError, match="Different investigation round"):
        p.replay()
    p.rounds *= 2
    with pytest.raises(ValueError, match="Too many rounds"):
        p.replay()
