"""What a research report shows: how sure the answer is, its figures, who was analysed and how.

The text, Word and PDF versions are made from one list of blocks, so they always say the same.
"""

import math
import re
import tomllib
from functools import cache
from pathlib import Path

from . import dataset_fit, paper_values, several_tests
from .code_chat import PYTHON_PACKAGES, R_PACKAGES, python_packages, versions
from .code_checks import listed
from .code_contract import number

LEVELS = ("low", "moderate", "high")
MOST_FIGURES = 2
MOST_ESTIMATES = 8
# Groups listed for each step. An analysis by subgroup can have dozens.
MOST_GROUPS = 20
DOUBTFUL = (
    "A second reading by the model found that these sentences may give a result the wrong way round. "
    "Compare them with the numbers in the steps."
)
# How a report relates to an earlier answer of the same project.
FITS = dict(agrees="Agrees", differs="Differs", adds="Adds to it")
ABOUT_THESE_DATA = "This is about these data. It doesn’t say whether other studies agree."


def numbered(task):
    """Steps by the number that people and models use for them. Skipped steps have none."""
    return {i: s for i, s in enumerate((s for s in task["steps"] if s["state"] != "skipped"), 1)}


def standing(step):
    """How a step came about and how it ended, in a few words."""
    origin = "added" if step.get("added") else "changed" if step.get("changed") else "planned"
    return origin, step.get("outcome") or dict(skipped="Skipped").get(step["state"], "Not run")


def cited(steps):
    return ("step " if len(steps) == 1 else "steps ") + listed(list(map(str, steps)), 9)


def generated(turn):
    return turn.plan.get("generated") or {}


# How sure


def certainty(said, why, report, allowance, absent, plans):
    """The writer's own judgement, lowered where Solvio knows a reason. `plans` holds each step's."""
    if said not in LEVELS or not report["answer"]:
        return None
    main = [r for r in (allowance or {}).get("rows", ()) if r["main"]]
    behind = {n for r in main or report["findings"] for n in r["steps"]} & set(plans)
    reasons = []
    if failed := sorted(n for n in behind if plans[n].get("passed") is False):
        reasons.append(("low", f"Checks of {cited(failed)} failed."))
    effects = [r["result"] for r in main if r["result"] != "none"]
    for kind, text in (
        ("lost", "A main result doesn’t hold up after allowing for the number of tests."),
        ("split", "Two analyses of a main question disagree."),
    ):
        if kind in effects:
            reasons.append(("low" if set(effects) <= {"lost", "split"} else "moderate", text))
    if report.get("study", {}).get("effect", {}).get("lost_main"):
        reasons.append(
            (
                "moderate",
                "The main result doesn’t hold up once the questions of earlier chats are counted.",
            )
        )
    if report.get("doubts"):
        reasons.append(("low", "A sentence may give a result the wrong way round."))
    if warned := sorted(
        n for n in behind if any(c.get("warning") for c in plans[n].get("checks", ()))
    ):
        reasons.append(("moderate", f"There is a warning on {cited(warned)}."))
    if names := [a["name"] for a in absent]:
        reasons.append(("moderate", "The files don’t hold " + listed(names, 9) + "."))
    level = min([said, *(r[0] for r in reasons)], key=LEVELS.index)
    lowered = [text for most, text in reasons if LEVELS.index(most) < LEVELS.index(said)]
    return dict(level=level, why=why, **({"lowered": lowered} if lowered else {}))


# Figures


def figures_of(turn):
    return [o for o in generated(turn).get("outputs") or () if o["kind"] == "figure"]


def chosen_figures(picks, sources):
    """The figures that the writer picked, and what was wrong with the others."""
    kept, problems = [], []
    for pick in picks:
        turn = sources.get(pick.step)
        found = (
            next((o for o in figures_of(turn) if o["name"] == pick.file), None) if turn else None
        )
        if not found:
            problems.append(f"Step {pick.step} has no figure {pick.file}.")
        elif not any(f["step"] == pick.step and f["name"] == pick.file for f in kept):
            keys = ("name", "caption", "width", "height")
            kept.append(dict(step=pick.step, turn=str(turn.pk), **{k: found[k] for k in keys}))
    return kept[:MOST_FIGURES], problems


