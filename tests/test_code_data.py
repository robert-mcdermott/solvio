import json
import random

import pytest

from solvio import code_data, research_tasks
from solvio.code_contract import Result, columns_of, number, rounded
from solvio.models import Turn
from tests.test_code_chat import desk, native_pool, shared  # noqa: F401
from tests.test_research_tasks import block, lead, look, reported  # noqa: F401

PICK = random.Random(5)


def table(header, rows):
    return "\n".join(",".join(map(str, r)) for r in [header, *rows]).encode()


def patients(n=300, *, early=True):
    """People with a day of death only if they died, and days of follow-up for all."""
    rows = []
    for i in range(n):
        died, followed = i % 4 == 0, 400 + 7 * i
        day = (followed // 2 if early else followed) if died else ""
        rows.append([i, 50 + i % 40, int(died), day, followed])
    return table(["id", "marker", "died", "death_day", "followup_days"], rows)


def asked(lost_no=30, lost_yes=1, n=200):
    """People who declined or enrolled, some without an education."""
    rows = []
    for i in range(n):
        yes = i % 2
        lost = i // 2 < (lost_yes if yes else lost_no)
        rows.append(["Yes" if yes else "No", "" if lost else "ABC"[i % 3], 20 + i % 50])
    return table(["enrolled", "education", "score"], rows)


def genes(odd=("FTL", "QSOX1"), n=900, sideways=False):
    rows = [[f"G{i}", *(round(PICK.lognormvariate(1, 1), 3) for _ in range(6))] for i in range(n)]
    rows += [[g, 0, 0, 0, 5000 + i, 6000, 7000] for i, g in enumerate(odd)]
    header = ["gene", "a1", "a2", "a3", "b1", "b2", "b3"]
    if sideways:
        header, *rows = [list(r) for r in zip(header, *rows, strict=True)]
    return table(header, rows)


def found(name, data):
    return code_data.described(name, data).get("look", [])


def answer(*names, excluded=0, file="p.csv"):
    rows = [dict(file=file, read=200, used=200 - excluded, excluded=[])]
    if excluded:
        rows[0]["excluded"] = [dict(reason="missing education", n=excluded)]
    return Result(
        status="answered", rows=rows, estimates=[dict(name=n, value=1.5, p=0.01) for n in names]
    )


def test_a_time_of_death_is_told_apart_from_follow_up():
    (seen,) = found("p.csv", patients())
    assert (seen["kind"], seen["columns"]) == ("time", ["death_day", "died", "followup_days"])
    assert "death_day is filled only where died is 1. In 75 of these 75 rows" in seen["text"]
    # Another event's date once led a model to stop following people there, which lost later deaths.
    assert "This is only about died. It is no reason to stop following" in seen["text"]
    # A time that ends with the death is right for everyone.
    assert not found("p.csv", patients(early=False))


def test_a_program_that_passes_over_the_time_of_death_is_questioned_and_the_reader_told():
    files = [dict(name="p.csv", **code_data.described("p.csv", patients()))]
    wrong = "fit(d['followup_days'], d['died'])"
    right = "t = d['death_day'].fillna(d['followup_days']); fit(t, d['died'])"
    assert "doesn’t read death_day" in code_data.advice(wrong, files)[0]
    warned = code_data.check(wrong, answer("Hazard ratio"), files)
    assert not warned["problems"] and "The program doesn’t read death_day." in warned["warning"]
    for fine in (right, "d['marker'].describe()", "mean(d['followup_days'])"):
        assert not code_data.advice(fine, files)
        assert code_data.check(fine, answer("Hazard ratio"), files) is None


def test_blanks_that_go_with_the_outcome_are_found():
    (seen,) = found("e.csv", asked())
    assert seen["columns"] == ["enrolled", "education"]
    assert "blank for 30 of 100 rows (30%) where enrolled is No" in seen["text"]
    assert "1 of 100 (1%) where it is Yes" in seen["text"]
    # Blanks in both groups alike, and too few to matter.
    assert not found("e.csv", asked(20, 18)) and not found("e.csv", asked(6, 0))
    # “Unknown” is a blank too.
    unknown = asked().replace(b",,", b",Unknown,")
    assert found("e.csv", unknown)[0]["columns"] == ["enrolled", "education"]
    # Empty rows between the data say nothing.
    spaced = asked().replace(b"\n", b"\n,,\n")
    assert "30 of 100 rows (30%)" in found("e.csv", spaced)[0]["text"]
    # Columns with the same blanks share one note.
    twice = b"\n".join(row + b"," + row.split(b",")[1] for row in asked().splitlines())
    (seen,) = found("e.csv", twice.replace(b"score,education", b"score,income"))
    assert seen["columns"] == ["enrolled", "education", "income"]
    assert seen["text"].startswith("education, income are blank for 30 of 100 rows")


def test_the_reader_is_warned_only_if_those_rows_were_left_out():
    files = [dict(name="e.csv", **code_data.described("e.csv", asked()))]
    uses = "fit(d[['enrolled', 'education']])"
    warned = code_data.check(uses, answer("Odds ratio", excluded=31, file="e.csv"), files)
    assert "removes the two groups unequally" in warned["warning"]
    assert code_data.check(uses, answer("Odds ratio", file="e.csv"), files) is None
    other = answer("Odds ratio", excluded=31, file="e.csv")
    assert code_data.check("fit(d['score'], d['enrolled'])", other, files) is None


@pytest.mark.parametrize("sideways", [False, True])
def test_features_that_jump_from_zero_are_found_without_naming_them_to_a_model(sideways):
    data = genes(sideways=sideways)
    (seen,) = found("g.csv", data)
    assert seen["features"] == ["QSOX1", "FTL"] and "2 features are exactly zero" in seen["text"]
    told = json.dumps(columns_of(code_data.described("g.csv", data))["data_problems"])
    assert "FTL" not in told and "exactly zero" in told
    assert "They are QSOX1, FTL." in code_data.with_names(seen)
    # Zeros are common in single cells, and a value just above zero is no jump.
    assert not found("g.csv", genes(odd=[f"X{i}" for i in range(40)], sideways=sideways))
    assert not found("g.csv", genes(odd=(), sideways=sideways))


def test_a_result_led_by_unmeasured_features_is_sent_back_once_and_then_warned_about():
    odd = ("FTL", "QSOX1", "COL1A2", "MIR93")
    files = [dict(name="g.csv", **code_data.described("g.csv", genes(odd)))]
    led = answer("FTL, treated minus control", "QSOX1: log2 change", "COL1A2", "MIR93", "G5")
    assert "report the ten clearest features without them" in code_data.leading(led, files)[0]
    assert "names FTL, QSOX1, COL1A2, MIR93" in code_data.check("", led, files)["warning"]
    few = answer("G5", "G7", "FTL")
    assert not code_data.leading(few, files)
    assert "names FTL. In g.csv this feature is" in code_data.check("", few, files)["warning"]
    assert code_data.check("", answer("G5", "FTL2"), files) is None


def test_ordinary_tables_raise_nothing():
    rows = [[i, "AB"[i % 2], round(PICK.gauss(5, 1), 2), i % 7] for i in range(400)]
    assert not found("t.csv", table(["id", "arm", "change", "visit_day"], rows))
    assert not found("s.csv", b"a,b\n1,2\n3,4\n")
    assert not found("one.csv", b"value\n1\n2\n")
    # A calendar year is not a time to an event.
    rows = [[i, i % 2, 5 if i % 2 else "", 2010 + i % 9] for i in range(100)]
    assert not found("y.csv", table(["id", "died", "death_day", "year"], rows))


def test_a_large_table_is_left_alone(monkeypatch):
    monkeypatch.setattr(code_data, "MAX_ROWS", 100)
    assert not found("p.csv", patients())


@pytest.mark.parametrize(
    "value,kept,text",
    [
        (19434.0, 19434, "19,434"),
        (15104.4, 15104, "15,104"),
        (-1234.5678, -1235, "-1,235"),
        (0.123456, 0.1235, "0.1235"),
        (12.3456, 12.35, "12.35"),
        (2.5e10, 2.5e10, "2.5e+10"),
    ],
)
def test_a_count_is_never_rounded(value, kept, text):
    assert (rounded(value), number(value)) == (kept, text)


ABSENT = [
    dict(name="Age", why="Older people die sooner."),
    dict(name="marker", why="A column holds this."),
]
SURVIVAL = "In trial.csv, does marker go with the time to death (death_day, died)? Use a Cox model."


@pytest.mark.django_db
def test_a_task_names_what_the_files_lack_and_what_may_mislead(lead):  # noqa: F811
    d = lead
    root = Turn.objects.get(pk=d.start().json()["id"])
    # The scripted chat always attaches the same small file. Describe another one in its place.
    root.plan["generated"]["files"][0].update(code_data.described("p.csv", patients()))
    root.save()
    steps = [dict(title="Survival", kind="analysis", question=SURVIVAL)]
    d.script = [block(approach="Use death_day where died is 1.", steps=steps, absent=ABSENT)]
    d.step()
    sent = json.loads(d.sent[-1][0])
    assert "death_day is filled only where died is 1" in sent["files"][0]["data_problems"][0]
    task = look(root)
    # The plan can't call something missing that a column holds.
    assert [a["name"] for a in task["absent"]] == ["Age"]
    assert "death_day" in task["look"][0]["text"] and "plain" not in task["look"][0]
    assert "- Not in the files: Age. Older people die sooner." in root.answer
    d.analysis()
    assert "death_day is filled only where died is 1" in d.sent[-2][0]
    d.decide(next="report")
    honest = "Age isn't in the files, and older people die sooner."
    d.script = [reported(), reported(unsettled=[honest])]
    d.step()
    assert "the files don't hold this: Age" in d.sent[-1][2]
    last = Turn.objects.get(pk=look(root)["report"])
    report = last.plan["generated"]["report"]
    assert report["unsettled"] == [honest] and report["absent"][0]["name"] == "Age"
    assert "**Check in the data**" in last.answer


@pytest.mark.parametrize(
    "text,found",
    [("Ages were not recorded.", True), ("The averages differ.", False), ("", False)],
)
def test_a_missing_fact_counts_as_mentioned_in_any_form(text, found):
    assert research_tasks.mentions(text, "Age") is found
