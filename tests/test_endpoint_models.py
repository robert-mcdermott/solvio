import csv
import json
import math
import shutil
import subprocess

import pytest

from solvio import endpoint_scan as scan
from solvio.compute_backend import PolicyError


def fit_file(path, kind, roles):
    with path.open() as f:
        reader = csv.DictReader(f)
        plans = scan.discover(reader.fieldnames, kind, roles)
        rows = [
            [float(row[k]) if row[k] != "NA" else None for k in scan.columns(plans)]
            for row in reader
        ]
    previous = []
    for i in range(0, len(rows), 17):
        group = scan.scan(plans, previous, rows[i : i + 17], i + 17 >= len(rows))
        previous = [json.dumps(group)]
    assert group == scan.scan(plans, [], rows, True)
    return scan.models.report([group], [plans])["cohorts"][0]["endpoints"][0]


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Independent R check")
def test_public_cox_and_reml(tmp_path):
    out = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
if(!requireNamespace("survival",quietly=TRUE)||!requireNamespace("nlme",quietly=TRUE))quit()
library(survival)
library(nlme)
options(digits=16)
d=transform(lung,arm=sex-1,event=status-1)
write.csv(d,"lung.csv",row.names=FALSE)
fit=coxph(Surv(time,event)~arm+age+ph.ecog,d,ties="breslow")
cat(exp(coef(fit)[1]),exp(confint(fit)[1,]),cox.zph(fit,transform="log")$table[1,3],"\\n")
v=transform(ChickWeight,id=as.numeric(Chick),arm=as.numeric(Diet!=1),time=Time)
v=v[order(v$id,v$time),]
write.csv(v,"visits.csv",row.names=FALSE)
fit=lme(weight~time*arm,random=~1|id,data=v,method="REML")
cat(fixef(fit)[4],summary(fit)$tTable[4,2],as.numeric(VarCorr(fit)[1,1]),sigma(fit)^2,"\\n")
""",
        ],
        text=True,
        cwd=tmp_path,
    )
    if not out.strip():
        pytest.skip("R survival and nlme required")
    estimates = list(map(float, out.split()))
    c = fit_file(tmp_path / "lung.csv", "cox", ["time", "event", "arm", "age", "ph.ecog"])["cox"]
    m = fit_file(tmp_path / "visits.csv", "mixed", ["weight", "time", "id", "arm"])["mixed"]
    assert [*c["effect"].values(), c["ph"]] == pytest.approx(estimates[:4], rel=1e-6)
    e = m["effect"]
    assert [
        e["estimate"],
        (e["high"] - e["estimate"]) / scan.models.clinical.Z,
        m["interceptVariance"],
        m["residual"],
    ] == pytest.approx(estimates[4:], rel=1e-4)


def test_partial_coverage():
    plans = scan.discover(["response", "event", "days", "arm"], "outcomes", ["arm"])
    assert scan.columns(plans) == ["response", "arm", "days", "event"]
    batch = [[i % 2, i // 2 % 2, i + 1, None if i % 3 == 0 else 0] for i in range(100)]
    group = scan.scan(plans, [], batch, True)
    c = scan.models.report([group], [plans])["cohorts"][0]
    binary, cox = c["endpoints"]
    assert binary["complete"] == 100 and c["complete"] == cox["complete"] == 66
    assert binary["odds"]["effect"]["estimate"] == 1 and "warning" in cox["cox"]
    with pytest.raises(PolicyError):
        scan.scan(plans, [], [[1, 1, 0, 0]], True)
    with pytest.raises(PolicyError):
        scan.discover(["id", "week", "event", "score", "arm"], "outcomes", ["arm"])
    with pytest.raises(PolicyError):
        scan.discover(["response", "remission", "arm"], "outcomes", ["arm"])


def test_mixed_baseline_and_time_contract():
    plans = scan.discover(["score", "week", "id", "arm", "age"], "outcomes", ["arm", "age"])
    rows = [
        [math.sin(i) + j + i % 3 + j * (i % 2) + math.sin(i * j), float(j), float(i), i % 2, i % 7]
        for i in range(50)
        for j in range(4)
    ]
    state = scan.scan(plans, [], rows, True)
    result = scan.models.report([state], [plans])["cohorts"][0]["endpoints"][0]
    assert result["mixed"]["effect"]["estimate"] == pytest.approx(result["within"]["estimate"])
    assert result["repeated"] == [25, 25]
    for bad in ([0, 0, 0.0, 0, 0], [0, 1, 0.0, 1, 0], [None, 1, 0.0, 0, 2]):
        with pytest.raises(PolicyError):
            scan.scan(plans, [], [rows[0], bad], True)


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Independent landmark check")
def test_exploratory_split_against_r(tmp_path):
    path = tmp_path / "periods.csv"
    with path.open("w") as f:
        f.write("days,event,arm,age\n")
        for i in range(8000):
            arm = i % 2
            f.write(f"{1 + i % 97 + arm * 30},{int(i % 7 > 1)},{arm},{40 + i % 13}\n")
    result = fit_file(path, "cox", ["days", "event", "arm", "age"])["cox"]
    assert result["ph"] < 0.05
    periods = result["periods"]
    expected = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
if(!requireNamespace("survival",quietly=TRUE))quit()
library(survival)
options(digits=16)
d=read.csv("periods.csv")
cut=unname(quantile(d$days[d$event==1],0.5,type=1))
e=coxph(Surv(pmin(days,cut),event==1 & days<=cut)~arm+age,data=d,ties="breslow")
l=coxph(Surv(days,event)~arm+age,data=subset(d,days>cut),ties="breslow")
cat(cut,exp(coef(e)[1]),exp(coef(l)[1]))
""",
        ],
        text=True,
        cwd=tmp_path,
    )
    if not expected.strip():
        pytest.skip("R survival required")
    assert [
        periods["cut"],
        periods["early"]["effect"]["estimate"],
        periods["late"]["effect"]["estimate"],
    ] == pytest.approx(list(map(float, expected.split())), rel=1e-6)
