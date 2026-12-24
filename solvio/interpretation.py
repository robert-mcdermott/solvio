"""Narrow wording checks for proposed citation support. No inference from missing text."""

import re

from .sources import REPORTER, TRIALS
from .statistical_support import comparison_effects, normalize

INFERENCE = r"(?:demonstrates?|demonstrated|proves?|proved|shows?|showed|establish(?:es|ed)?|impl(?:y|ies|ied))"
RANKING = re.compile(
    rf"\b(?:opposite point estimates|different significance (?:levels|results)|"
    rf"(?:non[- ]?)?overlapping (?:confidence intervals|cis)) (?:alone )?{INFERENCE} "
    r"(?:a |that )?(?:conflict|difference|different effects|equivalence|superiority|contradiction)\b"
)
# Also catch inferences in uncited summaries, outside the per-source review.
OVERLAP_CLAIM = re.compile(
    r"\b(?:intervals|cis) (?:partially |substantially )?overlap"
    r"(?: and (?:their |the )?(?:designs|populations|methods) differ)?"
    r"(?:,? (?:so|thus|therefore|hence|which (?:means|shows)|meaning) "
    r"(?!(?:we )?(?:cannot|can't|should not|shouldn't|need to|must|do not|don't)\b)"
    r"(?!(?:a |the )?(?:direct |formal )?(?:test|comparison|contrast)\b)"
    r"[^.!?;\n]{0,95}\b(?:imprecision|chance|consistent|inconsistent|conflict|"
    r"contradiction|agreement|agree|equivalent|same|different|difference|compatible)\b"
    r"|,? (?:proving|confirming|establishing|demonstrating) (?:a |the )?"
    r"(?:difference|equivalence|conflict|agreement)\b)"
)
OVERLAP_WARNING = (
    "Check the comparison. Interval overlap alone cannot explain a discrepancy "
    "or establish whether effects differ. Look for a direct test of the contrast."
)


def overlap_concern(text):
    return any(
        OVERLAP_CLAIM.search(c) or (m := RANKING.search(c)) and "overlapping" in m[0]
        for c in assertions(text)
    )


MARGIN = re.compile(
    rf"\bnon[- ]?inferiority (?:alone )?{INFERENCE} (?:clinical )?(?:superiority|equivalence)\b"
)

