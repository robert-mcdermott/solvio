import json
import zipfile

import httpx
import pytest

from solvio.verify_anndata import Mismatch, check_input, digest, verify


def encoded(value):
    return json.dumps(value).encode()


@pytest.fixture
def parts():
    environment = {
        "script": digest(b"inspector"),
        "lock": digest(b"lock"),
        "python": "3.12",
        "numpy": "2.5",
        "h5py": "3.16",
    }
    image = "a" * 64
    inventory = {
        "sha256": digest(b"original"),
        "observations": 2,
        "variables": 1,
        "X": None,
        "layers": {},
        "fields": {
            "donor": {"missing": 0, "distinct": 1, "units": None},
            "visit": {"missing": 0, "distinct": 2, "units": "day"},
        },
    }
    report = {
        "schema": "solvio.anndata.inventory.v1",
        "inventory": inventory,
        "image": image,
        "environment": environment,
        "candidates": {"donor": ["donor"], "visit": ["visit"], "condition": [], "sample": []},
    }
    intent = {
        "groupBy": "visit",
        "steps": ["missingness", "coverage", "complete_visits", "donor_plot"],
    }
    plan = {
        "operation": "anndata.coverage.v1",
        "sha256": inventory["sha256"],
        "image": image,
        "mapping": {"donor": "donor", "sample": "", "condition": "", "visit": "visit"},
    }
    counts = {"observations": 2, "donor": {"missing": 0, "distinct": 1}, "sample": None}
    group = {
        "condition": None,
        "counts": counts,
        "at_all_visits": 1,
        "visits": [{"visit": v, "counts": {**counts, "observations": 1}} for v in ("0", "1")],
    }
    coverage = {
        "counts": counts,
        "plan": plan,
        "shared_donors": 0,
        "conflicting_samples": 0,
        "groups": [group],
    }
    summary = {
        "report": report,
        "coverage": coverage,
        "proposal": {"intent": intent, "source": "Browser rules", "edited": False},
        "metric": "Donors",
    }
    workflow = {
        "schema": "solvio.anndata.workflow.v1",
        "intent": intent,
        "runner": {"image": image, "script": environment["script"], "lock": environment["lock"]},
        "fields": {k: {"name": k, "units": v["units"]} for k, v in inventory["fields"].items()},
    }
    manifest = {
        "schema": "solvio.anndata.bundle.v1",
        "exportVersion": "test",
        "image": image,
        "environment": environment,
        "sourceIncluded": True,
        "inputSha256": inventory["sha256"],
        "operation": plan["operation"],
        "displayedFigure": "Donors",
        "workflowSha256": digest(encoded(workflow)),
        "summarySha256": digest(encoded(summary)),
    }
    return {
        "manifest.json": encoded(manifest),
        "summary.json": encoded(summary),
        "workflow.json": encoded(workflow),
        "runner/uv.lock": b"lock",
        "runner/h5ad.py": b"inspector",
        "runner/LICENSE": b"license",
        "methods.txt": b"draft",
        "review.json": b"[]",
        "report.html": b"report",
        "figure.svg": b"figure",
        "README.txt": b"notes",
    }


def pack(tmp_path, parts):
    path = tmp_path / "review.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, value in parts.items():
            archive.writestr(name, value)
        archive.writestr("SHA256SUMS", "".join(f"{digest(parts[n])}  {n}\n" for n in sorted(parts)))
    return path


def test_verify_and_replay_only_when_requested(tmp_path, parts, monkeypatch):
    snapshot = verify(pack(tmp_path, parts))
    calls = []

    def respond(request):
        calls.append(request.url.path)
        if request.url.path == "/":
            assert request.content == b"original"
            return httpx.Response(
                200, json=snapshot.report.model_dump(by_alias=True, exclude_unset=True)
            )
        header, data = request.content.split(b"\n", 1)
        assert json.loads(header) == snapshot.coverage.plan.model_dump()
        assert data == b"original"
        result = snapshot.coverage.model_dump(exclude_unset=True)
        if len(calls) > 2:
            result["shared_donors"] = 1
        return httpx.Response(200, json=result)

    monkeypatch.setattr(httpx, "HTTPTransport", lambda **kwargs: httpx.MockTransport(respond))
    source = tmp_path / "original.h5ad"
    source.write_bytes(b"changed")
    with pytest.raises(Mismatch, match="fingerprint"):
        check_input(snapshot, source, True)
    source.write_bytes(b"original")
    check_input(snapshot, source)
    assert calls == []
    check_input(snapshot, source, True)
    assert calls == ["/", "/coverage"]
    with pytest.raises(Mismatch, match="coverage differs"):
        check_input(snapshot, source, True)


@pytest.mark.parametrize(
    "case", ["extra", "duplicate", "size", "source", "manifest", "mapping", "figure", "checksum"]
)
def test_refuse_invalid_bundles(tmp_path, parts, case):
    manifest = json.loads(parts["manifest.json"])
    if case == "extra":
        parts["../escape"] = b"invalid"
    if case == "size":
        parts["report.html"] = b"x" * (2 * 1024**2)
    if case == "source":
        parts["runner/h5ad.py"] = b"other"
    if case == "manifest":
        manifest["inputSha256"] = "f" * 64
    if case == "mapping":
        workflow = json.loads(parts["workflow.json"])
        workflow["fields"]["visit"]["units"] = "week"
        parts["workflow.json"] = encoded(workflow)
        manifest["workflowSha256"] = digest(parts["workflow.json"])
    if case == "figure":
        del parts["figure.svg"]
    parts["manifest.json"] = encoded(manifest)
    path = pack(tmp_path, parts)
    if case == "checksum":
        with zipfile.ZipFile(path, "w") as archive:
            for name, value in parts.items():
                archive.writestr(name, value)
            archive.writestr("SHA256SUMS", "outdated")
    if case == "duplicate":
        with pytest.warns(UserWarning), zipfile.ZipFile(path, "a") as archive:
            archive.writestr("workflow.json", b"replacement")
    with pytest.raises(Mismatch):
        verify(path)
    assert not (tmp_path / "escape").exists()
