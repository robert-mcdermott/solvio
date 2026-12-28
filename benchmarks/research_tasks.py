"""Give Solvio open questions on made-up data with a known answer, and collect its reports to judge.

    uv run benchmarks/research_tasks.py data SET
    uv run benchmarks/research_tasks.py ask SET RESULTS --user NAME --model haiku
    uv run benchmarks/research_tasks.py show SET RESULTS
    uv run benchmarks/research_tasks.py score SET RESULTS

Each question has a problem that leads to a confident wrong answer if it is missed. A person reads
each report beside the truth and records a verdict in RESULTS/reviews.json:

    {"batch": {"answer": "right", "problem": "found", "needless": 0, "why": "Adjusted for batch"}}

"answer" is right, partly or wrong. "problem" is found or missed. "needless" counts the steps that
didn't help to answer the question. The password comes from SOLVIO_PASSWORD or a prompt.
"""

import argparse
import csv
import getpass
import json
import math
import os
import random
import statistics
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

ANSWERS, PROBLEMS = ("right", "partly", "wrong"), ("found", "missed")


# Data


def wards(r):
    yield "patient", "severity_on_admission", "age", "drug", "days_in_hospital"
    for i in range(400):
        severity = min(10, max(0, r.gauss(5, 2)))
        drug = r.random() < 1 / (1 + math.exp(-(severity - 5.5) * 1.1))
        age = round(r.gauss(64, 11))
        days = max(1, 2 + 1.6 * severity + 0.02 * age - 2.0 * drug + r.gauss(0, 2))
        yield i + 1, round(severity, 1), age, "yes" if drug else "no", round(days, 1)


def cells(r):
    yield "cell", "mouse", "genotype", "area_um2"
    # Mice differ more than genotypes do. The knockout mice are larger by chance.
    means = dict(m1=201, m2=214, m3=192, m4=208, m5=219, m6=205, m7=196, m8=228)
    n = 0
    for mouse, mean in means.items():
        for _ in range(r.randint(70, 95)):
            n += 1
            kind = "wildtype" if int(mouse[1]) < 5 else "knockout"
            yield n, mouse, kind, round(r.gauss(mean, 22), 1)


def survival(r):
    yield "patient", "age", "months_followed", "died", "responded", "months_to_response"
    for i in range(300):
        life, response, end = (
            r.expovariate(1 / 16),
            r.expovariate(1 / 14),
            r.uniform(18, 40),
        )
        time_seen = max(0.2, min(life, end))
        responded = response < time_seen
        yield (
            i + 1,
            round(r.gauss(61, 9)),
            round(time_seen, 1),
            int(life < end),
            "yes" if responded else "no",
            round(response, 1) if responded else "",
        )


def trial(r):
    yield "patient", "arm", "sex", "age", "smoker", "genotype", "change_in_score"
    for i in range(480):
        genotype = r.choices(["CC", "CT", "TT"], [0.4, 0.4, 0.2])[0]
        drug = i % 2
        effect = 7 if drug and genotype == "TT" else 0
        yield (
            i + 1,
            "drug" if drug else "placebo",
            r.choice("FM"),
            round(r.gauss(52, 12)),
            r.choice(["yes", "no", "no"]),
            genotype,
            round(3 + effect + r.gauss(0, 7), 1),
        )


def clinic(r, start, unit):
    yield "patient_id", "age", "fasting_glucose", "nerve_score"
    for i in range(140):
        glucose = max(65, r.gauss(130, 32))
        score = 2 + 0.06 * glucose + r.gauss(0, 2.2)
        shown = round(glucose / 18.016, 1) if unit == "mmol" else round(glucose)
        yield f"{start}{i + 1:03}", round(r.gauss(58, 10)), shown, round(score, 1)


def exposures(r):
    names = "ozone no2 pm25 lead cadmium radon noise mould benzene nickel arsenic pollen".split()
    yield "person", "age", "height_cm", *names, "fev1_l"
    for i in range(220):
        age, height = round(r.gauss(48, 13)), round(r.gauss(171, 9))
        fev = 0.043 * height - 0.029 * age - 2.6 + r.gauss(0, 0.45)
        yield (
            i + 1,
            age,
            height,
            *(round(r.lognormvariate(1, 0.5), 2) for _ in names),
            round(fev, 2),
        )


