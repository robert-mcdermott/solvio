"""Link aggregate model results to literature without forming searches from private data."""

import hashlib
import json
import re

from .library_contract import Fit, Plan
from .site_review import contrasts
from .sources import PUBMED
from .statistical_support import EFFECT, effects, normalize
from .study_passages import split_passages

METHOD = {
    None: ("Linear regression", "beta"),
    "repeated": ("Participant-clustered linear regression", "beta"),
    "logistic": ("Logistic regression", "odds ratio"),
    "cox": ("Cox regression", "hazard ratio"),
}


DESIGN = {
    None: "The fitted slope is an average linear association. A local threshold or subgroup reversal can coexist with that average.",
    "logistic": "The estimate compares odds. Absolute differences, risk ratios and changes in probability answer different questions.",
    "cox": "The estimate compares hazards among those still at risk. Check the time origin, event definition, censoring and proportional hazards before comparing. A risk at a fixed time or a recurrent-event rate answers a different question.",
    "repeated": "The estimate is a population-average coefficient with clustered uncertainty. Repeated rows are not independent participants. A group difference in levels does not establish a difference in rates of change.",
}

# Match cues, not whole-study classifications. A single excerpt can discuss several designs.
CUES = (
    (
        r"meta[- ]analysis|pooled analysis|systematic review",
        "Review or pooled analysis",
        "Check overlap before counting independent cohorts.",
    ),
    (
        r"cross[- ]sectional",
        "Cross-sectional comparison",
        "A snapshot cannot establish change within a participant.",
    ),
    (
        r"composite (?:outcome|end ?point)|transplant[- ]free survival|death or (?:liver )?transplant(?:ation)?|(?:liver )?transplant(?:ation)? or death",
        "Combined endpoint",
        "Check each component. Counting a competing event in the outcome differs from censoring it.",
    ),
    (
        r"subgroup|threshold|plateau|non[- ]?linear|effect modification",
        "Conditional effect",
        "A subgroup or threshold result can differ from an overall slope.",
    ),
    (
        r"per (?:sd|standard deviation)|log[- ]transformed|log[- ]scale|standardi[sz]ed (?:mean|coefficient|effect|score)|upper limit of normal|ULN",
        "Rescaled measurements",
        "Match transformations and increments before comparing magnitudes.",
    ),
    (
        r"recurrent events?|recurrent infections?|multiple events?|incidence rate ratio",
        "Event frequency",
        "Check whether the endpoint counts all events or only the first.",
    ),
    (
        r"competing risks?|subdistribution|fine[- ]gray|cumulative incidence",
        "Competing events or cumulative incidence",
        "Check how competing events enter the risk set.",
    ),
    (
        r"multi[- ]?cent(?:er|re)|multi[- ]?site",
        "Multiple centers",
        "A pooled estimate alone cannot establish consistency across sites.",
    ),
    (
        r"randomi[sz]ed|random allocation",
        "Randomization",
        "Check whether the exposure itself was assigned.",
    ),
    (
        r"mixed[- ]effects?|random slopes?|random intercepts?",
        "Mixed model",
        "Check the level of the effect and the time contrast.",
    ),
    (
        r"simulated|simulation|modelled|modeled",
        "Model-based evidence",
        "Distinguish projected effects from measured outcomes.",
    ),
)
PATTERNS = [
    (re.compile(r"\b(?:" + pattern + r")\b", re.I), label, note) for pattern, label, note in CUES
]


def comparison_checks(ref, record):
    """Return bounded reading prompts. These cues cannot promote a citation."""
    if record["kind"] != PUBMED or record.get("publicationAlerts"):
        return []
    text = record["title"] + " " + (record.get("excerpt") or "")
    cues = [f"{label}. {note}" for pattern, label, note in PATTERNS if pattern.search(text)]
    expected = METHOD[ref["family"]][1]
    measures = {kind for (kind, _), _ in effects(normalize(text))}
    if measures and expected not in measures:
        cues.insert(
            0,
            f"Check the measure. This text mentions {', '.join(sorted(measures))}. The saved measure is {expected}.",
        )
    return cues[:2]


def possible_overlap(ref, observation, sources):
    """Use only the already approved aggregate. Never use row counts for repeated measures."""
    field = "participants" if ref["family"] == "repeated" else "complete rows"
    count = re.search(rf", (\d+) {field}\b", observation["detail"])
    if not count:
        return []
    size = int(count[1])
    sample = re.compile(
        rf"\b(?:study (?:in|of)|trial (?:in|of)|(?:enrolled|included|recruited|randomi[sz]ed)(?: a total of)?|a total of) "
        rf"(?:{size}|{size:,}) (?:patients|participants|subjects|individuals|adults|children)\b",
        re.I,
    )
    return [
        n
        for n, s in enumerate(sources, 1)
        if s["kind"] == PUBMED
        and not s.get("publicationAlerts")
        and sample.search(s.get("excerpt") or "")
    ]


