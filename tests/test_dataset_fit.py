"""Finding public studies for a question: what is asked, what a program counts, what is shown."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from solvio import agent, dataset_fit, evidence, geo_files
from solvio import geo_records as geo
from solvio.catalog import routes
from solvio.evidence import preview_search
from solvio.models import Conversation, PublicDataset, Turn
from solvio.search_http import PublicSearch
from solvio.search_policy import load_search, signature
from solvio.sources import GEO, PUBMED
from tests.geo_samples import Server, numbers, people, series

pytestmark = pytest.mark.django_db(transaction=True)
QUESTION = "NQO1 is higher in our smokers. Does that hold in another study of airway cells?"
SMOKERS = [["smoking status: current"] * 3 + ["smoking status: never"] * 2 + ["smoking status: "]]
ROWS = numbers(["p1_at"], 6)


def record(accession="GSE900001", facts=SMOKERS, n=6, start=1, **more):
    found = geo.combine(
        accession,
        [geo.read_matrix(series(accession, people(n, start), facts=facts, rows=ROWS, **more))],
    )
    return {**found, "tables": [{"size": 1000, "rows": 1}], "problem": ""}


def group(name, *values, fact="smoking status"):
    return {"name": name, "fact": fact, "values": list(values)}


PAIR = [group("current smokers", "current"), group("never smokers", "never")]


def reply(*studies, need="current and never smokers"):
    return json.dumps({"need": need, "studies": list(studies)})


def judged(item, found=None):
    """What is kept of the judgment of one study."""
    raw = reply({"study": "GSE900001", "fit": "yes", **item})
    return dataset_fit.judged(raw, {1: found or record()}, QUESTION)[0][1]


# What the model says, and what a program makes of it


def test_a_program_counts_the_groups():
    kept = judged({"groups": PAIR, "why": "With age", "uses": ["Smoking_Status", "pulse"]})
    assert kept["groups"] == [
        {"name": "current smokers", "samples": 3},
        {"name": "never smokers", "samples": 2},
    ]
    assert (kept["why"], kept["uses"]) == ("With age", ["smoking status"])


@pytest.mark.parametrize(
    "groups",
    [
        [PAIR[0], group("former smokers", "former")],
        [PAIR[0], group("never smokers", "never", fact="history")],
        [PAIR[0], group("never smokers")],
        [PAIR[0], group("never smokers", "")],
        [PAIR[0], group("never smokers", 5)],
    ],
)
def test_a_group_that_is_not_in_the_record_gets_no_number(groups):
    kept = judged({"groups": groups})["groups"]
    # With one number only, the other group would seem to be missing.
    assert [set(g) for g in kept] == [{"name"}, {"name"}]


@pytest.mark.parametrize("name", ["3 current smokers", "current smokers (n=77)", "", None])
def test_a_count_of_the_model_is_never_shown(name):
    assert judged({"groups": [{**PAIR[0], "name": name}, PAIR[1]]})["groups"] == []


def test_groups_are_counted_in_the_right_tissue_only():
    tissue = ["tissue: airway"] * 2 + ["tissue: blood"] + ["tissue: airway"] * 3
    found = record(facts=[*SMOKERS, tissue])
    only = {"fact": "tissue", "values": ["airway"]}
    assert [g["samples"] for g in judged({"groups": PAIR, "only": only}, found)["groups"]] == [2, 2]
    only = {"fact": "tissue", "values": ["skin"]}
    assert "samples" not in judged({"groups": PAIR, "only": only}, found)["groups"][0]


def test_a_group_can_be_a_pattern_of_the_titles():
    kept = judged({"groups": [group("everyone", "airway, person #", fact="title")]})
    assert kept["groups"] == [{"name": "everyone", "samples": 6}]


def test_words_with_an_invented_number_are_left_out():
    kept = judged(
        {"why": "Has 512 smokers", "note": "Ask the 40 authors", "uses": ["smoking status"]}
    )
    assert kept["why"] == "smoking status: current (3), never (2)"
    assert kept["note"] == ""
    assert judged({"why": "Measured in 2019 airways"})["why"] == ""
    assert judged({"why": "A study called GSE900001"})["why"] == "A study called GSE900001"


def test_a_note_can_name_another_study_of_the_list():
    said = {"study": "GSE900001", "fit": "yes", "note": "Same people as GSE900002"}
    pair = {1: record(), 2: record("GSE900002")}
    assert dataset_fit.judged(reply(said), pair, QUESTION)[0][1]["note"] == said["note"]
    # A number that isn't in the list can be made up.
    assert dataset_fit.judged(reply(said), {1: pair[1]}, QUESTION)[0][1]["note"] == ""


@pytest.mark.parametrize(
    "raw", ["", "{", "[]", '{"studies":3}', reply({"study": "GSE5", "fit": "yes"})]
)
def test_a_reply_that_can_not_be_used(raw):
    with pytest.raises(ValueError):
        dataset_fit.judged(raw, {1: record()}, QUESTION)


@pytest.mark.parametrize(
    ("question", "genes"),
    [
        ("Does survival differ by TP53 mutation?", ["TP53"]),
        ("Do HER2 positive tumors with lost p53 and PD-L1 differ?", ["ERBB2", "TP53", "CD274"]),
        ("FGFR3-mutant and BRCA1/2-mutant tumors", ["FGFR3", "BRCA1", "BRCA2"]),
        ("The set of MSK-IMPACT patients, and the IMPACT of age", []),
        ("met patients who can kit up", []),
    ],
)
def test_genes_are_found_in_a_question(question, genes):
    assert dataset_fit.genes_of(question) == genes


def test_a_question_about_one_study_needs_no_judgment():
    assert dataset_fit.judged(reply(need=""), {1: record()}, QUESTION) == ({}, "", ["NQO1"])


def test_the_text_for_the_answer_holds_the_recorded_facts():
    found = record()
    text = dataset_fit.excerpt(found, "")
    assert (
        "smoking status: current (3), never (2)" in text
        and "A table of values can be saved" in text
    )
    found.update(summary="word " * 2000, problem="raw")
    text = dataset_fit.excerpt(found, "")
    assert len(text) <= dataset_fit.EXCERPT + 1 and geo.PROBLEMS["raw"] in text


def test_shared_samples_count_for_the_later_study():
    records = {1: record(), 2: record("GSE900002", start=4), 3: record("GSE900003", start=100)}
    assert dataset_fit.overlaps(records, [2, 1, 3], {}) == {
        1: [{"with": "GSE900002", "samples": 3}]
    }
    saved = {
        n: {"accession": n, "title": "Saved", "samples": samples}
        for n, samples in (
            ("GSE77", [{"sample": "GSM900101"}]),
            ("GSE900003", records[3]["samples"]),
        )
    }
    assert dataset_fit.overlaps(records, [3], saved) == {
        3: [{"with": "GSE77", "samples": 1, "saved": True}]
    }


# The search


@pytest.mark.parametrize(
    ("terms", "kept"),
    [
        (["asthma", "gene expression", "airway"], ["asthma", "airway"]),
        (["asthma", "RNA expression data", "transcriptomics"], ["asthma"]),
        (["gene expression"], ["gene expression"]),
        (["PD-L1 expression", "melanoma"], ["PD-L1 expression", "melanoma"]),
    ],
)
def test_words_that_every_study_has_are_not_searched(terms, kept):
    assert dataset_fit.concepts(terms) == kept


@pytest.mark.parametrize(
    ("question", "found"),
    [
        ("What do GSE12 and gse34 measure?", ["GSE12", "GSE34"]),
        ("Is there a study like GSE12?", []),
        ("Is GSE12 larger than another study?", []),
        ("NQO1 is higher in GSE12. Does it hold in a different cohort?", []),
        ("Does the difference in GSE12 hold in other cohorts?", []),
        ("Can I replicate the finding of GSE12 elsewhere?", []),
        ("NQO1 was up in GSE12. Is there a public dataset where I can check that?", []),
        ("Find an independent study to confirm GSE12.", []),
        ("Can GSE12 confirm that NQO1 is higher in smokers?", ["GSE12"]),
        ("Is there survival data in GSE12?", ["GSE12"]),
        ("Which study is larger, GSE12 or GSE34?", ["GSE12", "GSE34"]),
    ],
)
def test_a_question_can_name_its_studies(question, found):
    assert dataset_fit.named(question) == found


@pytest.mark.parametrize(
    ("question", "first"),
    [
        ("NQO1 was up in GSE900004. Does it hold in a different cohort of airway cells?", True),
        ("Is there a study like GSE900004 of airway cells?", False),
    ],
)
def test_a_search_for_other_data_does_not_ask_for_the_named_study(monkeypatch, question, first):
    async def planned(*args, **kwargs):
        return ["GSE900004", "smokers", "airway"], GEO, []

    monkeypatch.setattr(evidence, "plan", planned)
    found = asyncio.run(evidence.prepare("research", question, [], [GEO], None))
    assert found["terms"] == ["smokers", "airway"]
    assert found.get("analysed") == (["GSE900004"] if first else None)


def test_values_that_differ_by_a_sign_are_counted_apart():
    days = [[f"day: {d}" for d in (-7, -7, 0, 7, 7, 70)]]
    week = [group("before", "-7", fact="day"), group("one week after", "7", fact="day")]
    kept = judged({"groups": week}, record(facts=days))
    assert [g["samples"] for g in kept["groups"]] == [2, 2]
    cells = [[f"cells: {c}" for c in ("CD4-", "CD4-", "CD4+", "CD4", "non-smoker", "non smoker")]]
    named = [group("negative", "CD4-", fact="cells"), group("others", "Non_Smoker", fact="cells")]
    kept = judged({"groups": named}, record(facts=cells))
    assert [g["samples"] for g in kept["groups"]] == [2, 2]


def test_a_record_without_a_date_can_be_shown():
    assert dataset_fit.about({**record(), "released": None})["year"] == ""


def test_a_step_of_a_task_searches_as_its_plan_says(ncbi):
    found = {"sources": [GEO], "lookups": [{"kind": GEO, "terms": ["smokers", "airway"]}]}

    async def steps():
        return [r async for r in evidence.collect({**found, "readDatasets": 12}, {})]

    ((_, (attempts, records)),) = asyncio.run(steps())
    assert [a["limit"] for a in attempts] == [12, 12] and len(records) == 4


def plan(*terms, **more):
    return {"terms": list(terms), "sources": [GEO], "readDatasets": 12, **more}


def test_the_plan_shows_every_search_and_what_is_read():
    (shown,) = preview_search(plan("asthma", "airway", "steroids"), {GEO: "NCBI"})
    assert shown["query"].startswith("asthma[Title] AND airway[Title] AND steroids[Title]")
    assert shown["retry"].startswith("asthma AND airway AND steroids")
    assert (shown["limit"], shown["retryAtMost"]) == (12, 11)
    assert shown["readDatasets"] == {
        "limit": 12,
        "service": "NCBI",
        "wider": "asthma AND airway AND gse[Entry Type]",
    }
    (shown,) = preview_search(plan("GSE12", "GSE34"), {GEO: "NCBI"})
    assert shown["query"] == "(GSE12[Accession] OR GSE34[Accession]) AND gse[Entry Type]"
    assert "retry" not in shown


@pytest.mark.parametrize(
    ("change", "reads"),
    [
        ({}, True),
        ({"mode": "investigation"}, False),
        ({"plan": {"sources": [PUBMED]}}, False),
        ({"plan": {"sources": [GEO], "lookups": []}}, True),
        ({"plan": {"sources": [GEO, PUBMED], "lookups": []}}, False),
    ],
)
def test_only_a_search_for_datasets_reads_them(settings, change, reads):
    turn = SimpleNamespace(**{"mode": "research", "plan": {"sources": [GEO]}, **change})
    dataset_fit.allow(turn)
    assert ("readDatasets" in turn.plan) is reads
    turn.plan.pop("readDatasets", None)
    settings.DATASETS_PER_QUESTION = 0
    dataset_fit.allow(turn)
    assert "readDatasets" not in turn.plan


def summary(accession, title, n=6, kind="Expression profiling by array", text="Airway cells."):
    return dict(accession=accession, title=title, summary=text, n_samples=n, gdstype=kind,
                pdat="2019/03/05", taxon="Homo sapiens")  # fmt: skip


@pytest.fixture
def ncbi(monkeypatch):
    """GEO's search and file server with four studies."""

    async def now():
        pass

    server = Server()
    server.rows = {
        "1": summary("GSE900001", "Airway cells of smokers"),
        "2": summary("GSE900002", "Methylation of smokers", 900, "Methylation profiling by array"),
        "3": summary("GSE900003", "Smokers and their skin", 6),
        "4": summary("GSE900004", "Airway cells of smokers again", 60),
    }
    server.asked = []
    server.study("GSE900001", series("GSE900001", people(6), facts=SMOKERS, rows=ROWS))
    kind = "Methylation profiling by array"
    server.study("GSE900002", series("GSE900002", people(2, 20), kind=kind))
    server.study("GSE900004", series("GSE900004", people(6, 4), facts=SMOKERS, rows=ROWS))

    def answer(request):
        if request.url.host != "eutils.ncbi.nlm.nih.gov":
            return server(request)
        params = request.url.params
        if "term" in params:
            server.asked.append(params["term"])
            ids = [i for i, r in server.rows.items() if "Title" not in params["term"] or i in "14"]
            return httpx.Response(
                200, json={"esearchresult": {"count": str(len(ids)), "idlist": ids}}
            )
        ids = params["id"].split(",")
        return httpx.Response(200, json={"result": {i: server.rows[i] for i in ids}})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **options: real(transport=httpx.MockTransport(answer))
    )
    monkeypatch.setattr(geo_files, "pace", now)
    monkeypatch.setattr("solvio.ncbi.pace", now)
    monkeypatch.setattr(geo_files, "WAIT", 0)
    return server