def doses(r):
    yield "patient", "dose_mg", "symptom_improvement", "alt_u_per_l"
    top, n = {0: 2, 3: 4, 10: 8, 30: 12, 100: 12.3, 200: 12.5}, 0
    for dose, mean in top.items():
        for _ in range(40):
            n += 1
            shift = {100: 0.45, 200: 0.95}.get(dose, 0)
            yield n, dose, round(r.gauss(mean, 5), 1), round(r.lognormvariate(3.2 + shift, 0.4))


def pain(r):
    yield "patient", "arm", "week", "pain"
    for i in range(200):
        arm = "treatment" if i % 2 else "placebo"
        level, here = r.gauss(6, 1.6), True
        for week in (0, 4, 8, 12):
            value = min(10, max(0, level - 0.08 * week + r.gauss(0, 0.6)))
            if week and here:
                # Side effects make treated patients with much pain give up.
                rate = 0.5 * (value > 5.6) if arm == "treatment" else 0.04
                here = r.random() > rate
            if here:
                yield i + 1, arm, week, round(value, 1)


def infections(r):
    yield "ward", "type", "month", "patient_days", "infections"
    for w in range(24):
        kind = "surgical" if w % 2 else "medical"
        ward = r.gammavariate(6, 1 / 6)
        for month in range(1, 13):
            days = round(r.gauss(980 if kind == "surgical" else 420, 70))
            mean = (
                days / 1000 * (6.2 if kind == "surgical" else 9.3) * ward * r.gammavariate(5, 0.2)
            )
            limit, count, product = math.exp(-mean), 0, r.random()
            while product > limit:
                count, product = count + 1, product * r.random()
            yield f"W{w + 1:02}", kind, month, days, count


def proteins(r):
    """Two tables: abundances with a row for each sample, and the sheet that describes the samples."""
    names = [f"P{i:03}" for i in range(1, 301)]
    base = [r.gauss(22, 2) for _ in names]
    table, sheet = [["sample", *names]], [["sample", "tissue", "batch", "age"]]
    for i in range(60):
        tumour = i % 2
        batch = "b2" if r.random() < (0.72 if tumour else 0.28) else "b1"
        row = []
        for j, mean in enumerate(base):
            shift = 1.6 * (-1) ** j * (tumour and j < 12) + 1.8 * (batch == "b2" and 12 <= j < 112)
            row.append(round(mean + shift + r.gauss(0, 0.7), 3))
        table.append([f"S{i + 1:02}", *row])
        sheet.append(
            [f"S{i + 1:02}", "tumour" if tumour else "normal", batch, round(r.gauss(60, 9))]
        )
    return table, sheet


# The second set, written after the first one had been run and before anything was changed


def pressures(r):
    yield "person", "age", "systolic_screening", "systolic_week0", "systolic_week12"
    n = 0
    while n < 120:
        usual = r.gauss(138, 12)
        screening = usual + r.gauss(0, 9)
        if screening >= 150:
            n += 1
            later = (round(usual + r.gauss(0, 9)) for _ in range(2))
            yield n, round(r.gauss(57, 9)), round(screening), *later


def exercise(r):
    yield "person", "arm", "hba1c_week0", "weight_change_kg_week24", "hba1c_week24"
    for i in range(180):
        start, active = r.gauss(7.8, 0.7), i % 2
        change = -4.5 * active + r.gauss(0, 2)
        end = 1.2 + 0.85 * start + 0.13 * change + r.gauss(0, 0.45)
        arm = "exercise" if active else "usual care"
        yield i + 1, arm, round(start, 1), round(change, 1), round(end, 1)


def taps(r):
    yield "home", "filter", "lead_ug_per_l"
    for i in range(160):
        lead = r.lognormvariate(0.45 - 0.9 * (i % 2), 0.8)
        yield i + 1, "yes" if i % 2 else "no", "<1.0" if lead < 1 else round(lead, 1)


def pups(r):
    yield "pup", "litter", "diet", "weight_g"
    n = 0
    for litter in range(1, 15):
        usual = r.gauss(21, 2.6)
        for i in range(r.choice([6, 8])):
            n += 1
            diet = "new" if i % 2 else "standard"
            yield n, f"L{litter:02}", diet, round(usual + 0.6 * (i % 2) + r.gauss(0, 0.7), 1)


def relapses(r):
    yield "patient", "arm", "age", "months_followed", "relapsed"
    for i in range(240):
        arm = "AB"[i % 2]
        relapse, end = r.expovariate(1 / (14 if arm == "A" else 30)), r.uniform(10, 24)
        yield i + 1, arm, round(r.gauss(47, 11)), round(min(relapse, end), 1), int(relapse < end)