OVERLAP = (
    "Possible cohort overlap. The reported participant count matches the analyzed sample. "
    "Check trial identifiers, recruitment dates and study arms before treating this as independent evidence. "
    "The count alone cannot establish identity."
)


def comparison_context(ref, sources, observation=None):
    return {
        "scope": DESIGN[ref["family"]],
        **({"possibleOverlap": possible_overlap(ref, observation, sources)} if observation else {}),
        "checks": [
            {"source": n, "notes": notes}
            for n, record in enumerate(sources, 1)
            if (notes := comparison_checks(ref, record))
        ],
    }


def screening_question(terms, question, family=None):
    """Give screeners the approved roles, withholding the fit to avoid anchoring."""
    exposure, outcome = terms[:2]
    return (
        f"Does exposure to or variation in {exposure} predict or relate to the outcome {outcome}? "
        f"Exposure: {exposure}. Outcome: {outcome}. "
        "Require an observed result for that relationship to mark a study direct. "
        "If both are predictors of a third outcome, or if the predictor and outcome "
        "are reversed, use context unless the requested relationship is separately reported. "
        f"{DESIGN[family]} "
        "Seek contrary and null evidence. Researcher's request: " + question
    )


def fingerprint(plan, fit):
    # Preserve the exact digest of investigations saved before site comparisons.
    settings, results = plan.model_dump(), fit.model_dump()
    if not plan.site:
        settings.pop("site", None)
        if results.get("investigation"):
            results["investigation"].pop("sites", None)
    elif (sites := results["investigation"]["sites"]) and sites["profiles"] is None:
        sites.pop("profiles")
    return hashlib.sha256(json.dumps([settings, results], sort_keys=True).encode()).hexdigest()


def direction(term, null):
    return 1 if term.low > null else -1 if term.high < null else 0


def describe(plan, fit):
    """A model-facing description. Exclude names, codes, file metadata and source records."""
    method, measure = METHOD[plan.family]
    t = fit.terms[0]
    null = 1 if plan.family in ("logistic", "cox") else 0
    d = fit.investigation
    r = d.refinement
    scope = f"{len(plan.predictors) - 1} adjustment fields"
    if plan.family == "repeated":
        scope += f", {d.diagnostics.participants} participants"
    if plan.family in ("cox", "logistic"):
        scope += f", {d.diagnostics.events} events"
    notes = []
    if not direction(t, null):
        notes.append("Direction unresolved.")
    if plan.family == "cox" and (d.diagnostics.ph is None or d.diagnostics.ph < 0.05):
        notes.append("The proportional hazards assumption needs review.")
    if d.withheld:
        notes.append("A subgroup comparison was withheld.")
    if d.interaction and direction(d.interaction.difference, null):
        notes.append("Possible subgroup differences.")
    if d.sites:
        rows = d.sites.rows
        local = [r.local.value for r in rows if not isinstance(r.local, str)]
        notes.append(f"{len(local)}/{len(rows)} sites had estimable local associations.")
        if local and min(local) < null < max(local):
            notes.append("Local estimates pointed in opposite directions.")
        if len(local) != len(rows):
            notes.append("Omitted local estimates limit comparisons.")
        h = d.sites.heterogeneity
        if h:
            notes.append(f"Cochran Q {h.q:.4g} on {h.df} df, p={h.p:.4g}, I² {h.i2:.1f}%.")
        else:
            notes.append("Too few sites for heterogeneity.")
        omissions = [r.omitted for r in rows if not isinstance(r.omitted, str)]
        if omissions:
            values = [v.value for v in omissions]
            notes.append(
                f"{len(values)}/{len(rows)} site omissions gave estimates from {min(values):.5g} to {max(values):.5g}."
            )
            if any((v - null) * (t.value - null) < 0 for v in values):
                notes.append("Direction reversed after site omission.")
            if any(direction(v, null) != direction(t, null) for v in omissions):
                notes.append("Interval support varied after site omission.")
        else:
            notes.append("Site omission checks unavailable.")
        if d.sites.profiles and len(plan.predictors) > 1:
            notes.append(contrasts(d.sites, bool(null)))
            notes.append("Descriptive comparisons cannot establish the cause of site differences.")
        notes.append("External prediction remains untested.")
    variants = list(d.omitted)
    if r:
        if r.shape:
            variants.extend([r.shape.lower, r.shape.upper])
            if direction(r.shape.difference, null):
                notes.append("Possible exposure curvature.")
        variants.extend(v for v in (r.alternative, r.adjusted) if v)
        if (
            not r.alternative
            or (r.controls and not r.adjusted)
            or r.skipped in ("support", "unstable")
        ):
            notes.append("Some model checks unavailable.")
    else:
        notes.append("Alternative model checks unavailable.")
    if any((s.slope - null) * (t.value - null) < 0 for s in d.scenarios if s.slope is not None):
        notes.append("Sensitivity scenario reverses direction.")
    if any(direction(v, null) != direction(t, null) for v in variants):
        notes.append("Interval support varies across fits.")
    return {
        "analysis": method,
        "label": "Primary exposure · " + measure,
        "detail": f"{measure} {t.value:.6g} (95% CI {t.low:.6g} to {t.high:.6g}), {fit.used} complete rows, {fit.missing} excluded for missing values, {scope}. "
        + ("Two-level exposure. " if t.label in plan.categorical else "Per exposure unit. ")
        + " ".join(notes),
    }


