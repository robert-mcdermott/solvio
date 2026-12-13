import base64
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from solvio import analysis_packages as packages
from solvio import build_environment as builder
from solvio.bootstrap_contract import BootstrapResult, FigureResult
from solvio.podman_runner import BootstrapRunner, figure_runner

BASE = "a" * 64
IMAGE = "b" * 64
SPEC = packages.specification(BASE, "aarch64", "3.12.12")


def test_plan_binds_base_interpreter_architecture_and_source(monkeypatch):
    for args in [
        (IMAGE, "aarch64", "3.12.12"),
        (BASE, "x86_64", "3.12.12"),
        (BASE, "aarch64", "3.12.13"),
    ]:
        assert packages.specification(*args)["fingerprint"] != SPEC["fingerprint"]
    with pytest.raises(ValueError):
        packages.specification("latest", "aarch64", "3.12.12")
    with pytest.raises(ValueError):
        packages.build_context(SPEC, bytes(packages.SEABORN.size))
    monkeypatch.setattr(packages, "RECIPE", packages.RECIPE + "\n")
    assert packages.specification(BASE, "aarch64", "3.12.12") != SPEC


async def test_only_reviewed_bytes_enter_networkless_build(monkeypatch):
    data = b"example"
    wheel = replace(packages.SEABORN, size=len(data), sha256=hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(packages, "SEABORN", wheel)
    monkeypatch.setattr(builder, "SEABORN", wheel)
    monkeypatch.setattr(builder, "download", AsyncMock(return_value=data))
    plan = packages.specification(BASE, "aarch64", "3.12.12")
    with pytest.raises(ValueError):
        packages.build_context(plan | {"wheel": {"url": "other"}}, data)
    with pytest.raises(ValueError):
        packages.build_context(plan, b"Example")

    async def inspect(command, **kwargs):
        assert {"--network=none", "--pull=never", "--http-proxy=false"} <= set(command)
        assert not any(
            a.startswith(("--mount", "--volume", "--secret", "--build-arg")) for a in command
        )
        folder = Path(command[-1])
        assert {p.name for p in folder.iterdir()} == {
            wheel.filename,
            "Containerfile",
            "environment.json",
            "entry.py",
            "histogram.py",
        }
        assert (folder / wheel.filename).read_bytes() == data
        assert json.loads((folder / "environment.json").read_text()) == plan
        recipe = (folder / "Containerfile").read_text()
        assert recipe.startswith("FROM " + BASE + "\n")
        assert "--offline --no-index --no-deps --no-build" in recipe
        assert recipe.endswith("USER 65532:65532\n")
        return IMAGE.encode()

    monkeypatch.setattr(builder, "command", inspect)
    assert await builder.build(["podman"], plan) == IMAGE


async def test_build_approval_and_verified_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(builder, "CACHE", tmp_path / "private")
    build = AsyncMock(return_value=IMAGE)
    monkeypatch.setattr(builder, "build", build)
    seen = []

    async def probe(self):
        seen.append(self.image)
        meta = {
            "code": (packages.BUNDLE / "visits.py").read_text(),
            "lock": SPEC["lock"],
            "architecture": SPEC["architecture"],
            "python": SPEC["python"],
            "bootstrap": packages.digest((packages.BUNDLE / "bootstrap.py").read_text()),
            "libraries": {"numpy": "2"},
        }
        if self.image != BASE:
            meta["environment"] = SPEC
            meta["histogram"] = SPEC["files"]["histogram.py"]
            meta["libraries"]["seaborn"] = packages.SEABORN.version if self.image == IMAGE else "0"
        return json.dumps(meta).encode()

    monkeypatch.setattr(BootstrapRunner, "container", probe)
    plan = await builder.prepare(None, BASE, None)
    assert plan["review"] == SPEC
    with pytest.raises(ValueError, match="Approval"):
        await builder.prepare(None, BASE, "f" * 64)
    build.assert_not_awaited()
    first = await builder.prepare(None, BASE, SPEC["fingerprint"])
    assert first["image"] == IMAGE and not first["reused"]
    second = await builder.prepare(None, BASE, SPEC["fingerprint"])
    assert second["reused"] and seen[-2:] == [BASE, IMAGE]
    path = Path(first["receipt"])
    record = json.loads(path.read_text())
    path.write_text(json.dumps(record | {"image": "c" * 64}))
    with pytest.raises(RuntimeError, match="Rebuild"):
        await builder.prepare(None, BASE, SPEC["fingerprint"])
    path.write_text(json.dumps(record | {"environment": {}}))
    with pytest.raises(ValueError, match="differs"):
        await builder.prepare(None, BASE, SPEC["fingerprint"])
    build.assert_awaited_once()


def test_figure_contract_is_separate_and_bounded():
    estimate = {"included": 2, "excluded": 1, "estimate": 2.0, "interval95": None}
    with pytest.raises(ValueError):
        FigureResult(**estimate)
    with pytest.raises(ValueError):
        BootstrapResult(**estimate, histogram="additional output")
    for value in ("x" * 180001, "not base64", base64.b64encode(b"not a PNG").decode()):
        with pytest.raises(ValueError):
            FigureResult(**estimate, histogram=value)


def test_portable_request_is_fixed_and_contains_no_build_authority(tmp_path):
    path = tmp_path / "request.json"
    data = packages.package_request()
    assert set(data) == {"format", "capability", "purpose", "package", "version", "sha256"}
    path.write_text(json.dumps(data))
    builder.validate_request(path)
    for patch in (
        {"url": "other"},
        {"approve": "yes"},
        {"package": "foo"},
        {"version": "latest"},
        {"purpose": "other"},
        {"sha256": "0" * 64},
    ):
        path.write_text(json.dumps(data | patch))
        with pytest.raises(ValueError):
            builder.validate_request(path)
    path.write_text(" " * 2049 + json.dumps(data))
    with pytest.raises(ValueError):
        builder.validate_request(path)


async def test_figure_image_must_extend_primary(monkeypatch):
    base = BootstrapRunner(None, BASE)
    base.profile = {}

    async def fake(self):
        self.profile = {"environment": {"base": BASE}}

    monkeypatch.setattr(BootstrapRunner, "prepare", fake)
    assert (await figure_runner(None, base, IMAGE)).image == IMAGE
    base.image = "c" * 64
    with pytest.raises(ValueError, match="selected standard"):
        await figure_runner(None, base, IMAGE)
