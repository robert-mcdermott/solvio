"""Recognize an explicit publication year and study label in a public research question."""

import re

from .ncbi import NCBI
from .sources import PUBMED

# A single year next to a bibliographic label. Never pull a name from chat history.
YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
LABEL = re.compile(
    r"(?P<name>[A-Z][A-Z0-9-]{2,19}(?:-[A-Z][a-z]{2,18}| [A-Z][A-Z0-9-]{2,19})?|[A-Z][a-z]+(?:-[A-Z][a-z]+)?(?:['’]s?)?(?: [A-Z][a-z]+){0,4}"
    r"(?: (?:II|III|IV|V|VI|VII|VIII|IX|X))?)"
    r"(?= (?:[a-z-]+ ){0,4}(?:trial|study|cohort|analysis|paper|report)\b|"
    r" [A-Z][a-z]+['’]s? [A-Z][a-z]+ Study\b| et al\b)"
)
# A mixed-case acronym can follow a surname. Search by the label as printed.
MIXED = re.compile(r"(?:[A-Z][a-z]{2,24} )?(?P<name>[a-z]{2,14}[A-Z][A-Za-z0-9-]{0,6})(?= trial\b)")
# Keep an explicitly named review's topic separate from the comparison or population.
REVIEW = re.compile(
    r"(?P<name>(?:(?:van|von|de|del|der) )?[A-Z][a-z]+(?:-[A-Z][a-z]+)?) "
    r"(?:systematic review|meta[- ]analysis|pooled analysis) of "
    r"(?P<topic>[a-z][a-z-]{1,27}(?: [a-z][a-z-]{1,27}){0,3}?)"
    r"(?=$|[,.?;]| (?:find|report|in|for|and|on|about|show)\b)"
)
INTERVENTION = re.compile(
    r" trial of ([a-z][a-z-]{1,30}(?:-\d{1,2})?(?: [a-z][a-z-]{1,20}){0,2}?)"
    r"(?=[,.?;]|$| (?:report|show|find|for|versus|vs\.?|compared with|in|after)\b)"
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
    r"fractures?|adenomas?|polyps?|pressure|failure|positioning|rehabilitation|function|control|"
    r"injury|distance))\b"
)
SKIP = set(
    "a an the of on for and or to with after before versus in from by major primary "
    "reduce prevent increase improve affect reduced prevented increased improved affected "
    "original severe moderate standard intensive randomized reported prior incident".split()
)


def identify(question):
    years = list(YEAR.finditer(question))
    if len(years) != 1:
        return None
    year = years[0]
    before = CITATION.search(question[: year.start()])
    tail = question[year.end() :].lstrip()
    review = REVIEW.match(tail)
    if review:
        name, topic = review["name"], review["topic"]
        if (
            before
            or name.lower() in SKIP | {"not", "what", "which"}
            or len(name) > 55
            or len(topic) > 55
            or set(topic.split())
            & (SKIP | {"not", "my", "our", "your", "private", "uploaded", "attached", "personal"})
        ):
            return None
        return {"name": name, "year": year[0], "author": True, "topic": topic}
    mixed = MIXED.match(tail)
    after = mixed or LABEL.match(tail)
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
    if set(name.split()) & {"AND", "OR", "NOT"}:
        return None
    author = not mixed and bool(re.fullmatch(r"[A-Z][a-z]+(?:-[A-Z][a-z]+)?", name))
    # Keep the two words nearest a specific endpoint. Avoid an umbrella
    # "control" or "mortality" if the question supplies a more specific topic.
    topics = []
    fallback = []
    for match in ENDPOINT.finditer(question):
        words = match[0].split()
        if words[-1] == "fractures":
            words[-1] = "fracture"
        if words[-1] == "control" and words[-2] == "pressure":
            words.pop()
        while len(words) > 1 and words[0] in SKIP:
            words.pop(0)
        if words[-1] in {"mortality", "survival"} and len(words) > 1 and words[-2] == "day":
            continue
        # Generic qualifiers and question verbs are poor search terms. An
        # endpoint alone still narrows an explicit study name and year.
        if len(words) == 1 or words[-2] in SKIP | {"total", "overall", "any", "all"}:
            if words[-1] not in {"survival", "control", "function"}:
                fallback.append(words[-1])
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
    # A prevention question may not name a disease. Preserve the trial
    # label and year when the question explicitly names its intervention.
    if not topics and not fallback and not author and (mixed or name[:3].isupper()):
        intervention = INTERVENTION.match(label.string[label.end() :])
        if intervention and not set(intervention[1].split()) & (
            SKIP
            | {
                "patients",
                "participants",
                "adults",
                "children",
                "people",
                "subjects",
                "not",
                "or",
                "treatment",
                "therapy",
                "trial",
            }
        ):
            topics.append(intervention[1])
    # A surname and publication year can match many mortality papers. Prefer the
    # explicitly stated exposure in a cohort question, keeping populations private.
    if author and after:
        exposure = re.match(
            r" (?:cohort(?: study)?|study|analysis|paper) of ([a-z][a-z-]{1,28}(?: [a-z][a-z-]{1,22}){0,2})"
            r" and (?:all-cause |total |overall )?mortality\b",
            tail[after.end() :],
        )
        if exposure and not set(exposure[1].split()) & (SKIP | {"not", "or"}):
            topics.insert(0, exposure[1] + " mortality")
    topics.extend(fallback)
    if not topics or len(name) > 55 or len(topics[0]) > 55:
        return None
    study = {"name": name, "year": year[0], "author": author, "topic": topics[0]}
    if mixed:
        study["acronym"] = True
    # A short acronym can be an ordinary word. Keep an explicitly named
    # supplement alongside the endpoint when it helps disambiguate the study.
    nutrients = set(re.findall(r"\bvitamin [a-k](?:\d{1,2})?\b", question.lower()))
    if len(nutrients) == 1 and topics[0] in fallback:
        study["supplement"] = nutrients.pop()
    return study


def query(kind, service, terms, study):
    if (
        kind != PUBMED
        or service != NCBI
        or terms != [study["topic"], study["name"]]
        or not re.fullmatch(r"[A-Za-z0-9 -]{1,55}", study["name"])
        or len(study["topic"]) > 55
        or not re.fullmatch(r"[a-z -]+|[a-z-]+-\d{1,2}(?: [a-z-]+){0,2}", study["topic"])
        or not YEAR.fullmatch(study["year"])
    ):
        raise ValueError("Invalid study lookup.")
    name = study["name"] + ("[au]" if study["author"] else "")
    if supplement := study.get("supplement"):
        if not re.fullmatch(r"vitamin [a-k](?:\d{1,2})?", supplement):
            raise ValueError("Invalid study intervention.")
        name += " AND " + supplement
    return f"({name} AND {study['topic']} AND {study['year']}[dp]) AND hasabstract"