def test_studies_close_to_the_question_come_first(ncbi):
    attempts, records = asyncio.run(evidence.find_studies(GEO, ["smokers", "airway"], 12))
    assert [r["key"] for r in records] == ["GSE900004", "GSE900001", "GSE900003", "GSE900002"]
    assert [(a["count"], a["kept"]) for a in attempts] == [(2, 2), (4, 2)]
    _, records = asyncio.run(evidence.find_studies(GEO, ["smokers", "airway"], 2))
    assert len(records) == 2


def test_other_searches_keep_their_limits():
    client = object()
    assert PublicSearch(client, GEO, "NCBI", "x", closest=("x",), most=12).limit == 12
    assert PublicSearch(client, GEO, "NCBI", "x").limit == 6


# A question, from its search to the answer


class Model:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    async def __call__(self, system, messages, **options):
        self.calls.append((options.get("stage", "answer"), system, messages[-1]["content"]))
        said = self.replies.pop(0)
        if isinstance(said, Exception):
            raise said
        yield said


def ask(monkeypatch, *replies, **given):
    user = User.objects.create_user("ann")
    thread = Conversation.objects.create(owner=user, title="x")
    turn = Turn.objects.create(
        thread=thread,
        question=QUESTION,
        mode="research",
        tools=[GEO],
        provider="ollama",
        model="ergo:cloud",
        plan={"policy": signature(None), **given},
        status="running",
        started=timezone.now(),
    )
    terms = '{"terms":["smokers","airway"],"trials":false,"resource":"expression_data"}'
    # A step that looks up given words needs no model to choose them.
    model = Model(*([] if "lookups" in given else [terms]), *replies)
    for module in ("agent", "evidence", "dataset_fit"):
        monkeypatch.setattr(f"solvio.{module}.generate", model)

    async def steps():
        return [
            (t.stage, json.loads(json.dumps(t.plan.get("datasets"))))
            async for t in agent.run(turn, [], routes()["default"])
        ]

    return turn, model, asyncio.run(steps())


