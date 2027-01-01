"""Research steps that read a public reference database."""

import json

import httpx
import pytest
from asgiref.sync import async_to_sync

from solvio import agent, evidence, ncbi, research_tasks, sources
from solvio.code_contract import BadReply
from solvio.models import Turn
from solvio.sources import CBIO, CELLS, CHEMBL, GENE, GEO, TRIALS, UNIPROT
from tests.test_code_chat import desk, native_pool, shared  # noqa: F401
from tests.test_research_tasks import MAIN, block, lead, look, planned, reported  # noqa: F401

pytestmark = pytest.mark.django_db
ASK = "What do the proteins that differ most do?"
NAMED = "What do IL6 and CXCL8 do?"
FILES = [
    dict(
        name="smith_unpublished.csv",
        columns=[dict(name=n) for n in ("arm", "IL6", "il6_pg", "marker3", "CXCL8")],
    )
]
RESULTS = [dict(groups=[dict(where=dict(arm=v)) for v in ("KX-4471", "Placebo")])]


def plan(*names, database=UNIPROT, **extra):
    """A main analysis and then a lookup."""
    return block(
        approach="Compare the arms, then look up what differs.",
        steps=[
            dict(title="Main comparison", question=MAIN),
            dict(title="What they do", kind="lookup", question=ASK, database=database, names=names),
        ],
        **extra,
    )


def begin(d, reply, **options):
    made = d.start(databases=True, **options)
    assert made.status_code == 202, made.content
    d.script = [reply]
    d.step()
    return Turn.objects.get(pk=made.json()["id"])


def check(names, database=UNIPROT, said="", databases=(UNIPROT, CHEMBL, TRIALS)):
    step = research_tasks.Step(
        title="Lookup", kind="lookup", question=ASK, database=database, names=names
    )
    task = dict(literature=True, methods=[], databases=list(databases))
    return research_tasks.check_step(step, task, FILES, said=said, results=RESULTS)


def test_only_public_names_go_to_a_database():
    # A gene symbol is a standard name, even if a column of the file has it.
    assert check(["IL6", "CXCL8", " il6 "]).names == ["IL6", "CXCL8"]
    for leak in ("il6_pg", "marker3", "KX-4471", "smith_unpublished"):
        with pytest.raises(BadReply, match="must not be sent to UniProt"):
            check(["IL6", leak])
    assert check(["KX-4471"], CHEMBL, said="How does KX-4471 act?").names == ["KX-4471"]
    # Punctuation that a database could read as part of a query never gets there.
    assert check(["TNF[Title]", "HLA-A"]).names == ["TNF Title", "HLA-A"]
    with pytest.raises(BadReply, match="without AND, OR or NOT"):
        check(["IL6 OR TNF"])
    with pytest.raises(BadReply, match="too long"):
        check(["interleukin " * 6])


def test_a_lookup_needs_an_allowed_database_and_few_names():
    assert check(["IL6"], "uniprot").database == UNIPROT
    with pytest.raises(BadReply, match="one of these: UniProt, ChEMBL"):
        check(["IL6"], "GeneCards")
    with pytest.raises(BadReply, match="not available"):
        check(["IL6"], databases=())
    with pytest.raises(BadReply, match="at most 6"):
        check([f"IL{n}" for n in range(1, 9)])
    with pytest.raises(BadReply, match="at most 3"):
        check(["metformin", "sepsis", "adults", "mortality"], TRIALS)


@pytest.mark.parametrize("database", [CBIO, CELLS])
def test_a_lookup_of_studies_names_more_than_a_gene(database):
    both = (CBIO, CELLS, UNIPROT)
    for names in (["IL6"], ["IL6", "survival"], ["IL6", "CXCL8"]):
        with pytest.raises(BadReply, match="A gene alone finds nothing"):
            check(names, database, databases=both)
    assert check(["breast cancer", "TP53"], database, databases=both).names[1] == "TP53"
    # The plan can leave the names to a result, and other databases are about genes.
    assert check([], database, databases=both).names == []
    assert check(["IL6"], UNIPROT, databases=both).names == ["IL6"]


def test_a_lookup_can_ask_for_tumors_of_any_kind():
    assert check(["cancer", "TP53"], CBIO, databases=(CBIO,)).names == ["cancer", "TP53"]


def test_a_pubmed_question_may_name_a_gene_that_is_a_column():
    task = dict(literature=True, methods=[])
    ask = "Is IL6 raised in sepsis according to trials?"
    step = research_tasks.Step(title="Papers", kind="literature", question=ask, names=["IL6"])
    checked = research_tasks.check_step(step, task, FILES)
    assert (checked.question, checked.names) == (ask, [])


def test_a_task_reads_databases_only_if_the_researcher_allowed_it(lead):  # noqa: F811
    d = lead
    root = d.begin()
    assert look(root)["databases"] == [] and '"databases"' not in d.sent[0][0]


