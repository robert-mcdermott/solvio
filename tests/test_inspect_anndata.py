"""No HDF5 dependency on the application host."""

import hashlib
import json
from unittest.mock import AsyncMock, call

import pytest

from solvio import inspect_anndata as pilot

DATA = b"synthetic"
IMAGE = "a" * 64


def encode(data):
    return json.dumps(data).encode()


@pytest.fixture
def environment():
    return {
        "script": hashlib.sha256((pilot.BUNDLE / "h5ad.py").read_bytes()).hexdigest(),
        "lock": hashlib.sha256((pilot.BUNDLE / "uv.lock").read_bytes()).hexdigest(),
        "python": "3.12.10",
        "numpy": "2.3.0",
        "h5py": "3.16.0",
    }


@pytest.fixture
def inventory():
    return {
        "sha256": hashlib.sha256(DATA).hexdigest(),
        "observations": 4,
        "variables": 3,
        "X": {"storage": "csc", "units": None},
        "layers": {},
        "fields": {"donor_id": {"distinct": 2, "missing": 1, "units": None}},
    }


async def test_isolated_aggregate_and_provenance(monkeypatch, environment, inventory):
    command = AsyncMock(side_effect=[encode(environment), encode(inventory)])
    check = AsyncMock()
    runner = pilot.InspectionRunner("local", IMAGE)
    monkeypatch.setattr(runner, "check", check)
    monkeypatch.setattr("solvio.podman_runner.command", command)
    report = await runner.inspect(DATA)
    assert report["environment"] == environment
    assert report["image"] == IMAGE
    assert report["candidates"] == {
        "donor": ["donor_id"],
        "sample": [],
        "condition": [],
        "visit": [],
    }
    assert "1 missing   2 distinct   1 repeated" in pilot.summary(report)
    assert check.await_count == 2 and command.await_count == 2
    for invocation, mode, payload in zip(
        command.await_args_list, ("inspect-probe", "inspect"), (b"", b"null\n" + DATA), strict=True
    ):
        args, stdin = invocation.args
        assert args[-2:] == [IMAGE, mode] and stdin == payload
        assert {
            "--network=none",
            "--read-only",
            "--memory=512m",
            "--timeout=20",
            "--pull=never",
        } <= set(args)
        assert not any(arg.startswith(("--mount", "--volume")) for arg in args)


@pytest.mark.parametrize("key", ["script", "lock"])
async def test_image_mismatch_stops_before_data(environment, key):
    runner = pilot.InspectionRunner(None, IMAGE)
    runner.container = AsyncMock(return_value=encode({**environment, key: "0" * 64}))
    with pytest.raises(pilot.InspectionError, match="Rebuild"):
        await runner.inspect(DATA)
    assert runner.container.await_args_list == [call()]


@pytest.mark.parametrize(
    "change",
    [
        {"sha256": "1" * 64},
        {"values": ["sensitive"]},
        {"observations": 1},
        {"fields": {"sample": {"missing": 1, "distinct": 0, "units": None}}},
        {"fields": {"\x1b[31m": {"missing": 0, "distinct": 2, "units": None}}},
        {"X": {"storage": "unknown", "units": None}},
    ],
)
async def test_invalid_output_is_not_forwarded(change, environment, inventory):
    runner = pilot.InspectionRunner(None, IMAGE)
    runner.container = AsyncMock(side_effect=[encode(environment), encode({**inventory, **change})])
    with pytest.raises(pilot.InspectionError) as exc:
        await runner.inspect(DATA)
    assert "sensitive" not in str(exc.value)


def test_preserve_ambiguous_fields():
    assert pilot.candidates(
        ["donorID", "subject_id", "time.point", "Sample ID", "case_status"]
    ) == {
        "donor": ["donorID", "subject_id"],
        "visit": ["time.point"],
        "sample": ["Sample ID"],
        "condition": [],
    }


def test_input_bound(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "MAX_BYTES", 4)
    for name, data in [("bad.csv", b"x"), ("big.h5ad", b"12345"), ("empty.h5ad", b"")]:
        path = tmp_path / name
        path.write_bytes(data)
        with pytest.raises(pilot.InspectionError):
            pilot.read_input(path)