GOOD = {"study": "GSE900001", "fit": "yes", "groups": PAIR, "uses": ["smoking status"], "note": ""}
NOT = {"study": "GSE900002", "fit": "no", "groups": [], "why": "It measures methylation"}


def test_a_question_gets_its_studies_with_reasons(monkeypatch, ncbi):
    again = {**GOOD, "study": "GSE900004"}
    turn, model, steps = ask(monkeypatch, reply(GOOD, NOT, again), "Use GSE900004 first [1].")
    assert turn.status == "complete", turn.notice
    listed = turn.plan["datasets"]["studies"]
    assert [(e["accession"], e.get("fit"), e["state"]) for e in listed] == [
        ("GSE900004", "yes", "ready"),
        ("GSE900001", "yes", "ready"),
        ("GSE900002", "no", "ready"),
        ("GSE900003", None, "failed"),
    ]
    assert listed[1]["shares"] == [{"with": "GSE900004", "samples": 3}]
    assert listed[2]["said"] == geo.PROBLEMS["kind"]
    assert listed[3]["said"] == geo.PROBLEMS["missing"]
    assert [g["samples"] for g in listed[0]["groups"]] == [3, 2]
    # The list fills up while the studies are read.
    assert [s for s, _ in steps if "Reading 4 studies" in s][-1] == "Reading 4 studies · 4 finished"
    # Studies that are finished at the same moment appear together.
    shown = [d["step"] for _, d in steps if d]
    assert shown == sorted(shown) and len(set(shown)) >= 3
    # The judgment and the answer see the recorded facts. NCBI gets words and numbers only.
    assert [c[0] for c in model.calls] == ["planning", "datasets", "answer"]
    assert '["current", 3]' in model.calls[1][2]
    payload = json.loads(model.calls[2][2])
    assert payload["studyList"][0]["fit"] == "yes" and dataset_fit.GUIDE in model.calls[2][1]
    assert "smoking status: current (3), never (2)" in turn.sources[0]["excerpt"]
    assert not any("NQO1" in str(r.url) for r in ncbi.requests)
    assert not any("NQO1" in term for term in ncbi.asked)
    # The next question about these studies needs no new reading.
    assert PublicDataset.objects.exclude(content=None).count() == 3


