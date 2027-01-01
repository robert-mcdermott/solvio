"""Tumor studies and single-cell datasets from the search to the groups of a question."""

import asyncio
import csv
import gzip
import io
import json
from datetime import timedelta

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.utils import timezone

from solvio import (
    agent,
    cbioportal,
    code_contract,
    dataset_copies,
    dataset_groups,
    dataset_records,
    geo_files,
    geo_records,
    study_lists,
)
from solvio.catalog import routes
from solvio.models import (
    Conversation,
    DatasetCopy,
    Lab,
    LibraryVersion,
    PublicDataset,
    Turn,
)
from solvio.search_policy import load_search, signature
from solvio.sources import CBIO, CELLS
from solvio.study_kinds import by_use
from tests.cell_samples import DATASET, FILE, listed
from tests.test_code_chat import result
from tests.test_file_spaces import Person, store  # noqa: F401
from tests.test_study_lists import Both
from tests.tumor_samples import STUDY

pytestmark = pytest.mark.django_db(transaction=True)
STEM = "Cells_of_the_kidney_made_up_0a1b2c3d"


@pytest.fixture
def web(monkeypatch, store):  # noqa: F811
    server, real = Both(), httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **options: real(transport=httpx.MockTransport(server))
    )
    monkeypatch.setattr(geo_files, "WAIT", 0)
    sleep = asyncio.sleep
    monkeypatch.setattr(cbioportal.asyncio, "sleep", lambda seconds: sleep(0))
    study_lists._held.clear()
    study_lists._away.clear()
    yield server
    study_lists._held.clear()
    study_lists._away.clear()


@pytest.fixture
def ann(web):
    return Person("ann")


def call(person, method, path="copies", data=None):
    kind = {"content_type": "application/json"} if data is not None else {}
    return getattr(person.client, method)("/api/public-datasets/" + path, data or {}, **kind)


def save(person, accession=STUDY, *genes, **data):
    body = {"accession": accession, **({"genes": list(genes)} if genes else {}), **data}
    answer = call(person, "post", data=body)
    assert answer.status_code == 200, answer.json()
    return answer.json()


def work():
    async_to_sync(dataset_copies.poll)()


def look(person, accession):
    """Open the panel of a study and let the worker read its record."""
    call(person, "get", accession)
    async_to_sync(dataset_records.poll)()
    return call(person, "get", accession).json()


def due():
    DatasetCopy.objects.update(claimed=timezone.now() - timedelta(hours=1))


def content(person, name):
    file = person.files()[name]
    data = person.client.get(f"/api/files/versions/{file['versions'][0]['id']}")
    return b"".join(data.streaming_content) if data.streaming else data.content


def table(person, name):
    raw = content(person, name)
    text = gzip.decompress(raw) if name.endswith(".gz") else raw
    return list(csv.reader(io.StringIO(text.decode())))


def column(rows, name):
    at = rows[0].index(name)
    return [r[at] for r in rows[1:]]


def origin(person, name):
    version = person.files()[name]["versions"][0]["id"]
    return LibraryVersion.objects.get(pk=version).origin


# Tumor studies


def test_a_tumor_study_is_saved_with_the_chosen_genes(ann):
    save(ann, STUDY, "TP53", "HER2", "NOTAGENE")
    work()
    (copy,) = call(ann, "get").json()["copies"]
    assert (copy["state"], copy["problem"]) == ("ready", "")
    assert copy["result"]["unknown"] == ["NOTAGENE"]
    (place,) = call(ann, "get").json()["saved"]
    assert (place["genes"], place["unknown"]) == (["TP53", "ERBB2"], ["NOTAGENE"])
    samples = table(ann, STUDY + "_samples.csv")
    assert column(samples, "sample") == ["S1-01", "S2-01", "S3-01", "S4-01", "S5-01", "S5-06"]
    assert column(samples, "TP53 mutated") == ["yes", "no", "no", "no", "yes", ""]
    assert column(samples, "Overall Survival Status")[0] == "1:DECEASED"
    values = table(ann, STUDY + "_values.csv.gz")
    assert values[0] == ["gene_id", "gene", "S1-01", "S2-01", "S3-01", "S4-01"]
    assert [r[1] for r in values[1:]] == ["TP53", "ERBB2"]
    kept = origin(ann, STUDY + "_values.csv.gz")
    assert (kept["collection"], kept["chosen"], kept["unknown"], kept["scaled"]) == (
        "cBioPortal",
        ["TP53", "ERBB2"],
        ["NOTAGENE"],
        False,
    )


