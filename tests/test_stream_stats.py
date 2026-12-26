import csv
import shutil
import subprocess

import pytest

from solvio import stream_stats as stats


def batches(rows, size):
    parts = []
    for i in range(0, len(rows), size):
        parts.append(stats.summarize(rows[i : i + size], parts[-1]["center"] if parts else None))
    return stats.aggregate(parts)


def test_centering_across_batches_and_opposing_slopes():
    groups = []
    roles = ["outcome", "exposure", "age", "baseline"]
    for sign in [1, -1]:
        rows = [[None, 0, 1, 1]] * 37 + [
            [sign * i + i % 7, 1e9 + i, i % 11, i % 13] for i in range(400)
        ]
        group = batches(rows, 37)
        groups.append(group)
        model = stats.analyze(group, roles)["tests"]
        assert "omit2" not in model
        whole = stats.analyze(batches(rows, len(rows)), roles)["tests"]
        for key in model:
            assert model[key] == pytest.approx(whole[key], abs=1e-10)
    result = stats.report(groups, roles)
    for site in result["cohorts"]:
        assert site["pairs"] == site["complete"] == 400
        assert {"omit2", "omit3", "quadratic"} <= site["tests"].keys()
    assert result["differences"]["primary"]["estimate"] == pytest.approx(-2)
    assert "fisherZ" not in result
    pairs = [batches([[sign * i + i % 5, i] for i in range(120)], 40) for sign in [1, -1]]
    # Independent R reference using atanh(cor(...)) for the two samples.
    assert stats.report(pairs, roles[:2])["fisherZ"] == pytest.approx(-59.54878304039751)
    assert stats.report(pairs[::-1], roles[:2])["fisherZ"] == pytest.approx(59.54878304039751)


def test_reject_unsuitable_outcomes_and_collinear_predictors():
    with pytest.raises(ValueError, match="continuous"):
        stats.analyze(batches([[i % 2, i] for i in range(150)], 23), ["y", "x"])
    with pytest.raises(ValueError, match="collinear"):
        stats.analyze(batches([[i % 7, i, i * 2] for i in range(150)], 23), ["y", "x", "z"])


@pytest.mark.skipif(not shutil.which("Rscript"), reason="Requires R for independent reference")
def test_airquality_against_independent_linear_models(tmp_path):
    reference = subprocess.check_output(
        [
            "Rscript",
            "--vanilla",
            "-e",
            """
        d <- airquality
        write.csv(d, "observations.csv", row.names=FALSE)
        full <- na.omit(d)
        p <- cor.test(full$Ozone, full$Temp)
        cat(sprintf("%.16g", c(p$estimate, p$conf.int)), "\\n")
        for (fit in list(lm(Ozone ~ Temp + Wind + Solar.R, full),
                         lm(Ozone ~ Temp, full), lm(Ozone ~ Temp, d),
                         lm(Ozone ~ Temp + Wind + Solar.R + I(Temp^2), full))) {
          target <- if (length(coef(fit)) == 5) "I(Temp^2)" else "Temp"
          cat(sprintf("%.16g", coef(summary(fit))[target,1:2]), "\\n")
        }
        """,
        ],
        cwd=tmp_path,
        text=True,
    )
    roles = ["Ozone", "Temp", "Wind", "Solar.R"]
    with (tmp_path / "observations.csv").open() as f:
        rows = [
            [None if row[k] == "NA" else float(row[k]) for k in roles] for row in csv.DictReader(f)
        ]
    result = stats.analyze(batches(rows, 11), roles)
    assert (result["total"], result["pairs"], result["complete"]) == (153, 116, 111)
    corr, *models = reference.splitlines()
    assert [
        result[k] for k in ["correlation", "correlationLow", "correlationHigh"]
    ] == pytest.approx(list(map(float, corr.split())), rel=1e-8)
    for key, line in zip(["primary", "crude", "available", "quadratic"], models, strict=True):
        fit = result["tests"][key]
        assert [fit["estimate"], fit["se"]] == pytest.approx(
            list(map(float, line.split())), rel=1e-8
        )
