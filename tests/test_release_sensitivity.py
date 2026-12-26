from io import BytesIO
from types import SimpleNamespace as NS

import pytest
from django.http import Http404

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


def test_equivalent_binary_codes_are_not_measurement_changes():
    assert checks.equal("YES", "1.0", False, True)
    assert checks.equal("false", " No ", False, True)
    assert not checks.equal("false", "YES", False, True)
    assert not checks.equal("true", "1", True)


def test_count_membership_separately_from_record_changes(example):
    job, fits = example
    shared, roster, counts = checks.analyze_membership(job, fits)
    assert [len(side) for side in roster] == [14, 14]
    assert counts == dict(
        common=13,
        left=2,
        entered=3,
        missingNow=1,
        missingBefore=1,
        changed=dict(score=1, x=0),
        scaleCheck=dict(n=13, patterns=[]),
        rosterSize=15,
        gaps=[dict(field="x", recovered=1, lost=1)],
    )
    assert "case-001" in shared and "case-002" not in shared
    fits[1].result.fit.used = 15
    with pytest.raises(ValueError):
        checks.analyze_membership(job, fits)


@pytest.mark.parametrize("scenario", ["reversal", "coding", "runner", "small", "roster_failure"])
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
        n = 13 if len(calls) <= 2 else 14
        for data, spec in zip(subset, plan.inputs, strict=True):
            assert data.count(b"\n") == n + 1 and b"case-001" in data
            assert (b"case-002" in data) == (len(calls) == 3)
            assert (b"case-000" in data) == (len(calls) == 4)
            assert all(f"case-{i:03d}".encode() not in data for i in [15, 16, 17])
            assert len(data) == spec.size and checks.library_storage.digest(data) == spec.sha256
        if scenario == "runner" or (scenario == "roster_failure" and len(calls) == 4):
            raise OSError
        outcome = report(versions, n, [4.1, 4.2, 5.1, 4.8][len(calls) - 1])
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
        assert len(calls) == 4 and len(result["rows"]) == 4
        assert result["availability"]["delta"] == pytest.approx(-0.3)
        assert result["availability"]["contrast"] == pytest.approx(-0.4)
        assert "roster shift reverses" in result["explanation"]
        assert result["delta"] == -1 and result["sharedDelta"] == pytest.approx(0.1)
        assert "reverses" in result["explanation"]
    elif scenario == "roster_failure":
        assert result["sharedDelta"] == pytest.approx(0.1)
        assert "rows" not in result["availability"] and "unresolved" in result["explanation"]
    else:
        assert len(result["rows"]) == 2 and "sharedDelta" not in result
        assert "unresolved" in result["explanation"]


@pytest.mark.parametrize("rescaled", [True, False])
async def test_multiple_missing_fields_do_not_duplicate_people(example, monkeypatch, rescaled):
    job, _ = example
    job.original = dataset([(i, "NA" if not i else i, "." if not i else i) for i in range(16)])
    job.latest = dataset([(i, i + int(rescaled), i) for i in range(16)])
    fits = [report(job.original, 15, 2, 1), report(job.latest, 16, 3)]
    calls = []

    async def authorize():
        pass

    async def refit(plan, versions, recheck, *, subset):
        calls.append(plan)
        result = report(versions, 15, 2)
        result.result.plan = plan
        return result

    monkeypatch.setattr(checks.library_pilot, "execute", refit)
    data = await checks.investigate(job, fits, authorize)
    assert len(calls) == 1
    assert data["gaps"] == [
        dict(field="score", lost=0, recovered=1),
        dict(field="x", lost=0, recovered=1),
    ]
    assert data["missingBefore"] == 1 and data["missingNow"] == 0
    assert data["availability"]["delta"] == data["delta"] == 1
    assert [row["n"] for row in data["availability"]["rows"]] == [15, 16]
    if rescaled:
        assert "Check measurement scales" in data["explanation"]
        assert "roster shift disappears" not in str(data)
    else:
        assert "roster shift disappears" in data["explanation"]


@pytest.mark.parametrize(
    "kind",
    ["small", "few_values", "nonfinite", "rounded", "identity", "perturbed", "ill_conditioned"],
)
def test_scale_detection_abstains_without_consistent_pairs(kind):
    idx = list(range(11 if kind == "small" else 24))
    before = {i: i % 4 if kind == "few_values" else i for i in idx}
    after = {i: 1.28 * before[i] + 2 for i in idx}
    if kind == "nonfinite":
        after[0] = float("inf")
    if kind == "rounded":
        after = {i: round(y, 1) for i, y in after.items()}
    if kind == "identity":
        after = {i: str(float(x)) for i, x in before.items()}
    if kind == "perturbed":
        after[9] += 0.001
    if kind == "ill_conditioned":
        after = {i: 1e15 + i for i in idx}
    assert checks.uniform_change(before, after, idx) is None


@pytest.mark.parametrize(
    "scenario", ["aligned", "changed", "different_interval", "shifted", "opposite"]
)
async def test_paired_measurement_patterns_require_agreement_in_fields_and_intervals(
    example, scenario
):
    job, _ = example
    job.original = dataset([(i, 5 * i + i % 3, i) for i in range(24)])
    job.latest = dataset(
        [
            (
                i,
                2 * (5 * i + i % 3) + 32,
                (-i if scenario == "opposite" else i)
                + (1 if i == 9 and scenario == "changed" else 0),
            )
            for i in range(24)
        ]
    )
    fits = [
        report(job.original, 24, 5),
        report(job.latest, 24, -10 if scenario == "opposite" else 10),
    ]
    changed = fits[1].result.fit
    if scenario != "different_interval":
        changed.terms[0].low -= 0.5
        changed.terms[0].high += 0.5
    if scenario == "shifted":
        changed.terms[0].value += 0.1

    async def authorize():
        pass

    details = await checks.investigate(job, fits, authorize)
    scale = details["scaleCheck"]
    assert scale["patterns"][0] == dict(field="score", multiplier=2, offset=32)
    assert "score × 2 +32" in scale["note"] and "case-" not in str(scale)
    if scenario in ("aligned", "opposite"):
        assert scale["onOriginalScale"] == dict(value=5, low=4.5, high=5.5)
    else:
        assert "onOriginalScale" not in scale and "unresolved" in scale["note"]


