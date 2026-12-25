import json

import pytest
from django.test import Client

from deploy.analysis.generated import generate
from solvio import bootstrap_pilot, generated_pilot
from solvio.bootstrap_contract import TEMPLATE, BootstrapJob, digest
from solvio.generated_contract import GENERATOR, GeneratedSettings
from solvio.podman_runner import BootstrapRunner

DATA = "[[1,0],[2,1],[5,2],[7,3],[8,4],[11,5]]"
PLAN = {
    "table": "a" * 64,
    "columns": [0, 1],
    "transforms": ["raw", "raw"],
    "included": 6,
    "excluded": 0,
}
SETTINGS = {**PLAN, "script": digest(generate(PLAN["transforms"]))}
PROFILE = {
    "profile": "b" * 64,
    "mode": "bootstrap",
    "bootstrap": digest(TEMPLATE.read_text()),
    "generator": digest(GENERATOR.read_text()),
    "image": "c" * 64,
}
BASE = "/api/analysis/generated"


@pytest.mark.parametrize(
    "change",
    [
        {"columns": [0, 0]},
        {"columns": [0, 1, 2]},
        {"transforms": ["ln", "raw"]},
        {"transforms": ["raw", "v1)"]},
        {"script": "a" * 64},
        {"code": "print(0)"},
        {"included": 5},
    ],
)
def test_reject_invalid_or_changed_program(change):
    with pytest.raises(ValueError):
        GeneratedSettings(**(SETTINGS | change))


@pytest.mark.parametrize(
    "data",
    [
        DATA.replace("11", "null"),
        DATA.replace("11", "true"),
        DATA.replace("11", "NaN"),
        DATA.replace("11", "2e12"),
        DATA.replace("11,5", "11"),
        "[[1,0],[0,1],[1,2],[0,3],[1,4],[1,5]]",
    ],
)
def test_reject_invalid_matrix(data):
    with pytest.raises(ValueError):
        GeneratedSettings(**SETTINGS).rows(data)


@pytest.mark.asyncio
@pytest.mark.parametrize("error", ["timeout", "corruption", "unavailable"])
async def test_retry_only_transient_failures(monkeypatch, error):
    runner = BootstrapRunner(None, "d" * 64)
    runner.profile = PROFILE
    job = BootstrapJob(
        key="e" * 32, profile=PROFILE["profile"], selection=SETTINGS, sha256=digest(DATA), data=DATA
    )
    calls = []

    async def run(payload):
        calls.append(payload)
        if error == "unavailable" or (error == "timeout" and len(calls) == 1):
            raise TimeoutError
        b = 3 if error == "corruption" else 2
        return json.dumps({"n": 6, "slopes": [b], "intervals": [[b, 1, 4], [b, 0.5, 4.5]]}).encode()

    monkeypatch.setattr(runner, "container", run)
    if error == "corruption":
        with pytest.raises(ValueError, match="Slope check"):
            await runner.execute(job)
        assert len(calls) == 1
        return
    if error == "unavailable":
        with pytest.raises(TimeoutError):
            await runner.execute(job)
    else:
        result = await runner.execute(job)
        assert result.attempts == 2 and result.slopes == [2]
    assert len(calls) == 2 and calls[0] == calls[1]
    assert json.loads(calls[0])["stage"] == "regression"


