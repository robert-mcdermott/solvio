"""Reading the donors of single-cell datasets from a part of the file."""

import asyncio
import struct
from array import array

import httpx
import pytest

from solvio import cellxgene, geo_files, hdf5
from solvio.geo_records import Unusable
from tests.cell_samples import DATASET, FILE, Cells, listed


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(geo_files, "WAIT", 0)
    return Cells()


def run(server, work):
    async def working():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            return await work(client)

    return asyncio.run(working())


def study(server, **more):
    about = cellxgene.entry(listed(**more), "Kidneys of made-up people.")
    return run(server, lambda client: cellxgene.read_study(client, about))


# The file


def part(data):
    return lambda at, size: data[at : at + size]


def test_the_columns_of_a_file_are_read():
    obs = hdf5.File(part(FILE)).root["obs"]
    donor = obs["donor_id"]
    codes = donor["codes"].numbers()
    names = donor["categories"].texts()
    assert len(codes) == 724 and names[0] == "A01" and len(names) == 22
    assert list(donor["codes"].numbers(first=True)) == list(
        codes[: len(donor["codes"].numbers(first=True))]
    )
    assert "condition" in obs and "nothing" not in obs


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"PK\x03\x04" + bytes(200),
        FILE[:3000],
        FILE[:8] + b"\x09" + FILE[9:],
        FILE[:24] + struct.pack("<Q", 64) + FILE[32:],
    ],
)
def test_a_damaged_or_other_file_is_refused(data):
    with pytest.raises(Unusable, match="record"):
        cellxgene.table_of(part(data))


def test_no_damage_makes_the_reader_hang_or_crash():
    # A changed byte gives another value or a refusal, but no other error.
    refused = 0
    for at in range(0, 6000, 7):
        data = FILE[:at] + bytes([FILE[at] ^ 0xFF]) + FILE[at + 1 :]
        try:
            cellxgene.table_of(part(data))
        except Unusable:
            refused += 1
    assert 0 < refused < 800


# The donors


class Column:
    """A column of the table of cells as the file reader gives it."""

    def __init__(self, values):
        self.names = sorted({v for v in values if v is not None})
        self.parts = {"categories": Texts(self.names), "codes": Codes(self.names, values)}

    def __getitem__(self, name):
        return self.parts[name]


class Texts:
    parts, type = None, ("text",)

    def __init__(self, names):
        self.names = names

    def texts(self):
        return self.names


class Codes:
    parts, type = None, ("number",)

    def __init__(self, names, values):
        self.values = array("h", (-1 if v is None else names.index(v) for v in values))

    def numbers(self, first=False):
        return self.values[:2] if first else self.values


def donors(**columns):
    class Obs:
        parts = {name: Column(values) for name, values in columns.items()}

    keys, facts, rows, kinds = cellxgene.people(Obs)
    return keys, facts, sorted(rows, key=lambda r: [r[k] for k in keys]), kinds


# Ten cells of two donors. The first gave two tissues.
WHO = ["D1"] * 6 + ["D2"] * 4
WHERE = ["cortex"] * 3 + ["medulla"] * 3 + ["cortex"] * 4


def test_a_donor_with_two_tissues_has_a_row_for_each():
    keys, facts, rows, _ = donors(
        donor_id=WHO * 3, tissue=WHERE * 3, sex=(["male"] * 6 + ["female"] * 4) * 3
    )
    assert keys == ["donor_id", "tissue"]
    assert rows == [
        {"donor_id": "D1", "tissue": "cortex", "sex": "male", "number of cells": "9"},
        {"donor_id": "D1", "tissue": "medulla", "sex": "male", "number of cells": "9"},
        {"donor_id": "D2", "tissue": "cortex", "sex": "female", "number of cells": "12"},
    ]
    assert facts == ["donor_id", "sex", "tissue", "number of cells"]


def test_what_differs_between_the_cells_of_a_donor_is_no_fact():
    _, facts, rows, _ = donors(
        donor_id=WHO * 3,
        cluster=[str(n % 3) for n in range(30)],
        smoker=(["yes"] * 6 + ["no"] * 4) * 3,
        cell_type=(["T cell", "B cell"] * 5) * 3,
    )
    assert "cluster" not in facts and "cell_type" not in facts
    assert [r["smoker"] for r in rows] == ["yes", "no"]


def test_two_methods_for_one_donor_are_both_written_down():
    _, _, rows, _ = donors(donor_id=WHO * 3, assay=(["10x", "Smart"] * 5) * 3)
    assert rows[0]["assay"] == "10x; Smart"


def test_a_fact_that_is_blank_for_some_cells_still_holds_for_the_donor():
    _, _, rows, _ = donors(donor_id=WHO * 3, smoker=(["yes", None] + ["yes"] * 4 + [None] * 4) * 3)
    assert rows[0]["smoker"] == "yes" and "smoker" not in rows[1]


