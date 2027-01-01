"""Run one generated program again on the same, halved and shuffled data. Standard library only.

Solvio sends this file to a worker as an ordinary program, in the same kind of container.
It starts the generated program in fresh folders and keeps only the numbers each run reports.
The generated program shares the container, so the server treats this report as untrusted.
"""

import csv
import io
import json
import os
import random
import shutil
import signal
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

COMMANDS = {"python": ("program.py", ["python"]), "r": ("program.R", ["Rscript", "--vanilla"])}
KEPT = ("name", "value", "low", "high", "p")
BLANK = {"", "na", "n/a", "nan", "null", "none"}


def opened(data, mark):
    """The rows above the data, the column names, the data and how the file is encoded."""
    encoding = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        encoding = "latin-1"
        text = data.decode(encoding)
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=mark))
    start = next(i for i, row in enumerate(rows) if any(c.strip() for c in row)) + 1
    header = [" ".join(label.split())[:120] for label in rows[start - 1]]
    body = [r for r in rows[start:] if r and (len(r) > 1 or r[0].strip())]
    return rows[:start], header, body, encoding


def keys(rows, at):
    return [row[at].strip() if at < len(row) else "" for row in rows]


def left_out(files, seed):
    """Half of the IDs that link files, so that the same ones leave every file."""
    found = set()
    for f in files:
        if f.get("key"):
            _, header, body, _ = opened((Path("in") / f["name"]).read_bytes(), f["mark"])
            found.update(keys(body, header.index(f["key"])))
    return set(random.Random(seed).sample(sorted(found), len(found) // 2))


def changed(
    data, mark, kind, seed, together, key=None, without=(), samples=(), visits=(), within=None
):
    """Return a table with half of its rows, or with each set of columns shuffled as one.

    samples are the places of columns that swap their contents as a whole. The names stay in place,
    so this also works for a program that finds its columns by position. visits are sets of columns
    with one measurement at several times, which also change places within each row. within is the
    column of the person, if everyone is compared with themselves. Their own rows then swap.
    """
    head, header, body, encoding = opened(data, mark)
    pick = random.Random(seed)
    if kind == "half" and key:
        known = keys(body, header.index(key))
        body = [row for row, k in zip(body, known, strict=True) if k not in without]
    elif kind == "half":
        body = [body[i] for i in sorted(pick.sample(range(len(body)), (len(body) + 1) // 2))]
    else:
        body = [r + [""] * (len(header) - len(r)) for r in body]
        people = keys(body, header.index(within)) if within else [""] * len(body)
        apart = {}
        for row, person in zip(body, people, strict=True):
            apart.setdefault(person, []).append(row)
        for columns in together:
            places = [header.index(c) for c in columns]
            for rows in apart.values():
                moved = [[row[p] for p in places] for row in pick.sample(rows, len(rows))]
                for row, cells in zip(rows, moved, strict=True):
                    for p, cell in zip(places, cells, strict=True):
                        row[p] = cell
        for columns in visits:
            places = [header.index(c) for c in columns]
            for row in body:
                # A blank keeps its place. Someone who left early has no later values.
                kept = [p for p in places if row[p].strip().casefold() not in BLANK]
                cells = pick.sample([row[p] for p in kept], len(kept))
                for p, cell in zip(kept, cells, strict=True):
                    row[p] = cell
        if samples:
            order = pick.sample(samples, len(samples))
            for row in body:
                cells = [row[p] for p in order]
                for p, cell in zip(samples, cells, strict=True):
                    row[p] = cell
    out = io.StringIO(newline="")
    csv.writer(out, delimiter=mark, lineterminator="\n").writerows(head + body)
    return out.getvalue().encode(encoding)


def numbers(path):
    """Read the estimates from one result.json, or nothing."""
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
            data = json.loads(f.read(400_000), parse_constant=lambda _: None)
        if data["status"] != "answered":
            return None
        return [{k: e.get(k) for k in KEPT} for e in data["estimates"][:80]]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


def attempt(spec, kind, seed, end):
    left = end - time.monotonic()
    if left < 1:
        return dict(kind=kind, seed=seed, state="skipped", estimates=[])
    name, command = COMMANDS[spec["language"]]
    folder = Path(f"{kind}{seed}")
    (folder / "in").mkdir(parents=True)
    (folder / "out").mkdir()
    without = left_out(spec["files"], seed) if kind == "half" else ()
    for f in spec["files"]:
        if f.get("linked"):
            # Too large for a copy. The program can only read it.
            os.symlink(os.path.realpath(Path("in") / f["name"]), folder / "in" / f["name"])
            continue
        data = (Path("in") / f["name"]).read_bytes()
        samples = f.get("samples", [])
        if (kind == "half" and not f.get("whole")) or (
            kind == "shuffle" and (f["shuffle"] or samples)
        ):
            sets = f["shuffle"], f.get("key"), without, samples, f.get("visits", [])
            data = changed(data, f["mark"], kind, seed, *sets, within=f.get("within"))
        (folder / "in" / f["name"]).write_bytes(data)
    for name_kept in spec.get("beside", []):
        shutil.copy(Path("in") / name_kept, folder / "in" / name_kept)
    (folder / name).write_text(spec["program"])
    child = subprocess.Popen(
        [*command, name],
        cwd=folder,
        env=os.environ
        if spec.get("threads")
        else {**os.environ, **{k: "1" for k in os.environ if k.endswith("_NUM_THREADS")}},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        state = "ok" if child.wait(min(left, spec["each"])) == 0 else "error"
    except subprocess.TimeoutExpired:
        state = "timeout"
    child.kill()
    try:
        # Stop anything the program left running.
        os.killpg(child.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        # Nothing is left. macOS reports a group of finished processes as not permitted.
        pass
    child.wait()
    estimates = numbers(folder / "out" / "result.json") if state == "ok" else None
    shutil.rmtree(folder, ignore_errors=True)
    if state == "ok" and estimates is None:
        state = "error"
    return dict(kind=kind, seed=seed, state=state, estimates=estimates or [])


def main():
    spec = json.loads((Path("in") / "solvio_checks.json").read_text())
    end = time.monotonic() + spec["seconds"]
    slots = max(1, min(4, int(os.environ.get("OMP_NUM_THREADS", "1")), spec.get("slots", 4)))
    if spec.get("alone"):
        slots = 1
    plan = [(kind, seed) for kind, count in spec["runs"].items() for seed in range(count)]
    with ThreadPoolExecutor(slots) as pool:
        runs = list(pool.map(lambda item: attempt(spec, *item, end), plan))
    Path("out/checks.json").write_text(json.dumps(dict(runs=runs)))
    print({k: sum(r["state"] == k for r in runs) for k in ("ok", "error", "timeout", "skipped")})


if __name__ == "__main__":
    main()
