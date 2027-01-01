"""Finding tumor studies and single-cell datasets in lists that are kept on this server."""

import asyncio
import json
from datetime import timedelta
from time import monotonic, sleep

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.utils import timezone

from solvio import (
    cbioportal,
    dataset_fit,
    evidence,
    geo_files,
    research_files,
    study_kinds,
    study_lists,
)
from solvio.models import StudyList
from solvio.search_policy import load_search
from solvio.sources import CBIO, CELLS, GEO
from tests.cell_samples import DATASET, OTHER, Cells, listed
from tests.tumor_samples import STUDY, Portal

pytestmark = pytest.mark.django_db(transaction=True)


class Both:
    """Both services behind one door."""

    def __init__(self):
        self.portal, self.cells = Portal(), Cells()

    def __call__(self, request):
        return (self.portal if request.url.host.endswith("cbioportal.org") else self.cells)(request)

    @property
    def requests(self):
        return [*self.portal.requests, *self.cells.requests]


@pytest.fixture
def web(monkeypatch):
    server, real = Both(), httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **options: real(transport=httpx.MockTransport(server))
    )
    monkeypatch.setattr(geo_files, "WAIT", 0)
    pause = asyncio.sleep
    monkeypatch.setattr(cbioportal.asyncio, "sleep", lambda seconds: pause(0))
    study_lists._held.clear()
    study_lists._away.clear()
    yield server
    study_lists._held.clear()
    study_lists._away.clear()


def asked(web):
    """How often the list of all tumor studies was fetched."""
    return sum(r.url.path == "/api/studies" for r in web.portal.requests)


def find(kind, *terms, most=8):
    return asyncio.run(evidence.find_studies(kind, list(terms), most))


def test_the_words_of_a_question_stay_here(web):
    (trace,), rows = find(CBIO, "bladder cancer", "unpublished marker XYZ9")
    assert [r["key"] for r in rows] == [STUDY]
    find(CELLS, "kidney", "unpublished marker XYZ9")
    for r in web.requests:
        assert "XYZ9" not in str(r.url) + r.content.decode() and "bladder" not in str(r.url)
    assert trace["local"] and trace["count"] == 1


def test_a_list_is_fetched_once(web):
    find(CBIO, "bladder cancer")
    find(CBIO, "breast cancer")
    study_lists._held.clear()
    find(CBIO, "breast cancer")
    assert asked(web) == 1
    # A study that isn't public is never offered.
    assert {e["key"] for e in StudyList.objects.get(pk=CBIO).content} == {STUDY, "brca_made"}


def test_other_words_for_a_disease_find_it_too(web):
    assert [r["key"] for r in find(CBIO, "urothelial carcinoma")[1]] == [STUDY]
    assert [r["key"] for r in find(CELLS, "renal disease")[1]] == [DATASET]
    assert find(CELLS, "retina")[1] == []
    # The number of a study is no search word.
    assert [r["key"] for r in find(CBIO, STUDY)[1]] == [STUDY]
    # A question about tumors in general gets the largest studies.
    assert [r["key"] for r in find(CBIO, "tumors", "TP53")[1]] == ["brca_made", STUDY]
    # Words that every study has can't choose one.
    assert find(CBIO, "survival", "mutation")[1] == []


def test_a_study_that_records_the_outcome_comes_before_a_larger_one(web):
    def add(name, samples, *facts):
        about = {
            "studyId": name,
            "name": "Bladder Cancer",
            "description": "",
            "allSampleCount": samples,
        }
        web.portal.studies.append({**web.portal.study, **about})
        web.portal.recorded[name] = facts

    add("large_made", 9000, ("SEX", "Sex"))
    add("status_made", 800, ("DFS_STATUS", "Disease Free Status"))
    add("relapse_made", 40, ("DFS_STATUS", "Disease Free Status"), ("DFS_MONTHS", "Disease Free"))
    add("smoke_made", 30, ("TOBACCO", "Smoking History"))

    def first(*terms):
        return find(CBIO, "bladder cancer", *terms)[1][0]["key"]

    assert first() == "large_made"
    assert first("survival") == STUDY
    # A status without a time is no follow-up.
    assert first("recurrence") == "relapse_made"
    assert first("smoking") == "smoke_made"
    # Without the disease, a recorded fact alone finds nothing.
    assert "brca_made" not in [r["key"] for r in find(CBIO, "bladder cancer", "smoking")[1]]
    said = find(CBIO, "bladder cancer", "survival")[1][0]["excerpt"]
    assert "Follow-up: overall survival." in said


def test_a_study_that_is_too_large_to_use_is_not_first(web):
    web.portal.study["allSampleCount"] = cbioportal.MAX_SAMPLES + 1
    assert [r["key"] for r in find(CBIO, "cancer", "TP53")[1]] == ["brca_made", STUDY]


