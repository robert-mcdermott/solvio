import hashlib
import json

import pytest
from django.test import Client


def sha256(data):
    return hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize(
    "filename,mime",
    [
        ("workflow-worker.mjs", "text/javascript"),
        ("workflow.py", "text/plain"),
        ("workflow_compare.py", "text/plain"),
        ("fit-worker.mjs", "text/javascript"),
        ("fit-program.mjs", "text/javascript"),
        ("worker.mjs", "text/javascript"),
        ("pyodide.asm.wasm", "application/wasm"),
        ("bootstrap.py", "text/plain"),
    ],
)
def test_python_assets_are_content_addressed(tmp_path, settings, filename, mime):
    settings.DIST = tmp_path
    content = b"verified fixture"
    manifest = json.dumps({filename: sha256(content)}).encode()
    name = "python-" + sha256(manifest)
    folder = tmp_path / "assets" / name
    folder.mkdir(parents=True)
    (folder / filename).write_bytes(content)
    (folder / "manifest.json").write_bytes(manifest)
    (folder / "other.py").write_bytes(content)
    path = f"/assets/{name}/"
    client = Client()
    response = client.get(path + filename)
    assert response.status_code == 200 and response.content == content
    assert response["Content-Type"] == mime
    assert response["Cross-Origin-Resource-Policy"] == "same-origin"
    assert "wasm-unsafe-eval" in response["Content-Security-Policy"]
    assert "immutable" in response["Cache-Control"]
    assert client.get(path + "other.py").status_code == 404
    assert client.get(path + "manifest.json").status_code == 404
    (folder / filename).write_bytes(b"changed")
    assert client.get(path + filename).status_code == 404
    (folder / "manifest.json").write_bytes(json.dumps({filename: sha256(b"changed")}).encode())
    assert client.get(path + filename).status_code == 404
    (tmp_path / "index.html").write_bytes(b"home")
    assert "unsafe-eval" not in client.get("/")["Content-Security-Policy"]


def test_workflow_check_bound_to_one_version_and_exact_result():
    from pydantic import ValidationError

    from solvio.analysis_records import AnalysisRecord

    step = dict(operation="summary", x="c1", y=None, missing="common", unit="", yUnit="")
    settings = {
        "kind": "workflow",
        "rowCoverage": True,
        "plan": {"steps": [step, dict(step, operation="counts", x="c2")], "focus": 0},
    }
    check = dict(
        input="a" * 64,
        output="b" * 64,
        fileVersion=2,
        python="3.14.0",
        runtime="c" * 64,
        scriptSha256="d" * 64,
        resultSha256="e" * 64,
    )
    pin = {"id": "a69c34fa-ca65-4840-a8fc-7e0c39f9e91b", "format": "csv", "number": 2}
    record = dict(
        version="solvio.chat-run.v1",
        input=check["input"],
        output=check["output"],
        settings=settings,
        files=[pin],
        pythonCheck=check,
    )
    assert AnalysisRecord.model_validate(record).model_dump(exclude_unset=True) == record
    shared = dict(record, settings=dict(settings, sharedRows=True))
    assert AnalysisRecord.model_validate(shared).model_dump(exclude_unset=True) == shared
    del shared["pythonCheck"]
    assert AnalysisRecord.model_validate(shared).model_dump(exclude_unset=True) == shared
    for invalid in (
        dict(files=None),
        dict(settings=dict(settings, sharedRows="yes")),
        dict(settings=dict(settings, sharedRows=True, rowCoverage=False)),
    ):
        with pytest.raises(ValidationError):
            AnalysisRecord.model_validate(shared | invalid)
    for update in (
        dict(input="f" * 64),
        dict(output="f" * 64),
        dict(files=None),
        dict(files=[dict(pin, number=3)]),
        dict(pythonCheck=dict(check, python="unknown")),
        dict(pythonCheck=dict(check, resultSha256="short")),
        dict(pythonCheck=dict(check, code="arbitrary")),
        dict(pythonCheck=dict(check, secondInput="d" * 64, secondFileVersion=3)),
        dict(settings=dict(settings, rowCoverage=False)),
        dict(settings=dict(kind="table", plan=step)),
    ):
        with pytest.raises(ValidationError):
            AnalysisRecord.model_validate(record | update)
