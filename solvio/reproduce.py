"""Run a saved program again on the same files and compare the results. No model is called."""

import csv
import io
import math
from functools import partial
from uuid import UUID

from asgiref.sync import sync_to_async
from django.db import IntegrityError, transaction
from django.views.decorators.http import require_POST
from pydantic import BaseModel, Field, ValidationError

from . import code_runs, dataset_questions, large_files
from .access import body, error, limited
from .audit import record
from .code_chat import (
    Job,
    Outcome,
    Refused,
    accepted,
    again,
    enter,
    keeper,
    model_for,
    pinned,
    place,
    queue,
    reply,
    restore,
    used,
    writer,
)
from .code_checks import described, failed, matching, passed, untested
from .code_contract import png_size, read_result
from .large_files import PURPOSE
from .models import CodeInput, Turn

ESTIMATES = "Estimates"
COUNTS = "Rows and group sizes"
TABLES = "Tables"
FIGURES = "Figures"
OTHERS = "Other files"
IMAGE = "Analysis image"
# Processors round the last digits differently.
ROUNDING = dict(rel_tol=1e-6, abs_tol=1e-12)
# How far a number may move before the result counts as another one, as a share of its interval.
SMALL = 0.02
SHOWN = 40
KIND = "reproduce"


# Compare


def moved(a, b, scale):
    """0 for the same number, 1 for a small difference, 2 for a real one."""
    if a is None and b is None:
        return 0
    if a is None or b is None:
        return 2
    if math.isclose(a, b, **ROUNDING):
        return 0
    return 1 if abs(a - b) <= SMALL * scale else 2


def shift(a, b):
    """How far one estimate moved between the two runs, by its worst part."""
    width = a.high - a.low if a.low is not None and a.high is not None else 0
    scale = abs(width) or abs(a.value)
    parts = [(a.value, b.value), (a.low, b.low), (a.high, b.high)]
    worst = max(moved(x, y, scale) for x, y in parts)
    # A p-value near zero can change a lot in relative terms without a meaning.
    chance = moved(a.p, b.p, 1)
    if chance == 1 and abs(a.p - b.p) > max(0.005, 0.2 * max(a.p, b.p)):
        chance = 2
    test = 0
    if a.statistic and b.statistic:
        test = moved(a.statistic.value, b.statistic.value, abs(a.statistic.value))
    return max(worst, chance, min(test, 1))


def same_estimates(first, again):
    """The check of the estimates, and a row for each one."""
    wanted, rows, problems, near = first.estimates, [], [], 0
    for i, e in enumerate(wanted):
        other = matching(again.estimates, i, wanted)
        how = shift(e, other) if other else 2
        near += how == 1
        now = described(other) if other else ""
        rows.append(
            dict(
                name=e.name,
                first=described(e),
                second=now,
                **({"differs": "small difference" if how == 1 else "different"} if how else {}),
            )
        )
        if how == 2:
            problems.append(
                f"{e.name}: {described(e)} before, {now} now."
                if other
                else f"{e.name} was not reported this time."
            )
    if not wanted:
        return untested(ESTIMATES, "The original result has none."), rows, 0
    if extra := len(again.estimates) - len(wanted):
        problems += [f"{extra} more than before."] if extra > 0 else []
    if problems:
        note = f"{len(problems)} of {len(wanted)} differ." if len(problems) > 6 else ""
        return failed(ESTIMATES, problems, note), rows, near
    if near:
        note = f"{near} of {len(wanted)} moved by a small share of the interval."
        return dict(passed(ESTIMATES, note), small=True), rows, near
    return passed(ESTIMATES, f"{len(wanted)} compared."), rows, near


