"""Recognize an explicit publication year and study label in a public research question."""

import re

from .ncbi import NCBI
from .sources import PUBMED

# A single year next to a bibliographic label. Never pull a name from chat history.
YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
LABEL = re.compile(
    r"(?P<name>[A-Z][A-Z0-9-]{2,19}|[A-Z][a-z]+(?:['’]s)?(?: [A-Z][a-z]+){0,4})"
    r"(?= (?:[a-z-]+ ){0,4}(?:trial|study|cohort|analysis|paper|report)\b|"
    r" [A-Z][a-z]+['’]s? [A-Z][a-z]+ Study\b| et al\b)"
)
# Also accept conventional references such as "EXAMPLE trial (2019)"
# and "Jones et al. (2019)" when they contain a single publication year.
CITATION = re.compile(
    r"\b(?P<name>[A-Z][A-Z0-9-]{2,19}|[A-Z][a-z]+(?= et al))"
    r"(?: (?:trial|study|cohort)| et al\.?)?[, ]+\(?$"
)
# Focus on the intervention or outcome, keeping populations, visits and methods
# out of a first search that already has a name and publication date.
ENDPOINT = re.compile(
    r"\b(?:[a-z][a-z-]+(?: [a-z][a-z-]+)? (?:disease|cancer|infarction|survival|mortality|"
    r"fracture|pressure|failure|positioning|rehabilitation|function|control|injury|distance))\b"
)
SKIP = set(
    "a an the of on for and or to with after before versus in from by major primary "
    "original severe moderate standard intensive randomized reported".split()
)


def identify(question):
    years = list(YEAR.finditer(question))
    if len(years) != 1:
        return None
    year = years[0]
    before = CITATION.search(question[: year.start()])
    after = LABEL.match(question[year.end() :].lstrip())
    if before and after:
        return None
    label = after or before
    if not label:
        return None
    name = re.sub("['’]", "", label["name"])
    if name.upper() in {
        "AND",
        "NOT",
        "NCT",
        "COVID-19",
        "USA",
        "RNA",
        "DNA",
        "HIV",
        "THE",
        "CLINICAL",
        "RANDOMIZED",
        "RANDOMISED",
    }:
        return None
    author = " " not in name and not name.isupper()
    # Keep the two words nearest a specific endpoint. Avoid an umbrella
    # "control" or "mortality" if the question supplies a more specific topic.
    topics = []
    for match in ENDPOINT.finditer(question):
        words = match[0].split()
        if words[-1] == "control" and words[-2] == "pressure":
            words.pop()
        while len(words) > 1 and words[0] in SKIP:
            words.pop(0)
        if words[-1] in {"mortality", "survival"} and len(words) > 1 and words[-2] == "day":
            continue
        if len(words) >= 2 and words[-2] not in SKIP:
            topics.append(
                " ".join(
                    words
                    if len(words) == 3
                    and words[1] not in SKIP
                    and words[0] not in {"its", "combined", "those"}
                    else words[-2:]
                )
            )
    if not topics or len(name) > 55 or len(topics[0]) > 55:
        return None
    return {"name": name, "year": year[0], "author": author, "topic": topics[0]}


def query(kind, service, terms, study):
    if (
        kind != PUBMED
        or service != NCBI
        or terms != [study["topic"], study["name"]]
        or not re.fullmatch(r"[A-Za-z0-9 -]{1,55}", study["name"])
        or not re.fullmatch(r"[a-z -]{1,55}", study["topic"])
        or not YEAR.fullmatch(study["year"])
    ):
        raise ValueError("Invalid study lookup.")
    name = study["name"] + ("[au]" if study["author"] else "")
    return f"({name} AND {study['topic']} AND {study['year']}[dp]) AND hasabstract"
