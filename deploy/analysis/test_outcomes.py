"""Independent references for stored binary, time-to-event and repeated-row analyses."""

import io
import random
import shutil
import subprocess

import pytest

from deploy.analysis.library import Unsupported
from deploy.analysis.stored import analyze
from solvio.library_contract import Plan, Result


def sample(family, fault=None):
    rng = random.Random(212)
    spec = dict(logistic={}, cox=dict(event="event"), repeated=dict(participant="subject_id"))[
        family
    ]
    rows = ["response,dose,age,arm,event,subject_id"]
    for i in range(240):
        dose = rng.randint(1, 12)
        age = rng.randint(20, 75)
        arm = i % 2
        event = int(rng.random() < 0.25 + 0.03 * dose)
        if fault == "separated":
            event = int(dose > 6)
        elif fault == "coding":
            event = 2
        elif fault == "rare":
            event = int(i == 1)
        response = dict(
            logistic=event,
            cox=rng.randint(1, 24),
            repeated=0.5 * dose + 5 * arm + 0.1 * age + rng.random() + i % 7,
        )[family]
        if fault == "time":
            response = 0
        rows.append(
            ",".join(
                map(
                    str,
                    [
                        response if i % 19 else "",
                        dose,
                        age if i % 13 else "",
                        arm,
                        event,
                        i if fault == "unique" else f"private-{i % 67}",
                    ],
                )
            )
        )
    raw = "\n".join(rows).encode()
    plan = Plan(
        format="csv",
        sha256="b" * 64,
        size=len(raw),
        method="investigation",
        field="response",
        predictors=["dose", "age", "arm"],
        categorical=["arm"],
        subgroup="arm",
        family=family,
        **spec,
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    return plan, out, raw


@pytest.mark.parametrize(
    "family,fault,error",
    [
        ("logistic", "separated", "unstable_model"),
        ("logistic", "coding", "event_code"),
        ("logistic", "rare", "few_events"),
        ("cox", "time", "time"),
        ("cox", "coding", "event_code"),
        ("repeated", "unique", "few_clusters"),
    ],
)
def test_unsuitable_designs(family, fault, error):
    with pytest.raises(Unsupported, match=error):
        sample(family, fault)


@pytest.mark.parametrize("family", ["logistic", "cox", "repeated"])
def test_diagnostics_and_contract(family):
    plan, out, _ = sample(family)
    fit = out["fit"]
    investigation = fit["investigation"]
    assert "private-" not in str(out)
    assert len(investigation["scenarios"]) == (3 if family == "cox" else 5)
    assert investigation["interaction"]
    diag = investigation["diagnostics"]
    assert diag["family"] == family
    if family == "repeated":
        assert diag["participants"] == 67
        assert investigation["scenarios"][-1]["rows"] < fit["used"] - 1
        diag["participants"] = fit["used"]
    else:
        assert fit["terms"][0]["low"] > 0
        diag["events"] = fit["used"] + 1
    with pytest.raises(ValueError):
        Result.model_validate(out).verify(plan)
    with pytest.raises(ValueError):
        Plan.model_validate(dict(plan.model_dump(), event="dose"))


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Independent reference requires R")
@pytest.mark.parametrize("family", ["logistic", "cox", "repeated"])
def test_investigation_vs_r(family, tmp_path):
    _, out, raw = sample(family)
    (tmp_path / "inputs.csv").write_bytes(raw)
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
    options(digits=16)
    f=commandArgs(trailingOnly=T)[1]
    d=na.omit(read.csv("inputs.csv"))
    for (interaction in c(FALSE,TRUE)) {
        rhs=if (interaction) "dose*arm+age" else "dose+age+arm"
        eq=as.formula(paste("response ~",rhs))
        if (f=="logistic") {
            model=glm(eq,data=d,family=binomial)
            V=vcov(model)
            if(!interaction)cat(mean((d$response-fitted(model))^2)," ")
        } else if(f=="cox") {
            library(survival)
            model=coxph(update(eq,Surv(response,event)~.), data=d,ties="breslow",x=T)
            V=vcov(model)
            if(!interaction)cat(cox.zph(model, transform="log")$table["dose","p"]," ")
        } else {
            model=lm(eq,data=d)
            X=model.matrix(model)
            n=nrow(X)
            k=ncol(X)
            S=rowsum(X*resid(model),d$subject_id)
            m=nrow(S)
            bread=solve(crossprod(X))
            V=bread %*% crossprod(S) %*% bread * (m/(m-1))*((n-1)/(n-k))
        }
        for (term in if(interaction)"dose:arm" else "dose") {
            width=sqrt(V[term,term]) * if(f=="repeated")qt(.975,m-1) else qnorm(.975)
            vals=coef(model)[term]+c(0,-1,1)*width
            cat(if(f=="repeated")vals else exp(vals)," ")
        }
    }
    """,
            family,
        ],
        cwd=tmp_path,
        text=True,
    )
    fit = out["fit"]
    checks = fit["investigation"]
    actual = [
        t[k]
        for t in (fit["terms"][0], checks["interaction"]["difference"])
        for k in ("value", "low", "high")
    ]
    if family != "repeated":
        actual.insert(0, checks["diagnostics"]["ph" if family == "cox" else "brier"])
    assert actual == pytest.approx([float(v) for v in reference.split()], rel=1e-5, abs=1e-8)


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Independent reference requires R")
def test_public_data_reference_fits(tmp_path):
    """Numerical cross-checks only. The three example specifications are not clinical guidance."""
    check = subprocess.run(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
        if(!all(sapply(c("MASS","survival","nlme"), requireNamespace, quietly=TRUE))) quit(status=42)
        library(survival)
        options(digits=16)
        birth=MASS::birthwt[c("low","smoke","age","lwt")]
        write.csv(birth,"logistic.csv",row.names=FALSE)
        cat(exp(coef(glm(low~smoke+age+lwt, family=binomial, data=birth))[-1]),"\n")
        follow=transform(lung,event=as.integer(status==2))[c("time","event","age","sex","ph.ecog")]
        write.csv(follow,"cox.csv",row.names=FALSE)
        cat(exp(coef(coxph(Surv(time,event)~age+sex+ph.ecog, data=follow,ties="breslow"))),"\n")
        visits=transform(as.data.frame(nlme::Orthodont),Sex=relevel(Sex,"Female"))
        write.csv(visits,"repeated.csv",row.names=FALSE)
        cat(coef(lm(distance~age+Sex,data=visits))[-1],"\n")
        """,
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    if check.returncode == 42:
        pytest.skip(
            "Install recommended R packages MASS, survival and nlme to check public datasets"
        )
    check.check_returncode()
    designs = [
        ("logistic", "low", ["smoke", "age", "lwt"], ["smoke"], {}),
        ("cox", "time", ["age", "sex", "ph.ecog"], ["sex"], {"event": "event"}),
        ("repeated", "distance", ["age", "Sex"], ["Sex"], {"participant": "Subject"}),
    ]
    for (family, field, predictors, categorical, spec), reference in zip(
        designs, check.stdout.splitlines(), strict=True
    ):
        raw = (tmp_path / (family + ".csv")).read_bytes()
        plan = Plan(
            format="csv",
            sha256="d" * 64,
            size=len(raw),
            method="investigation",
            field=field,
            predictors=predictors,
            categorical=categorical,
            family=family,
            **spec,
        )
        out = analyze(plan.model_dump(), [io.BytesIO(raw)])
        Result.model_validate(out).verify(plan)
        actual = [t["value"] for t in out["fit"]["terms"]]
        assert actual == pytest.approx([float(x) for x in reference.split()], rel=1e-6)


@pytest.mark.parametrize("family", ["logistic", "cox", "repeated"])
def test_common_population_revision(family):
    old, first, raw = sample(family)
    previous = old.model_dump(include={"predictors", "categorical", "subgroup"})
    plan = Plan.model_validate(
        dict(old.model_dump(), previous=previous, predictors=["dose", "arm"])
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    prior = first["fit"]
    comparison = out["fit"]["investigation"]["comparison"]
    assert comparison["used"] == comparison["shared"] == prior["used"] < out["fit"]["used"]
    assert comparison["estimate"] == comparison["before"] == prior["terms"][0]
    assert comparison["after"]["value"] == pytest.approx(
        prior["investigation"]["omitted"][0]["value"]
    )
