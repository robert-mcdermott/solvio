"""Opt-in public retrieval and offline replay against CLEF TAR 2017 abstract judgments."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import httpx

from solvio import ncbi, topic_screen
from solvio.evidence import publication
from solvio.sources import PUBMED, TOOLS, query_for

QRELS = (
    "https://raw.githubusercontent.com/CLEF-TAR/tar/"
    "dbc13d02bb3e2f8ebc90e62ff47f5eb591e5ca20/2017-TAR/testing/qrels/qrel_abs_test.txt"
)
SHA = "00ab98d18905ccb6b36daf2a6d275750953dcc94fdfe1e59a4223b5f807ab7e9"
FINAL_SHA = "cfe6a968968e3199a43b7974a29ad887a891c00113146414bdfb572fb5ba59f9"
# Fixed from topic titles before scoring. No terms derived from judged documents.
TOPICS = {
    "CD007431": ["physical examination", "lumbar radiculopathy"],
    "CD008803": ["glaucoma", "optic nerve imaging"],
    "CD009519": ["PET CT", "mediastinal lymph nodes", "lung cancer"],
    "CD009925": ["second trimester", "Down syndrome", "serum"],
    "CD010023": ["scaphoid fracture", "MRI"],
    "CD010633": ["dopamine transporter", "Lewy bodies"],
    "CD010775": ["Montreal Cognitive Assessment", "dementia"],
    "CD012019": ["endometriosis", "urinary biomarkers"],
}
# Kept separate from the exploratory comparisons above.
HOLDOUT = {
    "CD008760": ["capsule endoscopy", "esophageal varices"],
    "CD008081": ["optical coherence tomography", "diabetic macular edema"],
    "CD009786": ["laparoscopy", "ovarian cancer", "resectability"],
    "CD010542": ["transient elastography", "alcoholic liver disease"],
    "CD010860": ["Mini Cog", "dementia"],
    "CD010772": ["IQCODE", "dementia"],
}
ROOT = Path("output/relevance")
MANIFEST = Path(__file__).with_name("relevance_pools.json")
BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"


def judgments(raw, expected=SHA, *, topics=None):
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Unexpected CLEF TAR file")
    labels = {key: {} for key in (TOPICS | HOLDOUT if topics is None else topics)}
    for line in raw.decode().splitlines():
        topic, _, uid, value = line.split()
        if topic in labels:
            if value not in ("0", "1") or labels[topic].setdefault(uid, int(value)) != int(value):
                raise ValueError(f"Invalid judgment for {topic} {uid}")
    return labels


def request(client, action, **params):
    time.sleep(0.55)
    r = client.get(BASE + action + ".fcgi", params={"db": "pubmed", **params})
    return r.raise_for_status()


def collect(client, terms, judged):
    query = query_for(PUBMED, terms, service=ncbi.NCBI) + " AND 1900:2016[dp]"
    result = request(client, "esearch", term=query, sort="relevance", retmax=9999, retmode="json")
    ids = result.json()["esearchresult"]["idlist"]
    chosen = [uid for uid in ids if uid in judged][: topic_screen.LIMIT]
    return fetch(client, chosen)


def fetch(client, chosen):
    if not chosen:
        return []
    xml = request(client, "efetch", id=",".join(chosen), retmode="xml").content
    return ncbi.articles(xml, chosen, strict=True)


def fingerprint(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def score(rows, terms, labels):
    ids = [r["pmid"] for r in rows]
    if len(set(ids)) != len(ids) or len(ids) > topic_screen.LIMIT or set(ids) - labels.keys():
        raise ValueError("Expected distinct judged PMIDs")
    records = [s for row in rows if (s := publication(row)) and s["excerpt"]]
    _, ranked = topic_screen.rank(records, terms)
    order = [r["key"].removeprefix("PMID ") for r in records]
    selected = [r["pmid"] for r in ranked]
    if not order or set(order) != set(selected):
        raise ValueError("No comparable pool")
    # Join judgments only after ranking. Neither method sees the labels.
    limit = TOOLS[PUBMED].limit
    eligible = {uid for uid in order if labels[uid]}
    result = {"candidates": len(order), "advanced": len(eligible), "slots": min(limit, len(order))}
    # Experimental comparator only. Give both rankings equal weight.
    hybrid = sorted(
        selected, key=lambda uid: -(1 / (11 + order.index(uid)) + 1 / (11 + selected.index(uid)))
    )
    for name, ranking in (("provider", order), ("solvio", selected), ("hybrid", hybrid)):
        result[name] = len(eligible.intersection(ranking[:limit]))
    for cutoff in (12, 24):
        result[f"solvio{cutoff}"] = len(eligible.intersection(selected[:cutoff]))
    return result, {
        "ranked": selected,
        "ordered": order,
        "promoted": [uid for uid in selected[:limit] if uid not in order[:limit]],
        "missed": [uid for uid in order if uid in eligible and uid not in selected[:limit]],
        "falseMatches": [uid for uid in selected[:limit] if uid not in eligible],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", action="store_true", help="Fetch missing public inputs")
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Use a separate cache of fresh PubMed searches instead of the fixed PMID lists",
    )
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text())
    folder = ROOT / "fresh" if args.fresh else ROOT
    folder.mkdir(parents=True, exist_ok=True)
    labels, included = {}, {}
    for file, url, checksum, target in (
        ("qrels", QRELS, SHA, labels),
        ("fulltext", QRELS.replace("_abs_", "_content_"), FINAL_SHA, included),
    ):
        path = ROOT / file
        if args.collect and not path.exists():
            raw = httpx.get(url, timeout=60).raise_for_status().content
            judgments(raw, checksum)
            path.write_bytes(raw)
        target.update(judgments(path.read_bytes(), checksum))
    scores, audit = {}, {}
    with httpx.Client(timeout=40) as client:
        for topic, terms in (HOLDOUT if args.holdout else TOPICS).items():
            path = folder / (topic + ".json")
            if args.collect and not path.exists():
                rows = (
                    collect(client, terms, set(labels[topic]))
                    if args.fresh
                    else fetch(client, manifest[topic]["ids"])
                )
                path.write_text(json.dumps({"terms": terms, "rows": rows}))
            data = json.loads(path.read_text())
            if data["terms"] != terms:
                raise ValueError("Stale query")
            if not args.fresh and fingerprint(data["rows"]) != manifest[topic]["sha256"]:
                raise ValueError(
                    f"{topic} metadata or order changed. Use --fresh --collect for a new comparison."
                )
            scores[topic], audit[topic] = score(data["rows"], terms, labels[topic])
            final = {uid for uid in audit[topic]["ordered"] if included[topic][uid]}
            if any(not labels[topic][uid] for uid in final):
                raise ValueError("Inconsistent screening judgments")
            cap = TOOLS[PUBMED].limit
            scores[topic].update(
                included=len(final),
                providerIncluded=len(final.intersection(audit[topic]["ordered"][:cap])),
                solvioIncluded=len(final.intersection(audit[topic]["ranked"][:cap])),
            )
            print(topic, scores[topic], flush=True)
    print("Total", {k: sum(s[k] for s in scores.values()) for k in scores[topic]})
    (folder / ("holdout.json" if args.holdout else "audit.json")).write_text(
        json.dumps(audit, indent=2)
    )


if __name__ == "__main__":
    main()
