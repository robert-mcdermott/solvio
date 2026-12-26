"""Container entry point. Verify constraints before reading stdin."""

import hashlib
import json
import os
import platform
import socket
import sys
from importlib.metadata import version
from pathlib import Path


def verify():
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines())
    cgroup = Path("/sys/fs/cgroup")
    mounts = {
        parts[1]: parts
        for line in Path("/proc/mounts").read_text().splitlines()
        if (parts := line.split())
    }
    scratch = os.statvfs("/tmp")
    if not all(
        [
            os.getuid() == os.getgid() == 65532,
            int(status["NoNewPrivs"]) == 1,
            int(status["Seccomp"]) == 2,
            int(status["CapEff"], 16) == int(status["CapBnd"], 16) == 0,
            all(name == "lo" for _, name in socket.if_nameindex()),
            "ro" in mounts["/"][3].split(","),
            mounts["/tmp"][2] == "tmpfs",
            {"noexec", "nosuid", "nodev"} <= set(mounts["/tmp"][3].split(",")),
            scratch.f_blocks * scratch.f_frsize <= 32 * 1024**2,
            int((cgroup / "memory.max").read_text()) <= 512 * 1024**2,
            int((cgroup / "memory.swap.max").read_text()) == 0,
            int((cgroup / "pids.max").read_text()) <= 64,
            (cgroup / "cpu.max").read_text().split() == ["100000", "100000"],
        ]
    ):
        raise RuntimeError("Analysis isolation requirements not met")


verify()
source = Path("visits.py").read_text()
digest = hashlib.sha256(source.encode()).hexdigest()
if sys.argv[1:] == ["inspect-probe"]:
    result = {
        "script": hashlib.sha256(Path("h5ad.py").read_bytes()).hexdigest(),
        "lock": hashlib.sha256(Path("uv.lock").read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "h5py": version("h5py"),
        "numpy": version("numpy"),
    }
elif sys.argv[1:] == ["library-probe"]:
    result = {
        "script": hashlib.sha256(
            Path("library.py").read_bytes()
            + b"\0"
            + Path("stored.py").read_bytes()
            + b"\0"
            + Path("investigate.py").read_bytes()
            + b"\0"
            + Path("outcomes.py").read_bytes()
            + b"\0"
            + Path("longitudinal.py").read_bytes()
            + b"\0"
            + Path("curves.py").read_bytes()
            + b"\0"
            + Path("explanations.py").read_bytes()
            + b"\0"
            + Path("storage_pipeline.py").read_bytes()
            + b"\0"
            + Path("trajectory_check.R").read_bytes()
        ).hexdigest(),
        "lock": hashlib.sha256(Path("uv.lock").read_bytes()).hexdigest(),
        "h5py": version("h5py"),
        "numpy": version("numpy"),
        "pyarrow": version("pyarrow"),
    }
elif sys.argv[1:] == ["library"]:
    os.environ["HDF5_PLUGIN_PRELOAD"] = "::"
    from library import run

    result = run(sys.stdin.buffer)
elif sys.argv[1:] == ["inspect"]:
    os.environ["HDF5_PLUGIN_PRELOAD"] = "::"
    from h5ad import inspect_file

    plan = json.loads(sys.stdin.buffer.readline(4097))
    result = inspect_file(sys.stdin.buffer, plan)
elif sys.argv[1:] == ["scatter"]:
    # Only reached in the isolated container, after the runtime checks above.
    import numpy as np
    from scatter import validate

    job = json.load(sys.stdin)
    program = job["code"]
    count, seed = validate(program)
    if hashlib.sha256(program.encode()).hexdigest() != job["sha256"]:
        raise RuntimeError("Program changed")
    scope = {"__builtins__": {}, "np": np}
    # The grammar fixes the import. Supply NumPy directly without an import hook.
    exec(program.split("import numpy as np", 1)[1], scope)
    points = scope["points"]
    if points.shape != (count, 3) or not np.isfinite(points).all():
        raise RuntimeError("Invalid coordinates")
    result = {"points": points.tolist(), "seed": seed, "sha256": job["sha256"]}
elif sys.argv[1:] == ["bootstrap"]:
    from bootstrap import analyze

    job = json.load(sys.stdin)
    if job["template"] != hashlib.sha256(Path("bootstrap.py").read_bytes()).hexdigest():
        raise RuntimeError("Bootstrap source changed")
    stage = job.get("stage", "estimate")
    if stage == "regression":
        if job.get("robust") and job.get("verify_r"):
            from robust import execute
        elif job.get("verify_r"):
            from r_check import execute
        else:
            from generated import execute

        result = execute(job)
    elif stage == "estimate":
        result = analyze(job["rows"], job["operation"], job["seed"])
    elif stage == "histogram" and Path("environment.json").is_file():
        from histogram import render

        result = {"histogram": render(job["rows"])}
    else:
        raise RuntimeError("Unknown bootstrap stage")
elif sys.argv[1:] == ["probe"]:
    result = {
        "code": source,
        "bootstrap": hashlib.sha256(Path("bootstrap.py").read_bytes()).hexdigest(),
        "scatter": hashlib.sha256(Path("scatter.py").read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "architecture": platform.machine(),
        "lock": hashlib.sha256(Path("uv.lock").read_bytes()).hexdigest(),
        "libraries": {
            p: version(p)
            for p in ["numpy", "pandas", "scipy", "matplotlib", "statsmodels", "pyarrow"]
        },
    }
    if Path("generated.py").is_file():
        result["generator"] = hashlib.sha256(Path("generated.py").read_bytes()).hexdigest()
    if Path("r_check.py").is_file() and Path("/usr/bin/Rscript").is_file():
        import subprocess

        result["r_version"] = subprocess.check_output(
            ["Rscript", "--vanilla", "-e", "cat(as.character(getRversion()))"], text=True
        ).strip()
        result["r_check"] = hashlib.sha256(Path("r_check.py").read_bytes()).hexdigest()
        if Path("robust.py").is_file():
            result["robust"] = hashlib.sha256(Path("robust.py").read_bytes()).hexdigest()
    if Path("environment.json").is_file():
        from histogram import render

        if not render([[1], [2]]).startswith("iVBORw0KGgo"):
            raise RuntimeError("Figure rendering failed")
        result["environment"] = json.loads(Path("environment.json").read_text())
        result["libraries"]["seaborn"] = version("seaborn")
        result["histogram"] = hashlib.sha256(Path("histogram.py").read_bytes()).hexdigest()
else:
    from visits import analyze

    job = json.load(sys.stdin)
    if job["script"] != digest:
        raise RuntimeError("Analysis changed")
    result = analyze(job["rows"])
print(json.dumps(result, allow_nan=False, separators=(",", ":")))
