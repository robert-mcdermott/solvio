"""Compare the multi-step estimates with independent fits in base R."""

import io
import shutil
import subprocess

import pytest

from deploy.analysis.library import Unsupported
from deploy.analysis.stored import analyze
from solvio.library_contract import Plan, Result


def run(rows=80, sparse=False, missing=True):
    lines = ["score,dose,age,arm"]
    for i in range(1, rows + 1):
        age = 20 + i % 17
        dose = i % 11 + age
        group = int(i % 2 if not sparse else i <= 4)
        y = 2 * dose - 4 * age + group * (dose - 22) + i % 5
        values = [y, dose, age, "B" if group else "A"]
        if missing:
            for j, k in enumerate((13, 19, 7, 23)):
                if i % k == 0:
                    values[j] = ""
        lines.append(",".join(map(str, values)))
    raw = "\n".join(lines).encode()
    plan = Plan(
        format="csv",
        field="score",
        sha256="a" * 64,
        size=len(raw),
        method="investigation",
        predictors=["dose", "age", "arm"],
        categorical=["arm"],
        subgroup="arm",
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    return plan, out, raw


def test_guardrails_and_scenarios():
    plan, out, _ = run(sparse=True, missing=False)
    checks = out["fit"]["investigation"]
    assert checks["withheld"] == "sparse" and not checks["interaction"]
    assert [s["kind"] for s in checks["scenarios"]] == ["influence"]
    with pytest.raises(Unsupported, match="investigation_rows"):
        run(rows=10)
    for changes in [dict(subgroup="dose"), dict(categorical=[]), dict(method="regression")]:
        with pytest.raises(ValueError):
            Plan.model_validate({**plan.model_dump(), **changes})


def test_result_verifier_rejects_inconsistent_comparisons():
    plan, out, _ = run()
    checks = out["fit"]["investigation"]
    assert checks["coding"] == [dict(field="arm", reference="A", comparison="B")]
    for key, bad in (
        ("available", 1),
        ("missing", [0] * 4),
        ("omitted", checks["omitted"][::-1]),
        ("scenarios", checks["scenarios"][1:]),
        ("interaction", None),
    ):
        fit = dict(out["fit"], investigation=dict(checks, **{key: bad}))
        with pytest.raises(ValueError):
            Result.model_validate(dict(out, fit=fit)).verify(plan)
    checks["interaction"]["difference"]["value"] = 0
    with pytest.raises(ValueError):
        Result.model_validate(out).verify(plan)


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Independent reference requires R")
def test_complete_investigation_against_r(tmp_path):
    _, out, raw = run()
    (tmp_path / "inputs.csv").write_bytes(raw)
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
      options(digits=16)
      d=read.csv("inputs.csv",na.strings="")
      c=d[complete.cases(d),]
      slope=function(m,t="dose")cat(coef(m)[t],confint(m,t)," ")
      m=lm(score~dose+age+arm,c)
      slope(m)
      slope(lm(score~dose,d))
      slope(lm(score~dose,c))
      slope(lm(score~dose+arm,c))
      slope(lm(score~dose+age,c))
      g=lm(score~dose*arm+age,c)
      slope(g)
      slope(lm(score~dose*relevel(factor(arm),"B")+age,c))
      slope(g,"dose:armB")
      a=subset(d,!is.na(score)&!is.na(dose)&!is.na(arm))
      for(q in c(.25,.75)){
        b=a
        b$age[is.na(b$age)]=quantile(a$age,q,na.rm=TRUE)
        cat(coef(lm(score~dose+age+arm,b))["dose"]," ")
      }
      u=subset(d,is.na(score)&!is.na(age)&!is.na(arm)&!is.na(dose))
      for(k in c(-1,1)){
        u$score=predict(m,u)+k*sigma(m)
        cat(coef(lm(score~dose+age+arm,rbind(c,u)))["dose"]," ")
      }
      cat(coef(lm(score~dose+age+arm,c[-which.max(cooks.distance(m)),]))["dose"])
    """,
        ],
        text=True,
        cwd=tmp_path,
    )
    fit = out["fit"]
    checks = fit["investigation"]
    g = checks["interaction"]
    terms = [
        fit["terms"][0],
        checks["pair"],
        checks["common"],
        *checks["omitted"],
        g["first"],
        g["second"],
        g["difference"],
    ]
    actual = [t[k] for t in terms for k in ("value", "low", "high")] + [
        s["slope"] for s in checks["scenarios"]
    ]
    assert actual == pytest.approx([float(v) for v in reference.split()], rel=1e-8, abs=1e-9)
