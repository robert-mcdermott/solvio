"""The script that builds worker images, with a stand-in container engine."""

import importlib.util
import io
import json
import subprocess
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "deploy/build_images.py"
OLD, NEW, BASE = ("sha256:" + letter * 64 for letter in "abc")


@pytest.fixture
def script():
    spec = importlib.util.spec_from_file_location("build_images", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Engine:
    """Keep tags as Docker does. A build gives the image that the test chose."""

    def __init__(self, tags, *, prefix="sha256:"):
        self.tags, self.prefix, self.calls = dict(tags), prefix, []

    def __call__(self, args, **options):
        self.calls.append(args)
        out, code = "", 0
        if args[1:3] == ["image", "inspect"]:
            found = self.tags.get(args[3])
            out, code = (found.replace("sha256:", self.prefix), 0) if found else ("", 1)
        elif args[1] == "build":
            tag = args[args.index("-t") + 1]
            self.tags[tag] = BASE if "base" in tag else NEW
        elif args[1] == "tag":
            self.tags[args[3]] = self.tags.get(args[2], args[2])
        elif args[1] == "rmi":
            del self.tags[args[2]]
        text = options.get("text")
        return subprocess.CompletedProcess(args, code, out if text else out.encode(), b"")


@pytest.fixture
def linux(script, monkeypatch):
    monkeypatch.setattr(script.sys, "platform", "linux")
    monkeypatch.setattr(script.shutil, "which", lambda name: "/usr/bin/" + name)

    def use(tags, **options):
        engine = Engine(tags, **options)
        monkeypatch.setattr(script.subprocess, "run", engine)
        return engine

    return use


def test_a_checked_image_replaces_the_old_one_and_keeps_it(script, linux, monkeypatch, capsys):
    engine = linux({"localhost/solvio-code:local": OLD})

    def check(name, image):
        # Until the checks pass, workers still find the image they had.
        assert engine.tags["localhost/solvio-code:local"] == OLD and image == NEW
        return {"containment": "22 passed, 0 failed"}

    monkeypatch.setattr(script, "check_code", check)
    assert script.main(["code"]) == 0
    assert engine.tags == {
        "localhost/solvio-code:local": NEW,
        "localhost/solvio-code:previous": OLD,
    }
    said = capsys.readouterr().out
    assert f'code_images: ["{NEW}"]' in said and f"replaced {OLD}" in said


def test_a_failed_check_leaves_the_installed_image(script, linux, monkeypatch, capsys):
    engine = linux({"localhost/solvio-code:local": OLD})

    def check(name, image):
        raise script.Failed("The containment check failed.\n    FAIL network")

    monkeypatch.setattr(script, "check_code", check)
    assert script.main(["code"]) == 1
    assert engine.tags["localhost/solvio-code:local"] == OLD
    assert "localhost/solvio-code:previous" not in engine.tags
    said = capsys.readouterr().out
    assert "FAIL network" in said and "solvio-code:local is unchanged" in said
    assert "code_images" not in said


def test_an_unchanged_image_does_not_push_out_the_previous_one(script, linux, monkeypatch):
    tags = {"localhost/solvio-code:local": NEW, "localhost/solvio-code:previous": OLD}
    engine = linux(tags)
    monkeypatch.setattr(script, "check_code", lambda *_: {})
    assert script.main(["code"]) == 0
    assert engine.tags == tags


def test_the_builtin_image_uses_the_base_built_with_it(script, linux, monkeypatch, capsys):
    engine = linux({"localhost/solvio-base:local": OLD}, prefix="")
    monkeypatch.setattr(script, "check_builtin", lambda *_: {"r_version": "4.2.2"})
    assert script.main(["worker", "--engine", "podman", "--fresh"]) == 0
    base, worker = [c for c in engine.calls if c[1] == "build"]
    assert "WITH_R=1" in base and "BASE=localhost/solvio-base:new" in worker
    assert "--network=none" in worker and "--network=none" not in base
    assert all("--http-proxy=false" in c and "--no-cache" in c for c in (base, worker))
    assert engine.tags["localhost/solvio-base:local"] == BASE
    said = capsys.readouterr().out
    assert f'images: ["{NEW}"]' in said and "r_version: 4.2.2" in said
    # The server refuses an enrolled worker whose image changes.
    assert "enroll each node again" in said and "private file" not in said


def test_the_code_check_fails_when_a_method_test_fails(script, linux, monkeypatch):
    def broken(args, **options):
        code = int("run" in args)
        out = b"1 failed, 131 passed" if code else b"ok\n22 passed, 0 failed"
        return subprocess.CompletedProcess(args, code, out)

    monkeypatch.setattr(script.subprocess, "run", broken)
    with pytest.raises(script.Failed, match="131 passed"):
        script.check_code("docker", NEW)


def test_only_tracked_files_are_sent(script):
    with tarfile.open(fileobj=io.BytesIO(script.tracked("deploy/code", "solvio/methods"))) as tar:
        members = tar.getmembers()
    names = [m.name for m in members]
    assert "deploy/code/Containerfile" in names and "solvio/methods/v3.py" in names
    assert not [n for n in names if "__pycache__" in n or "/.env" in n]
    assert {(m.uid, m.uname) for m in members} == {(0, "")}


def test_everything_the_recipes_copy_is_sent(script):
    with tarfile.open(fileobj=io.BytesIO(script.tracked(*script.SOURCES))) as tar:
        sent = set(tar.getnames())
    for folder in ("analysis", "code", "worker"):
        recipe = (SCRIPT.parent / folder / "Containerfile").read_text()
        for line in recipe.splitlines():
            if line.startswith("COPY "):
                for name in line.split()[1:-1]:
                    assert f"deploy/{folder}/{name}" in sent
    assert "deploy/code/check_containment.py" in sent and "deploy/worker/driver.sh" in sent


def test_hosts_report_separately(script, monkeypatch, capsys):
    def there(host, images, engine, fresh, sources):
        if host == "b":
            raise script.Failed("The build did not finish.")
        return {"code": {"image": NEW, "replaced": None}}

    monkeypatch.setattr(script, "tracked", lambda *_: b"")
    monkeypatch.setattr(script, "build_there", there)
    assert script.main(["code", "--host", "a", "--host", "b"]) == 1
    said = capsys.readouterr().out
    assert "FAILED on b" in said and f"a: code {NEW}" in said


def test_a_remote_build_returns_its_report(script, tmp_path, monkeypatch, capsys):
    """Run the real remote command with a stand-in for SSH and for the build script."""
    fake = tmp_path / "ssh"
    fake.write_text('#!/bin/sh\nwhile [ "$1" != -- ]; do shift; done\nshift 2\nexec sh -c "$*"\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{script.os.environ['PATH']}")
    report = {"code": {"image": NEW, "replaced": OLD}}
    program = (
        "import os, sys\nprint('in', os.getcwd())\nprint('args', *sys.argv[1:])\n"
        f"print({script.REPORT + json.dumps(report)!r})\n"
    ).encode()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        info = tarfile.TarInfo("deploy/build_images.py")
        info.size = len(program)
        tar.addfile(info, io.BytesIO(program))
    found = script.build_there("me@node", ["code"], "podman", True, out.getvalue())
    said = capsys.readouterr().out
    assert found == report and "node: args code --engine podman --report --fresh" in said
    assert not Path(said.split("node: in ")[1].splitlines()[0]).exists()


@pytest.mark.parametrize("host", ["-oProxyCommand=id", "a b", "a;id", ""])
def test_a_host_cannot_be_an_option(script, host):
    with pytest.raises(SystemExit):
        script.main(["code", "--host=" + host])


def test_a_computer_that_is_not_linux_is_refused(script, monkeypatch, capsys):
    monkeypatch.setattr(script.sys, "platform", "darwin")
    assert script.main(["code"]) == 1
    assert "--host" in capsys.readouterr().out
