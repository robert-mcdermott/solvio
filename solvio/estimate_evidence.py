"""Compare one saved statistical estimand with source-bound PubMed intervals."""

import hashlib
import json
import math
import re

from . import stored_evidence
from . import study_comparability as studies
from .correlation import verified_coefficients
from .publications import conflicting_ids, doi, pmid
from .replication_evidence import withheld
from .sources import PUBMED
from .statistical_support import INTERVAL, VALUE, normalize
from .study_comparison import overlap_keys
from .study_passages import split_passages

METHODS = {
    "beta": "linear regression",
    "odds ratio": "logistic regression",
    "hazard ratio": "proportional hazards",
    "Pearson r": "Pearson correlation",
    "Spearman rho": "Spearman correlation",
    "mean difference": "mean difference",
}
DESIGNS = (
    "prospective cohort",
    "randomized trial",
    "case control",
    "longitudinal",
    "cross sectional",
)
TOPICS = (
    *METHODS.values(),
    *DESIGNS,
    "reported association",
    "reported intervals",
    "meta analysis",
    "sensitivity analysis",
    "confounding",
    "subgroup analysis",
)
OPPOSITE = "Opposite interval directions"
SAME = "Same interval direction"
UNCLEAR = "Direction unresolved"
DIFFERENT = "Check definitions"
RATIOS = ("odds ratio", "hazard ratio")
PH_REVIEW = "Review the proportional hazards assumption."


def concept(label):
    return " ".join(re.sub(r" \([^()]* vs [^()]*\)$", "", label).replace("_", " ").split())