def resolve(saved):
    plan = Plan.model_validate(saved["storedPlan"])
    fit = Fit.model_validate(saved["storedFit"])
    if plan.method != "investigation":
        raise ValueError
    fit.verify(plan)
    return {
        "clinical": True,
        "kind": "stored",
        "index": 0,
        "stored": {
            "family": plan.family,
            "direction": direction(fit.terms[0], 1 if plan.family in ("logistic", "cox") else 0),
            "fingerprint": fingerprint(plan, fit),
        },
        "observation": describe(plan, fit),
    }


EXCLUDE = re.compile(
    r"\b(?:hypothetical|simulated|planned|assumed|expected|powered|protocol|unrelated|"
    r"not|no|respectively|versus|vs|decrease in|lower levels of|subdistribution|"
    r"standardized|standardised|per decrease|inverse coding)\b",
    re.I,
)


def association(terms):
    # Require a single directional clause. A paper can mention both concepts as
    # adjustment variables, with an estimate for an entirely different endpoint.
    x, y = (re.escape(normalize(t)) for t in terms)
    return re.compile(
        rf"(?<!\w){x}\s+(?:(?:was |is |were |are )?(?:independently |positively |negatively |inversely |significantly )*"
        rf"(?:associated with|linked to|related to|predicts?|predicted|increases?|increased|decreases?|decreased|reduces?|reduced)"
        rf"\s+(?:(?:a |an |the )?(?:higher |lower |greater |increased |reduced )?(?:risk|odds|hazard|levels?) of )?"
        rf"|and ){y}(?!\w)[\s,:(\[]*(?:adjusted )?$"
    )


def screen(ref, terms, sources):
    """Flag numerical leads only. Never turn a co-mention or a point into support."""
    if not ref or len(terms) != 2:
        return []
    measure = METHOD[ref["family"]][1]
    null = 0 if measure == "beta" else 1
    clause = association(terms)
    leads = []
    for n, record in enumerate(sources, 1):
        if record["kind"] != PUBMED or record.get("publicationAlerts"):
            continue
        candidates = []
        for passage in split_passages(record.get("excerpt") or ""):
            if len(passage) > 650 or EXCLUDE.search(passage):
                continue
            text = normalize(re.sub(r"\ba(OR|HR)\b", r"adjusted \1", passage))
            label = EFFECT.search(text)
            if not label or not clause.search(text[: label.start()]):
                continue
            matches = list(effects(text))
            if len(matches) != 1:
                continue
            (kind, point), ci = matches[0]
            if (
                kind != measure
                or not ci
                or ci[0] != 95
                or not ci[1] < point < ci[2]
                or (null and ci[1] <= 0)
            ):
                continue
            side = 1 if ci[1] > null else -1 if ci[2] < null else 0
            relation = "Unresolved direction"
            if side and ref["direction"]:
                relation = (
                    "Potential disagreement"
                    if side != ref["direction"]
                    else "Similar numerical direction"
                )
            candidates.append(dict(source=n, passage=passage, relation=relation))
        if len(candidates) == 1:
            leads.extend(candidates)
    return sorted(leads, key=lambda x: x["relation"] != "Potential disagreement")[:6]


def interpret(ref, directions):
    """Describe interval patterns without a test of between-study heterogeneity."""
    if not ref["direction"]:
        return "The saved interval includes the null. A published point estimate cannot resolve the direction in this sample."
    if "Potential disagreement" in directions:
        if "Similar numerical direction" in directions:
            return "Some published intervals lie on the same side of the null as the saved fit and others lie on the opposite side. Check differences in design and coding before explaining the split."
        return "At least one published interval lies on the opposite side of the null from the saved fit. Reversed coding or differing populations could produce that pattern. The comparison cannot distinguish these explanations."
    if "Similar numerical direction" in directions:
        return "At least one published interval lies on the same side of the null as the saved fit. A common direction does not establish a comparable magnitude."
    return "The published intervals shown include the null. They do not settle whether the direction differs across studies."


LIMITS = "These are numerical leads for review. Check the exposure definition, reference group, endpoint, population, units, follow-up and adjustment set before inferring agreement or disagreement."
