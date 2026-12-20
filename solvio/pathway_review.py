"""Relate checked publication statements to the specific comparison that prompted a search."""

import re
from functools import lru_cache

from .study_comparison import overlap_keys
from .terminology import PATHWAY_NAMES


def key(text):
    return re.sub(r"[\s‐‑–-]+", " ", text.casefold()).strip()


def variants(name):
    for group in PATHWAY_NAMES:
        if any(key(name) == key(term) for term in group):
            return [term for term in group if key(term) != key(name)]
    return []


@lru_cache(maxsize=256)
def phrase(name):
    terms = [
        r"[\s‐‑–-]+".join(map(re.escape, key(text).split())) for text in [name, *variants(name)]
    ]
    return re.compile(r"(?<!\w)(?:" + "|".join(terms) + r")(?!\w)", re.I)


def context(brief):
    for_model = []
    for topic, stats in zip(brief["topics"], brief["comparisons"], strict=True):
        name = topic["label"].split(" · ")[-1]
        for_model.append(
            dict(
                pathway=name,
                alternateNames=variants(name),
                sharedHits=stats["shared"],
                mixedSigns=stats["mixed"],
                passesByCohort=stats["passing"],
            )
        )
    return for_model


def contrast(row):
    shared, mixed = row["sharedHits"], row["mixedSigns"]
    passes = row["passesByCohort"]
    if mixed:
        finding = f"{mixed} of {shared} shared hits changed sign across cohorts."
        if all(passes):
            finding += " All cohorts met the enrichment cutoff despite this disagreement."
        elif not any(passes):
            finding += " No cohort met the pathway cutoff."
        return finding + " Check reference coding and compare gene effects with uncertainty."
    if not shared:
        if all(passes):
            return "Enrichment recurs, but no hit spans all cohorts. Compare the contributing gene sets before inferring replication."
        return (
            "No hit spans all cohorts. Check tested gene coverage before comparing threshold calls."
        )
    if not all(passes):
        return "Only some cohorts met the enrichment cutoff. Shared hits agree in sign. Compare mapped backgrounds and precision before testing for heterogeneity."
    return "Shared hits agree in sign and enrichment recurs. Check for overlapping samples and differences in the remaining genes."


def checked_links(row, audits, checks, numbers, sources):
    """Require explicit wording in both the checked claim and every reviewer's passage."""
    for j, citation in enumerate(row["citations"]):
        n = citation["source"]
        source = sources[n - 1]
        if source.get("publicationAlerts") or not source.get("excerpt"):
            continue
        passages = []
        for assessment, review in zip(audits, checks, strict=True):
            pos = assessment["citations"][j].get("review")
            if pos is None:
                break
            item = review[pos]
            if item["verdict"] != "support" or item["source"] != n or not item.get("quote"):
                break
            parts = item.get("passages") or [item["quote"]]
            excerpt = " ".join(source["excerpt"].split())
            if any(" ".join(p.split()) not in excerpt for p in parts):
                break
            passages.append(parts)
        if len(passages) == len(checks) and passages:
            yield row["claim"], numbers[n], source, passages


# These labels describe words in a checked sentence. Do not infer the direction
# of a pathway from a gene, a group label, or the signal of the abstract screen.
UP = re.compile(r"\bup[- ]?regulated\b", re.I)
DOWN = re.compile(r"\bdown[- ]?regulated\b", re.I)
AMBIGUOUS = re.compile(
    r"\b(?:not|no|may|might|could|if|genes?|protein|transcripts?|without|neither|hypothesized)\b",
    re.I,
)


def wording(pattern, text):
    if AMBIGUOUS.search(text) or (UP.search(text) and DOWN.search(text)):
        return None
    for word, direction in ((UP, "up"), (DOWN, "down")):
        if not word.search(text):
            continue
        for match in pattern.finditer(text):
            if re.match(
                r"\s+(?:(?:was|is|were|are|significantly)\s+){0,2}" + word.pattern,
                text[match.end() :],
                re.I,
            ):
                return direction
    return None


def gene_mention(pattern, text):
    """Keep a gene or marker description out of pathway-level contrasts."""
    for match in pattern.finditer(text):
        if re.match(
            r"(?:[- ](?:associated|related|pathway|specific))?[- ](?:genes?|markers?|proteins?|transcripts?)\b",
            text[match.end() :],
            re.I,
        ) or re.search(
            r"\b(?:genes?|markers?|proteins?|transcripts?) (?:associated with|involved in|of|in|for) (?:the )?$",
            text[: match.start()],
            re.I,
        ):
            return True
    return False