# Ratios of different kinds can't share an axis.
RATIO = re.compile(r"(?i)\b(odds|hazard|risk|rate|prevalence|incidence)s? ratio|\b(OR|HR|RR|IRR)\b")
SHORT = dict(OR="odds", HR="hazard", RR="risk", IRR="rate")


def scale(e):
    """What an estimate is measured on. Only estimates with the same scale share a chart."""
    null = e.get("null")
    kind = ""
    if null == 1:
        named = RATIO.search(e.get("measure") or e["name"])
        kind = (
            named and (SHORT.get((named[2] or "").upper()) or (named[1] or "").lower()) or "ratio"
        )
    return (null if null in (0, 1) else None, kind, e.get("unit") or "")


def can_draw(e):
    low, value, high = e.get("low"), e["value"], e.get("high")
    if low is None or high is None or not low <= value <= high:
        return False
    return e.get("null") != 1 or low > 0


def chosen_estimates(picks, sources):
    """Estimates for a chart that Solvio draws. They must share a scale and come from sound steps."""
    rows, problems, failed = [], [], set()
    for pick in picks:
        turn = sources.get(pick.step)
        result = (generated(turn).get("result") if turn else None) or {}
        same = [e for e in result.get("estimates", ()) if e["name"] == pick.estimate]
        if len({e["value"] for e in same}) != 1:
            problems.append(f"Step {pick.step} has no single estimate named “{pick.estimate}”.")
        elif not can_draw(same[0]):
            problems.append(f"“{pick.estimate}” has no interval to draw.")
        elif generated(turn).get("passed") is False:
            failed.add(pick.step)
        elif not any(r["step"] == pick.step and r["name"] == pick.estimate for r in rows):
            keys = ("name", "value", "low", "high", "level", "null", "unit")
            rows.append(dict(step=pick.step, **{k: same[0][k] for k in keys if k in same[0]}))
    scales = [scale(r) for r in rows]
    if len(set(scales)) > 1:
        most = max(scales, key=scales.count)
        rows = [r for r, s in zip(rows, scales, strict=True) if s == most]
        problems.append("The estimates in the chart are on different scales.")
    if len(rows) < 2:
        return None, problems
    chart = dict(rows=rows[:MOST_ESTIMATES], **({"failed": sorted(failed)} if failed else {}))
    return dict(chart, caption=chart_caption(chart)), problems


def percent(level):
    return level * 100 if level <= 1 else level


def with_interval(r):
    """An estimate as text, with two digits of the width of its interval.

    A limit close to the line of no effect gets more digits, so that it doesn't seem to lie on it.
    """
    numbers = [r["value"], r["low"], r["high"]]
    half, null = (r["high"] - r["low"]) / 2, r.get("null")
    places = min(max(1 - math.floor(math.log10(half)), 0), 6) if half > 0 else 2
    while places < 6 and any(n != null == round(n, places) for n in numbers):
        places += 1
    value, low, high = (f"{n:,.{places}f}" for n in numbers)
    return f"{value} ({low} to {high})"


def chart_caption(chart):
    rows = chart["rows"]
    levels = {percent(r["level"]) for r in rows if r.get("level")}
    line = f"{number(levels.pop())}% interval" if len(levels) == 1 else "interval"
    null, kind, unit = scale(rows[0])
    text = f"Main estimates. Each line is the {line}"
    if null is not None:
        text += f", and the dashed line at {null:g} means no {'effect' if null else 'difference'}"
    text += "."
    if null == 1:
        text += " The axis is logarithmic."
    if failed := chart.get("failed"):
        text += f" Estimates from {cited(failed)} are left out because checks failed."
    return text