@pytest.mark.django_db(transaction=True)
def test_review_binds_code_image_owner_and_projection(settings, monkeypatch):
    settings.BOOTSTRAP_PILOT = True
    monkeypatch.setattr(bootstrap_pilot, "listening", lambda endpoint: True)
    sent = []
    installed = PROFILE.copy()

    async def forward(endpoint, method, path, payload=None):
        if method == "GET":
            assert path == "profiles"
            return [installed]
        sent.append(payload)
        return {"key": payload["key"]}

    for module in [bootstrap_pilot, generated_pilot]:
        monkeypatch.setattr(module, "runner_request", forward)
    browser = Client(HTTP_HOST="localhost")

    def post(data, path="", client=browser, **kwargs):
        return client.post(BASE + path, data, content_type="application/json", **kwargs)

    spec = {"profile": PROFILE["profile"], "selection": PLAN, "sha256": digest(DATA)}
    assert post(spec, "/review", HTTP_X_SOLVIO_LAB="lab").status_code == 404
    assert post(spec, "/review", REMOTE_ADDR="192.0.2.1").status_code == 404
    assert post(spec | {"code": "pass"}, "/review").status_code == 400
    ticket = post(spec, "/review").json()
    assert ticket["code"] == generate(PLAN["transforms"]) and "data" not in ticket
    body = {"approval": ticket["approval"], "data": DATA}
    assert post(body, client=Client(HTTP_HOST="localhost")).status_code == 409
    assert post(body | {"data": DATA.replace("11", "13")}).status_code == 409
    assert post(body | {"code": "pass"}).status_code == 400
    assert not sent
    assert post(body).json() == {"key": ticket["key"]}
    assert sent[0]["selection"] == SETTINGS and "code" not in sent[0]
    from pathlib import Path

    from solvio.generated_contract import r_check

    checked = spec | {"selection": {**PLAN, "verify_r": True}}
    assert post(checked, "/review").status_code == 409
    installed.update(r_version="4.2.2", r_check=digest(Path(r_check.__file__).read_text()))
    ticket = post(checked, "/review").json()
    assert "Rscript" in ticket["code"] and digest(ticket["code"]) == ticket["selection"]["script"]
    assert ticket["selection"]["script"] != SETTINGS["script"]
    assert post({"approval": ticket["approval"], "data": DATA}).json() == {"key": ticket["key"]}
    assert sent[-1]["selection"]["verify_r"] and "code" not in sent[-1]
    groups = {"method": "groups", "transforms": ["raw", "category"], "verify_r": True}
    matrix = "[[1,0],[2,0],[3,0],[4,1],[5,1],[6,1]]"
    request = spec | {"selection": PLAN | groups, "sha256": digest(matrix)}
    review = post(request, "/review").json()
    assert "p.adjust" in review["code"] and "data" not in review
    assert post({"approval": review["approval"], "data": matrix}).status_code == 200
    assert sent[-1]["selection"]["verify_r"] and "code" not in sent[-1]
    matrix = json.dumps([[1 + i % 5, i] for i in range(13)])
    curve = spec | {
        "selection": PLAN | dict(included=13, method="curve", verify_r=True),
        "sha256": digest(matrix),
    }
    review = post(curve, "/review").json()
    assert "hatvalues" in review["code"] and "data" not in review
    assert post({"approval": review["approval"], "data": matrix}).status_code == 200
    assert sent[-1]["selection"]["method"] == "curve" and sent[-1]["selection"]["verify_r"]
    installed["r_check"] = "0" * 64
    assert post(curve, "/review").status_code == 409
    assert post(request, "/review").status_code == 409
    assert post(checked, "/review").status_code == 409
    installed.pop("generator")
    assert post(spec, "/review").status_code == 409


@pytest.mark.parametrize(
    "method,transforms,rows",
    [
        ("groups", ["raw", "category"], [[1, 0], [2, 1], [3, 1], [4, 2]]),
        ("groups", ["raw", "category"], [[1, 0], [2, 0], [3, 2], [4, 2]]),
        ("groups", ["raw", "category"], [[1, 0], [2, 0], [3, 1], [None, 1]]),
        ("profile", ["raw", "category"], [[1, "label"], [2, 0]]),
        ("curve", ["raw", "raw"], [[n, n % 4] for n in range(12)]),
    ],
)
def test_explore_projection_rejects_invalid_data(method, transforms, rows):
    from solvio.generated_contract import ExplorePlan, ExploreSettings

    plan = ExplorePlan(
        **(PLAN | {"method": method, "transforms": transforms, "included": len(rows)})
    )
    approved = ExploreSettings(**plan.model_dump(), script=digest(plan.program()))
    with pytest.raises(ValueError):
        approved.rows(json.dumps(rows))