def same_counts(first, again):
    problems = []
    now = {r.file: r for r in again.rows}
    for r in first.rows:
        other = now.get(r.file)
        if not other or (r.read, r.used) != (other.read, other.used):
            found = f"used {other.used:,} of {other.read:,}" if other else "not reported"
            problems.append(f"{r.file}: used {r.used:,} of {r.read:,} before, {found} now.")
    before = [(g.label, g.n) for g in first.groups]
    after = [(g.label, g.n) for g in again.groups]
    if sorted(before) != sorted(after):
        found = dict(after)
        for label, n in before:
            if found.get(label) != n:
                other = f"{found[label]:,}" if label in found else "not reported"
                problems.append(f"{label}: {n:,} before, {other} now.")
        problems = problems or ["The groups differ."]
    return failed(COUNTS, problems) if problems else passed(COUNTS)


def cells(data):
    try:
        return list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    except (UnicodeDecodeError, csv.Error):
        return None


def value(cell):
    try:
        found = float(cell)
    except ValueError:
        return None
    return found if math.isfinite(found) else None


def table_shift(a, b):
    """What differs between two versions of a table: a problem, or the number of small differences."""
    one, two = cells(a), cells(b)
    if one is None or two is None:
        return "the file differs and can’t be read as a table.", 0
    if [len(r) for r in one] != [len(r) for r in two]:
        size = " and ".join(
            f"{max(len(t) - 1, 0):,} rows {when}" for t, when in ((one, "before"), (two, "now"))
        )
        return f"it has another shape, with {size}.", 0
    near = far = 0
    for x, y in zip(one, two, strict=True):
        for p, q in zip(x, y, strict=True):
            if p == q:
                continue
            m, n = value(p), value(q)
            how = 2 if m is None or n is None else moved(m, n, abs(m))
            near, far = near + (how == 1), far + (how == 2)
    total = sum(map(len, one))
    return (f"{far:,} of {total:,} entries differ." if far else ""), near


def same_files(first, again, skip=("result.json",)):
    """Checks of the files that both runs wrote, and how many tables moved a little."""
    before = {f.name: f for f in first.files if f.name not in skip}
    after = {f.name: f for f in again.files if f.name not in skip}
    checks, near = [], 0
    groups = {TABLES: [], FIGURES: [], OTHERS: []}
    for name in before:
        end = name.lower().rpartition(".")[2]
        kind = TABLES if end == "csv" else FIGURES if end in ("png", "svg", "pdf") else OTHERS
        groups[kind].append(name)
    for kind, names in groups.items():
        if not names:
            continue
        problems, redrawn, moved_a_little = [], [], []
        for name in names:
            if name not in after:
                problems.append(f"{name} was not written this time.")
            elif before[name].sha256 != after[name].sha256:
                if kind == TABLES:
                    wrong, small = table_shift(before[name].content(), after[name].content())
                    if small and not wrong:
                        moved_a_little.append(name)
                    if wrong:
                        problems.append(f"{name}: {wrong}")
                else:
                    redrawn.append(name)
        near += len(moved_a_little)
        if problems:
            checks.append(failed(kind, problems))
        elif moved_a_little:
            note = "Some entries moved by up to 2% in " + ", ".join(moved_a_little) + "."
            checks.append(dict(passed(kind, note), small=True))
        elif redrawn:
            # Software writes dates and versions into files, and fonts differ between images.
            checks.append(
                untested(
                    kind, ", ".join(redrawn) + " isn’t the same byte for byte. Compare by eye."
                )
            )
        else:
            checks.append(passed(kind, ", ".join(names)))
    return checks, near


