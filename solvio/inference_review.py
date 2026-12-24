"""Review a synthesis separately from whether individual numbers were transcribed."""

import re

from . import abstract_batches, claim_audit, estimate_recovery, grouped_estimates, interpretation
from .statistical_support import normalize

# Applied only to new investigation audits. Historical reports replay their own checks.
VERSION = 1
PRECISION = (
    "Check the contrast. Separate confidence intervals cannot explain a difference by themselves."
)
PREDICTION = "Check the denominator. Sensitivity and specificity alone do not give the probability of disease after a test."
DIRECTION = "Check the opening claim. A ratio interval including 1 leaves the direction of the effect uncertain."

GENERAL = """
Check the opening answer against the decisive endpoint before writing it. A ratio
whose interval spans 1 has an uncertain direction. Describe a lower or higher
point estimate as an estimate, never lead with an established reduction or increase.
Give each requested estimate its own cited sentence. Treat separate intervals
and significance labels as insufficient to explain discrepancies, establish a
change over time or rank effects. Look for a direct contrast. Do not invent
explanations for differences or fill gaps by speculating about study intent."""
DIAGNOSTIC = """
Check the conditioning direction. Sensitivity concerns people with the target
condition. Specificity concerns people without it. Neither alone tells a person
their chance of disease after a test. For a question about ruling disease in or
out, distinguish missed cases from risk after testing and explain the relevance
of prevalence or a predictive value in the intended population. Keep target
lesions and negative reference groups separate. Never assume a screening
prevalence from selected case counts. Check that sensitivity, specificity and
prevalence all use the same target condition before relating them to a
post-test probability. Never substitute prevalence of a broader category."""
TRIAL = """
Judge each component separately from the composite. Say explicitly when
the data do not establish a component benefit. For safety, state the residual
uncertainty. A nonsignificant comparison cannot demonstrate equal safety."""
OBSERVATIONAL = """
For observational evidence, report the observed association directly. Explain
why an adjusted association cannot by itself demonstrate the effect of changing
an exposure. Keep reference groups, time periods and exposure definitions distinct."""


def guidance(question, sources):
    if abstract_batches.diagnostic_question(question):
        return GENERAL + DIAGNOSTIC
    labels = " ".join(
        " ".join((s.get("type") or "", s.get("title") or "", (s.get("excerpt") or "")[:360]))
        for s in sources
    )
    trial = re.search(
        r"\b(?:randomi[sz]ed|composite|adverse events?)\b", question + " " + labels, re.I
    )
    cohort = re.search(
        r"\b(?:cohorts?|observational|case[- ]control|prospective associations)\b", labels, re.I
    )
    return GENERAL + (TRIAL if trial else "") + (OBSERVATIONAL if cohort else "")


SEPARATION = re.compile(
    r"\b(?:intervals?|cis?)\b[^.!?\n]{0,100}\b(?:below|above|separate|apart|overlap|disjoint)\b"
    r"[^.!?\n]{0,45}\b(?:so|thus|therefore|proves?|shows?|rules? out)\b"
    r"(?![^.!?\n]{0,60}\b(?:cannot|can't|should not|do not|does not prove|not necessarily|no evidence|not significant)\b)"
    r"[^.!?\n]{0,60}\b(?:imprecision|chance|significant|superiority|different effects)\b",
    re.I,
)
INVERTED = re.compile(
    r"\b(?:sensitivity|specificity)\b[^.!?\n]{0,48}\b(?:means|equals|gives|is)\b"
    r"(?! not\b)[^.!?\n]{0,25}\b(?:positive predictive value|negative predictive value|ppv|npv|"
    r"(?:chance|probability|risk) of (?:having |being )?\w+ (?:after|given|with) a (?:positive|negative))\b"
)


RULE_OUT = re.compile(
    r"\b(?:negative (?:test|result)|rule (?:it |them )?out|reliably exclude)\b", re.I
)
CONDITIONING = re.compile(
    r"\b(?:prevalence|pre[- ]?test|post[- ]?test|predictive values?|npv|ppv|baseline risk|"
    r"(?:risk|probability|chance) (?:after|given|following))\b",
    re.I,
)