# Who was analysed, and how


@cache
def version():
    data = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    return data["project"]["version"]


IMPORTED = {"scikit-learn": "sklearn", "biopython": "Bio", "umap-learn": "umap"}


def packages_in(program, language):
    """The installed packages that a program loads, with their versions."""
    if language == "r":
        known = dict(re.findall(r"([\w.]+) (\d[\w.-]*\d)", R_PACKAGES))
        found = re.findall(r"\b([\w.]+)::|(?:library|require)\(\W*([\w.]+)", program)
        loads = {name for pair in found for name in pair}
        return [f"R {known['R']}", *(f"{n} {v}" for n, v in known.items() if n in loads)]
    loads = {m[1] for m in re.finditer(r"(?m)^\s*(?:import|from)\s+(\w+)", program)}
    used = [
        v for n, v in zip(PYTHON_PACKAGES, versions(), strict=False) if IMPORTED.get(n, n) in loads
    ]
    return [python_packages().split(",")[0], *used]


def sources_of(n, turn):
    """The papers and records that the answer of a search cites."""
    named = {
        int(i)
        for m in re.finditer(r"\[([\d,\s–-]+)\]", turn.answer)
        for i in re.findall(r"\d+", m[1])
    }
    return [
        dict(step=n, title=s.get("title", ""), url=s.get("url", ""))
        for i, s in enumerate(turn.sources, 1)
        if i in named
    ]


def record(task, turns, programs):
    """The rows, groups and method of every finished analysis, and one paragraph on how it was run.

    All of it comes from the runs and none from the writer of the report.
    """
    steps, tools, writers, methods, seconds, searches, sources = [], [], [], [], [], [], []
    taken = []
    searched = {s["turn"]: n for n, s in numbered(task).items() if s.get("turn")}
    for n, step in numbered(task).items():
        turn = turns.get(step.get("turn"))
        if step["state"] != "done" or not turn:
            continue
        plan = generated(turn)
        if not (result := plan.get("result")):
            searches.append(n)
            sources += sources_of(n, turn)
            continue
        steps.append(
            dict(
                step=n,
                title=step["title"],
                method=result.get("method", ""),
                assumes=result.get("assumptions", [])[:6],
                rows=[
                    dict(file=r["file"], read=r["read"], used=r["used"], excluded=r["excluded"])
                    for r in result["rows"]
                ],
                groups=[dict(label=g["label"], n=g["n"]) for g in result.get("groups", ())],
            )
        )
        taken += [
            dict(v, step=n, found=searched.get(v["turn"])) for v in plan.get("paper_values", ())
        ]
        language, program = programs.get(plan.get("run"), ("", ""))
        if language:
            tools += packages_in(program, language)
        if "method" in plan:
            methods.append(n)
        elif turn.model not in writers:
            writers.append(turn.model)
        if plan.get("second", {}) and plan["second"].get("rows"):
            seconds.append(n)
    if not steps:
        return dict(steps=[], summary="", sources=sources)
    count = len(steps)
    text = [f"Solvio {version()} ran {'one analysis' if count == 1 else f'{count} analyses'}."]
    if writers:
        text.append(f"{listed(writers, 9)} wrote the programs.")
    if methods:
        text.append(f"{cited(methods).capitalize()} used a saved method.")
    if tools:
        text.append("Software: " + ", ".join(dict.fromkeys(tools)) + ".")
    if seconds:
        text.append(
            f"For {cited(seconds)}, a second program was written without seeing the first, and the "
            "results were compared."
        )
    if searches:
        text.append(f"{cited(searches).capitalize()} searched public databases.")
    return dict(
        steps=steps,
        summary=" ".join(text),
        sources=sources,
        **({"values": taken} if taken else {}),
    )


# One list of blocks for every version


def data_text(found):
    """What the files show and don't hold, one sentence each."""
    return [
        *(f"{f['file']}: {f['text']}" for f in found.get("look") or ()),
        *(f"Not in the files: {a['name']}. {a['why']}".rstrip() for a in found.get("absent") or ()),
    ]


