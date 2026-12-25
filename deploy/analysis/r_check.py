"""Generate paired base R and Python analyses from approved projections."""

import hashlib
from pathlib import Path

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


R_GROUPS = r"""
options(warn = 2)
a <- as.matrix(read.table(file("stdin"), header = FALSE, colClasses = "numeric"))
stopifnot(ncol(a) == 2, all(is.finite(a)))
groups <- split(a[,1], a[,2])
stopifnot(length(groups) >= 2, length(groups) <= 8)
summaries <- lapply(groups, function(y) {
    c(length(y), mean(y), t.test(y)$conf.int, sd(y))
})
pairs <- combn(seq_along(groups), 2, simplify=FALSE)
contrasts <- lapply(pairs, function(pair) {
    fit <- t.test(groups[[pair[1]]], groups[[pair[2]]], var.equal=FALSE)
    c(fit$estimate[1] - fit$estimate[2], fit$conf.int, fit$p.value)
})
adjusted <- p.adjust(vapply(contrasts, function(row) row[4], numeric(1)), "holm")
values <- c(nrow(a), unlist(summaries), unlist(contrasts), adjusted)
stopifnot(all(is.finite(values)))
cat(sprintf("%.17g", values), sep = "\n")
"""

GROUP_CHECK = '''
import subprocess

R_PROGRAM = r"""@PROGRAM@"""

def analyze(rows):
    result = fit_python(rows)
    data = "".join(f"{float(x)} {int(code)}\\n" for x, code in rows)
    run = subprocess.run(["Rscript", "--vanilla", "-e", R_PROGRAM], input=data,
                         text=True, capture_output=True, timeout=8, check=True)
    independent = [float(x) for x in run.stdout.splitlines()]
    pairs = result["metrics"]
    adjusted = [0.] * len(pairs)
    previous = 0.
    for j, k in enumerate(sorted(range(len(pairs)), key=lambda i: pairs[i][3])):
        previous = min(1., max(previous, (len(pairs)-j) * pairs[k][3]))
        adjusted[k] = previous
    expected = [result["n"], *(x for row in result["series"] for x in row)]
    tolerance = [1e-12] * len(expected)
    for row in pairs:
        expected.extend(row)
        tolerance.extend([1e-12, 1e-12, 1e-12, 1e-298])
    expected.extend(adjusted)
    tolerance.extend([1e-298] * len(pairs))
    if len(independent) != len(expected) or not np.isfinite(independent).all() or not np.allclose(
        independent, expected, rtol=1e-8, atol=tolerance
    ):
        raise ValueError("Independent R group checks disagree")
    result["r_values"] = independent
    return result

if __name__ == "__main__":
    print(json.dumps(analyze(json.load(sys.stdin)), allow_nan=False))
'''


def group_program(base):
    body, marker, _ = base.partition('if __name__ == "__main__":')
    if not marker or "def analyze(rows):" not in body:
        raise ValueError("Unexpected group template")
    return body.replace("def analyze(rows):", "def fit_python(rows):") + GROUP_CHECK.replace(
        "@PROGRAM@", R_GROUPS
    )


R_CURVE = r"""
options(warn = 2)
a <- as.matrix(read.table(file("stdin"), header = FALSE, colClasses = "numeric"))
n <- nrow(a)
stopifnot(ncol(a) == 2, n >= 12, all(is.finite(a)))
x <- a[,2]
y <- a[,1]
z <- x - mean(x)
stopifnot(length(unique(x)) >= 5)
line <- lm(y ~ z)
curve <- lm(y ~ z + I(z^2))
prediction_error <- function(fit) {
    h <- hatvalues(fit)
    stopifnot(max(h) < 1 - 1e-10)
    sqrt(mean((residuals(fit) / (1 - h))^2))
}
metrics <- c(mean(x), mean(y), mean(z^2), coef(line)[2], coef(curve)[2:3],
             prediction_error(line), prediction_error(curve), range(x))
# Give earlier bins the remainder, with ties ordered by original row number.
k <- min(10, n %/% 3)
sizes <- n %/% k + as.integer(seq_len(k) <= n %% k)
bins <- split(order(x, seq_len(n)), rep(seq_len(k), sizes))
values <- c(n, unlist(lapply(bins, function(i) {
    c(length(i), mean(x[i]), mean(y[i]), mean(residuals(line)[i]), mean(residuals(curve)[i]))
})), metrics)
stopifnot(all(is.finite(values)))
cat(sprintf("%.17g", values), sep = "\n")
"""

