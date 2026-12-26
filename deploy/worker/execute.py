"""Public-data worker. Accept only numeric projections and built-in verified programs."""

import hashlib
import json
import math
import resource
import signal
import subprocess
import time
from pathlib import Path

import accelerator
import km
import r_check
import robust


def main():
    signal.alarm(120)
    started = time.monotonic()
    request = Path("/input.json").read_bytes()
    if len(request) > 14_000_000:
        raise ValueError
    job = json.loads(request)
    method = job["method"]
    rows = job["rows"]
    version = subprocess.check_output(
        ["Rscript", "--vanilla", "-e", "cat(as.character(getRversion()))"], text=True
    )
    if method == "trajectory":
        import trajectory

        code = (
            Path(trajectory.__file__).read_bytes() + Path(trajectory.clinical.__file__).read_bytes()
        )
        if hashlib.sha256(code).hexdigest() != job["script"]:
            raise ValueError("Trajectory program changed")
        result = trajectory.execute(job["stage"], rows)
    elif method == "clinical_models":
        import clinical_models

        code = (
            Path(clinical_models.__file__).read_bytes()
            + Path(clinical_models.clinical.__file__).read_bytes()
        )
        if hashlib.sha256(code).hexdigest() != job["script"]:
            raise ValueError("Endpoint program changed")
        result = clinical_models.execute(job["stage"], rows)
    elif method == "clinical":
        import clinical

        if hashlib.sha256(Path(clinical.__file__).read_bytes()).hexdigest() != job["script"]:
            raise ValueError("Clinical program changed")
        result = clinical.execute(job["stage"], rows)
    else:
        transforms = job["transforms"]
        if method == "adjusted":
            if not 2 <= len(transforms) <= 6 or set(transforms) - {"raw", "category"}:
                raise ValueError
        elif method == "survival":
            if transforms != ["raw", "category", "category"]:
                raise ValueError
        elif method not in ("groups", "curve") or transforms != [
            "raw",
            "category" if method == "groups" else "raw",
        ]:
            raise ValueError
        if not 6 <= len(rows) <= (200_000 if method == "adjusted" else 50_000):
            raise ValueError
        for row in rows:
            if len(row) != len(transforms):
                raise ValueError
            for i, value in enumerate(row):
                if method == "adjusted" and i >= 2 and value is None:
                    continue
                if type(value) not in (float, int) or not math.isfinite(value) or abs(value) > 1e12:
                    raise ValueError
        if method == "survival":
            if hashlib.sha256(Path(km.__file__).read_bytes()).hexdigest() != job["script"]:
                raise ValueError("Survival program changed")
            if "cuda" in job:
                if (
                    hashlib.sha256(Path(accelerator.__file__).read_bytes()).hexdigest()
                    != job["cuda"]
                ):
                    raise ValueError("GPU program changed")
                result = accelerator.analyze(rows)
            else:
                result = km.analyze(rows)
        else:
            result = (robust if job["robust"] else r_check).execute(job)
    envelope = dict(
        request=hashlib.sha256(request).hexdigest(),
        run=job["key"],
        r_version=version.strip(),
        output=result,
        cuda=job.get("cuda"),
    )
    usage = [resource.getrusage(kind) for kind in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    envelope["usage"] = dict(
        seconds=time.monotonic() - started,
        cpu_seconds=sum(r.ru_utime + r.ru_stime for r in usage),
        max_process_kib=max(r.ru_maxrss for r in usage),
    )
    print(json.dumps(envelope, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