def test_a_tumor_study_can_be_saved_without_genes(ann):
    save(ann)
    work()
    assert set(ann.files()) == {STUDY + "_samples.csv"}
    assert call(ann, "get").json()["saved"][0]["genes"] == []


def test_new_genes_are_added_to_those_that_are_there(ann):
    save(ann, STUDY, "TP53")
    work()
    save(ann, STUDY, "FGFR3")
    work()
    file = ann.files()[STUDY + "_samples.csv"]
    assert len(file["versions"]) == 2
    rows = table(ann, STUDY + "_samples.csv")
    assert {"TP53 mutated", "FGFR3 mutated"} <= set(rows[0])
    # The same genes again make no new version.
    save(ann, STUDY, "tp53")
    work()
    assert len(ann.files()[STUDY + "_samples.csv"]["versions"]) == 2
    assert set(call(ann, "get").json()["saved"][0]["genes"]) == {"TP53", "FGFR3"}


def test_genes_that_are_asked_for_while_a_copy_waits_are_not_lost(ann):
    save(ann, STUDY, "TP53")
    save(ann, STUDY, "FGFR3")
    assert DatasetCopy.objects.count() == 1
    work()
    assert {"TP53 mutated", "FGFR3 mutated"} <= set(table(ann, STUDY + "_samples.csv")[0])


def test_genes_that_somebody_else_saved_meanwhile_are_kept(ann):
    lab = Lab.objects.create(name="Lab", owner=ann.user)
    bob = Person("bob", lab, "editor")
    for person, gene in ((bob, "TP53"), (ann, "FGFR3")):
        answer = person.client.post(
            "/api/public-datasets/copies",
            {"accession": STUDY, "genes": [gene], "project": "lab"},
            content_type="application/json",
            HTTP_X_SOLVIO_LAB=str(lab.pk),
        )
        assert answer.status_code == 200, answer.json()
    work()
    work()
    newest = LibraryVersion.objects.filter(origin__table="samples").order_by("number").last()
    assert (newest.number, newest.origin["chosen"]) == (2, ["TP53", "FGFR3"])


def test_a_gene_that_the_study_did_not_look_at_is_not_offered_again(ann, web):
    web.portal.profiles = web.portal.profiles[:1]
    web.portal.tested["mutations"] = {s: "SMALL" for s in web.portal.tested["mutations"]}
    save(ann, STUDY, "TP53")
    work()
    before = content(ann, STUDY + "_samples.csv")
    save(ann, STUDY, "ERBB2")
    work()
    (copy,) = [c for c in call(ann, "get").json()["copies"] if "ERBB2" in c["genes"]]
    assert copy["state"] == "ready" and content(ann, STUDY + "_samples.csv") == before
    kept = origin(ann, STUDY + "_samples.csv")
    assert (kept["chosen"], kept["unmeasured"]) == (["TP53", "ERBB2"], ["ERBB2"])


def test_values_that_are_only_called_z_scores_are_not_described_as_such(ann, web):
    portal = web.portal
    portal.profiles = [p for p in portal.profiles if not p["molecularProfileId"].endswith("_mrna")]
    portal.levels["mrna_z"] = {k: v + 9 for k, v in portal.levels["mrna_z"].items()}
    save(ann, STUDY, "TP53")
    work()
    assert origin(ann, STUDY + "_values.csv.gz")["scaled"] is False
    portal.levels["mrna_z"] = {k: v - 11.5 for k, v in portal.levels["mrna_z"].items()}
    save(ann, STUDY, "TP53")
    work()
    assert origin(ann, STUDY + "_values.csv.gz")["scaled"] is True