CURVE_CHECK = """
import subprocess

R_PROGRAM = r'''@PROGRAM@'''

def analyze(rows):
    result = fit_python(rows)
    data = "".join(f"{float(y)} {float(x)}\\n" for y, x in rows)
    run = subprocess.run(["Rscript", "--vanilla", "-e", R_PROGRAM], input=data,
                         text=True, capture_output=True, timeout=8, check=True)
    independent = [float(v) for v in run.stdout.splitlines()]
    expected = [result["n"], *(v for row in result["series"] for v in row), *result["metrics"][0]]
    if len(independent) != len(expected) or not np.isfinite(independent).all() or not np.allclose(
        independent, expected, rtol=1e-8, atol=1e-12
    ):
        raise ValueError("Independent R curve checks disagree")
    result["r_values"] = independent
    return result

if __name__ == "__main__":
    print(json.dumps(analyze(json.load(sys.stdin)), allow_nan=False))
"""


def curve_program(base):
    body, marker, _ = base.partition('if __name__ == "__main__":')
    if not marker or "def analyze(rows):" not in body:
        raise ValueError("Unexpected curve template")
    return body.replace("def analyze(rows):", "def fit_python(rows):") + CURVE_CHECK.replace(
        "@PROGRAM@", R_CURVE
    )


def adjusted_program(binary, terms, seed):
    # Only fixed numeric model indices enter the independent R program.
    if (
        type(binary) is not bool
        or type(seed) is not int
        or seed not in (2417, 9767)
        or not 1 <= len(terms) <= 7
        or any(type(t) is not int or t not in range(7) for t in terms)
    ):
        raise ValueError("Unknown model")
    r = Path(__file__).with_name("adjusted.R").read_text()
    r += '\noptions(warn=2)\nd <- read.table(file("stdin"),header=FALSE,colClasses="numeric")\n'
    r += (
        f"values <- adjusted_check(d,{str(binary).upper()},c({','.join(map(str, terms))}),{seed})\n"
    )
    r += 'stopifnot(all(is.finite(values)))\ncat(sprintf("%.17g",as.vector(t(values))),sep="\\n")'
    return f"""import json
import subprocess
import sys

R_PROGRAM = {r!r}

def analyze(rows):
    data = "".join(" ".join("NA" if x is None else str(float(x)) for x in row)+"\\n" for row in rows)
    run = subprocess.run(["Rscript","--vanilla","-e",R_PROGRAM],input=data,
                         text=True,capture_output=True,timeout=14,check=True)
    v = [float(x) for x in run.stdout.splitlines()]
    return dict(n=len(rows),series=[v[i:i+5] for i in range(0,len(v),5)],metrics=[],r_values=v)

if __name__ == "__main__":
    print(json.dumps(analyze(json.load(sys.stdin)),allow_nan=False))
"""


def execute(job):
    from generated import exploration, generate

    if job.get("method") == "adjusted":
        source = adjusted_program(job["transforms"][0] == "category", job["terms"], job["seed"])
    elif job.get("method") == "groups":
        source = group_program(exploration("groups", job["transforms"]))
    elif job.get("method") == "curve":
        source = curve_program(exploration("curve", job["transforms"]))
    elif job.get("method"):
        raise ValueError("Unsupported R analysis")
    else:
        source = program(generate(job["transforms"]), job["transforms"])
    if hashlib.sha256(source.encode()).hexdigest() != job["script"]:
        raise ValueError("Script changed")
    scope = {"__name__": "analysis"}
    exec(compile(source, "analysis.py", "exec"), scope)
    return scope["analyze"](job["rows"])
