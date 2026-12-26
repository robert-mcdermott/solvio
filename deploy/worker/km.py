"""Replay a right-censored Kaplan-Meier analysis with independent base R risk sets."""

import json
import math
import subprocess
import sys
from itertools import groupby

R = """
options(warn=2, digits=17)
a <- read.table(file("stdin"), header=FALSE, colClasses="numeric")
for (d in split(a, a[[3]])) {
  t <- sort(unique(d[[1]]))
  i <- match(d[[1]],t)
  exits <- tabulate(i, length(t))
  events <- tabulate(i[d[[2]]==1], length(t))
  risk <- rev(cumsum(rev(exits)))
  s <- cumprod(1-events/risk)
  write.table(cbind(d[1,3],t,risk,events,exits-events,s),
              row.names=FALSE,col.names=FALSE,quote=FALSE)
}
"""


def analyze(rows):
    ordered = sorted(rows, key=lambda row: (row[2], row[0]))
    series, metrics = [], []
    for code, members in groupby(ordered, lambda row: row[2]):
        group = list(members)
        risk = len(group)
        survival = 1.0
        median = -1
        deaths = 0
        for time, tied in groupby(group, lambda row: row[0]):
            status = [row[1] for row in tied]
            events = sum(status)
            deaths += events
            survival *= (risk - events) / risk
            if median < 0 and survival <= 0.5 + 1e-14:
                median = time
            series.append([code, time, risk, events, len(status) - events, survival])
            risk -= len(status)
        metrics.append([code, len(group), deaths, median])
    data = "".join(" ".join(map(str, row)) + "\n" for row in rows)
    raw = subprocess.check_output(
        ["Rscript", "--vanilla", "-e", R], input=data, text=True, timeout=30
    )
    independent = [list(map(float, line.split())) for line in raw.splitlines()]
    for a, b in zip(series, independent, strict=True):
        if a[:5] != b[:5] or not math.isclose(a[5], b[5], abs_tol=1e-12, rel_tol=1e-10):
            raise ValueError("R and Python risk sets or survival estimates disagree")
    return dict(n=len(rows), series=series, metrics=metrics, r_values=[v[5] for v in independent])


if __name__ == "__main__":
    print(json.dumps(analyze(json.load(sys.stdin)), allow_nan=False))
