"""Independent comparisons for the alternatives used by stored investigations."""

import io
import shutil
import subprocess

import pytest

from deploy.analysis.stored import analyze
from deploy.analysis.test_investigate import run
from deploy.analysis.test_outcomes import sample
from solvio.library_contract import Plan, Result


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Requires R")
@pytest.mark.parametrize("family", ["linear", "logistic", "cox", "repeated"])
def test_refinement_vs_r(tmp_path, family):
    _, out, raw = run(rows=240) if family == "linear" else sample(family)
    (tmp_path / "study.csv").write_bytes(raw)
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            r"""
    options(digits=16)
    f=commandArgs(trailingOnly=TRUE)[1]
    d=na.omit(read.csv("study.csv",na.strings=""))
    if(f=="linear") d$response=d$score
    q=quantile(d$dose, c(.25,.5,.75))
    for (type in c("alternative","adjusted","shape")) {
        eq=response ~ dose + age + arm
        if(type=="adjusted")eq=update(eq,.~.+I(age^2))
        if(type=="shape")eq=update(eq,.~.+I(dose^2))
        critical=qnorm(.975)
        alt=type=="alternative"
        if(f=="logistic"){
            model=glm(eq,data=d,family=binomial)
            V=vcov(model)
            if(alt){
                X=model.matrix(model)
                p=fitted(model)
                B=solve(crossprod(X,X*as.numeric(p*(1-p))))
                V=B%*%crossprod(X*as.numeric(d$response-p))%*%B
            }
        }else if(f=="cox"){
            library(survival)
            model=coxph(update(eq,Surv(response,event)~.),data=d,ties="breslow",robust=alt)
            V=vcov(model)
        }else if(f=="repeated"){
            d$wt=if(alt)1/ave(d$dose,d$subject_id,FUN=length) else 1
            model=lm(eq,data=d,weights=wt)
            X=model.matrix(model)
            S=rowsum(X*as.numeric(resid(model)*d$wt),d$subject_id)
            m=nrow(S)
            B=solve(crossprod(X,X*d$wt))
            V=B%*%crossprod(S)%*%B*m/(m-1)*(nrow(X)-1)/(nrow(X)-ncol(X))
            critical=qt(.975,m-1)
        }else{
            model=lm(eq,data=d)
            V=vcov(model)
            if(alt){
                X=model.matrix(model)
                B=solve(crossprod(X))
                V=B%*%crossprod(X*as.numeric(resid(model)/(1-hatvalues(model))))%*%B
            }
            critical=qt(.975,df.residual(model))
        }
        # Use raw powers and independent covariance contrasts.
        for(i in if(type=="shape") 1:3 else 1){
            z=coef(model)*0
            z["dose"]=as.integer(i!=3)
            if(type=="shape") z["I(dose^2)"]=c(q[1]+q[2],q[2]+q[3],q[3]-q[1])[i]
            ans=sum(z*coef(model))+c(0,-1,1)*critical*sqrt(drop(t(z)%*%V%*%z))
            cat(if(f %in% c("logistic","cox"))exp(ans) else ans," ")
        }
    }
    """,
            family,
        ],
        cwd=tmp_path,
        text=True,
    )
    checks = out["fit"]["investigation"]["refinement"]
    assert checks["controls"] == ["age"]
    curve = checks["shape"]
    terms = [
        checks["alternative"],
        checks["adjusted"],
        curve["lower"],
        curve["upper"],
        curve["difference"],
    ]
    actual = [t[k] for t in terms for k in ("value", "low", "high")]
    assert actual == pytest.approx(list(map(float, reference.split())), rel=1e-5, abs=1e-8)


