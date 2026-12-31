"""The setup command on a worker, and the SSH connection that carries it."""

import asyncio
import importlib.util
import io
import json
import sys
import tarfile
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from django.core.management import CommandError, call_command
from django.test import Client

from solvio import worker_setup
from solvio.management.commands import connect_worker
from tests.test_worker_setup import BUILTIN, CODE, FACTS, desk  # noqa: F401

pytestmark = pytest.mark.django_db
SERVER = "https://solvio.example.org"
IMAGES = dict(code=dict(image=CODE), builtin=dict(image=BUILTIN, r_version="4.2.2"))


@pytest.fixture
def node(desk, monkeypatch, tmp_path, capsys):  # noqa: F811
    """This machine as a worker, with the build and the service manager left out."""
    spec = importlib.util.spec_from_file_location("solvio_node", worker_setup.SCRIPT)
    setup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(setup)
    client, folder = Client(), tmp_path / "worker"
    state = SimpleNamespace(setup=setup, folder=folder, desk=desk, calls=[], kinds=None, fail="")

    def call(self, method, path, data=None):
        state.calls.append(path)
        extra = dict(HTTP_AUTHORIZATION="Bearer " + self.token) if self.token else {}
        send = client.get if method == "GET" else client.post
        body = {} if method == "GET" else dict(data=data, content_type="application/json")
        answer = send("/api/worker/" + path, **body, **extra)
        return answer.status_code, answer.content, answer.headers

    def build(source, kinds, name, agent, status):
        assert (source / "deploy/build_images.py").exists()
        state.kinds = kinds
        if state.fail:
            raise setup.Failed(state.fail)
        agent.write_text("agent")
        return {k: IMAGES[k] for k in kinds if k in IMAGES}

    monkeypatch.setattr(setup.Server, "call", call)
    monkeypatch.setattr(setup.Status, "run", lambda self: None)
    monkeypatch.setattr(setup, "check", lambda folder: FACTS)
    monkeypatch.setattr(setup, "build", build)
    monkeypatch.setattr(setup, "systemd", lambda: False)
    monkeypatch.setenv("SOLVIO_WORKER_DIR", str(folder))

    def run(added=None, address=SERVER):
        command = added.json()["setupCommand"] if added else ""
        monkeypatch.setenv("SOLVIO_CODE", command.partition("SOLVIO_CODE=")[2].partition(" ")[0])
        done = setup.main([address])
        return done, capsys.readouterr().out

    state.run = run
    return state


def test_the_command_installs_a_worker(node):
    added = node.desk.add()
    done, said = node.run(added)
    assert done == 0 and "lab-server is installed" in said
    # Only what was chosen is built, and the limits come from the page.
    assert node.kinds == ["code", "agent"]
    config = json.loads((node.folder / "agent.json").read_text())
    assert config["server"] == SERVER and config["image"] == "" and config["socket"] == ""
    assert config["code"] == dict(image=CODE, cpus=4, memoryMB=8192, seconds=600, filesGB=50)
    for name in ("agent.json", "enrollment.json"):
        assert (node.folder / name).stat().st_mode & 0o777 == 0o600
    assert node.folder.stat().st_mode & 0o777 == 0o700
    # The code itself is not kept, the temporary sources are gone and removal is possible.
    code = added.json()["setupCommand"].partition("SOLVIO_CODE=")[2].split()[0]
    assert code not in (node.folder / "enrollment.json").read_text()
    assert not list(node.folder.glob("build-*")) and (node.folder / "setup.py").exists()
    assert node.desk.poll(config["token"]).status_code == 200
    assert node.desk.row()["state"] == "ready"


def test_a_failed_setup_continues_with_the_same_command(node):
    added = node.desk.add(builtin=True)
    node.fail = "The containment check failed."
    done, said = node.run(added)
    assert done == 1 and "NOT FINISHED. The containment check failed." in said
    row = node.desk.row()
    assert row["state"] == "failed" and row["step"] == node.fail
    assert not (node.folder / "agent.json").exists()
    node.fail = ""
    done, _ = node.run(added)
    assert done == 0 and node.kinds == ["code", "builtin", "agent"]
    assert node.calls.count("enroll") == 1


def test_an_update_needs_no_code(node):
    assert "Copy the whole command" in node.run()[1]
    node.run(node.desk.add())
    before = json.loads((node.folder / "agent.json").read_text())["token"]
    node.desk.act("lab-server", "settings", limits=dict(cpus=8, memoryMB=8192, seconds=600))
    assert node.run()[0] == 0
    after = json.loads((node.folder / "agent.json").read_text())
    assert after["token"] == before and after["code"]["cpus"] == 8


def test_a_failed_update_keeps_the_installed_worker(node):
    node.run(node.desk.add())
    before = (node.folder / "agent.json").read_bytes()
    node.fail = "The methods failed."
    assert node.run()[0] == 1
    assert (node.folder / "agent.json").read_bytes() == before


def test_codes_and_servers_that_cannot_work(node):
    added = node.desk.add()
    node.run(added)
    # A worker of one server is never taken over by another.
    done, said = node.run(added, "https://other.example.org")
    assert done == 1 and f"already a worker for {SERVER}" in said
    (node.folder / "enrollment.json").unlink()
    done, said = node.run(added)
    assert done == 1 and "used before or has expired" in said
    for address in ("http://solvio.example.org", SERVER + "/x", "https://a:b@example.org", "--x"):
        assert node.run(added, address)[0] == 1


