"""Files for generated code. Large ones are kept and sent compressed.

A worker accepts about 14 MB for one job. Tables compress well, so a job with more than 10 MB of files
carries them as gzip, and a short program unpacks them before the generated one starts. Workers need no
update for this.

Files that are too large even for that stay in the library, and the worker fetches them by itself. See
large_files.py. The same short program gives them their names.
"""

import gzip
import io
import json
import zlib

from django.db.models import Sum
from django.db.models.functions import Length

# For one question: as the files are, and as they are sent.
MAX_INPUT = 50_000_000
MAX_PACKED = 10_000_000
# Up to this size in total, files are sent as they are.
PLAIN = 10_000_000
# A smaller file isn't worth compressing on the server.
SMALL = 1_000_000
MAGIC = b"\x1f\x8b"
TOO_LARGE = "Use files of up to 50 MB in total."
TOO_DENSE = (
    "These files are over 10 MB in total even when compressed. Leave out the columns or rows that "
    "the question doesn’t need."
)

# The counts that Solvio makes on a worker after a program has read a large file.
COUNTS = "solvio_counts.json"

# Runs first and then becomes the generated program, so exit codes, output and line numbers stay.
UNPACK = '''"""Unpack large input files, then start the program."""
import gzip
import json
import os
import shutil

with open("in/solvio_packed.json", encoding="utf-8") as f:
    job = json.load(f)
for packed, name in job["files"].items():
    with gzip.open("in/" + packed) as source, open("in/" + name, "wb") as target:
        shutil.copyfileobj(source, target)
    os.remove("in/" + packed)
os.remove("in/solvio_packed.json")
os.remove("program.py")
with open(job["command"][-1], "w", encoding="utf-8", newline="") as f:
    f.write(job["program"])
os.execvp(job["command"][0], job["command"])
'''
# The same for files that a worker fetched. They are read where they are, under their own names. After
# the program, Solvio's reader counts the rows of its groups, as long as there is time.
LINK = '''"""Set out the input files, start the program and count the rows of its groups."""
import gzip
import json
import os
import shutil
import subprocess
import sys
import time

started = time.monotonic()
with open("in/solvio_packed.json", encoding="utf-8") as f:
    job = json.load(f)
for packed, name in job["files"].items():
    with gzip.open("in/" + packed) as source, open("in/" + name, "wb") as target:
        shutil.copyfileobj(source, target)
    os.remove("in/" + packed)
for name, path in job["links"].items():
    os.symlink(path, "in/" + name)
os.remove("in/solvio_packed.json")
os.remove("program.py")
with open(job["command"][-1], "w", encoding="utf-8", newline="") as f:
    f.write(job["program"])
if not job["reader"]:
    os.execvp(job["command"][0], job["command"])
code = subprocess.run(job["command"]).returncode
if code:
    sys.exit(code if code > 0 else 128 - code)
counts, left = "out/''' + COUNTS + '''", job["seconds"] - (time.monotonic() - started)
if os.path.lexists(counts):
    os.remove(counts)
if left > 5 and os.path.exists("out/result.json"):
    reader = "/tmp/solvio_reader.py"
    with open(reader, "w", encoding="utf-8") as f:
        f.write(job["reader"])
    command = [sys.executable, reader, "count", json.dumps(job["links"])]
    quiet = subprocess.DEVNULL
    try:
        subprocess.run(command, stdout=quiet, stderr=quiet, timeout=left)
    except subprocess.TimeoutExpired:
        pass
'''
COMMANDS = {"python": ["python", "program.py"], "r": ["Rscript", "--vanilla", "program.R"]}


def packed(data):
    """The bytes to store for an upload."""
    if len(data) <= SMALL:
        return data
    small = gzip.compress(data, compresslevel=6, mtime=0)
    return small if len(small) < len(data) else data


def contents(item):
    """The file as it was attached. No table can start with these two bytes."""
    data = bytes(item.data)
    return gzip.decompress(data) if data.startswith(MAGIC) else data


def unpacked(data):
    """The table inside a gzip file. A small file can hold a huge one, so stop at the limit."""
    try:
        with gzip.open(io.BytesIO(data)) as source:
            found = source.read(MAX_INPUT + 1)
    except (OSError, EOFError, zlib.error) as exc:
        raise ValueError("This file could not be unpacked. It may be damaged.") from exc
    if len(found) > MAX_INPUT:
        raise OverflowError
    return found


def stored(items):
    """How many bytes these uploads take up."""
    return items.aggregate(total=Sum(Length("data")))["total"] or 0


def job(language, program, files, links=None, reader="", seconds=0):
    """The language, program and files to send, which unpack themselves if they are large.

    links gives the path of each file that the worker fetches. With a reader, the rows of each group
    in these are counted within this many seconds from the start.
    """
    if not links and sum(map(len, files.values())) <= PLAIN:
        return language, program, files
    sent, names = {}, {}
    for i, (name, data) in enumerate(files.items()):
        small = packed(data)
        if small is data:
            sent[name] = data
        else:
            names[f"solvio_packed_{i}.gz"] = name
            sent[f"solvio_packed_{i}.gz"] = small
    spec = dict(files=names, program=program, command=COMMANDS[language])
    if links:
        spec.update(links=links, reader=reader, seconds=seconds)
    sent["solvio_packed.json"] = json.dumps(spec).encode()
    return "python", LINK if links else UNPACK, sent