def test_names_can_wait_for_a_result_and_reach_the_report(lead):  # noqa: F811
    d = lead
    root = begin(d, plan())
    task = look(root)
    assert task["databases"] == list(research_tasks.DATABASES)
    shown = json.loads(d.sent[0][0])["databases"]
    assert list(shown) == task["databases"] and "human protein" in shown[UNIPROT]
    assert task["steps"][1]["names"] == []
    d.analysis()
    # Without names there is nothing to look up.
    d.script = [
        block(next=dict(step=2)),
        block(next=dict(step=2, names=["IL6", "CXCL8"], question=NAMED)),
    ]
    d.step()
    assert "Give the names to look up" in d.sent[-1][2]
    task = look(root)
    step = task["steps"][1]
    # Names that were left open are part of the plan, not a change to it.
    assert step["names"] == ["IL6", "CXCL8"] and "changed" not in step
    turn = Turn.objects.get(pk=task["turn"])
    assert (turn.mode, turn.tools, turn.question) == ("research", [UNIPROT], NAMED)
    assert turn.plan["lookups"] == [
        dict(kind=UNIPROT, terms=["IL6"]),
        dict(kind=UNIPROT, terms=["CXCL8"]),
    ]
    Turn.objects.filter(pk=turn.pk).update(
        status="complete",
        answer="IL6 is a cytokine of 212 amino acids [1]. No record was found for CXCL8.",
        sources=[dict(title="Interleukin-6", kind=UNIPROT)],
    )
    research_tasks.sweep()
    assert look(root)["steps"][1]["outcome"] == "1 record from UniProt"
    d.decide(next="report")
    done = json.loads(d.sent[-1][0])["finished_steps"][1]
    assert (done["database"], done["names"]) == (UNIPROT, ["IL6", "CXCL8"])
    assert done["result"]["records"] == ["Interleukin-6"]
    # A number from a record counts only where the text names the database.
    d.script = [
        reported(findings=[dict(text="UniProt lists 212 amino acids for IL6.", steps=[1, 2])])
    ]
    d.step()
    report = Turn.objects.get(pk=look(root)["report"]).plan["generated"]["report"]
    assert len(report["findings"]) == 1 and report["removed"] == 0


def test_other_names_need_a_reason_and_show_as_a_change(lead):  # noqa: F811
    d = lead
    root = begin(d, plan("TNF"))
    d.analysis()
    d.script = [
        block(next=dict(step=2, names=["IL6"])),
        block(next=dict(step=2, names=["IL6"], why="Step 1 found IL6 and not TNF.")),
    ]
    d.step()
    assert "which result calls for other names" in d.sent[-1][2]
    step = look(root)["steps"][1]
    assert (step["names"], step["changed"]) == (["IL6"], "Step 1 found IL6 and not TNF.")


def test_a_lookup_added_after_a_result_matches_all_names_of_a_trial(lead):  # noqa: F811
    d = lead
    root = begin(d, planned())
    d.analysis()
    d.decide(
        next=dict(
            title="Registered trials",
            kind="lookup",
            database=TRIALS,
            names=["metformin", "sepsis"],
            question="Which trials test metformin in sepsis?",
            why="The goal asks for trials.",
        )
    )
    task = look(root)
    turn = Turn.objects.get(pk=task["turn"])
    assert turn.plan["lookups"] == [dict(kind=TRIALS, terms=["metformin", "sepsis"])]
    # Finished and current steps come first.
    assert [s["title"] for s in task["steps"][:2]] == ["Main comparison", "Registered trials"]


def test_a_plan_needs_an_analysis_and_a_new_question_drops_the_names(lead):  # noqa: F811
    d = lead
    only = dict(title="What it does", kind="lookup", question=ASK, database=UNIPROT, names=["IL6"])
    made = d.start(databases=True, review=True)
    d.script = [block(approach="Look it up.", steps=[only]), plan("IL6")]
    d.step()
    assert "must use the researcher's files" in d.sent[-1][2]
    root = Turn.objects.get(pk=made.json()["id"])
    task = look(root)
    other = "What do the proteins with the smallest change do?"
    kept = [dict(id=s["id"], question=s["question"]) for s in task["steps"]]
    d.act(root, "start", steps=[kept[0], dict(kept[1], question=other)])
    step = look(root)["steps"][1]
    assert (step["question"], step["database"], step["names"]) == (other, UNIPROT, [])


def row(kind, title, **extra):
    return dict(sources.record(kind, title, "https://example.org", title, "Text"), **extra)


def test_the_record_with_the_exact_name_wins():
    genes = [row(GENE, "TNFSF13 · ligand"), row(GENE, "TNF · tumor necrosis factor")]
    assert sources.called("TNF", genes) == genes[1:]
    proteins = [
        row(UNIPROT, "Interleukin-6 receptor", primaryGene="IL6R"),
        row(UNIPROT, "Interleukin-6", primaryGene="IL6"),
    ]
    assert sources.called("il6", proteins) == proteins[1:]
    assert sources.called("gp130", proteins) == proteins


