import httpx
import pytest

from solvio import mechanism, variant_review
from solvio.outbound import AccessChanged
from solvio.search_http import PublicSearch
from solvio.sources import PUBMED, UNIPROT

SPEC = dict(build="GRCh37", symbol="STAT4", id="rs7574865", trait="systemic lupus erythematosus")
ROW = dict(
    source=mechanism.CATALOG,
    variants=SPEC["id"],
    study="PMID:10",
    trait=SPEC["trait"].upper(),
    pvalue="1.2e-8",
)
PAIR = dict(
    interactantOne=dict(uniProtKBAccession="Q14765"),
    interactantTwo=dict(uniProtKBAccession="O14901", geneName="KLF11"),
    organismDiffer=False,
    numberOfExperiments=3,
)
PROTEIN = dict(
    primaryAccession="Q14765",
    entryType="UniProtKB reviewed (Swiss-Prot)",
    organism=dict(taxonId=9606),
    genes=[dict(geneName=dict(value="STAT4"))],
    proteinDescription={"recommendedName": {"fullName": {"value": "STAT4"}}},
    comments=[dict(commentType="INTERACTION", interactions=[PAIR])],
)


def test_catalog_only_exact_variant_no_inferred_trait_equivalence():
    other = ROW | dict(trait="Lupus nephritis")
    partial = ROW | dict(trait="Systemic lupus erythematosus severity")
    rows = [
        other,
        ROW,
        ROW,
        partial,
        None,
        ROW | dict(variants="rs75748650"),
        ROW | dict(variants="rs7574865,rs1"),
        ROW | dict(source="dbGaP"),
        ROW | dict(study="PMID:123junk"),
    ]
    rows.extend(ROW | dict(pvalue=p) for p in (0, -1, None, "1.1", True, "inf", "NA"))
    matched = mechanism.associations(rows, SPEC)
    assert matched["total"] == 3
    assert [r["match"] for r in matched["rows"]] == ["exact", "partial", "other"]
    assert (
        mechanism.associations([ROW], SPEC | dict(trait="lupus"))["rows"][0]["match"] == "partial"
    )
    many = [other | dict(study=f"PMID:{i}") for i in range(1, 32)]
    limited = mechanism.associations([*many, ROW], SPEC)
    assert limited["total"] == 32 and len(limited["rows"]) == 12
    assert limited["rows"][0]["match"] == "exact"


def test_pinned_consensus_and_unknown_symbols(monkeypatch):
    for build in ("GRCh37", "GRCh38"):
        profile = mechanism.expression(SPEC | dict(build=build))
        assert profile["gene"] == "ENSG00000138378"
        assert len(profile["rows"]) == 51
        assert {"name": "lymph node", "ntpm": 16.9} in profile["rows"]
    assert "error" in mechanism.expression(SPEC | dict(symbol="not-found"))
    monkeypatch.setattr(mechanism, "atlas", lambda: (_ for _ in ()).throw(ValueError()))
    assert "error" in mechanism.expression(SPEC)


def test_partner_identity_and_species_filters():
    rows = [
        PAIR,
        PAIR | dict(numberOfExperiments=1),
        PAIR | dict(organismDiffer=True),
        PAIR | dict(organismDiffer=None),
        PAIR | dict(interactantOne={}),
        PAIR | dict(numberOfExperiments=True),
        PAIR | dict(interactantTwo=PAIR["interactantOne"] | dict(geneName="STAT4")),
    ]
    output = mechanism.interactions(
        PROTEIN | dict(comments=[dict(commentType="INTERACTION", interactions=rows)])
    )
    assert output == {"total": 1, "rows": [dict(symbol="KLF11", accession="O14901", experiments=3)]}


async def test_reviewed_human_unique_primary_match_and_failure(monkeypatch):
    async def get(self):
        return {"results": rows}

    monkeypatch.setattr(PublicSearch, "protein_context", get)
    rows = [PROTEIN]
    result = await mechanism.protein_lookup("test", "STAT4")
    assert result["interactions"]["total"] == 1
    for candidates in [
        [PROTEIN, PROTEIN],
        [PROTEIN | dict(organism=dict(taxonId=10090))],
        [PROTEIN | dict(genes=[])],
        [PROTEIN | dict(entryType="TrEMBL")],
    ]:
        rows = candidates
        assert "error" in await mechanism.protein_lookup("test", "STAT4")

    async def timeout(self):
        raise httpx.ReadTimeout("temporary")

    monkeypatch.setattr(PublicSearch, "protein_context", timeout)
    assert "unavailable" in (await mechanism.protein_lookup("test", "STAT4"))["error"]

    async def deny(self):
        raise AccessChanged

    monkeypatch.setattr(PublicSearch, "protein_context", deny)
    with pytest.raises(AccessChanged):
        await mechanism.protein_lookup("test", "STAT4")


def test_explanations_are_conditional_on_identity_and_publication_alerts():
    def record():
        return dict(
            usable=True,
            associations=mechanism.associations([ROW], SPEC),
            lookups=[dict(kind=UNIPROT, interactions=mechanism.interactions(PROTEIN))],
        )

    paper = dict(kind=PUBMED, key="PMID 10", excerpt="rs7574865 and KLF11.")
    rejected = mechanism.compare(SPEC, dict(usable=False, reason="Conflict"), [paper])
    assert not rejected["hypotheses"] and "expression" not in rejected
    ambiguous = mechanism.compare(SPEC | dict(symbol=""), record(), [paper])
    assert ambiguous["grades"][0]["level"] == "Catalog record"
    assert not ambiguous["hypotheses"]
    check = record()
    eligible = mechanism.compare(SPEC, check, [paper])
    assert [r["level"] for r in eligible["grades"]] == [
        "Catalog record",
        "Context only",
        "Context only",
    ]
    assert len(eligible["hypotheses"]) == 3
    assert check["lookups"][0]["interactions"]["rows"][0]["pmids"] == ["10"]
    check = record()
    flagged = mechanism.compare(SPEC, check, [paper | dict(publicationAlerts=["withdrawn"])])
    assert flagged["grades"][0]["level"] == "Unresolved" and len(flagged["hypotheses"]) == 4
    assert not check["lookups"][0]["interactions"]["rows"][0]["pmids"]


async def test_no_gene_or_protein_request_on_reference_failure(monkeypatch):
    async def timeout(self, build, *, phenotypes):
        assert phenotypes
        raise httpx.ReadTimeout("transient")

    monkeypatch.setattr(PublicSearch, "variation", timeout)
    result = await variant_review.investigate({"validation": SPEC | dict(databases=[UNIPROT])}, [])
    assert not result["usable"] and not result["lookups"] and not result["mechanism"]["hypotheses"]


def test_exact_publication_leads_keep_endpoint_and_sentence_boundaries():
    abstracts = {
        "PMID 100": "We studied rs7574865 and STAT4 expression in a separate disease.",
        "PMID 101": "STAT4 expression. We also studied rs7574865.",
        "PMID 102": "STAT4 expression in rs75748650.",
        "PMID 103": "Systemic lupus erythematosus. No association of rs7574865 with STAT4 expression.",
        "PMID 104": "rs7574865 and STAT42 expression.",
    }
    leads = mechanism.passages(abstracts, SPEC, r"\bexpression\b", require_gene=True)
    assert [(lead["pmid"], lead["traitMention"]) for lead in leads] == [
        ("103", True),
        ("100", False),
    ]
    assert leads[0]["passage"].startswith("No association")
