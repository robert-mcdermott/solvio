"""Bounded metadata extraction at ingestion. Never store sample rows."""

import csv
import json
import zlib

LIMIT = 65536


def column_names(name, stream):
    lower = name.lower()
    plain = lower.removesuffix(".gz")
    if not plain.endswith((".csv", ".tsv", ".jsonl", ".ndjson")):
        return []
    try:
        prefix = stream.read(LIMIT + 1)
        compressed = lower != plain
        if compressed:
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
            prefix = decoder.decompress(prefix, LIMIT + 1)
        line, sep, _ = prefix.partition(b"\n")
        if len(line) > LIMIT or (not sep and compressed and not decoder.eof):
            return []
        text = line.decode("utf-8-sig").rstrip("\r")
        if plain.endswith((".csv", ".tsv")):
            fields = next(
                csv.reader([text], delimiter="\t" if plain.endswith(".tsv") else ",", strict=True)
            )
        else:
            record = json.loads(text)
            fields = list(record) if isinstance(record, dict) else []
        columns = [s.strip() for s in fields]
        if (
            len(columns) > 100
            or sum(map(len, columns)) > 4096
            or any(not s.isprintable() or not 1 <= len(s) <= 120 for s in columns)
            or len({s.casefold() for s in columns}) != len(columns)
        ):
            return []
        return columns
    except (ValueError, csv.Error, zlib.error, RecursionError):
        return []
    finally:
        stream.seek(0)
