"""Independent R references for linked trajectories and time-updated exposure."""

import io
import random
import shutil
import subprocess

import numpy as np
import pytest

from deploy.analysis.curves import Blocks, trajectories
from deploy.analysis.library import Unsupported
from deploy.analysis.stored import analyze
from solvio.library_contract import Plan, Result


def linked(curve=False, future=10000):
    rng = random.Random(71)
    people = ["subject_id,age,follow_up_days,death"]
    visits = ["subject_id,day,marker"]
    for i in range(100):
        age = rng.randint(20, 80)
        end = rng.randint(2, 12)
        people.append(f"{i},{age},{end},{int(i % 3 != 0)}")
        intercept = rng.gauss(0, 3)
        slope = rng.gauss(0, 1)
        for day in (0, 1, 3, 5, 8, 12):
            marker = rng.gauss(0, 1)
            if curve:
                marker += 3 + age * 0.4 + intercept + slope * (day - 6) + day * 0.7 - day**2 * 0.12
                if day > 0 and (i + day) % 6 == 0:
                    marker = ""
            elif day >= end:
                marker = future
            elif i % 4 == 0 and day == 1:
                marker = ""
            visits.append(f"{i},{day},{marker}")
    tables = ["\n".join(t).encode() for t in (people, visits)]
    spec = dict(format="csv", sha256="a" * 64, size=len(tables[0]))
    spec["other"] = dict(format="csv", sha256="b" * 64, size=len(tables[1]))
    params = (
        dict(
            field="marker",
            family="repeated",
            unit="visit",
            participant="subject_id",
            predictors=["day", "age"],
        )
        if curve
        else dict(
            field="follow_up_days",
            unit="updated",
            family="cox",
            event="death",
            predictors=["marker", "age"],
        )
    )
    plan = Plan(**spec, **params, visit="day", key="subject_id", method="investigation")
    out = analyze(plan.model_dump(), [io.BytesIO(t) for t in tables])
    Result.model_validate(out).verify(plan)
    return out["fit"]["investigation"], tables, plan


def test_updated_excludes_future_and_endpoint_measurements():
    checks, tables, plan = linked()
    u = checks["updated"]
    assert u == linked(future=-777)[0]["updated"]
    assert u["missing"] == 25 and u["ignored"] >= 100
    with pytest.raises(ValueError):
        Plan(**(plan.model_dump() | dict(visit="month")))
    with pytest.raises(Unsupported, match="updated"):
        analyze(
            plan.model_dump(),
            [
                io.BytesIO(tables[0]),
                io.BytesIO(
                    b"subject_id,day,marker\n"
                    + b"\n".join(
                        row
                        for row in tables[1].splitlines()[1:]
                        if row.split(b",")[1] in [b"0", b"12"]
                    )
                ),
            ],
        )


def test_trajectory_selection_and_pooling():
    checks, _, _ = linked(True)
    m = checks["longitudinal"]
    model = m["trajectory"]
    assert model == linked(True)[0]["longitudinal"]["trajectory"]
    chosen = model["candidates"][model["selected"]]
    assert chosen["curved"] and chosen["slope"] and model["slopeSD"] > 0
    assert len(model["curve"]) == 21 and m["gaps"] > 0
    assert model["pooled"]["draws"] == 20 and model["pooled"]["between"] > 0
    assert model["pooled"]["effect"]["high"] < 0


@pytest.mark.parametrize("curve", [True, False])
def test_against_nlme_and_survival(curve, tmp_path):
    if not shutil.which("Rscript"):
        pytest.skip("Independent comparison requires R")
    checks, tables, _ = linked(curve)
    for filename, table in zip(("people", "visits"), tables, strict=True):
        (tmp_path / filename).write_bytes(table)
    code = """
    options(digits=16)
    a=read.csv("people")
    b=read.csv("visits")
    """
    if curve:
        m = checks["longitudinal"]["trajectory"]
        p = m["pooled"]
        code += """
        library(nlme)
        d=na.omit(merge(a,b))
        d$elapsed=d$day-6
        f=lme(marker~elapsed+age+I(elapsed^2),random=~elapsed|subject_id,data=d)
        beta=fixef(f)[2]
        cat(beta,beta+qnorm(c(.025,.975))*sqrt(vcov(f)[2,2]),sqrt(getVarCov(f)[2,2]),
            AIC(update(f,method="ML")),predict(f,newdata=data.frame(age=mean(d$age),elapsed=c(-6,0,6)),level=0))
        """
        code += f"""
        W={p["within"]}
        B={p["between"]}
        T=W+(1+1/20)*B
        cat(" ",qt(.975,19*(T/(1.05*B))^2)*sqrt(T))
        """
        effect = m["effect"]
        expected = [
            effect["value"],
            effect["low"],
            effect["high"],
            m["slopeSD"],
            m["candidates"][m["selected"]]["aic"],
            *(m["curve"][i]["value"] for i in [0, 10, 20]),
            p["effect"]["high"] - p["effect"]["value"],
        ]
    else:
        code += """
        library(survival)
        d=tmerge(a,a,id=subject_id,event=event(follow_up_days,death))
        d=tmerge(d,b,id=subject_id,level=tdc(day,marker))
        f=coxph(Surv(tstart,tstop,event)~level+age,d,ties="breslow")
        cat(exp(coef(f)[1]),exp(confint(f)[1,]),nrow(d))
        """
        effect = checks["updated"]["effect"]
        expected = [effect["value"], effect["low"], effect["high"], checks["updated"]["intervals"]]
    ref = subprocess.check_output(["Rscript", "--vanilla", "-e", code], cwd=tmp_path, text=True)
    assert np.fromstring(ref, sep=" ") == pytest.approx(expected, rel=1e-4)


def test_shared_effects_match_dense_covariance_with_an_absent_participant():
    ids = np.array([0, 0, 0, 2, 2, 3])
    time = np.array([-1.0, 0.0, 0.9, -0.3, 0.5, 1.0])
    blocks = Blocks(ids, time, 4)
    z = np.column_stack([np.ones(len(time)), time])
    covariance = np.array([[1.2, -0.3], [-0.3, 0.5]])
    dense = np.eye(len(ids)) + (z @ covariance @ z.T) * (ids[:, None] == ids)
    assert blocks.solve(z, (1.2, -0.3, 0.5)) == pytest.approx(np.linalg.solve(dense, z))
    assert blocks.conditional((1.2, -0.3, 0.5))[-1] == pytest.approx(np.linalg.slogdet(dense)[1])


def test_sparse_clock_does_not_select_unidentifiable_curvature_or_random_slopes():
    ids = np.repeat(np.arange(30), 2)
    time = np.tile([0.0, 7.0], 30)
    y = ids + time + np.sin(4 * ids + time)
    result = trajectories(y, time[:, None], ids, time, 0, np.isfinite(y), np.isnan(y))
    assert len(result["candidates"]) == 1 and not result["candidates"][0]["slope"]
    assert not result["candidates"][0]["curved"] and "pooled" not in result
