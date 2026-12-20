"""Extract descriptive estimates from reviewed Results sentences only."""

import re
from decimal import Decimal

from . import estimate_recovery, pathway_tables, study_map
from .statistical_support import VALUE
from .study_comparison import overlap_keys

# Require the process to be the subject, with no intervening list of processes.
GROUP = r"[\w+-]+(?: [\w+-]+){0,5}"
PREFIX = re.compile(
    rf"(?:(?:in|for) (?P<contrast>{GROUP} (?:versus|vs\.?) {GROUP}), )?(?:the )?", re.I
)
SCORE = re.compile(
    r"(?: pathway)?(?: was(?: significantly)? (?:enriched|upregulated|downregulated)| had)?"
    r" *[(:,]? *(?:NES|normalized enrichment score) *(?:=|:|of |was ) *(" + VALUE + r")"
    r" *[,;] *(?:FDR(?: q(?:-value)?)?|false discovery rate) *(<=|≥|≤|>=|=|<|>) *("
    + VALUE
    + r")\)?\.",
    re.I,
)
RATIO = re.compile(
    r"(?: pathway)? (?:was associated with|predicted) (?P<endpoint>[\w -]{2,60}) "
    r"\((?:adjusted )?(?:HR|RR|odds ratio|hazard ratio|risk ratio|relative risk)\b"
    r"\s*[,=:]?\s*"
    + VALUE
    + r"[,; ]+\d{1,2}(?:\.\d+)?% (?:CI|confidence interval)[: ]+"
    + VALUE
    + r"\s*(?:to|[-–—,])\s*"
    + VALUE
    + r"\)\.",
    re.I,
)
AMBIGUOUS = re.compile(
    r"\b(?:and|or|not|without|previous|versus other|possible|hypothetical|simulated|respectively)\b",
    re.I,
)


def results(excerpt):
    headers = list(study_map.BACKGROUND_HEADERS.finditer(excerpt))
    for i, header in enumerate(headers):
        if study_map.LABELS.get(header["label"].lower()) != "results":
            continue
        end = headers[i + 1].start() if i + 1 < len(headers) else len(excerpt)
        passage = excerpt[header.end() : end].strip()
        for sentence in study_map.BOUNDARY.split(passage):
            # The shared splitter preserves initials. End a group label
            # explicitly when the next sentence begins with a capital.
            yield from re.split(r"(?<=group [A-Z]\.) (?=[A-Z])", sentence)


def extract(n, source, pattern, reviews):
    # A substring can drop a qualifier or merge a score with a different comparison.
    # Require the entire sentence in a checked passage from every saved review.
    for text in results(pathway_tables.prose(source)):
        if not 12 <= len(text) <= 480 or AMBIGUOUS.search(text) or not reviews:
            continue
        if not all(any(text in " ".join(p.split()) for p in parts) for parts in reviews):
            continue
        matches = list(pattern.finditer(text))
        if len(matches) != 1:
            continue
        match = matches[0]
        prefix = PREFIX.fullmatch(text[: match.start()])
        if not prefix:
            continue
        tail = text[match.end() :].replace("−", "-")
        contrast = prefix["contrast"] or ""
        interval = {}
        if score := SCORE.fullmatch(tail):
            point, op, fdr = score.groups()
            if not 0 <= Decimal(fdr) <= 1:
                continue
            if ("upregulated" in tail.lower() and Decimal(point) <= 0) or (
                "downregulated" in tail.lower() and Decimal(point) >= 0
            ):
                continue
            label = f"NES {point} · FDR {op} {fdr}"
            measure = "NES"
        elif (ratio := RATIO.fullmatch(tail)) and (effect := estimate_recovery.interval(tail)):
            (measure, point), (level, low, high) = effect
            if measure not in {"hazard ratio", "risk ratio", "odds ratio"} or low <= 0:
                continue
            label = f"{measure.capitalize()} {point} · {level}% CI {low}–{high}"
            if "(adjusted " in tail.lower():
                label = "Adjusted " + label[0].lower() + label[1:]
            label = ratio["endpoint"] + " · " + label
            interval = dict(
                adjusted="(adjusted " in tail.lower(),
                endpoint=ratio["endpoint"],
                low=str(low),
                high=str(high),
                level=str(level),
            )
        else:
            continue
        yield dict(
            ref=n,
            label=(contrast + " · " if contrast else "") + label,
            measure=measure,
            value=str(point),
            contrast=contrast,
            quote=text,
            **interval,
        )


def interpret(estimates, methods, sources, papers, mixed):
    """Compare signs only on matching explicit contrasts. Never pool these scores."""
    evidence = {papers[e["ref"]]: e["ref"] for e in estimates}
    rows = [r for r in methods if papers.get(r["ref"]) in evidence]
    if len(evidence) < 2:
        note = "Only one publication supplied a checked estimate. A between-study comparison remains open."
    elif len(evidence) != len(estimates):
        note = "A publication reports multiple estimates. Match comparisons individually."
    elif any(e["measure"] != "NES" for e in estimates):
        note = "Keep estimates separate until the endpoints, follow-up and adjustments are aligned."
    elif any(
        overlap_keys(sources[a]) & overlap_keys(sources[b])
        for a in evidence.values()
        for b in evidence.values()
        if a < b
    ):
        note = "Possible sample overlap limits comparison."
    elif not all(e["contrast"] for e in estimates) or len({e["contrast"] for e in estimates}) != 1:
        note = "Reference groups are missing or differ. Check the contrast order before comparing signs."
    elif len(rows) != len(evidence) or any(
        not all(r[k] for r in rows) or len({tuple(r[k]) for r in rows}) != 1
        for k in ("population", "design")
    ):
        note = "Populations or designs differ or are unclear. Check comparability before comparing signs."
    else:
        points = [Decimal(e["value"]) for e in estimates]
        summary = (
            "include zero"
            if 0 in points
            else "have opposite signs"
            if min(points) < 0 < max(points)
            else "have the same sign"
        )
        note = f"For “{estimates[0]['contrast']}”, the reported normalized enrichment scores {summary}. Verify gene sets, ranking and sample independence before inferring agreement or conflict."
    if any(e["measure"] == "NES" for e in estimates):
        note += " FDR reflects multiple testing. A published score cannot resolve " + (
            "reversals in individual gene effects."
            if mixed
            else "differences in cohort hit counts."
        )
    return note
