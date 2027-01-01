"""Reading GEO records: facts, layouts of tables, and what can't be used."""

import csv
import gzip
import json
import subprocess
import sys

import httpx
import pytest
from asgiref.sync import async_to_sync

from solvio import geo_files, geo_tables
from solvio import geo_records as geo
from solvio.geo_records import Unusable
from tests.geo_samples import ANNOT, HUMAN, Server, numbers, people, series


@pytest.fixture
def server(monkeypatch):
    async def now():
        pass

    monkeypatch.setattr(geo_files, "pace", now)
    return Server()


def study(server, accession):
    async def read():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            return await geo_files.read_study(client, accession)

    return async_to_sync(read)()


def read(text, accession="GSE900001"):
    return geo.combine(accession, [geo.read_matrix(text)])


def convert(tmp_path, kind, content, samples, **more):
    source = tmp_path / "values"
    source.write_bytes(content.encode() if isinstance(content, str) else content)
    genes = tmp_path / "genes"
    genes.write_text(ANNOT)
    task = dict(kind=kind, values=str(source), samples=samples, genes=str(genes))
    facts = geo_tables.convert({**task, "out": str(tmp_path / "out.gz"), "most": 10**8, **more})
    with gzip.open(tmp_path / "out.gz", "rt") as made:
        return facts, list(csv.reader(made))


# Records


def test_facts_belong_to_their_sample_even_when_lines_are_not_aligned():
    record = read(
        series(
            "GSE900001",
            people(3),
            facts=[
                ["smoking: current", "age: 61", "smoking: never"],
                ["Age: 48", "smoking: former: quit 2001", ""],
                ["stage II", "", "note: a"],
                ["", "", "note: b"],
            ],
        )
    )
    assert record["facts"] == ["smoking", "Age", "characteristics", "note"]
    first, second, third = (s["facts"] for s in record["samples"])
    assert first == {"smoking": "current", "Age": "48", "characteristics": "stage II"}
    assert second == {"smoking": "former: quit 2001", "Age": "61"}
    assert third == {"smoking": "never", "note": "a; b"}
    assert (record["released"], record["updated"]) == ("2019-03-05", "2020-07-23")
    assert record["title"] == 'A made-up study called "GSE900001"'
    assert record["pubmed"] == ["12345678"]
    assert geo.unpack(json.loads(json.dumps(geo.pack(record)))) == record


def test_names_with_the_number_of_a_person_do_not_become_columns():
    told = [f"Patient {n} grade: 3+{n} Age:6{n}" for n in range(6)]
    record = read(series("GSE900001", people(6), facts=[["stage: I"] * 6, told]))
    assert record["facts"] == ["stage", "characteristics"]
    assert [s["facts"]["characteristics"] for s in record["samples"]] == told
    # A few names that only one person has are facts like all others.
    record = read(series("GSE900001", people(6), facts=[[*told[:2], "", "", "", ""]]))
    assert record["facts"] == ["Patient 0 grade", "Patient 1 grade"]


def test_the_samples_table_keeps_every_fact_in_its_own_column():
    record = read(series("GSE900001", people(2), facts=[["title: x", "title: y"], ["age: 1", ""]]))
    lines = list(
        geo.rows(record, record["samples"], ("has_values", {"GSM900001": "yes", "GSM900002": "no"}))
    )
    assert lines == [
        ["sample", "title", "source", "organism", "platform", "title (2)", "age", "has_values"],
        ["GSM900001", "airway, person 1", "Airway cells", "Homo sapiens", "GPL570", "x", "1", "yes"],
        ["GSM900002", "airway, person 2", "Airway cells", "Homo sapiens", "GPL570", "y", "", "no"],
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda t: t.replace('"smoking: never"', "", 1).replace("\t\n", "\n"), "record"),
        (lambda t: t.replace("GSM900002", "GSM900001"), "record"),
        (lambda t: "", "record"),
        (
            lambda t: "\n".join(
                x for x in t.split("\n") if "geo_accession" not in x or "Series" in x
            ),
            "empty",
        ),
    ],
)
def test_a_damaged_record_is_refused(change, problem):
    text = series("GSE900001", people(2), facts=[["smoking: current", "smoking: never"]])
    with pytest.raises(Unusable, match=f"^{problem}$"):
        read(change(text))


