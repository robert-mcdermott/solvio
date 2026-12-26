"""Auditable PubMed context for a locked test and its optional independent follow-up."""

import hashlib
import json
import re

from . import domain_evidence, replication, spline_evidence
from .publications import conflicting_ids, doi, pmid
from .sources import PUBMED
from .study_passages import split_passages

# No file names, column names, model output or excerpts become search terms.
SEED = "prediction model"
DEFAULT = "external validation"
TOPICS = {
    "shape": "nonlinear effects",
    "mix": "case mix",
    "missing": "missing data",
    "calibration": "calibration",
    "site": "between center heterogeneity",
}
CUES = {
    "shape": r"non[- ]?linear\w*|splines?|overfitt\w*|model (?:complexity|flexibility)",
    "mix": r"case[- ]?mix|event (?:frequency|rates?)|outcome prevalence|baseline risk|population shift|population differences",
    "missing": r"missing(?:ness| data| values| measurements| predictors| covariates)|complete[- ]case|imput(?:ed|ation)|selection bias",
    "calibration": r"(?:mis|re)?calibrat\w+|over(?:estimat|predict)\w+|under(?:estimat|predict)\w+|observed.to.expected",
    "site": r"(?:across|between|among|by|different|individual|multiple)[ -](?:hospitals?|cent(?:er|re)s?|sites?|institutions?)|site[- ]specific|geographic heterogeneity",
}
CONTEXT = re.compile(
    r"\b(?:predict(?:ion|ive|ed|ing)|prognostic|risk (?:model|score)|external validation|discrimination|Brier|model performance)\b",
    re.I,
)
RESULT = re.compile(
    r"\b(?:found|showed|observed|varied|differed|associated|improved|reduced|increased|decreased|affected|explained|remained|attenuated|unchanged|similar|comparable|poor|worse|better|stable|poorer|no (?:significant )?(?:effect|difference|association)|(?:was|were) (?:significantly |significant|higher|lower|greater|smaller|adequate|good|acceptable|substantial|inadequate|excellent|poorly|well|\d))\b",
    re.I,
)
CAUTION = re.compile(
    r"\b(?:no (?:statistically )?(?:significant )?(?:effect|difference|association|improvement|change)|did not|not (?:significantly )?(?:associated|improve|differ)|unchanged|similar|comparable)\b",
    re.I,
)
EXCLUDE = re.compile(
    r"\b(?:we (?:aimed|sought|planned)|protocol|future studies|will|should|might|may|would|could|was assessed|were assessed|was evaluated|were evaluated|was measured|were measured)\b",
    re.I,
)
# Avoid treating descriptions of inputs or labeling techniques as outcomes.
DESCRIPTIVE_TERMS = re.compile(
    r"\bstable (?=isotop\w*)|\bobserved (?=(?:data|measurements?|markers?|outcomes?|values?|visits?|samples?|scores?|variables?)\b)",
    re.I,
)
PROPOSAL = re.compile(
    r"^(?:methods?|(?:our |the )?proposed (?:model|method)|we (?:present|propose|describe|introduce))\b",
    re.I,
)
NEXT = {
    "shape": "Check residuals and compare the frozen curve to a simpler fit in a fresh sample.",
    "mix": "Compare overlap in baseline risks and eligibility. Check the same split in a new sample.",
    "missing": "Audit reasons for missing measurements and compare missing-data strategies on a common target population.",
    "calibration": "Inspect prediction errors across the risk or outcome range before considering recalibration.",
    "site": "Check outcome definitions and measurement protocols by site before attributing differences to institutions.",
}
ALTERNATIVES = {
    "shape": "Differences in measurement precision or predictor coverage can change the apparent benefit of curvature.",
    "mix": "Differences in outcome ascertainment can also shift the apparent mix.",
    "missing": "Different collection schedules can also change who is scored.",
    "calibration": "A change in case mix can shift the mean residual even with the same fitted model.",
    "site": "Local differences in case mix and coverage can also produce a site contrast.",
}