def test_a_lookup_never_recommends_the_study_that_the_task_analysed(monkeypatch, ncbi):
    again = {**GOOD, "study": "GSE900004"}
    turn, model, _ = ask(
        monkeypatch,
        reply(GOOD, NOT, again),
        "Use GSE900001 first [1].",
        lookups=[{"kind": GEO, "terms": ["smokers", "airway"]}],
        analysed=["GSE900004"],
    )
    assert turn.status == "complete", turn.notice
    listed = {e["accession"]: e for e in turn.plan["datasets"]["studies"]}
    assert listed["GSE900004"]["first"] and not dataset_fit.usable(listed["GSE900004"])
    assert dataset_fit.usable(listed["GSE900001"]) and "first" not in listed["GSE900001"]
    told = json.loads(model.calls[-1][2])
    assert told["theFindingCameFrom"] == {"studies": ["GSE900004"]}
    assert [s.get("thisIsTheFirstData", False) for s in told["studyList"]].count(True) == 1


def test_an_unreadable_judgment_is_asked_for_once_more(monkeypatch, ncbi):
    turn, model, _ = ask(monkeypatch, "Sorry", reply(GOOD), "Fine [1].")
    assert [c[0] for c in model.calls] == ["planning", "datasets", "datasetsAgain", "answer"]
    assert turn.plan["datasets"]["studies"][0]["accession"] == "GSE900001"