def reconcile(brief, links, *, compare=False, followup=None):
    result = []
    for row in context(brief):
        name = row["pathway"]
        pattern = phrase(name)
        aliases = set()
        refs = {}
        signals = {"up": set(), "down": set()}
        gene_refs = set()
        process_refs = set()
        for claim, n, source, reviews in links:
            if not pattern.search(claim):
                continue
            matches = [[p for p in parts if pattern.search(p)] for parts in reviews]
            if not all(matches):
                continue
            refs[n] = source
            for parts in matches:
                for text in parts:
                    aliases.update(
                        key(m[0]) for m in pattern.finditer(text) if key(m[0]) != key(name)
                    )
            if gene_mention(pattern, claim) or any(
                all(gene_mention(pattern, passage) for passage in parts) for parts in matches
            ):
                gene_refs.add(n)
                continue
            process_refs.add(n)
            direction = wording(pattern, claim)
            if direction and all(
                any(wording(pattern, p) == direction for p in parts) for parts in matches
            ):
                signals[direction].add(n)
        text = contrast(row)
        if not refs:
            text += " No checked statement and cited passage named this pathway or a recognized equivalent. The literature link remains open."
        else:
            if aliases:
                text += (
                    " Matched wording includes "
                    + ", ".join(f"“{a}”" for a in sorted(aliases))
                    + "."
                )
            if gene_refs:
                text += " Gene or marker findings alone cannot establish a pathway effect."
            if not process_refs:
                text += " Only gene or marker descriptions matched. The pathway comparison remains open."
            elif any(a != b for a in signals["up"] for b in signals["down"]):
                text += " Checked publications report both upregulation and downregulation. Compare tissue, exposure, endpoint and reference groups before calling this a conflict."
            elif gene_refs and len(process_refs) == 1:
                text += " Only one record also has a match beyond gene or marker descriptions. The measurements may differ."
            elif len(refs) == 1:
                text += " Only one checked record names this process. Independent confirmation remains open."
            else:
                text += " Several checked records name this process. Verify the populations and comparisons before combining findings."
            seen = set()
            for source in refs.values():
                keys = overlap_keys(source)
                if keys & seen:
                    text += (
                        " Records share identifiers or text and may describe overlapping evidence."
                    )
                    break
                seen.update(keys)
        item = dict(name=name, text=text, refs=sorted(process_refs), geneRefs=sorted(gene_refs))
        if compare and process_refs:
            rows = [methods(n, refs[n]) for n in sorted(process_refs)]
            item.update(methods=rows, comparison=compare_methods(rows))
        if followup and (
            note := update_note(name, followup, process_refs, gene_refs, refs, signals)
        ):
            item["revision"] = note
        result.append(item)
    return result


# Extract wording for comparison, not study classifications. A methods sentence
# can mention more than one population. Never infer a sample from a title.
POPULATIONS = {
    "patients or participants": r"patients?|participants?|volunteers?|adults?|children|women|men",
    "patient specimens": r"patient[- ]derived|human (?:tumou?rs?|tissues?|samples?|specimens?)|biops(?:y|ies)",
    "cultured cells": r"cell lines?|cultured cells?",
    "epithelial cells": r"epithelial cells?",
    "animal models": r"mice|mouse|murine|rats?|animal models?",
    "organoids": r"organoids?",
}
DESIGNS = {
    "prospective": r"prospective(?:ly)?",
    "retrospective": r"retrospective(?:ly)?",
    "cohort": r"cohorts?",
    "case–control": r"case[-– ]control",
    "cross-sectional": r"cross[- ]sectional",
    "randomized": r"randomi[zs]ed",
    "expression profiling": r"gene expression profil\w*|RNA[- ]seq(?:uencing)?|microarrays?|transcriptom\w*",
    "laboratory models": r"cell lines?|organoids?|in vitro|xenografts?",
}
METHOD = re.compile(
    r"\b(?:enrolled|assessed|collected|measured|recruited|included|analy[sz]ed|sampled|"
    r"examined|evaluated|profiled|compared|obtained|performed|studied|used)\b",
    re.I,
)
UNCERTAIN = re.compile(
    r"\b(?:no|not|without|previous(?:ly)?|other studies|hypothe\w*|planned|will|may|could|would|non[- ]?randomi[zs]ed)\b",
    re.I,
)


def cues(sentence, patterns):
    return [
        label
        for label, pattern in patterns.items()
        if re.search(r"\b(?:" + pattern + r")\b", sentence, re.I)
    ]


