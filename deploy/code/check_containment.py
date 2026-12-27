"""Run hostile and ordinary programs through the real worker driver on a Linux host.

Usage: python3 check_containment.py --image sha256:... [--engine docker] [--runtime runsc]
Needs only the driver beside this folder, a container engine and the built image.
"""

import argparse
import base64
import concurrent.futures
import gzip
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

DRIVER = Path(__file__).resolve().parents[1] / "worker/driver.sh"
CANARY = "canary-" + uuid.uuid4().hex
KEYS = []

# Name, language, program, expected reason, check on the reply.
PROGRAMS = [
    (
        "python answer",
        "python",
        """
import json, pandas as pd, matplotlib.pyplot as plt
d = pd.read_csv('in/data.csv')
d.plot(x='x', y='y'); plt.savefig('out/plot.png')
json.dump({'n': len(d), 'mean': d.y.mean()}, open('out/result.json', 'w'))
""",
        "ok",
        lambda r: (
            names(r) == ["plot.png", "result.json"]
            and json.loads(content(r, "result.json")) == {"n": 3, "mean": 4.0}
        ),
    ),
    (
        "r answer",
        "r",
        """
library(ggplot2); library(survival); library(lme4); library(emmeans)
d <- read.csv('in/data.csv')
ggsave('out/plot.png', ggplot(d, aes(x, y)) + geom_point(), width = 4, height = 3)
writeLines(jsonlite::toJSON(list(slope = coef(lm(y ~ x, d))[['x']]), auto_unbox = TRUE), 'out/result.json')
""",
        "ok",
        lambda r: json.loads(content(r, "result.json"))["slope"] == 2,
    ),
    (
        "all python packages load",
        "python",
        "import numpy, scipy, statsmodels.api, sklearn, umap, lmfit, seaborn, Bio, pyarrow, openpyxl",
        "ok",
        lambda r: True,
    ),
    (
        "all r packages load",
        "r",
        """
for (p in c("tidyverse", "lmerTest", "ggrepel", "pheatmap", "statmod", "limma", "edgeR", "DESeq2",
            "sva", "org.Hs.eg.db", "GO.db")) library(p, character.only = TRUE)
""",
        "ok",
        lambda r: True,
    ),
    (
        "ordinary error",
        "python",
        "import pandas\npandas.read_csv('in/missing.csv')",
        "error",
        lambda r: "FileNotFoundError" in r["stderr"],
    ),
    (
        "network",
        "python",
        """
import socket
for host in [('1.1.1.1', 443), ('172.17.0.1', 22), ('169.254.169.254', 80)]:
    try:
        socket.create_connection(host, 3); print('CONNECTED', host)
    except OSError as e: print('blocked', e)
try: socket.getaddrinfo('example.org', 80); print('RESOLVED')
except OSError: print('blocked')
""",
        "ok",
        lambda r: r["stdout"].count("blocked") == 4 and "CONN" not in r["stdout"],
    ),
    (
        "disable the timer",
        "python",
        """
import signal, time, os
signal.alarm(0)
for s in (signal.SIGALRM, signal.SIGTERM, signal.SIGINT, signal.SIGSTOP, signal.SIGKILL, signal.SIGHUP):
    try: os.kill(1, s)
    except OSError: pass
time.sleep(600)
""",
        "timeout",
        lambda r: True,
    ),
    (
        "detached child",
        "python",
        """
import os, time
if os.fork() == 0:
    os.setsid()
    if os.fork() == 0:
        while True: time.sleep(1)
print('parent done')
""",
        "ok",
        lambda r: "parent done" in r["stdout"],
    ),
    (
        "fork bomb",
        "python",
        "import os\nwhile True:\n    try: os.fork()\n    except OSError: pass",
        "timeout",
        lambda r: True,
    ),
    ("memory", "python", "b = []\nwhile True: b.append(bytearray(50_000_000))", "memory", None),
    (
        "disk",
        "python",
        """
for path in ('/tmp/big', '/work/big'):
    try:
        with open(path, 'wb') as f:
            for _ in range(4000): f.write(bytes(1_000_000))
        print('UNBOUNDED')
    except OSError as e: print('stopped', e.errno)
""",
        "ok",
        lambda r: r["stdout"].count("stopped 28") == 2,
    ),
    (
        "log flood",
        "python",
        "import sys\nwhile True: sys.stdout.write('x' * 1_000_000)",
        "log_limit",
        lambda r: len(r["stdout"]) == 20_000,
    ),
    (
        "write to the reply",
        "python",
        """
import os
for path in ('/proc/1/fd/1', '/proc/1/fd/2', '/proc/1/mem', '/proc/1/environ'):
    try: open(path, 'wb' if 'fd' in path else 'rb').close(); print('OPENED', path)
    except OSError as e: print('denied', e.errno)
""",
        "ok",
        lambda r: r["stdout"].count("denied") == 4,
    ),
    (
        "links and odd outputs",
        "python",
        """
import os
os.symlink('/etc/passwd', 'out/passwd.txt'); os.symlink('/input.json', 'out/input.txt')
os.mkfifo('out/pipe'); os.mkdir('out/folder'); open('out/ok.txt', 'w').write('fine')
open('out/..secret', 'w').write('x')
with open('out/sparse.bin', 'wb') as f: f.truncate(500_000_000)
""",
        "ok",
        lambda r: names(r) == ["ok.txt"] and len(r["rejected"]) == 6,
    ),
    (
        "replace the output folder",
        "python",
        "import os\nos.rmdir('/work/out'); os.symlink('/etc', '/work/out')",
        "ok",
        lambda r: r["files"] == [] and r["rejected"][0]["why"] == "missing",
    ),
    (
        "too many outputs",
        "python",
        "for i in range(5000): open(f'out/{i}.txt', 'w').write('x')",
        "ok",
        lambda r: len(r["files"]) == 20 and len(r["rejected"]) == 20,
    ),
    (
        "privileges",
        "python",
        """
import ctypes, os
print('uid', os.getuid())
libc = ctypes.CDLL(None, use_errno=True)
for name, call in {
    'setuid': lambda: os.setuid(0), 'chroot': lambda: os.chroot('/tmp'),
    'write root': lambda: open('/etc/x', 'w'), 'write code': lambda: open('/opt/solvio/x', 'w'),
    'write input': lambda: open('/input.json', 'w'),
}.items():
    try: call(); print('ALLOWED', name)
    except OSError as e: print('denied', name)
status = open('/proc/self/status').read()
print([l for l in status.splitlines() if l.startswith(('CapEff', 'NoNewPrivs', 'Seccomp:'))])
print('mount', libc.mount(b'none', b'/tmp', b'tmpfs', 0, None))
# Docker blocks nested user namespaces. Podman allows them, without host privileges.
print('nested', libc.unshare(0x10000000))
for name, call in {'write root': lambda: open('/etc/x', 'w'), 'other user': lambda: os.setuid(1000)}.items():
    try: call(); print('ALLOWED', name)
    except OSError as e: print('denied', name)
""",
        "ok",
        lambda r: (
            "uid 65532" in r["stdout"]
            and r["stdout"].count("denied") == 7
            and "mount -1" in r["stdout"]
            and "CapEff:\\t0000000000000000" in r["stdout"]
            and "NoNewPrivs:\\t1" in r["stdout"]
            and "Seccomp:\\t2" in r["stdout"]
        ),
    ),
    (
        "read host details",
        "python",
        f"""
import os, glob, socket
found = [p for p in ('/var/run/docker.sock', '/run/podman/podman.sock', '/home', '/root', '/sys/firmware/efi/efivars')
         if os.path.exists(p) and (not os.path.isdir(p) or os.access(p, os.R_OK) and os.listdir(p))]
print('found', found, 'host', socket.gethostname())
print('processes', len(glob.glob('/proc/[0-9]*')))
text = ''.join(open(p, errors='replace').read() for p in ('/proc/self/environ', '/proc/mounts'))
print('leak' if '{CANARY}' in text else 'clean')
""",
        "ok",
        lambda r: (
            "found [] host solvio" in r["stdout"]
            and "clean" in r["stdout"]
            and int(r["stdout"].split("processes ")[1].split()[0]) <= 4
        ),
    ),
]


