from types import SimpleNamespace

import pytest

from solvio import agent, evidence
from solvio.sources import ENSEMBL, GEO, PUBMED, UNIPROT, WEB, annotation


@pytest.mark.parametrize(
    "resource,expected",
    [
        ("expression_data", GEO),
        ("gene_location", ENSEMBL),
        ("protein_function", UNIPROT),
        ("literature", PUBMED),
        ("search_web", PUBMED),
        ("run_code", PUBMED),
        ([], PUBMED),
    ],
)
async def test_planner_can_only_select_enabled_references(monkeypatch, resource, expected):
    async def propose(*args):
        return {"resource": resource, "terms": ["HBB", "expression"], "trials": False}

    monkeypatch.setattr(evidence, "proposal", propose)
    plan = await evidence.prepare("research", "Reference lookup", [], [], None)
    assert plan["sources"] == [expected]
    if expected in (ENSEMBL, UNIPROT):
        assert plan["terms"] == ["HBB"]
    explicit = await evidence.prepare("research", "Reference lookup", [], [PUBMED], None)
    assert explicit["sources"] == [PUBMED]
    if expected != PUBMED:
        monkeypatch.setattr(evidence, "services", lambda: {PUBMED: "NCBI"})
        assert await evidence.prepare("research", "Reference lookup", [], [], None) == {
            "unavailableReference": expected
        }


def test_gene_metadata_includes_only_complete_location():
    record = dict(
        id="ENSG00000000001",
        display_name="EXAMPLE",
        assembly_name="GRCh38",
        start=110,
        end=320,
        seq_region_name="X",
        strand=-1,
        object_type="Gene",
        species="homo_sapiens",
        description="Example",
        biotype="protein_coding",
    )

    def excerpt(**changes):
        return annotation(ENSEMBL, record | changes, 1)[1][0]["excerpt"]

    assert "GRCh38, chromosome X, start 110, end 320, strand -1" in excerpt()
    for changes in (
        dict(start=True),
        dict(end=100),
        dict(strand=0),
        dict(assembly_name=""),
        dict(seq_region_name=None),
        dict(species="other"),
        dict(object_type="Transcript"),
    ):
        assert excerpt(**changes) == "Example"


def test_web_followup_only_carries_public_terms_from_same_provider():
    service = agent.services()[WEB]
    prior = SimpleNamespace(
        question="private wording",
        answer="untrusted answer",
        sources=[{"kind": WEB}],
        attachment=None,
        tools=[WEB],
        plan={"terms": ["R01", "due dates"], "policy": "a"},
        searches=[{"kind": WEB, "query": "R01 due dates", "service": service}],
    )
    turn = SimpleNamespace(question="And for a resubmission?", tools=[WEB], plan={"policy": "a"})
    assert agent.previous_web_terms(turn, [prior]) == ["R01 due dates"]
    for changes in (
        dict(question="Tell me about exercise"),
        dict(tools=[WEB, PUBMED]),
        dict(plan={"policy": "b"}),
    ):
        assert not agent.previous_web_terms(SimpleNamespace(**(vars(turn) | changes)), [prior])
    prior.searches[0]["query"] = "different approved terms"
    assert not agent.previous_web_terms(turn, [prior])


async def test_reuse_is_bound_to_latest_allowed_turn_and_never_falls_back_to_search():
    prior = SimpleNamespace(
        pk="recent",
        sources=[{"kind": GEO}],
        mode="research",
        searches=[{"kind": GEO}],
        attachment=None,
        plan={"policy": "original"},
    )
    for ref, policy in (("unrelated", "original"), ("recent", "changed")):
        turn = SimpleNamespace(
            plan={"reuseFrom": ref, "policy": policy},
            mode="research",
            tools=[GEO],
            retrieval=None,
            question="Compare those",
            sources=[],
        )
        result = [item async for item in agent.search(turn, [prior], None, None)]
        assert result == [turn] and turn.status == "failed"
        assert "No new search" in turn.answer and not turn.sources
