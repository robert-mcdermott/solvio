"""Files for generated code. Large ones are kept and sent compressed.

A worker accepts about 14 MB for one job. Tables compress well, so a job with more than 10 MB of files
carries them as gzip, and a short program unpacks them before the generated one starts. Workers need no
update for this.
"""

import gzip
import json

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


def stored(items):
    """How many bytes these uploads take up."""
    return items.aggregate(total=Sum(Length("data")))["total"] or 0


def job(language, program, files):
    """The language, program and files to send, which unpack themselves if they are large."""
    if sum(map(len, files.values())) <= PLAIN:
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
    sent["solvio_packed.json"] = json.dumps(spec).encode()
    return "python", UNPACK, sent
