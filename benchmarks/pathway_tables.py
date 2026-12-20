"""Check selected printed table cells against public PMC article XML."""

import argparse
import json
import time
from collections import Counter
from pathlib import Path

import httpx

from solvio import pathway_articles, pathway_review, pathway_tables
from solvio.sources import PUBMED


def extract(case, raw, topics):
    uid = case["pmcid"]
    source = dict(kind=PUBMED, pmcid=uid, key="PMID " + case["pmid"], doi=case["doi"], title=uid)
    brief = dict(
        topics=[dict(label="Pathway · " + t) for t in topics],
        comparisons=[dict(shared=1, mixed=0, passing=[True, False]) for _ in topics],
    )
    articles = pathway_articles.parse(raw, {uid: 1}, [source], brief)
    linked = {a["pmid"]: (2, a) for a in articles}
    return Counter(
        (row["table"], row["geneSet"], row["group"], row["score"], row["fdr"])
        for topic in topics
        for row in pathway_tables.for_topic(linked, pathway_review.phrase(topic))
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--fetch", action="store_true", help="Download the public articles from NCBI"
    )
    args = parser.parse_args()
    cases = json.loads(Path(__file__).with_suffix(".json").read_text())
    failed = False
    matched = eligible = omitted = 0
    for case in cases:
        uid = case["pmcid"]
        path = args.directory / (uid[3:] + ".xml")
        if args.fetch:
            path.parent.mkdir(parents=True, exist_ok=True)
            time.sleep(0.55)
            response = httpx.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
                params=dict(db="pmc", retmode="xml", id=uid[3:]),
                timeout=30,
            )
            response.raise_for_status()
            path.write_bytes(response.content)
        raw = path.read_bytes()
        topics = list(
            dict.fromkeys(
                r[0]
                .removeprefix("HALLMARK_")
                .removeprefix("KEGG_")
                .removeprefix("REACTOME_")
                .replace("_", " ")
                for r in case["rows"]
            )
        )
        expected = Counter((case.get("table") or row[4], *row[:4]) for row in case["rows"])
        actual = extract(case, raw, topics)
        # Check absence in isolation so a full six-row allowance cannot mask a false match.
        for topic in case["absent"]:
            actual.update(extract(case, raw, [topic]))
        missed = len(case.get("unresolved", []))
        matched += (expected & actual).total()
        eligible += expected.total() + missed
        omitted += missed
        print(
            uid,
            f"{(expected & actual).total()}/{expected.total()} exact rows,",
            len(case["absent"]),
            "absent controls,",
            missed,
            "known omissions",
        )
        if actual != expected:
            failed = True
            print("Missing", expected - actual, "Unexpected", actual - expected)
    print(
        f"{matched}/{eligible} selected published rows recovered, including {omitted} known omissions in denominator"
    )
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
