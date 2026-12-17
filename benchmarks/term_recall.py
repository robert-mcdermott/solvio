"""Paired live PubMed queries against external judgments. Unknowns stay unjudged."""

import argparse
import json

import httpx

from benchmarks import relevance, screening
from solvio import ncbi, terminology, topic_screen
from solvio.sources import PUBMED, query_for

FROZEN = screening.HERE / "term_recall.json"


def queries(spec):
    terms = spec["terms"]
    return {
        name: query_for(PUBMED, values, service=ncbi.NCBI) + " AND 1900:2016[dp]"
        for name, values in (("original", terms), ("expanded", terminology.expand(terms)))
    }


def collect(specs):
    output = {}
    with httpx.Client(timeout=40) as client:
        for name, spec in specs.items():
            output[name] = {}
            for method, query in queries(spec).items():
                result = relevance.request(
                    client,
                    "esearch",
                    term=query,
                    retmax=topic_screen.LIMIT,
                    sort="relevance",
                    retmode="json",
                ).json()["esearchresult"]
                ids = result["idlist"]
                if "errorlist" in result or len(ids) != min(
                    topic_screen.LIMIT, int(result["count"])
                ):
                    raise ValueError(f"Incomplete PubMed result for {name} {method}")
                output[name][method] = dict(query=query, ids=ids, count=int(result["count"]))
                print(name, method, result["count"], flush=True)
    return output


def compare(spec, results, advanced, final):
    if advanced.keys() != final.keys():
        raise ValueError("Judgment sets differ")
    table = {}
    for name, query in queries(spec).items():
        result = results[name]
        ids = set(result["ids"])
        if (
            result["query"] != query
            or len(ids) != len(result["ids"])
            or len(ids) != min(result["count"], topic_screen.LIMIT)
        ):
            raise ValueError("Invalid result set")
        known = ids & advanced.keys()
        table[name] = [
            len(ids),
            len(known),
            sum(advanced[k] for k in known),
            sum(final[k] for k in known),
        ]
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    specs = json.loads(screening.POOLS.read_text())
    labels = [
        relevance.judgments((relevance.ROOT / file).read_bytes(), sha, topics=specs)
        for file, sha in [("qrels", relevance.SHA), ("fulltext", relevance.FINAL_SHA)]
    ]
    if args.live:
        results = collect(specs)
        (screening.FOLDER / "term_recall.json").write_text(json.dumps(results, indent=2) + "\n")
    else:
        results = json.loads(FROZEN.read_text())
    totals = {}
    for key, spec in specs.items():
        rows = compare(spec, results[key], *(label[key] for label in labels))
        for name, values in rows.items():
            totals[name] = [a + b for a, b in zip(totals.get(name, [0] * 4), values, strict=True)]
        print(key, rows)
    print("Total [retrieved, judged, advanced, included]", totals)


if __name__ == "__main__":
    main()