def test_shape_identifies_reversal_and_rejects_tampering():
    rows = ["y,x,z"] + [f"{i * i + i % 3},{i},{i % 7}" for i in range(-30, 31)]
    raw = "\n".join(rows).encode()
    plan = Plan(
        format="csv",
        field="y",
        size=len(raw),
        sha256="a" * 64,
        method="investigation",
        predictors=["x", "z"],
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    checks = out["fit"]["investigation"]["refinement"]
    curve = checks["shape"]
    assert curve["lower"]["high"] < 0 < curve["upper"]["low"]
    for bad in [
        dict(kind="balanced"),
        dict(controls=["x"]),
        dict(skipped="binary"),
        dict(alternative=dict(checks["alternative"], value=2, low=1, high=3)),
        dict(shape=dict(curve, quartiles=[1, 1, 2])),
        dict(shape=dict(curve, upper=curve["lower"] | dict(label="Median to Q3"))),
    ]:
        original = checks.copy()
        checks.update(bad)
        with pytest.raises(ValueError):
            Result.model_validate(out).verify(plan)
        checks.update(original)


def test_binary_and_unidentifiable_squares_preserve_primary():
    rows = ["y,x,z,derived"] + [f"{i % 9},{i % 2},{i},{i * i}" for i in range(40)]
    raw = "\n".join(rows).encode()
    plan = Plan(
        format="csv",
        field="y",
        size=len(raw),
        sha256="a" * 64,
        method="investigation",
        predictors=["x", "z", "derived"],
        categorical=["x"],
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    checks = out["fit"]["investigation"]["refinement"]
    assert checks["skipped"] == "binary" and checks["shape"] is None
    assert checks["controls"] and checks["adjusted"] is None
    assert checks["alternative"]


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Requires R")
@pytest.mark.parametrize(
    "dataset,field,exposure,control",
    [("airquality", "Ozone", "Temp", "Wind"), ("trees", "Volume", "Girth", "Height")],
)
def test_public_shape_contrasts(tmp_path, dataset, field, exposure, control):
    """Compare with differences between fitted R predictions at empirical quartiles."""
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            r"""
    options(digits=16)
    args=commandArgs(trailingOnly=TRUE)
    source=get(args[1],asNamespace("datasets"))[args[-1]]
    write.csv(source, "inputs.csv",row.names=FALSE)
    names(source)=c("y","x","a")
    d=na.omit(source)
    m=lm(y~x+I(x^2)+a,data=d)
    q=quantile(d$x,c(.25,.50,.75))
    X=model.matrix(~x+I(x^2)+a,data.frame(x=q,a=mean(d$a)))
    L=diff(X)/diff(q)
    L=rbind(L,diff(L))
    b=L%*%coef(m)
    width=qt(.975,df.residual(m))*sqrt(diag(L%*%vcov(m)%*%t(L)))
    cat(nrow(d),t(cbind(b,b-width,b+width)))
    """,
            dataset,
            field,
            exposure,
            control,
        ],
        cwd=tmp_path,
        text=True,
    )
    raw = (tmp_path / "inputs.csv").read_bytes()
    plan = Plan(
        format="csv",
        field=field,
        size=len(raw),
        sha256="a" * 64,
        method="investigation",
        predictors=[exposure, control],
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    fit = out["fit"]
    shape = fit["investigation"]["refinement"]["shape"]
    assert min(shape[k]["low"] for k in ("lower", "upper", "difference")) > 0
    actual = [fit["used"]] + [
        shape[k][v] for k in ("lower", "upper", "difference") for v in ("value", "low", "high")
    ]
    assert actual == pytest.approx(list(map(float, reference.split())), rel=1e-8)


def test_visit_frequency_can_reverse_the_direction():
    rows = ["score,week,age,patient_id"]
    for i in range(40):
        for j in range(16 if i < 10 else 4):
            x = j % 4
            rows.append(
                f"{(2 if i < 10 else -1) * x + i % 7 + 0.01 * j},{x},{20 + i % 6},private-{i}"
            )
    raw = "\n".join(rows).encode()
    plan = Plan(
        format="csv",
        field="score",
        size=len(raw),
        sha256="a" * 64,
        method="investigation",
        predictors=["week", "age"],
        family="repeated",
        participant="patient_id",
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    fit = out["fit"]
    assert fit["terms"][0]["value"] > 0 > fit["investigation"]["refinement"]["alternative"]["value"]
    assert "private-" not in str(out)
