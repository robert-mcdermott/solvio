"""Small public-data worker. Accept only numeric pairs and built-in verified programs."""

import hashlib
import json
import math
import os
import subprocess
from pathlib import Path

import r_check
import robust


def main():
    request = os.environ["SOLVIO_REQUEST"]
    if len(request) > 32000:
        raise ValueError("Projection too large")
    job = json.loads(request)
    method = job["method"]
    rows = job["rows"]
    if (
        method not in ("groups", "curve")
        or job["transforms"] != ["raw", "category" if method == "groups" else "raw"]
        or not 6 <= len(rows) <= 10000
        or any(
            len(row) != 2 or any(type(v) not in (float, int) or not math.isfinite(v) for v in row)
            for row in rows
        )
    ):
        raise ValueError("Unsupported public projection")
    version = subprocess.check_output(
        ["Rscript", "--vanilla", "-e", "cat(as.character(getRversion()))"], text=True
    )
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
