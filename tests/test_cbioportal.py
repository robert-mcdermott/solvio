"""Reading tumor studies: who was tested, what was found, and what is blank."""

import asyncio

import httpx
import pytest

from solvio import cbioportal as portal
from solvio import geo_files
from solvio.geo_records import Unusable
from solvio.outbound import AccessChanged
from solvio.search_policy import load_search
from tests.tumor_samples import ERBB2, FGFR3, STUDY, TP53, Portal, profile


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(geo_files, "WAIT", 0)
    real = asyncio.sleep
    monkeypatch.setattr(portal.asyncio, "sleep", lambda seconds: real(0))
    return Portal()


def run(server, work):
    async def working():
        async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as client:
            return await work(client)

    return asyncio.run(working())


def study(server):
    return run(server, lambda client: portal.read_study(client, STUDY))


def with_genes(server, *names):
    async def work(client):
        record = await portal.read_study(client, STUDY)
        genes, unknown = await portal.genes_named(client, names)
        found, looked = await portal.values(client, record, genes)
        full = portal.with_genes(record, genes, found, looked)
        return full, unknown, portal.expression(full, genes, found)

    return run(server, work)


def column(record, fact):
    return [s["facts"].get(fact) for s in record["samples"]]


def test_every_sample_has_the_facts_of_its_patient(server):
    record = study(server)
    assert record["title"] == "Bladder Cancer (Made up, 2020)" and record["year"] == "2020"
    assert column(record, "Patient") == ["P1", "P2", "P3", "P4", "P5", "P5"]
    assert column(record, "Overall Survival (Months)") == ["10.5", "30", "22.25", "7", "41", "41"]
    # What isn't recorded stays blank.
    assert column(record, "Sex") == ["Male", "Female", None, "Male", "Female", "Female"]
    # Two facts with one name stay apart.
    assert column(record, "Sex (grade)") == ["High"] * 5 + [None]
    assert record["pubmed"] == ["12345678"] and record["problem"] == ""
    assert "Mutations (5 samples)" in record["kinds"]


def test_facts_with_the_same_name_are_told_apart_by_their_keys():
    """The portal calls both stages the same and puts “.1” behind one of them."""
    stage = "Disease Stage"
    named = portal.labels(
        [
            {"clinicalAttributeId": key, "displayName": name}
            for key, name in (
                ("AJCC_CLINICAL_TUMOR_STAGE", stage),
                ("AJCC_PATHOLOGIC_TUMOR_STAGE", stage + ".1"),
                ("GLEASON_SCORE", "Gleason"),
                ("GLEASON_SCORE_1", "Gleason"),
                ("SEX", "Sex"),
                ("GENDER", "Sex"),
                ("VERSION", "Version 2.1"),
                ("PATIENT", "Patient"),
            )
        ]
    )
    assert list(named.values()) == [
        "Disease Stage (clinical)",
        "Disease Stage (pathologic)",
        "Gleason",
        "Gleason (1)",
        "Sex",
        "Sex (gender)",
        "Version 2.1",
        "Patient (PATIENT)",
    ]


def test_the_codes_for_smoking_are_explained(server):
    server.attributes.append(("TOBACCO_SMOKING_HISTORY_INDICATOR", "Smoking History", True))
    patients = list(dict.fromkeys(server.samples.values()))
    for patient, code in zip(patients, ("1", "2", "Yes"), strict=False):
        server.clinical[patient]["TOBACCO_SMOKING_HISTORY_INDICATOR"] = code
    told = {
        s["facts"]["Patient"]: s["facts"].get("Smoking History") for s in study(server)["samples"]
    }
    assert [told[p] for p in patients[:3]] == ["1: lifelong non-smoker", "2: current smoker", "Yes"]


def test_a_gene_that_few_samples_were_tested_for_is_not_listed_as_often_mutated(server):
    assert study(server)["often"] == [["TP53", 2, 5], ["FGFR3", 1, 4]]


def test_a_sample_that_was_not_tested_is_blank_and_never_a_no(server):
    record, unknown, _ = with_genes(server, "TP53", "FGFR3")
    assert unknown == []
    assert column(record, "Sequenced for mutations") == ["yes"] * 5 + ["no"]
    assert column(record, "TP53 mutated") == ["yes", "no", "no", "no", "yes", None]
    # S5 was tested with a panel that has TP53 only.
    assert column(record, "FGFR3 mutated") == ["no", "no", "yes", "no", None, None]
    # Two different changes are named once each. A change without a name keeps its kind.
    assert column(record, "TP53 mutations") == [
        "R175H missense; Q100* nonsense",
        None,
        None,
        None,
        "splice site",
        None,
    ]


