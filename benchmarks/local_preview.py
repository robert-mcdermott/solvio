"""Explicit integration test for a local rootless Podman installation."""

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import pytest

from solvio.local import ROOT, runner_env


def test_managed_preview():
    """Build and supervise a disposable preview without access to the user's workspace DB."""
    if not shutil.which("podman"):
        pytest.skip("Install rootless Podman before running the managed preview test")
    args = []
    if connection := os.environ.get("SOLVIO_TEST_PODMAN_CONNECTION"):
        args.extend(["--connection", connection])
    # Short path for Unix sockets. Do not copy the parent .env or .solvio directory.
    with TemporaryDirectory(dir="/tmp") as work:
        root = Path(work)
        for name in ("deploy/analysis", "deploy/worker", "solvio", "frontend/dist"):
            shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "manage.py", root)
        env = runner_env()
        subprocess.run(
            [sys.executable, "manage.py", "migrate", "--noinput"],
            cwd=root,
            env=env,
            check=True,
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        preview = subprocess.Popen(
            [sys.executable, "-m", "solvio.local", "--runner", *args, "--port", str(port)],
            cwd=root,
            env=env,
        )
        try:
            deadline = time.monotonic() + 1350
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
                while True:
                    assert preview.poll() is None, "Launcher exited during startup"
                    assert time.monotonic() < deadline, "Preview did not start"
                    try:
                        workspace = client.get("/api/workspace").raise_for_status().json()
                    except httpx.ConnectError:
                        time.sleep(0.5)
                        continue
                    break
                assert workspace["bootstrapPilot"] and workspace["anndataPilot"]
                catalog = client.get("/api/analysis/bootstrap/environments").raise_for_status()
                assert any(
                    o["engine"] == "podman" and o["generated"] and o["r_version"]
                    for o in catalog.json()["options"]
                )
                for endpoint in ("bootstrap", "anndata"):
                    path = root / ".solvio" / f"{endpoint}.sock"
                    assert path.is_socket() and path.stat().st_mode & 0o077 == 0
        finally:
            if preview.poll() is None:
                preview.terminate()
            preview.wait(timeout=35)
        assert not list((root / ".solvio").glob("*.sock"))
        assert preview.returncode == 0
