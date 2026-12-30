"""Start Solvio on this computer, with the services that it needs."""

import argparse
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

import httpx
from dotenv import dotenv_values

from .anndata_contract import SOCKET as LIBRARY
from .bootstrap_contract import BOOTSTRAP_SOCKET, TEMPLATE
from .generated_contract import supports_r
from .visit_contract import digest

ROOT = Path(__file__).resolve().parents[1]


def runner_env():
    # The web app alone receives database credentials, .env and provider keys.
    keep = ("HOME", "PATH", "XDG_RUNTIME_DIR", "TMPDIR")
    return {k: os.environ[k] for k in keep if k in os.environ} | {"SOLVIO_CLOUD_ONLY": "1"}


def build(connection):
    engine = ["podman"]
    if connection:
        if not re.fullmatch(r"[a-zA-Z0-9][\w.-]{0,100}", connection):
            raise ValueError("Use a local rootless Podman connection name.")
        engine.extend(["--connection", connection])
    info = subprocess.check_output(
        [*engine, "info", "--format", "{{json .Host.Security}} {{.Host.CgroupsVersion}}"],
        env=runner_env(),
        text=True,
        timeout=20,
    )
    security, version = info.strip().rsplit(" ", 1)
    host = json.loads(security)
    if not (host.get("rootless") and host.get("seccompEnabled") and version == "v2"):
        raise ValueError("Select rootless Podman with seccomp and cgroups v2.")
    with tempfile.TemporaryDirectory() as tmp:
        iid = Path(tmp) / "image"
        subprocess.run(
            [
                *engine,
                "build",
                "--http-proxy=false",
                "--build-arg",
                "WITH_R=1",
                "--iidfile",
                str(iid),
                "deploy/analysis",
            ],
            cwd=ROOT,
            env=runner_env(),
            check=True,
            timeout=1200,
        )
        image = iid.read_text().strip().removeprefix("sha256:")
        if not re.fullmatch("[0-9a-f]{64}", image):
            raise ValueError("Podman did not return an immutable image ID.")
        return image


def listening(path):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(0.5)
        try:
            client.connect(str(path))
        except (FileNotFoundError, ConnectionRefusedError):
            return False
        return True


@contextmanager
def child(module, args, env):
    process = subprocess.Popen(
        [sys.executable, "-m", module, *args],
        cwd=ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        yield process
    finally:
        if process.poll() is None:
            # Uvicorn re-raises SIGTERM after shutdown. SIGINT lets asyncio remove the socket.
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def start_runners(stack, connection):
    if any(listening(p) for p in (BOOTSTRAP_SOCKET, LIBRARY)):
        raise RuntimeError("A separate runner is active. Stop it before using managed startup.")
    image = build(connection)
    common = ["--image", image] + (["--connection", connection] if connection else [])
    services = [
        stack.enter_context(child("solvio.podman_runner", [*common, "--bootstrap"], runner_env())),
        stack.enter_context(child("solvio.inspect_anndata", [*common, "--serve"], runner_env())),
    ]
    deadline = time.monotonic() + 75
    while not all(listening(p) for p in (BOOTSTRAP_SOCKET, LIBRARY)):
        if any(p.poll() is not None for p in services) or time.monotonic() > deadline:
            raise RuntimeError("The analysis services failed their startup checks.")
        time.sleep(0.2)
    with httpx.Client(
        transport=httpx.HTTPTransport(uds=str(BOOTSTRAP_SOCKET)), trust_env=False
    ) as client:
        profile = client.get("http://runner/").raise_for_status().json()
    if (
        profile.get("image") != image
        or profile.get("bootstrap") != digest(TEMPLATE.read_text())
        or not supports_r(profile)
        or any(p.poll() is not None for p in services)
    ):
        raise RuntimeError("The active runner does not match the Python and R build.")
    print(
        f"Analysis ready · Podman {image[:12]} · R {profile['r_version']} · Python · library reader",
        flush=True,
    )
    return services


def launch(args):
    config = dotenv_values(ROOT / ".env") | dict(os.environ)
    if config.get("SOLVIO_PRODUCTION") == "1":
        raise ValueError("This launcher is for the local preview only.")
    enabled = args.runner if args.runner is not None else config.get("SOLVIO_LOCAL_RUNNER") == "1"
    env = dict(os.environ, SOLVIO_HOSTS="127.0.0.1,localhost")
    with ExitStack() as stack:
        services = []
        if enabled:
            services = start_runners(
                stack, args.connection or config.get("SOLVIO_PODMAN_CONNECTION")
            )
            env.update(SOLVIO_BOOTSTRAP_PILOT="1", SOLVIO_ANNDATA_PILOT="1")
        elif args.runner is False:
            env.update(SOLVIO_BOOTSTRAP_PILOT="0", SOLVIO_ANNDATA_PILOT="0")
        if args.runner is not False:
            # An administrator can add a worker at any time, so this doesn't wait for one.
            services.append(stack.enter_context(child("manage", ["lab_compute"], env)))
        web = stack.enter_context(
            child(
                "uvicorn",
                [
                    "solvio.asgi:application",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(args.port),
                    "--no-access-log",
                    "--no-proxy-headers",
                ],
                env,
            )
        )
        if args.workers:
            ssh = ["connect_worker", "--port", str(args.port)]
            stack.enter_context(child("manage", ssh, env))
        while web.poll() is None:
            if services and any(p.poll() is not None for p in services):
                print(
                    "A runner stopped. Refresh chat to check available tools. Restart to recover.",
                    file=sys.stderr,
                )
                services = []
            time.sleep(0.4)
        return web.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runner",
        action=argparse.BooleanOptionalAction,
        help="Build and start the personal Podman runner and library reader",
    )
    parser.add_argument("--connection", help="Rootless Podman connection for --runner")
    parser.add_argument("--port", type=int, default=8430, help="Port on this computer (8430)")
    parser.add_argument(
        "--workers",
        action="store_true",
        help="Also connect the workers that were added for SSH",
    )
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        return launch(args)
    except KeyboardInterrupt:
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, httpx.HTTPError) as exc:
        parser.exit(1, f"{exc}\nCheck the rootless Podman connection or start with --no-runner.\n")


if __name__ == "__main__":
    sys.exit(main())