ASSOCIATION = re.compile(
    r"\b(?:associat(?:ed with|ion between|ion with)|correlat(?:ed with|ion between|ion with)|"
    r"linked to)\b"
)
OBSERVATIONAL = re.compile(
    r"\b(?:(?:observational|cross-sectional|retrospective) (?:cohort|study|analysis)|prospective cohort)\b"
)
CAUSAL = re.compile(
    r"\b(?:causes?|caused|leads? to|led to|results? in|resulted in|prevents?|prevented|"
    r"drives?|drove|attributable to|responsible for|"
    r"(?:reduces|reduced|increases|increased|improves|improved|lowers|lowered) "
    r"(?!(?:by|at|in|over|from|during|after|among|with|and|between|to)\b)\w+|"
    r"(?:proves?|proved|establishes|established) causality)\b"
)
UNCERTAIN = re.compile(
    r"\b(?:not (?:statistically )?significant|no (?:statistically )?significant "
    r"(?:difference|change|effect|association|benefit)|non[- ]?significant|"
    r"did not (?:reach|achieve) (?:statistical )?significance)\b"
)
DEFINITIVE = re.compile(
    r"\b(?:no (?:effect|difference|change|benefit|association|impact)|"
    r"(?:was|were|are|is) (?:equivalent|identical|ineffective)|"
    r"did not (?:differ|improve|change|affect)(?! (?:statistically )?significantly)|equally effective|ruled out (?:a |any )?benefit)\b"
)
PLAN = re.compile(
    r"\b(?:will (?:assess|evaluate|measure|test|compare|investigate|examine)|"
    r"(?:aims?|plans?|designed) to (?:assess|evaluate|measure|test|compare|investigate|examine)|"
    r"(?:planned|proposed|prespecified) (?:primary )?(?:outcome|endpoint)|"
    r"(?:primary|secondary) (?:outcome|endpoint) (?:was|is|will be) (?:an? )?(?:improved|reduced|increased)|"
    r"no results (?:are|have been) (?:available|posted|reported))\b"
)
RESULT = re.compile(
    r"\b(?:fell|rose|declined|decreased|increased|improved|worsened|doubled|"
    r"(?:was|were) (?:higher|lower|effective|superior)|"
    r"(?:showed|demonstrated|found|reported) (?:a |an )?(?:benefit|reduction|improvement))\b"
)
PROTOCOL_CHANGE = re.compile(
    r"\b(?:(?:changed|switched|replaced|altered) (?:the |their |its )?(?:registered )?"
    r"primary (?:outcome|end[- ]?point)|(?:primary (?:outcome|end[- ]?point)|protocol) "
    r"(?:was |had been |has been )?(?:changed|switched|replaced|altered|amended)|"
    r"outcome switching|selective (?:outcome )?reporting|protocol violation)\b"
)
RESTRICTED = re.compile(
    r"\b(?:only (?:adults|patients|participants|children|people) (?:at|in|from|with|who)|"
    r"restricted to|limited to|confined to|single[- ](?:site|cent(?:er|re)))\b"
)
# Check contribution separately from recruitment or enrollment. A clinic can
# join a study without returning any of the follow-up surveys.
SITE = r"(?:sites?|clinics?|hospitals?|cent(?:er|re)s?)"
MATERIAL = r"(?:data|surveys?|responses?|questionnaires?|reports?|results?|forms?|records?)"
MISSING_SITE = re.compile(
    rf"\b{SITE} (?:(?:did not|failed to|could not) "
    rf"(?:respond|(?:return|submit|provide|report|contribute) (?:any )?(?:follow-up )?{MATERIAL})|"
    rf"(?:submitted|returned|provided|reported|contributed) no (?:follow-up )?{MATERIAL})\b"
)
EVERY_SITE = rf"(?:all|every|each) (?:participating |enrolled )?{SITE}"
ALL_SITES = re.compile(
    rf"\b(?:{EVERY_SITE} (?:(?:had|has|have) )?(?:responded|returned|submitted|"
    rf"provided|reported|contributed)\b(?! (?:no|zero|neither)\b)|"
    rf"{MATERIAL} (?:(?:were )?(?:collected|available|received|obtained|returned) )?"
    rf"from {EVERY_SITE}\b)"
)
EXCLUDED_SITE = re.compile(
    rf"\b{SITE} (?:was|were) (?:excluded from|missing from) (?:the )?(?:final )?analysis\b"
)
ALL_ANALYZED = re.compile(
    rf"\b{EVERY_SITE} (?:was|were) (?:analy[sz]ed|included in (?:the )?(?:final )?analysis)\b"
)
GENERALIZED = re.compile(
    r"\b(?:across (?:the (?:entire )?network|all (?:sites|centers|centres|groups))|"
    r"(?:every|all) (?:sites|centers|centres|subgroups)|regardless of (?:age|site|group))\b"
)
QUALIFIED = re.compile(
    r"\b(?:may|might|could|possibly|whether|if|hypothesiz\w*|hypothesis|"
    r"cannot|can't|does not|did not establish|do not|no evidence (?:of|that)|"
    r"insufficient evidence|unable to|not necessarily|not imply|not prove|did not prove|"
    r"not attributable to|not responsible for|not caused by|not generalizable|not (?:all|every|each)|"
    r"no proof that|no evidence for|not only|lack of evidence)\b"
)


