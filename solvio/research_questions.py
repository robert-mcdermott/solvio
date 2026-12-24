"""Track literal parts of an investigation through writing, revision and review."""

import re

from . import claim_audit, claim_parts, study_map, study_updates
from .publications import pmid
from .sources import PUBMED

# Keep shared objects (e.g. "hazard ratios and confidence intervals") together.
# Group overflow in the last request so the reviewer still sees the entire question.
BOUNDARY = re.compile(
    r"(?<=[?;!])\s+|\n+|(?<!\bvs\.)(?<!\bal\.)(?<!\bDr\.)(?<!\be\.g\.)(?<!\bi\.e\.)"
    r"(?<!\b[A-Z]\.)(?<!\b\d\.)(?<!\b\d\d\.)(?<=\.)\s+|"
    r"\s+(?=(?:and|also)\s+(?:how|what|which|why|when|where|did|do|does|is|are|were|was|"
    r"can|could|whether|compare|explain|give|report|estimate|assess|identify|summarize|list)\b)",
    re.I,
)
ISSUE = "Unresolved parts of the question"
PROMPT = """
Review every numbered request in requests in the context of the entire question.
Add "responses" to the JSON object. Each request ID maps to [status, claim IDs].
Example: {"1":["answered",[1,2]],"2":["partial",[3]],"3":["open",[]]}.
Use claim IDs from claims, never paper numbers or passage IDs. Require all parts of
each request, including all requested studies. Partial means some requested detail
is missing. Open means no answer. A justified conclusion that the evidence cannot
establish a difference or equivalence answers a question about that inference.
Missing results or a suggestion to search do not answer a request for results.
Judge coverage against explicit requests. Check accuracy separately. Use missed
for omitted results from the papers. Do not require unrelated study details."""
COMPARISON = """
Read the comparison summary, limits and rows together with the prose as one answer.
Use ID 0 for the displayed comparison itself, including its interpretation. It can
answer a request directly even when the prose does not repeat it. For claims about
endpoint definitions, verify against the paper's actual definition sentence.
Before returning missed, check whether each proposed result is requested, absent
from both prose and comparison, and relevant to a specific incomplete request.
If all requests are answered, return missed=[] unless direct contrary evidence
was omitted. Never list an already matched estimate as missing."""


POOLED = re.compile(
    r"\b(?:(?:systematic|cochrane) reviews?|meta[- ]?analys[ie]s|pooled (?:analys[ie]s|(?:observational |cohort )?studies))\b",
    re.I,
)
TRIAL = re.compile(r"\b(?:randomi[sz]ed (?:controlled |clinical )?trials?|RCTs?)\b", re.I)
PRIOR_COMPARISON = re.compile(
    r"\bcompare (?:that|those|this|these|it|(?:the )?(?:earlier|previous|prior))\b", re.I
)
COMPARISON_GUIDE = """
Compare original findings on their own scales. Check which design, endpoint,
reference group and follow-up each number belongs to. A paper citing an earlier
estimate in its background does not own that finding. If a review updates an
earlier pool, check for shared studies before treating them as independent.
A change in statistical significance alone cannot establish a change in effect.
Keep overall results separate from subgroup findings. Look for an interaction
before claiming heterogeneity. Distinguish associations from randomized effects.
Explain what reconciles the results only to the extent the supplied evidence allows.
When earlierPapers is present, compare the relevant earlier paper to the new study.
Start with one directly cited result from each. Reserve room for both before adding
subgroups. If one side lacks direct evidence, explicitly leave the comparison open."""


TRIAL_SYNTHESIS = """
Answer the comparison in words, including the direction and uncertainty of the
overall evidence within these studies. Cite the contributing trials. Distinguish
agreement in direction from differences in magnitude or precision. A significant
result in only one trial does not show a difference between trials.
For each trial identify who entered, who contributed to the primary analysis,
and how the actual comparison groups differed. Explain why a difference in
eligibility, treatment triggers or control-group access could change the comparison.
Use reported uptake when it matters. An offer of treatment does not guarantee
receipt. A possible explanation remains a hypothesis.
Report the requested outcome and the main result of each trial when it measures
something else. Separate event occurrence from survival, primary from secondary
outcomes, and time-to-event measures from fixed-time estimates. Keep each result
with its population, horizon, measure and reported interval. State what each
different measure can establish. Distinguish subgroup precision from evidence
of interaction. Do not infer equivalence, subgroup benefit or effect modification
from significance labels. Omit background details and generic search commentary."""


