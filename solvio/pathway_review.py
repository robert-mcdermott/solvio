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


def reconcile(brief, links):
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
        result.append(
            dict(name=name, text=text, refs=sorted(process_refs), geneRefs=sorted(gene_refs))
        )
    return result
