"""Build, check and install the container images that Solvio workers use.

On a worker:             python3 deploy/build_images.py code
From another computer:   uv run deploy/build_images.py code --host USER@NODE --host USER@OTHER

`code` runs generated programs. `worker` runs the built-in verified analyses.
A new image replaces the :local tag only after its checks pass. The image it
replaces stays as :previous, so a worker set to its ID keeps running.
Uses the standard library only, so that a worker needs nothing but Python 3.9.
"""

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Everything a node needs. Only files that Git tracks are sent.
SOURCES = ["deploy/analysis", "deploy/build_images.py", "deploy/code", "deploy/worker"]
SOURCES += ["solvio/methods"]
REPORT = "solvio-report "
TESTERS = ["pytest==9.2.0", "pytest-xdist==3.9.0"]
METHOD_TESTS = """
set -e
mkdir /tmp/src && tar -xf - -C /tmp/src
uv pip install -q --no-cache --python /opt/solvio/.venv/bin/python --target /tmp/testers {testers}
cd /tmp
PYTHONPATH=/tmp/testers /opt/solvio/.venv/bin/python -m pytest -q -n {jobs} \
  -p no:cacheprovider -W ignore /tmp/src/deploy/code/test_methods.py
"""
# Two small groups whose events and medians can be worked out by hand.
SURVIVAL = [[1, 1, 0], [2, 1, 0], [3, 1, 0], [2, 1, 1], [4, 0, 1], [6, 1, 1]]
SURVIVAL_ANSWER = [[0, 3, 3, 2], [1, 3, 2, 6]]


class Failed(Exception):
    """Something the person running the script has to act on."""


def say(text):
    print(text, flush=True)


def run(args, what, *, data=None, env=None, cwd=ROOT):
    """Run a command and return its output. Show the end of it if the command fails."""
    done = subprocess.run(
        args, input=data, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=cwd, env=env
    )
    text = done.stdout.decode(errors="replace").strip()
    if done.returncode:
        end = "\n".join("    " + line for line in text.splitlines()[-30:])
        raise Failed(f"{what} failed.\n{end}")
    return text


