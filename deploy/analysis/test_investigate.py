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


def test_replacement_refits_both_adjustment_sets_on_common_rows():
    import numpy as np

    from solvio.access import Attachment

    original, first, raw = run()
    # Both the old and new adjustments have distinct missing records.
    lines = [
        row + (",bmi" if i == 0 else "," + (str(i % 8 + 20) if i % 11 else ""))
        for i, row in enumerate(raw.decode().splitlines())
    ]
    raw = "\n".join(lines).encode()
    original = original.model_copy(update={"size": len(raw)})
    first = analyze(original.model_dump(), [io.BytesIO(raw)])
    previous = original.model_dump(include={"predictors", "categorical", "subgroup"})
    plan = Plan.model_validate(
        dict(
            original.model_dump(),
            previous=previous,
            predictors=["dose", "bmi"],
            categorical=[],
            subgroup=None,
        )
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    check = out["fit"]["investigation"]["comparison"]
    assert check["estimate"] == first["fit"]["terms"][0]
    numeric = np.array(
        [
            [float(v) if v else np.nan for v in row.replace("A", "0").replace("B", "1").split(",")]
            for row in lines[1:]
        ]
    )
    common = numeric[~np.isnan(numeric).any(axis=1)]
    assert check["shared"] == len(common) < min(check["used"], out["fit"]["used"])
    for label, indices in [("before", [1, 2, 3]), ("after", [1, 4])]:
        design = np.column_stack([np.ones(len(common)), common[:, indices]])
        assert check[label]["value"] == pytest.approx(
            np.linalg.lstsq(design, common[:, 0], rcond=None)[0][1]
        )

    def save(report):
        terms = report["fit"]["terms"]
        return Attachment.model_validate(
            dict(
                storedPlan=report["plan"],
                storedFit=report["fit"],
                inspection=dict(
                    name="visit.csv",
                    id="00000000-0000-0000-0000-000000000001",
                    number=1,
                    sha256="a" * 64,
                ),
                name="summary.txt",
                text="summary",
                chart=dict(
                    title="Analysis",
                    axis="Estimates",
                    synthetic=False,
                    rows=[dict(label=t["label"], value=t["value"]) for t in terms],
                ),
            )
        )

    parent = save(first).model_dump()
    child = save(out)
    assert child.matches_investigation(parent)
    parent["inspection"]["number"] = 2
    assert not child.matches_investigation(parent)
    parent["inspection"]["number"] = 1
    parent["storedFit"]["terms"][0].update(value=20.0, low=19.0, high=21.0)
    assert not child.matches_investigation(parent)
    check["shared"] = 0
    with pytest.raises(ValueError):
        save(out)


def test_drop_all_adjustments_and_reject_changed_exposure():
    original, first, raw = run()
    previous = original.model_dump(include={"predictors", "categorical", "subgroup"})
    args = dict(
        original.model_dump(), previous=previous, predictors=["dose"], categorical=[], subgroup=None
    )
    plan = Plan.model_validate(args)
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    assert out["fit"]["terms"][0] == first["fit"]["investigation"]["pair"]
    assert (
        out["fit"]["investigation"]["comparison"]["after"]
        == first["fit"]["investigation"]["common"]
    )
    # A first unadjusted objective is valid, but cannot claim to be a refit.
    initial = Plan.model_validate({**args, "previous": None})
    first_fit = analyze(initial.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(first_fit).verify(initial)
    assert first_fit["fit"]["investigation"]["comparison"] is None
    assert first_fit["fit"]["terms"] == out["fit"]["terms"]
    for patch in [dict(predictors=["age"]), dict(predictors=["dose", "arm"]), dict(predictors=[])]:
        with pytest.raises(ValueError):
            Plan.model_validate({**args, **patch})


def test_refit_keeps_join_even_after_last_partner_term_dropped_and_withholds_sparse_overlap():
    rows = ["id,y,x,z,age"]
    for i in range(40):
        rows.append(
            f"{i},{(i * 13) % 19},{i % 7},{i % 4 if i < 25 else ''},{i % 5 if i >= 16 else ''}"
        )
    raw = "\n".join(rows).encode()
    other = ("id,arm\n" + "\n".join(f"{i},{i % 2}" for i in range(39))).encode()
    plan = Plan(
        field="y",
        predictors=["x", "z"],
        method="investigation",
        format="csv",
        size=len(raw),
        sha256="a" * 64,
        key="id",
        other=dict(format="csv", size=len(other), sha256="b" * 64),
        previous=dict(predictors=["x", "age"], categorical=[]),
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw), io.BytesIO(other)])
    Result.model_validate(out).verify(plan)
    fit = out["fit"]
    check = fit["investigation"]["comparison"]
    assert (fit["left_only"], fit["used"], check["used"], check["shared"]) == (1, 25, 23, 9)
    assert check["before"] is check["after"] is None


