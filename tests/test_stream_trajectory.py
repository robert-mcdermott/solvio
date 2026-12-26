import csv
import json
import random
import shutil
import subprocess

import pytest

from deploy.worker import trajectory as model
from solvio import endpoint_scan as scan
from solvio.compute_backend import PolicyError

SPEC = scan.discover(["score", "week", "id", "arm"], "trajectoryAuto", ["score", "arm"])


def data(seed, shift=0.0):
    rand = random.Random(seed)
    for i in range(200):
        a = i % 2
        slope = rand.gauss(0.4, 0.33)
        base = rand.gauss(5, 2) + slope
        for t in (0, 1, 3, 4, 7):
            y = base + t * (slope + a * 0.28) - a * 0.12 * t * t + rand.gauss(0, 1) + shift
            yield [None if i % 7 == 0 and t >= 4 else y, float(t), float(i), float(a)]


def scan_rows(rows):
    first = scan.scan(SPEC, [], rows[:143], False)
    g = scan.scan(SPEC, [json.dumps(first)], rows[143:], True)
    assert g == scan.scan(SPEC, [], rows, True)
    return g


def test_validation():
    g = scan_rows(list(data(16)))
    b = scan_rows(list(data(17, 1)))
    report = model.report([g, b], [SPEC, SPEC])
    train = report["cohorts"][0]["endpoints"][0]
    assert train["retained"]["people"] == 171
    assert train["quadratic"]["curvature"]["high"] < 0
    assert train["incomplete"] == 29
    assert "subject" not in json.dumps(g)
    assert report["validation"]["used"] == 942
    for key in ("linear", "quadratic"):
        beta = train[key]["beta"]
        errors = []
        for y, t, _, arm in data(17, 1):
            if y is None:
                continue
            z = (t - 3.5) / 3.5
            x = [1, z, z * z] if key == "quadratic" else [1, z]
            errors.append(
                (y - sum(b * v for b, v in zip(beta, x + [arm * u for u in x], strict=True))) ** 2
            )
        assert report["validation"][key] == pytest.approx((sum(errors) / len(errors)) ** 0.5)
    assert report["validation"]["linear"] > report["validation"]["quadratic"]


@pytest.mark.skipif(not shutil.which("Rscript"), reason="R required")
def test_nlme(tmp_path):
    rows = list(data(16))
    with (tmp_path / "visits.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow(SPEC[0]["roles"])
        writer.writerows(rows)
    result = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
if(!requireNamespace("nlme",quietly=TRUE))quit()
library(nlme)
options(digits=16)
d=transform(read.csv("visits.csv"),z=(week-3.5)/3.5)
for (k in 1:3) {
  df=if(k==3)subset(d,id%%7!=0) else na.omit(d)
  form=if(k==2) score~(z+I(z^2))*arm else score~z*arm
  fit=lme(form,random=~z|id,data=df,method="REML",control=lmeControl(tolerance=1e-9))
  v=as.matrix(getVarCov(fit))
  idx=length(fixef(fit))
  cat(fixef(fit)[idx],summary(fit)$tTable[idx,2],sqrt(v[2,2])/3.5,sigma(fit)^2)
  cat("\\n")
}
""",
        ],
        cwd=tmp_path,
        text=True,
    )
    if not result.strip():
        pytest.skip("nlme required")
    g = scan_rows(rows)
    out = model.report([g], [SPEC])["cohorts"][0]["endpoints"][0]
    for key, line in zip(model.STAGES, result.strip().splitlines(), strict=True):
        fit = out[key]
        assert "effect" in fit, fit
        e = fit.get("curvature", fit["effect"])
        unit = 3.5 ** (2 if key == "quadratic" else 1)
        assert [
            e["estimate"] * unit,
            (e["high"] - e["estimate"]) * unit / model.clinical.Z,
            fit["slopeSD"],
            fit["residual"],
        ] == pytest.approx(list(map(float, line.split())), rel=1e-4)


def test_guards():
    with pytest.raises(PolicyError):
        scan.discover(["id", "score", "month", "day"], "trajectoryAuto", ["score"])
    with pytest.raises(PolicyError):
        scan.scan(SPEC, [], list(reversed(list(data(123)))), True)
    with pytest.raises(PolicyError):
        scan.scan(SPEC, [], [[1.0, float(t), 1.0, 0.0] for t in range(25)], True)
    g = scan_rows(list(data(30))[:145])
    assert "warning" in model.execute("linear", g["endpoints"][0]["rows"])


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Independent check requires R")
def test_irregular_public_series(tmp_path):
    expected = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
if(!requireNamespace("nlme",quietly=TRUE))quit()
library(nlme)
options(digits=16)
m=transform(as.data.frame(Milk),id=as.numeric(Cow),z=(Time-10)/9)
m=m[order(m$id,m$Time),]
write.csv(m,"milk.csv",row.names=FALSE)
for (formula in list(protein~z,protein~z+I(z^2))) {
  fit=lme(formula,random=~z|id,data=m,method="REML",control=lmeControl(tolerance=1e-9))
  cat(tail(fixef(fit),1),sqrt(getVarCov(fit)[2,2])/9,sigma(fit)^2,"\\n")
}
""",
        ],
        cwd=tmp_path,
        text=True,
    )
    if not expected.strip():
        pytest.skip("R nlme required")
    spec = scan.discover(["protein", "time", "id"], "trajectoryAuto", ["protein"])
    with (tmp_path / "milk.csv").open() as f:
        rows = [[float(r[k]) for k in ("protein", "Time", "id")] for r in csv.DictReader(f)]
    group = scan.scan(spec, [], rows, True)
    endpoint = model.report([group], [spec])["cohorts"][0]["endpoints"][0]
    assert endpoint["participants"] == 79
    for stage, line in zip(["linear", "quadratic"], expected.strip().splitlines(), strict=True):
        fit = endpoint[stage]
        assert [fit["beta"][-1], fit["slopeSD"], fit["residual"]] == pytest.approx(
            list(map(float, line.split())), rel=2e-4
        )


def test_validation_does_not_extrapolate_or_leak():
    a = scan_rows(list(data(16)))
    b = scan_rows([[y, t + 20, pid, arm] for y, t, pid, arm in data(17)])
    out = model.report([a, b], [SPEC, SPEC])
    assert "warning" in out["validation"]
    assert out["cohorts"][0] == model.report([a], [SPEC])["cohorts"][0]