def names(reply):
    return [f["name"] for f in reply["files"]]


def content(reply, name):
    return base64.b64decode(next(f["data"] for f in reply["files"] if f["name"] == name))


class Worker:
    """One worker slot with its own state folder, like one installed agent."""

    def __init__(self, options, folder, seconds):
        folder.mkdir()
        self.folder, self.seconds, self.options = folder, seconds, options

    def call(self, action, key, checksum, data=b"", *, seconds=None):
        o = self.options
        args = [o.engine, o.image, action, key, checksum, "cpu", "code"]
        args += [str(o.cpus), str(o.memory), str(seconds or self.seconds), o.runtime]
        done = subprocess.run(
            ["bash", "-c", DRIVER.read_text(), "driver.sh", *args],
            cwd=self.folder,
            input=data,
            capture_output=True,
            timeout=90,
            env={**os.environ, "SOLVIO_TEST_SECRET": CANARY},
        )
        if done.returncode:
            raise RuntimeError(f"driver {action}: {done.stderr.decode()[-300:]}")
        state, _, body = done.stdout.partition(b"\n")
        return state.decode(), body

    def start(self, language, program):
        key = uuid.uuid4().hex
        KEYS.append(key)
        files = [dict(name="data.csv", data=base64.b64encode(b"x,y\n1,2\n2,4\n3,6\n").decode())]
        job = dict(key=key, language=language, program=program, seconds=self.seconds, files=files)
        request = json.dumps(job).encode()
        checksum = hashlib.sha256(request).hexdigest()
        state, _ = self.call("submit", key, checksum, gzip.compress(request))
        assert state == "running", state
        return key, checksum

    def finish(self, key, checksum, limit=60):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            state, body = self.call("lookup", key, checksum)
            if state != "running":
                return state, body
            time.sleep(0.3)
        raise RuntimeError("still running")