def test_a_long_text_with_tabs_is_left_out():
    text = series("GSE900001", people(2), facts=[["age: 40", "age: 50"]])
    extra = '!Sample_description\t"a\tb"\t"c"\n!Sample_extract_protocol_ch1\t"d\te"\t"f"\n'
    record = read(text.replace("!Sample_molecule", extra + "!Sample_molecule"))
    assert [s["facts"] for s in record["samples"]] == [{"age": "40"}, {"age": "50"}]
    assert not any("description" in s for s in record["samples"])


def test_the_outline_counts_labels_and_gives_ranges():
    n = 30
    facts = [
        [f"smoking: {'current' if i < 20 else 'never'}" for i in range(n)],
        [f"age: {30 + i}" for i in range(n - 1)] + ["age: NA"],
        [f"barcode: b{i}" for i in range(n)],
    ]
    shown = {e["name"]: e for e in geo.outline(read(series("GSE900001", people(n), facts=facts)))}
    assert shown["smoking"]["values"] == [["current", 20], ["never", 10]]
    assert (shown["age"]["range"], shown["age"]["known"]) == ([30, 58], 29)
    assert shown["barcode"]["different"] == n
    assert "title" not in shown


def test_shared_samples_are_found_by_number():
    one = read(series("GSE900001", people(4)))["samples"]
    other = read(series("GSE900001", people(4, start=3)))["samples"]
    assert geo.shared(one, other) == ["GSM900003", "GSM900004"]
    again = [{"sample": "GSM77", "same": ["GSM900001"]}]
    assert geo.shared(one, again) == ["GSM77"]


# Where the values are


def test_values_of_each_chip_come_with_the_record(server):
    rows = numbers(["p1_at", "p2_at"], 2)
    server.study(
        "GSE900001",
        series("GSE900001", people(2), rows=rows),
        series("GSE900001", people(2, start=3), rows=rows, platform="GPL96"),
    )
    record = study(server, "GSE900001")
    assert [(t["source"], t["platform"], t["rows"]) for t in record["tables"]] == [
        ("matrix", "GPL570", 2),
        ("matrix", "GPL96", 2),
    ]
    assert (record["problem"], len(record["samples"])) == ("", 4)
    assert {r.url.host for r in server.requests} == {"ftp.ncbi.nlm.nih.gov"}


SEQUENCED = dict(kind="Expression profiling by high throughput sequencing", strategy="RNA-Seq")


def test_counts_by_ncbi_can_lack_a_sample(server):
    top = "GeneID\tGSM900001\tGSM900002\n7157\t5\t6\n"
    server.study("GSE900001", series("GSE900001", people(3), **SEQUENCED), counts=top)
    (table,) = study(server, "GSE900001")["tables"]
    assert (table["source"], table["lacking"]) == ("counts", ["GSM900003"])


@pytest.mark.parametrize(
    ("top", "found"),
    [
        ("\tairway, person 1\tairway, person 2\tairway, person 3", True),
        ('"","airway, person 1","airway, person 2","airway, person 3"', True),
        ("GSM900001\tGSM900002\tGSM900003", True),
        ("gene\tsymbol\tGSM900003\tGSM900001\tGSM900002", True),
        ("gene\tGSM900001\tGSM900002", False),
        ("gene\tGSM900001\tGSM900002\tGSM900003\tGSM900003", False),
        ("gene\tA1\tA2\tA3", False),
    ],
)
def test_a_table_of_the_authors_must_match_every_sample(server, top, found):
    split = "," if '","' in top else "\t"
    width = len(next(csv.reader([top], delimiter=split)))
    width += top.startswith("GSM")
    lines = [split.join(["ENSG00000141510", *["4"] * (width - 1)]) for _ in range(3)]
    server.study(
        "GSE900001",
        series("GSE900001", people(3), **SEQUENCED),
        authors={"GSE900001_counts.txt.gz": "\n".join([top, *lines]), "GSE900001_RAW.tar": b"x"},
    )
    record = study(server, "GSE900001")
    assert record["problem"] == ("" if found else "layout")
    if found:
        assert record["tables"][0]["name"] == "GSE900001_counts.txt.gz"


@pytest.mark.parametrize(
    "name",
    [
        "count_matrix.tsv.gz",
        "counts_raw.txt.gz",
        "counts_annotated.txt.gz",
        "wide_gene_counts.txt.gz",
    ],
)
def test_the_name_of_a_table_does_not_hide_it(server, name):
    body = "gene\tGSM900001\tGSM900002\n" + "ENSG00000141510\t1\t2\n" * 3
    text = series("GSE900001", people(2), **SEQUENCED)
    server.study("GSE900001", text, authors={"GSE900001_" + name: body})
    record = study(server, "GSE900001")
    assert (record["problem"], record["tables"][0]["source"]) == ("", "authors")


