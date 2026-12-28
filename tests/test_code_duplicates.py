import pytest

from solvio import code_duplicates
from solvio.code_contract import Result

FILE = b"plate,well,signal\n1,A1,5.0\n1,A2,5.0\n1,A2,5.0\n2,A1,7.0\n2,A2,9.0\n"


def made(reason="duplicate rows", n=1, estimates=(dict(name="Mean", value=10, low=8, high=12),)):
    rows = [dict(file="in/p.csv", read=5, used=5 - n, excluded=[dict(reason=reason, n=n)])]
    return Result(status="answered", rows=rows, estimates=list(estimates))


@pytest.mark.parametrize(
    "reason",
    [
        "duplicate records",
        "Duplicated sample",
        "exact copies",
        "copied row",
        "repeated records",
        "de-duplicated by patient",
        "same visit entered twice",
        "identical rows",
    ],
)
def test_reasons_that_mean_a_duplicate(reason):
    assert code_duplicates.removed(made(reason)) == {"p.csv": 1}


@pytest.mark.parametrize(
    "reason",
    [
        "missing signal",
        "repeated header rows",
        "duplicate header",
        "repeated measurements averaged",
        "no copy number",
        "not in the first visit",
    ],
)
def test_reasons_that_do_not(reason):
    result = made(reason)
    assert code_duplicates.removed(result) == {}
    assert not code_duplicates.advice(result, {"p.csv": FILE})
    assert code_duplicates.check(result, {"p.csv": FILE}) is None


def test_the_file_shows_how_many_rows_are_copies():
    assert code_duplicates.copies("p.csv", FILE) == 1
    one, three = (code_duplicates.advice(made(n=n), {"p.csv": FILE})[0] for n in (1, 3))
    assert one.startswith("1 row of p.csv was removed as duplicates. Equal values")
    assert "Only 1 of the file’s rows repeat an earlier one" in three
    assert "at least 2 may be a separate measurement" in three
    none = code_duplicates.advice(made(n=2), {"p.csv": b"a,b\n1,2\n1,3\n2,2\n"})[0]
    assert "No row of the file repeats another in every column, so they may be" in none


def test_a_removed_upload_only_loses_the_facts():
    found = code_duplicates.check(made(), None)
    assert found["warning"].startswith(
        "1 row of p.csv was removed as duplicates. The program didn’t"
    )


@pytest.mark.parametrize(
    ("kept", "warns"), [(10, False), (10.15, False), (10.5, True), (-10, True)]
)
def test_a_reader_is_warned_only_if_the_result_moves(kept, warns):
    result = made(estimates=[dict(name="Mean", value=10, low=8, high=12, with_duplicates=kept)])
    assert not code_duplicates.advice(result, {"p.csv": FILE})
    found = code_duplicates.check(result, {"p.csv": FILE})
    assert not found["problems"] and ("warning" in found) == warns
    if not warns:
        assert "hardly change" in found["note"]


def test_results_that_answer_the_question_need_both_values():
    count = dict(name="Patients", value=5)
    mean = dict(name="Mean", value=10, low=8, high=12)
    assert (
        code_duplicates.advice(made(estimates=[count, mean | {"with_duplicates": 10}]), None) == []
    )
    assert code_duplicates.advice(made(estimates=[count | {"with_duplicates": 6}, mean]), None)
    # Without a test or an interval, every number counts.
    assert code_duplicates.advice(made(estimates=[count]), None)


def test_a_long_list_of_changes_is_cut():
    estimates = [dict(name=f"M{i}", value=1, with_duplicates=2) for i in range(5)]
    text = code_duplicates.check(made(estimates=estimates), None)["warning"]
    assert "M2: 2 instead of 1; and 2 more. Check" in text and "M3" not in text


RECORDS = b"record_id,site,crp\n7,A,5.5\n8,A,5.5\n8,A,5.5\n9,B,6.1\n"


def test_a_repeated_record_number_proves_a_copy():
    result = made(estimates=[dict(name="Mean", value=10, with_duplicates=20)])
    assert not code_duplicates.advice(made(), {"p.csv": RECORDS})
    found = code_duplicates.check(result, {"p.csv": RECORDS})
    assert "warning" not in found and "“record_id” of p.csv differs in all others" in found["note"]


@pytest.mark.parametrize(
    ("data", "n"),
    [
        (FILE, 1),
        (RECORDS, 2),
        # The same number on two different rows shows that it doesn't number them.
        (RECORDS + b"7,B,9.9\n", 1),
        # A reading that happens to differ everywhere proves nothing, nor does a sample's name.
        (b"reading\n5.1\n5.2\n5.2\n5.3\n", 1),
        (b"sample,ct\nS1,17.1\nS2,18.0\nS2,18.0\nS3,17.4\n", 1),
        (b"id,ct\n1,17.1\n1,17.1\n", 1),
    ],
)
def test_anything_less_is_no_proof(data, n):
    assert code_duplicates.advice(made(n=n), {"p.csv": data})
    assert "warning" in code_duplicates.check(made(n=n), {"p.csv": data})


def test_every_file_needs_its_own_proof():
    left = [dict(reason="duplicate", n=1)]
    rows = [dict(file=f, read=5, used=4, excluded=left) for f in ("a.csv", "b.csv")]
    result = Result(status="answered", rows=rows, estimates=[dict(name="Mean", value=1)])
    assert not code_duplicates.advice(result, {"a.csv": RECORDS, "b.csv": RECORDS})
    assert code_duplicates.advice(result, {"a.csv": RECORDS, "b.csv": FILE})


def test_a_disagreement_names_duplicates_that_only_one_program_removed():
    kept = made("missing signal")
    assert "Only the second program removed 1 row of p.csv" in code_duplicates.explains(
        kept, made()
    )
    assert not code_duplicates.explains(made(), made()) + code_duplicates.explains(made(), kept)