def assertions(claim):
    """Limit hedges and negations to their own clause."""
    text = " ".join(claim.lower().replace("**", "").replace("’", "'").split())
    for clause in re.split(r"[;!?]|\.\s+|,?\s+(?:but|yet|however)\s+", text):
        if not (QUALIFIED.search(clause) or PLAN.search(clause)):
            yield clause


def site_concern(clause, passage):
    return (ALL_SITES.search(clause) and MISSING_SITE.search(passage)) or (
        ALL_ANALYZED.search(clause) and EXCLUDED_SITE.search(passage)
    )


def adjacent_site_limit(claim, quote, excerpt):
    """Only surface a complete neighboring sentence at an unambiguous quote boundary."""
    clauses = [c for c in assertions(claim) if ALL_SITES.search(c) or ALL_ANALYZED.search(c)]
    if not clauses or any(site_concern(c, quote.lower()) for c in clauses):
        return None
    before, match, after = excerpt.partition(quote)
    if not match or quote in after:
        return None
    neighbors = []
    if quote.endswith((".", "!", "?")) and after.startswith(" "):
        neighbors.append(re.split(r"(?<=[.!?]) ", after[1:], maxsplit=1)[0])
    if before.endswith((". ", "! ", "? ")):
        neighbors.append(re.split(r"(?<=[.!?]) ", before[:-1])[-1])
    for sentence in neighbors:
        if (
            len(sentence) <= 220
            and sentence.endswith((".", "!", "?"))
            and any(site_concern(c, sentence.lower()) for c in clauses)
        ):
            return sentence
    return None


def design_checks(claim, parts):
    """Check changes of estimand against the whole selection from one publication."""
    evidence = normalize(" ".join(parts))
    issues = []
    for clause in assertions(claim):
        if (
            any(
                name in ("hazard ratio", "odds ratio")
                for (name, _), _ in comparison_effects(evidence)
            )
            and re.search(r"\b(?:absolute risk|risk difference|percentage points?)\b", clause)
            and not re.search(r"\b(?:absolute risk|risk difference|percentage points?)\b", evidence)
            and re.search(r"\d", clause)
        ):
            issues.append(
                "Check the effect scale. A ratio alone cannot establish an absolute risk difference."
            )
        if (
            re.search(r"\bcross[- ]sectional\b", evidence)
            and re.search(
                r"\b(?:within[- ](?:participant|patient|person) (?:change|decline|increase)|(?:rose|fell|increased|decreased) over time)\b",
                clause,
            )
            and not re.search(
                r"\b(?:longitudinal|repeated measures|follow[- ]up|over time|within[- ](?:person|participant|patient))\b",
                evidence,
            )
        ):
            issues.append(
                "Check the time contrast. A cross-sectional difference cannot establish individual change."
            )
        if (
            re.search(
                r"\b(?:multicent(?:er|re)|multi[- ]site|pooled across (?:sites|centers))\b",
                evidence,
            )
            and re.search(
                r"\b(?:replicated|consistent|observed|confirmed|validated) (?:in|at|across) (?:every|all|each) (?:sites?|centers?|centres?|institutions?)\b",
                clause,
            )
            and not re.search(
                r"\b(?:site[- ]specific|cent(?:er|re)[- ]specific|each site|every site|all sites|each cent(?:er|re)|all cent(?:er|re)s)\b",
                evidence,
            )
        ):
            issues.append(
                "Check replication. A pooled multicenter estimate does not show the effect at every site."
            )
        if (
            re.search(r"\btime to (?:the )?first\b", evidence)
            and re.search(
                r"\b(?:recurrent[- ]event rate|rate of recurrent (?:events|infections|admissions)|total number of (?:events|infections|admissions))\b",
                clause,
            )
            and not re.search(
                r"\b(?:recurrent|total number|all events|multiple events)\b", evidence
            )
        ):
            issues.append(
                "Check the endpoint. Time to first event cannot establish the burden of recurrent events."
            )
    return list(dict.fromkeys(issues))


