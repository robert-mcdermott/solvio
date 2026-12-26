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
library(splines)
s=lme(protein~ns(Time,knots=c(7,13),Boundary.knots=c(1,19)),random=~z|id,data=m,method="REML",control=lmeControl(tolerance=1e-9))
pred=predict(s,newdata=data.frame(Time=c(1,19)),level=0)
cat(diff(pred),"\\n")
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
    change, *lines = expected.strip().splitlines()
    updated = scan.study.report([scan.scan([dict(spec[0], study=True)], [], rows, True)], [spec])
    checks = updated["cohorts"][0]["endpoints"][0]
    assert checks["spline"]["curve"][-1]["estimate"] == pytest.approx(float(change), rel=2e-4)
    assert checks["cv"]["people"] == 79
    assert checks["cv"]["visits"] == len(rows)
    assert "warning" in checks["impute"]
    for stage, line in zip(["linear", "quadratic"], lines, strict=True):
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


REVIEW = [dict(SPEC[0], study=True)]


def reviewed(rows):
    checkpoint = scan.scan(REVIEW, [], rows[:143], False)
    final = scan.scan(REVIEW, [json.dumps(checkpoint)], rows[143:], True)
    assert final == scan.scan(REVIEW, [], rows, True)
    return final


def test_source_selection_independent_and_missingness():
    a = reviewed(list(data(16)))
    b = reviewed(list(data(17, 5)))
    out = scan.study.report([a, b], [REVIEW, REVIEW])
    d = out["cohorts"][0]["endpoints"][0]
    assert out["cohorts"][0] == scan.study.report([a], [REVIEW])["cohorts"][0]
    assert "patterns" not in d
    assert sum(f["people"] for f in d["cv"]["folds"]) == 200
    assert d["cv"]["visits"] == 942
    assert d["cv"]["selected"] == "quadratic"
    assert d["impute"]["draws"] == 20
    assert d["impute"]["people"] == 29
    assert d["impute"]["visits"] == 58
    last = d["impute"]["curve"][-1]
    assert last["between"] > 0
    assert ((last["high"] - last["estimate"]) / model.clinical.Z) ** 2 == pytest.approx(
        last["within"] + 1.05 * last["between"]
    )
    assert last["estimate"] == pytest.approx(d["spline"]["curve"][-1]["estimate"], abs=0.15)
    transfer = out["transfer"]
    assert transfer["selected"] == d["cv"]["selected"]
    assert transfer["standardized"] == pytest.approx(
        transfer["scores"][transfer["selected"]]["rmse"]
    )
    assert transfer["contrast"]["low"] < 0 < transfer["contrast"]["high"]
    score = transfer["scores"][transfer["selected"]]
    assert score["bias"] == pytest.approx(5, abs=0.4)
    assert score["centered"] < transfer["reference"] < score["rmse"]
    assert "constant offset" in " ".join(transfer["findings"])
    assert transfer["local"] < score["rmse"]
    assert scan.study.execute("impute", a["endpoints"][0]) == d["impute"]


def test_do_not_fill_unmeasured_times_or_missing_adjustments():
    rows = [[y, t, pid, None if t == 1 else arm] for y, t, pid, arm in data(16) if y is not None]
    d = reviewed(rows)["endpoints"][0]
    assert "warning" in scan.study.execute("impute", d)
    d = reviewed(rows + [[None, 20.0, 199.0, 1.0]])["endpoints"][0]
    assert "outside" in scan.study.execute("impute", d)["warning"]
    assert "rmse" in scan.study.execute("cv", d)
    d = reviewed([r for r in data(16) if r[1] < 4])["endpoints"][0]
    assert "warning" in scan.study.execute("spline", d)
    assert scan.study.execute("cv", d)["excluded"] == ["spline"]


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Independent fits need nlme")
def test_spline_and_out_of_fold_predictions_against_r(tmp_path):
    import hashlib

    rows = list(data(16))
    with (tmp_path / "visits.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow([*SPEC[0]["roles"], "fold"])
        for row in rows:
            key = str(int(row[2])).encode()
            writer.writerow([*row, int(hashlib.sha256(key).hexdigest()[:8], 16) % 5])
    result = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            r"""
if(!requireNamespace("nlme",quietly=TRUE))quit()
library(nlme)
library(splines)
options(digits=16)
d=na.omit(transform(read.csv("visits.csv"), z=(week-3.5)/3.5))
f=score~ns(week, knots=c(7/3,14/3), Boundary.knots=c(0,7))*arm
train=function(df) lme(f,random=~z|id,data=df,method="REML",control=lmeControl(tolerance=1e-9))
fit=train(d)
x=model.matrix(delete.response(terms(f)),data.frame(week=c(0,7,0,7),arm=c(0,0,1,1)))
v=x[4,]-x[3,]-x[2,]+x[1,]
cat(sum(v*fixef(fit)),sqrt(v%*%vcov(fit)%*%v),sqrt(getVarCov(fit)[2,2])/3.5,"\n")
for(i in 0:4) {
  held=subset(d,fold==i)
  prediction=predict(train(subset(d,fold!=i)),newdata=held,level=0)
  cat(sqrt(mean((held$score-prediction)^2)),"\n")
}
""",
        ],
        cwd=tmp_path,
        text=True,
    )
    if not result.strip():
        pytest.skip("nlme required")
    d = reviewed(rows)["endpoints"][0]
    s = scan.study.execute("spline", d)
    last = s["curve"][-1]
    folds = scan.study.execute("cv", d)["folds"]
    assert [
        last["estimate"],
        (last["high"] - last["estimate"]) / model.clinical.Z,
        s["slopeSD"],
        *(f["rmse"]["spline"] for f in folds),
    ] == pytest.approx(list(map(float, result.split())), rel=1e-4)


