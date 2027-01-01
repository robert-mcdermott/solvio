"""Samples that two public studies have in common, by their numbers and by their values."""

import gzip
import math
import random

import pytest

from solvio import geo_records as geo
from solvio import library_storage, repeats, same_samples
from solvio.models import LibraryVersion, PublicDataset
from tests.test_code_chat import desk, native_pool, shared  # noqa: F401
from tests.test_dataset_questions import table  # noqa: F401
from tests.test_file_spaces import store  # noqa: F401

pytestmark = pytest.mark.django_db
PROBES = 900


def person(seed):
    """What one person has for each probe, in log2."""
    draw = random.Random(seed)
    return [6 + p % 7 + draw.gauss(0, 1) for p in range(PROBES)]


def measured(people, seed, scale=lambda v: v, noise=0.1):
    """The same people on another day and another scale."""
    draw = random.Random(seed)
    return [[scale(v + draw.gauss(0, noise)) for v in person(p)] for p in people]


@pytest.fixture
def study(table):  # noqa: F811
    d = table

    def save(accession, people, start, *, seed=1, scale=lambda v: v, probes=PROBES, head="probe"):
        names = [f"GSM{start + i}" for i in range(len(people))]
        rows = zip(*measured(people, seed, scale), strict=True)
        lines = [",".join([head, "gene", *names])]
        lines += [
            f"p{i}_at,G{i}," + ",".join(f"{v:.4f}" for v in row) for i, row in enumerate(rows)
        ][:probes]
        origin = dict(accession=accession, folder="Public data/" + accession, count=len(people))
        data = gzip.compress("\n".join(lines).encode())
        text = "sample,title\n" + "\n".join(f"{n},Person" for n in names)
        made = {
            "samples": d.save(
                accession + "_samples.csv", text.encode(), "samples", samples=names, **origin
            ),
            "values": d.save(
                accession + "_values.csv.gz", data, "values", rows=min(probes, PROBES), **origin
            ),
        }
        return {k: LibraryVersion.objects.get(pk=v) for k, v in made.items()}

    same_samples.by_values.cache_clear()
    return save


def test_the_same_people_are_found_under_other_numbers_and_on_another_scale(study):
    first = study("GSE900010", range(1, 13), 100)
    # Five of them again, not logged this time, with seven others.
    now = study(
        "GSE900011", [3, 50, 5, 51, 7, 52, 9, 53, 11, 54, 55, 56], 200, seed=2, scale=math.exp
    )
    found = same_samples.between(list(first.values()), now)
    assert found == {
        "numbers": [],
        "values": ["GSM200", "GSM202", "GSM204", "GSM206", "GSM208"],
        "compared": True,
    }
    text = repeats.same_text(dict(found, total=12))
    assert "5 of the 12 samples in this study are also in the first data: 5 by their values" in text


def test_studies_of_different_people_have_nothing_in_common(study):
    first = study("GSE900010", range(1, 21), 100)
    now = study("GSE900011", range(40, 60), 200, seed=2)
    found = same_samples.between(list(first.values()), now)
    assert found == {"numbers": [], "values": [], "compared": True}
    assert "No sample of this study was found" in repeats.same_text(dict(found, total=20))


def test_numbers_are_compared_also_those_that_only_geo_knows(study):
    first = study("GSE900010", range(1, 9), 100)
    now = study("GSE900011", range(30, 38), 104, seed=2)
    # The record of the new study says that one of its samples was analysed before.
    samples = [{"sample": f"GSM{n}", "facts": {}} for n in range(104, 112)]
    samples[7]["same"] = ["GSM101"]
    PublicDataset.objects.create(
        accession="GSE900011", content=geo.pack({"samples": samples, "facts": []})
    )
    found = same_samples.between(list(first.values()), now)
    assert found["numbers"] == ["GSM104", "GSM105", "GSM106", "GSM107", "GSM111"]


def test_tables_that_cannot_be_compared_say_so(study, monkeypatch):
    first = study("GSE900010", range(1, 9), 100)
    # Genes and probes, or too few rows in common, tell nothing about people.
    for n, how in enumerate([dict(head="gene_id"), dict(probes=300)]):
        now = study(f"GSE90002{n}", range(1, 9), 300 + 20 * n, seed=2, **how)
        found = same_samples.between(list(first.values()), now)
        assert found == {"numbers": [], "values": [], "compared": False}
    assert "couldn’t be compared" in repeats.same_text(dict(found, total=8))
    # Nor is a table read that is too large to read while someone waits.
    same_samples.by_values.cache_clear()
    monkeypatch.setattr(same_samples, "MOST_PACKED", 10)
    now = study("GSE900030", range(1, 9), 400, seed=2)
    assert not same_samples.between(list(first.values()), now)["compared"]


def test_a_table_that_cannot_be_read_stops_nothing(study, monkeypatch):
    first = study("GSE900010", range(1, 9), 100)
    now = study("GSE900011", range(1, 9), 200, seed=2)

    def closed(*_, **__):
        raise OSError

    monkeypatch.setattr(library_storage, "open_at", closed)
    assert not same_samples.between(list(first.values()), now)["compared"]


def test_a_person_measured_twice_is_not_missed():
    # The second best is close, because it is the same person. Other sure matches show how close
    # samples of one person are here.
    alike = [
        [0.95, 0.1, 0.2, 0.1, 0.1],
        [0.1, 0.94, 0.1, 0.2, 0.1],
        [0.2, 0.1, 0.93, 0.1, 0.1],
        [0.1, 0.1, 0.1, 0.96, 0.95],
        [0.1, 0.2, 0.1, 0.1, 0.3],
    ]
    assert same_samples.matches(alike) == [(0, 0), (1, 1), (2, 2), (3, 3)]
    # Without them, it stays out.
    assert same_samples.matches([row[2:] for row in alike[3:]]) == []


def test_few_matches_by_value_are_not_called_certain():
    text = repeats.same_text({"numbers": [], "values": ["GSM1"], "compared": True, "total": 60})
    assert text.startswith("1 sample of this study looks like one in the first data")
    assert "by chance" in text
