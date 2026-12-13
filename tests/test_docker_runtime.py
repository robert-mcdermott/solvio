import asyncio
import json
import os
import socket
from pathlib import Path

import pytest

from solvio import podman_runner as pilot
from solvio.analysis_packages import BUNDLE
from solvio.docker_runtime import ENTRY
from solvio.visit_contract import digest

IMAGE = "a" * 64
INFO = b'linux 2 systemd ["name=seccomp,profile=builtin","name=rootless"]'
INSPECT = f"sha256:{IMAGE} null".encode()


@pytest.fixture
def endpoint(tmp_path, monkeypatch):
    # Bind a short relative name even on macOS with long temporary paths.
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "d.sock"
    with socket.socket(socket.AF_UNIX) as sock:
        sock.bind(path.name)
        yield path


@pytest.mark.parametrize(
    "cls,action",
    [
        (pilot.Runner, []),
        (pilot.ScatterRunner, ["scatter"]),
        (pilot.BootstrapRunner, ["bootstrap"]),
    ],
)
async def test_rootless_docker_contract(endpoint, monkeypatch, cls, action):
    calls = []

    async def command(args, data, *, timeout, env):
        assert args[:2] == ["docker", "--config"]
        assert not list(Path(args[2]).iterdir())
        assert args[3:5] == ["--host", "unix://" + str(endpoint)]
        assert env == {"PATH": os.environ["PATH"], "HOME": args[2]}
        calls.append(args)
        if args[5] == "info":
            return INFO
        if args[5] == "image":
            assert args[-1] == "sha256:" + IMAGE
            return INSPECT
        assert args[5] == "run" and timeout == 25
        assert {
            "--network=none",
            "--read-only",
            "--pull=never",
            "--rm",
            "--no-healthcheck",
            "--memory=512m",
            "--memory-swap=512m",
            "--cpus=1",
            "--pids-limit=64",
            "--security-opt=no-new-privileges",
            "--cap-drop=ALL",
            "--user=65532:65532",
            "--entrypoint=/usr/bin/timeout",
            "--cgroupns=private",
        } <= set(args)
        assert not any(
            x.startswith(
                (
                    "--volume",
                    "--mount",
                    "--env",
                    "--privileged",
                    "--image-volume",
                    "--timeout",
                    "--http-proxy",
                    "--read-only-tmpfs",
                )
            )
            for x in args
        )
        tail = args[args.index("sha256:" + IMAGE) + 1 :]
        if data:
            assert tail == ENTRY + action and data == b"synthetic"
            return b"done"
        assert tail == ENTRY + ["probe"]
        return json.dumps(
            {
                "code": (BUNDLE / "visits.py").read_text(),
                **{
                    k: digest((BUNDLE / p).read_text())
                    for k, p in (
                        ("lock", "uv.lock"),
                        ("bootstrap", "bootstrap.py"),
                        ("scatter", "scatter.py"),
                    )
                },
            }
        ).encode()

    monkeypatch.setattr(pilot, "command", command)
    runner = cls(None, IMAGE, docker_socket=endpoint)
    await runner.prepare()
    assert runner.profile["engine"] == "docker"
    assert runner.profile["entry"] == ENTRY
    assert await runner.container(b"synthetic") == b"done"
    assert [a[5] for a in calls] == ["info", "image", "run"] * 2
    assert not any(Path(a[2]).exists() for a in calls)


@pytest.mark.parametrize(
    "host,image",
    [
        (INFO.replace(b"name=rootless", b"name=apparmor"), INSPECT),
        (INFO.replace(b"seccomp", b"other"), INSPECT),
        (INFO.replace(b"systemd", b"none"), INSPECT),
        (INFO.replace(b"linux 2", b"linux 1"), INSPECT),
        (INFO, INSPECT.replace(IMAGE.encode(), b"b" * 64)),
        (INFO, INSPECT.replace(b"null", b'{"/data":{}}')),
    ],
)
async def test_reject_before_data_transfer(endpoint, monkeypatch, host, image):
    async def command(args, data, **kwargs):
        assert not data and args[5] in ("info", "image")
        return host if args[5] == "info" else image

    monkeypatch.setattr(pilot, "command", command)
    with pytest.raises(RuntimeError):
        await pilot.Runner(None, IMAGE, docker_socket=endpoint).container(b"private")


@pytest.mark.parametrize("exc", [asyncio.CancelledError, TimeoutError, ValueError])
async def test_remove_only_this_container_even_if_already_gone(endpoint, monkeypatch, exc):
    calls = []

    async def command(args, *a, **kwargs):
        if args[5] == "info":
            return INFO
        if args[5] == "image":
            return INSPECT
        calls.append(args)
        if args[5] == "run":
            raise exc
        raise RuntimeError("already removed")

    monkeypatch.setattr(pilot, "command", command)
    with pytest.raises(exc):
        await pilot.ScatterRunner(None, IMAGE, docker_socket=endpoint).container()
    run, remove = calls
    name = run[run.index("--name") + 1]
    assert name.startswith("solvio-scatter-")
    assert remove[5:] == ["rm", "--force", name]


async def test_no_remote_or_implicit_fallback(tmp_path):
    with pytest.raises(ValueError):
        pilot.Runner("connection", IMAGE, docker_socket=tmp_path / "socket")
    with pytest.raises(ValueError):
        pilot.Runner(None, IMAGE, docker_socket="tcp://example.org:2375")
    with pytest.raises(RuntimeError):
        await pilot.Runner(None, IMAGE, docker_socket=tmp_path / "missing").check()