def comparing_trials(question, sources):
    if not re.search(
        r"\b(?:compare|comparison|contrast|reconcile|conflict\w*|(?:dis)?agree\w*|differ\w*|consistent|inconsistent)\b",
        question,
        re.I,
    ):
        return False
    eligible = {
        pmid(s)
        for s in sources
        if s.get("kind") == PUBMED
        and s.get("key")
        and reported_design(s) == TRIAL
        and not s.get("publicationAlerts")
    }
    return len(eligible - {""}) >= 2


def earlier_papers(question, plan):
    if plan.get("verifyDiscovery") and PRIOR_COMPARISON.search(question):
        return sorted(study_map.comparators(plan))
    return []


def reported_design(source):
    """Metadata triage only. A review of trials is not itself a trial."""
    label = source.get("title", "") + " " + source.get("type", "")
    if re.search(r"\b(?:editorial|protocol|comment|guideline|erratum)\b", label, re.I):
        return None
    if POOLED.search(label) or "cochrane database syst rev" in source.get("detail", "").lower():
        return POOLED
    if TRIAL.search(label) and not re.search(r"\breview\b", label, re.I):
        return TRIAL
    return None


def requested_designs(question):
    return [pattern for pattern in (POOLED, TRIAL) if pattern.search(question)]


def commentary(question, sources):
    """Keep explicitly indexed commentary out of original-result requests."""
    if not requested_designs(question) or re.search(
        r"\b(?:comments?|commentar(?:y|ies)|editorials?|critiques?)\b", question, re.I
    ):
        return set()
    return {
        n
        for n, source in enumerate(sources, 1)
        if re.search(r"\b(?:comment|commentary|editorial)\b", source.get("type", ""), re.I)
    }


_CONTRAST = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)\s+(?:vs\.?|versus|compared (?:with|to))\s+"
    r"(\d{1,3}(?:,\d{3})+|\d+)(?![\w%]|\.\d)",
    re.I,
)


def comparison_values(question):
    """Integer exposure pairs are retrieval cues only. Never insert them into a query."""
    if match := _CONTRAST.search(question):
        values = {n.replace(",", "") for n in match.groups()}
        if len(values) == 2:
            return values
    return set()


def mentions_both(text, values):
    if not values:
        return False
    normalized = re.sub(r"(?<=\d)[,\u2009\u202f ](?=\d{3}\b)", "", text)
    return values <= set(re.findall(r"(?<![\w.])\d+(?!\w|\.\d)", normalized))


def contrast_holds(question, sources):
    """Report candidates under correction separately from usable comparisons."""
    if not POOLED.search(question) or not (values := comparison_values(question)):
        return []
    return [
        n
        for n, source in enumerate(sources, 1)
        if source.get("publicationAlerts")
        and all(alert.get("kind") == "correction" for alert in source["publicationAlerts"])
        and POOLED.search(source.get("title", ""))
        and mentions_both(source.get("excerpt", ""), values)
    ]


def parts(question):
    units = [s.strip() for s in BOUNDARY.split(question.strip(), maxsplit=7) if s.strip()]
    return {str(i): s for i, s in enumerate(units, 1)} if len(units) > 1 else {}


def guide(question):
    requests = parts(question)
    return {"requests": requests} if requests else {}


def supported(row, checks, sources, *, contrast=None, direct=False):
    if row["opposing"] or not row["citations"]:
        return False
    matched = not contrast
    if contrast and not mentions_both(claim_audit.CITATION.sub("", row["statement"]), contrast):
        return False
    for n in row["citations"]:
        if not 1 <= n <= len(sources) or claim_audit.manual_reason(sources[n - 1]):
            return False
        # The same estimate can occur in the original report and the introduction
        # to a later study. Agreement on a background quotation is insufficient.
        selected = {
            " ".join(p["text"].split())
            for p in row["supporting"]
            if p["source"] == n
            and not (direct and study_map.background_only(sources[n - 1], p["text"]))
        }
        matches = [c for c in checks if c["source"] == n and c["claim"] == row["statement"]]
        if contrast and any(
            " ".join(text.split()) in selected and mentions_both(text, contrast)
            for c in matches
            for text in (c.get("passages") or [c.get("quote", "")])
        ):
            matched = True
        if not matches or any(
            c["verdict"] != "support"
            or not any(
                " ".join(text.split()) in selected
                for text in (c.get("passages") or [c.get("quote", "")])
            )
            for c in matches
        ):
            return False
    return matched


