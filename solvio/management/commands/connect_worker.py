"""Connect workers over SSH to a Solvio that other machines can't reach, such as one on a laptop.

The connection ends at a private socket in the worker account's own folder, so nobody else on
that machine can use it. On this side it reaches a small gate that passes on worker requests
and nothing else. Solvio itself never opens an SSH connection.
"""

import asyncio
import contextlib
import json
import re
import shlex
import signal
import socket
import tempfile
from pathlib import Path

import httpx
import uvicorn
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from solvio.models import ComputeAgent
from solvio.worker_setup import HOST, SCRIPT

PATHS = {("POST", b"/api/worker")} | {
    (method, b"/api/worker/" + name)
    for method, name in (
        ("GET", b"setup"),
        ("GET", b"source"),
        ("POST", b"enroll"),
        ("POST", b"progress"),
        ("POST", b"ready"),
        ("GET", b"file"),
        ("POST", b"files"),
    )
}
LIMIT = 40_000_000
# Say where the socket goes, and remove one that an earlier connection left behind.
PREPARE = """
import os, socket
folder = os.path.realpath(os.path.expanduser("~/.solvio-worker"))
os.makedirs(folder, mode=0o700, exist_ok=True)
os.chmod(folder, 0o700)
path = folder + "/solvio.sock"
state = "free"
if os.path.lexists(path):
    probe = socket.socket(socket.AF_UNIX)
    probe.settimeout(5)
    try:
        probe.connect(path)
        state = "live"
    except OSError:
        os.unlink(path)
print(state, path)
"""


# Runs before the setup program. The code comes on standard input, because other people on that
# machine can see a command line. When this side goes away, the setup there stops as well.
START = """
import os, signal, sys, threading
os.environ["SOLVIO_CODE"] = {code}
signal.signal(signal.SIGINT, signal.default_int_handler)
def watch():
    while os.read(0, 4096):
        pass
    os.kill(os.getpid(), signal.SIGINT)
threading.Thread(target=watch, daemon=True).start()
"""


class Lost(Exception):
    pass


def passed(name):
    return name in ("authorization", "content-type", "cache-control") or name.startswith(
        "x-solvio-"
    )