def methods(n, source):
    from . import study_map

    text = source["excerpt"]
    headers = list(study_map.BACKGROUND_HEADERS.finditer(text))
    passages = []
    for i, header in enumerate(headers):
        if study_map.LABELS.get(header["label"].casefold()) not in ("population", "methods"):
            continue
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        passages.extend(
            p
            for p in study_map.BOUNDARY.split(text[header.end() : end].strip())
            if p.endswith(".") and len(p) <= 480
        )
    if not headers:
        passages = [
            p
            for p in study_map.BOUNDARY.split(text)
            if METHOD.search(p) and p.endswith(".") and len(p) <= 480
        ]
    result = {"ref": n, "population": [], "design": [], "quotes": []}
    for sentence in dict.fromkeys(passages):
        if UNCERTAIN.search(sentence):
            continue
        population = cues(sentence, POPULATIONS)
        design = cues(sentence, DESIGNS)
        if (population and not result["population"]) or (design and not result["design"]):
            result["quotes"].append(sentence)
            result["population"] = sorted(set(result["population"] + population))
            result["design"] = sorted(set(result["design"] + design))
    return result


def compare_methods(rows):
    differences = []
    missing = []
    for field, name in (
        ("population", "populations or model systems"),
        ("design", "study designs or assays"),
    ):
        if len({tuple(r[field]) for r in rows if r[field]}) > 1:
            differences.append(name)
        if any(not r[field] for r in rows):
            missing.append(name)
    notes = []
    if differences:
        notes.append(
            "The excerpts use different terms for "
            + " and ".join(differences)
            + ". Check comparability before interpreting differences in direction."
        )
    elif len(rows) > 1:
        notes.append(
            "Shared terminology alone cannot establish comparable groups or independent samples."
        )
    if missing:
        notes.append("Some excerpts lack clear wording for " + " and ".join(missing) + ".")
    return " ".join(notes)


def update_note(name, followup, refs, gene_refs, sources, signals):
    """Attribute new information only to the first appearance of a distinct checked paper."""
    query = followup["query"]
    if query["topic"] != name:
        return
    reason = query["reason"] + ". "
    if followup["failed"]:
        return reason + "The follow-up failed. The gap remains open."
    if query["target"] == "context":
        reason += f"The search broadened to “{query['terms'][0]}” for context. "
    seen = set(followup["seen"])
    fresh = []
    for n in sorted(followup["new"] & set(refs)):
        source = sources[n]
        keys = overlap_keys(source)
        if not keys & seen and phrase(query["terms"][1]).search(source["excerpt"]):
            fresh.append(n)
            seen.update(keys)
    if fresh:
        reason += (
            "The follow-up added "
            + str(len(fresh))
            + " checked process "
            + ("reference" if len(fresh) == 1 else "references")
            + " with the public context in the abstract. "
        )
        previous = {sign for sign, numbers in signals.items() if numbers & followup["earlier"]}
        current = {sign for sign, numbers in signals.items() if numbers.intersection(fresh)}
        if len(current) == 2:
            return (
                reason + "The new evidence includes both directions. Keep the comparisons separate."
            )
        if current:
            direction = "upregulation" if "up" in current else "downregulation"
            if previous and previous.isdisjoint(current):
                return (
                    reason
                    + f"The new report of {direction} challenges the earlier direction. Check the reference groups before drawing a combined conclusion."
                )
            if current == previous:
                return (
                    reason
                    + f"The new evidence also reports {direction}. Agreement in wording does not establish replication."
                )
            return (
                reason
                + f"The new evidence reports {direction}. The uploaded enrichment test alone cannot establish direction."
            )
        return reason + "A comparable direction of effect remains unverified."
    if not followup["new"]:
        return (
            reason
            + "No additional records were retained. The comparison still depends on the original papers."
        )
    if followup["new"] & set(gene_refs) and not followup["new"] & set(refs):
        return (
            reason
            + "New checked matches concerned genes or markers only. The process question remains open."
        )
    return (
        reason
        + "No distinct new checked process reference with explicit context was established. The gap remains open."
    )


def followup_scope(searches, sources, numbers):
    seen = set()
    earlier = set()
    for search in searches:
        ids = search.get("citations", [])
        if gap := search.get("pathwayFollowup"):
            return {
                "query": gap,
                "failed": bool(search.get("failure") or search.get("error")),
                "seen": seen,
                "earlier": earlier,
                "new": {numbers[n] for n in ids} - earlier,
            }
        for n in ids:
            earlier.add(numbers[n])
            seen.update(overlap_keys(sources[n - 1]))
