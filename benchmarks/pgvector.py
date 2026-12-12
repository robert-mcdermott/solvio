# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["pgserver==0.1.4", "psycopg[binary]==3.3.10"]
# ///
"""Offline comparison with exact cosine retrieval in an isolated, disposable database.

Read the same tokenized documents and queries as the browser benchmark. By default,
use signed feature hashing on weighted word counts. This does not run an embedding
model. Optionally accept externally generated vectors keyed by corpus and query IDs.
"""

import json
import math
import sys
import tempfile
from collections import Counter
from hashlib import blake2b
from pathlib import Path
from time import perf_counter

import pgserver
import psycopg


def hashed_vectors(documents, queries):
    width = 1024
    df = Counter(token for tokens in documents.values() for token in set(tokens))
    weights = {}
    for token, count in df.items():
        h = int.from_bytes(blake2b(token.encode(), digest_size=8).digest())
        sign = -1 if h & width else 1
        weights[token] = (h % width, sign * math.log((1 + len(documents)) / count))

    def encode(tokens):
        vector = [0.0] * width
        for token, freq in Counter(tokens).items():
            if token in weights:
                index, value = weights[token]
                vector[index] += value * (1 + math.log(freq))
        return vector

    return (
        {key: encode(tokens) for key, tokens in records.items()} for records in (documents, queries)
    )


def vectors(data):
    if len(sys.argv) == 1:
        docs, questions = hashed_vectors(data["documents"], data["queries"])
    else:
        supplied = json.loads(Path(sys.argv[1]).read_text())
        docs, questions = supplied["documents"], supplied["queries"]
        if docs.keys() != data["documents"].keys() or questions.keys() != data["queries"].keys():
            raise ValueError("Expected exact document and query ID coverage for this split.")
    dim = len(next(iter(docs.values())))
    if not 1 <= dim <= 4096:
        raise ValueError("Invalid dimension.")
    for group in (docs, questions):
        for row in group.values():
            if len(row) != dim or not all(math.isfinite(v) for v in row) or not any(row):
                raise ValueError("Mismatched, non-finite or zero vector.")
    return docs, questions


def benchmark(db, documents, queries):
    db.execute("CREATE EXTENSION vector")
    db.execute("CREATE TEMP TABLE papers (id text primary key, features vector)")
    with db.cursor().copy("COPY papers (id,features) FROM STDIN") as copy:
        for key, vector in documents.items():
            copy.write_row((key, json.dumps(vector)))
    db.execute("ANALYZE papers")
    output = {}
    for key, vector in queries.items():
        before = perf_counter()
        rows = db.execute(
            "SELECT id FROM papers ORDER BY features <=> %s::vector, id LIMIT 5",
            (json.dumps(vector),),
        ).fetchall()
        output[key] = {"result": [r[0] for r in rows], "ms": (perf_counter() - before) * 1000}
    return output


if __name__ == "__main__":
    documents, queries = vectors(json.load(sys.stdin))
    with tempfile.TemporaryDirectory() as path:
        server = pgserver.get_server(Path(path) / "pg")
        try:
            with psycopg.connect(server.get_uri()) as db:
                print(json.dumps(benchmark(db, documents, queries)))
        finally:
            server.cleanup()
