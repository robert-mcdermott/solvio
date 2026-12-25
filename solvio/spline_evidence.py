"""Publish only aggregate checks from the saved browser analysis to the report."""

import hashlib
import json

from .analysis_records import AnalysisRecord

CONTRASTS = {
    "calibration": "Mean spline prediction minus observation",
    "mix": "Spline minus additive loss in outer minus middle exposure bands",
    "shape": "Spline minus additive loss after centering each model’s residuals",
}
METHODS = {
    "line": "additive model",
    "blend": "equal blend of additive and spline predictions",
    "offset": "intercept update",
    "scaled": "intercept and slope update",
}


def interval(t):
    return f"{t.mean:.5g} (interval {t.low:.5g} to {t.high:.5g})"


def outcome(t):
    if t.paired.low > 0:
        return "Error increased. Reject the correction."
    if t.paired.high >= 0:
        return "The test did not clearly establish an improvement."
    if not t.check or t.check.high >= 0:
        return "The gain remains uncertain within the training ranges."
    if t.reference.high >= 0:
        return "The corrected model did not clearly beat the training mean."
    return "The correction reduced error in C and outperformed the training mean."


def resolve(raw):
    run = AnalysisRecord.model_validate(raw)
    if run.settings.kind != "adjustedCohorts" or not (p := run.settings.plan).probes:
        raise ValueError
    test = p.assessment
    metric = "Brier score" if p.binary else "mean squared error"
    detail = f"Candidate selected in B · {METHODS[p.repair.method]}. "
    if test:
        detail += f"In C, corrected minus original spline {metric} was {interval(test.paired)} (paired 95%). {outcome(test)} "
    else:
        detail += "No independent test yet. Reserve a fresh cohort for the correction and competing explanations. "
    if not p.repair.stable:
        detail += "The selection was unstable in B. Treat any gain as exploratory."
    rows = []
    for i, (kind, label) in enumerate(CONTRASTS.items()):
        prediction = p.probes[i]
        check = test.checks[i] if test else None
        status = "Exploratory"
        if prediction is None:
            status = "Unavailable"
            note = f"{label} · insufficient variation or support for a directional prediction in B."
        else:
            note = f"{label} · {prediction:.5g} in B."
            if not test:
                note += " Expect the same direction in C."
            elif not check:
                status = "Unavailable"
                note += " Insufficient variation or support in C."
            else:
                note += f" In C · {interval(check)}."
                if check.low <= 0 <= check.high:
                    status = "Inconclusive"
                elif (check.mean > 0) == (prediction > 0):
                    status = "Recurred in C"
                else:
                    status = "Reversed in C"
                if status == "Inconclusive":
                    note += " Both directions remain plausible."
                elif kind == "calibration":
                    bias = "overpredicted" if check.mean > 0 else "underpredicted"
                    note += f" The original spline {bias} the average in C."
                    if status == "Reversed in C":
                        note += " A single baseline shift in the same direction is a poor explanation across these populations."
                elif kind == "mix":
                    region = "outer bands" if check.mean > 0 else "middle band"
                    note += f" The spline performed less favorably relative to the additive model in the {region}. Check how often those exposures occur in each population."
                else:
                    model = "additive model" if check.mean > 0 else "spline"
                    note += f" After centering, residual variation was smaller for the {model}. An average shift alone leaves this difference unexplained."
        rows.append(dict(kind=kind, status=status, note=note))
    methods = (
        "Browser calculations on complete observations. Both original models were fitted in A. "
        "B set the expected signs before scoring C. Positive excess loss favors the additive model. "
        "The exposure check uses A’s outer quartiles versus the middle half within A’s range, "
        "with at least 15 observations in each group. A difference indicates variation across bands, "
        "which alone cannot explain a population shift. "
    )
    if test:
        methods += (
            "Approximate t intervals for the three diagnostics use Bonferroni correction targeting "
            "95% family coverage conditional on A and B. Confirm independent sampling, comparable "
            "measurements and prior non-use. The original test of the correction is separate."
        )
    return {
        "kind": "replication",
        "index": 0,
        "observation": {
            "analysis": "Spline validation",
            "label": "Competing explanations",
            "detail": detail.strip(),
        },
        "replication": {
            "version": 2,
            "tested": bool(test),
            "methods": methods.strip(),
            "hypotheses": rows,
            "digest": hashlib.sha256(
                json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
        },
    }


def discussion(rows, tested):
    if not tested:
        return "These are predictions from B. Check them in a new population before drawing conclusions."
    parts = []
    for status in ("Recurred in C", "Reversed in C", "Inconclusive", "Unavailable"):
        names = [
            {"mix": "exposure mix", "calibration": "average error", "shape": "residual variation"}[
                r["kind"]
            ]
            for r in rows
            if r["status"] == status
        ]
        if names:
            parts.append(status + " · " + ", ".join(names) + ".")
    return (
        " ".join(parts)
        + " These checks concern the original spline. They cannot identify a cause or overturn the separate correction test."
    )
