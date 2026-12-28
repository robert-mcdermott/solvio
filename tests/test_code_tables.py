"""Row-by-row comparison of the tables that two programs built."""

import random

import pytest

from solvio import code_tables

HEAD = ("patient_id", "arm", "age", "crp", "died")


def people(n=40, seed=1):
    pick = random.Random(seed)
    return [
        [f"P{i:03}", pick.choice(["placebo", "treated"]), pick.randint(30, 80),
         round(pick.uniform(0.2, 90), 3), pick.choice([0, 1])]
        for i in range(1, n + 1)
    ]  # fmt: skip


def text(rows, head=HEAD, mark=","):
    lines = [head, *rows]
    return "\n".join(mark.join("" if c is None else str(c) for c in r) for r in lines).encode()


def compare(mine, theirs, head=HEAD, other=None):
    return code_tables.compare("people.csv", text(mine, head), text(theirs, other or head))


def test_the_same_table_passes_in_another_order():
    rows = people()
    found = compare(rows, rows[::-1])
    assert found["name"] == code_tables.MATCHES and not found["problems"]
    assert found["note"] == "40 rows and 5 columns compared, matched by patient_id."
    turned = [r[::-1] for r in rows]
    assert not compare(rows, turned, other=HEAD[::-1])["problems"]


def test_values_joined_to_the_wrong_rows_are_found():
    rows = people()
    # The row count, the mean and the set of values are all still right.
    wrong = [[*r[:3], rows[(i + 1) % 40][3], r[4]] for i, r in enumerate(rows)]
    (problem,) = compare(wrong, rows)["problems"]
    assert problem == (
        f"crp differs in 40 of 40 rows. For patient_id P001 it is {rows[1][3]} here and "
        f"{rows[0][3]} in the second table."
    )


def test_labels_that_were_swapped_are_not_a_new_coding():
    rows = people()
    swap = dict(placebo="treated", treated="placebo")
    found = compare([[r[0], swap[r[1]], *r[2:]] for r in rows], rows)
    assert "arm differs in 40 of 40 rows" in found["problems"][0]
    coded = [[r[0], int(r[1] == "treated"), *r[2:]] for r in rows]
    found = compare(rows, coded)
    assert not found["problems"] and (
        "arm is written differently: placebo here is 0 there, treated here is 1 there."
        in found["note"]
    )


def test_two_sets_of_numbers_are_never_a_new_coding():
    rows = people()
    shifted = [[*r[:4], r[4] + 1] for r in rows]
    assert "died differs in 40 of 40 rows" in compare(rows, shifted)["problems"][0]


def test_a_join_that_multiplies_rows_is_named():
    rows = people()
    found = compare([*rows, [*rows[6][:3], 1.234, 0], rows[8]], rows)
    assert found["problems"][0] == "people.csv has 42 rows here and 40 in a second program’s table."
    assert found["problems"][1] == (
        "patient_id P007 has 2 rows here and 1 in the second table. The same goes for 1 more."
    )


def test_lost_rows_are_named():
    rows = people()
    found = compare(rows[:-4], rows)
    assert found["problems"][1] == (
        "4 rows are only in the second table: patient_id P037; patient_id P038; patient_id P039; …"
    )
    # The same number of rows, and one of them is another person.
    other = [["P900", *rows[0][1:]], *rows[1:]]
    found = compare(other, rows)
    assert [p.split(":")[0] for p in found["problems"]] == [
        "1 row is only here",
        "1 row is only in the second table",
    ]


def test_a_partner_that_was_not_found_is_a_difference():
    rows = people()
    lost = [[*r[:3], None if i < 3 else r[3], r[4]] for i, r in enumerate(rows)]
    (problem,) = compare(lost, rows)["problems"]
    assert problem.startswith("crp differs in 3 of 40 rows. For patient_id P001 it is blank here")


@pytest.mark.parametrize(
    "change",
    [
        lambda r: [*r[:3], round(r[3], 1), r[4]],
        lambda r: [*r[:3], f"{r[3]:.4g}", r[4]],
        lambda r: [r[0], r[1], f"{r[2]}.0", r[3], bool(r[4])],
        lambda r: [r[0].replace("P0", "p-"), *r[1:]],
        lambda r: [f"{r[0]} ", *r[1:]],
    ],
)
def test_spelling_and_rounding_are_not_differences(change):
    rows = people()
    assert not compare([change(r) for r in rows], rows)["problems"]


