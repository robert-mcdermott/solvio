"""One optional, pre-disclosed gap search for a set of expression pathways."""

from . import pathway_review, study_map
from .sources import PUBMED, TOOLS
from .study_comparison import overlap_keys

# Context leads only. These are deliberately NOT synonyms for claim checking.
BROADER = {
    "formation of the cornified envelope": "cornified envelope",
    "metal sequestration by antimicrobial proteins": "metal sequestration",
    "extracellular matrix organization": "extracellular matrix",
    "fatty acid beta oxidation": "fatty acid oxidation",
}


def options(plan):
    limits = plan.get("discovery", {})
    finding = plan.get("findingRef", {})
    if not limits.get("pathwayFollowup") or limits["review"]:
        return []
    if not finding.get("cohortReport") or not finding.get("pathwaySet"):
        raise ValueError("Missing cohort comparison")
    context = plan["steps"][0]["terms"][1]
    topics = [row["label"].split(" · ", 1)[1] for row in finding["pathwaySet"]]
    existing = {pathway_review.key(t) for t in [*topics, context]}
    result = []
    for topic in topics:
        shorter = BROADER.get(pathway_review.key(topic))
        if shorter and shorter not in existing:
            result.append(dict(topic=topic, target="context", terms=[shorter, context]))
        for target in ("cohort", "gene expression"):
            if target not in existing:
                result.append(dict(topic=topic, target=target, terms=[topic, context, target]))
    return result


def choose(plan, searches, sources):
    """Use retained excerpts as leads only, before any synthesis or citation checks."""
    if not plan.get("queries") or not plan["queries"][0].get("pathwayFollowup"):
        return
    if plan.get("gapAttempted") or len(plan["steps"]) != plan["discovery"]["limit"]:
        return
    if any(t.get("failure") or t.get("error") for t in searches):
        return
    choices = options(plan)
    gaps = []
    brief = plan["findingRef"]["cohortReport"]
    for row in pathway_review.context(brief):
        name = row["pathway"]
        pattern = pathway_review.phrase(name)
        seen = set()
        signals = set()
        records = 0
        for source in sources:
            if source.get("publicationAlerts") or seen & overlap_keys(source):
                continue
            passages = [
                p
                for p in study_map.BOUNDARY.split(source.get("excerpt", ""))
                if pattern.search(p) and not pathway_review.gene_mention(pattern, p)
            ]
            if passages:
                seen.update(overlap_keys(source))
                records += 1
                signals.update(pathway_review.wording(pattern, p) for p in passages)
        if {"up", "down"} <= signals:
            priority, target, reason = (
                0,
                "cohort",
                "Opposing direction wording in retained abstracts",
            )
        elif not records:
            priority, target, reason = (
                1,
                "context",
                "No clear process mention beyond genes or markers",
            )
        elif records == 1:
            priority, target, reason = 2, "cohort", "Only one distinct process lead"
        elif row["mixedSigns"] or len(set(row["passesByCohort"])) > 1:
            priority, target, reason = (
                3,
                "gene expression",
                "Cohort results differ despite multiple literature leads",
            )
        else:
            continue
        available = [c for c in choices if c["topic"] == name]
        focus = next(s["focus"] for s in plan["steps"] if s["terms"][0] == name)
        # A subset of a fully retained search cannot yield any new publications.
        if any(
            s.get("focus") == focus
            and s.get("count") is not None
            and s["count"] <= TOOLS[PUBMED].limit
            for s in searches
        ):
            available = [c for c in available if c["target"] == "context"]
        if available:
            choice = min(
                available, key=lambda c: (c["target"] != target, c["target"] != "gene expression")
            )
            gaps.append((priority, choice | {"reason": reason}))
    if gaps:
        return min(gaps, key=lambda pair: pair[0])[1]
