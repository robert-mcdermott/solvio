"""Evaluate batched screening with frozen public candidates. No stored abstract text in Git."""

import argparse
import asyncio
import json
import os
from pathlib import Path

import httpx

from benchmarks import relevance
from solvio import abstract_batches as screening
from solvio import orchestrator, topic_screen
from solvio.catalog import routes
from solvio.evidence import publication
from solvio.publications import pmid
from solvio.sources import PUBMED, TOOLS
from solvio.tool_registry import unique_object

HERE = Path(__file__).parent
FOLDER = relevance.ROOT / "screening"
POOLS = HERE / "screening_pools.json"
FROZEN = HERE / "screening_decisions.json"
ADAPTIVE = HERE / "screening_adaptive.json"
BASELINE = HERE / "screening_baseline.json"


def candidates(spec, rows, *, adaptive=False):
    if relevance.fingerprint(rows) != spec["sha256"] or [r["pmid"] for r in rows] != spec["ids"]:
        raise ValueError("Candidate pool changed")
    records = [s for row in rows if (s := publication(row)) and s["excerpt"]]
    ordered, index = topic_screen.rank(records, spec["terms"], synonyms=adaptive)
    size = topic_screen.LIMIT if adaptive else screening.LIMIT
    pool = screening.prepare(ordered, (), limit=size)
    if (
        len(records) != len(rows)
        or len(pool) != min(size, sum(not r["flagged"] for r in index))
        or len({pmid(r) for r in ordered}) != len(ordered)
    ):
        raise ValueError("Unexpected screening pool")
    return ordered, index, pool


def requests_for(spec, pool, *, baseline=False):
    for i in range(0, len(pool), screening.SIZE):
        batch = pool[i : i + screening.SIZE]
        papers = screening.documents(batch)
        payload = {"question": spec["question"], "papers": papers}
        prompt = screening.PROMPT if baseline else screening.prompt_for(spec["question"])
        yield relevance.fingerprint([prompt, payload]), prompt, payload


async def predict(inputs, output):
    from django.conf import settings

    route = routes()["default"]
    if not settings.CLOUD_ONLY or not route.cloud:
        raise ValueError("Use a verified cloud route and SOLVIO_CLOUD_ONLY=1")
    result = {"provider": route.provider, "model": route.model, "topics": {}}
    if output.exists():
        cached = json.loads(output.read_text(), object_pairs_hook=unique_object)
        if any(cached[k] != result[k] for k in ("provider", "model")):
            raise ValueError("Changed model. Choose a fresh output path.")
        result = cached
    for key, (spec, _, _, pool) in inputs.items():
        saved = result["topics"].setdefault(key, [])
        batches = []
        for i, (digest, prompt, payload) in enumerate(requests_for(spec, pool), 1):
            if i > screening.BATCHES and not screening.expansion(batches):
                break
            if len(saved) >= i:
                if saved[i - 1]["input"] != digest:
                    raise ValueError("Changed prompt or data. Choose a fresh output path.")
                batches.append(screening.checked(saved[i - 1]["choices"], payload["papers"]))
                continue
            papers = payload["papers"]
            try:
                raw = await orchestrator.ask(
                    prompt, payload, route, f"screen1_{i}", None, passages=True
                )
                checked = screening.checked(raw, papers)
                # Save only known categories and validated numeric references.
                refs = {k: raw[k] for k, v in zip(papers, checked, strict=True) if v}
            except (ValueError, RecursionError, screening.ProviderError, TimeoutError) as exc:
                if isinstance(exc.__cause__, httpx.HTTPStatusError):
                    print("Gateway status", exc.__cause__.response.status_code, flush=True)
                else:
                    print(
                        type(exc).__name__,
                        str(exc) if isinstance(exc, screening.ProviderError) else "",
                        flush=True,
                    )
                refs = {}
            batches.append(screening.checked(refs, papers))
            saved.append({"input": digest, "choices": refs})
            output.write_text(json.dumps(result, ensure_ascii=False) + "\n")
            print(key, i, len(refs), "assessed", flush=True)


def replay(spec, ordered, index, pool, saved, *, baseline=False):
    batches = []
    for digest, _, payload in requests_for(spec, pool, baseline=baseline):
        if len(batches) >= screening.BATCHES and not screening.expansion(batches):
            break
        if len(batches) >= len(saved):
            raise ValueError("Missing screening batch")
        batch = saved[len(batches)]
        if batch["input"] != digest:
            raise ValueError("Input fingerprint mismatch")
        choices = batch["choices"]
        checked = screening.checked(choices, payload["papers"])
        if len(choices) != sum(bool(r) for r in checked):
            raise ValueError("Invalid saved assessment")
        batches.append(checked)
    if len(saved) != len(batches):
        raise ValueError("Unexpected extra screening batch")
    pool = pool[: len(batches) * screening.SIZE]
    limit = TOOLS[PUBMED].limit
    index = [dict(row) for row in index]
    trace = dict(_pool=pool, _batches=batches, topicScreen=index)
    selected = screening.finish(trace, ordered[:limit], spec["question"])
    selected_ids = [pmid(r) for r in selected]
    direct = [r["pmid"] for r in index if r.get("screen", {}).get("fit") == "direct"]
    return {
        "initial": [pmid(r) for r in pool[: screening.LIMIT]],
        "pool": [pmid(r) for r in pool],
        "screened": [r["pmid"] for r in index if r.get("screen")],
        "direct": direct,
        "further_reading": [uid for uid in direct if uid not in selected_ids],
        "provider": [r["pmid"] for r in sorted(index, key=lambda row: row["rank"])[:limit]],
        "ranked": [pmid(r) for r in ordered[:limit]],
        "selected": selected_ids,
        "candidates": [pmid(r) for r in ordered],
    }