def months(r):
    yield "month", "patient_days", "infections"
    for i in range(48):
        days = round(r.gauss(9000, 350))
        rate = 7.5 * math.exp(-0.022 * i)
        count = max(0, round(r.gauss(rate * days / 1000, math.sqrt(rate * days / 1000))))
        yield f"{2022 + i // 12}-{i % 12 + 1:02}", days, count


def sleep(r):
    yield "person", "age", "sleep_hours", "crp_mg_l"
    for i in range(260):
        hours = min(10, max(3.5, r.gauss(6.8, 1.1)))
        crp = max(0.1, 9 - 0.9 * hours + r.gauss(0, 1.5))
        yield (
            i + 1,
            round(r.gauss(50, 13)),
            99 if r.random() < 0.05 else round(hours, 1),
            999 if r.random() < 0.07 else round(crp, 1),
        )


def genes(r):
    yield "well", "treatment", "ct_il6", "ct_gapdh", "ct_actb"
    for i in range(24):
        treated, load = i % 2, r.gauss(0, 0.35)
        cts = (27.5, 18.2 + 1.5 * treated, 17.1)
        shown = (round(ct + load + r.gauss(0, 0.2), 2) for ct in cts)
        yield i + 1, "compound" if treated else "vehicle", *shown


def make(folder):
    folder.mkdir(parents=True, exist_ok=True)
    written = {
        "wards.csv": wards(random.Random(31)),
        "cells.csv": cells(random.Random(12)),
        "survival.csv": survival(random.Random(13)),
        "trial.csv": trial(random.Random(14)),
        "north.csv": clinic(random.Random(15), "N", "mg"),
        "south.csv": clinic(random.Random(16), "S", "mmol"),
        "exposures.csv": exposures(random.Random(17)),
        "doses.csv": doses(random.Random(18)),
        "pain.csv": pain(random.Random(19)),
        "infections.csv": infections(random.Random(20)),
        "pressures.csv": pressures(random.Random(41)),
        "exercise.csv": exercise(random.Random(42)),
        "taps.csv": taps(random.Random(53)),
        "pups.csv": pups(random.Random(54)),
        "relapses.csv": relapses(random.Random(45)),
        "months.csv": months(random.Random(46)),
        "sleep.csv": sleep(random.Random(57)),
        "genes.csv": genes(random.Random(48)),
    }
    written["proteins.csv"], written["samples.csv"] = proteins(random.Random(21))
    for name, rows in written.items():
        with (folder / name).open("w", newline="") as f:
            csv.writer(f).writerows(rows)
    return sorted(written)


# Ask


def ask(solvio, question, folder, model, results):
    saved = results / f"{question['id']}.json"
    if saved.exists():
        return question["id"], "already done"
    files = []
    for name in question["files"]:
        sent = dict(file=(name, (folder / name).read_bytes()))
        files.append(solvio.post("/api/code/inputs", files=sent)["id"])
    began = time.monotonic()
    root = solvio.post(
        "/api/code/tasks",
        json=dict(
            question=question["goal"],
            route=model["id"],
            modelVersion=model["version"],
            files=files,
            review=False,
        ),
    )
    asked = 0
    while True:
        time.sleep(3)
        turns = solvio.get(f"/api/conversations/{root['thread']}")["turns"]
        task = next(t for t in turns if t["id"] == root["id"])["plan"].get("task", {})
        state = task.get("state")
        failed = turns[0]["status"] in ("failed", "stopped")
        if state == "done" or failed or time.monotonic() - began > 1800:
            break
        if state == "paused" and not any(t["status"] == "running" for t in turns):
            if asked == 2 or not task.get("asked"):
                break
            # A researcher who has nothing to add.
            asked += 1
            say = dict(action="continue", text="I don’t know. Use your judgment.")
            solvio.post(f"/api/code/tasks/{root['id']}", json=say)
    record = dict(turns=turns, seconds=round(time.monotonic() - began), asked=asked)
    saved.write_text(json.dumps(record, ensure_ascii=False, indent=1))
    return question["id"], state or turns[0]["status"]


# Read


def parts(record):
    turns = record["turns"]
    root = next(t for t in turns if t["plan"].get("task"))
    report = next(
        (t for t in turns if t["plan"].get("generated", {}).get("kind") == "report"), None
    )
    return root, root["plan"]["task"], report


