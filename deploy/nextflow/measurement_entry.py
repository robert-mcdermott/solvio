"""Offline Nextflow entrypoint for one reviewed numeric column."""

import base64
import csv
import json
import subprocess
import sys
from pathlib import Path
from uuid import UUID


def main():
    data = sys.stdin.buffer.read(64001)
    if len(data) > 64000:
        raise ValueError
    Path("rows.json").write_bytes(data)
    subprocess.run(
        ["nextflow", "run", "/rehearsal/measurement.nf", "-with-trace", "trace.tsv"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    with Path("trace.tsv").open() as trace:
        tasks = list(csv.DictReader(trace, delimiter="\t"))
    if sorted(t["process"] for t in tasks) != ["ESTIMATE", "HISTOGRAM"] or any(
        (t["status"], t["exit"], t["attempt"]) != ("COMPLETED", "0", "1") for t in tasks
    ):
        raise ValueError("Unexpected task trace")
    history = Path(".nextflow/history").read_text().splitlines()[-1]
    (session,) = [
        str(UUID(field))
        for field in history.split("\t")
        if len(field) == 36 and field.count("-") == 4
    ]
    print(
        json.dumps(
            {
                "session": session,
                "summary": json.loads(Path("results/estimate.json").read_bytes()),
                "histogram": base64.b64encode(Path("results/figure.png").read_bytes()).decode(),
            },
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