def tracked(*folders):
    """A tar archive of the files in these folders that Git tracks."""
    args = ["git", "ls-files", "-z", "--", *folders]
    try:
        listed = subprocess.run(args, cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        raise Failed("Building on another computer needs a Git checkout of Solvio.") from None
    return archive(sorted(filter(None, listed.decode().split("\0"))))


def archive(names):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for name in names:
            info = tar.gettarinfo(ROOT / name, name)
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            # Readable by the container's user whatever this checkout's permissions are.
            info.mode = 0o755 if info.mode & 0o100 else 0o644
            with open(ROOT / name, "rb") as file:
                tar.addfile(info, file)
    return out.getvalue()


def image_id(engine, name):
    """The full ID of an image, or None if there is no such image."""
    args = [engine, "image", "inspect", name, "--format", "{{.Id}}"]
    done = subprocess.run(args, capture_output=True, text=True)
    found = done.stdout.strip()
    if done.returncode:
        return None
    found = found if found.startswith("sha256:") else "sha256:" + found
    if not re.fullmatch("sha256:[0-9a-f]{64}", found):
        raise Failed(f"{engine} did not return a full image ID for {name}.")
    return found


def build(engine, name, recipe, context, *extra):
    """Build under a temporary tag, so that the installed image stays in place."""
    say(f"Building {name}. The first build downloads packages and can take several minutes.")
    started = time.monotonic()
    tag = f"localhost/{name}:new"
    run([engine, "build", *extra, "-f", recipe, "-t", tag, context], f"Building {name}")
    built = image_id(engine, tag)
    if not built:
        raise Failed(f"{engine} built {name}, but the image can't be found.")
    say(f"Built {name} in {time.monotonic() - started:.0f} s.")
    return built


def install(engine, name, built):
    """Point :local at a checked image and keep the one it replaces."""
    local, previous = f"localhost/{name}:local", f"localhost/{name}:previous"
    old = image_id(engine, local)
    if old and old != built:
        run([engine, "tag", old, previous], f"Keeping the earlier {name}")
    run([engine, "tag", built, local], f"Installing {name}")
    run([engine, "rmi", f"localhost/{name}:new"], "Removing the temporary tag")
    return old if old != built else None


def check_code(engine, image):
    say("Checking containment with hostile and ordinary programs.")
    script = ROOT / "deploy/code/check_containment.py"
    args = [sys.executable, str(script), "--image", image, "--engine", engine]
    contained = run(args, "The containment check").splitlines()[-1]
    say(f"Containment: {contained}.")
    say("Testing the analysis methods inside the image.")
    jobs = min(6, max(1, (os.cpu_count() or 2) // 2))
    names = [f"solvio/methods/{p.name}" for p in sorted((ROOT / "solvio/methods").glob("*.py"))]
    names += ["deploy/code/test_methods.py", "deploy/code/limma_reference.json"]
    settings = ["HOME=/tmp", "MPLCONFIGDIR=/tmp/plots", "NUMBA_CACHE_DIR=/tmp/numba"]
    settings += ["OMP_NUM_THREADS=2", "PYTHONDONTWRITEBYTECODE=1"]
    args = [engine, "run", "--rm", "-i", "--user", "65534", "--entrypoint", "sh"]
    args += [part for value in settings for part in ("--env", value)]
    script = METHOD_TESTS.format(testers=" ".join(TESTERS), jobs=jobs)
    tested = run([*args, image, "-c", script], "The method tests", data=archive(names))
    tested = tested.splitlines()[-1].strip("= ")
    say(f"Methods: {tested}.")
    return {"containment": contained, "methods": tested}


def check_worker(engine, image):
    """Send one survival analysis through the driver, as the agent does."""
    say("Checking a survival analysis through the worker driver.")
    key = uuid.uuid4().hex
    job = {"key": key, "method": "survival", "rows": SURVIVAL}
    job["transforms"] = ["raw", "category", "category"]
    job["script"] = hashlib.sha256((ROOT / "deploy/worker/km.py").read_bytes()).hexdigest()
    request = json.dumps(job).encode()
    checksum = hashlib.sha256(request).hexdigest()
    driver = (ROOT / "deploy/worker/driver.sh").read_text()

    with tempfile.TemporaryDirectory(prefix="solvio-check-") as folder:

        def call(action, data=b""):
            args = ["bash", "-c", driver, "driver.sh", engine, image, action, key, checksum, "cpu"]
            done = subprocess.run(args, cwd=folder, input=data, capture_output=True, timeout=90)
            if done.returncode:
                raise Failed(f"The worker driver failed.\n{done.stderr.decode()[-600:]}")
            state, _, body = done.stdout.partition(b"\n")
            return state.decode(), body

        state, body = call("submit", gzip.compress(request))
        end = time.monotonic() + 120
        while state == "running" and time.monotonic() < end:
            time.sleep(0.5)
            state, body = call("lookup")
        if state == "running":
            call("cancel")
        if state != "complete":
            raise Failed(f"The survival analysis ended as {state}.")
    reply = json.loads(body)
    if reply["request"] != checksum or reply["output"]["metrics"] != SURVIVAL_ANSWER:
        raise Failed("The survival analysis gave a wrong answer.")
    say(f"Survival analysis: matches the expected answer in Python and R {reply['r_version']}.")
    return {"r_version": reply["r_version"]}


def build_here(images, engine, fresh):
    if sys.platform != "linux":
        raise Failed("Run this on the Linux worker, or name it with --host USER@NODE.")
    needed = [engine, "bash", "flock", "gzip", "sha256sum"]
    missing = [name for name in needed if not shutil.which(name)]
    if missing:
        raise Failed(f"Install {', '.join(missing)} first.")
    run([engine, "version"], f"Reaching {engine}")
    extra = ["--no-cache"] if fresh else []
    # Podman passes the shell's proxy settings, and any password in them, to a build.
    extra += ["--http-proxy=false"] if engine == "podman" else []
    results = {}
    for kind in images:
        if kind == "code":
            name, checks = "solvio-code", check_code
            built = build(engine, name, "deploy/code/Containerfile", "deploy/code", *extra)
        else:
            name, checks = "solvio-worker", check_worker
            recipe = "deploy/analysis/Containerfile"
            options = [*extra, "--build-arg", "WITH_R=1"]
            base = build(engine, "solvio-base", recipe, "deploy/analysis", *options)
            options = [*extra, "--network=none", "--build-arg", "BASE=localhost/solvio-base:new"]
            built = build(engine, name, "deploy/worker/Containerfile", "deploy/worker", *options)
        try:
            found = checks(engine, built)
        except Failed as exc:
            raise Failed(
                f"{exc}\nlocalhost/{name}:local is unchanged. "
                f"The failed image is localhost/{name}:new."
            ) from None
        if kind == "worker":
            install(engine, "solvio-base", base)
        replaced = install(engine, name, built)
        say(f"Installed localhost/{name}:local.")
        results[kind] = {"image": built, "replaced": replaced, **found}
    return results


def build_there(host, images, engine, fresh, sources):
    """Copy the recipes to a node over SSH, run this script there and remove the copy."""
    args = ["python3", "deploy/build_images.py", *images, "--engine", engine, "--report"]
    args += ["--fresh"] if fresh else []
    command = (
        'folder=$(mktemp -d) && trap \'rm -rf -- "$folder"\' EXIT && cd "$folder" && '
        f"tar -xf - && {shlex.join(args)}"
    )
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", "--", host]
    name, report = host.rpartition("@")[2], None
    child = subprocess.Popen(
        [*ssh, f"sh -c {shlex.quote(command)}"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        child.stdin.write(sources)
        child.stdin.close()
    except BrokenPipeError:
        pass  # The lines below say why the connection ended.
    for line in io.TextIOWrapper(child.stdout, errors="replace"):
        if line.startswith(REPORT):
            report = json.loads(line[len(REPORT) :])
        else:
            say(f"{name}: {line.rstrip()}")
    if child.wait() or report is None:
        raise Failed("The build did not finish. Its last lines above say why.")
    return report


def summary(results):
    """Say what to put in the settings. The script never changes them itself."""
    lines = []
    for place, images in results.items():
        for kind, found in images.items():
            lines.append(f"{place}: {kind} {found['image']}")
            if found["replaced"]:
                lines.append(f"{place}: replaced {found['replaced']}, kept as :previous")
            else:
                lines.append(f"{place}: no other image was replaced")
    for kind, setting in (("worker", "images"), ("code", "code_images")):
        ids = sorted({r[kind]["image"] for r in results.values() if kind in r})
        if ids:
            lines += ["", f"Worker policy on the Solvio server, {setting}: {json.dumps(ids)}"]
    versions = sorted({r["worker"]["r_version"] for r in results.values() if "worker" in r})
    if versions:
        lines.append(f"Worker policy on the Solvio server, r_version: {', '.join(versions)}")
    kinds = {kind for images in results.values() for kind in images}
    lines += ["", "Add the new IDs to the policy first and remove the old ones last. In between:"]
    if "code" in kinds:
        lines.append("- code: put each node's own ID in its private file and restart the agent.")
    if "worker" in kinds:
        lines.append("- worker: enroll each node again. An enrollment is tied to one image.")
    lines.append("See docs/lab-compute.md, Build the worker images.")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("images", nargs="+", choices=["code", "worker"], help="image to build")
    p.add_argument("--host", action="append", default=[], help="build there over SSH. Repeatable.")
    p.add_argument("--engine", choices=["docker", "podman"], default="docker")
    p.add_argument("--fresh", action="store_true", help="ignore cached layers")
    p.add_argument("--report", action="store_true", help=argparse.SUPPRESS)
    options = p.parse_args(argv)
    images, hosts = list(dict.fromkeys(options.images)), list(dict.fromkeys(options.host))
    if any(not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@:-]*", host) for host in hosts):
        p.error("--host takes a name such as worker-a or user@worker-a")
    results, failed = {}, False
    try:
        if hosts:
            sources = tracked(*SOURCES)
            with ThreadPoolExecutor(len(hosts)) as pool:
                jobs = {
                    host: pool.submit(
                        build_there, host, images, options.engine, options.fresh, sources
                    )
                    for host in hosts
                }
            for host, job in jobs.items():
                try:
                    results[host] = job.result()
                except Failed as exc:
                    failed = True
                    say(f"FAILED on {host}. {exc}")
        else:
            results["here"] = build_here(images, options.engine, options.fresh)
    except Failed as exc:
        say(f"FAILED. {exc}")
        return 1
    if options.report:
        say(REPORT + json.dumps(results["here"]))
    elif results:
        say("\n" + summary(results))
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