def test_queries_are_exact_first():
    assert sources.query_for(UNIPROT, ["TNF"]).startswith("gene_exact:TNF AND")
    assert sources.query_for(UNIPROT, ["transthyretin"]).startswith("(transthyretin) AND")
    assert "AREA[ConditionSearch](sepsis)" in sources.exact_query(TRIALS, ["metformin", "sepsis"])
    assert sources.exact_query(GEO, ["psoriasis", "skin"]).startswith("psoriasis[Title] AND skin")
    preview = evidence.preview_search(
        dict(sources=[GEO], lookups=[dict(kind=GEO, terms=["psoriasis", "skin"])]),
        {GEO: "NCBI"},
    )
    assert preview[0]["query"] == sources.exact_query(GEO, ["psoriasis", "skin"])
    assert preview[0]["retry"] == sources.query_for(GEO, ["psoriasis", "skin"])


@pytest.mark.parametrize(
    ("strict", "asked", "kept"), [(2, [True], 1), (0, [True, False], 1), (None, [True], 0)]
)
def test_a_lookup_widens_only_if_nothing_matched(monkeypatch, strict, asked, kept):
    sent = []

    async def search(client, kind, terms, *, exact=False):
        sent.append(exact)
        count = strict if exact else 5
        return dict(kind=kind, count=count, kept=0), [row(kind, "A trial")] if count else []

    monkeypatch.setattr(evidence, "search", search)
    attempts, records = async_to_sync(evidence.look_up)(TRIALS, ["metformin", "sepsis"])
    assert (len(attempts), sent, len(records)) == (len(asked), asked, kept)


def test_a_lookup_searches_without_asking_a_model_for_words(monkeypatch, lead):  # noqa: F811
    """The step's own names are sent, one at a time, and the answer hears which had no record."""
    d = lead
    root = begin(d, plan("IL6", "CXCL8"))
    d.analysis()
    d.decide(next=dict(step=2))
    sent, systems = [], []

    async def look_up(kind, terms):
        sent.append((kind, terms))
        found = [row(UNIPROT, "Interleukin-6", service="UniProt")] if terms == ["IL6"] else []
        trace = dict(kind=kind, query=terms[0], service="UniProt", count=len(found), kept=0)
        return [trace], found

    async def generate(system, messages, **options):
        systems.append((options.get("planning"), system))
        yield "IL6 is a cytokine [1]."

    monkeypatch.setattr(evidence, "look_up", look_up)
    monkeypatch.setattr(agent, "generate", generate)
    d.step()
    assert sent == [(UNIPROT, ["IL6"]), (UNIPROT, ["CXCL8"])]
    ((planning, system),) = systems
    assert not planning and "No record was found for: CXCL8. Say so." in system
    task = look(root)
    assert task["steps"][1]["outcome"] == "1 record from UniProt"
    turn = Turn.objects.get(pk=task["steps"][1]["turn"])
    assert [s["focus"] for s in turn.searches] == ["IL6", "CXCL8"]
    assert "“CXCL8” returned no usable records" in turn.notice


def test_a_record_without_a_description_is_not_missing():
    protein = dict(
        primaryAccession="P31151",
        proteinDescription=dict(recommendedName=dict(fullName=dict(value="Protein S100-A7"))),
        genes=[dict(geneName=dict(value="S100A7"))],
    )
    _, (found,) = sources.annotation(UNIPROT, dict(results=[protein]), 3)
    assert found["excerpt"] == (
        "This record exists but has no description of the protein's function."
    )
    gene = {"1": dict(name="ABC1", description="a gene", maplocation="1q21")}
    assert "no summary" in sources.summaries_for(GENE, ["1"], gene)[0]["excerpt"]


async def test_a_dataset_lookup_keeps_the_largest_series(monkeypatch):
    async def no_delay():
        pass

    monkeypatch.setattr(ncbi, "pace", no_delay)
    sizes = {str(i): n for i, n in enumerate([4, 170, 6, "", 12, 90, 8, 30], 1)}
    asked = []

    def respond(request):
        asked.append(dict(request.url.params))
        if len(asked) == 1:
            return httpx.Response(
                200, json={"esearchresult": {"count": "105", "idlist": list(sizes)}}
            )
        rows = {
            uid: dict(
                accession="GSE" + uid,
                title="Skin",
                summary="Biopsies.",
                taxon="Homo sapiens",
                gdstype="Expression profiling by array",
                pdat="2012/07/26",
                n_samples=n,
            )
            for uid, n in sizes.items()
        }
        return httpx.Response(200, json={"result": rows})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, records = await evidence.search(client, GEO, ["psoriasis", "skin"], exact=True)
    assert asked[0]["retmax"] == "100"
    assert [r["key"] for r in records] == ["GSE2", "GSE6", "GSE8", "GSE5", "GSE7", "GSE3"]
    assert records[0]["excerpt"] == (
        "170 samples. Expression profiling by array. Released 2012-07-26. Biopsies."
    )
    assert (trace["count"], trace["kept"]) == (105, 6)
    assert trace["sort"] == "number of samples (largest first)"
