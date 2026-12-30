"""Set up this Linux machine as a Solvio worker, or update the one that is here.

The Workers page in Solvio shows the whole command. It looks like this:

    curl -fsS https://solvio.example.org/api/worker/setup | \
        SOLVIO_CODE=... python3 - https://solvio.example.org

Without SOLVIO_CODE it updates the worker that is already installed. Running it again after a
failure continues where it stopped. Everything goes in ~/.solvio-worker. To take it off:

    python3 ~/.solvio-worker/setup.py --remove

Uses the standard library only, so that a worker needs nothing but Python 3.9 and Docker or
Podman. It runs as an ordinary account and never asks for administrator rights.
"""

import fcntl
import hashlib
import http.client
import io
import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

REPORT = "solvio-report "
NEEDED = ("bash", "flock", "gzip", "sha256sum")
SPACE = 12 * 1024**3


class Failed(Exception):
    """Something the person running the command has to act on."""


def say(text):
    print(text, flush=True)


class Unix(http.client.HTTPConnection):
    """The private end of an SSH connection that connect_worker opened."""

    def __init__(self, path):
        super().__init__("127.0.0.1", timeout=60)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


class Server:
    def __init__(self, address):
        self.address, self.token = address, ""
        self.socket = address[5:] if address.startswith("unix:") else ""
        self.url = urlsplit("http://127.0.0.1" if self.socket else address)
        local = self.url.hostname in ("127.0.0.1", "::1")
        if (
            not self.url.hostname
            or self.url.username
            or self.url.path
            or self.url.query
            or not (self.url.scheme == "https" or (self.url.scheme == "http" and local))
        ):
            raise Failed("Give the address of the Solvio server, starting with https://")

    def call(self, method, path, data=None):
        """Return the status, the body and the headers. A lost connection raises OSError."""
        if self.socket:
            link = Unix(self.socket)
        else:
            secure = self.url.scheme == "https"
            kind = http.client.HTTPSConnection if secure else http.client.HTTPConnection
            link = kind(self.url.hostname, self.url.port, timeout=60)
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        try:
            text = None if data is None else json.dumps(data)
            link.request(method, "/api/worker/" + path, text, headers)
            answer = link.getresponse()
            return answer.status, answer.read(), answer.headers
        except http.client.HTTPException as exc:
            raise OSError(str(exc) or type(exc).__name__) from None
        finally:
            link.close()

    def post(self, path, data):
        """Post, and try for two minutes if the connection is lost or Solvio is restarting."""
        end = time.monotonic() + 120
        while True:
            try:
                status, content, _ = self.call("POST", path, data)
                if status < 500:
                    break
                why = f"HTTP {status}"
            except OSError as exc:
                why = str(exc)
            if time.monotonic() > end:
                raise Failed(f"Can't reach Solvio at {self.address} ({why}).")
            time.sleep(3)
        try:
            return status, json.loads(content)
        except ValueError:
            return status, {}


class Status:
    """Keep the Workers page up to date. It treats two silent minutes as a stopped setup."""

    def __init__(self, server):
        self.server, self.step, self.settings = server, "Setup started", {}
        self.done, self.changed = threading.Event(), threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self):
        while not self.done.is_set():
            self.changed.clear()
            try:
                self.server.call("POST", "progress", dict(step=self.step))
            except OSError:
                pass  # The page shows an old step for a moment.
            self.changed.wait(30)
            time.sleep(0.5)

    def show(self, step):
        self.step = step
        self.changed.set()

    def stop(self):
        self.done.set()
        self.changed.set()
        if self.thread.is_alive():
            self.thread.join(5)


