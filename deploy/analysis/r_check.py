"""Generate a paired base R and Python fit from approved numeric transforms."""

import hashlib

TRANSFORMS = {"raw": "identity", "ln": "log", "log2": "log2", "log10": "log10", "sqrt": "sqrt"}
R_FIT = r"""
options(warn = 2)
a <- as.matrix(read.table(file("stdin"), header = FALSE, colClasses = "numeric"))
@TRANSFORMS@
stopifnot(all(is.finite(a)))
y <- a[, 1] - mean(a[, 1])
x <- a[, -1, drop = FALSE]

fit <- function(xs) {
    model <- lm(y ~ xs)
    stopifnot(model$rank == ncol(xs) + 1L)
    slopes <- unname(coef(model)[-1])
    bounds <- function(se) {
        half <- qt(.975, df.residual(model)) * se
        c(slopes[1], slopes[1] - half, slopes[1] + half)
    }
    # QR influence weights for the first predictor, including the intercept.
    q <- model$qr
    row <- match(2L, q$pivot)
    weights <- backsolve(qr.R(q), t(qr.Q(q)))[row, ]
    hc3 <- sqrt(sum((weights * residuals(model) / (1 - hatvalues(model)))^2))
    list(slopes = slopes, main = bounds(coef(summary(model))[2, 2]), robust = bounds(hc3))
}
full <- fit(x)
intervals <- full$main
if (ncol(x) > 1) intervals <- c(intervals, fit(x[, 1, drop = FALSE])$main)
intervals <- c(intervals, full$robust)
if (ncol(x) > 1) {
    for (j in 2:ncol(x)) intervals <- c(intervals, fit(x[, -j, drop = FALSE])$main)
}
values <- c(nrow(x), full$slopes, intervals)
stopifnot(all(is.finite(values)))
cat(sprintf("%.17g", values), sep = "\n")
"""
CHECK = '''
import subprocess

R_PROGRAM = r"""@PROGRAM@"""

def analyze(rows):
    result = fit_python(rows)
    data = "".join(" ".join(str(float(x)) for x in row) + "\\n" for row in rows)
    run = subprocess.run(["Rscript", "--vanilla", "-e", R_PROGRAM], input=data,
                         text=True, capture_output=True, timeout=8, check=True)
    independent = [float(x) for x in run.stdout.splitlines()]
    expected = [result["n"], *result["slopes"]]
    for interval in result["intervals"]:
        expected.extend(interval)
    if len(independent) != len(expected) or not np.isfinite(independent).all() or not np.allclose(
        independent, expected, rtol=1e-8, atol=1e-12
    ):
        raise ValueError("Independent R fit disagrees")
    result["r_values"] = independent
    return result

if __name__ == "__main__":
    print(json.dumps(analyze(json.load(sys.stdin)), allow_nan=False))
'''


def program(base, transforms):
    # Only the trusted compiler supplies base. Never accept program text from a job.
    body, marker, _ = base.partition('if __name__ == "__main__":')
    if not marker or "def analyze(rows):" not in body:
        raise ValueError("Unexpected regression template")
    columns = [f"a[, {i}] <- {TRANSFORMS[t]}(a[, {i}])" for i, t in enumerate(transforms, 1)]
    code = R_FIT.replace("@TRANSFORMS@", "\n".join(columns))
    return body.replace("def analyze(rows):", "def fit_python(rows):") + CHECK.replace(
        "@PROGRAM@", code
    )


def execute(job):
    from generated import generate

    if job.get("method"):
        raise ValueError("R verification requires a regression")
    source = program(generate(job["transforms"]), job["transforms"])
    if hashlib.sha256(source.encode()).hexdigest() != job["script"]:
        raise ValueError("Script changed")
    scope = {"__name__": "analysis"}
    exec(compile(source, "analysis.py", "exec"), scope)
    return scope["analyze"](job["rows"])