def test_copy_number_is_said_in_words(server):
    record, _, _ = with_genes(server, "ERBB2")
    level = column(record, "ERBB2 copy number")
    assert level == ["0: no change", "2: amplification", "0: no change", "0: no change", None, None]
    assert column(record, "Tested for copy number") == ["yes"] * 4 + ["no"] * 2


def test_expression_has_the_unscaled_values_as_they_were_written(server):
    record, _, rows = with_genes(server, "TP53", "ERBB2")
    assert record["tables"][0]["use"]["expression"]["id"] == STUDY + "_mrna"
    assert rows == [
        ["gene_id", "gene", "S1-01", "S2-01", "S3-01", "S4-01"],
        [TP53, "TP53", "1.7157", "2.7157", "3.7157", "4.7157"],
        [ERBB2, "ERBB2", "1.2064", "2.2064", "3.2064", ""],
    ]


def test_scaled_values_are_used_only_if_there_are_no_others(server):
    server.profiles = [p for p in server.profiles if not p["molecularProfileId"].endswith("_mrna")]
    use = study(server)["tables"][0]["use"]
    assert use["expression"]["id"] == STUDY + "_mrna_z" and use["expression"]["scaled"]


def test_the_expression_of_most_samples_is_used_before_the_newer_method(server):
    server.profiles.append(profile("rna_seq_v2_mrna", "MRNA_EXPRESSION", "CONTINUOUS"))
    server.tested["rna_seq_v2_mrna"] = {"S1-01": None}
    assert study(server)["tables"][0]["use"]["expression"]["id"] == STUDY + "_mrna"
    # With about as many samples, sequencing comes first.
    server.tested["rna_seq_v2_mrna"] = dict(server.tested["mrna"])
    assert study(server)["tables"][0]["use"]["expression"]["id"] == STUDY + "_rna_seq_v2_mrna"


def test_another_name_of_a_gene_must_mean_one_gene(server):
    def named(*names):
        return run(server, lambda client: portal.genes_named(client, names))

    assert named("tp53", "HER2", " TP53 ") == (
        [{"id": TP53, "name": "TP53"}, {"id": ERBB2, "name": "ERBB2"}],
        [],
    )
    assert named("TWICE", "NOTAGENE") == ([], ["TWICE", "NOTAGENE"])
    assert named() == ([], [])
    with pytest.raises(Unusable, match="genes"):
        named("TP53/../x")


def test_a_study_without_measurements_still_has_its_samples(server):
    server.profiles = []
    record, _, rows = with_genes(server, "TP53")
    assert rows is None and len(record["samples"]) == 6
    assert "TP53 mutated" not in record["facts"]


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"publicStudy": False}, "missing"),
        ({"allSampleCount": 40_000}, "many"),
        ({"studyId": "other_study"}, "missing"),
    ],
)
def test_a_study_that_can_not_be_used_says_why(server, change, problem):
    server.study.update(change)
    with pytest.raises(Unusable, match=problem):
        study(server)


def test_an_empty_or_double_list_of_samples_is_refused(server):
    server.samples = {}
    with pytest.raises(Unusable, match="empty"):
        study(server)


def test_a_short_failure_is_tried_again_and_a_long_one_is_reported(server):
    server.broken = 2
    assert len(study(server)["samples"]) == 6
    server.away = True
    with pytest.raises(httpx.HTTPStatusError):
        study(server)


def test_values_are_asked_for_in_parts(server, monkeypatch):
    monkeypatch.setattr(portal, "VALUES", 6)
    steps = []

    async def work(client):
        record = await portal.read_study(client, STUDY)
        genes, _ = await portal.genes_named(client, ["TP53", "FGFR3", "ERBB2"])

        async def progress(done, of):
            steps.append((done, of))

        return await portal.values(client, record, genes, progress)

    found, _ = run(server, work)
    assert steps == [(n, 9) for n in range(1, 10)]
    assert found["copies"]["ERBB2"]["S2-01"] == "2"
    assert set(found["mutations"]["FGFR3"]) == {"S3-01"} and FGFR3 == 2261


def test_a_blocked_service_gets_no_request(server, settings):
    settings.SEARCH_SERVICES = load_search({"SOLVIO_SEARCH_SERVICES": "ncbi"})
    with pytest.raises(AccessChanged):
        study(server)
    assert not server.requests


def test_no_request_says_who_asks(server):
    study(server)
    for r in server.requests:
        assert r.url.host == "api.cbioportal.org" and r.url.scheme == "https"
        assert set(r.headers) <= {
            *("host", "user-agent", "accept", "content-length", "content-type"),
        }
