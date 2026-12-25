"""Portable selection rule for one conditional case-deletion check per primary fit."""

import math

CUTOFF = 2.5


def decide(method, rows, output):
    """Rows are complete pairs in input order. Only use verified primary estimates."""
    if method == "groups":

        def deviation(row):
            y, group = row
            _, mean, _, _, sd = output["series"][int(group)]
            if sd <= 0:
                raise ValueError("No within-group variation")
            return abs(y - mean) / sd

        scores = [deviation(row) for row in rows]
        model = "within-group"
    elif method == "curve":
        center, mean, variance, slope, linear, square, line_error, curve_error, *_ = output[
            "metrics"
        ][0]
        model = "quadratic" if curve_error < line_error else "linear"
        if model == "linear":
            linear, square = slope, 0
        residuals = [
            y - mean - linear * (x - center) - square * ((x - center) ** 2 - variance)
            for y, x in rows
        ]
        rms = math.sqrt(math.fsum(v * v for v in residuals) / len(rows))
        # Do not pick an observation on the basis of floating-point residuals alone.
        if rms <= 1e-12 * max(abs(y) for y, _ in rows):
            return dict(model=model, status="negligible")
        scores = [abs(v) / rms for v in residuals]
    else:
        raise ValueError("Unsupported sensitivity check")
    if not all(map(math.isfinite, scores)):
        raise ValueError("Invalid deviation")
    i = max(range(len(rows)), key=scores.__getitem__)
    decision = dict(model=model, score=scores[i])
    if scores[i] < CUTOFF:
        return dict(decision, status="below")
    remaining = rows[:i] + rows[i + 1 :]
    enough = len({y for y, _ in remaining}) >= 3
    if method == "groups":
        enough &= all(
            len({y for y, code in remaining if code == j}) >= 2
            for j in range(len(output["series"]))
        )
    else:
        enough &= len(remaining) >= 12 and len({x for _, x in remaining}) >= 5
    return dict(decision, status="refit" if enough else "insufficient", row=i + 1)
