"""Link a verified held-out test to bounded methods or explicit study searches."""

from . import compute_checks, domain_evidence, estimate_evidence, model_forecast
from . import study_comparability as studies
from .models import LabComputation

TOPICS = dict(
    adjusted="covariates", curve="curvature", interaction="modification", crude="reversal"
)


def completed(thread, project, saved):
    original = saved.attachment.get("run", {})
    if not project or original.get("settings", {}).get("kind") != "adjustedCohorts":
        raise ValueError
    run = (
        LabComputation.objects.filter(
            discovery_run__origin=saved.pk,
            discovery_run__author_id=thread.owner_id,
            discovery_run__source__file__project_id=project,
            discovery_run__comparison_source__file__project_id=project,
            author_id=thread.owner_id,
            source__file__project_id=project,
            state="complete",
        )
        .select_related("discovery_run", "source")
        .first()
    )
    if not run:
        raise ValueError
    compute_checks.check_validation(run)
    test = run.plan["validation"]
    if test["protocol"]["sources"] != [original["input"], original["settings"]["plan"]["external"]]:
        raise ValueError
    return run, test


def methods(thread, project, saved):
    _, test = completed(thread, project, saved)
    protocol = test["protocol"]
    rows = []
    for finding in test["findings"]:
        _, n, estimate, low, high = finding["observed"]
        label = {
            "adjusted": "Adjusted exposure",
            "crude": "Crude exposure",
            "curve": "Squared exposure",
            "interaction": f"Exposure by adjustment {finding['term'] - 1}",
        }[finding["test"]]
        measure = "odds ratio" if protocol["binary"] else "beta"
        note = (
            f"{label} · predicted {'above' if finding['sign'] > 0 else 'below'} {int(protocol['binary'])}. "
            f"C · {estimate_evidence.summary(measure, estimate, [low, high])}, n = {int(n)}."
        )
        if finding["test"] == "crude":
            note += " Reversal requires both adjusted and crude intervals to clear the null in the predicted directions."
        rows.append(
            domain_evidence.check(
                TOPICS[finding["test"]],
                finding["status"],
                note,
                int(finding["status"] == "Recurred"),
            )
        )
    if len(rows) == 1:
        rows.append(
            domain_evidence.check(
                "selection",
                "Review needed",
                "The discovery cohorts guided model selection. The intervals in C are pointwise.",
                2,
            )
        )
    count = sum(h["status"] == "Recurred" for h in rows)
    return dict(
        turn=str(saved.pk),
        kind="replication",
        index=1,
        observation=dict(
            analysis="Regression analysis",
            label="Independent cohort test",
            detail=f"{count} of {len(test['findings'])} predictions from A and B recurred in C.",
        ),
        replication=dict(
            version=3,
            domain="adjustment",
            hypotheses=rows,
            methods="The same adjustments were used in C on complete rows. The browser and R checked the estimates. A result is inconclusive if a required interval includes its null. This does not establish independence, equivalence or causation.",
            digest=model_forecast.fingerprint(test),
        ),
    )


def comparison(thread, project, saved, terms, question):
    """Only the primary adjusted estimate has a direct single-exposure comparison."""
    if len(terms) != 2 or not estimate_evidence.explicit(question, terms):
        raise ValueError
    run, test = completed(thread, project, saved)
    protocol = test["protocol"]
    y, x, *factors = protocol["labels"]
    measure = "odds ratio" if protocol["binary"] else "beta"
    local = [estimate_evidence.concept(v) for v in [x, y]]
    _, n, value, low, high = run.results[0]["output"]["series"][0]
    bounds = [low, high]
    coding = any(protocol["coding"][:2])
    notes = [
        "Only the adjusted exposure estimate in cohort C is compared. Published main effects cannot validate interactions, curvature or crude reversals."
    ]
    for finding in test["findings"]:
        label = {
            "adjusted": "Adjusted exposure",
            "crude": "Crude reversal",
            "curve": "Quadratic term",
            "interaction": "Interaction",
        }[finding["test"]]
        a, b = finding["estimates"]
        predicted = "above" if finding["sign"] > 0 else "below"
        notes.append(
            f"{label} · A {a:.5g}, B {b:.5g}. Predicted {predicted} {int(protocol['binary'])} in C. "
            f"Independent test · {finding['status']}."
        )
    notes.append(
        "The direction check in C uses pointwise 95% intervals. It is separate from the published evidence below."
    )
    return dict(
        turn=str(saved.pk),
        kind="quantitative",
        index=2,
        publicTerms=terms,
        observation=dict(
            analysis="Cohort C · " + estimate_evidence.METHODS[measure],
            label=measure,
            detail=estimate_evidence.summary(measure, value, bounds) + f" · n = {int(n)}.",
        ),
        quantitative=dict(
            version=1,
            studyProfile=studies.profile(local, factors, question, ""),
            terms=local,
            measure=measure,
            estimate=value,
            bounds=bounds,
            groups=[],
            notes=notes,
            coding=coding,
            checkContrast=coding,
            digest=model_forecast.fingerprint([test, run.results[0]["output"]["series"]]),
        ),
    )
