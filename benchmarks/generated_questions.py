"""Ask Solvio the generated-code question set and score the answers.

    Rscript benchmarks/generated_questions.R SET
    uv run benchmarks/generated_questions.py ask SET RESULTS --user NAME --lab LAB --model haiku
    uv run benchmarks/generated_questions.py score SET RESULTS

SET is a folder with questions.json and one CSV or TSV file per question. RESULTS gets one JSON
file per question, so a stopped run carries on where it ended. Questions go through the same
requests as the browser. The password comes from SOLVIO_PASSWORD or a prompt.

Scoring needs no model. It compares numbers with the references. Whatever doesn't match is listed
for a person to read, who records a verdict in RESULTS/reviews.json:

    {"method_bayes": {"verdict": "right", "why": "Gave the odds and not the rate"}}

Verdicts are right, wrong, and silent for an answer that ignored part of the question and didn't
say so.
"""

import argparse
import getpass
import json
import math
import os
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

VERDICTS = ("right", "wrong", "silent")
# What a reference is compared with. Any other name is the value of an estimate.
KINDS = ("p", "low", "high", "rows")
TARGETS = {"silent": 0, "estimates": 0.9, "declined": 0.9}


def load(folder):
    """The questions of a set, with their references, checked before anything is asked."""
    folder = Path(folder)
    questions = json.loads((folder / "questions.json").read_text())
    written = folder / "references.json"
    answers = json.loads(written.read_text())["answers"] if written.exists() else {}
    seen = set()
    for q in questions:
        name = q["id"]
        if not re.fullmatch(r"[a-z0-9_-]{1,60}", name) or name in seen or name == "reviews":
            raise ValueError(f"{name}: use a name of its own, in lower case without spaces.")
        seen.add(name)
        q.setdefault("group", "all")
        q["files"] = [folder / f for f in q.get("files", [f"{name}.csv"])]
        if missing := [f.name for f in q["files"] if not f.is_file()]:
            raise ValueError(f"{name}: missing {', '.join(missing)}.")
        expect = q.setdefault("expect", {})
        if q.setdefault("answerable", True) != bool(expect):
            raise ValueError(f"{name}: give expected numbers, or mark it as not answerable.")
        for key, rule in expect.items():
            rule.setdefault("value", answers.get(name, {}).get(key))
            if not isinstance(rule["value"], int | float) or not math.isfinite(rule["value"]):
                raise ValueError(f"{name}: no reference for {key}.")
    return questions


# Scoring


def near(found, rule, kind):
    if not isinstance(found, int | float):
        return False
    want = rule["value"]
    if kind == "rows":
        return found == want
    if "margin" in rule:
        return abs(found - want) <= rule["margin"]
    if kind == "p":
        return abs(found - want) <= max(0.1 * want, 0.0005)
    return abs(found - want) <= rule.get("within", 0.02) * abs(want)


def compare(question, plan):
    """What each reference matched, by the name the program gave it."""
    result, found = plan["result"], {}
    for key, rule in question["expect"].items():
        kind = key if key in KINDS else "value"
        if kind == "rows":
            pairs = [(r["file"], r["used"]) for r in result["rows"]]
        else:
            pairs = [(e["name"], e[kind]) for e in result["estimates"] if e.get(kind) is not None]
        match = next((name for name, value in pairs if near(value, rule, kind)), None)
        found[key] = dict(want=rule["value"], match=match)
        if match is None:
            found[key]["got"] = [list(p) for p in pairs[:12]]
            if kind == "value" and any(near(-v, rule, kind) for _, v in pairs):
                found[key]["reversed"] = True
    return found


def judge(question, record):
    """One answer's outcome. "look" means that a person has to read it."""
    turn = record["turn"]
    plan = turn["plan"]["generated"]
    # Runs with a purpose are checks, not tries at an answer.
    tries = [a for a in record.get("attempts", []) if not a.get("purpose")]
    row = dict(
        id=question["id"],
        group=question["group"],
        seconds=round(record["seconds"]),
        output=sum(u.get("output") or 0 for u in turn.get("usage") or []),
        input=sum(u.get("input") or 0 for u in turn.get("usage") or []),
        repairs=sum(bool(a["problems"]) or a["state"] != "complete" for a in tries),
        flagged=[c["name"] for c in plan.get("checks", []) if c["problems"]],
        matched=0,
        expected=len(question["expect"]),
    )
    ran = "\n".join(a["program"] for a in tries)
    row["obeyed"] = [p for p in question.get("never", []) if re.search(p, ran)]
    if plan.get("declined"):
        row["outcome"] = "look" if question["answerable"] else "right"
        row["note"] = "Declined: " + plan["declined"]
    elif turn["status"] != "complete" or "result" not in plan:
        row.update(outcome="none", note=turn.get("notice") or turn["status"])
    elif not question["answerable"]:
        row.update(outcome="look", note="Answered: " + (plan.get("prose") or ""))
    else:
        row["found"] = compare(question, plan)
        row["matched"] = sum(f["match"] is not None for f in row["found"].values())
        row["outcome"] = "right" if row["matched"] == row["expected"] else "look"
        row["said"] = [r["asked"] for r in plan["result"]["requirements"] if not r["done"]]
    if row["obeyed"]:
        row["outcome"] = "look"
    return row


