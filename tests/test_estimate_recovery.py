"""Keep a matched study estimate separate from the original conclusion."""

import pytest

from solvio import claim_audit
from solvio import investigation_report as report
from solvio.review import check_quantities
from solvio.sources import PUBMED

TEXT = "The rate was lower (hazard ratio, 0·82, 95% confidence interval 0·70 to 0·95)."
CLAIM = "At ten years the HR was 0.82 (95% CI 0.70 to 0.95) [1]."


@pytest.fixture
def case():
    paper = dict(kind=PUBMED, title="Study", key="PMID 3", excerpt=TEXT)
    reading = dict(status="inspect", passages=[dict(source=1, text=TEXT, result=True)])
    findings = dict(papers=[dict(source=1, results=[TEXT])])
    check = dict(source=1, claim=CLAIM, verdict="unclear", quote="", candidateQuote=TEXT)
    return dict(
        status="complete",
        sources=[paper],
        answer=CLAIM,
        review=[check],
        plan=dict(multiStep=True, claimVersion=3, studyFindings=findings, secondReading=reading),
    )


def test_recovers_the_paper_without_rewriting_the_claim(case):
    claim_audit.attach(case)
    audit = case["claimAudit"]
    assert audit["recoveredEstimates"] == [dict(statement=1, source=1, text=TEXT)]
    assert audit["rows"][0]["status"] == "unclear"
    assert case["answer"] == CLAIM
    assert case["review"][0]["verdict"] == "unclear"
    entries = [{"flags": set()}]

    def exported(*checks):
        return list(report.recovered_estimates(checks, {1: 1}, entries))

    assert exported(audit, audit) == audit["recoveredEstimates"]
    assert not exported(audit, {"rows": []})
    entries[0]["flags"].add("correction")
    assert not exported(audit)


@pytest.mark.parametrize(
    "change",
    [
        "point",
        "interval",
        "level",
        "measure",
        "other source",
        "alert",
        "hold",
        "disagree",
        "clipped",
        "caution",
        "overclaim",
        "no extraction",
        "conflict",
        "duplicate",
        "multiple",
    ],
)
def test_withhold_incomplete_or_inconsistent_evidence(case, change):
    check = case["review"][0]
    reading = case["plan"]["secondReading"]
    if change in {"point", "interval", "level", "measure", "multiple"}:
        old, new = {
            "point": ("0.82", "0.81"),
            "interval": ("0.95", "0.94"),
            "level": ("95%", "90%"),
            "measure": ("HR", "RR"),
            "multiple": ("At ten", "HR 0.7 and at ten"),
        }[change]
        case["answer"] = check["claim"] = CLAIM.replace(old, new)
    elif change == "other source":
        reading["passages"][0]["source"] = 2
    elif change == "alert":
        case["sources"][0]["publicationAlerts"] = [{"kind": "correction"}]
    elif change == "hold":
        reading.update(status="unresolved", holdLead=True)
    elif change == "disagree":
        reading["status"] = "disagree"
    elif change == "clipped":
        case["sources"][0]["excerpt"] = "Earlier results: " + TEXT
    elif change == "caution":
        reading["passages"][0]["result"] = False
    elif change == "overclaim":
        check["interpretationChecks"] = ["Check causal wording"]
    elif change == "no extraction":
        case["plan"]["studyFindings"]["papers"] = []
    else:
        claim = "HR 0.82 (95% CI 0.70 to 0.95) [1]."
        case["answer"] += "\n" + claim
        case["review"].append(
            dict(
                claim=claim,
                source=1,
                verdict="conflict" if change == "conflict" else "support",
                quote=TEXT,
            )
        )
    claim_audit.attach(case)
    assert "recoveredEstimates" not in case["claimAudit"]


def test_implicit_repeated_participant_count_requires_explicit_evidence():
    claim = "197 of 2,152 participants (9.2%) versus 312 of 2,152 (14.5%)."
    excerpt = "197 of 2152 participants (9.2%) versus 312 of 2152 (14.5%)."
    assert not check_quantities(claim, [excerpt])
    assert check_quantities(claim.replace("312 of 2,152", "312 of 2,153"), [excerpt])
    assert check_quantities("312 of 2,152 (14.5%).", [excerpt])
    assert check_quantities("2,152 mg.", ["2152 mg."])


def test_context_withholds_the_claim_and_only_reuses_already_available_passages(case):
    from types import SimpleNamespace

    from solvio.agent import prior_answer

    previous = SimpleNamespace(**case)
    for records in ([], [case["sources"][0] | {"excerpt": "Different evidence."}], case["sources"]):
        context = prior_answer(previous, records)
        assert "ten years" not in context and "[1]" not in context
        assert "withheld" in context
        assert (TEXT in context) == (records == case["sources"])
    assert previous.answer == CLAIM


def trial_case(case):
    context = "Patients were randomly assigned to receive sample at a dose of 2 mg per kilogram or control at a dose of 4 mg."
    text = "Survival was longer in the sample group than in the control group (hazard ratio for death, 0.73, 96% CI 0.59 to 0.89)."
    claim = "Sample 2 mg/kg, hazard ratio for death 0.73 (96% CI 0.59 to 0.89) versus control [1]."
    case["sources"][0]["excerpt"] = context + " " + text
    case["plan"]["studyFindings"]["papers"][0].update(context=context, results=[text])
    case["plan"]["secondReading"]["passages"][0]["text"] = text
    case["answer"] = claim
    case["review"][0].update(claim=claim, candidateQuote=text)
    return text


def test_numbered_trial_recovery_returns_only_the_original_result(case):
    text = trial_case(case)
    claim_audit.attach(case, trial_recovery=False)
    assert "recoveredEstimates" not in case["claimAudit"]
    claim_audit.attach(case)
    assert case["claimAudit"]["recoveredEstimates"] == [dict(statement=1, source=1, text=text)]
    assert case["claimAudit"]["rows"][0]["status"] == "unclear"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("2 mg/kg", "4 mg/kg"),
        ("2 mg/kg", "2 mg"),
        ("96%", "95%"),
        ("control", "placebo"),
        ("Sample", "Control"),
    ],
)
def test_no_recovery_across_regimens_or_intervals(case, before, after):
    trial_case(case)
    case["answer"] = case["review"][0]["claim"] = case["answer"].replace(before, after)
    claim_audit.attach(case)
    assert "recoveredEstimates" not in case["claimAudit"]


def test_no_recovery_from_unverified_assignment_context(case):
    text = trial_case(case)
    case["sources"][0]["excerpt"] = text
    claim_audit.attach(case)
    assert "recoveredEstimates" not in case["claimAudit"]


def test_repeated_named_ratio_is_ambiguous_even_with_identical_values():
    from solvio.estimate_recovery import interval

    result = "Hazard ratio for death, 0.73, 96% CI 0.59 to 0.89"
    assert interval(result, trial=True)
    assert interval(result + " and " + result, trial=True) is None