@pytest.mark.parametrize(
    ("data", "status"),
    [
        ({"accession": STUDY, "genes": ["TP53; DROP"]}, 400),
        ({"accession": STUDY, "genes": "TP53"}, 400),
        ({"accession": STUDY, "genes": [f"G{n}" for n in range(101)]}, 400),
        ({"accession": "GSE900001", "genes": ["TP53"]}, 400),
        ({"accession": "metabric"}, 400),
    ],
)
def test_a_request_that_makes_no_sense_is_refused(ann, web, data, status):
    answer = call(ann, "post", data=data)
    assert answer.status_code == status and answer.json()["error"].endswith(".")
    assert not web.requests


def test_a_portal_that_is_down_is_asked_again_later(ann, web):
    web.portal.away = True
    save(ann, STUDY, "TP53")
    work()
    row = DatasetCopy.objects.get()
    assert (row.state, row.stage) == ("waiting", "away")
    web.portal.away = False
    due()
    work()
    assert DatasetCopy.objects.get().state == "ready"


def test_the_panel_shows_a_tumor_study(ann, web):
    assert call(ann, "get", STUDY).json() == {"state": "reading"}
    study = look(ann, STUDY)["study"]
    assert (study["collection"], study["unit"], study["count"]) == ("cBioPortal", "sample", 6)
    assert study["often"] == [["TP53", 2, 5], ["FGFR3", 1, 4]]
    assert set(study["measured"]) == {"mutations", "copies", "expression"}
    assert study["url"].endswith(STUDY) and study["folder"] == STUDY


# Single-cell datasets


def test_a_dataset_is_saved_as_the_original_file_and_a_table_of_donors(ann):
    look(ann, DATASET)
    save(ann, DATASET)
    work()
    (copy,) = call(ann, "get").json()["copies"]
    assert (copy["state"], copy["problem"]) == ("ready", "")
    assert copy["folder"] == "Public data/Cells of the kidney (made up) 0a1b2c3d"
    assert set(ann.files()) == {STEM + "_samples.csv", STEM + "_cells.h5ad"}
    assert content(ann, STEM + "_cells.h5ad") == FILE
    rows = table(ann, STEM + "_samples.csv")
    assert sum(map(int, column(rows, "number of cells"))) == 724
    kept = origin(ann, STEM + "_cells.h5ad")
    assert (kept["keys"], kept["cells"], kept["collection"]) == (
        ["donor_id", "sample_id"],
        724,
        "CELLxGENE",
    )
    # Some cells of this file have no donor. Nobody is not a donor.
    assert kept["donors"] == 22


def test_an_interrupted_copy_of_cells_continues(ann, web):
    save(ann, DATASET)
    web.cells.cuts = [None, 30_000, 20_000]
    work()
    asked = [r.headers.get("range") for r in web.cells.requests if r.url.path.endswith(".h5ad")]
    assert asked[-2:] == ["bytes=30000-", "bytes=50000-"]
    assert content(ann, STEM + "_cells.h5ad") == FILE


def test_a_file_of_another_size_is_not_saved(ann, web):
    web.cells.datasets = [listed(assets=[{**listed()["assets"][0], "filesize": len(FILE) + 1}])]
    save(ann, DATASET)
    work()
    (copy,) = call(ann, "get").json()["copies"]
    assert copy["state"] == "failed" and "table of cells" in copy["problem"]
    assert not ann.files()


def test_a_withdrawn_dataset_says_so(ann):
    other = DATASET[:-1] + "f"
    answer = look(ann, other)
    assert answer["state"] == "failed" and "withdrawn" in answer["problem"]


def test_each_collection_can_be_switched_off(ann, settings):
    settings.SEARCH_SERVICES = load_search({"SOLVIO_SEARCH_SERVICES": "ncbi,cbioportal"})
    offer = ann.client.get("/api/workspace").json()["publicDatasets"]
    assert offer["collections"] == ["GEO", "cBioPortal"]
    assert call(ann, "get", DATASET).status_code == 403
    assert call(ann, "post", data={"accession": DATASET}).status_code == 403
    assert call(ann, "get", STUDY).status_code == 200


def test_a_number_of_a_paper_is_never_taken_for_a_study(ann):
    assert call(ann, "get", "PMC123").status_code == 404
    assert not PublicDataset.objects.exists()


# Groups


