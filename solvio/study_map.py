"""Source-bound reading aids for investigation planning, synthesis and replay."""

import re

from .sources import PMC, PUBMED
from .study_comparison import overlap_groups
from .topic_screen import words

# Only extract passages from explicitly labelled sections. Boundaries include
# unrecognized uppercase headings so a conclusion cannot bleed into Results.
LABEL_START = r"(?:^|(?<=[.!?])\s+|\n+)(?P<label>[A-Z][A-Z /&-]{1,55}|"
SECTIONS = (
    r"Methods|Design|Participants|Patients and methods|Materials and methods|"
    r"Results|Findings|Limitations|Conclusion[s]?|Interpretation|Discussion):\s+"
)
HEADER = re.compile(LABEL_START + SECTIONS)
# Preserve section boundaries for exported reports while also recognizing introductions.
BACKGROUND_HEADERS = re.compile(
    LABEL_START + r"Background|Context|Introduction|Importance|" + SECTIONS
)
# Avoid cutting a result at "U.S. adults", "vs. placebo" or "et al. reported".
BOUNDARY = re.compile(r"(?<!\b[A-Za-z]\.)(?<!\bvs\.)(?<!\bal\.)(?<=[.!?])\s+(?=[A-Z0-9])")
PRIMARY = re.compile(r"\bprimary (?:composite |efficacy |safety )?(?:outcome|end ?point)s?\b", re.I)
LABELS = {
    "methods": "methods",
    "design": "methods",
    "patients and methods": "methods",
    "materials and methods": "methods",
    "participants": "population",
    "results": "results",
    "findings": "results",
    "limitations": "limitations",
}

PLANNING = """
Use studyMap as a reading guide only. Paper numbers identify records. Missing terms
are literal gaps against the initial search, not exclusions. Fields indicate explicit
section headings, not whether a study answered the question. Check actual text.
If evidence is indirect, prioritize a search addressing the original endpoint. If
reports may overlap, look for an independent population or different study design.
For a named trial, keep the trial identity fixed. If the primary report answers
the question, finish even when the priority is conflicts. A hypothesis or a prior
study in the background is not a conflicting result of this trial. Search for a
missing outcome or comparator only if the new search can resolve the question.
Check all numbered requests before stopping. A separate trial cannot settle a
head-to-head question. Do not search again just to turn this limitation into a ranking.
Use only allowedBasis and previously authorized options. Never use a heading as a query."""

SYNTHESIS = """
Use studyMap to check how closely each publication addresses the original question.
Read the actual excerpts, including unstructured abstracts. Check population, design,
endpoint, comparator, follow-up and stated limitations. Include opposing or null
findings when relevant even if wording differs. Separate direct results from indirect
context. Publication types, word matches, headings and shared identifiers are leads only.
Do not count papers in possibleOverlap as independent confirmation. Explain the most
important gap or difference affecting interpretation and target it in the next question.
For a named trial, never use a record missing the exact acronym to identify the trial.
For comparisons, use savedComparators and refreshedComparators for the earlier study.
Keep interim and final analyses distinct. If only confidence bounds are reported,
give the bounds and say the level was unspecified. Never assume a 95% level.
Do not replace a primary trial with a subgroup. If a primary record has a publication
alert, flag the notice and leave its estimates pending verification.
Use a separate finding for each result. For a quantitative result use ONE complete
results sentence verbatim with its citation. Do not merge it with sample size, follow-up
duration, study design, eligibility or other sentences. If separate context is necessary,
put it in another cited bullet."""


def background_only(source, concept):
    """Is the proposed phrase confined to an explicit introductory section?"""
    text = source.get("excerpt", "")
    sections = list(BACKGROUND_HEADERS.finditer(text))
    if not any(m["label"].lower() in {"results", "findings"} for m in sections):
        return False
    phrase = concept.casefold()
    if phrase in source.get("title", "").casefold() or phrase not in text.casefold():
        return False
    start = 0
    for i, marker in enumerate(sections):
        if marker["label"].lower() in {"background", "context", "importance", "introduction"}:
            if phrase in text[start : marker.start()].casefold():
                return False
            start = sections[i + 1].start() if i + 1 < len(sections) else len(text)
    return phrase not in text[start:].casefold()


def passages(text, terms):
    """One complete sentence per section. Prefer results mentioning the topic."""
    markers = list(HEADER.finditer(text))
    fields = {}
    for i, marker in enumerate(markers):
        field = LABELS.get(marker["label"].lower())
        if not field or field in fields:
            continue
        end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        parts = [
            s
            for s in BOUNDARY.split(text[marker.end() : end].strip())
            if 12 <= len(s) <= 480 and s.endswith((".", "!", "?"))
        ]
        if parts:
            fields[field] = max(
                parts,
                key=lambda s: (
                    field == "results" and bool(PRIMARY.search(s)),
                    len(terms & words(s)),
                ),
            )
    return fields


def identifies(source, acronym):
    return any(
        re.search(r"\b" + re.escape(acronym) + r"\b", source.get(field) or "")
        for field in ("title", "authors", "excerpt")
    )


def build(sources, terms, named=None):
    concepts = [words(t) for t in terms]
    name = (named or {}).get("name", "")
    acronym = (
        name
        if (named or {}).get("acronym") or name.isupper() or (name[:3].isupper() and "-" in name)
        else ""
    )
    required = set().union(*concepts)
    papers = []
    unmatched = []
    usable = {}
    for n, source in enumerate(sources, 1):
        if source.get("kind") not in (PUBMED, PMC) or source.get("publicationAlerts"):
            continue
        excerpt = source.get("excerpt", "")
        if not excerpt:
            continue
        if acronym and not identifies(source, acronym):
            unmatched.append(n)
            continue
        usable[n] = source
        present = words(source.get("title", "")) | words(excerpt)
        if acronym:
            present.update(words(acronym))
        papers.append(
            {
                "number": n,
                "missing": [
                    t for t, c in zip(terms, concepts, strict=True) if c and not c <= present
                ],
                "sections": passages(excerpt, required),
            }
        )
    if not papers and not unmatched:
        return {}
    # Group by paper numbers. Do not pass arbitrary identifier text to the model.
    groups = list(dict.fromkeys(tuple(ids) for _, ids in overlap_groups(usable.items())))
    result = {"terms": terms, "papers": papers, "possibleOverlap": [list(g) for g in groups]}
    if acronym:
        result.update(acronym=acronym, missingAcronym=unmatched)
    return result


def comparators(plan):
    return set(plan.get("savedComparators", [])) | set(plan.get("refreshedComparators", []))


def unrelated(plan):
    return set(plan.get("studyMap", {}).get("missingAcronym", [])) - comparators(plan)


def pathway_sources(sources, searches, step):
    """Mask other pathways' records without changing the shared citation numbers."""
    ids = {n for s in searches if s.get("focus") == step["focus"] for n in s.get("citations", [])}
    ids.update(
        link["article"]
        for s in searches
        for link in s.get("archiveLinks", [])
        if link["abstract"] in ids
    )
    return [s if n in ids else {} for n, s in enumerate(sources, 1)]


def for_turn(turn):
    if turn.plan.get("findingRef", {}).get("pathwaySet"):
        # Each search has its own topic. A global map would score every paper
        # against the first pathway only.
        return {}
    return build(turn.sources, turn.plan["steps"][0]["terms"], turn.plan.get("namedStudy"))


def guide(data):
    """Only send navigation hints. Keep excerpts in the existing numbered records."""
    if not data:
        return {}
    return {
        "studyMap": {
            **data,
            "papers": [{**row, "sections": list(row["sections"])} for row in data["papers"]],
        }
    }