@pytest.mark.parametrize("status", [429, 503])
def test_a_table_that_did_not_come_is_no_fault_of_the_study(server, monkeypatch, status):
    monkeypatch.setattr(geo_files, "WAIT", 0)
    body = "gene\tGSM900001\tGSM900002\n" + "ENSG00000141510\t1\t2\n" * 3
    text = series("GSE900001", people(2), **SEQUENCED)
    server.study("GSE900001", text, authors={"GSE900001_counts.txt.gz": body})

    def busy(request):
        late = "counts.txt" in str(request.url)
        return httpx.Response(status) if late else server(request)

    with pytest.raises(httpx.HTTPStatusError):
        study(busy, "GSE900001")
    assert study(server, "GSE900001")["problem"] == ""


@pytest.mark.parametrize(
    ("options", "authors", "problem"),
    [
        (dict(kind="Methylation profiling by array"), {}, "kind"),
        (SEQUENCED, {"GSE900001_RAW.tar": b"x"}, "raw"),
        (SEQUENCED, {"GSE900001_barcodes.tsv.gz": "AAA"}, "cells"),
        (dict(molecule="genomic DNA", rows=numbers(["cg1"], 2)), {}, "kind"),
    ],
)
def test_a_study_that_can_not_be_saved_says_why(server, options, authors, problem):
    server.study("GSE900001", series("GSE900001", people(2), **options), authors=authors)
    record = study(server, "GSE900001")
    assert (record["problem"], record["tables"]) == (problem, [])
    assert geo.PROBLEMS[problem]


def test_an_unknown_number_is_missing(server):
    with pytest.raises(Unusable, match="^missing$"):
        study(server, "GSE900009")
    with pytest.raises(Unusable, match="^missing$"):
        study(server, "../../etc")


# Values


def test_values_keep_their_digits_and_get_gene_names(tmp_path):
    rows = [["p1_at", "7.10", "-3e-05"], ["p2_at", "", "null"], ["p3_at", "12", "0.0000001"]]
    text = series("GSE900001", people(2), rows=rows)
    facts, made = convert(tmp_path, "matrix", text, ["GSM900001", "GSM900002"])
    assert made == [
        ["probe", "gene", "GSM900001", "GSM900002"],
        ["p1_at", "TP53", "7.10", "-3e-05"],
        ["p2_at", "EGFR; ERBB2", "", ""],
        ["p3_at", "", "12", "0.0000001"],
    ]
    assert (facts["rows"], facts["named"], facts["blank"], facts["lacking"]) == (3, 2, 2, [])
    assert (facts["low"], facts["high"], facts["whole"]) == (-3e-05, 12, False)


def test_the_same_study_always_gives_the_same_file(tmp_path):
    text = series("GSE900001", people(2), rows=numbers(["p1_at", "p2_at"], 2))
    first, _ = convert(tmp_path, "matrix", text, ["GSM900001", "GSM900002"])
    second, _ = convert(
        tmp_path, "matrix", gzip.compress(text.encode()), ["GSM900001", "GSM900002"]
    )
    assert first["sha256"] == second["sha256"]


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda t: t.replace("!series_matrix_table_end", ""), "short"),
        (lambda t: t.replace("\t5.5", "\tabsent"), "words"),
        (lambda t: t.replace("\t5.5", "\t5_5"), "words"),
        (lambda t: t.replace("\t5.5", ""), "damaged"),
        (lambda t: t.split("!series_matrix_table_begin")[0], "damaged"),
    ],
)
def test_a_damaged_table_is_refused(tmp_path, change, problem):
    text = series("GSE900001", people(2), rows=[["p1_at", 1.25, 5.5]])
    with pytest.raises(geo_tables.Damaged, match=f"^{problem}$"):
        convert(tmp_path, "matrix", change(text), ["GSM900001", "GSM900002"])