def bind(requests, raw, audit, checks, sources, comparison=None):
    """Never let a positive coverage vote stand in for an actual checked answer."""
    rows = audit.get("claims", [])
    valid = {
        i
        for i, row in enumerate(rows, 1)
        if supported(row, checks, sources, direct=audit.get("directResults"))
    }
    if (
        comparison
        and audit.get("matches")
        and all(
            audit["checks"][k] == "pass"
            for k in ("comparison", "estimates", "interpretation", "attribution")
        )
    ):
        cited = {
            (p["source"], p["text"])
            for i in valid
            for p in rows[i - 1]["supporting"]
            if p["source"] in rows[i - 1]["citations"]
        }
        if all((item["source"], item["text"]) in cited for item in comparison["items"]):
            valid.add(0)
    if not isinstance(raw, dict) or raw.keys() - requests.keys():
        raw = {}
    results = []
    for key, text in requests.items():
        value = raw.get(key)
        status, ids = "open", []
        if (
            isinstance(value, list)
            and len(value) == 2
            and value[0] in ("answered", "partial")
            and isinstance(value[1], list)
            and 0 < len(value[1]) <= claim_parts.LIMIT + 1
            and all(type(i) is int for i in value[1])
            and len(set(value[1])) == len(value[1])
        ):
            ids = [i for i in value[1] if i in valid]
            if ids:
                status = value[0] if ids == value[1] else "partial"
        # A verified result for another cutoff is useful context, but cannot close
        # a specific pooled comparison. Never combine unrelated numbers across papers.
        if (
            status == "answered"
            and audit.get("contrastCheck")
            and (values := comparison_values(text))
            and not any(
                i
                and supported(
                    rows[i - 1], checks, sources, contrast=values, direct=audit.get("directResults")
                )
                for i in ids
            )
        ):
            status = "partial"
        if status == "answered" and audit.get("earlierPapers") and PRIOR_COMPARISON.search(text):
            prior = set(audit["earlierPapers"])
            refs = {n for i in ids if i for n in rows[i - 1]["citations"]}
            if 0 in ids:
                refs.update(item["source"] for item in comparison["items"])
            if not (refs & prior and refs - prior):
                status = "partial"
        if status == "answered" and audit.get("scopeCheck"):
            # Only passages selected by both checks count. An uncited second
            # paper in the reader's notes cannot complete a comparison.
            evidence = [
                p
                for i in ids
                if i
                for row in [rows[i - 1]]
                for p in row["supporting"]
                if p["source"] in row["citations"]
                and not study_map.background_only(sources[p["source"] - 1], p["text"])
                and any(
                    c["source"] == p["source"]
                    and c["claim"] == row["statement"]
                    and " ".join(p["text"].split()) == " ".join(quote.split())
                    for c in checks
                    for quote in (c.get("passages") or [c.get("quote", "")])
                )
            ]
            if 0 in ids:
                evidence.extend(
                    dict(source=item["source"], text=item["text"]) for item in comparison["items"]
                )
            if not study_updates.covers(text, evidence, sources):
                status = "partial"
            if (
                audit.get("pairedDoseCheck")
                and study_updates.dose_groups(text)
                and not study_updates.paired_doses(evidence)
            ):
                status = "partial"
        results.append(dict(text=text, status=status, claims=ids))
    return results


def verify(question, audit, checks, sources, comparison):
    requests = parts(question)
    saved = audit["requests"]
    if not requests or not isinstance(saved, list) or len(saved) != len(requests):
        raise ValueError("Changed question coverage")
    if any(
        not isinstance(row, dict) or row.keys() != {"text", "status", "claims"} for row in saved
    ):
        raise ValueError("Invalid question review")
    raw = {str(i): [row["status"], row["claims"]] for i, row in enumerate(saved, 1)}
    if bind(requests, raw, audit, checks, sources, comparison) != saved:
        raise ValueError("Unbound question coverage")