def basis(finding):
    """The steps behind a finding and the places in papers that it names."""
    places = [f"{p['by']}, {p['where']}" for p in finding.get("passages", ())]
    return "; ".join([cited(finding["steps"]), *places])


def left_out(row):
    return "; ".join(f"{e['n']:,} {e['reason'].rstrip('.')}" for e in row["excluded"]) or "None"


def blocks(report, task, planner, writer):
    """The parts of a report in reading order.

    ("p", text, bold words before it), ("h", text), ("list", items), ("image", figure) or
    ("table", header, rows, relative widths).
    """
    yield (
        "p",
        f"{planner} planned the steps and "
        + (f"{writer} " if writer != planner else "")
        + "wrote this summary. No person has reviewed it.",
        "Research report.",
    )
    if again := report.get("repeat"):
        yield "p", again["text"], f"{again['label']}."
    yield (
        "p",
        report["answer"]
        or "The summary quoted numbers that no step reported, so it was left out. See the findings.",
        "",
    )
    if sure := report.get("certainty"):
        parts = [sure["why"]]
        if sure.get("lowered"):
            parts.append("Solvio lowered this: " + " ".join(sure["lowered"]))
        parts.append(ABOUT_THESE_DATA)
        yield "p", " ".join(filter(None, parts)), f"Certainty: {sure['level']}."
    if doubts := report.get("doubts"):
        yield "h", "Check the direction"
        yield "p", DOUBTFUL, ""
        yield "list", [f"“{d['text']}” {d['why']}" for d in doubts]
    for figure in shown_figures(report):
        yield "image", figure
    if again:
        yield "h", "The first result and the new one"
        yield repeat_table(again)
    if report["findings"]:
        yield "h", "Findings"
        yield "list", [f"{f['text']} ({basis(f)})" for f in report["findings"]]
    if report["unsettled"]:
        yield "h", "Not settled"
        yield "list", report["unsettled"]
    if earlier := report.get("earlier"):
        yield "h", "Compared with earlier answers"
        yield "list", [f"{FITS[e['fit']]}. {e['text']} (“{e['asked']}”)" for e in earlier]
    if public := report.get("studies"):
        yield "h", "Public studies to check this in"
        yield "p", PUBLIC, ""
        yield "list", [f"{dataset_fit.line(s)} (Step {s['step']})" for s in public]
    if known := data_text(report):
        yield "h", "Check in the data"
        yield "list", known
    if again:
        yield from repeat_plan(again)
    done = report.get("record") or dict(steps=[], summary="")
    if values := done.get("values"):
        yield "h", "Values from papers"
        used = [f" (Used in step {v['step']}.)" for v in values]
        lines = paper_values.lines(values)
        yield "list", [line + use for line, use in zip(lines, used, strict=True)]
    if samples := report.get("samples"):
        yield "h", samples["title"]
        yield "list", samples["lines"]
    if done["steps"]:
        yield "h", "What was analysed"
        rows = []
        for s in done["steps"]:
            for i, r in enumerate(s["rows"]):
                groups = "; ".join(f"{g['label']}: {g['n']:,}" for g in s["groups"][:MOST_GROUPS])
                if more := len(s["groups"]) - MOST_GROUPS:
                    groups += f"; and {more} more" if more > 0 else ""
                name = str(s["step"]) + (f" · {r['file']}" if len(s["rows"]) > 1 else "")
                used = f"{r['used']:,} of {r['read']:,}"
                rows.append([name, used, left_out(r), groups if not i else ""])
        yield "table", ["Step", "Rows used", "Left out", "Groups"], rows, [12, 16, 27, 45]
        yield "h", "Methods"
        yield "p", done["summary"], ""
        for s in done["steps"]:
            assumes = "; ".join(a.strip().rstrip(".;") for a in s["assumes"])
            assumes = f" Assumptions: {assumes}." if assumes else ""
            yield (
                "p",
                (s["method"] + assumes).strip(),
                f"Step {s['step']}. {s['title']}" + "." * (s["title"][-1:] not in ".?!"),
            )
    if found := done.get("sources"):
        yield "h", "Sources"
        yield "list", [f"{s['title'].rstrip('.')}. {s['url']} (step {s['step']})" for s in found]
    if allowance := report.get("allowance"):
        yield "h", "Allowing for the number of tests"
        yield "p", several_tests.summary(allowance), ""
        header, rows, left = several_tests.table_of(allowance)
        yield "table", header, rows, [46, 9, 13, 14, 18]
        if left:
            yield "p", left, ""
    elif report["tests"] > 1:
        yield (
            "p",
            f"These steps report {number(report['tests'])} p-values, which are not adjusted for one "
            "another. Treat steps that were added or changed after seeing results as exploratory.",
            "",
        )
    if text := report.get("study", {}).get("text"):
        yield "h", "Across this project"
        yield "p", text, ""
    yield "h", "Everything that was run"
    rows = [[f"{n}. {s['title']}", *standing(s)] for n, s in numbered(task).items()]
    rows += [
        [s["title"], standing(s)[0], f"Skipped. {s['why']}"]
        for s in task["steps"]
        if s["state"] == "skipped"
    ]
    yield "table", ["Step", "Origin", "Outcome"], rows, [44, 14, 42]