def test_a_file_that_ends_too_early_is_refused(tmp_path):
    text = series("GSE900001", people(2), rows=numbers([f"p{i}" for i in range(4000)], 2))
    packed = gzip.compress(text.encode())
    with pytest.raises(geo_tables.Damaged):
        convert(tmp_path, "matrix", packed[: len(packed) // 2], ["GSM900001", "GSM900002"])


def test_a_sample_without_any_value_is_reported(tmp_path):
    text = series("GSE900001", people(2), rows=[["p1_at", 1, ""], ["p2_at", 2, "NA"]])
    facts, _ = convert(tmp_path, "matrix", text, ["GSM900001", "GSM900002"])
    assert facts["lacking"] == ["GSM900002"]


def test_columns_of_the_authors_are_put_in_the_order_of_the_record(tmp_path):
    head = (
        'gene_id,symbol,"b, two",a one,length\nENSG00000141510.4,TP53,2,1,99\nENSG1,"A,B",4,3,98\n'
    )
    samples = [
        {"sample": "GSM1", "title": "a one", "facts": {}},
        {"sample": "GSM2", "title": "b, two", "facts": {}},
    ]
    plan = geo.layout(head, samples)
    facts, made = convert(tmp_path, "authors", head, ["GSM1", "GSM2"], layout=plan, genes=None)
    assert made == [
        ["gene_id", "gene", "GSM1", "GSM2"],
        ["ENSG00000141510.4", "TP53", "1", "2"],
        ["ENSG1", "A; B", "3", "4"],
    ]
    assert facts["whole"]


def named(*titles, **facts):
    """Samples with these titles, and with one value of each fact."""
    return [
        {"sample": f"GSM{n}", "title": t, "facts": {k: v[n - 1] for k, v in facts.items()}}
        for n, t in enumerate(titles, 1)
    ]


def authors_table(tmp_path, text, samples):
    plan = geo.layout(text, samples)
    numbers = [s["sample"] for s in samples]
    return convert(tmp_path, "authors", text, numbers, layout=plan, genes=None)[1]


def test_rows_that_end_with_a_delimiter_keep_their_samples(tmp_path):
    text = "gene\tS1\tS2\tS3\nA\t101\t102\t103\t\nB\t201\t202\t203\t\n"
    assert authors_table(tmp_path, text, named("S1", "S2", "S3"))[1:] == [
        ["A", "", "101", "102", "103"],
        ["B", "", "201", "202", "203"],
    ]


def test_a_table_by_r_can_end_with_a_blank(tmp_path):
    text = "S1\tS2\tS3\nA\t101\t102\t\nB\t201\t202\t203\n"
    assert authors_table(tmp_path, text, named("S1", "S2", "S3"))[1:] == [
        ["A", "", "101", "102", ""],
        ["B", "", "201", "202", "203"],
    ]


def test_a_row_that_ends_in_another_way_stops_the_table(tmp_path):
    # The first two rows look as if they end with a delimiter, and the third has one value more.
    text = "symbol\tS1\tS2\nA\tTP53\t1\t\nB\tEGFR\t2\t\nC\tKRAS\t3\t4\n"
    with pytest.raises(geo_tables.Damaged, match="^layout$"):
        authors_table(tmp_path, text, named("S1", "S2"))


def test_two_ways_to_match_the_columns_that_disagree_are_no_match():
    head = "gene\t1\t2\t3\nA\t10\t20\t30\nB\t10\t20\t30\n"
    assert geo.layout(head, named("RNA 1", "RNA 2", "RNA 3", patient=["3", "1", "2"])) is None
    same = geo.layout(head, named("RNA 1", "RNA 2", "RNA 3", patient=["1", "2", "3"]))
    assert same["columns"] == [1, 2, 3]
    # A title that is the name of a column says more than a number in a fact.
    assert geo.layout(head, named("1", "2", "3", patient=["3", "1", "2"]))["columns"] == [1, 2, 3]


@pytest.mark.parametrize(
    ("way", "cell", "gene"),
    [
        (geo_tables.symbols, "MIR4640///DDR1", "MIR4640; DDR1"),
        (geo_tables.symbols, "---", ""),
        (geo_tables.assigned, "NM_1 // HCRTR1 // receptor // 1p33 /// --- // --- // x", "HCRTR1"),
        (
            geo_tables.described,
            "Homo sapiens thing 1 (DMAP1), transcript variant 2, mRNA.",
            "DMAP1",
        ),
        (geo_tables.described, "Homo sapiens thing (withdrawn)", ""),
    ],
)
def test_gene_names_are_found_in_the_lists_of_chip_makers(way, cell, gene):
    assert way(cell) == gene


def test_the_converter_runs_as_a_program_of_its_own(tmp_path):
    task = dict(kind="matrix", values=str(tmp_path / "none"), samples=[], out="x", most=1)
    (tmp_path / "none").write_text("no table")
    said = subprocess.run(
        [sys.executable, "-E", "-s", "-m", "solvio.geo_tables"],
        input=json.dumps(task).encode(),
        capture_output=True,
        check=True,
    )
    assert json.loads(said.stdout) == {"error": "large"}


TWO = series("GSE900001", people(2), rows=numbers(["p1_at", "p2_at"], 2))


def test_the_first_column_can_have_another_name(tmp_path):
    facts, made = convert(
        tmp_path, "matrix", TWO.replace("ID_REF", "TAG"), ["GSM900001", "GSM900002"]
    )
    assert (facts["rows"], made[0][0]) == (2, "probe")
    with pytest.raises(geo_tables.Damaged, match="samples"):
        convert(tmp_path, "matrix", TWO, ["GSM900001", "GSM900003"])


def gene_list(tmp_path, *lines):
    path = tmp_path / "list"
    path.write_text("\n".join(["!platform_table_begin", *lines, "!platform_table_end"]))
    return str(path)


def test_a_yeast_gene_is_named_by_its_reading_frame(tmp_path):
    genes = gene_list(tmp_path, "ID\tORF", "p1_at\tYAL001C", "p2_at\tYAL002W")
    facts, made = convert(tmp_path, "matrix", TWO, ["GSM900001", "GSM900002"], genes=genes)
    assert (made[1][:2], facts["column"]) == (["p1_at", "YAL001C"], "ORF")


def test_a_few_names_in_a_text_are_no_list_of_genes(tmp_path):
    text = "Homo sapiens tumor protein p53 (TP53), mRNA"
    rows = ["p1_at\t" + text, *(f"p{n}_at\tcontrol" for n in range(2, 40))]
    genes = gene_list(tmp_path, "ID\tDescription", *rows)
    facts, made = convert(tmp_path, "matrix", TWO, ["GSM900001", "GSM900002"], genes=genes)
    assert (facts["named"], facts["trouble"], made[1][1]) == (0, False, "")


def test_a_damaged_list_of_genes_does_not_stop_the_values(tmp_path):
    broken = tmp_path / "list.gz"
    broken.write_bytes(b"\x1f\x8b\x08\x00" + b"no list" * 9)
    facts, made = convert(tmp_path, "matrix", TWO, ["GSM900001", "GSM900002"], genes=str(broken))
    assert (facts["named"], facts["trouble"], facts["rows"]) == (0, True, len(made) - 1)


def test_digits_within_a_symbol_are_no_gene_number(tmp_path):
    human = tmp_path / "human"
    human.write_text(HUMAN + "53\tACP2\tacid phosphatase 2\tENSG00000134575\n")
    rows = ["p1_at\tTP53", "p2_at\tEGFR /// ERBB2"]
    genes = gene_list(tmp_path, "ID\tGENE", *rows)
    more = dict(genes=genes, human=str(human))
    _, made = convert(tmp_path, "matrix", TWO, ["GSM900001", "GSM900002"], **more)
    assert [r[1] for r in made[1:]] == ["TP53", "EGFR; ERBB2"]
    genes = gene_list(tmp_path, "ID\tGENE", "p1_at\t53", "p2_at\t1956 /// 2064")
    more = dict(genes=genes, human=str(human))
    _, made = convert(tmp_path, "matrix", TWO, ["GSM900001", "GSM900002"], **more)
    assert [r[1] for r in made[1:]] == ["ACP2", "EGFR; ERBB2"]


def test_many_controls_at_the_start_do_not_hide_the_genes(tmp_path):
    ids = [f"control{n}" for n in range(1000)] + [f"p{n}_at" for n in range(1, 901)]
    genes = gene_list(tmp_path, "ID\tGene symbol", *(f"p{n}_at\tG{n}" for n in range(1, 901)))
    text = series("GSE900001", people(2), rows=numbers(ids, 2))
    facts, made = convert(tmp_path, "matrix", text, ["GSM900001", "GSM900002"], genes=genes)
    assert (facts["rows"], facts["named"], facts["names"]) == (1900, 900, "chip")
    assert (made[1][:2], made[1001][:2]) == (["control0", ""], ["p1_at", "G1"])


def test_infinite_values_are_kept_and_counted(tmp_path):
    rows = [["p1_at", "-Inf", "2.5"], ["p2_at", "-nan", "Inf"]]
    text = series("GSE900001", people(2), rows=rows)
    facts, made = convert(tmp_path, "matrix", text, ["GSM900001", "GSM900002"])
    assert [r[2:] for r in made[1:]] == [["-Inf", "2.5"], ["", "Inf"]]
    assert (facts["low"], facts["high"], facts["infinite"]) == (2.5, 2.5, 2)
    json.loads(json.dumps(facts, allow_nan=False))