def compare_sites(sites, *, repeated=False, constant_first=False):
    lines = ["score,dose,hospital,participant_id"]
    for i, site in enumerate(sites):
        dose = 1 if constant_first and i < 20 else i % 7
        outcome = 2 * dose + i % 5 if site != "hidden-empty" else ""
        lines.append(f"{outcome},{dose},{site},{i // 2}")
    raw = "\n".join(lines).encode()
    plan = Plan(
        format="csv",
        field="score",
        sha256="a" * 64,
        size=len(raw),
        method="investigation",
        predictors=["dose"],
        site="hospital",
        family="repeated" if repeated else None,
        participant="participant_id" if repeated else None,
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    Result.model_validate(out).verify(plan)
    assert "hidden-" not in str(out)
    return plan, out, out["fit"]["investigation"]["sites"]


def test_sparse_sites_and_empty_rows_are_accounted_for():
    _, _, checks = compare_sites(
        ["hidden-A"] * 20 + ["hidden-B"] * 16 + ["hidden-C"] * 4 + ["hidden-empty"] * 2,
        constant_first=True,
    )
    assert not checks["heterogeneity"]
    rows = checks["rows"]
    assert rows[0]["local"] == "variation"
    assert rows[2]["local"] == "few"
    assert checks["profiles"][2]["summaries"] == []
    assert checks["profiles"][3]["missing"] == [2, 0]
    assert rows[3] == dict(local="few", omitted="empty", used=0, total=2)
    assert all(isinstance(r["omitted"], dict) for r in rows[:3])


def test_sites_verify_coverage_and_heterogeneity():
    plan, out, checks = compare_sites(["hidden-A"] * 27 + ["hidden-B"] * 24 + ["hidden-C"] * 29)
    h = checks["heterogeneity"]
    assert h["df"] == 2
    for obj, field, bad in [
        (h, "q", 100),
        (h, "i2", 99),
        (h, "df", 1),
        (h, "p", 0.43),
        (checks, "rows", checks["rows"][1:]),
        (checks, "profiles", None),
        (checks["profiles"][0], "available", 1),
        (checks["profiles"][0], "missing", [0, 1]),
        (checks["profiles"][0], "summaries", [[3, 1, 2], [0, 1, 2]]),
        (checks["profiles"][0], "inclusive", "few"),
        (checks["rows"][0]["local"], "se", 0.1),
        (checks["rows"][1], "total", 28),
        (checks["rows"][0], "omitted", "few"),
    ]:
        old, obj[field] = obj[field], bad
        with pytest.raises(ValueError):
            Result.model_validate(out).verify(plan)
        obj[field] = old
    for field in ("score", "dose"):
        with pytest.raises(ValueError):
            Plan.model_validate({**plan.model_dump(), "site": field})


def test_site_membership_is_mandatory_and_clusters_cannot_straddle_sites():
    for values, reason in [
        ([""] + ["A"] * 36, "site_id"),
        (["A"] * 30, "site_count"),
        (list(range(21)) * 2, "site_count"),
        (["A"] * 23 + ["B"] * 23, "site_participant"),
    ]:
        with pytest.raises(Unsupported, match=reason):
            compare_sites(values, repeated=True)


def test_case_mix_and_missing_adjustments_are_checked_on_matched_sites():
    from solvio.site_review import answer
    from solvio.stored_evidence import describe

    lines = ["score,dose,adjustment,category,hospital"]
    for site in range(2):
        for j in range(80):
            dose = 10 * site + j % 9
            adjustment = 2 * dose + (j % 5) if site else j % 5
            score = dose - 2 * adjustment + (j % 4)
            category = "A" if j % 4 <= site else "B"
            z = "" if site and j % 5 == 1 else adjustment
            lines.append(f"{score},{dose},{z},{category},hidden-{site}")
    raw = "\n".join(lines).encode()
    plan = Plan(
        format="csv",
        field="score",
        sha256="a" * 64,
        size=len(raw),
        method="investigation",
        predictors=["dose", "adjustment", "category"],
        categorical=["category"],
        site="hospital",
    )
    out = analyze(plan.model_dump(), [io.BytesIO(raw)])
    result = Result.model_validate(out)
    result.verify(plan)
    sites = result.fit.investigation.sites
    assert sites.profiles[0].summaries[-1] == 0.75
    assert sites.profiles[1].available == 80 and sites.rows[1].used == 64
    assert sites.profiles[1].crude.value < 0 < sites.rows[1].local.value
    saved = {"storedPlan": plan.model_dump(), "storedFit": out["fit"]}
    text = answer(saved)
    assert "Population and measurement" not in answer(saved, "Which site drives the result?")
    missing = answer(saved, "Could missing data explain this?")
    assert "16/80" in missing and "Cochran" not in missing
    assert "interquartile ranges" in answer(saved, "Are measurements comparable across sites?")
    assert "reversed the point estimate at site 2" in text
    assert (
        "16/80" in text and "interquartile ranges do not overlap" in text and "hidden-" not in text
    )
    public = describe(plan, result.fit)["detail"]
    assert "dose" not in public and "category" not in public and "hidden-" not in public
    sites.profiles[1].summaries[-1] = 0.987654
    with pytest.raises(ValueError):
        result.verify(plan)


def linked_fit():
    # Some outcomes and baseline values have no partner. One group is deliberately small.
    a = ["subject_id,score"]
    b = ["subject_id,dose,age,weight,marker"]
    for i in range(152):
        age = 22 + i % 35
        dose = age + i % 9
        if i < 145:
            a.append(f"private-{i},{2 * dose - 4 * age + i % 7}")
        if i >= 18:
            weight = "" if i % 20 == 0 else 53 + i % 13
            b.append(f"private-{i},{dose},{age},{weight},{(i % 11) ** 2}")
    raw = ["\n".join(lines).encode() for lines in (a, [b[0], *reversed(b[1:])])]
    plan = Plan(
        field="score",
        predictors=["dose", "age", "weight", "marker"],
        method="investigation",
        key="subject_id",
        format="csv",
        size=len(raw[0]),
        sha256="a" * 64,
        other=dict(format="csv", size=len(raw[1]), sha256="b" * 64),
    )
    out = analyze(plan.model_dump(), [io.BytesIO(v) for v in raw])
    Result.model_validate(out).verify(plan)
    return plan, out, raw


def test_linked_profiles_and_reversal_contract():
    import copy
    import statistics

    plan, out, _ = linked_fit()
    assert "private-" not in str(out)
    fit = out["fit"]
    assert [fit[k] for k in ("used", "missing", "left_only", "right_only")] == [120, 7, 18, 7]
    score, dose, _, weight, _ = fit["linkage"]
    assert (score["source"], dose["source"]) == (0, 1)
    assert weight["matched"]["n"] == 120
    assert dose["unmatched"] == dict(n=7, mean=None, sd=None)
    unmatched = [-2 * (22 + i % 35) + 2 * (i % 9) + i % 7 for i in range(18)]
    assert score["unmatched"]["mean"] == pytest.approx(statistics.mean(unmatched))
    assert score["unmatched"]["sd"] == pytest.approx(statistics.stdev(unmatched))
    assert fit["terms"][0]["value"] > 0 > fit["investigation"]["common"]["value"]
    for key in ["small", "count", "missing", "wrong field", "wrong check", "no check"]:
        result = copy.deepcopy(out)
        audit = result["fit"]["linkage"]
        checks = result["fit"]["investigation"]
        if key == "small":
            audit[1]["unmatched"].update(mean=22.0, sd=4.0)
        elif key == "count":
            audit[0]["matched"]["n"] += 1
        elif key == "missing":
            del result["fit"]["linkage"]
        elif key == "wrong field":
            audit[0]["field"] = "subject_id"
        elif key == "wrong check":
            checks["individual"][0]["label"] = "dose"
        else:
            del checks["individual"]
        with pytest.raises(ValueError):
            Result.model_validate(result).verify(plan)


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Independent reference requires R")
def test_linked_reversal_against_r(tmp_path):
    _, out, raw = linked_fit()
    for i, v in enumerate(raw):
        (tmp_path / f"{i}.csv").write_bytes(v)
    values = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
        options(digits=16)
        d=na.omit(merge(read.csv("0.csv"),read.csv("1.csv"),by="subject_id"))
        for (adjustment in c("age","weight","marker")) {
          m=lm(reformulate(c("dose",adjustment),"score"),d)
          cat(coef(m)["dose"],confint(m,"dose")," ")
        }
    """,
        ],
        cwd=tmp_path,
        text=True,
    )
    checks = out["fit"]["investigation"]["individual"]
    assert [t["label"] for t in checks] == ["age", "weight", "marker"]
    assert [t[k] for t in checks for k in ("value", "low", "high")] == pytest.approx(
        [float(v) for v in values.split()], rel=1e-8
    )
