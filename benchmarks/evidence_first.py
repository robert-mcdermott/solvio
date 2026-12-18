"""Paired, cloud-only evaluation of synthesis with and without study extraction."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import tarfile
from pathlib import Path

import httpx

from benchmarks import conclusions as qa
from benchmarks.relevance import fingerprint
from solvio import conclusion_check, study_findings
from solvio.catalog import routes
from solvio.providers import ProviderError, RateLimited
from solvio.sources import PUBMED, plain

FACT_URL = "https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz"
FACT_SHA = "11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be"
ROOT = qa.ROOT
SHORT = " Answer in at most 65 words."
LIMITED = RateLimited.message


def checked(name, url, digest, collect):
    path = ROOT / name
    if collect and not path.exists():
        data = httpx.get(url, timeout=60, follow_redirects=True).raise_for_status().content
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Unexpected dataset")
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Changed dataset")
    return path


def cases(collect=False):
    ROOT.mkdir(parents=True, exist_ok=True)
    data = qa.read(checked("pqal.json", qa.SOURCE, qa.SHA, collect))
    # Exclude the four earlier 6-per-class blocks. Use the next twelve per class.
    old, _ = qa.sample(data, 24)
    corpus, labels = qa.sample({k: v for k, v in data.items() if k not in old}, 12)
    corpus = {k: (q + SHORT, p, t) for k, (q, p, t) in corpus.items()}
    gold = {}
    claims, docs = scifact(collect)
    seen = set()
    ordered = sorted(claims, key=lambda r: fingerprint(["solvio-1", r["id"]]))
    for target, label in [("SUPPORT", "yes"), ("CONTRADICT", "no")]:
        count = 0
        for item in ordered:
            if excluded(item):
                continue
            if len(item["evidence"]) != 1:
                continue
            ((uid, spans),) = item["evidence"].items()
            if uid in seen or {r["label"] for r in spans} != {target}:
                continue
            doc = docs[uid]
            parts = [plain(t) for t in doc["abstract"]]
            excerpt = " ".join(parts)
            if len(excerpt) > 3500 or not all(parts):
                continue
            key = "sf" + str(item["id"])
            q = "Does this study support the following claim? " + item["claim"] + qa.REQUEST + SHORT
            source = dict(kind=PUBMED, key="SciFact " + uid, title="Study excerpt", excerpt=excerpt)
            corpus[key] = (q, [source], [])
            labels[key] = label
            gold[key] = [[parts[i] for i in span["sentences"]] for span in spans]
            seen.add(uid)
            count += 1
            if count == 12:
                break
        if count != 12:
            raise ValueError("Insufficient annotations")
    corpus = dict(sorted(corpus.items(), key=lambda row: fingerprint(["paired", row[0]])))
    return corpus, labels, gold


def scifact(collect):
    with tarfile.open(checked("scifact.tar.gz", FACT_URL, FACT_SHA, collect)) as archive:
        claims = [json.loads(line) for line in archive.extractfile("data/claims_dev.jsonl")]
        docs = {
            str(d["doc_id"]): d for d in map(json.loads, archive.extractfile("data/corpus.jsonl"))
        }
    return claims, docs


def excluded(item):
    return re.search(
        r"virus|viral|bacteri|infect|anthrax|pathogen|secretion system|spore|toxin",
        item["claim"],
        re.I,
    )


def selection_ceiling(corpus):
    """Could an oracle select a complete rationale under the deployed passage limits?"""
    from itertools import combinations

    claims, docs = scifact(False)
    used = {s[0]["key"] for _, s, _ in corpus.values()}
    counts = {"pairs": 0, "representable": 0}
    for item in claims:
        if excluded(item) or "sf" + str(item["id"]) in corpus:
            continue
        for uid, spans in item["evidence"].items():
            if "SciFact " + uid in used:
                continue
            sentences = [plain(t) for t in docs[uid]["abstract"]]
            if not all(sentences):
                continue
            gold = [[sentences[i] for i in span["sentences"]] for span in spans]
            source = dict(kind=PUBMED, excerpt=" ".join(sentences))
            papers = conclusion_check.packet("", [source])["papers"]
            counts["pairs"] += 1
            # Check every allowed subset whose text overlaps an annotated sentence.
            ids = [
                i
                for i, text in papers[1].items()
                if any(text in sent or sent in text for span in gold for sent in span)
            ]
            for refs in (list(group) for n in range(1, 4) for group in combinations(ids, n)):
                checked = study_findings.decode(papers, {"1": [None, refs, None]})
                if rationale_match(checked["papers"][0]["results"], gold):
                    counts["representable"] += 1
                    break
    return counts


async def generate(corpus, path, extract, effort, workers):
    from django.conf import settings

    from solvio.agent import synthesize

    route = routes()["default"]
    if not settings.CLOUD_ONLY or not route.cloud or not route.accepts(effort):
        raise ValueError("Use a cloud model and a supported reasoning level")
    run = dict(
        model=route.model,
        provider=route.provider,
        inputs=fingerprint(corpus),
        extract=extract,
        protocol="checked" if extract else "baseline",
        effort=effort,
    )
    if path.exists():
        saved = qa.read(path)
        if any(saved.get(k) != v for k, v in run.items()):
            raise ValueError("Choose a new output file")
        run = saved
    rows = run.setdefault("cases", {})
    pending = iter([key for key in corpus if key not in rows or rows[key].get("error") == LIMITED])

    def save():
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(run, ensure_ascii=False))
        tmp.replace(path)

    async def worker():
        for key in pending:
            turn = qa.make_turn(*corpus[key])
            turn.reasoning = effort
            result = {}
            try:
                async with asyncio.timeout(185):
                    if extract:
                        result["findings"] = await study_findings.extract(
                            turn.question, turn.sources, route, comparisons=False
                        )
                        turn.plan["studyFindings"] = result["findings"]
                    async for _ in synthesize(turn, [], route):
                        pass
                result["answer"] = turn.answer
            except (TimeoutError, ProviderError) as exc:
                result["error"] = str(exc)[:95] or "Timeout"
                result["answer"] = ""
            rows[key] = result
            save()
            print(len(rows), key, result.get("error", "ok"), flush=True)
            if result.get("error") == LIMITED:
                raise ValueError("Rate limit reached. Resume this file after the provider resets.")
            if len(rows) >= 4 and not any(r["answer"] for r in rows.values()):
                raise ValueError("No answers. Check gateway or credentials.")

    await asyncio.gather(*(worker() for _ in range(workers)))


SCORES = Path(__file__).with_name("evidence_first_scores.json")
META = ("model", "provider", "effort", "inputs")


def result_ids(case, findings):
    if not findings or not findings["papers"]:
        return None
    q, sources, _ = case
    papers = conclusion_check.packet(q, sources)["papers"]
    (row,) = findings["papers"]
    ids = {text: i for i, text in papers[1].items()}
    # Require the exact same decoded selections, including context and limitations.
    choice = [
        ids.get(row.get("context")),
        [ids[t] for t in row["results"]],
        ids.get(row.get("limitation")),
    ]
    expected = study_findings.decode(papers, {"1": choice})
    if "interpretationChecks" in row:
        study_findings.annotate(expected, papers)
    if expected != findings:
        raise ValueError("Changed study findings")
    return choice[1]


def pair(corpus, base, extract):
    if (
        base["extract"] is not False
        or extract["extract"] is not True
        or base["inputs"] != fingerprint(corpus)
        or any(base[k] != extract[k] for k in META)
        or any(run["cases"].keys() != corpus.keys() for run in (base, extract))
    ):
        raise ValueError("Expected complete paired runs with identical model, settings and inputs")
    rows = {}
    for key, case in corpus.items():
        a, b = base["cases"][key], extract["cases"][key]

        def prediction(r):
            return qa.verdict(r["answer"]) if r["answer"].strip() else "failed"

        rows[key] = dict(
            before=prediction(a),
            after=prediction(b),
            hashes=[fingerprint(r["answer"]) for r in (a, b)],
            **(
                {
                    "limited": [
                        k for k, r in (("before", a), ("after", b)) if r.get("error") == LIMITED
                    ]
                }
                if any(r.get("error") == LIMITED for r in (a, b))
                else {}
            ),
            results=result_ids(case, b.get("findings")),
        )
    return {k: base[k] for k in META} | {
        "protocol": extract.get("protocol", "initial"),
        "cases": rows,
    }


def rationale_match(selected, rationales):
    # A gold sentence may span several IDs, e.g. after abbreviations.
    text = " ".join(" ".join(selected).split())
    return any(
        span and all(" ".join(sentence.split()) in text for sentence in span) for span in rationales
    )


def disagreement(expected, predicted):
    if expected == predicted:
        return "matched"
    if expected == "maybe":
        return "definiteOnMaybe"
    if predicted == "maybe":
        return "maybeOnDefinite"
    return "reversed"


def selected_results(case, ids):
    question, sources, _ = case
    papers = conclusion_check.packet(question, sources)["papers"]
    checked = study_findings.decode(papers, {"1": [None, ids, None]})
    if checked["skipped"]:
        raise ValueError("Invalid selection")
    results = checked["papers"][0]["results"]
    if len(results) != len(ids):
        raise ValueError("Ineligible selection")
    return results


def score(corpus, labels, gold, record):
    if record["inputs"] != fingerprint(corpus) or record["cases"].keys() != corpus.keys():
        raise ValueError("Corpus mismatch")
    summary = {}
    for dataset, keys in (("PubMedQA", corpus.keys() - gold.keys()), ("SciFact", gold.keys())):
        counts = dict(
            n=len(keys),
            before=0,
            after=0,
            disagreements={
                arm: {"definiteOnMaybe": 0, "maybeOnDefinite": 0, "reversed": 0}
                for arm in ("before", "after")
            },
            paired=0,
            pairedBefore=0,
            pairedAfter=0,
            rateLimited=0,
            gained=0,
            lost=0,
            failedBefore=0,
            failedAfter=0,
            unparsedBefore=0,
            unparsedAfter=0,
            extracted=0,
            withResult=0,
        )
        if dataset == "SciFact":
            counts.update(rationale=0, correctWithRationale=0)
        for key in keys:
            row = record["cases"][key]
            for arm in ("before", "after"):
                value = row[arm]
                if value in ("failed", "unparsed"):
                    counts[value + arm.title()] += 1
                elif value not in qa.LABELS:
                    raise ValueError("Unknown prediction")
                counts[arm] += value == labels[key]
            before, after = (row[k] == labels[key] for k in ("before", "after"))
            for arm in row.get("limited", []):
                if arm not in ("before", "after") or row[arm] != "failed":
                    raise ValueError("Invalid rate limit flag")
                counts["rateLimited"] += 1
            if all(row[arm] in qa.LABELS for arm in ("before", "after")):
                for arm in ("before", "after"):
                    error = disagreement(labels[key], row[arm])
                    if error != "matched":
                        counts["disagreements"][arm][error] += 1
                counts["paired"] += 1
                counts["pairedBefore"] += before
                counts["pairedAfter"] += after
                counts["gained"] += after and not before
                counts["lost"] += before and not after
            if row["results"] is None:
                continue
            results = selected_results(corpus[key], row["results"])
            counts["extracted"] += 1
            counts["withResult"] += bool(results)
            if key in gold and rationale_match(results, gold[key]):
                counts["rationale"] += 1
                counts["correctWithRationale"] += after
        summary[dataset] = counts
    return summary


def compare_protocols(labels, initial, checked):
    """Measure changes on the same questions, holding the unassisted answers fixed."""
    if (
        any(initial[k] != checked[k] for k in META)
        or initial["cases"].keys() != checked["cases"].keys()
        or initial.get("protocol", "initial") != "initial"
        or checked["protocol"] != "checked"
    ):
        raise ValueError("Expected matching initial and revised runs")
    counts = dict(paired=0, gained=0, lost=0, changed=0, validRecovered=0, validLost=0)
    for key, a in initial["cases"].items():
        b = checked["cases"][key]
        if (a["before"], a["hashes"][0]) != (b["before"], b["hashes"][0]):
            raise ValueError("Different baseline answers")
        if a["after"] not in qa.LABELS or b["after"] not in qa.LABELS:
            continue
        counts["paired"] += 1
        counts["validRecovered"] += a["results"] is None and b["results"] is not None
        counts["validLost"] += a["results"] is not None and b["results"] is None
        if a["after"] != b["after"]:
            counts["changed"] += 1
            counts["gained"] += b["after"] == labels[key]
            counts["lost"] += a["after"] == labels[key]
    return counts


def main():
    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    django.setup()
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", type=Path)
    mode.add_argument("--pair", nargs=2, type=Path, metavar=("BASE", "EXTRACT"), action="append")
    parser.add_argument(
        "--save", type=Path, help="Save compact paired predictions without source or model text"
    )
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--extract", action="store_true")
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--effort", default="default")
    args = parser.parse_args()
    corpus, labels, gold = cases(args.collect)
    if args.live:
        asyncio.run(generate(corpus, args.live, args.extract, args.effort, args.workers))
        return
    if args.pair:
        records = [pair(corpus, qa.read(a), qa.read(b)) for a, b in args.pair]
    else:
        if args.save:
            parser.error("--save requires --pair")
        records = qa.read(SCORES)
    print("Held-out passage eligibility", selection_ceiling(corpus))
    originals = {
        tuple(r[k] for k in META): r for r in records if r.get("protocol", "initial") == "initial"
    }
    for record in records:
        protocol = record.get("protocol", "initial")
        print(record["model"], protocol, json.dumps(score(corpus, labels, gold, record), indent=2))
        if protocol == "checked" and (first := originals.get(tuple(record[k] for k in META))):
            print("Change from initial extraction", compare_protocols(labels, first, record))
    if args.save:
        with args.save.open("x") as out:
            json.dump(records, out, indent=2)
            out.write("\n")


if __name__ == "__main__":
    main()