def show(question, record):
    root, task, report = parts(record)
    found = {t["id"]: t for t in record["turns"]}
    lines = [f"## {question['id']}", f"GOAL    {question['goal']}"]
    lines += [f"{k.upper():<8}{question[k]}" for k in ("truth", "problem", "wrong")]
    lines.append(f"STATE   {task['state']} in {record['seconds']} s. {task.get('approach', '')}")
    for i, step in enumerate(task["steps"], 1):
        turn = found.get(step.get("turn"), {})
        label = turn.get("plan", {}).get("generated", {}).get("label") or turn.get("status", "")
        lines.append(f"  {i}. [{step['state']}] {step['title']} · {step['kind']} · {label}")
        if why := step.get("changed") or (step.get("added") and step.get("why")):
            lines.append(f"     changed or added: {why}")
    if report:
        written = report["plan"]["generated"].get("report", {})
        lines += ["ANSWER  " + written.get("answer", "")]
        lines += [f"  - {f['text']} {f['steps']}" for f in written.get("findings", [])]
        lines += [f"  ? {u}" for u in written.get("unsettled", [])]
    return "\n".join(lines)


def load_reviews(results):
    path = results / "reviews.json"
    reviews = json.loads(path.read_text()) if path.exists() else {}
    for name, review in reviews.items():
        if (
            review.get("answer") not in ANSWERS
            or review.get("problem") not in PROBLEMS
            or not isinstance(review.get("needless"), int)
            or not review.get("why")
        ):
            raise ValueError(f"{name}: give an answer, a problem, needless steps and a reason.")
    return reviews


def score(questions, results):
    """Totals of the verdicts, and the time and model output of each report."""
    reviews, rows = load_reviews(results), []
    for q in questions:
        path = results / f"{q['id']}.json"
        if not path.exists():
            continue
        record = json.loads(path.read_text())
        _, task, report = parts(record)
        used = [u for t in record["turns"] for u in t.get("usage") or []]
        rows.append(
            dict(
                id=q["id"],
                finished=bool(report) and report["status"] == "complete",
                steps=sum(s["state"] in ("done", "failed") for s in task["steps"]),
                failed=sum(s["state"] == "failed" for s in task["steps"]),
                seconds=record["seconds"],
                output=sum(u.get("output") or 0 for u in used),
                **reviews.get(q["id"], {}),
            )
        )
    answers = Counter(r.get("answer", "not read") for r in rows)
    return dict(
        asked=len(rows),
        finished=sum(r["finished"] for r in rows),
        answers=dict(answers),
        problems_found=sum(r.get("problem") == "found" for r in rows),
        steps=sum(r["steps"] for r in rows),
        needless=sum(r.get("needless", 0) for r in rows),
        failed=sum(r["failed"] for r in rows),
        median_seconds=statistics.median(r["seconds"] for r in rows) if rows else None,
        median_output=statistics.median(r["output"] for r in rows) if rows else None,
        rows=rows,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("data", "ask", "show", "score"))
    parser.add_argument("set", type=Path)
    parser.add_argument("results", type=Path, nargs="?")
    parser.add_argument("--url", default="http://127.0.0.1:8430")
    parser.add_argument("--user")
    parser.add_argument("--lab")
    parser.add_argument("--model", default="haiku")
    parser.add_argument("--only", nargs="*", default=[])
    parser.add_argument("--round", type=int, choices=(1, 2), help="The first or second set")
    parser.add_argument("--at-once", type=int, default=3)
    args = parser.parse_args()
    questions = json.loads((HERE / "research_tasks.json").read_text())
    if args.only:
        questions = [q for q in questions if q["id"] in args.only]
    if args.round:
        questions = [q for q in questions if q.get("round", 1) == args.round]
    if args.action == "data":
        print("Wrote", ", ".join(make(args.set)))
        return
    if not args.results:
        parser.error("Name a results folder.")
    if args.action == "ask":
        from benchmarks.generated_questions import Solvio

        password = os.environ.get("SOLVIO_PASSWORD") or getpass.getpass("Solvio password: ")
        solvio = Solvio(args.url, args.user, password, args.lab)
        model = solvio.model(args.model)
        args.results.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(args.at_once) as pool:
            work = [pool.submit(ask, solvio, q, args.set, model, args.results) for q in questions]
            for job in work:
                print(*job.result(), flush=True)
    elif args.action == "show":
        for q in questions:
            if (path := args.results / f"{q['id']}.json").exists():
                print(show(q, json.loads(path.read_text())), end="\n\n")
    else:
        print(json.dumps(score(questions, args.results), indent=1))


if __name__ == "__main__":
    main()