def interpretation_checks(claim, quote, kind):
    """Ask for human review of explicit changes in interpretation, never assign conflict."""
    passage = " ".join(quote.lower().split())
    findings = []
    association = ASSOCIATION.search(passage) or OBSERVATIONAL.search(passage)
    uncertain = UNCERTAIN.search(passage)
    planned = PLAN.search(passage) and not RESULT.search(passage)
    restricted = RESTRICTED.search(passage) and not GENERALIZED.search(passage)

    for clause in assertions(claim):
        if RANKING.search(clause) or OVERLAP_CLAIM.search(clause):
            findings.append(
                "Check the comparison. Point estimates, significance labels and interval "
                "overlap alone cannot establish a difference or equivalence between treatments."
            )
        if MARGIN.search(clause):
            findings.append(
                "Check the trial margin. Noninferiority alone cannot establish superiority "
                "or equivalence."
            )
        # “All-cause mortality” names an endpoint, even in a noncausal comparison.
        assertion = re.sub(
            r"\ball[-‐‑ ]cause(?= (?:mortality|deaths?|hospitali[sz]ations?|readmissions?)\b)",
            "all",
            clause,
        )
        causal = CAUSAL.search(assertion) and not ASSOCIATION.search(clause)
        categorical = DEFINITIVE.search(clause) and not UNCERTAIN.search(clause)
        if PROTOCOL_CHANGE.search(clause) and (
            kind == TRIALS or not PROTOCOL_CHANGE.search(passage)
        ):
            findings.append(
                "Check the protocol history. A difference between a saved registration and "
                "a report alone cannot establish a change or selective reporting."
            )
        if site_concern(clause, passage):
            findings.append(
                "Check site coverage. The passage mentions missing contributions or exclusions. "
                "Did every site contribute to this result?"
            )
        elif restricted and GENERALIZED.search(clause):
            findings.append(
                "Check the population. The passage describes a restricted group or setting. "
                "Which sites or subgroups contributed data?"
            )
        if association and causal:
            findings.append(
                "Check causality. The passage describes an association or observational design. "
                "What evidence supports a causal interpretation?"
            )
        if uncertain and categorical:
            findings.append(
                "Check uncertainty. The passage reports a nonsignificant result. "
                "Review the interval and study design before claiming no effect or equivalence."
            )
        if not (causal or categorical or RESULT.search(clause)):
            continue
        if kind == TRIALS:
            findings.append(
                "Check for results. Solvio retrieved the trial description and planned endpoints. "
                "Find a results report before citing an observed effect."
            )
        elif kind == REPORTER:
            findings.append(
                "Check for results. This funding record describes project aims. "
                "Inspect a linked publication for the observed effect."
            )
        elif planned:
            findings.append(
                "Check for results. The passage describes a planned assessment. "
                "Locate the measured outcome before reporting a finding."
            )
    if interval_warning(claim):
        findings.append(
            "Check the reported bounds. The description of the null value disagrees with "
            "the printed ratio interval."
        )
    return list(dict.fromkeys(findings))


def interval_warning(claim):
    """Review an explicit interpretation of exactly one ratio, including rounding to 1."""
    text = normalize(claim)
    measures = list(comparison_effects(text))
    if len(measures) != 1:
        return False
    (name, point), bounds = measures[0]
    if name not in {"hazard ratio", "risk ratio", "odds ratio"} or not bounds:
        return False
    _, low, high = bounds
    if not 0 < low < point < high:
        return False
    for clause in assertions(text):
        for match in re.finditer(
            r"\b(includes?|excludes?|cross(?:es)?|spans?) (?:the )?(?:null(?: value)?|1(?:\.0+)?(?=$|[),;:\]]|\.(?!\d)| \[))\b",
            clause,
        ):
            verb = match[1]
            if verb.startswith("excl"):
                wrong = low <= 1 <= high
            elif verb.startswith("incl"):
                wrong = not low <= 1 <= high
            else:
                wrong = not low < 1 < high
            if wrong:
                return True
    return False