def test_blanks_and_dates_can_be_written_in_more_than_one_way():
    head = ("sample", "taken", "dose", "level")
    mine = [["a", "2026-01-02", "none", "NA"], ["b", "2026-01-03", "5 mg", "None"],
            ["c", "", "10 mg", "2.5"]]  # fmt: skip
    theirs = [["a", "2026-01-02 00:00:00", "none", ""], ["b", "2026-01-03T00:00:00", "5 mg", "nan"],
              ["c", "NaT", "10 mg", "2.50"]]  # fmt: skip
    assert not compare(mine, theirs, head)["problems"]
    # pandas reads a group named “none” as a blank.
    theirs[0][2] = ""
    assert "dose differs in 1 of 3 rows" in compare(mine, theirs, head)["problems"][0]


def test_repeated_visits_are_matched_by_two_columns():
    head = ("platelets", "subject", "visit", "ldl")
    pick = random.Random(3)
    rows = [[100 + 7 * i, f"S{i // 4}", i % 4, round(pick.uniform(60, 190), 1)] for i in range(80)]
    pick.shuffle(rows)
    found = compare(rows, sorted(rows), head)
    assert "matched by subject and visit" in found["note"] and not found["problems"]
    wrong = [[*r[:3], r[3] + 5 * (r[2] == 2)] for r in rows]
    found = compare(wrong, rows, head)
    assert "ldl differs in 20 of 80 rows. For subject S" in found["problems"][0]


def test_rows_without_an_id_are_counted_in_any_order():
    head = ("arm", "score")
    rows = [["A", 1.25], ["A", 1.25], ["B", 3.5], ["B", 4.0]]
    found = compare(rows, rows[::-1], head)
    assert not found["problems"] and "no column tells the rows apart" in found["note"]
    (problem,) = compare(rows, [["B", 1.25], *rows[1:]], head)["problems"]
    assert problem == "1 row here has no equal in the second table, and 1 row there has none here."


def test_columns_that_only_one_table_has_are_named():
    rows = people()
    found = compare(rows, [r[:3] for r in rows], other=HEAD[:3])
    assert not found["problems"]
    assert "doesn’t have them: crp, died." in found["note"]
    assert compare(rows, [["x"]], other=("other",))["skipped"]
    assert code_tables.compare("people.csv", text(rows), b"")["skipped"]


def test_row_numbers_from_r_and_pandas_are_ignored():
    rows = people()
    numbered = [[i, *r] for i, r in enumerate(rows)]
    for label in ("", "Unnamed: 0"):
        found = compare(rows, numbered[::-1], other=(label, *HEAD))
        assert not found["problems"] and "5 columns" in found["note"]


def test_long_entries_and_many_differences_are_kept_short():
    head = ("id", *(f"m{chr(97 + i)}" for i in range(12)))
    rows = [[f"s{i}", *["x" * 500] * 12] for i in range(5)]
    found = compare(rows, [[r[0], *["y"] * 12] for r in rows], head)
    assert len(found["problems"]) == 4 and max(map(len, found["problems"])) < 200
    assert found["problems"][-1] == "Also different: md, me, mf, mg, mh, …"


def test_a_large_table_is_compared_quickly():
    import time

    rows = people(100_000)
    data, turned = text(rows), text(rows[::-1])
    began = time.monotonic()
    assert not code_tables.compare("people.csv", data, turned)["problems"]
    assert time.monotonic() - began < 20


def test_the_second_program_is_told_columns_and_never_counts():
    rows, about = people(), "One row per patient. It keeps 40 patients."
    said = code_tables.asked("people.csv", text(rows), about, {40})
    assert (
        '["patient_id", "arm", "age", "crp", "died"]. About its rows: One row per patient.' in said
    )
    assert "40" not in said and "P001" not in said
    wide = text([range(100)], [f"g{i}" for i in range(100)])
    told = code_tables.asked("a.csv", wide, "", set())
    assert '"g59"] and 40 more, which the question describes' in told


def test_what_keeps_a_table_from_being_compared():
    rows = people()
    assert "was not written" in code_tables.lacking("people.csv", text(rows), None)[0]
    short = text([r[:3] for r in rows], HEAD[:3])
    assert code_tables.lacking("people.csv", text(rows), short) == [
        "out/people.csv has no column named crp, died."
    ]
    assert not code_tables.lacking("people.csv", text(rows), text(rows))
    assert "has no rows" in code_tables.lacking("people.csv", text(rows), text([]))[0]
    unmatched = text([[*r[:3], None, r[4]] for r in rows])
    assert (
        "every row is blank in crp." in code_tables.lacking("people.csv", text(rows), unmatched)[0]
    )
    assert not code_tables.lacking("people.csv", unmatched, unmatched)