def compare(source_run, run):
    """What the second run shows about the first one: the fields to add to the plan."""
    first, again = code_runs.result(source_run), code_runs.result(run)
    old = next(f for f in first.files if f.name == "result.json")
    original, _ = read_result(old.content())
    checks, rows, near = [], [], 0
    if again.reason != "ok":
        last = (again.stderr.strip().splitlines() or [""])[-1][:300]
        problem = code_runs.REASONS[again.reason] + (f" {last}" if last else "")
        checks.append(failed("The program finished", [problem]))
    else:
        new = next((f for f in again.files if f.name == "result.json"), None)
        result = read_result(new.content())[0] if new else None
        if not result or result.status != original.status:
            checks.append(failed(ESTIMATES, ["The program gave no result this time."]))
        else:
            found, rows, near = same_estimates(original, result)
            checks += [found, same_counts(original, result)]
        files, small = same_files(first, again)
        checks += files
        near += small
    image, now = (r.plan["worker"].get("image", "") for r in (source_run, run))
    checks.append(
        passed(IMAGE)
        if image and image == now
        else untested(
            IMAGE, "It ran on another build of the image, so package versions can differ."
        )
    )
    right = not any(c["problems"] for c in checks)
    label = (
        "Not reproduced"
        if not right
        else "Reproduced, with small differences"
        if near
        else "Reproduced"
    )
    return dict(checks=checks, compared=rows[:SHOWN], passed=right, label=label)


def shown(run):
    """The files of this run, for the reader to open."""
    listed = []
    for item in code_runs.result(run).files:
        if item.name == "result.json":
            continue
        entry = dict(name=item.name, size=item.size, caption="")
        if item.name.lower().endswith(".png") and (size := png_size(item.content())):
            entry.update(kind="figure", width=size[0], height=size[1])
        else:
            entry["kind"] = "table" if item.name.lower().endswith(".csv") else "file"
        listed.append(entry)
    return listed


def write_up(plan):
    cell = lambda text: str(text).replace("|", "/")  # noqa: E731
    lines = [
        f"**{plan['label']}.** Solvio ran the saved program of “{plan['question']}” again on the same "
        "files and compared the results. No model was used."
    ]
    for c in plan["checks"]:
        state = (
            "Differs"
            if c["problems"]
            else "Not compared"
            if c.get("skipped")
            else "Small differences"
            if c.get("small")
            else "Same"
        )
        text = " ".join(c["problems"]) or c["note"]
        lines += ["", f"**{c['name']}** · {state}" + (f". {text}" if text else "")]
    if rows := plan["compared"]:
        lines += ["", "| Estimate | Before | Now |", "| --- | --- | --- |"]
        lines += [
            f"| {cell(r['name'])} | {cell(r['first'])} | {cell(r['second'] or 'Not reported')} |"
            for r in rows
        ]
    lines += ["", "This shows that the calculation can be repeated, not that its method is right."]
    return "\n".join(lines)


# Steps


def final_of(turn):
    """The run behind a finished answer, if it can be repeated."""
    plan = turn.plan.get("generated", {})
    if not plan.get("result") or not plan.get("run") or "checking" in plan:
        return None
    run = turn.code_runs.filter(pk=plan["run"]).first()
    return run if run and run.output else None


@sync_to_async
def load(turn):
    plan = turn.plan["generated"]
    source = Turn.objects.filter(pk=plan["of"], thread_id=turn.thread_id).first()
    runs = [r for r in turn.code_runs.order_by("created") if r.plan.get("purpose") != PURPOSE]
    return source and final_of(source), runs


async def advance(turn):
    """Queue the saved program once, then compare what it gave."""
    source, runs = await load(turn)
    if any(r.state in code_runs.ACTIVE for r in runs):
        return None
    if not source:
        return Outcome(fields=dict(status="failed", notice="The original analysis was removed."))
    if not runs:
        return Outcome(jobs=[Job(source.language, source.program)])
    if not runs[-1].output:
        return Outcome(fields=dict(status="failed", notice=runs[-1].note))
    return Outcome(fields=await sync_to_async(partial(close, turn, source, runs[-1]))())


def close(turn, source, run):
    plan = turn.plan["generated"]
    plan.update(compare(source, run), run=str(run.pk), outputs=shown(run), **used([run]))
    return dict(status="complete", stage=plan["label"], plan=turn.plan, answer=write_up(plan))


# Endpoint


