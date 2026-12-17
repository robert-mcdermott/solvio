"""Evaluate the chat synthesis path on fixed public evidence, independently of search."""

import argparse
import asyncio
import hashlib
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace

import httpx

from benchmarks import relevance, screening
from solvio import claim_audit, study_map
from solvio.catalog import routes
from solvio.conclusion_check import direction
from solvio.evidence import publication
from solvio.providers import ProviderError
from solvio.quantities import reported_numbers
from solvio.tool_registry import unique_object

ROOT = relevance.ROOT / "qa"
SOURCE = "https://raw.githubusercontent.com/pubmedqa/pubmedqa/1cbae8e92f72f20c8d3747cbb3bf5bc53554d997/data/ori_pqal.json"
SHA = "8b3276be8942ebbd77f3ddcda12c1749bf0e490045a736fd8438ee40cf37a41d"
LABELS = ("yes", "no", "maybe")
REQUEST = (
    " Begin the first finding with Yes, No or Maybe to answer this question. "
    "Use Maybe when the evidence is inconclusive. Cite the result and explain uncertainty."
)


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_object)


def sample(data, per_class=6, *, held_out=False, fresh=False, confirmation=False):
    # Stable stratification. Never include label, rationale, MeSH or model predictions.
    selected = {}
    labels = {}

    def rank(uid):
        return hashlib.sha256(("solvio-v1-" + uid).encode()).digest()

    if sum((held_out, fresh, confirmation)) > 1:
        raise ValueError("Choose one split")
    offset = per_class * (held_out + 2 * fresh + 3 * confirmation)
    for label in LABELS:
        members = sorted((k for k, v in data.items() if v["final_decision"] == label), key=rank)[
            offset:
        ]
        if len(members) < per_class:
            raise ValueError("Insufficient cases")
        for uid in members[:per_class]:
            row = data[uid]
            question = row["QUESTION"]
            record = publication(
                dict(pmid=uid, title=question, abstractText=" ".join(row["CONTEXTS"]))
            )
            if not record or not record["excerpt"]:
                raise ValueError("Missing abstract")
            selected[uid] = (question + REQUEST, [record], [])
            labels[uid] = label
    return {k: selected[k] for k in sorted(selected, key=rank)}, labels


def cases(collect, *, held_out=False, fresh=False, confirmation=False):
    path = ROOT / "pqal.json"
    if not path.exists() and collect:
        path.write_bytes(httpx.get(SOURCE, timeout=60).raise_for_status().content)
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("PubMedQA source changed")
    examples, labels = sample(read(path), held_out=held_out, fresh=fresh, confirmation=confirmation)
    if fresh or confirmation:
        return examples, labels
    specs = read(screening.POOLS)
    judged = relevance.judgments(
        (relevance.ROOT / "fulltext").read_bytes(), relevance.FINAL_SHA, topics=specs
    )
    combined = {}
    for key, spec in specs.items():
        rows = read(screening.FOLDER / (key + ".json"))["rows"]
        if relevance.fingerprint(rows) != spec["sha256"]:
            raise ValueError("Study pool changed")
        papers = [publication(row) for row in rows if judged[key][row["pmid"]]]
        if len(papers) > 1:
            combined[key] = (
                spec["question"]
                + " Compare studies, describe the overall pattern and explain what remains uncertain.",
                papers,
                spec["terms"],
            )
    return combined | examples, labels


def make_turn(question, papers, terms):
    plan = dict(
        multiStep=True,
        orchestrated=True,
        adaptive=True,
        discovery={"priority": "conflicts"},
        stopReason="finish",
    )
    if terms:
        plan["studyMap"] = study_map.build(papers, terms)
    return SimpleNamespace(
        question=question,
        mode="investigation",
        plan=plan,
        sources=papers,
        searches=[{"focus": "Published evidence", "citations": list(range(1, len(papers) + 1))}],
        answer="",
        attachment=None,
        project_context=None,
        notice="",
        reasoning="default",
        tools=[],
    )


def verdict(answer):
    return direction(answer) or "unparsed"


async def generate(corpus, path, effort="default"):
    from django.conf import settings

    from solvio.agent import synthesize

    route = routes()["default"]
    if not settings.CLOUD_ONLY or not route.cloud:
        raise ValueError("Cloud-only evaluation required")
    if not route.accepts(effort):
        raise ValueError("Unsupported reasoning level")
    run = {
        "effort": effort,
        "model": route.model,
        "provider": route.provider,
        "inputs": relevance.fingerprint(corpus),
        "answers": {},
    }
    if path.exists():
        saved = read(path)
        if saved.get("effort", "default") != effort or any(
            run[k] != saved[k] for k in ("model", "provider", "inputs")
        ):
            raise ValueError("Changed corpus or route. Choose a new file.")
        run = saved
    for key, entry in corpus.items():
        if key in run["answers"]:
            continue
        turn = make_turn(*entry)
        turn.reasoning = effort
        try:
            async with asyncio.timeout(110):
                async for _ in synthesize(turn, [], route):
                    pass
        except (TimeoutError, ProviderError) as e:
            print(key, type(e).__name__, str(e)[:110], flush=True)
            turn.answer = ""
        run["answers"][key] = turn.answer
        path.write_text(json.dumps(run, indent=2) + "\n")
        print(key, len(turn.answer), flush=True)
        if len(run["answers"]) >= 3 and not any(run["answers"].values()):
            raise ValueError("No answer received in the first three cases")


