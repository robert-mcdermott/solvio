import httpx
import pytest
from asgiref.sync import async_to_sync

from solvio import evidence, variant_review
from solvio.outbound import AccessChanged, run_access
from solvio.search_http import PublicSearch
from solvio.sources import ENSEMBL, GENE, UNIPROT, annotation

SPEC = {"id": "rs123", "build": "GRCh38", "chrom": "2", "position": 100, "ea": "G", "other": "A"}
ROW = dict(
    assembly_name="GRCh38",
    coord_system="chromosome",
    seq_region_name="2",
    strand=1,
    start=100,
    end=100,
    allele_string="A/G",
)
DATA = {"name": "rs123", "var_class": "SNP", "mappings": [ROW]}


@pytest.mark.parametrize(
    "ea,other,alleles,usable,reason",
    [
        ("G", "A", "A/G", True, "forward"),
        ("A", "G", "A/G", True, "forward"),
        ("T", "C", "A/G", True, "complement"),
        ("G", "C", "C/G", True, "Palindromic"),
        ("G", "A", "A/T/G", True, "Multiallelic"),
        ("", "", "A/T/G", True, "No study alleles"),
        ("A", "T", "A/G", False, "conflicts"),
        ("G", "GA", "A/G", False, "single-base"),
    ],
)
def test_allele_check(ea, other, alleles, usable, reason):
    result = variant_review.verdict(
        SPEC | dict(ea=ea, other=other), DATA | dict(mappings=[ROW | dict(allele_string=alleles)])
    )
    assert result["usable"] is usable and reason in result["reason"]


@pytest.mark.parametrize(
    "change",
    [
        dict(name="rs124"),
        dict(var_class="indel"),
        dict(mappings=[]),
        dict(mappings=[ROW, ROW]),
        dict(mappings=[ROW | dict(assembly_name="GRCh37")]),
        dict(mappings=[ROW | dict(start=99, end=99)]),
        dict(mappings=[ROW | dict(seq_region_name="3")]),
    ],
)
def test_reference_conflicts(change):
    assert not variant_review.verdict(SPEC, DATA | change)["usable"]


def test_approved_lookup_has_one_fixed_destination_and_rechecks_access():
    requests = []

    async def request(req):
        requests.append(req)
        return httpx.Response(200, json=DATA)

    async def allowed():
        return len(requests) == 0

    async def test():
        with run_access({ENSEMBL: ENSEMBL}, frozenset(), allowed, None):
            async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:

                def lookup(rid):
                    return PublicSearch(client, ENSEMBL, ENSEMBL, rid)

                for invalid in ("rs1?q=other", "STAT4", "RS123"):
                    with pytest.raises(AccessChanged):
                        await lookup(invalid).variation("GRCh38")
                assert await lookup("rs123").variation("GRCh38") == DATA
                with pytest.raises(AccessChanged):
                    await lookup("rs123").variation("GRCh37")

    async_to_sync(test)()
    assert [str(r.url) for r in requests] == [
        "https://rest.ensembl.org/variation/human/rs123?content-type=application%2Fjson"
    ]


def test_function_gaps_and_exact_symbols(monkeypatch):
    spec = SPEC | {"symbol": "ABCD", "databases": [GENE, UNIPROT]}
    ref = {
        "validation": spec,
        "observation": {"label": "rs123"},
        "genomic": {"genes": ["ABCD"], "pathways": [{"id": "R-HSA-123", "name": "Example set"}]},
    }

    async def check(s):
        return variant_review.verdict(s, DATA)

    async def fetch(kind, terms, *, screen=False, screen_pool=False, prior=()):
        assert terms == ["ABCD"]
        trace = [dict(requests=1, time="2026")]
        if kind == GENE:
            return trace, [{"title": "ABCD1 · other"}]
        _, rows = annotation(
            kind,
            {
                "results": [
                    dict(
                        primaryAccession="ABC123",
                        genes=[{"geneName": {"value": "ABCD"}}],
                        proteinDescription={"recommendedName": {"fullName": {"value": "Example"}}},
                        comments=[dict(commentType="FUNCTION", texts=[{"value": "Function"}])],
                    )
                ]
            },
            3,
        )
        return trace, rows

    monkeypatch.setattr(variant_review, "check", check)
    monkeypatch.setattr(evidence, "retrieve", fetch)
    run = async_to_sync(variant_review.investigate)
    paper = {"kind": "PubMed", "excerpt": "rs123 ABCD Example set."}
    assert not run(ref, [paper])["lookups"]
    assert not run(ref | dict(validation=spec | dict(symbol="")), [])["lookups"]
    assert not run(ref | dict(validation=spec | dict(position=102)), [])["lookups"]
    gene, protein = run(ref, [paper | dict(publicationAlerts=["withdrawn"])])["lookups"]
    assert "error" in gene and protein["key"] == "ABC123" and protein["excerpt"] == "Function"


def test_function_pmids_deduplicate_and_exclude_alerts_and_partial_matches():
    papers = [
        dict(kind="PubMed", key="PMID 1", excerpt="RS123"),
        dict(kind="PubMed", key="PMID 2", excerpt="rs1234"),
        dict(kind="PubMed", key="PMID 3", excerpt="rs123", publicationAlerts=["withdrawn"]),
    ]
    assert variant_review.function_citations(
        "PubMed:1 PubMed:2 PubMed:3 PubMed:1 PubMed:4", papers, "rs123"
    ) == {"pmids": ["1", "2", "3", "4"], "matched": ["1", "2"], "variant": ["1"]}