def groups_of(person, name, **rules):
    study = dataset_groups.read(content(person, name), origin(person, name))
    person = dataset_groups.whose(study)
    return dataset_groups.card(
        study, dataset_groups.Rules.model_validate({**rules, "person": person})
    )


def only(name, fact, *values):
    return {"name": name, "all": [{"fact": fact, "test": "is", "values": list(values)}]}


def test_two_samples_of_one_patient_are_noticed_without_a_model(ann):
    save(ann, STUDY, "TP53")
    work()
    made = groups_of(
        ann,
        STUDY + "_samples.csv",
        groups=[only("mutated", "TP53 mutated", "yes"), only("not mutated", "TP53 mutated", "no")],
    )
    assert [g["samples"] for g in made["groups"]] == [2, 3]
    assert made["person"]["known"]
    # The metastasis wasn't tested, so it is in no group and is visible as left out.
    assert [(k["has"][0]["value"], k["samples"]) for k in made["left"]] == [(None, 1)]
    assert not any("mutated" in json.dumps(k) and k["samples"] == 0 for k in made["left"])


def test_donors_are_counted_once(ann):
    save(ann, DATASET)
    work()
    made = groups_of(
        ann,
        STEM + "_samples.csv",
        groups=[only("A", "condition", "Cohort A"), only("B", "condition", "Cohort B")],
    )
    # One row has cells without a donor, so the people of that group can't be counted.
    assert [(g["samples"], g["people"]) for g in made["groups"]] == [(31, None), (18, 10)]
    assert (made["person"]["count"], made["person"]["blank"]) == (22, 1)


def test_facts_that_a_question_needs_come_first_in_a_long_list():
    names = ["Patient", *(f"Assay {n} result" for n in range(80)), "Overall Survival (Months)"]
    names += ["Smoking History", "TP53 mutated"]
    kept = by_use(names, "Do patients with TP53 mutations who smoke live longer?", ["TP53"])
    assert kept[:4] == ["Patient", "TP53 mutated", "Overall Survival (Months)", "Smoking History"]
    assert sorted(kept) == sorted(names)
    # A short list stays as the authors wrote it.
    assert by_use(names[-5:], "TP53", ["TP53"]) == names[-5:]


# A question in the chat


class Model:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    async def __call__(self, system, messages, **options):
        self.calls.append((system, messages[-1]["content"]))
        yield self.replies.pop(0)


def answered(monkeypatch, question, tools, *replies):
    thread = Conversation.objects.create(owner=User.objects.create_user("bo"), title="x")
    turn = Turn.objects.create(
        thread=thread,
        question=question,
        mode="research",
        tools=tools,
        provider="ollama",
        model="ergo:cloud",
        plan={"policy": signature(None)},
        status="running",
        started=timezone.now(),
    )
    model = Model(*replies)
    for module in ("agent", "evidence", "dataset_fit"):
        monkeypatch.setattr(f"solvio.{module}.generate", model)

    async def steps():
        return [t.stage async for t in agent.run(turn, [], routes()["default"])]

    asyncio.run(steps())
    return turn, model


TERMS = '{"terms":["bladder cancer","FGFR3"],"trials":false,"resource":"tumor_data"}'
FITS = {"study": STUDY, "fit": "yes", "groups": [], "uses": ["Overall Survival (Months)"]}
SURVIVAL = "Which public bladder cancer datasets have FGFR3 mutations and survival?"


def judged(*studies, genes=("FGFR3",)):
    return json.dumps({"need": "Bladder tumors", "genes": list(genes), "studies": list(studies)})


def test_a_question_about_tumors_gets_studies_with_the_counts_of_its_gene(monkeypatch, web):
    turn, model = answered(monkeypatch, SURVIVAL, [CBIO], TERMS, judged(FITS), "They can. [1]")
    found = turn.plan["datasets"]
    assert found["genes"] == ["FGFR3"]
    (study,) = found["studies"]
    assert (study["fit"], study["samples"], study["genes"]) == ("yes", 6, [["FGFR3", 1, 4]])
    # The model that judges sees the count too, and the rules for tumors.
    system, sent = model.calls[1]
    assert "1 of 4 tested" in sent and "cBioPortal are tumors" in system
    assert "CELLxGENE have single cells" not in system
    assert "FGFR3" not in " ".join(str(r.url) for r in web.requests)


