"""The reader for large files gives the same facts as the server's own reader for small ones.

It needs PyArrow, which only the analysis image has:

uv run --with pyarrow python -m pytest -q tests/test_large_tables.py
"""

import gzip
import io
import json
import random
import sys
from datetime import date, datetime
from decimal import Decimal

import pytest

from solvio import large_tables
from solvio.code_contract import (
    Group,
    Result,
    count_filled,
    count_groups,
    profile,
    table,
)
from solvio.large_tables import Unreadable, analysed

pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")

TABLES = {
    "plain.csv": "id,arm,score\n1,a,2.5\n2,b,\n3,a,-1e3\n",
    "spaces.csv": " id , arm  name,score\n 1 , a ,NA\n2,b, 7 \n3,A,n/a\n",
    "semicolons.csv": "id;score\n1;2,5\n2;3\n",
    "tabs.tsv": "id\tscore\n1\t2\n2\tnull\n",
    "tabs.csv": "id\tscore\n1\t2\n2\tx\n",
    "none.csv": "dose,n\nNone,1\nlow,none\nhigh,3\nnone,4\n",
    "dates.csv": "seen,mixed\n2020-01-02,1\n1/2/2020,2\n2021-01-01T10:00:00,x\n,3\n",
    "short.csv": "a,b,c\n1,2\n3,4,5\n6,7,8,9\n",
    "blank_lines.csv": "\n,,\na,b,c\n1,2,3\n\n4,5,6\n",
    "breaks.csv": 'a,b\n1,"two\nlines"\n2,"a ""quoted"" word"\n',
    "bom.csv": "\ufeffa,b\n1,2\n",
    "windows.csv": "a,b\r\n1,2\r\n3,4\r\n",
    "same_names.csv": "a,a,b\n1,x,2\n2,y,3\n",
    "one.csv": "a\n1\n\n2\n",
    "empty_column.csv": "a,b\n1,\n2,NaN\n",
    "words.csv": 'a,b\n"1,000",x\n5,Ünï\n',
}


def saved(folder, name, data):
    path = folder / name
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path


@pytest.mark.parametrize("name", TABLES)
@pytest.mark.parametrize("packed", [False, True])
def test_a_table_is_described_as_the_server_describes_it(name, packed, tmp_path):
    data = TABLES[name].encode()
    path = saved(tmp_path, "file", gzip.compress(data) if packed else data)
    found = large_tables.describe(path, name + ".gz" * packed)
    assert found == profile(name, data)


def test_old_encodings_and_wide_tables_agree(tmp_path):
    data = "name,n\nMüller,1\nJosé,2\n".encode("latin-1")
    assert large_tables.describe(saved(tmp_path, "old", data), "old.csv") == profile(
        "old.csv", data
    )
    head = ["sample", *(f"g{i}" for i in range(900)), "batch"]
    rows = [[f"s{r}", *(str(r * i % 7) for i in range(900)), "b"] for r in range(20)]
    data = "\n".join(",".join(r) for r in [head, *rows]).encode()
    found = large_tables.describe(saved(tmp_path, "wide", data), "wide.csv")
    assert found == profile("wide.csv", data) and found["wide"]["columns"] == 902


def test_random_tables_agree(tmp_path, monkeypatch):
    pick = random.Random(4)
    cells = ["", "NA", "none", "None", "1", "2.5", "-3e2", ".5", "x", " y ", "2020-02-03", "a b"]
    # Blocks of a few rows, so that facts are gathered across many of them.
    monkeypatch.setattr(large_tables, "BLOCK", 200)
    for n in range(40):
        width = pick.randint(1, 6)
        chosen = [pick.sample(cells, pick.randint(1, 4)) for _ in range(width)]
        rows = [[pick.choice(c) for c in chosen] for _ in range(60)]
        text = io.StringIO()
        text.write(",".join(f"c{i}" for i in range(width)) + "\n")
        text.writelines(",".join(r) + "\n" for r in rows)
        data = text.getvalue().encode()
        found = large_tables.describe(saved(tmp_path, "t", data), "t.csv")
        assert found == profile("t.csv", data), (n, data)


def test_trouble_late_in_a_file_starts_the_count_again(tmp_path, monkeypatch):
    monkeypatch.setattr(large_tables, "BLOCK", 100)
    data = ("a,b\n" + "1,2\n" * 200 + '3,"x\ny"\n' + "4\n" + "5,6\n").encode()
    found = large_tables.describe(saved(tmp_path, "t", data), "t.csv")
    assert found == profile("t.csv", data) and found["rows"] == 203
    data = ("a,b\n" + "1,2\n" * 200).encode() + "3,Müller\n".encode("latin-1")
    found = large_tables.describe(saved(tmp_path, "t", data), "t.csv")
    assert found == profile("t.csv", data)


@pytest.mark.parametrize("data", ["", "\n\n", "a,b\n"])
def test_empty_tables_are_refused(data, tmp_path):
    with pytest.raises(Unreadable):
        large_tables.describe(saved(tmp_path, "t", data), "t.csv")


GROUPS = "id,arm,sex,score,extra\n" + "".join(
    f"{i},{['drug', 'Drug', 'control'][i % 3]},{'FM'[i % 2]},{'' if i % 5 == 0 else i},"
    f"{'none' if i % 4 == 0 else i}\n"
    for i in range(300)
)


