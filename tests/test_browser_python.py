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
