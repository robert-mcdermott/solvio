"""Project the Week 8 column of the bundled synthetic fatigue data."""

import csv
import json
import sys
from pathlib import Path


def project(source):
    table = csv.reader(source, strict=True)
    if next(table, None) != ["ID", "Baseline fatigue", "Week 8 fatigue", "Site"]:
        raise ValueError("Unexpected fatigue columns")
    rows = []
    for index, (participant, _, score, _site) in enumerate(table, start=1):
        if participant != str(index):
            raise ValueError("Unexpected participant order")
        rows.append([None if score in ("", "NA") else int(score)])
    if len(rows) != 16 or rows.count([None]) != 2:
        raise ValueError("Unexpected fatigue coverage")
    return rows


if __name__ == "__main__":
    with Path(sys.argv[1]).open(newline="") as source:
        print(json.dumps(project(source), separators=(",", ":")))