def groups_of(*items):
    return Result.model_validate(
        dict(
            status="answered",
            groups=[dict(label=label, file="t.csv", where=w, n=n) for label, w, n in items],
            estimates=[dict(name="Difference in score", value=1, shuffle=["score"])],
        )
    )


def test_groups_are_counted_as_the_server_counts_them(tmp_path, monkeypatch):
    monkeypatch.setattr(large_tables, "BLOCK", 500)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "out").mkdir()
    result = groups_of(
        ("drug", {"arm": "drug"}, 100),
        ("control women", {"arm": "control", "sex": "F"}, 50),
        ("first", {"id": "1.0"}, 1),
        ("drug, any case", {"arm": "DRUG"}, 160),
        ("extra known", {"arm": "control"}, 3),
        ("no such column", {"dose": "1"}, 5),
        ("no conditions", {}, 5),
    )
    path = saved(tmp_path, "t", GROUPS)
    (tmp_path / "out/result.json").write_text(result.model_dump_json())
    large_tables.count_groups({"t.csv": str(path)})
    found = json.loads((tmp_path / "out/solvio_counts.json").read_text())["t.csv"]
    known = [g for g in result.groups if g.where and "dose" not in g.where]
    assert found.pop(0) == dict(where={"dose": "1"}, each="", least=1, alike=None)
    assert [f["where"] for f in found] == [g.where for g in known]
    for f, g in zip(found, known, strict=True):
        n = count_groups("t.csv", GROUPS.encode(), [g])[0]
        assert n == (f["exact"] if f["exact"] == g.n else f["alike"])
        sets = analysed(result, g, table("t.csv", GROUPS.encode())[0])
        if g.n not in (f["exact"], f["alike"]):
            fits = count_filled("t.csv", GROUPS.encode(), [g], [sets])[0]
            assert f["filled"] == [[sorted(s), k] for s, k in zip(sets, fits, strict=True)]
    assert sum(bool(f["filled"]) for f in found) == 2


def test_a_parquet_file_is_described_and_written_as_text(tmp_path):
    columns = {
        "id": pa.array([1, 2, None]),
        "dose": pa.array([0.5, float("nan"), 2.0]),
        "arm": pa.array(["a", "None", "b"]),
        "coded": pa.array(["x", "y", "x"]).dictionary_encode(),
        "day": pa.array([date(2020, 1, 1), None, date(2020, 1, 3)]),
        "at": pa.array([datetime(2020, 1, 1, 5)] * 3),
        "died": pa.array([True, False, None]),
        "price": pa.array([Decimal("1.20"), Decimal("3.40"), None]),
        "__index_level_0__": pa.array([0, 1, 2]),
    }
    path = tmp_path / "t"
    pq.write_table(pa.table(columns), path)
    found = large_tables.describe(path, "t.parquet")
    facts = {c["name"]: (c["type"], c["blank"], c["distinct"]) for c in found["columns"]}
    assert found["rows"] == 3 and facts == {
        "id": ("number", 1, 2),
        "dose": ("number", 1, 2),
        "arm": ("text", 0, 3),
        "coded": ("text", 0, 2),
        "day": ("date", 1, 2),
        "at": ("date", 0, 1),
        "died": ("text", 1, 2),
        "price": ("number", 1, 2),
    }
    assert large_tables.to_text(path, tmp_path / "t.csv.gz")
    text = gzip.decompress((tmp_path / "t.csv.gz").read_bytes())
    header, rows = table("t.csv", text)
    assert header == list(facts) and list(rows)[0][:3] == ["1", "0.5", "a"]
    again = profile("t.csv", text)
    kinds = {c["name"]: c["type"] for c in again["columns"]}
    assert kinds == {n: f[0] for n, f in facts.items()}


def test_large_or_nested_parquet_files_stay_as_they_are(tmp_path, monkeypatch):
    path, target = tmp_path / "t", tmp_path / "t.csv.gz"
    pq.write_table(pa.table({"id": [1, 2], "all": [[1, 2], [3]]}), path)
    found = large_tables.describe(path, "t.parquet")
    assert found["columns"][1]["type"] == "list of values"
    assert not large_tables.to_text(path, target) and not target.exists()
    pq.write_table(pa.table({"id": list(range(1000))}), path)
    monkeypatch.setattr(large_tables, "MAX_PLAIN", 100)
    assert not large_tables.to_text(path, target) and not target.exists()


def test_a_damaged_file_does_not_stop_the_others(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "in").mkdir()
    (tmp_path / "out").mkdir()
    files = {
        "a": ["bad.parquet", str(saved(tmp_path, "bad", "PAR1 no"))],
        "b": ["cut.csv.gz", str(saved(tmp_path, "cut", gzip.compress(b"a,b\n1,2\n" * 99)[:-20]))],
        "c": ["good.csv", str(saved(tmp_path, "good", "a,b\n1,2\n"))],
    }
    large_tables.describe_all(files)
    found = json.loads((tmp_path / "out/files.json").read_text())
    assert "damaged" in found["a"]["unreadable"] and found["b"]["unreadable"]
    assert found["c"]["rows"] == 1 and "good.csv: 1" in capsys.readouterr().out


def test_nothing_from_solvio_is_needed_on_a_worker():
    text = open(large_tables.__file__, encoding="utf-8").read()
    assert "from ." not in text and "import solvio" not in text and "pydantic" not in text
    assert sys.modules["solvio.large_tables"].MAX_PLAIN == 50_000_000
    assert Group(label="x", n=1).without_blanks_in == []