def test_studies_are_shown_without_a_judgment_if_the_model_fails(monkeypatch, ncbi):
    turn, _, _ = ask(monkeypatch, "No", "No", "They are listed [1].")
    assert (turn.status, turn.plan["datasets"]["unjudged"]) == ("complete", True)
    assert len(turn.plan["datasets"]["studies"]) == 4


def test_ncbi_can_be_down_after_the_search(monkeypatch, ncbi):
    ncbi.down = True
    turn, _, _ = ask(monkeypatch, "I couldn’t read their samples [1].")
    assert turn.status == "complete"
    assert {e["problem"] for e in turn.plan["datasets"]["studies"]} == {"away"}


def test_a_review_shows_the_reading_before_anything_is_sent(monkeypatch, ncbi):
    monkeypatch.setattr(agent, "required_reviews", lambda sources: [GEO])
    turn, _, _ = ask(monkeypatch)
    assert turn.status == "awaiting" and not ncbi.asked
    assert turn.plan["queries"][0]["readDatasets"]["limit"] == 12
    assert evidence.matches_review(turn, {GEO: "NCBI"})
    turn.plan["readDatasets"] = 20
    assert not evidence.matches_review(turn, {GEO: "NCBI"})


def test_without_geo_nothing_is_read(settings):
    settings.SEARCH_SERVICES = load_search({"SOLVIO_SEARCH_SERVICES": "europe_pmc"})
    turn = SimpleNamespace(mode="research", plan={"sources": [GEO]})
    dataset_fit.allow(turn)
    assert "readDatasets" not in turn.plan