def works(*args):
    try:
        return subprocess.run(
            args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def engine():
    """Docker or Podman, whichever this account can use."""
    wanted = os.environ.get("SOLVIO_ENGINE")
    found = [n for n in ([wanted] if wanted else ["docker", "podman"]) if shutil.which(n)]
    for name in found:
        done = works(name, "info")
        if done and done.returncode == 0:
            return name
    if "docker" in found:
        raise Failed(
            "Docker is installed, but this account can't use it. Start Docker, or ask an "
            "administrator to run: sudo usermod -aG docker " + account() + "\n"
            "Then sign out, sign in and run this command again."
        )
    raise Failed("Install Docker or Podman first, then run this command again.")


def account():
    return os.environ.get("USER") or os.environ.get("LOGNAME") or "YOUR-ACCOUNT"


def check(folder):
    """Find every problem before the one-time code is used."""
    if sys.platform != "linux":
        raise Failed("Run this command on the Linux machine that will be the worker.")
    missing = [name for name in NEEDED if not shutil.which(name)]
    if missing:
        raise Failed(f"Install {', '.join(missing)} first, then run this command again.")
    if not re.fullmatch(r"/[a-zA-Z0-9_./-]+", str(folder)):
        raise Failed(
            f"{folder} has a space or another unusual character. Set SOLVIO_WORKER_DIR to a "
            "simple path and run this command again."
        )
    name = engine()
    if name == "docker":
        root = subprocess.run(
            ["docker", "info", "--format", "{{.DockerRootDir}}"], capture_output=True, text=True
        ).stdout.strip()
    else:
        root = str(Path.home())
    place = Path(root) if root and Path(root).exists() else Path.home()
    free = shutil.disk_usage(place).free
    if free < SPACE and not (folder / "agent.json").exists():
        raise Failed(
            f"{place} has {free / 1024**3:.0f} GB free. Setup needs about "
            f"{SPACE // 1024**3} GB. Free some space and run this command again."
        )
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 1024**2
    return dict(engine=name, arch=platform.machine(), cpus=os.cpu_count() or 1, memoryMB=memory)


def private(path, data):
    """Write a file that only this account can read, all at once."""
    text = json.dumps(data) if isinstance(data, dict) else data
    fresh = path.with_suffix(".new")
    fresh.unlink(missing_ok=True)
    with os.fdopen(os.open(fresh, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as file:
        file.write(text)
    fresh.replace(path)


def credential(server, folder, code):
    """Use the one-time code once. A second run with the same code continues."""
    file = folder / "enrollment.json"
    saved = json.loads(file.read_text()) if file.exists() else None
    used = hashlib.sha256(code.encode()).hexdigest() if code else ""
    if saved and saved["server"] != server.address:
        raise Failed(
            f"This machine is already a worker for {saved['server']}. To move it, run "
            f"python3 {folder}/setup.py --remove first. To serve both, set SOLVIO_WORKER_DIR "
            "to another folder and run this command again."
        )
    if code and not (saved and saved["code"] == used):
        status, answer = server.post("enroll", dict(code=code))
        if status != 201:
            raise Failed(answer.get("error") or f"Solvio refused the setup code (HTTP {status}).")
        saved = dict(server=server.address, code=used, token=answer["token"], name=answer["name"])
        private(file, saved)
    if not saved:
        raise Failed("No worker is installed here. Copy the whole command from the Workers page.")
    server.token = saved["token"]
    return saved["name"]


def settings(server):
    status, answer = server.post("progress", dict(step="Checking this machine"))
    if status == 403:
        raise Failed(
            "Solvio no longer knows this worker. Add it again on the Workers page and run the "
            "new command here."
        )
    if status != 200:
        raise Failed(f"Solvio didn't accept this worker (HTTP {status}).")
    return answer


def unpack(server, target):
    status, data, headers = server.call("GET", "source")
    release = headers.get("X-Solvio-Release", "")
    if status != 200 or not re.fullmatch("[0-9a-f]{64}", release):
        raise Failed(f"Solvio didn't send the files to build (HTTP {status}).")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for item in tar:
            parts = Path(item.name).parts
            if not item.isfile() or item.name.startswith("/") or ".." in parts:
                raise Failed("Solvio sent an unexpected file.")
            path = target / item.name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(tar.extractfile(item).read())
            path.chmod(item.mode & 0o755)
    return release


def build(source, kinds, name, agent, status):
    """Run the build script and pass its lines on. It checks each image before it is used."""
    args = [sys.executable, "deploy/build_images.py", *kinds]
    child = subprocess.Popen(
        [*args, "--engine", name, "--agent", str(agent), "--report"],
        cwd=source,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    result, last = None, ""
    try:
        for line in child.stdout:
            line = line.rstrip()
            if line.startswith(REPORT):
                result = json.loads(line[len(REPORT) :])
                continue
            say("  " + line)
            if line and not line.startswith(" "):
                last = line
                status.show(line)
        if child.wait() or result is None:
            raise Failed(last.removeprefix("FAILED. ") if last else "The build did not finish.")
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            child.wait()
    return result


UNIT = """[Unit]
Description=Solvio worker
StartLimitIntervalSec=0

[Service]
ExecStart={folder}/solvio-agent -config {folder}/agent.json -state {folder}/state
{environment}UMask=0077
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
"""


def service(folder):
    return folder.name.lstrip(".") + ".service"


def systemd():
    done = shutil.which("systemctl") and works("systemctl", "--user", "show-environment")
    return bool(done and done.returncode == 0)


def start(folder):
    """Keep the worker running with this account's own service manager."""
    names = ("PATH", "DOCKER_HOST", "DOCKER_CONTEXT", "SSL_CERT_FILE")
    kept = {k: os.environ.get(k, "") for k in names}
    lines = "".join(
        f'Environment="{k}={v}"\n' for k, v in kept.items() if re.fullmatch(r"[\w./:@+-]+", v)
    )
    unit = folder / service(folder)
    private(unit, UNIT.format(folder=folder, environment=lines))
    for args in (("daemon-reload",), ("enable", str(unit)), ("restart", unit.name)):
        done = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)
        if done.returncode:
            raise Failed(f"The service could not start. {done.stderr.strip()[-300:]}")


def lingers():
    """Ask that the service keeps running when this account signs out."""
    name = account()
    works("loginctl", "enable-linger", name)
    done = subprocess.run(
        ["loginctl", "show-user", name, "--property=Linger"], capture_output=True, text=True
    )
    return "yes" in done.stdout


def connected(server):
    end = time.monotonic() + 90
    while time.monotonic() < end:
        code, answer = server.post("progress", dict(step="Starting the worker"))
        if code == 200 and answer["connected"]:
            server.post("progress", dict(step=""))
            return True
        time.sleep(2)
    return False


def install(server, folder, facts):
    wanted = settings(server)
    status = Status(server)
    status.thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix="build-", dir=folder) as temporary:
            source = Path(temporary)
            release = unpack(server, source)
            kinds = [k for k in ("code", "builtin") if wanted[k]] + ["agent"]
            agent = source / "solvio-agent"
            built = build(source, kinds, facts["engine"], agent, status)
            code, builtin = built.get("code", {}), built.get("builtin", {})
            ready = dict(
                image=builtin.get("image", ""),
                code_image=code.get("image", ""),
                r_version=builtin.get("r_version", ""),
                release=release,
                limits=wanted["limits"],
                facts=facts,
            )
            status.stop()
            while True:
                # The worker that is running now finishes its job before it is replaced.
                answer, _ = server.post("ready", ready)
                if answer != 409:
                    break
                time.sleep(5)
            if answer != 200:
                raise Failed(f"Solvio didn't accept the finished build (HTTP {answer}).")
            config = dict(
                server="http://127.0.0.1" if server.socket else server.address,
                socket=server.socket,
                engine=facts["engine"],
                token=server.token,
                image=ready["image"],
            )
            if ready["code_image"]:
                config["code"] = dict(image=ready["code_image"], **wanted["limits"])
            private(folder / "agent.json", config)
            (folder / "state").mkdir(mode=0o700, exist_ok=True)
            agent.chmod(0o700)
            agent.replace(folder / "solvio-agent")
            shutil.copyfile(source / "deploy/worker/setup.py", folder / "setup.py")
    except BaseException as exc:
        status.stop()
        why = str(exc) if isinstance(exc, Failed) else "The setup command was stopped."
        try:
            server.call("POST", "progress", dict(step=why.splitlines()[0][:900], failed=True))
        except OSError:
            pass
        raise
    return wanted["name"]


def finish(server, folder, name):
    if not systemd():
        say(
            f"\n{name} is installed. This account has no systemd service manager, so keep this "
            f"command running yourself:\n\n  {folder}/solvio-agent -config {folder}/agent.json "
            f"-state {folder}/state\n"
        )
        return
    start(folder)
    if not connected(server):
        raise Failed(
            "The worker is installed but did not connect. To see why, run:\n"
            f"  journalctl --user -u {service(folder)} -n 20"
        )
    say(f"\n{name} is connected and ready for jobs.")
    if not server.socket and not lingers():
        say(
            "It stops when this account signs out. To keep it running, ask an administrator to "
            f"run:\n  sudo loginctl enable-linger {account()}"
        )


def remove(folder):
    if not (folder / "enrollment.json").exists():
        raise Failed(f"There is no Solvio worker in {folder}.")
    if systemd():
        works("systemctl", "--user", "disable", "--now", service(folder))
        works("systemctl", "--user", "daemon-reload")
    shutil.rmtree(folder)
    say(f"Removed the worker and {folder}. If it is still on the Workers page, remove it there.")
    say("Its container images are still here. To delete them, use docker or podman rmi with")
    say("  localhost/solvio-code:local localhost/solvio-builtin:local")


def main(args):
    folder = Path(os.environ.get("SOLVIO_WORKER_DIR") or Path.home() / ".solvio-worker")
    folder = Path(os.path.abspath(folder.expanduser()))
    try:
        if args == ["--remove"]:
            remove(folder)
            return 0
        if len(args) != 1 or args[0].startswith("-"):
            raise Failed("Copy the whole command from the Workers page in Solvio.")
        server = Server(args[0].rstrip("/"))
        say("Checking this machine")
        facts = check(folder)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder.chmod(0o700)
        with open(folder / "setup.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise Failed("Another setup is already running on this machine.") from None
            name = credential(server, folder, os.environ.get("SOLVIO_CODE", "").strip())
            say(f"Setting up {name}. The first time takes about 10 to 20 minutes.")
            install(server, folder, facts)
            finish(server, folder, name)
    except Failed as exc:
        say(f"\nNOT FINISHED. {exc}")
        return 1
    except OSError as exc:
        say(f"\nNOT FINISHED. {exc}\nRun the same command again to continue.")
        return 1
    except KeyboardInterrupt:
        say("\nStopped. Run the same command again to continue.")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