def test_one_service_that_is_down_does_not_stop_the_other(monkeypatch, web):
    web.cells.away = True
    turn, _ = answered(
        monkeypatch, SURVIVAL, [CELLS, CBIO], TERMS, judged(FITS), "One was found. [1]"
    )
    assert [s["accession"] for s in turn.plan["datasets"]["studies"]] == [STUDY]
    assert turn.notice.startswith("CELLxGENE was unavailable")
    assert turn.answer.startswith("One was found.")


def test_a_named_study_is_read_from_its_own_collection(monkeypatch, web):
    question = f"What does {STUDY} record about its patients?"
    turn, _ = answered(
        monkeypatch, question, [CELLS, CBIO], TERMS, judged(genes=()), "Survival. [1]"
    )
    assert [s["accession"] for s in turn.plan["datasets"]["studies"]] == [STUDY]
    assert not web.cells.requests


def test_a_column_called_sample_still_tells_the_cells_of_a_group_apart():
    """The authors’ “sample” gets another name in the table, and a program finds the cells by it."""
    facts = [{"donor_id": d, "sample": s} for d, s in (("D1", "a"), ("D1", "b"), ("D2", "a"))]
    samples = [{"sample": f"{f['donor_id']} | {f['sample']}", "facts": f} for f in facts]
    record = {"accession": DATASET, "collection": CELLS, "facts": ["donor_id", "sample"]}
    text = io.StringIO()
    csv.writer(text).writerows(geo_records.rows({**record, "samples": samples}, samples))
    about = {"keys": ["donor_id", "sample"], "columns": ["donor_id", "sample (2)"]}
    saved = dataset_groups.read(text.getvalue().encode(), {**record, **about})
    rules = dataset_groups.Rules(
        kind="samples",
        groups=[{"name": "first", "all": [{"fact": "sample (2)", "values": ["a"]}]}],
        person=dataset_groups.whose(saved),
    )
    made = dataset_groups.table(saved, *dataset_groups.apply(saved, rules), rules).decode()
    assert made.splitlines() == [
        "sample,group,person,donor_id,sample (2)",
        "D1 | a,first,d1,D1,a",
        "D2 | a,first,d2,D2,a",
    ]
    file = {"name": "x.h5ad", "study": DATASET, "about": about}
    said = dataset_groups.of_collection({"files": [file], "grouping": {"file": "groups.csv"}})
    assert ".rename(columns={'sample (2)': 'sample'})" in said and "called “sample (2)”" in said


def test_a_table_that_solvio_sent_along_needs_no_count():
    """A question about cells may not need the table of donors, and one about survival no values."""
    cells = dict(name="k.h5ad", rows=724, study=DATASET)
    donors = dict(name="k.csv", rows=22, study=DATASET)
    groups = dict(name="groups.csv", rows=22, groups=True)
    counted = result(rows=[dict(file="in/k.h5ad", read=724, used=724, excluded=[])])

    def problems(*files):
        parsed = code_contract.Result.model_validate(counted)
        checks = code_contract.check(parsed, list(files), ["rank test"], {"plot.png": 1})
        return str([c["problems"] for c in checks])

    assert "no entry" not in problems(cells, donors, groups)
    # A file of one's own, or a study without confirmed groups, still needs it.
    assert "no entry for k.csv" in problems(cells, donors)
    assert "no entry for own.csv" in problems(cells, dict(name="own.csv", rows=3), groups)


def test_the_model_learns_what_it_can_not_count_itself():
    """How many patients have several samples, and whether any follow-up is recorded."""
    facts = [{"Patient": p, "Overall Survival Status": "1:DECEASED"} for p in ("P1", "P1", "P2")]
    record = {
        "samples": [{"sample": str(n), "facts": f} for n, f in enumerate(facts)],
        "facts": ["Patient", "Overall Survival Status"],
    }
    assert dataset_groups.course(record) == {
        "patients_with_several_samples": 1,
        "follow_up": ["Overall Survival Status"],
    }
    record["facts"] = ["Patient", "Sex"]
    assert dataset_groups.course(record)["follow_up"] == "not recorded"