class Again(BaseModel):
    model_config = {"extra": "forbid"}
    turn: UUID
    route: str
    reasoning: str = "default"
    modelVersion: str = Field(pattern=r"^[a-f0-9]{64}$")
    thread: UUID
    project: UUID | None = None
    # Set after the researcher attached the files again.
    attached: bool = False


def from_library(request, lab, file):
    """Bring back a library file by the version that the analysis read, or by the same contents."""
    item = again(request, lab, file)
    if item and item.profile.get("mounted") and not file.get("mounted"):
        # A worker turns the Parquet file into the same table again.
        return pinned(item, file["name"]) if file.get("converted") else None
    if not item or item.sha256 != file["sha256"]:
        return None
    return {**file, "input": str(item.pk), "version": str(item.version)}


def gather(request, lab, thread, files):
    """The same files, by their fingerprints, and those that the server no longer has."""
    files = restore(thread, files)
    held = CodeInput.objects.filter(
        owner=request.user, lab=lab, sha256__in=[f["sha256"] for f in files]
    ).defer("data")
    # A reference to a large file holds no contents.
    held = held.exclude(profile__has_key="mounted")
    kept = {i.sha256: i for i in held.order_by("created")}
    found, missing = [], []
    for f in files:
        back = None
        if not f.get("mounted") and (item := kept.get(f["sha256"])):
            back = {**f, "input": str(item.pk)}
        elif f.get("version") and not f.get("source"):
            back = from_library(request, lab, f)
        (found if back else missing).append(back or f)
    return found, missing


@require_POST
def start(request):
    """Run the program behind a finished answer again."""
    if limited(request, "chat", 30):
        return error("Please wait a minute before starting another request.", 429)
    try:
        data = Again.model_validate(body(request))
    except ValidationError:
        return error("Choose a finished analysis.")
    try:
        target = model_for(data)
        with transaction.atomic():
            lab = enter(request, target, data.reasoning)
            project, thread = place(request, data)
            origin = thread.turns.filter(
                pk=data.turn, project_origin=data.project, status="complete"
            ).first()
            run = origin and final_of(origin)
            if not run:
                return error("Choose a finished analysis with generated code.", 409)
            made = origin.plan["generated"]
            keep = keeper(request.user, lab)
            made_again = dataset_questions.renewed(request, lab, made, keep)
            files, missing = gather(request, lab, thread, made_again)
            if any(f.get("source") for f in missing):
                return error(
                    "The renamed copy of your file was removed after a day. Run the method on the "
                    "file again instead.",
                    409,
                )
            if gone := [f["original"] for f in missing if f.get("mounted")]:
                return error(
                    f"{' and '.join(gone)} is no longer in Files. Restore it or upload it again there, "
                    "then try again.",
                    409,
                )
            large = large_files.mounts(files)
            workers = code_runs.available(request.user, lab)
            if large and (why := large_files.refused(workers, large)):
                return error(why, 409)
            if missing:
                names = ", ".join(f["original"] for f in missing)
                if data.attached:
                    return error(
                        f"That isn’t the same file as {names}. Its contents changed since the "
                        "analysis, so the result can’t be reproduced from it.",
                        409,
                    )
                return reply(
                    missing=[
                        dict(name=f["original"], size=f["size"], sha256=f["sha256"])
                        for f in missing
                    ]
                )
            question = " ".join(origin.question.split())
            plan = dict(
                version=1,
                kind=KIND,
                of=str(origin.pk),
                question=question[:200] + ("…" if len(question) > 200 else ""),
                language=run.language,
                writer=writer(origin),
                files=files,
                requirements=[],
                attempts=[],
                check=False,
            )
            turn = queue(
                request,
                lab,
                target,
                data,
                "Reproduce this result",
                plan,
                project,
                thread,
                model=False,
            )
            record(lab, request.user, "Analysis run again", run=str(turn.pk), source=str(origin.pk))
    except IntegrityError:
        return error("A response is already in progress. Reload the chat in a moment.", 409)
    except Refused as exc:
        return exc.response
    return accepted(turn)
