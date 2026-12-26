"""Public-data worker. Accept only numeric projections and built-in verified programs."""

import hashlib
import json
import math
import os
import subprocess
from pathlib import Path

import km
import r_check
import robust


def main():
    request = os.environ["SOLVIO_REQUEST"] + "".join(
        os.environ.get(f"SOLVIO_PART_{i}", "") for i in range(1, 6)
    )
    if len(request) > 256000:
        raise ValueError("Projection too large")
    job = json.loads(request)
    method = job["method"]
    rows = job["rows"]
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
    if not 6 <= len(rows) <= 10000:
        raise ValueError
    for row in rows:
        if len(row) != len(transforms):
            raise ValueError
        for i, value in enumerate(row):
            if method == "adjusted" and i >= 2 and value is None:
                continue
            if type(value) not in (float, int) or not math.isfinite(value) or abs(value) > 1e12:
                raise ValueError
    version = subprocess.check_output(
        ["Rscript", "--vanilla", "-e", "cat(as.character(getRversion()))"], text=True
    )
    if method == "survival":
        if hashlib.sha256(Path(km.__file__).read_bytes()).hexdigest() != job["script"]:
            raise ValueError("Survival program changed")
        result = km.analyze(rows)
    else:
        result = (robust if job["robust"] else r_check).execute(job)
    envelope = dict(
        request=hashlib.sha256(request.encode()).hexdigest(),
        run=os.environ["CFAB_RUN_ID"],
        r_version=version.strip(),
        output=result,
    )
    folder = Path("/tmp/solvio-results")
    folder.mkdir(mode=0o700, exist_ok=True)
    (folder / "result.json").write_text(json.dumps(envelope, allow_nan=False))


if __name__ == "__main__":
    main()
