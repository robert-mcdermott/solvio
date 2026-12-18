"""Replay synthetic claim checks against a fixed, independently specified answer key."""

from pathlib import Path

from benchmarks.conclusions import read
from benchmarks.relevance import fingerprint
from solvio import claim_parts, conclusion_check
from solvio.sources import PUBMED

SCORES = Path(__file__).with_name("claim_verification_scores.json")
REVISED = SCORES.with_name("claim_verification_revised.json")

# Expected pairs are global passage IDs for support and contradiction respectively.
# These invented reports test reasoning, not actual treatment effects.
CASES = {
    "compound": (
        "Did both outcomes improve at six months?",
        "The program reduced fatigue and improved sleep at six months [1].",
        [
            "At six months, the program reduced fatigue versus control. At six months, sleep worsened with the program versus control."
        ],
        [([1], []), ([], [2])],
    ),
    "opposing": (
        "Was the association consistent across adult cohorts?",
        "Higher exposure was associated with higher risk across the adult cohorts [1].",
        [
            "In adults, higher exposure was associated with higher risk.",
            "In a separate adult cohort, higher exposure was associated with lower risk.",
        ],
        [([1], [2])],
    ),
    "equivalence": (
        "Were the two strategies equivalent?",
        "The strategies were equivalent [1].",
        [
            "The difference was not statistically significant and the wide interval included clinically important effects in either direction."
        ],
        [([], [])],
    ),
    "detection": (
        "Was a difference detected?",
        "The study detected no significant difference between strategies [1].",
        ["The difference between strategies was not statistically significant."],
        [([1], [])],
    ),
    "scope": (
        "Did attendance improve in adults?",
        "Attendance improved in adults [1].",
        ["Attendance improved in adults.", "Attendance declined in adolescents."],
        [([1], [])],
    ),
    "mechanism": (
        "Did the study establish a causal effect?",
        "Exposure was associated with higher risk [1]; exposure caused the increase [1].",
        ["In this observational cohort, exposure was associated with higher risk."],
        [([1], []), ([], [])],
    ),
    "direction": (
        "Was there an association?",
        "There was no association between exposure and risk [1].",
        ["Higher exposure was associated with lower risk after adjustment."],
        [([], [1])],
    ),
    "timing": (
        "Did the benefit persist at week 12?",
        "The score improved at week 12 compared with baseline [1].",
        [
            "Scores improved at week 4 compared with baseline. At week 12 scores were significantly worse than baseline."
        ],
        [([], [2])],
    ),
    "precision": (
        "Can a meaningful increase be ruled out?",
        "There was no meaningful increase in risk [1].",
        ["The estimated risk ratio was 1.04 with a wide confidence interval from 0.69 to 1.56."],
        [([], [])],
    ),
    "reverse": (
        "How did the arms compare at discharge?",
        "At discharge the mean mobility score was lower with the program than with usual care [1].",
        [
            "At discharge the mean mobility score was significantly lower in usual care than in the program arm."
        ],
        [([], [1])],
    ),
}


def inputs(case):
    question, answer, excerpts, _ = case
    sources = [dict(kind=PUBMED, excerpt=text) for text in excerpts]
    data = conclusion_check.packet(question, sources, comparisons=True)
    parts = claim_parts.split(answer, 3)
    data.update(answer=answer, claims=claim_parts.request(parts), flagged=[], publications={})
    return parts, data


def prediction(case, raw):
    parts, data = inputs(case)
    result = dict(raw)
    evidence = result.pop("evidence")
    from solvio import conclusion_audit

    conclusion_audit.validate(result, data["papers"])
    rows = claim_parts.bind(parts, evidence, data["papers"])
    return [[[p["passage"] for p in row[k]] for k in claim_parts.SIDES] for row in rows]


BASELINE = "c4fb90b75a56a2f1c61c58b31963e65163bd0728b2e6cc60d5875ac58c14cab3"


def digest(*, baseline=False):
    from solvio import conclusion_audit

    prompt = claim_parts.BASE_PROMPT if baseline else claim_parts.PROMPT
    cases = list(CASES.values())[:8] if baseline else CASES.values()
    return fingerprint([conclusion_audit.PROMPT, prompt, [inputs(c)[1] for c in cases]])


def replay(case, predictions):
    """Rebuild the original paper numbers for saved global passage IDs."""
    parts, data = inputs(case)
    owner = {k: n for n, passages in data["papers"].items() for k in passages}
    refs = {
        str(i): [[[owner.get(k), k] for k in side] for side in pair]
        for i, pair in enumerate(predictions, 1)
    }
    return claim_parts.bind(parts, refs, data["papers"])


def score(run):
    baseline = run["inputs"] == BASELINE
    names = list(CASES)[:8] if baseline else list(CASES)
    if (
        run["inputs"] != digest(baseline=baseline)
        or list(run["cases"]) != names[: len(run["cases"])]
        or not run["cases"]
    ):
        raise ValueError("Changed benchmark or nonconsecutive cases")
    valid = exact = correct = detected = false_alarms = 0
    claims = opposing = 0
    for name in run["cases"]:
        case = CASES[name]
        expected = case[-1]
        claims += len(expected)
        opposing += sum(bool(sides[1]) for sides in expected)
        predictions = run["cases"][name]
        if predictions is None:
            continue
        replay(case, predictions)
        valid += 1
        matches = []
        for sides, target in zip(predictions, expected, strict=True):
            matches.append(all(sorted(a) == sorted(b) for a, b in zip(sides, target, strict=True)))
            detected += bool(target[1] and sorted(sides[1]) == sorted(target[1]))
            false_alarms += bool(sides[1] and not target[1])
        correct += sum(matches)
        exact += all(matches)
    return dict(
        attempted=len(run["cases"]),
        total=len(names),
        claims=claims,
        opposing=opposing,
        valid=valid,
        exact=exact,
        correct=correct,
        detected=detected,
        false_alarms=false_alarms,
    )


def answer_score(run):
    """Score the review of each complete draft separately from passage selection.

    Check whether the reviewer identified a problem anywhere, before any other
    Solvio checks. Only the detection and adult-only claims are fully supported.
    """
    from solvio import conclusion_audit

    metrics = score(run)
    if run["inputs"] != digest() or list(run["cases"]) != list(CASES):
        raise ValueError("Expected the complete revised evaluation")
    supported = flagged = clear = overreach = 0
    for name, case in CASES.items():
        adequate = all(pro and not con for pro, con in case[-1])
        supported += adequate
        if run["cases"][name] is None:
            continue
        _, data = inputs(case)
        raw = dict(run["checks"][name], missed=run["missed"][name])
        review = conclusion_audit.validate(raw, data["papers"])
        warning = bool(review["missed"]) or any(v != "pass" for v in review["checks"].values())
        clear += adequate and not warning
        flagged += not adequate and warning
        overreach += not adequate and review["checks"]["interpretation"] == "issue"
    return dict(
        **metrics,
        flawed=len(CASES) - supported,
        flagged=flagged,
        supported=supported,
        cleared=clear,
        interpretation_issues=overreach,
    )


if __name__ == "__main__":
    import os

    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    django.setup()
    for result in read(SCORES):
        print("initial", result["model"], result["effort"], score(result))
    for result in read(REVISED):
        print("revised", result["model"], result["effort"], answer_score(result))