def test_labels_that_both_programs_made_up_are_only_noted():
    head = ("id", "arm", "status")
    mine = [[f"s{i}", "AB"[i % 2], ["ok", "ok", "low", "twice"][i % 4]] for i in range(24)]
    theirs = [[*r[:2], "usable" if r[2] == "ok" else "low"] for r in mine]
    files = {"raw.csv": text([r[:2] for r in mine], head[:2])}

    def check(a, b):
        return code_tables.compare("t.csv", text(a, head), text(b, head), files)

    found = check(mine, theirs)
    assert not found["problems"]
    assert "status is written differently: ok here is usable there" in found["note"]
    # The same two labels in other rows are a difference, whoever chose them.
    flipped = [[*r[:2], "low" if r[2] == "usable" else "usable"] for r in theirs]
    assert "status differs in 24 of 24 rows" in check(theirs, flipped)["problems"][0]
    # So is a made-up label that stands for something else in one row.
    odd = [[*r[:2], "low" if i == 4 else r[2]] for i, r in enumerate(theirs)]
    assert "status differs in 1 of 24 rows" in check(mine, odd)["problems"][0]
    # Without the files, nobody knows which labels were made up.
    assert code_tables.compare("t.csv", text(mine, head), text(theirs, head))["problems"]
    # A label from a file has a meaning that a program can't change.
    third = [[r[0], "C" if i < 3 else r[1], r[2]] for i, r in enumerate(mine)]
    assert "arm differs in 3 of 24 rows" in check(third, mine)["problems"][0]


def test_two_measurements_at_one_visit_are_compared_within_the_visit():
    head = ("subject", "week", "arm", "il6")
    rows = [[f"PT-{i // 6:03}", (i // 2) % 3, "AB"[i // 6 % 2], 1.5 + i * 0.37] for i in range(60)]
    rows = [r for i, r in enumerate(rows) if i % 5]
    spelled = [[r[0].lower().replace("-", ""), *r[1:3], round(r[3], 1)] for r in rows]
    found = compare(rows, spelled[::-1], head)
    assert not found["problems"] and "matched by subject and week" in found["note"]
    wrong = [[*r[:3], r[3] + 9 * (r[0] == "PT-004")] for r in rows]
    found = compare(wrong, spelled, head)
    count = sum(r[0] == "PT-004" for r in rows)
    assert (
        f"il6 differs in {count} of 48 rows. For subject PT-004 and week 0" in found["problems"][0]
    )
    assert (
        "has 2 rows here and 1 in" in compare(rows, spelled[:1] + spelled[2:], head)["problems"][1]
    )


def test_a_number_of_digits_is_rounding_and_a_larger_gap_is_not():
    pick = random.Random(5)
    exact = [[f"d{i}", pick.uniform(0.001, 5000)] for i in range(200)]
    kept = [[i, f"{v:.6g}"] for i, v in exact]
    assert not compare(kept, exact, ("donor", "cd4"))["problems"]
    off = [[i, f"{v * 1.0002:.6g}"] for i, v in exact]
    assert "cd4 differs in 200 of 200 rows" in compare(off, exact, ("donor", "cd4"))["problems"][0]


def test_several_cuts_of_one_plot_are_compared_within_the_plot():
    head = ("plot", "harvested", "biomass")
    pick = random.Random(6)
    rows = [
        [f"N{i // 6}", f"2025-07-{1 + i // 3 % 2:02}", pick.randint(30, 300)] for i in range(180)
    ]
    again = [[r[0].lower(), *r[1:]] for r in rows[::-1]]
    assert not compare(rows, again, head)["problems"]
    again[7][2] += 40
    assert compare(rows, again, head)["problems"][0].startswith("biomass differs in ")


def test_a_column_that_went_wrong_as_a_whole_is_named():
    head = ("plot", "block", "biomass")
    rows = [[f"N{i // 3}", "ab"[i % 2], 30 + i % 9] for i in range(60)]
    # In pandas, table.plot is a method and never the column.
    broken = [
        ["<pandas.plotting._core.PlotAccessor object at 0x7e36369c9430>", *r[1:]] for r in rows
    ]
    assert compare(rows, broken, head)["problems"] == [
        "No entry of plot is in both tables, such as N0 here and "
        "<pandas.plotting._core.PlotAccessor obj… in the second table.",
        "60 rows here have no equal in the second table, and 60 rows there have none here.",
    ]