def resolve(raw):
    from .access import MappingTest

    test = MappingTest.model_validate(raw)
    e = test.evaluation
    if not e or not (r := e.exploration) or (test.followup and not test.followup.result):
        raise ValueError
    b, c = r.earlier, r.test
    gain, lo, hi = e.change
    if min(gain, lo) >= test.minimum:
        conclusion = "The reduction met the registered minimum."
    elif hi < 0:
        conclusion = "Harmonization increased prediction error in C."
    elif hi < test.minimum:
        conclusion = "The interval fell short of the registered minimum."
    else:
        conclusion = "The interval did not resolve whether the reduction met the minimum."
    if e.after >= e.baseline:
        comparison = "The aligned model did not beat the training mean."
    elif e.wins < 488:
        comparison = "The aligned model had lower observed error than the training mean, but its advantage was uncertain."
    else:
        comparison = "The aligned model beat the training mean reliably."
    detail = (
        f"{test.metric} reduction from harmonization was {b.before - b.after:.5g} in B and {gain:.5g} "
        f"in C (paired 95% interval {lo:.5g} to {hi:.5g}, minimum {test.minimum:.5g}). "
        f"{conclusion} {comparison} The corresponding errors in C were {e.after:.5g} and {e.baseline:.5g}."
    )
    hypotheses = []
    follow = test.followup
    for i, h in enumerate(replication.predictions(r)):
        kind = h.kind
        if kind == "mix":
            field = r.fields[h.index]
            name = f"predictor {h.index}" if h.index else "outcome"
            note = f"Matching B’s {name} distribution across a split at {field.split:.5g} moved C’s reduction from {gain:.5g} to {field.standardized:.5g}."
            earlier = b.before - b.after
            narrowing = abs(earlier - gain) - abs(earlier - field.standardized)
            note += f" This narrowed the absolute gap with B by {narrowing:.5g} in the strongest single split examined."
            if not h.index:
                note += " Matching on known outcomes is retrospective."
            contrast = "reweighted minus observed reduction"
        elif kind == "missing":
            note = f"The observed outcome mean was {r.excluded.observed:.5g} among {r.excluded.n} excluded participants with known outcomes versus {c.observed:.5g} among {c.n} scored in C."
            note += " Complete cases may represent a selected subset. The contrast cannot identify why measurements are missing."
            contrast = "excluded minus scored outcome mean"
        elif kind == "site":
            site = r.sites[h.index - 1]
            note = f"Site {h.index} had a reduction of {site.before - site.after:.5g} versus {site.without:.5g} at the remaining sites in C."
            if (site.before - site.after) * site.without < 0:
                note += " The direction of the change differed between this site and the other sites pooled."
            contrast = f"Site {h.index} minus other sites’ reduction"
        else:
            note = f"Mean prediction minus observed mean changed from {b.predicted - b.observed:.5g} in B to {c.predicted - c.observed:.5g} in C."
            if c.predicted != c.observed:
                bias = "high" if c.predicted > c.observed else "low"
                note += f" Predictions in C were {bias} on average. Individual errors can cancel."
            contrast = "mean error in D minus B"
        expected = "positive" if h.sign > 0 else "negative"
        status = "Exploratory"
        if follow:
            check = follow.result.checks[i]
            if check.reason:
                status = "Unavailable"
                note += (
                    f" D could not assess the {expected} contrast ({contrast}). "
                    + {
                        "groups": "Insufficient group sizes.",
                        "sites": "Site labels were incompatible.",
                        "unstable": "Unstable resampling.",
                    }[check.reason]
                )
            else:
                status = {-1: "Opposite direction", 0: "Inconclusive", 1: "Supported in D"}[
                    check.direction(h.sign)
                ]
                estimate, low, high = check.interval
                note += f" D · {contrast} {estimate:.5g} (adjusted interval {low:.5g} to {high:.5g}, expected {expected})."
        hypotheses.append(dict(kind=kind, status=status, note=note))
    methods = (
        f"Training used A alone. The comparison used fixed mappings and paired errors on complete participants "
        f"({b.n}/{b.total} in B and {c.n}/{c.total} in C). Positive reductions favor harmonization. "
        "C’s interval used 500 paired bootstrap samples."
    )
    if follow:
        methods += (
            f" D scored {follow.result.complete}/{follow.result.total} participants. "
            f"The {len(hypotheses)} registered contrasts used 2,400 participant resamples with Bonferroni-adjusted intervals targeting 95% family coverage, conditional on A, B and C."
        )
    return {
        "kind": "replication",
        "index": 0,
        "observation": {
            "analysis": "Cross-cohort validation",
            "label": "Registered checks" if follow else "Exploratory checks",
            "detail": detail,
        },
        "replication": {
            "version": 1,
            "methods": methods,
            "hypotheses": hypotheses,
            "digest": hashlib.sha256(
                json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
        },
    }


def seed_terms(info):
    return (
        list(domain_evidence.SEEDS[info["domain"]]) if info.get("version") == 3 else [SEED, DEFAULT]
    )


def topics(info):
    if info.get("version") == 3:
        return {h["kind"]: domain_evidence.TOPICS[h["kind"]][0] for h in info["hypotheses"]}
    return TOPICS


def screening(terms, info=None):
    if info and info.get("version") == 3:
        return (
            f"What did studies of {' and '.join(terms)} find about the sensitivity of results to analytic choices? "
            "Retain null and conflicting findings. Methods alone are context."
        )
    return (
        f"What did studies of {' and '.join(terms)} observe about prediction performance across cohorts? "
        "Seek case mix, missing measurements, calibration and between-site differences. "
        "Retain null and conflicting results. Methods alone are context."
    )


def withheld(searches):
    """Retain exclusion decisions for offline replay without saving the screening pool."""
    blocked = {uid for s in searches for uid in s.get("excludedPmids", ())}
    blocked.update(
        row["pmid"]
        for s in searches
        for row in s.get("topicScreen", ())
        if row["flagged"] or row.get("screen", {}).get("fit") == "unrelated"
    )
    return sorted(blocked)


def passages(sources, selected, excluded=(), domain=None):
    """A passage is reading context only. Never infer agreement with a local contrast."""
    cues = CUES
    context = CONTEXT
    if domain:
        cues = {k: v[1] for k, v in domain_evidence.TOPICS.items()}
        context = re.compile(r"\b(?:" + domain_evidence.CONTEXT[domain] + r")\b", re.I)
    by_kind = {k: [] for k in cues}
    bad_doi, bad_pmid = conflicting_ids(sources)
    bad_pmid.update(excluded)
    bad_pmid.update(pmid(s) for s in sources if s.get("publicationAlerts"))
    for n, record in enumerate(sources, 1):
        if (
            record["kind"] != PUBMED
            or not pmid(record)
            or pmid(record) in bad_pmid
            or doi(record) in bad_doi
        ):
            continue
        text = record.get("excerpt") or ""
        if not context.search(record["title"] + " " + text):
            continue
        preferred = selected.get(record["key"], {}).get("result")
        for quote in split_passages(text, comparisons=True):
            if (
                not 32 <= len(quote) <= 480
                or not quote.endswith(".")
                or EXCLUDE.search(quote)
                or (domain and PROPOSAL.search(quote))
                or not RESULT.search(DESCRIPTIVE_TERMS.sub("", quote) if domain else quote)
                or re.search(r"\[\d|\{\{|\]\(|https?://", quote)
            ):
                continue
            for kind, pattern in cues.items():
                if re.search(r"\b(?:" + pattern + r")\b", quote, re.I):
                    by_kind[kind].append(
                        (n, quote, quote == preferred, bool(CAUTION.search(quote)))
                    )
    return by_kind


def next_kind(ref, sources, used, searches=()):
    # Prioritize unanswered contrasts, including reversals. Keep the remaining
    # topics independent of the direction of a publication's result.
    info = ref["replication"]
    domain = info.get("domain")
    found = passages(sources, {}, withheld(searches), domain)
    if domain:
        return min(
            (h for h in info["hypotheses"] if h["kind"] not in used),
            key=lambda h: (bool(found[h["kind"]]), h["priority"]),
        )["kind"]
    priority = {
        "Reversed in C": 0,
        "Recurred in C": 3,
        "Opposite direction": 0,
        "Inconclusive": 1,
        "Unavailable": 2,
        "Supported in D": 3,
        "Exploratory": 4,
    }
    rows = sorted(ref["replication"]["hypotheses"], key=lambda h: priority[h["status"]])
    options = [h["kind"] for h in rows if h["kind"] not in used] or list(replication.labels)
    return min((k for k in options if k not in used), key=lambda k: bool(found[k]))


def discussion(rows):
    if not rows:
        return "The available cohort checks did not identify a directional contrast to register. Treat the literature as a guide to further measurements."
    if all(h["status"] == "Exploratory" for h in rows):
        return "All explanations remain exploratory. Register their predicted directions before examining a new cohort."

    def group(status):
        return ", ".join(
            replication.labels[h["kind"]].lower() for h in rows if h["status"] == status
        )

    lines = []
    if supported := group("Supported in D"):
        lines.append(f"Patterns that recurred in D include {supported}.")
    if opposite := group("Opposite direction"):
        lines.append(
            f"The predictions for {opposite} reversed in D. Reconsider those explanations."
        )
    for status in ("Inconclusive", "Unavailable"):
        if pending := group(status):
            lines.append(f"{status} in D · {pending}.")
    lines.append(
        "These patterns can coexist. Neither the contrasts nor papers on other cohorts identify a single cause."
    )
    return " ".join(lines)


def render(ref, sources, selected, searches, cite, escape, *, excluded=()):
    info = ref["replication"]
    rows = info["hypotheses"]
    domain = info.get("domain")
    found = passages(sources, selected, excluded, domain)
    spline = info.get("version") == 2
    if domain:
        concerns = [domain_evidence.TOPICS[h["kind"]][0] for h in rows if h["priority"] == 0]
        lines = [
            "## Which predictions held up in cohort C?"
            if domain == "adjustment"
            else "## How robust are these results?",
            ref["observation"]["detail"],
            ("Review first · " + ", ".join(concerns) + ". " if concerns else "")
            + "These exploratory checks use the saved analysis. Published methods cannot independently confirm this result.",
        ]
    else:
        lines = [
            "## Why did performance differ across cohorts?",
            ref["observation"]["detail"],
            spline_evidence.discussion(rows, info["tested"]) if spline else discussion(rows),
        ]
    seen = {}
    checks = {h["kind"] for h in rows}
    extra = [
        {
            "kind": k,
            "status": "Literature only",
            "note": "No directional check was available in this analysis.",
        }
        for k in replication.labels
        if not domain and not spline and k not in checks and found[k]
    ]
    for h in rows + extra:
        kind = h["kind"]
        label = (
            domain_evidence.TOPICS[kind][0].capitalize()
            if domain
            else "Curve shape"
            if kind == "shape"
            else replication.labels[kind]
        )
        lines.extend(["### " + label + " · " + h["status"], h["note"]])
        candidates = sorted(found[kind], key=lambda v: (v[1] in seen, not v[2]))
        if candidates:
            first = candidates[0]
            chosen = [first]
            other = next(
                (
                    v
                    for v in candidates
                    if v[0] != first[0] and v[1] != first[1] and v[3] != first[3]
                ),
                None,
            )
            if other:
                chosen.append(other)
            for n, quote, _, null in chosen:
                if quote in seen:
                    lines.append(
                        f"The passage above {cite(seen[quote])} also mentions this factor."
                    )
                    continue
                seen[quote] = n
                label = (
                    "Published context"
                    if domain or not null
                    else "Check for a null or similar finding"
                )
                lines.append(f"{label} {cite(n)} · “{escape(quote)}”")
        else:
            lines.append(
                "No matching result passage in the retained abstracts. The literature comparison remains open."
            )
        lines.append(
            domain_evidence.TOPICS[kind][2] if domain else ALTERNATIVES[kind] + " " + NEXT[kind]
        )
    lines += ["### Methods and limits", info["methods"]]
    failed = sum(bool(t.get("failure") or t.get("error")) for t in searches)
    gaps = sum(t.get("abstractScreen", {}).get("incomplete", 0) for t in searches)
    lines.append(
        f"PubMed · {len(sources)} retained records. "
        + (f"{failed} search attempts failed. " if failed else "")
        + (f"Screening was incomplete in {gaps} batches. " if gaps else "")
        + ("" if domain else "The search focused on methods for external validation. ")
        + "The passages are methodological context. Check populations, measurements, study overlap and design before comparing results. "
        "The search is bounded. Missing passages do not establish absence of evidence."
        + (
            " The original decision for C stands."
            if not domain and (not spline or info["tested"])
            else ""
        )
    )
    return "\n\n".join(lines)


def answer(turn, selected, *, render_report=render):
    def escape(text):
        return re.sub(r"([\\`*_{}\[\]<>()#!|~&])", r"\\\1", text)

    return render_report(
        turn.plan["findingRef"],
        turn.sources,
        selected,
        turn.searches,
        lambda n: f"[{n}]",
        escape,
        excluded=withheld(turn.searches),
    )
