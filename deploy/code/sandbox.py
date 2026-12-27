"""First process in the container that runs one generated program. Standard library only.

The program runs as the same user in the same container, so treat everything it
leaves behind as untrusted. The worker and the web service check the reply again.
"""

import base64
import ctypes
import hashlib
import json
import os
import re
import selectors
import shutil
import signal
import stat
import subprocess
import time
from pathlib import Path

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
COMMANDS = {"python": ("program.py", ["python"]), "r": ("program.R", ["Rscript", "--vanilla"])}
COMPILED = Path("/opt/solvio/compiled")
MAX_FILES = 20
MAX_BYTES = 12_000_000
MAX_ENTRIES = 1000
TAIL = 20_000
MAX_LOG = 100_000_000
# Prefer the program over this process when the container runs out of memory.
LAUNCH = ["sh", "-c", 'echo 1000 >/proc/self/oom_score_adj; exec "$@"', "sh"]


def protect():
    """Keep the program away from this process, its memory and its reply stream."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    if ctypes.CDLL(None, use_errno=True).prctl(4, 0, 0, 0, 0) != 0:
        raise OSError("Cannot protect the first process")


def stop_everything():
    """Leave no process behind, including detached children of the program."""
    if os.getpid() != 1:
        raise RuntimeError("Run as the first process in a container")
    end = time.monotonic() + 10
    while time.monotonic() < end:
        try:
            os.kill(-1, signal.SIGKILL)
        except ProcessLookupError:
            return
        try:
            while os.waitpid(-1, os.WNOHANG)[0]:
                pass
        except ChildProcessError:
            pass
        time.sleep(0.01)
    raise RuntimeError("Processes survived")


def out_of_memory():
    try:
        events = Path("/sys/fs/cgroup/memory.events").read_text().split()
        return int(events[events.index("oom_kill") + 1]) > 0
    except (OSError, ValueError, IndexError):
        return False


def environment(cpus):
    threads = ("OPENBLAS", "OMP", "MKL", "NUMEXPR")
    return {
        "PATH": os.environ["PATH"],
        "HOME": "/tmp",
        "LANG": "C.UTF-8",
        "MPLBACKEND": "Agg",
        "MPLCONFIGDIR": "/tmp/matplotlib",
        # Holds the compiled parts of UMAP from the image. A program can add to its own copy.
        "NUMBA_CACHE_DIR": "/tmp/numba",
        "PYTHONDONTWRITEBYTECODE": "1",
        **{f"{name}_NUM_THREADS": cpus for name in threads},
    }


def run(command, seconds, cpus):
    started = time.monotonic()
    child = subprocess.Popen(
        [*LAUNCH, *command],
        cwd="/work",
        env=environment(cpus),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    tails = {child.stdout: b"", child.stderr: b""}
    total, reason = 0, None
    with selectors.DefaultSelector() as ready:
        for stream in tails:
            os.set_blocking(stream.fileno(), False)
            ready.register(stream, selectors.EVENT_READ)

        def drain(timeout):
            size = 0
            for item, _ in ready.select(timeout):
                data = os.read(item.fd, 65536)
                if data:
                    tails[item.fileobj] = (tails[item.fileobj] + data)[-TAIL:]
                    size += len(data)
                else:
                    ready.unregister(item.fileobj)
            return size

        while child.poll() is None:
            if time.monotonic() - started > seconds:
                reason = "timeout"
                break
            if total > MAX_LOG:
                reason = "log_limit"
                break
            if ready.get_map():
                total += drain(0.1)
            else:
                time.sleep(0.05)
        code = child.returncode
        # A detached child can hold the pipes open, so stop it before the last read.
        stop_everything()
        while ready.get_map() and drain(0):
            pass
    if reason is None:
        reason = "ok" if code == 0 else "memory" if out_of_memory() else "error"
    return dict(
        exit=code,
        reason=reason,
        seconds=round(time.monotonic() - started, 3),
        stdout=tails[child.stdout].decode(errors="replace"),
        stderr=tails[child.stderr].decode(errors="replace"),
    )


def collect(folder):
    """Return regular files directly inside the output folder. Follow no links."""
    files, rejected, size = [], [], 0

    def refuse(name, why):
        if len(rejected) < MAX_FILES:
            rejected.append(dict(name=ascii(name)[1:-1][:80], why=why))

    try:
        root = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return [], [dict(name="out", why="missing")]
    try:
        names = []
        with os.scandir(root) as entries:
            for entry in entries:
                names.append(entry.name)
                if len(names) == MAX_ENTRIES:
                    break
        for name in sorted(names):
            info = os.stat(name, dir_fd=root, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                refuse(name, "type")
            elif not NAME.fullmatch(name):
                refuse(name, "name")
            elif len(files) == MAX_FILES:
                refuse(name, "count")
            elif size + info.st_size > MAX_BYTES:
                refuse(name, "size")
            else:
                try:
                    handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=root)
                except OSError:
                    refuse(name, "unreadable")
                    continue
                with os.fdopen(handle, "rb") as f:
                    data = f.read(info.st_size)
                size += len(data)
                files.append(
                    dict(
                        name=name,
                        size=len(data),
                        sha256=hashlib.sha256(data).hexdigest(),
                        data=base64.b64encode(data).decode(),
                    )
                )
    finally:
        os.close(root)
    return files, rejected


def main():
    protect()
    request = Path("/input.json").read_bytes()
    job = json.loads(request)
    seconds = min(int(job["seconds"]), int(os.environ["SOLVIO_SECONDS"]))
    end = time.monotonic() + seconds + 30

    def overdue(*_):
        # The program can send this signal too. Ignore it until the time is up.
        if time.monotonic() >= end:
            os._exit(1)

    signal.signal(signal.SIGALRM, overdue)
    signal.setitimer(signal.ITIMER_REAL, seconds + 31, 5)
    name, command = COMMANDS[job["language"]]
    work = Path("/work")
    for folder in ("in", "out"):
        (work / folder).mkdir()
    for item in job["files"]:
        if not NAME.fullmatch(item["name"]):
            raise ValueError("Unexpected input name")
        (work / "in" / item["name"]).write_bytes(base64.b64decode(item["data"], validate=True))
    (work / name).write_text(job["program"])
    if COMPILED.is_dir() and job["language"] == "python":
        shutil.copytree(COMPILED, "/tmp/numba", dirs_exist_ok=True)
    result = run([*command, name], seconds, os.environ["SOLVIO_CPUS"])
    files, rejected = collect("/work/out")
    reply = dict(
        request=hashlib.sha256(request).hexdigest(),
        run=job["key"],
        **result,
        files=files,
        rejected=rejected,
    )
    print(json.dumps(reply, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
