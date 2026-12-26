from io import BytesIO
from types import SimpleNamespace as NS

import pytest

from solvio import release_sensitivity as checks
from solvio.library_contract import Plan, Term


def dataset(rows):
    def file(name, data):
        return NS(file=NS(name=name), data=data.encode())

    return [
        file("outcomes.csv", "id,score\n" + "".join(f"case-{p:03d},{y}\n" for p, y, x in rows)),
        file(
            "exposures.tsv",
            "id\tx\n" + "".join(f"case-{p:03d}\t{x}\n" for p, y, x in reversed(rows)),
        ),
    ]


def report(versions, n, slope, missing=0):
    specs = [
        dict(
            format=v.file.name.split(".")[-1],
            sha256=checks.library_storage.digest(v.data),
            size=len(v.data),
        )
        for v in versions
    ]
    plan = Plan(
        **specs[0],
        other=specs[1],
        key="id",
        field="score",
        method="investigation",
        predictors=["x"],
    )
    term = Term(label="x", value=slope, low=slope - 0.5, high=slope + 0.5)
    fit = NS(used=n, missing=missing, terms=[term], investigation=NS(coding=[]))
    return NS(result=NS(fit=fit, plan=plan), image="same", environment="same")


@pytest.fixture
def example(monkeypatch):
    monkeypatch.setattr(checks.library_storage, "verified_copy", lambda v: BytesIO(v.data))
    old = dataset([(n, n * 5, n if n != 0 else "NA") for n in range(16)])
    latest = dataset(
        [(n, str(n * 5) + ".0" if n != 1 else 6, n if n != 2 else "") for n in range(18) if n != 15]
    )
    fits = [report(old, 15, 5, 1), report(latest, 16, 4, 1)]
    return NS(original=old, latest=latest, plan=fits[0].result.plan), fits


def test_count_membership_separately_from_record_changes(example):
    job, fits = example
    shared, counts = checks.analyze_membership(job, fits)
    assert counts == dict(
        common=13, left=2, entered=3, missingNow=1, missingBefore=1, changed=dict(score=1, x=0)
    )
    assert "case-001" in shared and "case-002" not in shared
    fits[1].result.fit.used = 15
    with pytest.raises(ValueError):
        checks.analyze_membership(job, fits)


@pytest.mark.parametrize("scenario", ["reversal", "coding", "runner", "small"])
async def test_refit_checks_each_derived_input_and_withholds_failed_matches(
    example, monkeypatch, scenario
):
    job, fits = example
    calls = []
    if scenario == "small":
        job.latest = dataset([(n, n * 5, n) for n in range(10, 25)])
        fits[1] = report(job.latest, 15, 4)

    async def authorize():
        pass

    async def refit(plan, versions, recheck, *, subset):
        calls.append(plan)
        for data, spec in zip(subset, plan.inputs, strict=True):
            assert data.count(b"\n") == 14 and b"case-002" not in data and b"case-001" in data
            assert len(data) == spec.size and checks.library_storage.digest(data) == spec.sha256
        if scenario == "runner":
            raise OSError
        outcome = report(versions, 13, 4 + len(calls) * 0.1)
        outcome.result.plan = plan
        if scenario == "coding":
            outcome.result.fit.investigation.coding = ["changed"]
        return outcome

    monkeypatch.setattr(checks.library_pilot, "execute", refit)
    result = await checks.investigate(job, fits, authorize)
    assert "case-" not in str(result)
    if scenario == "small":
        assert not calls and result["common"] == 6
    elif scenario == "reversal":
        assert len(calls) == 2 and len(result["rows"]) == 4
        assert result["delta"] == -1 and result["sharedDelta"] == pytest.approx(0.1)
        assert "reverses" in result["explanation"]
    else:
        assert len(result["rows"]) == 2 and "sharedDelta" not in result
        assert "unresolved" in result["explanation"]