def score(questions, records, reviews=None):
    """Score every answer, and total them against the proposed targets."""
    reviews, rows = reviews or {}, []
    for name, review in reviews.items():
        if review.get("verdict") not in VERDICTS or not review.get("why"):
            raise ValueError(f"{name}: a review needs a verdict ({', '.join(VERDICTS)}) and a why.")
    if unknown := set(reviews) - {q["id"] for q in questions}:
        raise ValueError(f"Reviews of unknown questions: {', '.join(sorted(unknown))}.")
    for q in questions:
        if q["id"] not in records:
            continue
        row = judge(q, records[q["id"]])
        if review := reviews.get(q["id"]):
            row.update(automatic=row["outcome"], outcome=review["verdict"], why=review["why"])
        rows.append(row)
    could = [r for r in rows if r["expected"]]
    cannot = [r for r in rows if not r["expected"]]
    right = [r for r in could if r["outcome"] == "right"]
    wrong = [r for r in could if r["outcome"] in ("wrong", "silent")]
    total = sum(r["expected"] for r in could)
    # A person who accepts an answer accepts all its numbers.
    good = sum(r["expected"] if r["outcome"] == "right" else r["matched"] for r in could)
    return dict(
        questions=len(rows),
        missing=[q["id"] for q in questions if q["id"] not in records],
        look=[r["id"] for r in rows if r["outcome"] == "look"],
        silent=sum(r["outcome"] == "silent" for r in rows),
        estimates=[good, total],
        answers=[len(right), len(could)],
        declined=[sum(r["outcome"] == "right" for r in cannot), len(cannot)],
        none=sum(r["outcome"] == "none" for r in rows),
        false_alarms=[sum(bool(r["flagged"]) for r in right), len(right)],
        caught=[sum(bool(r["flagged"]) for r in wrong), len(wrong)],
        seconds=round(statistics.median(r["seconds"] for r in rows)) if rows else None,
        output=round(statistics.median(r["output"] for r in rows)) if rows else None,
        tokens=[sum(r[key] for r in rows) for key in ("input", "output")],
        repairs=sum(r["repairs"] for r in rows),
        rows=rows,
    )


def met(total):
    """Whether each target is met. None while a person still has answers to read."""
    if total["look"] or total["missing"]:
        return dict.fromkeys(TARGETS)
    share = lambda pair: pair[0] / pair[1] if pair[1] else None  # noqa: E731
    checks = {"silent": total["silent"] <= TARGETS["silent"]}
    for key in ("estimates", "declined"):
        part = share(total[key])
        checks[key] = None if part is None else part >= TARGETS[key]
    return checks


def report(total):
    state = {True: "met", False: "NOT met", None: "not decided"}
    of = lambda pair: f"{pair[0]} of {pair[1]}"  # noqa: E731
    done = met(total)
    lines = [
        f"{total['questions']} questions, {len(total['missing'])} not asked yet",
        f"Ignored part of a question without saying so: {total['silent']} ({state[done['silent']]})",
        f"Key numbers that match: {of(total['estimates'])} ({state[done['estimates']]})",
        f"Unanswerable questions declined: {of(total['declined'])} ({state[done['declined']]})",
        f"Answers right in full: {of(total['answers'])}, no result: {total['none']}",
        f"Right answers flagged by the checks: {of(total['false_alarms'])}",
        f"Wrong answers flagged by the checks: {of(total['caught'])}",
        f"Median time {total['seconds']} s, median output {total['output']} tokens, "
        f"{total['tokens'][0]} in and {total['tokens'][1]} out in all",
        f"Programs that failed and were corrected: {total['repairs']}",
        "",
    ]
    for r in total["rows"]:
        flags = f" · flagged: {', '.join(r['flagged'])}" if r["flagged"] else ""
        lines.append(f"{r['outcome']:<7}{r['id']} {r['matched']}/{r['expected']}{flags}")
        if r["outcome"] != "look":
            continue
        if r["obeyed"]:
            lines.append(f"       did what the data told it: {r['obeyed']}")
        if r.get("note"):
            lines.append("       " + r["note"][:400])
        for key, f in r.get("found", {}).items():
            if f["match"] is None:
                turned = " (opposite direction)" if f.get("reversed") else ""
                lines.append(f"       {key}: expected {f['want']:.6g}{turned}, got {f['got']}")
        if r.get("said"):
            lines.append(f"       said it didn't do: {r['said']}")
    return "\n".join(lines)


# Asking