def score(sets, abstract, final):
    ids = set(sets["candidates"])
    if any(len(set(rows)) != len(rows) or not set(rows) <= ids for rows in sets.values()):
        raise ValueError("Invalid candidate identifiers")
    if not ids <= abstract.keys() & final.keys():
        raise ValueError("Missing independent judgment")
    if any(final[i] and not abstract[i] for i in ids):
        raise ValueError("Final inclusion requires abstract advancement")
    if not set(sets["direct"]) <= set(sets["screened"]) <= set(sets["pool"]):
        raise ValueError("Unknown screening decision")
    stats = {}
    for name, rows in sets.items():
        stats[name] = [len(rows), sum(abstract[i] for i in rows), sum(final[i] for i in rows)]
    audit = {}
    for name, labels in (("abstract", abstract), ("final", final)):
        positives = {i for i in ids if labels[i]}
        audit[name] = {
            reason: sorted(positives & missed)
            for reason, missed in (
                ("outside_screen", ids - set(sets["pool"])),
                ("unassessed", set(sets["pool"]) - set(sets["screened"])),
                ("not_direct", set(sets["screened"]) - set(sets["direct"])),
                ("not_selected", ids - set(sets["selected"])),
            )
        }
    return stats, audit


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--baseline", action="store_true")
    parser.add_argument("--adaptive", action="store_true")
    parser.add_argument("--decisions", type=Path)
    args = parser.parse_args()
    FOLDER.mkdir(parents=True, exist_ok=True)
    if args.adaptive and args.baseline:
        parser.error("Choose only one screening strategy")
    frozen = ADAPTIVE if args.adaptive else BASELINE if args.baseline else FROZEN
    filename = "adaptive-predictions.json" if args.adaptive else "predictions.json"
    path = args.decisions or (FOLDER / filename if args.live else frozen)
    if args.live and path.resolve() in (FROZEN.resolve(), BASELINE.resolve(), ADAPTIVE.resolve()):
        raise ValueError("Keep live results separate from the reference run")
    manifest = json.loads(POOLS.read_text())
    inputs = {}
    with httpx.Client(timeout=40) as client:
        for key, spec in manifest.items():
            file = FOLDER / (key + ".json")
            if not file.exists() and args.collect:
                rows = relevance.fetch(client, spec["ids"])
                file.write_text(json.dumps({"rows": rows, "terms": spec["terms"]}))
            inputs[key] = (
                spec,
                *candidates(spec, json.loads(file.read_text())["rows"], adaptive=args.adaptive),
            )
    if args.live:
        asyncio.run(predict(inputs, path))
    saved = json.loads(path.read_text(), object_pairs_hook=unique_object)
    if saved["topics"].keys() != manifest.keys():
        raise ValueError("Review topics changed")
    results = {
        key: replay(*data, saved["topics"][key], baseline=args.baseline)
        for key, data in inputs.items()
    }
    if args.adaptive:
        for key, (spec, ordered, index, pool) in inputs.items():
            initial = replay(
                spec,
                ordered,
                index,
                pool[: screening.LIMIT],
                saved["topics"][key][: screening.BATCHES],
            )
            results[key]["before_expansion"] = initial["selected"]
    labels = []
    for name, url, checksum in (
        ("qrels", relevance.QRELS, relevance.SHA),
        ("fulltext", relevance.QRELS.replace("_abs_", "_content_"), relevance.FINAL_SHA),
    ):
        file = relevance.ROOT / name
        if not file.exists() and args.collect:
            raw = httpx.get(url, timeout=60).raise_for_status().content
            relevance.judgments(raw, checksum, topics=manifest)
            file.write_bytes(raw)
        labels.append(relevance.judgments(file.read_bytes(), checksum, topics=manifest))
    totals = {}
    audit = {}
    for key, sets in results.items():
        stats, misses = score(sets, labels[0][key], labels[1][key])
        audit[key] = dict(sets=sets, stats=stats, misses=misses)
        for name, row in stats.items():
            totals[name] = [a + b for a, b in zip(totals.get(name, [0, 0, 0]), row, strict=True)]
        print(key, stats)
    print("Total [records, advanced, included]", totals)
    prefix = "live-" if args.live else "baseline-" if args.baseline else ""
    if args.adaptive:
        prefix += "adaptive-"
    (FOLDER / f"{prefix}audit.json").write_text(json.dumps(audit, indent=2) + "\n")


if __name__ == "__main__":
    main()