def explicit(question, terms):
    """Data-derived labels require a preview unless the user supplied both in chat."""
    return all(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", question, re.I) for t in terms)


def summary(measure, estimate, bounds):
    # Rounding a bound onto its null would contradict the interval classification.
    null = 1 if measure in RATIOS else 0

    def fmt(v):
        return repr(v) if float(f"{v:.5g}") == null and v != null else f"{v:.5g}"

    return f"{measure} {fmt(estimate)}" + (
        f" (95% CI {fmt(bounds[0])} to {fmt(bounds[1])})" if bounds else ""
    )


def resolve(saved, index, *, question=""):
    from .chat_figures import GroupedFigure, RegressionFigure, Scatter, Survival

    raw = saved.get("figure") or {}
    kind = raw.get("kind")
    factors = []
    contrast = ""
    notes = []
    groups = []
    bounds = None
    check_coding = False
    if index and (kind != "scatter" or index != 1):
        raise ValueError
    if saved.get("storedFit"):
        from .library_contract import Fit, Plan

        plan = Plan.model_validate(saved["storedPlan"])
        fit = Fit.model_validate(saved["storedFit"])
        fit.verify(plan)
        if plan.method != "investigation" or index:
            raise ValueError
        method, measure = stored_evidence.METHOD[plan.family]
        x, y = plan.predictors[0], plan.event or plan.field
        check_coding = any(code.field == x for code in fit.investigation.coding)
        factors = list(plan.predictors[1:])
        for code in fit.investigation.coding:
            if code.field == x:
                contrast = f"{code.comparison} vs {code.reference}"
        if fit.investigation.updated:
            notes.append(
                "The exposure changes during follow-up. Verify the risk windows and timing of measurements."
            )
            check_coding = True
        t = fit.terms[0]
        estimate, bounds, n = t.value, [t.low, t.high], fit.used
        notes.append(stored_evidence.DESIGN[plan.family])
        if plan.family == "repeated":
            notes.append(
                f"{fit.investigation.diagnostics.participants} participants contributed repeated observations."
            )
        if plan.family == "cox" and (
            fit.investigation.diagnostics.ph is None or fit.investigation.diagnostics.ph < 0.05
        ):
            notes.append(PH_REVIEW)
        raw = [saved["storedPlan"], saved["storedFit"]]
    elif kind == "regression":
        fig = RegressionFigure.model_validate(raw)
        x, y, n = fig.exposure, fig.outcome, fig.n
        factors = studies.regression_factors(fig)
        if " vs " in x:
            contrast = x
        t = fig.intervals[0]
        estimate, bounds = t.estimate, [t.lower, t.upper]
        measure = "odds ratio" if fig.odds else "beta"
        method = METHODS[measure]
        if fig.pool:
            notes.append("The saved fit uses pooled estimates after imputation.")
        if fig.odds:
            check_coding = fig.odds.eventIndex == 0
            notes.append(
                f"{fig.odds.events} events. Verify event coding and the exposure reference before comparing odds."
            )
        if (
            len(fig.intervals) > 1
            and fig.intervals[1].label == "Unadjusted"
            and t.label == "Adjusted"
        ):
            crude = fig.intervals[1]
            notes.append(
                f"The unadjusted estimate was {crude.estimate:.5g} on the same rows. Check whether published models control for the same factors."
            )
    elif kind == "mixed":
        from .mixed import MixedFigure

        fig = MixedFigure.model_validate(raw)
        if len(fig.arms) != 1:
            raise ValueError
        x, y, n = fig.time, fig.outcome, fig.arms[0].n
        if unit := re.fullmatch(r"(?:.+ \()?(day|week|month|year)s?\)?", x, re.I):
            x = unit[1].lower()
        _, change, variance = fig.contrast()
        span = fig.times[-1] - fig.times[0]
        half = 1.959963984540054 * math.sqrt(variance)
        estimate, bounds = change / span, [(change - half) / span, (change + half) / span]
        method, measure = "Linear random-intercept model", "beta"
        notes.append(
            f"Change per time unit over {span:.5g} time units. "
            "Counted participants once. Check visit schedules, follow-up and missing visits."
        )
    elif kind == "survival":
        fig = Survival.model_validate(raw)
        if fig.competing or not fig.hazards or fig.hazards[0].model != "cox":
            raise ValueError
        h = fig.hazards[0]
        factors = [a.name for a in h.terms[1:]]
        t = h.terms[0]
        x, y, n = t.name, fig.endpoint, sum(c.n for c in fig.curves)
        estimate, bounds = t.hr, [t.lower, t.upper]
        method, measure = "Cox regression", "hazard ratio"
        notes.append(
            "Check time origin, censoring and the exposure reference. Absolute risks and subdistribution hazards answer different questions."
        )
        if not h.ph or any(v is None or v.p < 0.05 for v in h.ph):
            notes.append("Review the proportional hazards assumption.")
    elif kind == "grouped":
        fig = GroupedFigure.model_validate(raw)
        if not (w := fig.welch):
            raise ValueError
        g = [row for row in fig.groups if row.value is not None]
        x, y, n = fig.groupBy, fig.measure, sum(row.observed for row in g)
        groups = [g[1].value, g[0].value]
        contrast = " minus ".join(groups)
        estimate, bounds = w.means[1] - w.means[0], [w.lower, w.upper]
        method, measure = "Welch comparison", "mean difference"
        notes.append(
            "The saved difference subtracts the first group from the second. Compare only the same ordering and units."
        )
    elif kind == "scatter":
        fig = Scatter.model_validate(raw)
        rows = saved["chart"]["rows"]
        if [r["label"] for r in rows] != ["Pearson r", "Spearman ρ"]:
            raise ValueError
        estimate = verified_coefficients(fig.pairs, [r["value"] for r in rows])[index]
        x, y, n = fig.x, fig.y, len(fig.pairs)
        measure = ["Pearson r", "Spearman rho"][index]
        method = METHODS[measure]
        if not index and n > 3 and abs(estimate) < 1:
            bounds = [
                math.tanh(math.atanh(estimate) + v / math.sqrt(n - 3))
                for v in (-1.95996398454, 1.95996398454)
            ]
            notes.append(
                "Approximate Fisher z interval assuming independent pairs and bivariate normality. Check for clustering and influential points."
            )
        else:
            notes.append(
                "No local interval is available. Point estimates alone cannot establish opposite interval directions."
            )
    else:
        raise ValueError
    terms = [concept(x), concept(y)]
    if not all(terms) or (bounds and measure in RATIOS and bounds[0] <= 0):
        raise ValueError
    detail = summary(measure, estimate, bounds) + f" · n = {n}."
    return dict(
        kind="quantitative",
        index=index,
        observation=dict(analysis=method, label=measure, detail=detail),
        quantitative=dict(
            version=1,
            **({"longitudinal": True} if kind == "mixed" else {}),
            studyProfile=studies.profile(terms, factors, question, contrast),
            terms=terms,
            measure=measure,
            estimate=estimate,
            bounds=bounds,
            groups=groups,
            notes=notes,
            coding=check_coding or any(" vs " in s.lower() for s in (x, y)),
            checkContrast=check_coding
            or any(
                " vs " in s.lower()
                and not re.search(r"\((?:yes vs no|1 vs 0|true vs false)\)$", s, re.I)
                for s in (x, y)
            ),
            digest=hashlib.sha256(
                json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
        ),
    )


# Preserve separate scales, including rank vs product-moment correlation.
LABEL = re.compile(
    r"(?<!\w)(?P<label>hazard ratio|odds ratio|risk ratio|relative risk|rr|hr|beta|β|mean difference|md|"
    r"pearson(?:'s)?(?: correlation(?: coefficient)?)?(?: r)?|spearman(?:'s)?(?: rank)?(?: correlation(?: coefficient)?)?(?: rho| ρ)?|r|ρ)"
    r"\b(?: was| of)?\s*[,=:]?\s*(?P<value>" + VALUE + r")"
)
SCALE = {
    "hr": "hazard ratio",
    "β": "beta",
    "md": "mean difference",
    "r": "Pearson r",
    "ρ": "Spearman rho",
}
EXCLUDE = re.compile(
    r"\b(?:protocol|hypothetical|anticipated|simulated|assumed|powered|respectively|standardized|standardised|subdistribution|cause.specific|per decrease|inverse coding|per doubling|partial correlation|sample size calculation|expected|planned|would|could|might|will)\b",
    re.I,
)


def interval(sentence, terms=()):
    if (
        not 22 <= len(sentence) <= 650
        or EXCLUDE.search(sentence)
        or re.search(r"\[\d+\]|\{\{|\]\(|https?://", sentence)
    ):
        return
    text = normalize(re.sub(r"\ba(OR|HR)\b", r"adjusted \1", sentence.replace("’", "'")))
    text = re.sub(
        r"\b(odds ratio|hazard ratio|risk ratio|confidence interval)\s*[(\[](?:or|hr|rr|ci)[)\]]",
        r"\1",
        text,
    )
    text = re.sub(r"(?<=\d)(?:;| and)\s*(?=95\s*%)", ", ", text)
    text = re.sub(r"\bci \(confidence interval\)", "ci", text)
    if len(terms) == 2:
        x, y = (re.escape(normalize(t)) for t in terms)
        # “OR of Y associated with X was ...” places the label before both
        # concepts. Bind only that exact order, keeping the verbatim passage.
        text = re.sub(
            rf"\b(odds ratio|hazard ratio|relative risk|risk ratio|or|hr|rr) (?:of|for) ({y}) associated with ({x}) was (?=[.\d])",
            lambda m: (
                f"{m[3]} was associated with {m[2]} ({'odds ratio' if m[1] == 'or' else m[1]} "
            ),
            text,
        )
    labels = list(LABEL.finditer(text))
    if len(labels) != 1:
        return
    m = labels[0]
    ci = INTERVAL.match(text, m.end())
    if not ci or float(ci[1]) != 95 or len(list(INTERVAL.finditer(text))) != 1:
        return
    if re.match(r",\d", text[ci.end() :]):
        return  # Do not truncate a thousands separator or a decimal comma.
    value, lo, hi = map(float, (m["value"], ci[2], ci[3]))
    if not all(map(math.isfinite, [value, lo, hi])) or not lo < value < hi:
        return
    name = m["label"]
    measure = (
        "Pearson r"
        if name.startswith("pearson")
        else "Spearman rho"
        if name.startswith("spearman")
        else SCALE.get(name, name)
    )
    if measure in (*RATIOS, "rr", "relative risk", "risk ratio") and lo <= 0:
        return
    if measure in ("Pearson r", "Spearman rho") and (lo < -1 or hi > 1):
        return
    prefix = text[: m.start()].strip()
    if name == "r" and not re.search(r"\bpearson", prefix):
        measure = "unspecified r"
    return dict(measure=measure, estimate=value, bounds=[lo, hi], passage=sentence), prefix


def extract(sentence, terms, *, profile=False):
    parsed = interval(sentence, terms)
    if not parsed or not terms or len(terms) != 2:
        return
    entry, prefix = parsed
    x, y = (re.escape(normalize(t)) for t in terms)
    if profile:
        # Ignore explicit unit annotations for matching only. Keep them in the quote
        # and check their scale separately before using the interval direction.
        prefix = re.sub(rf"(?<!\w)({x}|{y})\s*\({studies.SCALE}\)", r"\1", prefix, flags=re.I)
    # A pair of adjustment variables is not a reported association.
    if re.search(
        r"\b(?:adjust(?:ing|ed)? for|controlled for|including|covariates?)(?: [\w-]+){0,3} "
        + x
        + r" (?:and|or|with) "
        + y
        + r"\b",
        prefix,
    ):
        return
    intro = rf"(?<!\w){x}\s+(?:(?:was|is|were|are|remained) )?(?:(?:also|not|independently|negatively|positively|significantly|inversely) )*"
    relation = r"(?:associated with|correlated with|linked to|predicted|predicts|increased|reduced|decreased|lowered|was related to|related to)"
    risk = r"(?:(?:a |an |the )?(?:higher |lower |greater |elevated |increased |reduced )?(?:risk|odds|hazard|levels?) of )?"
    outcome = rf"{y}(?!\w)"
    tail = r"[\s,:(\[]*(?:adjusted|unadjusted|multivariable)?\s*$"
    end = outcome + tail
    direct = re.search(intro + relation + " " + risk + end, prefix)
    paired = re.search(
        rf"\b(?:association|relationship|correlation|difference) (?:of|between) {x} (?:with|and) "
        + end,
        prefix,
    )
    qualified = bool(
        re.search(
            r"\b(?:disappeared|attenuated|no longer|lost significance|subgroup|only among|except|reversed)\b",
            sentence,
            re.I,
        )
    )
    trend = re.search(
        rf"(?<!\w)(?:change in {y}|{y} (?:changed|change|slope)) per {x}" + tail, prefix
    )
    if not direct and not paired and not trend:
        # A subtype, subgroup or modified outcome can be displayed for review only.
        modifier = r"(?:(?:reduction|increase) in )?(?:(?:a |an |the )?(?:increased |reduced |higher |lower )?(?:lifetime )?prevalence of )?(?:(?!(?:or|and|but|after|with|for|without|in|among)\b)[\w-]+ ){0,4}"
        suffix = r"(?: (?:risk|incidence|development|prevalence))?(?: (?:among|in) [\w-]+(?: [\w-]+){0,5})?"
        held_end = outcome + suffix + tail
        if not re.search(
            intro + "(?:" + relation + "|a risk factor for) " + risk + modifier + held_end, prefix
        ):
            return
        qualified = True
    if re.search(
        r"(?:non[- ]|never[- ]|no |without |low |high |central |abdominal |severe |passive |former |absence of |lack of )"
        + x
        + r"\b",
        prefix,
    ):
        qualified = True
    return dict(entry, qualified=qualified, **({"trend": True} if trend else {}))


GROUP_SCOPE = re.compile(
    r"\b(?:subgroups?|stratified|strata|males?|females?|men|women|children|adults|smokers|patients aged|younger|older)\b",
    re.I,
)


def side(bounds, null):
    return 1 if bounds and bounds[0] > null else -1 if bounds and bounds[1] < null else 0


def eligible(sources, excluded):
    bad_doi, blocked = conflicting_ids(sources)
    blocked.update(excluded)
    blocked.update(pmid(r) for r in sources if r.get("publicationAlerts"))
    withheld_text = {r.get("excerpt") for r in sources if pmid(r) in blocked or doi(r) in bad_doi}
    for n, row in enumerate(sources, 1):
        if (
            row.get("excerpt") in withheld_text
            or row["kind"] != PUBMED
            or not pmid(row)
            or pmid(row) in blocked
            or doi(row) in bad_doi
        ):
            continue
        yield n, row


def contrast_warning(text, measure):
    """Explain why a compound result cannot supply a single sensitivity target."""
    if measure != "hazard ratio":
        return
    s = normalize(text)
    if re.search(r"\bpre[- ]?morbid\b", s) and re.search(r"\bpost[- ]?morbid\b", s):
        return "Check exposure timing before and after disease onset. A baseline measurement cannot stand in for both."
    if re.search(
        r"\b(?:competing risks?|time[- ]varying|time[- ]dependent|subdistribution|cause[- ]specific)\b",
        s,
    ):
        return "Check the risk set, event definition and exposure timing before comparing a fixed Cox coefficient."
    if (
        re.search(r"\b(?:hr|hrs|hazard ratios?)\b", s)
        and len(re.findall(r"\d+[.·]\d+\s*[-–]\s*\d+[.·]\d+", s)) >= 2
    ):
        if re.search(r"\b(?:overweight|obesity|bmi|quartiles?|tertiles?|quintiles?)\b", s):
            return "Several intervals and exposure categories appear together. Match the category boundaries and reference group first."
        return "Several intervals appear together. Verify the endpoint and model for each estimate."


def compare(ref, terms, sources, excluded, *, check_scope=True):
    fit = ref["quantitative"]
    null = 1 if fit["measure"] in RATIOS else 0
    direction = side(fit["bounds"], null)
    profile = fit.get("studyProfile")
    aligned = [normalize(t) for t in terms] == [normalize(t) for t in fit["terms"]]
    if profile and not aligned:
        aligned = [normalize(t) for t in terms] == [
            normalize(studies.without_unit(t)) for t in fit["terms"]
        ]
    matches = []
    for n, row in eligible(sources, excluded):
        hits = [
            v
            for s in split_passages(row.get("excerpt") or "", comparisons=True)
            if (v := extract(s, terms, profile=bool(profile)))
        ]
        if len(hits) != 1:
            continue
        v = hits[0]
        other = side(v["bounds"], null)
        text = normalize(v["passage"])
        mismatch = None
        if v["measure"] != fit["measure"]:
            mismatch = "The measures differ."
        elif warning := contrast_warning(v["passage"], fit["measure"]):
            v["contrastWarning"] = True
            mismatch = warning
        elif bool(fit.get("longitudinal")) != bool(v.get("trend")):
            mismatch = "A change over time requires an explicit slope per matching time unit."
        elif other and (
            re.search(
                r"\b(?:not (?:significantly )?(?:associated|linked|correlated)|no (?:significant )?(?:association|correlation|difference)|non[- ]?significant)\b",
                text,
            )
            or other > 0
            and re.search(
                r"\b(?:inversely|negatively|reduced|decreased|lowered|lower risk)\b", text
            )
            or other < 0
            and re.search(r"\b(?:positively|increased|higher risk)\b", text)
        ):
            v["inconsistent"] = True
            mismatch = (
                "The wording and interval may describe different findings. Check the full study."
            )
        elif fit.get("checkContrast"):
            mismatch = "Confirm the saved event and category order before comparing."
        elif check_scope and GROUP_SCOPE.search(v["passage"]):
            mismatch = "Check the reported population. A subgroup estimate cannot stand in for the overall result."
        elif v["qualified"]:
            mismatch = (
                "Check the exposure, endpoint, subgroup and model qualifications in this passage."
            )
        elif not aligned:
            mismatch = "Verify that the public terms represent the saved variables."
        elif fit["groups"]:
            a, b = (re.escape(normalize(t)) for t in fit["groups"])
            if not re.search(rf"(?<!\w){a} (?:vs\.?|versus|minus) {b}(?!\w)", text):
                mismatch = "The order of the two groups is unconfirmed."
        elif re.search(
            r"\b(?:vs|versus|compared (?:with|to)|per (?:sd|standard deviation))\b", text
        ):
            mismatch = "Check the exposure contrast and scale."
        # Preserve the signed v1 finding payload. Keep numerical contrasts available
        # for exploration while withholding directional conclusions about a constant HR.
        if not mismatch and fit["measure"] == "hazard ratio" and PH_REVIEW in fit.get("notes", []):
            mismatch = "The saved proportional hazards checks were flagged or unavailable. Review time dependence before interpreting a single ratio."
        if profile:
            checks = v["checks"] = studies.assess(profile, terms, v, row.get("excerpt", ""))
            v["adjustment"] = checks["adjustment"]
            if checks["holds"] and not mismatch:
                mismatch = (
                    "Resolve differences in "
                    + ", ".join(checks["holds"])
                    + " before comparing directions."
                )
        relation = (
            DIFFERENT
            if mismatch
            else UNCLEAR
            if not direction or not other
            else SAME
            if direction == other
            else OPPOSITE
        )
        matches.append(dict(v, source=n, relation=relation, reason=mismatch))
    return sorted(matches, key=lambda x: (OPPOSITE, SAME, UNCLEAR, DIFFERENT).index(x["relation"]))


def baseline_probe(ref, sources, excluded):
    """A methods clue can motivate a local check without supplying a numerical target."""
    fit = ref["quantitative"]
    terms = ref["publicTerms"]
    if (
        fit["measure"] != "hazard ratio"
        or fit.get("studyProfile", {}).get("factors") != []
        or fit.get("coding")
        or fit.get("groups")
        or fit.get("checkContrast")
        or [normalize(t) for t in terms] != [normalize(t) for t in fit["terms"]]
    ):
        return
    for n, row in eligible(sources, excluded):
        # A passage can describe another contrast or a larger model.
        # Never treat its HR as a target.
        text = row.get("excerpt", "")
        if not explicit(row.get("title", "") + " " + text, terms):
            continue
        for sentence in split_passages(text, comparisons=True):
            if (
                len(sentence) <= 420
                and sentence in text
                and re.match(
                    r"^(?:results?: )?(?:after (?:adjustment|adjusting) for|adjusted for) (?:age(?:, (?:and )?| and )sex|sex(?:, (?:and )?| and )age)(?=,| and )",
                    sentence,
                    re.I,
                )
                and re.search(r"\b(?:HR|hazard ratio)\b.*\b95\s*%", sentence, re.I)
                and not re.search(
                    r"\b(?:not|except|without|excluding|unadjusted|cause-specific|subdistribution|time-dependent|time-varying)\b|\[\d+\]|\{\{|\]\(|https?://",
                    sentence,
                    re.I,
                )
            ):
                return dict(
                    source=n,
                    pmid=pmid(row),
                    passage=sentence,
                    context=[],
                    probe="baseline",
                    changes=dict(adjust=["age", "sex"]),
                )


def retain(ref, pool, chosen, trace, original):
    """Reserve space for interval evidence when general topic screening overlooks it."""
    if not chosen:
        return chosen
    excluded = withheld([trace])
    hits = compare(ref, ref["publicTerms"], pool, excluded)
    probe = baseline_probe(ref, pool, excluded)
    if not hits and not probe:
        return chosen
    # Keep the highest ranked candidate per pattern, preserving other screened
    # papers and avoiding duplicate papers from the larger pool.
    prioritized = []
    seen = set()
    for hit in hits:
        if hit["relation"] not in seen:
            seen.add(hit["relation"])
            prioritized.append(pool[hit["source"] - 1])
    # Keep a single source for a testable adjustment after the direct estimates.
    # This uses the existing reading budget and never overrides exclusions.
    if probe:
        prioritized.append(pool[probe["source"] - 1])
    result = []
    keys = set()
    for paper in [*prioritized, *chosen]:
        evidence = overlap_keys(paper)
        if not keys & evidence:
            keys.update(evidence)
            result.append(paper)
        if len(result) == len(chosen):
            break
    trace["abstractScreen"]["promoted"] = sum(r not in original for r in result)
    return result


def choose(ref, terms, sources, searches, used):
    matches = compare(ref, terms, sources, withheld(searches))
    conflict = next((m for m in matches if m["relation"] == OPPOSITE), None)
    method = (
        "longitudinal"
        if ref["quantitative"].get("longitudinal")
        else METHODS[ref["quantitative"]["measure"]]
    )
    if conflict:
        record = sources[conflict["source"] - 1]
        text = normalize(record["title"] + " " + record["excerpt"]).replace("-", " ")
        options = [d for d in DESIGNS if d in text] + ["sensitivity analysis", "confounding"]
        basis = record["key"]
        gap = "conflicting"
    elif any("adjustment" in m.get("checks", {}).get("holds", []) for m in matches):
        options = ["confounding", "sensitivity analysis"]
        basis = None
        gap = "methods"
    elif any(m["relation"] == SAME for m in matches):
        options = ["meta analysis", "sensitivity analysis"]
        basis = None
        gap = "conflicting"
    else:
        # After a zero-hit title search, widen fields within the same
        # approved concepts and reading budget. Do not widen on an outage.
        empty = method in used and any(
            s.get("kind") == PUBMED
            and s.get("count") == 0
            and s.get("focus", "").partition(" · ")[2] == method
            and not s.get("failure")
            for s in searches
        )
        options = [
            method,
            "reported intervals" if empty else "reported association",
            "prospective cohort",
        ]
        basis = None
        gap = "methods"
    term = next(
        t
        for t in [*options, *TOPICS]
        if t not in used and t.casefold() not in {x.casefold() for x in terms}
    )
    return term, gap, basis


def screening(terms):
    return (
        f"What association was reported between {terms[0]} and {terms[1]}? Look for estimates and 95% confidence intervals. Keep contrary, null and adjusted findings."
        + (f" Examine {terms[2]}." if len(terms) > 2 else "")
    )


def grouped_hazards(sources, terms, excluded, cite, escape):
    """Keep the surrounding category labels with compound results. No pooling or assignment."""
    from .estimate_extraction import mentions

    passages = []
    for n, paper in eligible(sources, excluded):
        text = paper.get("excerpt", "")
        if not mentions(paper.get("title", "") + " " + text, terms):
            continue
        for sentence in split_passages(text, comparisons=True):
            if (
                len(sentence) <= 450
                and sentence in text
                and not re.search(r"\[\d+\]|\{\{|\]\(|https?://", sentence, re.I)
                and re.search(r"\b(?:HRs?|hazard ratios?)\b", sentence, re.I)
                and len(re.findall(r"\d+[.·]\d+\s*[-–]\s*\d+[.·]\d+", sentence)) >= 2
                and re.search(
                    r"\b(?:overweight|obes\w+|quartiles?|tertiles?|quintiles?|categories|grades?)\b",
                    sentence,
                    re.I,
                )
            ):
                passages.append(f"{cite(n)} · “{escape(sentence)}”")
                break
        if len(passages) == 3:
            break
    if len(passages) < 2:
        return []
    return [
        "### Why results can appear to disagree",
        "These papers report several hazard ratios. Check which category each interval describes, the reference group, eligibility and follow-up. Comparing selected extremes could create a misleading conflict. These passages supply context only.",
        *passages,
    ]


def render(ref, sources, selected, searches, cite, escape, *, excluded=(), methods_context=True):
    from . import estimate_extraction

    fit = ref["quantitative"]
    terms = ref["publicTerms"]
    extended = any("estimateReview" in search for search in searches)
    rows = compare(
        ref, terms, sources, excluded, check_scope=extended or bool(fit.get("studyProfile"))
    )
    lines = [
        "## How does the estimate compare with published studies?",
        f"**Saved analysis** · {escape(ref['observation']['analysis'])} · {ref['observation']['detail']}",
        *fit["notes"],
        f"**PubMed search** · {escape(terms[0])} and {escape(terms[1])}.",
    ]
    if profile := fit.get("studyProfile"):
        lines.append("**Local comparison** · " + escape(studies.local_description(profile)))
        if rows:
            lines.append("### Which findings support or challenge our result?")
            for relation, label in [
                (SAME, "Supports the direction provisionally"),
                (OPPOSITE, "Challenges the direction provisionally"),
                (UNCLEAR, "Direction uncertain"),
                (DIFFERENT, "Held for comparability review"),
            ]:
                refs = [cite(m["source"]) for m in rows if m["relation"] == relation]
                if refs:
                    lines.append("**" + label + "** · " + " ".join(refs))
            lines.append(
                "These labels describe where the intervals fall relative to the null. Unreported details remain unknown. Different adjustment sets can change the association. A covariate list alone cannot establish control of confounding."
            )
    if fit["coding"]:
        lines.append(
            "Confirm the exposure contrast, reference category and event definition before interpreting signs."
        )
    if not rows:
        lines.append(
            "No retained abstract supplied one unambiguous, labelled estimate with both search concepts and an adjacent 95% interval. The comparison remains open."
        )
    for m in rows:
        lines.append(f"### {m['relation']} · {cite(m['source'])}")
        lines.append(
            (
                (m.get("adjustment") or studies.adjustment(m["passage"])) + " · "
                if extended or profile
                else ""
            )
            + summary(m["measure"], m["estimate"], m["bounds"])
            + "."
            + (" " + m["reason"] if m["reason"] else "")
        )
        lines.append("“" + escape(m["passage"]) + "”")
        if profile:
            if m["relation"] in (OPPOSITE, SAME):
                null = 1 if fit["measure"] in RATIOS else 0
                local = "above" if fit["bounds"][0] > null else "below"
                published = "above" if m["bounds"][0] > null else "below"
                lines.append(
                    f"Both intervals lie {local} {null}. Their magnitudes may still differ."
                    if published == local
                    else f"The published interval lies {published} {null} and the saved interval lies {local} {null}. Verify that both analyses use the same contrast."
                )
            lines.extend(studies.describe(m["checks"], escape))
        if m["relation"] == OPPOSITE:
            r = sources[m["source"] - 1]
            designs = [
                d
                for d in DESIGNS
                if d in normalize(r["title"] + " " + r["excerpt"]).replace("-", " ")
            ]
            if designs:
                lines.append("Design wording to check · " + ", ".join(designs) + ".")
            if limit := selected.get(r["key"], {}).get("limit"):
                if (
                    limit in r["excerpt"]
                    and len(limit) <= 420
                    and not re.search(r"\[\d+\]|\{\{|\]\(|https?://", limit)
                ):
                    lines.append("Reported caution · “" + escape(limit) + "”")
    details, extra = estimate_extraction.render(ref, sources, searches, excluded, cite, escape)
    lines.extend(details)
    # Quoted context stays separate from the interval comparison, even if
    # a screening model considers it a direct result.
    shown = {m["source"] for m in rows} | extra
    context = []
    held = []
    for n, r in eligible(sources, excluded):
        if n in shown:
            continue
        if (
            profile
            and fit["measure"] == "hazard ratio"
            and estimate_extraction.mentions(r.get("title", "") + " " + r.get("excerpt", ""), terms)
        ):
            for sentence in split_passages(r.get("excerpt", ""), comparisons=True):
                if warning := contrast_warning(sentence, fit["measure"]):
                    held.append(f"{cite(n)} · {warning}")
                    break
        screened = selected.get(r["key"], {}).get("result", "")
        # Surface a traceable passage even when screening was unavailable.
        # A co-mention is never used to assign an effect to the saved variables.
        candidates = [
            p for p in split_passages(r.get("excerpt", ""), comparisons=True) if interval(p)
        ]
        for quote in [screened, *candidates]:
            if (
                32 <= len(quote) <= 450
                and quote in r.get("excerpt", "")
                and not EXCLUDE.search(quote)
                and not re.search(r"\[\d+\]|\{\{|\]\(|https?://", quote)
                and all(
                    re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", quote, re.I)
                    for term in terms
                )
            ):
                context.append(f"{cite(n)} · “{escape(quote)}”")
                break
    if methods_context and profile and fit["measure"] == "hazard ratio":
        lines.extend(grouped_hazards(sources, terms, excluded, cite, escape))
        if probe := baseline_probe(ref, sources, excluded):
            lines.extend(
                [
                    "### An adjustment to investigate",
                    f"{cite(probe['source'])} reports adjustment for age and sex. If available at baseline, compare the crude Cox model with one adding these two variables on identical participants. This exploratory check cannot reproduce the full published specification or establish the cause of a difference. Local refits stay in the separate sensitivity supplement.",
                ]
            )
    if held:
        lines += ["### Why some contrasts need review", *held[:4]]
    if context:
        lines += [
            "### Related passages outside the numerical comparison",
            "These sentences mention both terms. Verify which exposure, outcome and population each result concerns.",
            *context[:3],
        ]
    # Identify the first read that returned each record. A duplicate result
    # must never look like independent corroboration from a follow-up.
    seen = set()
    followups = []
    for trace in searches:
        citations = set(trace.get("citations", ()))
        new = citations - seen
        seen.update(citations)
        topic = trace.get("focus", "").partition(" · ")[2]
        if topic not in TOPICS:
            continue
        hits = [m for m in rows if m["source"] in new]
        if trace.get("failure") or trace.get("error"):
            outcome = "Search unavailable."
        elif hits:
            outcome = " · ".join(f"{m['relation']} {cite(m['source'])}" for m in hits)
        else:
            outcome = "No new eligible estimate in the retained records."
        followups.append(f"**{escape(topic.capitalize())}** · {outcome}")
    if followups:
        lines.extend(["### What the follow-up searches added", *followups])
    relations = {m["relation"] for m in rows}
    lines.append("### Interpretation and next checks")
    if OPPOSITE in relations:
        lines.append(
            ("Published intervals point both ways. " if SAME in relations else "")
            + "At least one interval lies across the null from the saved interval. Check selection, adjustment, coding and follow-up before treating this as a scientific disagreement."
        )
    elif SAME in relations:
        lines.append(
            "At least one interval lies on the same side of the null. This does not establish agreement in magnitude or rule out contrary studies."
        )
    if UNCLEAR in relations:
        lines.append(
            "Missing uncertainty or an interval touching or crossing the null leaves direction unresolved."
        )
    if DIFFERENT in relations:
        lines.append(
            "Estimates with different definitions are shown separately and excluded from directional comparisons."
        )
    if archive := next((s for s in searches if "archiveLinks" in s), None):
        lines.append(
            f"PubMed Central · {len(archive['archiveLinks'])} linked full-text excerpts. The articles and their abstracts represent the same studies."
        )
    failures = sum(bool(t.get("failure") or t.get("error")) for t in searches)
    gaps = sum(t.get("abstractScreen", {}).get("incomplete", 0) for t in searches)
    lines.append(
        f"PubMed · {sum(r['kind'] == PUBMED for r in sources)} retained records · {len(rows)} candidate comparisons · {failures} failed attempts · {gaps} incomplete screening batches. "
        "Only explicit single estimates with 95% intervals were considered. Compare populations, units, adjustments and possible study overlap. Interval directions are descriptive. No pooled effect or test of heterogeneity was calculated."
    )
    return "\n\n".join(lines)
