"""Narrow wording checks for proposed citation support. No inference from missing text."""

import re

from .sources import REPORTER, TRIALS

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
RESTRICTED = re.compile(
    r"\b(?:only (?:adults|patients|participants|children|people) (?:at|in|from|with|who)|"
    r"restricted to|limited to|confined to|single[- ](?:site|cent(?:er|re)))\b"
)
GENERALIZED = re.compile(
    r"\b(?:across (?:the (?:entire )?network|all (?:sites|centers|centres|groups))|"
    r"(?:every|all) (?:sites|centers|centres|subgroups)|regardless of (?:age|site|group))\b"
)
QUALIFIED = re.compile(
    r"\b(?:may|might|could|possibly|whether|if|hypothesiz\w*|hypothesis|"
    r"cannot|can't|does not|did not establish|do not|no evidence (?:of|that)|"
    r"insufficient evidence|unable to|not necessarily|not imply|not prove|did not prove|"
    r"not attributable to|not responsible for|not caused by|not generalizable|not all|"
    r"no proof that|no evidence for|not only|lack of evidence)\b"
)


def interpretation_checks(claim, quote, kind):
    """Ask for human review of explicit changes in interpretation, never assign conflict."""
    text = " ".join(claim.lower().replace("**", "").replace("’", "'").split())
    passage = " ".join(quote.lower().split())
    findings = []
    association = ASSOCIATION.search(passage) or OBSERVATIONAL.search(passage)
    uncertain = UNCERTAIN.search(passage)
    planned = PLAN.search(passage) and not RESULT.search(passage)
    restricted = RESTRICTED.search(passage) and not GENERALIZED.search(passage)

    # Limit hedges and negations to their own clause.
    for clause in re.split(r"[;!?]|\.\s+|,?\s+(?:but|yet|however)\s+", text):
        if QUALIFIED.search(clause) or PLAN.search(clause):
            continue
        causal = CAUSAL.search(clause) and not ASSOCIATION.search(clause)
        categorical = DEFINITIVE.search(clause) and not UNCERTAIN.search(clause)
        if restricted and GENERALIZED.search(clause):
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
    return list(dict.fromkeys(findings))
