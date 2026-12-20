"""Bounded, whole-concept alternatives for topical PubMed searches only."""

import re

# PubMed can interpret a trial's full name as a collective author. Quoting
# the name keeps matches in other fields, including titles and abstracts.
STUDY_TITLE = re.compile(
    r"(?:[A-Z][A-Za-z0-9-]+ ){2,}(?:Program|Programme|Study|Trial|Cohort|Project)"
)
YEAR_WORDS = "one two three four five six seven eight nine ten eleven twelve".split()

# Keep the submitted term (including the provider's normal term mapping).
# Never replace a substring, expand an ambiguous short form in reverse,
# or introduce related but different endpoints, treatments or populations.
# Curated whole-process equivalents. Individual genes, products, regulators
# and broader parent pathways are deliberately absent.
PATHWAY_NAMES = (
    ("formation of the cornified envelope", "cornified envelope formation"),
    ("keratinization", "keratinisation"),
    (
        "metal sequestration by antimicrobial proteins",
        "antimicrobial protein-mediated metal sequestration",
    ),
    ("citric acid cycle", "tricarboxylic acid cycle", "Krebs cycle"),
    ("pentose phosphate pathway", "pentose phosphate shunt"),
    ("fatty acid beta oxidation", "beta oxidation of fatty acids"),
    ("oxidative phosphorylation", "OXPHOS"),
    ("extracellular matrix organization", "extracellular matrix organisation"),
)
GROUPS = (
    *PATHWAY_NAMES,
    ("intracerebral hemorrhage", "intracerebral haemorrhage", "intracerebral bleeding"),
    ("subarachnoid hemorrhage", "subarachnoid haemorrhage"),
    ("older adults", "older people", "elderly"),
    ("oral cancer", "mouth cancer", "cancer of the mouth", "oral cavity cancer"),
    ("leukemia", "leukaemia"),
    ("acute myeloid leukemia", "acute myeloid leukaemia", "acute myelogenous leukemia"),
    ("pediatric", "paediatric"),
    ("randomized controlled trial", "randomised controlled trial"),
    ("tumor microenvironment", "tumour microenvironment"),
    ("tumor markers", "tumour markers"),
    ("anemia", "anaemia"),
    ("myocardial infarction", "heart attack"),
    ("type 2 diabetes", "type 2 diabetes mellitus", "type II diabetes"),
    ("computed tomography", "computerized tomography", "computerised tomography"),
    (
        "mini mental state examination",
        "mini-mental state examination",
        "mini mental status examination",
    ),
    ("rna sequencing", "RNA-seq", "RNAseq"),
    ("single cell rna sequencing", "single-cell RNA sequencing", "scRNA-seq"),
    ("mass spectrometry", "mass spectrometric analysis"),
    ("genome wide association study", "genome-wide association study", "GWAS"),
    ("single nucleotide polymorphism", "single-nucleotide polymorphism"),
    ("whole exome sequencing", "whole-exome sequencing"),
)
ALIASES = {
    term.casefold(): tuple(other for other in group if other != term)
    for group in GROUPS
    for term in group
}
ALIASES["mmse"] = ("Mini-Mental State Examination", "Mini Mental State Examination")
ALIASES["mri"] = ("magnetic resonance imaging",)
ALIASES["copd"] = ("chronic obstructive pulmonary disease",)
for number, word in enumerate(YEAR_WORDS, 1):
    ALIASES[f"{word}-year"] = (f"{number}-year",)


def aliases(term):
    return ALIASES.get(term.casefold(), ())


def expand(terms):
    """Only internal constants supply operators. Quote strictly validated study titles."""
    return [
        "(" + " OR ".join([term, *(f'"{alt}"' for alt in alternatives)]) + ")"
        if (alternatives := aliases(term))
        else f'"{term}"'
        if STUDY_TITLE.fullmatch(term)
        else term
        for term in terms
    ]