def test_a_result_says_what_the_study_holds(web):
    (tumor,) = find(CBIO, "bladder cancer")[1]
    assert tumor["url"] == "https://www.cbioportal.org/study/summary?id=" + STUDY
    assert "Mutations (5 samples)" in tumor["excerpt"]
    (cells,) = find(CELLS, "kidney")[1]
    assert cells["url"] == f"https://cellxgene.cziscience.com/e/{DATASET}.cxg/"
    assert "37 donors, 724 cells" in cells["excerpt"]


def test_copies_of_cells_and_other_animals_come_later(web):
    human, copy, mouse = DATASET, OTHER, OTHER[:-1] + "c"
    web.cells.datasets = [
        listed(mouse, organism=[{"label": "Mus musculus"}]),
        listed(copy, is_primary_data=[False]),
        listed(human),
    ]
    assert [r["key"] for r in find(CELLS, "kidney")[1]] == [human, copy, mouse]
    assert find(CELLS, "mouse kidney")[1][0]["key"] == mouse


def test_one_paper_does_not_fill_the_list(web):
    many = [listed(OTHER[:-1] + d) for d in "123456"]
    web.cells.datasets = [*many, listed(DATASET, collection_id="c2", cell_count=9)]
    keys = [r["key"] for r in find(CELLS, "kidney", most=4)[1]]
    assert len(keys) == 4 and DATASET in keys


@pytest.mark.parametrize("kind", [CBIO, CELLS])
def test_a_service_that_is_down_is_named_and_stops_nothing_else(web, kind):
    (web.portal if kind == CBIO else web.cells).away = True
    (trace,), rows = find(kind, "kidney")
    assert rows == [] and trace["failure"] == "unavailable" and trace["kind"] == kind
    other, words = (CELLS, "kidney") if kind == CBIO else (CBIO, "bladder cancer")
    assert len(find(other, words)[1]) == 1


def age(kind, **more):
    old = timezone.now() - timedelta(days=8)
    StudyList.objects.filter(pk=kind).update(fetched=old, tried=old, **more)


def renew():
    async_to_sync(study_lists.poll)()


def test_nobody_waits_twice_for_a_service_that_is_down(web, monkeypatch):
    web.cells.away = True
    (first,), _ = find(CELLS, "kidney")
    asked = len(web.cells.requests)
    assert first["failure"] == "unavailable" and asked
    # The next one is told at once. The other collection is not affected.
    assert find(CELLS, "heart")[0][0]["failure"] == "unavailable"
    assert len(web.cells.requests) == asked
    assert find(CBIO, "bladder")[1]
    # After a minute it is asked again, and a list that arrives counts at once.
    web.cells.away = False
    monkeypatch.setattr(study_lists, "monotonic", lambda: monotonic() + study_lists.PAUSE + 1)
    assert find(CELLS, "kidney")[1] and not study_lists._away


def test_an_old_list_is_renewed_in_the_background(web):
    find(CBIO, "bladder cancer")
    renew()
    assert asked(web) == 1
    age(CBIO)
    web.portal.studies.append({**web.portal.study, "studyId": "blca_new_2024"})
    # The question doesn't wait for the new list.
    assert len(find(CBIO, "bladder cancer")[1]) == 1
    renew()
    assert len(find(CBIO, "bladder cancer")[1]) == 2
    assert asked(web) == 2


@pytest.mark.parametrize("kind", [CBIO, CELLS])
def test_a_list_that_did_not_come_in_time_is_fetched_in_the_background(web, kind):
    service = web.portal if kind == CBIO else web.cells
    words = "bladder cancer" if kind == CBIO else "kidney"
    renew()
    assert not web.requests  # Nobody asked for a list yet.
    service.away = True
    assert find(kind, words)[0][0]["failure"] == "unavailable"
    renew()  # The service is still down. The worker asks again only after an hour.
    service.away, before = False, len(service.requests)
    renew()
    assert len(service.requests) == before and not StudyList.objects.get(pk=kind).content
    old = timezone.now() - timedelta(hours=2)
    StudyList.objects.update(tried=old, claimed=old)
    renew()
    found = len(service.requests)
    assert found > before and find(kind, words)[1] and len(service.requests) == found


def test_the_background_waits_longer_for_a_slow_service(web, monkeypatch):
    async def slow(kind, client):
        await asyncio.to_thread(sleep, 0.2)
        return await fetch(kind, client)

    fetch = study_lists.fetch
    monkeypatch.setattr(study_lists, "fetch", slow)
    monkeypatch.setattr(study_lists, "SECONDS", 0.05)
    assert find(CBIO, "bladder cancer")[0][0]["failure"] == "timeout"
    renew()
    assert StudyList.objects.get(pk=CBIO).content and not study_lists._away


def test_an_unused_list_is_not_renewed(web):
    find(CBIO, "bladder cancer")
    age(CBIO, used=timezone.now() - timedelta(days=40))
    renew()
    assert asked(web) == 1


