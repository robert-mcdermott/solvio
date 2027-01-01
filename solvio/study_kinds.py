"""The public collections of studies that Solvio reads, and which of them a number belongs to.

Each collection has its own way to say what a study holds. Here is what differs between them for
everyone who only wants to use a study.
"""

import re
from typing import NamedTuple

from .geo_records import PROBLEMS
from .geo_records import shared as same_numbers
from .ncbi import NCBI
from .sources import CBIO, CELLS, GEO

UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"


class Kind(NamedTuple):
    name: str
    # Who answers. An administrator allows or blocks this service.
    service: str
    pattern: re.Pattern
    page: str
    # What one row of the samples table is.
    unit: str = "sample"
    # What an answer of the service is about, for messages.
    host: str = ""


KINDS = {
    k.name: k
    for k in (
        Kind(
            GEO,
            NCBI,
            re.compile(r"GSE[1-9][0-9]{0,8}"),
            "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=",
            host="NCBI",
        ),
        Kind(
            CELLS,
            CELLS,
            re.compile(UUID),
            "https://cellxgene.cziscience.com/e/",
            unit="donor",
            host=CELLS,
        ),
        Kind(
            CBIO,
            CBIO,
            re.compile(r"(?!gse\d+$)[a-z][a-z0-9]*(?:_[a-z0-9]+)+"),
            "https://www.cbioportal.org/study/summary?id=",
            host=CBIO,
        ),
    )
}
LONGEST = 64


def kind_of(accession):
    """The collection that a number is from, or None."""
    if not isinstance(accession, str) or len(accession) > LONGEST:
        return None
    return next((k for k in KINDS.values() if k.pattern.fullmatch(accession)), None)


def tidy(text):
    """A number as its collection writes it, from what a person typed. None if it isn't one."""
    text = str(text or "").strip()
    for found in (text.upper(), text.lower()):
        if kind_of(found):
            return found
    return None


def page(accession):
    kind = kind_of(accession)
    return kind.page + accession + (".cxg/" if kind.name == CELLS else "")


def label(accession, title):
    """What a study is called in a sentence. A long number of a dataset tells a reader nothing."""
    kind = kind_of(accession)
    return title if title and kind and kind.name == CELLS else accession


def available(enabled):
    """The collections that may be asked, from the services of a workspace."""
    return [k.name for k in KINDS.values() if enabled.get(k.name) == k.service]


# Why a study can't be used, where the words for GEO don't fit.
SAID = {
    CBIO: {
        "missing": "cBioPortal has no public study with this name.",
        "empty": "This study lists no samples.",
        "many": "This study has more than 30,000 samples, which is more than one question can use.",
        "large": "The answer of cBioPortal for this study is too large.",
        "genes": "Use gene symbols such as TP53.",
        "record": "Solvio can’t read this study.",
        "away": "cBioPortal didn’t answer. Try again later.",
    },
    CELLS: {
        "missing": "CELLxGENE has no public dataset with this number. It may have been withdrawn.",
        "donors": "This dataset doesn’t say which cells come from which donor.",
        "many": "This dataset has more than 10,000 donors and samples.",
        "large": "The file of this dataset is larger than this server allows.",
        "record": "Solvio can’t read the table of cells of this dataset.",
        "away": "CELLxGENE didn’t answer. Try again later.",
    },
}


def said(accession, problem):
    """Why a study can't be used, in words. Empty if nothing is wrong."""
    own = SAID.get(getattr(kind_of(accession), "name", GEO), {})
    return own.get(problem) or PROBLEMS.get(problem, PROBLEMS["record"]) if problem else ""


# What most questions about patients need. A study of tumors can record 150 facts, in the order of the
# alphabet.
CENTRAL = re.compile(
    r"\b(?:overall|disease|progression|relapse|recurrence|metastasis|event)[ -]?(?:free|specific)?[ -]?"
    r"(?:survival|free)|\b(?:sex|age|stage|grade|subtype|sample type|cancer type|smok\w*|race|ethnicity|"
    r"treatment|therapy|histolog\w*|sequenced for|tested for|expression measured)\b",
    re.I,
)
VAGUE = {
    *(
        "status",
        "number",
        "cancer",
        "tumor",
        "type",
        "patient",
        "sample",
        "code",
        "gene",
        "level",
        "value",
    ),
    *(
        "with",
        "without",
        "and",
        "the",
        "for",
        "from",
        "have",
        "has",
        "does",
        "that",
        "between",
        "which",
    ),
    *("group", "compare", "differ", "difference", "month", "other", "study", "how", "are", "who"),
}


def words(text):
    found = (w.removesuffix("s") for w in re.findall(r"[a-z0-9]{3,}", text.casefold()))
    return {w for w in found if w not in VAGUE}


def by_use(names, question, genes=()):
    """Recorded facts in the order in which a question may need them. Few facts stay as they are."""
    if len(names) <= 30:
        return list(names)
    asked, own = words(question), {g.casefold() for g in genes}

    def place(name):
        if name.casefold().split(" ")[0] in own or words(name) & asked:
            return 0
        return 1 if CENTRAL.search(name) else 2

    # The first one says whose sample it is.
    return [names[0], *sorted(names[1:], key=place)]


def shared(one, other):
    """The samples that two studies have in common, or the donors of two single-cell datasets.

    Tumor studies of one hospital or of TCGA use the same names for the same samples. Donors have
    short names there, such as D1, so they are only compared within the datasets of one paper.
    """
    kinds = [kind_of(r["accession"]) for r in (one, other)]
    if None in kinds or kinds[0] is not kinds[1]:
        return []
    if kinds[0].name == GEO:
        return same_numbers(one["samples"], other["samples"])
    if kinds[0].name == CELLS:
        if not one.get("group") or one.get("group") != other.get("group"):
            return []
        mine, theirs = (
            dict.fromkeys(s["facts"].get(r["counted"]) for s in r["samples"]) for r in (one, other)
        )
        return [d for d in theirs if d and d in mine]
    first = {s["sample"] for s in one["samples"]}
    # A number such as 12 is in many studies.
    telling = re.compile(r"(?=.*\d)(?=.*[A-Za-z]).{7,}")
    return [n for s in other["samples"] if (n := s["sample"]) in first and telling.fullmatch(n)]


def stem(record):
    """The first part of the names of saved files. A title says more than a long number."""
    accession = record["accession"]
    if kind_of(accession).name != CELLS:
        return accession
    words = "_".join(re.findall(r"[A-Za-z0-9]+", record["title"]))
    return f"{words[:60].rstrip('_') or 'cells'}_{accession[:8]}"


def folder(record):
    accession = record["accession"]
    if kind_of(accession).name != CELLS:
        return accession
    # A folder name has up to 60 letters, with the start of the number at the end.
    words = " ".join(re.findall(r"[\w.()-]+", re.sub("['’]", "", record["title"])))
    return f"{words.lstrip(' .()-')[:51].rstrip(' .-') or CELLS} {accession[:8]}"
