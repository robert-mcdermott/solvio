"""Offline checks for the synthetic Nextflow harness. No container engine required."""

import asyncio
import base64
import io
import json

import httpx
import pytest
from PIL import Image

from deploy.analysis.bootstrap import analyze
from deploy.nextflow import check, rehearse, runner, runtime
from deploy.nextflow.project import project
from solvio.bootstrap_contract import FigureResult, digest


def test_rehearsal_matches_chat_sample_and_reference():
    path = rehearse.HERE / "fatigue.csv"
    code = (rehearse.HERE.parents[1] / "frontend/src/dataset.ts").read_text()
    assert f"export const sampleTable = `{path.read_text()}`" in code
    assert rehearse.sha(path.read_bytes()) == rehearse.TABLE
    job = rehearse.reference_job("d" * 64)
    assert job.rows() == [[score] for score in check.WEEK_8]
    assert analyze(job.rows(), job.selection.operation, job.selection.seed) == check.EXPECTED


@pytest.mark.parametrize("before,after", [("Week 8", "Week 9"), ("NA,", "0,"), ("3,78", "2,78")])
def test_project_rejects_fixture_drift(before, after):
    table = (rehearse.HERE / "fatigue.csv").read_text()
    with pytest.raises(ValueError):
        project(io.StringIO(table.replace(before, after)))


def test_rehearsal_requires_real_cache_hits_and_specific_plot_failure():
    project_task, estimate, plot = [
        {"process": stage, "attempt": "1", "status": "COMPLETED", "exit": "0"}
        for stage in check.STAGES
    ]
    failed = plot | {"status": "FAILED", "exit": "42"}
    cached = [task | {"status": "CACHED"} for task in (estimate, project_task)]
    check.verify_trace([project_task, estimate, failed], False)
    check.verify_trace([*cached, plot], True)
    for tasks in ([project_task, estimate, plot], [*cached, plot, plot], [*cached, failed]):
        with pytest.raises(ValueError):
            check.verify_trace(tasks, True)
    with pytest.raises(ValueError):
        check.verify_trace([project_task, estimate, failed | {"exit": "1"}], False)


def test_intermediate_validation_detects_changed_values(tmp_path):
    tasks = {stage: {"workdir": str(tmp_path)} for stage in check.STAGES}
    rows = [[v] for v in check.WEEK_8]
    (tmp_path / "rows.json").write_text(json.dumps(rows))
    stats = tmp_path / "estimate.json"
    stats.write_text(json.dumps(check.EXPECTED))
    original = check.checkpoint(tasks, rows)
    stats.write_text(json.dumps(check.EXPECTED, indent=2))
    assert check.checkpoint(tasks, rows) != original
    stats.write_text(json.dumps(check.EXPECTED | {"estimate": 44}))
    with pytest.raises(ValueError):
        check.checkpoint(tasks, rows)


def test_reference_comparison_rejects_changed_projection_summary_or_figure():
    job = rehearse.reference_job("d" * 64)
    image = io.BytesIO()
    Image.new("L", (1800, 900)).save(image, format="PNG")
    encoded = base64.b64encode(image.getvalue()).decode()
    reference = FigureResult.model_validate_json(
        json.dumps(check.EXPECTED | {"histogram": encoded})
    )
    report = {
        "summary": check.EXPECTED,
        "figure": encoded,
        "hashes": {"projection": digest(job.data + "\n")},
    }
    assert rehearse.compare(report, reference, job) == (image.getvalue(), [3, 6, 4, 1])
    for patch in ({"summary": {}}, {"figure": "YWJk"}, {"hashes": {"projection": job.sha256}}):
        with pytest.raises(ValueError):
            rehearse.compare(report | patch, reference, job)


def test_release_download_is_opt_in_and_pinned(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "CACHE", tmp_path)
    url = "https://github.com/test/release"
    checksum = digest("test")
    with pytest.raises(FileNotFoundError):
        runtime.retrieve(url, checksum, 4, download=False)
    calls = []

    def serve(request):
        calls.append(request.url.host)
        if request.url.host == "github.com":
            return httpx.Response(
                302, headers={"Location": "https://release-assets.githubusercontent.com/test"}
            )
        return httpx.Response(200, content=b"test")

    client = httpx.Client(transport=httpx.MockTransport(serve))
    monkeypatch.setattr(runtime.httpx, "Client", lambda **kwargs: client)
    assert runtime.retrieve(url, checksum, 4, download=True) == b"test"
    assert calls == ["github.com", "release-assets.githubusercontent.com"]
    assert runtime.retrieve(url, checksum, 4, download=False) == b"test"
    (tmp_path / checksum).write_bytes(b"bad!")
    with pytest.raises(ValueError):
        runtime.retrieve(url, checksum, 4, download=True)


@pytest.mark.parametrize("outcome", ["success", "cancel", "limit"])
async def test_chat_workflow_isolated_and_cleaned_up(monkeypatch, outcome):
    calls = []

    async def command(args, **options):
        calls.append(args)
        if args[1] == "run":
            assert options == {"timeout": 135, "limit": 250000}
            if outcome == "cancel":
                raise asyncio.CancelledError
            if outcome == "limit":
                raise ValueError("Output limit exceeded")
            return b'{"synthetic":true}'

    monkeypatch.setattr(runner, "command", command)
    image = "a" * 64
    if outcome == "success":
        assert await runner.workflow(["podman"], image) == {"synthetic": True}
    else:
        with pytest.raises(asyncio.CancelledError if outcome == "cancel" else ValueError):
            await runner.workflow(["podman"], image)
    create, run, remove, delete = calls
    name = create[-1]
    assert name.startswith("solvio-pipeline-")
    assert create == ["podman", "network", "create", "--internal", "--disable-dns", name]
    assert run[:2] == ["podman", "run"] and run[-3:] == ["--name", name, image]
    assert {
        "--read-only",
        "--cap-drop=ALL",
        "--memory=512m",
        "--cpus=1",
        "--timeout=120",
        "--pids-limit=256",
        "--pull=never",
        "--user=65532:65532",
        "--network=" + name,
    } <= set(run)
    assert not any(
        arg.startswith(("--mount", "--volume", "--privileged", "--publish", "--env")) for arg in run
    )
    assert remove == ["podman", "rm", "--force", "--ignore", name]
    assert delete == ["podman", "network", "rm", name]