def test_conditional_imputation_distribution_and_order():
    # Random intercept variance 1, residual variance 1, one observed score of 2.
    # Each gap has conditional mean 1, variance 1.5 and covariance 0.5.
    n = 1_000_000
    row = dict(times=[1.0], gaps=[0.0, 2.0], nc=1, matrix=[[n, 2 * n], [2 * n, 4 * n]])
    draw = scan.study.conditional(
        row, dict(scale=[1.0, 1.0], cov=[1.0, 0.0, 0.0], var=1.0, kind="linear")
    )
    filled = draw(random.Random(348), [0.0, 0.0])
    assert filled["times"] == [0.0, 1.0, 2.0]
    m = filled["matrix"]
    assert m[0][2] == pytest.approx(2 * n)
    assert m[2][2] == pytest.approx(4 * n)
    for j in (1, 3):
        assert m[0][j] / n == pytest.approx(1, abs=0.04)
        assert m[j][j] / n - (m[0][j] / n) ** 2 == pytest.approx(1.5, abs=0.05)
    assert m[1][3] / n - m[0][1] * m[0][3] / n**2 == pytest.approx(0.5, abs=0.05)


def test_shifted_window_and_incompatible_visit_schedules():
    a = reviewed(list(data(16)))
    b = reviewed([[y, t + 1, pid, arm] for y, t, pid, arm in data(18)])
    out = scan.study.report([a, b], [REVIEW, REVIEW])["transfer"]
    assert out["contrast"] is None and out["standardized"] is None
    assert out["scores"][out["selected"]]["used"] == 771
    assert "overlapping times" in " ".join(out["findings"])


def test_partial_schedule_overflow_preserves_observed_model():
    rows = []
    for y, t, pid, arm in data(16):
        if not t:
            for j in range(25):
                rows.append([None, -25.0 + j, pid, arm])
        rows.append([y, t, pid, arm])
    d = reviewed(rows)["endpoints"][0]
    assert "warning" in scan.study.execute("impute", d)
    assert "curve" in scan.study.execute("spline", d)
    assert scan.study.execute("cv", d)["visits"] == 942


def test_single_extreme_time_is_never_used_for_extrapolation():
    rows = [[y, -1.0 if t == 0 and pid == 0 else t, pid, arm] for y, t, pid, arm in data(16)]
    d = reviewed(rows)["endpoints"][0]
    cv = scan.study.execute("cv", d)
    assert cv["omitted"] == 1 and cv["visits"] == 941
    assert cv["people"] == 200 and not cv["excluded"]
    assert sum(f["omitted"] for f in cv["folds"]) == 1


def test_third_cohort_never_changes_decision_or_threshold():
    import math

    from deploy.worker import trajectory_transfer as transfer

    a = reviewed(list(data(16)))
    b = reviewed(
        [[y + 4 + 0.4 * t if y is not None else y, t, pid, arm] for y, t, pid, arm in data(17)]
    )
    discovery = scan.study.report([a, b], [REVIEW, REVIEW])
    locked = transfer.choose(discovery, b["endpoints"][0])
    assert locked["selected"] == "drift"
    assert locked["threshold"] == 0.05
    rows = [[y + 4 + 0.4 * t if y is not None else y, t, pid, arm] for y, t, pid, arm in data(18)]
    c = scan_rows(rows)
    third = transfer.report([a, b, c], [REVIEW, REVIEW], locked=locked)["confirmation"]
    assert third["verdict"] == "supported"
    check = third["check"]
    # Independently recalculate paired losses and their participant sandwich
    # variance directly from visits with unequal numbers of measurements.
    beta = locked["model"]["beta"]
    assert locked["model"]["kind"] == "quadratic"
    intercept, slope = locked["coefficients"]
    pairs = {}
    for y, t, pid, arm in rows:
        if y is None:
            continue
        z = (t - 3.5) / 3.5
        original = y - math.sumprod(beta, [1, z, z * z, arm, z * arm, z * z * arm])
        adjusted = original - intercept - slope * z
        pairs.setdefault(pid, []).append(original**2 - adjusted**2)
    n = sum(map(len, pairs.values()))
    mean = sum(map(sum, pairs.values())) / n
    se = (
        math.sqrt(
            sum((sum(p) - len(p) * mean) ** 2 for p in pairs.values())
            * len(pairs)
            / (len(pairs) - 1)
        )
        / n
    )
    assert check["reduction"]["estimate"] == pytest.approx(mean)
    assert check["reduction"]["high"] == pytest.approx(mean + model.clinical.Z * se)
    reversed_c = scan_rows(list(data(18, -4)))
    negative = transfer.report([a, b, reversed_c], [REVIEW, REVIEW], locked=locked)["confirmation"]
    assert negative["verdict"] == "worse"
    assert negative["protocol"] == third["protocol"]
    with pytest.raises(ValueError, match="registered"):
        transfer.report([a, b, c], [REVIEW, REVIEW], locked=dict(locked, threshold=0))
    small = scan_rows(rows[:145])
    assert (
        transfer.confirm(locked, small["endpoints"][0], discovery["cohorts"][0]["endpoints"][0])[
            "verdict"
        ]
        == "withheld"
    )


def test_no_recalibration_without_deterioration():
    a = reviewed(list(data(16)))
    b = reviewed(list(data(17)))
    c = scan_rows(list(data(18, 6)))
    result = scan.transfer.report([a, b, c], [REVIEW, REVIEW])["confirmation"]
    assert result["verdict"] == "unchanged"
    assert result["check"]["gain"] == 0
    assert result["protocol"]["strategies"] == {}
