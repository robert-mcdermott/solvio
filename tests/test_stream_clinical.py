import csv
import json
import shutil
import subprocess

import pytest

from deploy.worker import clinical
from solvio.compute_backend import PolicyError
from solvio.stream_clinical import scan


def reduce_rows(kind, rows, chunk):
    parts = []
    for i in range(0, len(rows), chunk):
        state = scan(kind, parts, rows[i : i + chunk], i + chunk >= len(rows))
        parts = [json.dumps(state)]
    return state


@pytest.mark.skipif(not shutil.which("Rscript"), reason="R with survival required")
def test_against_r(tmp_path):
    result = subprocess.run(
        [
            "Rscript",
            "--vanilla",
            "-e",
            r"""
    if (!requireNamespace("survival",quietly=TRUE)) quit(status=77)
    library(survival)
    d=transform(lung,arm=sex-1,event=status-1)
    write.csv(d[,c("time","event","arm","age")],"lung.csv",row.names=FALSE)
    m=glm(event~arm+age,family=binomial(),data=d,control=glm.control(epsilon=1e-12))
    f=survfit(Surv(time,event)~arm,d)
    l=survdiff(Surv(time,event)~arm,d)
    write.csv(data.frame(t=f$time,s=f$surv,n=f$n.risk,e=f$n.event),"km.csv",row.names=FALSE)
    w=ChickWeight
    w$id=as.integer(as.character(w$Chick))
    w=w[order(w$id,w$Time),]
    write.csv(w[,c("weight","Time","id")],"visits.csv",row.names=FALSE)
    b=sapply(split(w,w$id),function(x) coef(lm(weight~Time,x))[2])
    cat(sprintf("%.16g",c(exp(coef(m)[2]),l$chisq,mean(b),sd(b)/sqrt(length(b)))))
    """,
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    if result.returncode == 77:
        pytest.skip("R survival unavailable")
    result.check_returncode()
    odds, chi, mean, se = map(float, result.stdout.split())

    def read(name):
        with (tmp_path / name).open() as f:
            return [list(map(float, row)) for row in list(csv.reader(f))[1:]]

    lung = read("lung.csv")
    binary = reduce_rows("binary", [r[1:] for r in lung], 17)
    assert clinical.execute("adjusted", binary["rows"])["effect"]["estimate"] == pytest.approx(
        odds, rel=1e-8
    )
    survival = reduce_rows("survival", [r[:3] for r in lung], 11)
    assert clinical.execute("logrank", survival["rows"])["chi"] == pytest.approx(chi, rel=1e-8)
    curves = [
        row[:4]
        for key in ("survival0", "survival1")
        for row in clinical.execute(key, survival["rows"])["curve"]
    ]
    for row, expected in zip(curves, read("km.csv"), strict=True):
        assert row == pytest.approx(expected, abs=1e-12)
    visits = read("visits.csv")
    agg = reduce_rows("longitudinal", visits, 7)
    assert agg == reduce_rows("longitudinal", visits, len(visits))
    assert "subject" not in agg
    slope = clinical.execute("trajectory", agg["rows"])["effect"]
    assert slope["estimate"] == pytest.approx(mean)
    assert slope["high"] == pytest.approx(mean + clinical.Z * se)


def test_missing_visits_and_safeguards():
    rows = [
        [y, t, float(i)]
        for i in range(100)
        for y, t in [(None if i < 20 else 5.0, 1.0), (None, 2.0), (17.0, 4.0)]
    ]
    state = reduce_rows("longitudinal", rows, 11)
    assert state["participants"] == 100 and state["complete"] == 180
    assert state["rows"] == [[80, 4.0, 0.0]] * 2
    for kind, invalid in [
        ("binary", [[2.0, 1.0]]),
        ("survival", [[1.0, -1.0]]),
        ("survival", [[-1.0, 1.0]]),
        ("longitudinal", [[2.0, 0.0, 2.0], [3.0, 1.0, 1.0]]),
        ("longitudinal", [[2.0, 0.0, 2.0]] * 2),
        ("survival", [[float(i), 1.0] for i in range(4097)]),
    ]:
        with pytest.raises(PolicyError):
            reduce_rows(kind, invalid, 1000)
    assert "warning" in clinical.execute("odds", [[0, 20, 0], [1, 20, 10]])
    assert "warning" in clinical.execute("adjusted", [[0, 0, 100, 40], [1, 1, 100, 60]])
    assert "warning" in clinical.execute("logrank", [[1, 50, 0, 60, 0]])
