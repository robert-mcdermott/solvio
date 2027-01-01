"""Human gene symbols that are public words, so a search may contain them."""

import gzip
import re
from functools import lru_cache
from pathlib import Path

PROFILES = Path(__file__).with_name("references") / "tissues.bin"
# Identifiers that everyone uses: variants and cell surface markers.
PUBLIC = re.compile(r"rs[1-9]\d{0,11}|CD\d{1,3}[A-Z]?")


@lru_cache(maxsize=1)
def symbols():
    """Protein-coding genes in the tissue reference that comes with Solvio."""
    lines = gzip.decompress(PROFILES.read_bytes()).decode().splitlines()[1:]
    return frozenset(line.partition("\t")[0] for line in lines)


def is_gene(name):
    return name in symbols()


def is_public(name):
    """Whether a name from a file is a standard one. Case doesn't matter in a column name."""
    return bool(PUBLIC.fullmatch(name)) or name.upper() in symbols()


# Names that everyone uses instead of the symbol.
COMMON = {
    **{"HER2": "ERBB2", "HER3": "ERBB3", "P53": "TP53", "P16": "CDKN2A", "C-MYC": "MYC"},
    **{"PD-L1": "CD274", "PDL1": "CD274", "PD-1": "PDCD1", "C-KIT": "KIT", "C-MET": "MET"},
}
# Symbols that are more often a word or the name of a test.
WORDS = {"IMPACT", "SET", "REST", "CAT", "LARGE", "CLOCK", "MICE"}


def genes_of(question, named=()):
    """The genes that a question is about: those it writes as symbols, and those a model named."""
    found = []
    # “BRCA1/2” are two genes.
    text = re.sub(r"\b([A-Z]{2,8})(\d)/(\d)\b", r"\1\2 \1\3", question)
    for word in re.findall(r"\b[A-Za-z][A-Za-z0-9-]{1,14}\b", text):
        if word.upper() in COMMON:
            found.append(COMMON[word.upper()])
        elif word not in WORDS and is_gene(word):
            found.append(word)
        elif is_gene(first := word.partition("-")[0]) and word != first and first not in WORDS:
            # Such as “FGFR3-mutant”.
            found.append(first)
    found += [g.strip() for g in named if isinstance(g, str) and is_gene(g.strip())]
    return list(dict.fromkeys(found))[:20]
