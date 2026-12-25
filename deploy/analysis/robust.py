"""Compose a verified primary analysis with a bounded, data-dependent second pass."""

import hashlib

# Intervals for all group medians simultaneously. Index zero denotes no finite bound.
GROUPS = """
def alternative(a, result):
    from scipy.stats import binom, trim_mean
    values = []
    groups = np.unique(a[:, 1])
    for code in groups:
        y = np.sort(a[a[:, 1] == code, 0])
        k = int(binom.ppf(.025 / len(groups), len(y), .5))
        values.extend([np.median(y), k, y[k-1] if k else 0., y[-k] if k else 0.,
                       trim_mean(y, .2) if len(y) >= 5 else 0.])
    return values
"""

R_GROUPS = r"""
groups <- split(a[,1], a[,2])
values <- unlist(lapply(groups, function(y) {
  n <- length(y)
  k <- qbinom(.025 / length(groups), n, .5)
  bounds <- if (k) sort(y)[c(k,n+1-k)] else c(0,0)
  c(median(y), k, bounds, if (n >= 5) mean(y, trim=.2) else 0)
}))
"""

# Keep ties together at the split. Omit an unsupported local association, never
# encode it as a measured zero. A five percent predictive gain triggers the split.
CURVE = """
def alternative(a, result):
    from scipy.stats import spearmanr
    def check(part):
        if len(part) < 6 or any(len(np.unique(col)) < 3 for col in part.T):
            return [len(part), 0, 0.]
        return [len(part), 1, spearmanr(part[:, 0], part[:, 1]).statistic]
    values = check(a)
    linear, quadratic = result["metrics"][0][6:8]
    if quadratic < .95 * linear and linear > 1e-12 * np.max(np.abs(a[:, 0])):
        x = a[:, 1]
        pivot = np.median(x)
        values.extend([pivot, *check(a[x <= pivot]), *check(a[x > pivot])])
    return values
"""

R_CURVE = r"""
check <- function(d) {
  if (nrow(d) < 6 || any(apply(d,2,function(x) length(unique(x))) < 3))
    return(c(nrow(d),0,0))
  c(nrow(d), 1, cor(d[,1], d[,2], method="spearman"))
}
values <- check(a)
y <- a[,1]
x <- a[,2] - mean(a[,2])
error <- function(fit) sqrt(mean((residuals(fit) / (1-hatvalues(fit)))^2))
line <- error(lm(y ~ x))
if (error(lm(y ~ x + I(x^2))) < .95 * line && line > 1e-12 * max(abs(y))) {
  pivot <- median(a[,2])
  values <- c(values, pivot, check(a[a[,2]<=pivot,,drop=FALSE]), check(a[a[,2]>pivot,,drop=FALSE]))
}
"""

VERIFY = r"""
def analyze(rows):
    result = primary(rows)
    values = alternative(np.asarray(rows, dtype=float), result)
    data = "".join(f"{float(y)} {float(x)}\n" for y, x in rows)
    run = subprocess.run(["Rscript", "--vanilla", "-e", R_ALTERNATIVE], input=data,
                         text=True, capture_output=True, timeout=8, check=True)
    independent = [float(v) for v in run.stdout.splitlines()]
    if (len(independent) != len(values) or not np.isfinite(independent).all()
        or not np.allclose(values, independent, rtol=1e-9, atol=1e-12)):
        raise ValueError("Independent alternative analysis disagrees")
    result.update(checks=values, independent=independent)
    return result

if __name__ == "__main__":
    print(json.dumps(analyze(json.load(sys.stdin)), allow_nan=False))
"""


def program(base, method):
    body, marker, _ = base.partition('if __name__ == "__main__":')
    if not marker or "def analyze(rows):" not in body:
        raise ValueError("Unexpected primary analysis")
    py, r = {"groups": (GROUPS, R_GROUPS), "curve": (CURVE, R_CURVE)}[method]
    code = 'options(warn=2)\na <- as.matrix(read.table(file("stdin"),colClasses="numeric"))\n'
    code += r + '\nstopifnot(all(is.finite(values)))\ncat(sprintf("%.17g",values),sep="\\n")'
    return (
        body.replace("def analyze(rows):", "def primary(rows):")
        + py
        + f"\nR_ALTERNATIVE = {code!r}\n"
        + VERIFY
    )


def execute(job):
    from generated import exploration
    from r_check import curve_program, group_program

    method = job["method"]
    compiler = {"groups": group_program, "curve": curve_program}[method]
    source = program(compiler(exploration(method, job["transforms"])), method)
    if hashlib.sha256(source.encode()).hexdigest() != job["script"]:
        raise ValueError("Program changed")
    scope = {"__name__": "analysis"}
    exec(compile(source, "analysis.py", "exec"), scope)
    return scope["analyze"](job["rows"])
