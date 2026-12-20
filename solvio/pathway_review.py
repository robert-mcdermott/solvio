"""Relate checked publication statements to the specific comparison that prompted a search."""

import re
from functools import lru_cache

from . import pathway_estimates, pathway_tables
from .publications import doi, pmid
from .sources import PMC, PUBMED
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


def archive_note(searches):
    for search in searches:
        if "archiveLinks" in search:
            if search.get("failure"):
                return "PubMed Central lookup failed. Only abstracts were available."
            if not search["archiveLinks"]:
                return (
                    "No matching result or table row could be verified."
                    if search.get("tableRowLimit")
                    else "No matching full-text Results passage could be verified."
                )
            label = "results or table rows" if search.get("tableRowLimit") else "Results passages"
            return (
                f"Linked PubMed Central articles with matching {label} · {len(search['archiveLinks'])}. "
                "Each article and its abstract count as one publication."
            )
    return "No eligible linked full text was retrieved. The review used abstracts only."


def linked_context(searches, sources, numbers):
    """Bind supplemental context to both identifiers again on replay."""
    articles = {}
    for search in searches:
        for pair in search.get("archiveLinks", []):
            a, b = pair["abstract"], pair["article"]
            if not 1 <= a < b <= len(sources) or b not in search["citations"]:
                raise ValueError("Invalid linked citation")
            paper, article = sources[a - 1], sources[b - 1]
            uid = pmid(paper)
            if (
                not uid
                or uid in articles
                or paper["kind"] != PUBMED
                or article["kind"] != PMC
                or pmid(article) != uid
                or article["key"] != paper.get("pmcid")
                or doi(article) != doi(paper)
            ):
                raise ValueError("Article identity mismatch")
            if not paper.get("publicationAlerts") and not article.get("publicationAlerts"):
                articles[uid] = (numbers[b], article)
    return articles


GROUPS = re.compile(
    r"\b(?:vs\.?|versus|compared (?:to|with)|relative to)\s+(\S+(?: \S+){0,4})", re.I
)


def opposite_passages(pattern, article):
    """Show the reader possible changes of comparator without scoring them as findings."""
    matches = {}
    for text in pathway_estimates.results(pathway_tables.prose(article)):
        groups = list(GROUPS.finditer(text))
        if (
            len(groups) != 1
            or not pattern.search(text)
            or UNCERTAIN.search(text.removeprefix("As hypothesized, "))
        ):
            continue
        up, down = bool(UP.search(text)), bool(DOWN.search(text))
        if up == down:
            continue
        reference = groups[0][1].split(" (")[0].rstrip(".,").casefold()
        if not reference:
            continue
        for label, other in matches.get(not up, {}).items():
            if label != reference:
                return [other, text]
        matches.setdefault(up, {})[reference] = text
    return []


def reconcile(brief, links, *, compare=False, followup=None, quantitative=False, articles=None):
    result = []
    for row in context(brief):
        name = row["pathway"]
        pattern = phrase(name)
        aliases = set()
        refs = {}
        signals = {"up": set(), "down": set()}
        gene_refs = set()
        process_refs = set()
        estimates = {}
        papers = {}
        for claim, n, source, reviews in links:
            if not pattern.search(claim):
                continue
            matches = [[p for p in parts if pattern.search(p)] for parts in reviews]
            if not all(matches):
                continue
            # Keep real citation numbers. In report replay both appearances
            # share one reference number, so prefer the body for Methods.
            if n not in refs or source.get("kind") == PMC:
                refs[n] = source
            papers[n] = (pmid(source) or n) if quantitative and source.get("key") else n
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
            if quantitative:
                for estimate in pathway_estimates.extract(n, source, pattern, matches):
                    k = (papers[n], estimate["quote"])
                    if k not in estimates or source.get("kind") == PMC:
                        estimates[k] = estimate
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
            elif any(papers[a] != papers[b] for a in signals["up"] for b in signals["down"]):
                text += " Checked publications report both upregulation and downregulation. Compare tissue, exposure, endpoint and reference groups before calling this a conflict."
            elif gene_refs and len({papers[i] for i in process_refs}) == 1:
                text += " Only one record also has a match beyond gene or marker descriptions. The measurements may differ."
            elif len(set(papers.values())) == 1:
                text += " Only one checked record names this process. Independent confirmation remains open."
            else:
                text += " Several checked records name this process. Verify the populations and comparisons before combining findings."
            seen = set()
            by_paper = {papers[n]: source for n, source in refs.items()}
            for source in by_paper.values():
                keys = overlap_keys(source)
                if keys & seen:
                    text += (
                        " Records share identifiers or text and may describe overlapping evidence."
                    )
                    break
                seen.update(keys)
        item = dict(name=name, text=text, refs=sorted(process_refs), geneRefs=sorted(gene_refs))
        if articles and (rows_from_tables := pathway_tables.for_topic(articles, pattern)):
            item["tableRows"] = rows_from_tables
        linked = {
            uid: articles[uid]
            for uid in dict.fromkeys(papers.values())
            if articles and uid in articles
        }
        for ref, article in linked.values():
            if passages := opposite_passages(pattern, article):
                item.setdefault("contrasts", []).append(dict(ref=ref, quotes=passages))
        if linked and not estimates:
            item["text"] += " No comparable estimate was verified in the checked passages."
        if compare and process_refs:
            chosen = {}
            for n in sorted(process_refs):
                if papers[n] not in chosen or refs[n].get("kind") == PMC:
                    chosen[papers[n]] = n
            rows = []
            for uid, n in chosen.items():
                detail = methods(n, refs[n])
                if uid in linked:
                    body = methods(*linked[uid])
                    if body["quotes"]:
                        detail = body
                        papers[body["ref"]] = uid
                rows.append(detail)
            rows.sort(key=lambda r: r["ref"])
            item.update(methods=rows, comparison=compare_methods(rows))
            if estimates:
                values = list(estimates.values())
                item.update(
                    estimates=values,
                    interpretation=pathway_estimates.interpret(
                        values, rows, refs, papers, row["mixedSigns"]
                    ),
                )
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

    text = pathway_tables.prose(source)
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
            if source.get("pmid"):
                seen.add(("record identifier", "pmid " + source["pmid"]))
            elif source.get("key", "").startswith("PMID "):
                seen.add(("PMID", source["key"][5:]))
    if fresh:
        reason += (
            "The follow-up added "
            + str(len(fresh))
            + " checked process "
            + ("reference" if len(fresh) == 1 else "references")
            + (
                " with the public context in the cited excerpts. "
                if any(sources[n].get("kind") == PMC for n in fresh)
                else " with the public context in the abstract. "
            )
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
    linked = {
        link["abstract"]: link["article"] for s in searches for link in s.get("archiveLinks", [])
    }
    for search in searches:
        ids = search.get("citations", [])
        ids = [*ids, *(linked[n] for n in ids if n in linked)]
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
