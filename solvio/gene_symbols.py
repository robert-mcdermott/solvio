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