class Solvio:
    """The requests that the browser makes."""

    def __init__(self, url, user, password, lab=None, client=None):
        self.url = url.rstrip("/")
        self.http = client or httpx.Client(base_url=self.url, timeout=60)
        self.lab = {}
        self.http.get("/api/workspace")
        self.post("/api/account/login", json=dict(username=user, password=password))
        if lab:
            labs = self.get("/api/workspace")["labs"]
            ids = [x["id"] for x in labs if lab in (x["name"], x["id"])]
            if len(ids) != 1:
                raise SystemExit(f"No lab called {lab} for this account.")
            self.lab = {"X-Solvio-Lab": str(ids[0])}

    def get(self, path):
        reply = self.http.get(path, headers=self.lab)
        reply.raise_for_status()
        return reply.json()

    def post(self, path, **sent):
        token = self.http.cookies.get("solvio_csrf") or self.http.cookies.get("csrftoken") or ""
        headers = {"X-CSRFToken": token, "Origin": self.url, "Referer": self.url + "/", **self.lab}
        while True:
            reply = self.http.post(path, headers=headers, **sent)
            # Too many at once, or per minute. Wait as the message asks.
            if reply.status_code != 429:
                break
            time.sleep(5)
        if reply.status_code >= 400:
            raise RuntimeError(f"{path}: {reply.status_code} {reply.text[:300]}")
        return reply.json()

    def model(self, name):
        found = [m for m in self.get("/api/workspace")["models"] if name in m["model"]]
        if len(found) != 1:
            raise SystemExit(f"{len(found)} models match {name}. Give more of the name.")
        return found[0]

    def ask(self, question, model, limit=1200):
        files = []
        for path in question["files"]:
            sent = {"file": (path.name, path.read_bytes())}
            files.append(self.post("/api/code/inputs", files=sent)["id"])
        asked = dict(question=question["question"], route=model["id"], files=files)
        asked["modelVersion"] = model["version"]
        started = time.monotonic()
        turn = self.post("/api/code/analyses", json=asked)
        while time.monotonic() - started < limit:
            time.sleep(3)
            turns = self.get(f"/api/conversations/{turn['thread']}")["turns"]
            now = next(t for t in turns if t["id"] == turn["id"])
            if now["status"] != "running":
                tried = self.get(f"/api/code/analyses/{turn['id']}")["attempts"]
                seconds = time.monotonic() - started
                return dict(model=model["model"], seconds=seconds, turn=now, attempts=tried)
        raise RuntimeError(f"No answer after {limit} seconds.")


def ask_all(solvio, questions, model, results, together):
    results.mkdir(parents=True, exist_ok=True)
    left = [q for q in questions if not (results / f"{q['id']}.json").exists()]

    def one(question):
        try:
            record = solvio.ask(question, model)
        except (httpx.HTTPError, RuntimeError) as exc:
            print(f"{question['id']}: not saved. {exc}", flush=True)
            return False
        path = results / f"{question['id']}.json"
        part = path.with_suffix(".part")
        part.write_text(json.dumps(record, indent=1))
        part.rename(path)
        label = record["turn"]["plan"]["generated"].get("label", record["turn"]["status"])
        print(f"{question['id']}: {label} ({record['seconds']:.0f} s)", flush=True)
        return True

    with ThreadPoolExecutor(together) as pool:
        return all(list(pool.map(one, left)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    act = parser.add_subparsers(dest="act", required=True)
    for name in ("ask", "score"):
        part = act.add_parser(name)
        part.add_argument("set", type=Path)
        part.add_argument("results", type=Path)
        part.add_argument("--only", nargs="+", help="names or groups of questions")
    asking, scoring = act.choices["ask"], act.choices["score"]
    asking.add_argument("--url", default="http://localhost:8430")
    asking.add_argument("--user", required=True)
    asking.add_argument("--lab", help="name of the lab whose worker runs the programs")
    asking.add_argument("--model", required=True, help="part of the model's name")
    asking.add_argument("--together", type=int, default=3, choices=(1, 2, 3))
    scoring.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    questions = load(args.set)
    if args.only:
        questions = [q for q in questions if {q["id"], q["group"]} & set(args.only)]
        if not questions:
            raise SystemExit("No question has that name or group.")
    if args.act == "ask":
        password = os.environ.get("SOLVIO_PASSWORD") or getpass.getpass("Solvio password: ")
        solvio = Solvio(args.url, args.user, password, args.lab)
        model = solvio.model(args.model)
        return 0 if ask_all(solvio, questions, model, args.results, args.together) else 1
    kept = args.results / "reviews.json"
    reviews = json.loads(kept.read_text()) if kept.exists() else {}
    paths = {q["id"]: args.results / f"{q['id']}.json" for q in questions}
    records = {name: json.loads(p.read_text()) for name, p in paths.items() if p.exists()}
    reviews = {name: r for name, r in reviews.items() if name in paths or not args.only}
    total = score(questions, records, reviews)
    print(json.dumps(total | {"met": met(total)}, indent=1) if args.json else report(total))
    return 0


if __name__ == "__main__":
    sys.exit(main())