class Link:
    """One worker: its gate here, its SSH connection and what was last said about it."""

    def __init__(self, host, client, say):
        self.host, self.client, self.write = host, client, say
        self.name, self.said = host.rpartition("@")[2], None
        self.folder = tempfile.TemporaryDirectory(prefix="solvio-")
        self.control = str(Path(self.folder.name) / "ssh")
        self.port, self.master, self.refusals = None, None, 0

    def note(self, state, text):
        """Say something once, when the state changes."""
        if self.said != state:
            self.said = state
            self.write(f"{self.name}: {text}")

    async def gate(self, scope, receive, send):
        async def answer(status, headers=(), body=b""):
            await send({"type": "http.response.start", "status": status, "headers": list(headers)})
            await send({"type": "http.response.body", "body": body})

        if scope["type"] != "http":
            return
        path = scope["raw_path"]
        if (scope["method"], path) not in PATHS or scope["query_string"]:
            return await answer(404)
        body, more = b"", True
        while more:
            part = await receive()
            if part["type"] == "http.disconnect":
                return
            body, more = body + part.get("body", b""), part.get("more_body", False)
            if len(body) > LIMIT:
                return await answer(413)
        headers = [(k, v) for k, v in scope["headers"] if passed(k.decode("latin-1"))]
        try:
            r = await self.client.request(
                scope["method"], path.decode(), content=body, headers=headers
            )
        except httpx.HTTPError:
            self.note("waiting", "connected, but Solvio is not answering")
            return await answer(502)
        if path == b"/api/worker":
            if r.status_code == 200:
                self.refusals = 0
                self.note("ready", "ready for jobs")
            elif self.refusals < 3:
                # The end of an update looks like this for a moment.
                self.refusals += 1
            else:
                self.note("refused", f"connected, but Solvio refused it ({r.status_code})")
        kept = [(k.lower(), v) for k, v in r.headers.raw if passed(k.decode("latin-1").lower())]
        await answer(r.status_code, kept, r.content)

    async def serve(self):
        listener = socket.create_server(("127.0.0.1", 0))
        self.port = listener.getsockname()[1]
        # Name the interface. Uvicorn takes a method such as this one for an older kind.
        options = dict(interface="asgi3", proxy_headers=False, lifespan="off")
        server = uvicorn.Server(uvicorn.Config(self.gate, log_level="warning", **options))
        # Ctrl+C belongs to the command, which closes the connections first.
        server.capture_signals = contextlib.nullcontext
        await server.serve(sockets=[listener])

    async def ssh(self, *args, data=None, show=False):
        """Run one SSH command inside the open connection. With show, keep its input open."""
        child = await asyncio.create_subprocess_exec(
            *("ssh", "-S", self.control, "-o", "BatchMode=yes", *args),
            stdin=asyncio.subprocess.PIPE if data else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
        )
        lines = []
        try:
            if data:
                child.stdin.write(data)
                await child.stdin.drain()
                if not show:
                    child.stdin.close()
            async for line in child.stdout:
                lines.append(line.decode(errors="replace").rstrip())
                if show:
                    self.write(f"{self.name}: {lines[-1]}")
            return await child.wait(), lines
        finally:
            if child.returncode is None:
                child.terminate()
                await child.wait()

    async def open(self):
        """Open the connection. Return whether this command holds it, or another one does."""
        await self.close()
        self.master = await asyncio.create_subprocess_exec(
            *("ssh", "-M", "-N", "-S", self.control, "-o", "ControlPersist=no"),
            *("-o", "BatchMode=yes", "-o", "ConnectTimeout=15"),
            *("-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3", "--", self.host),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
        while (await self.ssh("-O", "check", self.host))[0]:
            if self.master.returncode is not None:
                why = (await self.master.stderr.read()).decode(errors="replace").strip()
                raise Lost(why.splitlines()[-1] if why else "SSH could not connect")
            await asyncio.sleep(0.3)
        code, lines = await self.ssh(self.host, "python3 -", data=PREPARE.encode())
        found = re.fullmatch(r"(free|live) (/[A-Za-z0-9_./-]+)", lines[-1] if lines else "")
        if code or not found:
            raise Lost(lines[-1] if lines else "Python 3 is needed on the worker")
        self.socket = found[2]
        if found[1] == "live":
            return False
        forward = f"{self.socket}:127.0.0.1:{self.port}"
        code, lines = await self.ssh("-O", "forward", "-R", forward, self.host)
        if code:
            raise Lost(lines[-1] if lines else "The server doesn't allow SSH forwarding")
        return True

    async def setup(self, code):
        program = START.format(code=json.dumps(code)).encode() + SCRIPT.read_bytes()
        read = f"import sys; exec(sys.stdin.buffer.read({len(program)}))"
        remote = shlex.join(["python3", "-u", "-c", read, "unix:" + self.socket])
        status, _ = await self.ssh(self.host, remote, data=program, show=True)
        return status == 0

    async def close(self):
        if self.master and self.master.returncode is None:
            self.master.terminate()
            await self.master.wait()

    async def hold(self):
        while True:
            try:
                if self.master is None or self.master.returncode is not None:
                    self.note("connecting", "connecting")
                    if not await self.open():
                        self.note("elsewhere", "another connect_worker is already connected")
                        await self.close()
                        await asyncio.sleep(30)
                        continue
                    self.note("open", "connected. The worker reports within 15 seconds")
                await self.master.wait()
                self.note("lost", "not connected, trying again every 10 s")
            except Lost as exc:
                self.note("lost", f"not connected ({exc}). Trying again every 10 s")
                await self.close()
            await asyncio.sleep(10)


class Command(BaseCommand):
    help = "Connect workers over SSH. Without a host, connect every worker added for SSH."

    def add_arguments(self, p):
        p.add_argument("hosts", nargs="*", metavar="NAME@SERVER")
        p.add_argument("--code", default="", help="Set up a new worker with its one-time code")
        p.add_argument("--update", action="store_true", help="Rebuild the worker on this server")
        p.add_argument("--port", type=int, default=8430, help="Port of Solvio on this computer")

    def handle(self, *args, **options):
        if settings.PRODUCTION:
            raise CommandError("Workers of a shared server connect to its HTTPS address.")
        hosts = list(dict.fromkeys(options["hosts"]))
        setup = options["code"] or options["update"]
        if setup and len(hosts) != 1:
            raise CommandError("Name one worker to set up.")
        if options["code"] and not re.fullmatch("[0-9a-f]{32}", options["code"]):
            raise CommandError("Copy the whole command from the Workers page.")
        if not hosts:
            saved = ComputeAgent.objects.filter(managed=True, enabled=True, ready__isnull=False)
            hosts = [s["host"] for s in saved.values_list("setup", flat=True) if s["host"]]
            hosts = list(dict.fromkeys(hosts))
            if not hosts:
                self.stdout.write("No worker uses SSH yet. Add one on the Workers page.")
                return
        if any(not re.fullmatch(HOST, host) for host in hosts):
            raise CommandError("Give an SSH login such as name@server.")
        try:
            done = asyncio.run(self.connect(hosts, options))
        except KeyboardInterrupt:
            return
        if not done:
            raise SystemExit(1)

    async def connect(self, hosts, options):
        def say(text):
            self.stdout.write(text)
            self.stdout.flush()

        stop = asyncio.Event()
        for name in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(name, stop.set)
        client = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{options['port']}",
            trust_env=False,
            timeout=60,
            follow_redirects=False,
        )
        links = [Link(host, client, say) for host in hosts]
        serving = [asyncio.create_task(link.serve()) for link in links]
        stopped = asyncio.create_task(stop.wait())
        work = asyncio.create_task(self.work(links, client, options, say))
        try:
            await asyncio.wait([stopped, work], return_when=asyncio.FIRST_COMPLETED)
            return work.result() if work.done() else True
        finally:
            for task in (work, stopped, *serving):
                task.cancel()
            await asyncio.gather(work, stopped, *serving, return_exceptions=True)
            for link in links:
                await link.close()
                link.folder.cleanup()
            await client.aclose()

    async def work(self, links, client, options, say):
        while any(link.port is None for link in links):
            await asyncio.sleep(0.05)
        waited = False
        while True:
            try:
                await client.get("/api/worker/setup", timeout=5)
                break
            except httpx.HTTPError:
                if not waited:
                    say(f"Waiting for Solvio at http://127.0.0.1:{options['port']}")
                waited = True
                await asyncio.sleep(2)
        if options["code"] or options["update"]:
            link = links[0]
            try:
                own = await link.open()
            except Lost as exc:
                say(f"{link.name}: could not connect. {exc}")
                return False
            if not await link.setup(options["code"]):
                return False
            if not own:
                return True
        say("Keep this running while you use Solvio. Press Ctrl+C to disconnect.")
        await asyncio.gather(*(link.hold() for link in links))