def test_a_column_of_another_form_is_left_out():
    class Nullable:
        parts = {"values": Codes([1], [1] * 30), "mask": Codes([1], [1] * 30)}

        def __getitem__(self, name):
            return self.parts[name]

        def __contains__(self, name):
            return name in self.parts

    class Obs:
        parts = {"donor_id": Column(WHO * 3), "sample_id": Nullable(), "batch": Nullable()}

    keys, facts, rows, _ = cellxgene.people(Obs)
    assert (keys, len(rows)) == (["donor_id"], 2)
    assert not {"sample_id", "batch"} & set(facts)


def test_kinds_of_cells_are_counted_with_their_donors():
    kinds = donors(donor_id=WHO, cell_type=["T cell"] * 5 + ["B cell"] + ["T cell"] * 4)[3]
    assert kinds == [["T cell", 9, 2], ["B cell", 1, 1]]


def test_a_dataset_without_donors_is_refused():
    with pytest.raises(Unusable, match="donors"):
        donors(sample_id=["a", "b"])


def test_a_file_without_donors_says_so(server, monkeypatch):
    monkeypatch.setattr(cellxgene, "DONOR", "participant")
    with pytest.raises(Unusable, match="donors"):
        study(server)


# The service


def test_a_record_counts_the_donors_of_the_file(server):
    record = study(server)
    assert record["donors"] == 37 and record["cells"] == 724
    assert record["tables"][0]["keys"] == ["donor_id", "sample_id"]
    cells = [int(s["facts"]["number of cells"]) for s in record["samples"]]
    assert sum(cells) == 724 and len(cells) == len({s["sample"] for s in record["samples"]})
    assert {s["facts"].get("condition") for s in record["samples"]} == {"Cohort A", "Cohort B"}


def test_only_parts_of_a_large_file_are_read(server, monkeypatch):
    monkeypatch.setattr(cellxgene, "BLOCK", 2048)
    study(server)
    asked = [r.headers["range"] for r in server.requests]
    assert len(asked) == len(set(asked)) > 3
    sizes = [int(b) - int(a) + 1 for a, b in (r.removeprefix("bytes=").split("-") for r in asked)]
    assert sum(sizes) < len(FILE)


def test_a_file_that_needs_too_much_reading_is_refused(server, monkeypatch):
    monkeypatch.setattr(cellxgene, "MAX_READ", 1000)
    with pytest.raises(Unusable, match="record"):
        study(server)


def test_a_server_that_ignores_the_part_is_refused(server):
    whole = server.__call__
    with pytest.raises(Unusable, match="record"):
        run(
            lambda request: httpx.Response(200, content=whole(request).stream.data),
            lambda client: cellxgene.read_study(client, cellxgene.entry(listed(), "")),
        )


def test_a_lost_connection_is_tried_again(server):
    server.away = True
    with pytest.raises(httpx.HTTPStatusError):
        study(server)
    assert len(server.requests) == 3


def test_only_datasets_with_a_file_are_listed(server):
    strange = listed("0a1b2c3d-0000-4000-8000-0000000000ff")
    strange["assets"][0]["url"] = "https://example.org/cells.h5ad"
    server.datasets = [listed(), listed("x", assets=[]), listed("y", tombstone=True), strange]
    (one,) = run(server, cellxgene.read_list)
    assert one["key"] == DATASET and one["text"] == "Kidneys of made-up people."
    assert (one["year"], one["paper"]) == ("2021", "Doe et al. (2021) Made-up Journal")
    assert one["disease"] == ["chronic kidney disease", "normal"]
    # “unknown” is nobody.
    assert cellxgene.entry(listed(donor_id=["A", "unknown", "pooled"]), "")["donors"] == 1


def test_no_request_says_who_asks(server):
    study(server)
    for r in server.requests:
        assert r.url.host == "datasets.cellxgene.cziscience.com"
        assert set(r.headers) <= {"host", "user-agent", "accept-encoding", "range"}


@pytest.mark.parametrize(
    "title,group,shown",
    [
        ("All Cells", "An atlas of leukemia", "All Cells · An atlas of leukemia"),
        ("Cells of the healthy kidney", "An atlas of the kidney", "Cells of the healthy kidney"),
        ("Tabula Sapiens - Immune", "Tabula Sapiens", "Tabula Sapiens - Immune"),
        ("Microglia", "", "Microglia"),
        ("", "An atlas of leukemia", "abc · An atlas of leukemia"),
    ],
)
def test_a_short_name_gets_the_name_of_its_collection(title, group, shown):
    assert cellxgene.named({"key": "abc", "title": title, "group": group}) == shown
