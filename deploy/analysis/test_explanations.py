"""Check the conditional investigation fits against independent R calculations."""

import io
import shutil
import subprocess

import pytest

from deploy.analysis.library import Unsupported
from deploy.analysis.stored import analyze
from deploy.analysis.test_investigate import run
from deploy.analysis.test_outcomes import sample
from solvio.library_contract import Plan, Result


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Requires R")
@pytest.mark.parametrize("family", ["linear", "logistic", "cox", "repeated"])
def test_followups_vs_r(tmp_path, family):
    _, out, data = run(rows=240) if family == "linear" else sample(family)
    checks = out["fit"]["investigation"]["challenge"]
    (tmp_path / "data.csv").write_bytes(data)
    raw = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
            options(digits=16)
            family=commandArgs(trailingOnly=TRUE)[1]
            d=na.omit(read.csv("data.csv",na.strings=""))
            showfit=function(m, ratio=FALSE, critical=qnorm(.975), v=vcov(m)){
                x=coef(m)["dose"]+c(0,-1,1)*critical*sqrt(v["dose","dose"])
                cat(if(ratio) exp(x) else x," ")
            }
            if(family=="cox"){
                library(survival)
                t0=median(d$response[d$event==1])
                showfit(coxph(Surv(pmin(response,t0), event*(response<=t0))~dose+age+arm,
                     data=d,ties="breslow"),TRUE)
                showfit(coxph(Surv(response,event)~dose+age+arm,
                     data=subset(d,response>t0),ties="breslow"),TRUE)
            } else if(family=="repeated"){
                # Subject-centered slopes with a clustered sandwich, then one mean per subject.
                fields=c("response","dose","age","arm")
                d=subset(d,ave(dose,subject_id,FUN=length)>1)
                z=as.data.frame(lapply(d[fields],function(x)x-ave(x,d$subject_id)))
                m=lm(response~dose+age+arm,z)
                X=model.matrix(m)
                b=solve(crossprod(X))
                scores=rowsum(X*as.numeric(resid(m)),d$subject_id)
                k=nrow(scores)
                v=b%*%crossprod(scores)%*%b*k/(k-1)*(nrow(X)-1)/(nrow(X)-ncol(X))
                showfit(m,FALSE,qt(.975,k-1),v)
                a=aggregate(d[fields],by=list(d$subject_id),mean)
                m=lm(response~dose+age+arm,a)
                showfit(m,FALSE,qt(.975,df.residual(m)))
            } else {
                d$bend=pmax(0,d$age-median(d$age))
                if(family=="linear"){
                    m=lm(score~dose+arm+age+bend,d)
                    showfit(m,FALSE,qt(.975,df.residual(m)))
                } else showfit(glm(response~dose+arm+age+bend,binomial,d),TRUE)
            }
            """,
            family,
        ],
        text=True,
        cwd=tmp_path,
    )
    actual = [item["term"][k] for item in checks["estimates"] for k in ("value", "low", "high")]
    assert actual == pytest.approx(list(map(float, raw.split())), rel=2e-5, abs=1e-8)


def test_mismatch_withholds_conclusions_and_old_reports_still_validate(monkeypatch):
    from deploy.analysis import explanations

    plan, out, _ = sample("cox")
    checks = out["fit"]["investigation"]
    step = checks["challenge"]["estimates"][0]
    step["reference"][0] += 1
    with pytest.raises(ValueError):
        Result.model_validate(out).verify(plan)
    del checks["challenge"]
    Result.model_validate(out).fit.verify(plan)
    with pytest.raises(ValueError):
        Result.model_validate(out).verify(plan)
    monkeypatch.setattr(explanations, "reference", lambda *args: [1.0, 1.0, 1.0])
    with pytest.raises(Unsupported, match="verification"):
        sample("cox")


def test_within_and_between_can_point_in_opposite_directions():
    rows = ["response,dose,age,id"]
    for i in range(40):
        for j in range(3):
            y = 2 * i - j + (i % 4) * 0.2 * j + (i % 7)
            rows.append(f"{y},{i + j},{20 + i % 3},subject-{i}")
    raw = "\n".join(rows).encode()
    plan = Plan(
        format="csv",
        size=len(raw),
        sha256="b" * 64,
        field="response",
        predictors=["dose", "age"],
        method="investigation",
        family="repeated",
        participant="id",
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    fit = out["fit"]
    a, b = fit["investigation"]["challenge"]["estimates"]
    assert a["term"]["high"] < 0 < b["term"]["low"]
    assert fit["terms"][0]["low"] > 0
    assert "subject-" not in str(fit)


def test_hazard_reversal_and_sparse_late_events():
    import random

    rng = random.Random(72)
    records = []
    for i in range(600):
        exposed = i % 2
        # Reverse the association at a fixed time while allowing ties.
        time = rng.expovariate(0.14 if exposed else 0.03)
        if time > 5:
            time = 5 + rng.expovariate(0.03 if exposed else 0.2)
        records.append((max(1, round(time)), exposed, rng.randrange(20, 65)))
    for end in (25, 1):
        raw = "\n".join(
            ["time,dose,age,event"]
            + [f"{min(end, t)},{x},{age},{int(t <= end)}" for t, x, age in records]
        ).encode()
        plan = Plan(
            format="csv",
            size=len(raw),
            sha256="b" * 64,
            method="investigation",
            family="cox",
            field="time",
            event="event",
            predictors=["dose", "age"],
        )
        out = analyze(plan.model_dump(), [io.BytesIO(raw)])
        Result.model_validate(out).verify(plan)
        d = out["fit"]["investigation"]["challenge"]
        early, late = d["estimates"]
        if end == 25:
            assert early["term"]["low"] > 1 > late["term"]["high"]
        else:
            assert d["events"][1] == 0 and late["term"] is None
            assert d["events"][0] == sum(t == 1 for t, _, _ in records)


def test_adjustment_selected_from_actual_omissions_and_resistant_to_relabeling():
    import random

    rng = random.Random(409)
    lines = ["outcome,exposure,z1,z2"]
    for _ in range(300):
        z1, z2 = rng.gauss(0, 1), rng.gauss(0, 1)
        exposure = z2 + abs(z2) + rng.gauss(0, 0.2)
        y = -exposure + 2 * z2 + 4 * abs(z2) + rng.gauss(0, 0.1)
        lines.append(f"{y},{exposure},{z1},{z2}")
    raw = "\n".join(lines).encode()
    plan = Plan(
        format="csv",
        size=len(raw),
        sha256="b" * 64,
        method="investigation",
        field="outcome",
        predictors=["exposure", "z1", "z2"],
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    c = out["fit"]["investigation"]["challenge"]
    assert c["field"] == "z2"
    assert c["estimates"][0]["term"]["high"] < 0 < out["fit"]["terms"][0]["low"]
    c["field"] = "z1"
    with pytest.raises(ValueError):
        Result.model_validate(out).verify(plan)