def test_explore_program_and_saved_chart_integrity():
    from solvio.chat_figures import FIGURE
    from solvio.generated_contract import ExplorePlan, ExploreResult, ExploreSettings

    plan = ExplorePlan(**(PLAN | {"method": "groups", "transforms": ["raw", "category"]}))
    with pytest.raises(ValueError):
        ExploreSettings(**plan.model_dump(), script=digest(generate(["raw", "raw"])))
    result = dict(n=6, series=[[3, 2, 0, 4, 1], [3, 5, 3, 7, 1]], metrics=[[-3, -5, -1, 0.02]])
    output = ExploreResult(**result)
    rows = [[i + 1, i // 3] for i in range(6)]
    output.verify(plan, rows)
    with pytest.raises(ValueError):
        output.verify(plan, rows[1:] + [rows[-1]])
    fig = dict(
        **result, kind="exploration", method="groups", labels=["CRP", "arm"], levels=["A", "B"]
    )
    assert FIGURE.validate_python(fig).select(1)[0] == "B"
    assert FIGURE.validate_python(fig).select(2) == (
        "A − B",
        "CRP mean difference -3 (individual 95% CI -5 to -1) · Holm p = 0.02",
    )
    for changed in [
        {"n": 7},
        {"metrics": []},
        {"levels": ["A", "A"]},
        {"metrics": [[-1, -2, 0, 0.02]]},
    ]:
        with pytest.raises(ValueError):
            FIGURE.validate_python(fig | changed)


@pytest.mark.django_db(transaction=True)
def test_library_access_revoked_after_code_review(settings, monkeypatch, tmp_path):
    from django.contrib.auth.models import User
    from django.core.files.uploadedfile import SimpleUploadedFile

    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    settings.BOOTSTRAP_PILOT = True
    monkeypatch.setattr(bootstrap_pilot, "listening", lambda endpoint: True)

    async def forward(endpoint, method, path, payload=None):
        assert method == "GET" and path == "profiles"
        return [PROFILE]

    for module in [bootstrap_pilot, generated_pilot]:
        monkeypatch.setattr(module, "runner_request", forward)
    client = Client(HTTP_HOST="localhost")
    client.force_login(User.objects.create_user("analyst"))
    data = "y,x\n" + "".join(f"{y},{x}\n" for y, x in json.loads(DATA))
    entry = client.post(
        "/api/files", {"file": SimpleUploadedFile("table.csv", data.encode())}
    ).json()["files"][0]
    v = entry["versions"][0]
    source = {"name": entry["name"], **{k: v[k] for k in ("id", "sha256", "number")}}
    spec = {
        "profile": PROFILE["profile"],
        "selection": PLAN,
        "sha256": digest(DATA),
        "source": source,
    }

    def post(payload, path=""):
        return client.post(BASE + path, payload, content_type="application/json")

    assert post(spec, "/review").status_code == 409
    spec["selection"] = PLAN | {"table": source["sha256"]}
    ticket = post(spec, "/review").json()
    client.delete(
        "/api/files/" + entry["id"], {"previous": source["id"]}, content_type="application/json"
    )
    assert post({"approval": ticket["approval"], "data": DATA}).status_code == 404


def test_signed_r_check_requires_all_slopes_and_bounds():
    from solvio.generated_contract import AnalysisPlan, GeneratedResult

    plan = AnalysisPlan(**PLAN, verify_r=True)
    with pytest.raises(ValueError):
        GeneratedSettings(**SETTINGS, verify_r=True)
    result = GeneratedResult(n=6, slopes=[2], intervals=[(2, 1, 4), (2, 0.5, 4.5)])
    rows = json.loads(DATA)
    reference = [6, 2, 2, 1, 4, 2, 0.5, 4.5]
    with pytest.raises(ValueError, match="Missing"):
        result.verify(plan, rows)
    result.r_values = reference
    result.verify(plan, rows)
    with pytest.raises(ValueError, match="unexpected"):
        result.verify(AnalysisPlan(**PLAN), rows)
    for i in range(len(reference)):
        result.r_values = reference.copy()
        result.r_values[i] += 0.001
        with pytest.raises(ValueError, match="disagree"):
            result.verify(plan, rows)


def test_group_check_binds_the_program_and_every_reported_value():
    from solvio.generated_contract import ExplorePlan, ExploreResult, ExploreSettings

    settings = PLAN | {"method": "groups", "transforms": ["raw", "category"]}
    unchecked = ExplorePlan(**settings)
    checked = ExplorePlan(**settings, verify_r=True)
    with pytest.raises(ValueError):
        ExploreSettings(**checked.model_dump(), script=digest(unchecked.program()))
    with pytest.raises(ValueError):
        ExplorePlan(**PLAN, verify_r=True, method="profile")
    rows = [[i + 1, i // 2] for i in range(6)]
    series = [[2, 1.5, -2, 5, 0.7], [2, 3.5, -1, 8, 0.7], [2, 5.5, 1, 10, 0.7]]
    pairs = [[-2, -5, 1, 0.1], [-4, -7, -1, 1e-20], [-2, -5, 1, 0.1]]
    result = dict(n=6, series=series, metrics=pairs)
    values = [6, *sum(series, []), *sum(pairs, []), 0.2, 3e-20, 0.2]
    output = ExploreResult(**result, r_values=values)
    assert output.verify(checked, rows) == output
    with pytest.raises(ValueError, match="unexpected R"):
        output.verify(unchecked, rows)
    with pytest.raises(ValueError, match="Missing"):
        ExploreResult(**result).verify(checked, rows)
    for i in range(len(values)):
        altered = values.copy()
        altered[i] = 0 if values[i] else 1
        with pytest.raises(ValueError, match="Independent R"):
            ExploreResult(**result, r_values=altered).verify(checked, rows)
    with pytest.raises(ValueError, match="Independent R"):
        ExploreResult(**result, r_values=values[:-1]).verify(checked, rows)


def test_curve_checks_cover_centered_fits_prediction_errors_and_stable_ties():
    from solvio.generated_contract import ExplorePlan, ExploreResult, ExploreSettings

    settings = PLAN | {"method": "curve", "included": 13}
    plain = ExplorePlan(**settings)
    checked = ExplorePlan(**settings, verify_r=True)
    assert "Rscript" not in plain.program()
    assert "hatvalues" in checked.program()
    with pytest.raises(ValueError):
        ExploreSettings(**checked.model_dump(), script=digest(plain.program()))
    rows = [[i % 3, i // 3] for i in range(13)]
    # Four bins with a tie spanning the first two. Test transcript integrity
    # independently of coefficient accuracy, which is checked by the R journey.
    series = [
        [4, 0.25, 0.75, -0.1, -0.05],
        [3, 4 / 3, 1, 0.2, 0.1],
        [3, 7 / 3, 1, 0, 0],
        [3, 10 / 3, 1, -0.1, -0.05],
    ]
    metrics = [22 / 13, 12 / 13, 1.0, 0.5, 0.6, -0.1, 0.75, 0.8, 0, 4]
    result = dict(n=13, series=series, metrics=[metrics])
    values = [13, *sum(series, []), *metrics]
    output = ExploreResult(**result, r_values=values)
    assert output.verify(checked, rows) == output
    with pytest.raises(ValueError, match="unexpected R"):
        output.verify(plain, rows)
    with pytest.raises(ValueError, match="Missing"):
        ExploreResult(**result).verify(checked, rows)
    with pytest.raises(ValueError, match="Independent R"):
        ExploreResult(**result, r_values=values[:-1]).verify(checked, rows)
    for i in range(len(values)):
        altered = values.copy()
        altered[i] += 0.01
        with pytest.raises(ValueError, match="Independent R"):
            ExploreResult(**result, r_values=altered).verify(checked, rows)
    rows[3], rows[4] = rows[4], rows[3]
    with pytest.raises(ValueError, match="bin"):
        output.verify(checked, rows)


def test_independent_cohort_check_rejects_drift_and_hidden_changes():
    from solvio.compute_checks import validated_output
    from solvio.generated_contract import AdjustedResult, AdjustedSettings, r_check

    reference = [[0, 6, 1.3, 1.1, 1.5]]
    script = r_check.adjusted_program(False, [0], 2417)
    spec = AdjustedSettings(
        method="adjusted",
        verify_r=True,
        seed=2417,
        reference=reference,
        script=digest(script),
        table="a" * 64,
        columns=[0, 1, 2],
        transforms=["raw"] * 3,
        included=6,
        excluded=0,
    )
    rows = spec.rows(json.dumps([[i, i * 2, i % 3] for i in range(6)]))
    assert spec.program() == script
    values = dict(n=6, series=reference, metrics=[], r_values=reference[0])
    assert isinstance(validated_output(spec, values, rows), AdjustedResult)
    for changed in (
        [0, 6, 1.31, 1.1, 1.5],
        [0, 6, 1.3, 1.1, 1.6],
        [1, 6, 1.3, 1.1, 1.5],
        [0, 5, 1.3, 1.1, 1.5],
    ):
        with pytest.raises(ValueError):
            validated_output(spec, dict(values, series=[changed], r_values=changed), rows)
    with pytest.raises(ValueError):
        AdjustedSettings.model_validate(dict(spec.model_dump(), seed=9767))
    with pytest.raises(ValueError):
        spec.rows(json.dumps([[1, None, 2]] * 6))