def test_the_old_list_stays_if_the_new_one_is_missing_or_far_too_short(web):
    web.portal.studies += [{**web.portal.study, "studyId": f"blca_{n}"} for n in range(6)]
    find(CBIO, "bladder cancer")
    age(CBIO)
    web.portal.away = True
    renew()
    assert StudyList.objects.get(pk=CBIO).content
    web.portal.away = False
    web.portal.studies = web.portal.studies[:1]
    age(CBIO)
    renew()
    assert len(StudyList.objects.get(pk=CBIO).content) == 8


def test_an_empty_list_is_never_kept(web):
    studies, web.portal.studies = web.portal.studies, []
    ((trace,), _) = find(CBIO, "bladder cancer")
    assert trace["failure"] == "invalid_response"
    study_lists.wanted(CBIO)
    renew()
    study_lists._held.clear()
    assert not StudyList.objects.exclude(fetched=None).exists()
    web.portal.studies = studies
    assert find(CBIO, "bladder cancer")[1]


def test_a_study_with_an_unusual_name_does_not_stop_a_search(web):
    web.portal.studies.append({**web.portal.study, "studyId": "Foo-msk"})
    ((trace,), found) = find(CBIO, "bladder cancer")
    assert found and "Foo-msk" not in [r["key"] for r in found]
    assert "failure" not in trace


def test_a_blocked_service_is_not_renewed(web, settings):
    find(CBIO, "bladder cancer")
    age(CBIO)
    settings.SEARCH_SERVICES = load_search({"SOLVIO_SEARCH_SERVICES": "ncbi"})
    renew()
    assert asked(web) == 1


# Numbers


@pytest.mark.parametrize(
    ("typed", "kind", "tidied"),
    [
        ("gse18732", GEO, "GSE18732"),
        (" BRCA_METABRIC ", CBIO, "brca_metabric"),
        (DATASET.upper(), CELLS, DATASET),
        ("GSE0", None, None),
        ("metabric", None, None),
        ("brca_metabric/../x", None, None),
        ("a_" * 40 + "a", None, None),
        ("", None, None),
        (None, None, None),
    ],
)
def test_a_number_says_which_collection_it_is_from(typed, kind, tidied):
    assert study_kinds.tidy(typed) == tidied
    found = study_kinds.kind_of(tidied)
    assert (found.name if found else None) == kind


def study(accession, *samples, **more):
    return {
        "accession": accession,
        "samples": [{"sample": s, "facts": {}} for s in samples],
        **more,
    }


def test_tumors_with_the_same_name_are_shared_if_the_name_is_long_enough():
    one = study("a_one", "TCGA-02-0001-01", "12", "Patient")
    two = study("a_two", "TCGA-02-0001-01", "12", "Patient")
    assert study_kinds.shared(one, two) == ["TCGA-02-0001-01"]
    assert study_kinds.shared(one, study("GSE1", "TCGA-02-0001-01")) == []


@pytest.mark.parametrize(
    "title",
    [
        "Molecular characterization of selectively vulnerable neurons in Alzheimer’s Disease: SFG microglia",
        "(Müller) glia -- all / part 1.",
        "…",
        "A" * 300,
    ],
)
def test_a_saved_dataset_gets_names_that_files_allow(title):
    about = {"accession": DATASET, "title": title}
    folder = study_kinds.folder(about)
    assert research_files.valid_folder("Public data/" + folder) and folder.endswith(DATASET[:8])
    assert research_files.valid_name(study_kinds.stem(about) + "_samples.csv")


def test_one_shared_sample_among_hundreds_is_not_worth_a_note():
    def study(accession, first, last):
        samples = [{"sample": f"P-{n:07}", "facts": {}} for n in range(first, last)]
        return {"accession": accession, "collection": CBIO, "samples": samples}

    large, other, small = study("a_x", 0, 500), study("b_x", 499, 900), study("c_x", 495, 520)
    assert dataset_fit.common(large, other) == 0
    assert dataset_fit.common(large, small) == 5
    assert dataset_fit.common(other, small) == 21


def test_donors_are_compared_within_one_paper():
    def cells(key, group, *donors):
        rows = [{"sample": d, "facts": {"donor_id": d}} for d in donors]
        return {"accession": key, "samples": rows, "group": group, "counted": "donor_id"}

    one = cells(DATASET, "Atlas", "D1", "D2")
    assert study_kinds.shared(one, cells(OTHER, "Atlas", "D2", "D2", "D3")) == ["D2"]
    assert study_kinds.shared(one, cells(OTHER, "Another", "D1")) == []


def test_every_reason_is_a_sentence():
    for accession in ("GSE1", STUDY, DATASET):
        for problem in ("missing", "record", "away", "something new"):
            assert study_kinds.said(accession, problem).endswith(".")
        assert study_kinds.said(accession, "") == ""
    assert "cBioPortal" in study_kinds.said(STUDY, "away")


def test_the_lists_are_plain_data(web):
    find(CELLS, "kidney")
    assert json.dumps(StudyList.objects.get(pk=CELLS).content)