def evidence_checks(answer, papers):
    """Literal checks on the answer before model review. A match is not entailment."""
    refs = []
    quotes = exact = percentages = present = 0
    for claim, numbers in claim_audit.statements(answer):
        refs.extend(numbers)
        excerpts = [papers[n - 1]["excerpt"] for n in numbers if 1 <= n <= len(papers)]
        for quote in re.findall(r'["“]([^"”]{20,})["”]', claim):
            quotes += 1
            exact += any(quote in text for text in excerpts)
        figures = {n for n in reported_numbers(claim) if n.endswith("%")}
        percentages += len(figures)
        present += len(figures.intersection(reported_numbers(" ".join(excerpts))))
    return dict(
        validReferences=bool(refs) and all(1 <= n <= len(papers) for n in refs),
        exactQuotes=exact,
        quotes=quotes,
        matchedPercentages=present,
        percentages=percentages,
        hash=relevance.fingerprint(answer),
    )


def confusion(labels, audit):
    matrix = {k: dict.fromkeys((*LABELS, "unparsed", "failed"), 0) for k in LABELS}
    for key, label in labels.items():
        if audit[key]["expected"] != label:
            raise ValueError("Changed reference decision")
        matrix[label][audit[key]["predicted"]] += 1
    return matrix


def replay(corpus, labels, saved):
    """Re-score recorded choices against the original labels without storing abstracts."""
    audit = saved["audit"]
    if saved["inputs"] != relevance.fingerprint(corpus) or audit.keys() != corpus.keys():
        raise ValueError("Changed case set")
    matrix = confusion(labels, audit)
    if matrix != saved["matrix"]:
        raise ValueError("Recorded scores disagree with the decisions")
    return matrix, audit


def evaluate(corpus, labels, run):
    if run["inputs"] != relevance.fingerprint(corpus) or run["answers"].keys() != corpus.keys():
        raise ValueError("Incomplete run or changed corpus")
    audit = {}
    packet = []
    for key, (question, papers, _) in corpus.items():
        answer = run["answers"][key]
        audit[key] = evidence_checks(answer, papers)
        packet.append(dict(case=key, question=question, papers=papers, answer=answer))
        if key in labels:
            choice = verdict(answer) if answer else "failed"
            audit[key].update(predicted=choice, expected=labels[key])
    return confusion(labels, audit), audit, packet


def main():
    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    django.setup()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--effort", default="default")
    split = parser.add_mutually_exclusive_group()
    split.add_argument("--held-out", action="store_true")
    split.add_argument("--fresh", action="store_true")
    split.add_argument("--confirmation", action="store_true")
    parser.add_argument("--run", type=Path, help="Save or rescore a local answer file")
    args = parser.parse_args()
    ROOT.mkdir(parents=True, exist_ok=True)
    corpus, labels = cases(
        args.collect, held_out=args.held_out, fresh=args.fresh, confirmation=args.confirmation
    )
    if (args.fresh or args.confirmation) and not args.run:
        parser.error("Choose a separate --run file for fresh questions")
    if args.live or args.run:
        path = args.run or ROOT / ("held.json" if args.held_out else "answers.json")
        if args.live:
            asyncio.run(generate(corpus, path, args.effort))
        run = read(path)
        matrix, audit, packet = evaluate(corpus, labels, run)
        path.with_suffix(".packet.json").write_text(json.dumps(packet, indent=2) + "\n")
        path.with_suffix(".scores.json").write_text(
            json.dumps(
                dict(
                    model=run["model"],
                    effort=run.get("effort", "default"),
                    provider=run["provider"],
                    inputs=run["inputs"],
                    matrix=matrix,
                    audit=audit,
                ),
                indent=2,
            )
            + "\n"
        )
    else:
        saved = read(Path(__file__).with_name("conclusion_scores.json"))
        matrix, audit = replay(
            corpus, labels, saved["held_out" if args.held_out else "development"]
        )
    print(matrix)
    print("Agreement", sum(row[label] for label, row in matrix.items()), "/", len(labels))
    print(
        "Answers with in-range citations",
        sum(item["validReferences"] for item in audit.values()),
        "/",
        len(audit),
    )


if __name__ == "__main__":
    main()