def test_a_removed_worker_is_told_so(node):
    node.run(node.desk.add())
    node.desk.act("lab-server", "remove")
    done, said = node.run()
    assert done == 1 and "no longer knows this worker" in said


def test_removing_deletes_only_a_worker(node, tmp_path, monkeypatch):
    other = tmp_path / "other"
    other.mkdir()
    (other / "notes.txt").write_text("keep")
    monkeypatch.setenv("SOLVIO_WORKER_DIR", str(other))
    assert node.setup.main(["--remove"]) == 1 and (other / "notes.txt").exists()
    monkeypatch.setenv("SOLVIO_WORKER_DIR", str(node.folder))
    node.run(node.desk.add())
    assert node.setup.main(["--remove"]) == 0 and not node.folder.exists()


@pytest.mark.parametrize("name", ["../outside", "/tmp/outside", "a/../../outside"])
def test_files_stay_inside_the_build_folder(node, tmp_path, name):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        tar.addfile(tarfile.TarInfo(name), io.BytesIO())
    server = SimpleNamespace(call=lambda *a: (200, data.getvalue(), {"X-Solvio-Release": "a" * 64}))
    with pytest.raises(node.setup.Failed, match="unexpected file"):
        node.setup.unpack(server, tmp_path / "in")


def test_the_build_reports_steps_and_failures(node, tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("solvio_fresh", worker_setup.SCRIPT)
    setup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(setup)
    script = tmp_path / "deploy/build_images.py"
    script.parent.mkdir()
    steps = []
    status = SimpleNamespace(show=steps.append)
    script.write_text(
        """print("Building it")\nprint("  detail")\nprint('solvio-report {"a": 1}')"""
    )
    assert setup.build(tmp_path, ["code"], "docker", tmp_path / "agent", status) == {"a": 1}
    assert steps == ["Building it"]
    script.write_text("import sys\nprint('FAILED. No space left.')\nsys.exit(1)")
    with pytest.raises(setup.Failed, match=r"^No space left\.$"):
        setup.build(tmp_path, ["code"], "docker", tmp_path / "agent", status)


def test_the_gate_passes_on_worker_requests_only():
    seen, said = [], []

    def solvio(request):
        seen.append(request)
        return httpx.Response(200, headers={"X-Solvio-Key": "k", "Set-Cookie": "s=1"}, text="ok")

    async def ask(link, method, path, query=b"", headers=()):
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"{}", "more_body": False}

        async def send(message):
            sent.append(message)

        scope = dict(type="http", method=method, raw_path=path, query_string=query)
        await link.gate(scope | dict(headers=list(headers)), receive, send)
        return sent[0]["status"], dict(sent[0]["headers"])

    async def run():
        transport = httpx.MockTransport(solvio)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            link = connect_worker.Link("me@node", client, said.append)
            for method, path, query in (
                ("GET", b"/", b""),
                ("GET", b"/api/workers", b""),
                ("POST", b"/api/workers", b""),
                ("GET", b"/api/worker", b""),
                ("POST", b"/api/worker/../workers", b""),
                ("POST", b"/api/worker/%2e%2e/workers", b""),
                ("POST", b"/api/worker", b"next=1"),
            ):
                assert (await ask(link, method, path, query))[0] == 404
            assert not seen
            headers = [
                (b"authorization", b"Bearer t"),
                (b"cookie", b"s=1"),
                (b"x-solvio-key", b"k"),
            ]
            status, back = await ask(link, "POST", b"/api/worker", headers=headers)
            assert status == 200 and back == {
                b"x-solvio-key": b"k",
                b"content-type": back[b"content-type"],
            }
            assert (
                seen[0].headers["authorization"] == "Bearer t" and "cookie" not in seen[0].headers
            )
            assert said == ["node: ready for jobs"]
            link.folder.cleanup()

    asyncio.run(run())


def test_the_setup_there_stops_with_the_connection():
    """The start of the remote program reads the code and interrupts when its input closes."""
    import subprocess

    program = connect_worker.START.format(code='"c0de"') + (
        "import time\ntry:\n    print(os.environ['SOLVIO_CODE'], flush=True)\n"
        "    time.sleep(20)\nexcept KeyboardInterrupt:\n    print('stopped')\n"
    )
    child = subprocess.Popen(
        [sys.executable, "-u", "-c", f"import sys; exec(sys.stdin.buffer.read({len(program)}))"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    child.stdin.write(program.encode())
    child.stdin.flush()
    assert child.stdout.readline() == b"c0de\n"
    child.stdin.close()
    assert child.stdout.read() == b"stopped\n" and child.wait(10) == 0


def test_connect_worker_checks_what_it_is_given(desk, settings, capsys):  # noqa: F811
    for args in (
        ["me@node", "--code", "short"],
        ["--update"],
        ["me@a", "me@b", "--code", "a" * 32],
        ["me@node;ls"],
        ["@node"],
    ):
        with pytest.raises(CommandError):
            call_command("connect_worker", *args)
    call_command("connect_worker")
    assert "No worker uses SSH yet" in capsys.readouterr().out
    settings.PRODUCTION = True
    with pytest.raises(CommandError, match="HTTPS"):
        call_command("connect_worker", "me@node")


def test_the_script_runs_on_the_oldest_supported_python():
    import ast

    ast.parse(Path(worker_setup.SCRIPT).read_text(), feature_version=(3, 9))