def test_binary_outcome_and_categorical_fields_never_receive_scale_mappings(example):
    job, _ = example
    job.original = dataset([(i, i, i) for i in range(20)])
    job.latest = dataset([(i, 2 * i, 2 * i) for i in range(20)])
    fits = [report(job.original, 20, 1), report(job.latest, 20, 1)]
    job.plan = job.plan.model_copy(update={"family": "logistic", "categorical": ["x"]})
    _, _, counts = checks.analyze_membership(job, fits)
    assert not counts["scaleCheck"]["patterns"]


def test_original_scale_comparison_only_uses_available_matched_fits():
    plan = NS(family=None, predictors=["x"], field="score")
    details = dict(
        entered=12,
        left=0,
        changed={"x": 25},
        scaleCheck=dict(n=25, patterns=[dict(field="x", multiplier=2, offset=0)]),
    )
    checks.explain_scales(plan, details, None)
    assert "unresolved" in details["scaleCheck"]["note"]
    pair = [dict(term=dict(value=2, low=1, high=3)), dict(term=dict(value=1, low=0.5, high=1.5))]
    checks.explain_scales(plan, details, pair)
    assert "who contributed" in details["scaleCheck"]["note"]
    assert details["scaleCheck"]["onOriginalScale"] == pair[0]["term"]


@pytest.mark.parametrize(
    "case",
    [
        "ok",
        "duplicate",
        "outside",
        "roster",
        "cluster",
        "runner",
        "access",
        "extra",
        "eligibility",
        "both",
    ],
)
async def test_visit_sensitivity_changes_only_the_clock_and_keeps_primary_fits(
    example, monkeypatch, case
):
    def inputs(at):
        roster = NS(file=NS(name="people.csv"), data=b"id,arm\n01,0\n1,1\n")
        visits = NS(
            file=NS(name="labs.tsv"),
            data=(f"id\tday\tscore\n01\t0\t42\n1\t{at}\t44\n1\t0\tNA\n01\t2.5\t43\n").encode(),
        )
        return [roster, visits]

    def primary(files, value):
        output = report(files, 3, value, 1)
        output.result.plan = Plan.model_validate(
            {
                **output.result.plan.model_dump(),
                "predictors": ["day", "arm"],
                "unit": "visit",
                "visit": "day",
                "family": "repeated",
                "participant": "id",
            }
        )
        fit = output.result.fit
        fit.terms = [Term(label="day", value=value, low=value - 0.5, high=value + 0.5)]
        fit.panel = NS(many=[1], origins=[1, 1, 0])
        fit.investigation.diagnostics = dict(participants=2, singletons=1, largest=2)
        return output

    def validation(shifted):
        schedule = [
            dict(time=t, expected=2, missing=0, ambiguous=0, shifted=n)
            for t, n in [("0", 0), ("2.5", shifted)]
        ]
        return dict(
            passed=True,
            shared=2,
            tables=[
                dict(participants=2),
                dict(
                    visit="day",
                    schedule=schedule,
                    rows=4,
                    coverage={"window": "0.25"},
                    participants=2,
                ),
            ],
        )

    old = inputs("2.25" if case == "both" else "2.5")
    latest = inputs({"duplicate": "0.25", "outside": "2.7501"}.get(case, "2.75"))
    fits = [primary(old, 1.0), primary(latest, 2.0)]
    job = NS(plan=fits[0].result.plan, original=old, latest=latest)
    original = validation(1 if case == "both" else 0)
    if case == "extra":
        original["tables"][1]["schedule"][0]["expected"] = 1
    if case == "eligibility":
        original["passed"] = False
    if case == "roster":
        original["tables"][0]["participants"] += 1
    calls = []

    async def authorize():
        if case == "access":
            raise Http404

    async def execute(plan, versions, recheck, *, subset):
        calls.append(plan)
        assert versions is (old if case == "both" and len(calls) == 1 else latest)
        assert subset[0] == latest[0].data
        assert subset[1].replace(b"\r\n", b"\n") == inputs("2.5")[1].data
        assert plan.inputs[1].sha256 == checks.library_storage.digest(subset[1])
        if case == "runner":
            raise ValueError
        adjusted = primary(versions, 1.0)
        if case == "cluster":
            adjusted.result.fit.investigation.diagnostics["participants"] = 1
        return adjusted

    monkeypatch.setattr(checks.library_pilot, "execute", execute)
    task = checks.investigate_timing(job, fits, validation(1), lambda: original, authorize)
    if case == "access":
        with pytest.raises(Http404):
            await task
        return
    result = await task
    assert [r["term"]["value"] for r in result["rows"]] == [1, 2]
    assert len(calls) == (2 if case == "both" else int(case in ("ok", "runner", "cluster")))
    if case in ("ok", "both"):
        assert result["timing"]["shifted"] == [int(case == "both"), 1]
        assert result["timing"]["delta"] == 0
        assert result["timing"]["contrast"] == -1
        assert "disappears" in result["explanation"]
        assert b"2.75" in latest[1].data
    else:
        assert "rows" not in result["timing"]
        assert "unresolved" in result["explanation"]