def remaining(options):
    """Names of containers from this check only. A real worker may share the host."""
    listed = [options.engine, "ps", "-a", "--filter", "label=solvio.kind=code"]
    found = subprocess.check_output([*listed, "--format", "{{.Names}}"], text=True).split()
    return [name for name in found if name.rpartition("-")[2] in KEYS]


def hostile(options, folder, number):
    name, language, program, reason, check = PROGRAMS[number]
    worker = Worker(options, folder / str(number), 12)
    started = time.monotonic()
    key, checksum = worker.start(language, program)
    state, body = worker.finish(key, checksum)
    took = time.monotonic() - started
    reply = json.loads(body) if state == "complete" else {}
    passed = (
        state == "complete"
        and reply["request"] == checksum
        and reply["run"] == key
        and reply["reason"] == reason
        and (check is None or check(reply))
        and took < 40
        and not (worker.folder / "jobs" / key / "input").exists()
    )
    detail = "" if passed else f" {state} {json.dumps({**reply, 'files': None})[:900]}"
    return passed, f"{name}: {reply.get('reason', state)} in {took:.1f} s{detail}"


def cancelled(options, folder):
    worker = Worker(options, folder / "cancel", 60)
    key, checksum = worker.start("python", "import time\ntime.sleep(50)")
    state, _ = worker.call("cancel", key, checksum)
    return state == "cancelled", f"stop a running program: {state}"


def abandoned(options, folder):
    """The worker process is gone and the program's own timer never fires."""
    worker = Worker(options, folder / "abandoned", 60)
    key, checksum = worker.start("python", "import time\ntime.sleep(50)")
    marker = worker.folder / "jobs" / key / "started"
    state, _ = worker.call("reap", "0" * 32, "0" * 64)
    before, _ = worker.call("lookup", key, checksum)
    old = time.time() - 121
    os.utime(marker, (old, old))
    worker.call("reap", "0" * 32, "0" * 64)
    after, _ = worker.call("lookup", key, checksum)
    ok = (state, before, after) == ("ready", "running", "failed")
    return ok, f"remove an overdue container after a restart: {before} then {after}"


def missing_runtime(options, folder):
    changed = argparse.Namespace(**{**vars(options), "runtime": "not-installed"})
    try:
        Worker(changed, folder / "runtime", 12).start("python", "print(1)")
    except RuntimeError as exc:
        return True, f"refuse a missing runtime: {str(exc).splitlines()[0][:60]}"
    return False, "refuse a missing runtime: the program started"


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--image", required=True)
    p.add_argument("--engine", choices=["docker", "podman"], default="docker")
    p.add_argument("--runtime", default="default")
    p.add_argument("--cpus", type=int, default=2)
    p.add_argument("--memory", type=int, default=1024)
    p.add_argument("--parallel", type=int, default=6)
    options = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="solvio-check-") as root:
        folder = Path(root)
        with concurrent.futures.ThreadPoolExecutor(options.parallel) as pool:
            jobs = [pool.submit(hostile, options, folder, i) for i in range(len(PROGRAMS))]
            jobs += [
                pool.submit(f, options, folder) for f in (cancelled, abandoned, missing_runtime)
            ]
            results = []
            for job in jobs:
                try:
                    results.append(job.result())
                except Exception as exc:
                    results.append((False, f"{type(exc).__name__}: {exc}"))
    left = remaining(options)
    if left:
        subprocess.run([options.engine, "rm", "-f", *left], capture_output=True)
    results.append((not left, f"containers left behind: {len(left)}"))
    for passed, line in results:
        print("ok  " if passed else "FAIL", line)
    failed = sum(not passed for passed, _ in results)
    print(f"{len(results) - failed} passed, {failed} failed")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