PUBLIC = (
    "These studies seem to have the groups that the question needs, judged from what their authors "
    "recorded in GEO. They weren’t analysed for this report, and some of their people may also be in "
    "the data used here."
)


def repeat_table(again):
    """Both results side by side."""
    rows = [
        [r["source"], ", ".join(files), f"{used:,}", r["shown"]]
        for r, files, used in zip(again["rows"], again["files"], again["used"], strict=False)
    ]
    counted = again.get("counted", "Rows") + " used"
    return "table", ["", "Files", counted, again["name"]], rows, [16, 30, 16, 38]


def repeat_plan(again):
    """How the repeat was set up before it ran."""
    yield "h", "The plan of the repeat"
    yield (
        "p",
        " ".join([f"Fixed on {again['fixed'][:16].replace('T', ' at ')} UTC.", again["rule"]]),
        "",
    )
    differs = [f"Differs from the first analysis: {d}" for d in again["differs"]]
    if notes := [*differs, *again["notes"]]:
        yield "list", notes
    rows = [[c["first"] or "Not used", c["now"], c["note"]] for c in again["columns"]]
    yield "table", ["Column at first", "Column now", "Note"], rows, [32, 32, 36]


def shown_figures(report):
    """The figures in the order of the report. Solvio's own chart comes first."""
    if chart := report.get("chart"):
        yield dict(chart=chart, caption=chart["caption"])
    for f in report.get("figures") or ():
        yield dict(f, caption=f"{(f['caption'] or f['name']).rstrip('.')}. From step {f['step']}.")


def markdown(parts, images=None):
    """The blocks as text. `images` gives the path of each figure, where there are files."""
    cell = lambda text: str(text).replace("|", "/").replace("\n", " ")  # noqa: E731
    lines, count = [], 0
    for kind, *part in parts:
        if kind == "p":
            text, bold = part
            lines += [f"**{bold}** {text}" if bold else text, ""]
        elif kind == "h":
            lines += [f"**{part[0]}**", ""]
        elif kind == "list":
            lines += [*(f"- {item}" for item in part[0]), ""]
        elif kind == "image":
            count += 1
            path = (images or {}).get(count)
            link = [f"![Figure {count}]({path})", ""] if path else []
            lines += [*link, f"**Figure {count}** · {part[0]['caption']}", ""]
        else:
            header, rows, _ = part
            for row in (header, ["---"] * len(header), *rows):
                lines.append("| " + " | ".join(map(cell, row)) + " |")
            lines.append("")
    return "\n".join(lines).rstrip()