def ambiguous_lead(lines):
    """Flag only an unqualified opening linked to one endpoint and one reported interval."""
    if not lines:
        return False
    lead = lines[0].lower().replace("**", "")
    # An imprecision caveat after 'but' does not qualify a definitive first clause.
    clause = re.split(r"[,;.]|\bbut\b", re.sub(r"^(?:yes|no),\s*", "", lead), maxsplit=1)[0]
    match = re.fullmatch(
        r"(?:the )?([a-z-]+(?: [a-z-]+){0,4}) (?:was|were) (?:lower|higher|reduced|increased)(?: .*)?",
        clause,
    )
    if not match or re.search(
        r"\b(?:point|estimate|observed|numerically|possibly|estimated|apparent|rates?|counts?)\b",
        clause,
    ):
        return False
    terms = set(re.findall("[a-z]+", match[1])) - {"of", "the", "from", "in", "for", "a", "and"}
    if not terms:
        return False
    estimates = []
    for line in lines[1:]:
        if not claim_audit.CITATION.search(line) or not terms <= set(
            re.findall("[a-z]+", line.lower())
        ):
            continue
        effect = estimate_recovery.interval(line, trial=True)
        if effect and effect[0][0] in {"hazard ratio", "odds ratio", "risk ratio"}:
            estimates.append((line, effect))
    if len(estimates) == 1:
        line, effect = estimates[0]
        if effect[1][1] <= 1 <= effect[1][2]:
            return line, effect
    return None


def component_label(line, effect, evidence):
    normalized = normalize(evidence)
    if grouped_estimates.component_effect(normalize(line), normalized) != effect:
        return None
    labels = [k for k, v in grouped_estimates.component_series(normalized).items() if v == effect]
    return labels[0] if len(labels) == 1 else None


def notices(turn):
    """Keep unresolved inferences visible without publishing a rejected rewrite."""
    messages = concerns(turn.answer)
    if (
        DIRECTION not in messages
        or len(turn.sources) != 1
        or turn.sources[0].get("publicationAlerts")
    ):
        return messages
    line, effect = ambiguous_lead(
        [s.strip() for s in claim_audit.prose_lines(turn.answer) if s.strip()]
    )
    reading = turn.plan.get("secondReading") or {}
    for row in turn.review or []:
        if row["verdict"] != "support" or row["claim"] != line or row["source"] != 1:
            continue
        evidence = row.get("quote")
        if (
            not evidence
            or evidence not in turn.sources[0].get("excerpt", "")
            or not any(
                p["source"] == 1 and p["result"] and p["text"] == evidence
                for p in reading.get("passages", [])
            )
        ):
            continue
        if label := component_label(line, effect, evidence):
            (kind, point), (level, low, high) = effect
            messages[messages.index(DIRECTION)] = (
                f"Check the opening claim against source 1. For {label}, the {kind} was {point} "
                f"({level}% CI {low} to {high}). The interval includes 1, so the direction is uncertain."
            )
            break
    return messages


def concerns(answer):
    lines = [s.strip() for s in claim_audit.prose_lines(answer) if s.strip()]
    prose = "\n".join(lines)
    issues = []
    if interpretation.overlap_concern(prose):
        issues.append(interpretation.OVERLAP_WARNING)
    elif SEPARATION.search(prose):
        issues.append(PRECISION)
    # Missing context warrants a check, even when a low sensitivity is correctly quoted.
    if any(INVERTED.search(c) for c in interpretation.assertions(prose)) or (
        RULE_OUT.search(prose)
        and re.search(r"\bsensitivity\b", prose, re.I)
        and not CONDITIONING.search(prose)
    ):
        issues.append(PREDICTION)
    if ambiguous_lead(lines):
        issues.append(DIRECTION)
    return issues
