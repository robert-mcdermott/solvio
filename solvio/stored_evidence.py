"""Link aggregate model results to literature without forming searches from private data."""

import hashlib
import json
import re

from .library_contract import Fit, Plan
from .sources import PUBMED
from .statistical_support import EFFECT, effects, normalize
from .study_passages import split_passages

METHOD = {
    None: ("Linear regression", "beta"),
    "repeated": ("Participant-clustered linear regression", "beta"),
    "logistic": ("Logistic regression", "odds ratio"),
    "cox": ("Cox regression", "hazard ratio"),
}


def screening_question(terms, question):
    """Give screeners the approved roles, withholding the fit to avoid anchoring."""
    exposure, outcome = terms[:2]
    return (
        f"Does exposure to or variation in {exposure} predict or relate to the outcome {outcome}? "
        f"Exposure: {exposure}. Outcome: {outcome}. "
        "Require an observed result for that relationship to mark a study direct. "
        "If both are predictors of a third outcome, or if the predictor and outcome "
        "are reversed, use context unless the requested relationship is separately reported. "
        "Seek contrary and null evidence. Researcher's request: " + question
    )


def fingerprint(plan, fit):
    return hashlib.sha256(
        json.dumps([plan.model_dump(), fit.model_dump()], sort_keys=True).encode()
    ).hexdigest()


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
