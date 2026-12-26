"""Bounded clinical scans and stage inputs. No participant identifier leaves the scan."""

import json
import uuid
from dataclasses import dataclass
from pathlib import Path

from deploy.worker import clinical

from . import endpoint_scan
from .compute_backend import PolicyError
from .visit_contract import digest

PROGRAM = Path(clinical.__file__).read_text()
RULE = digest(PROGRAM)
WIDTHS = {"binary": (2, 3, 4), "survival": (2, 3), "longitudinal": (3,)}


def finish_subject(state):
    current = state.pop("subject", None)
    if not current:
        return
    state["participants"] += 1
    if current["n"] < 2:
        return
    slopes = (
        current["xy"] / current["xx"],
        (current["y1"] - current["y0"]) / (current["t1"] - current["t0"]),
    )
    if current["n"] >= 3:
        state["threeVisits"] += 1
    for row, value in zip(state["rows"], slopes, strict=True):
        n, mean, m2 = row
        delta = value - mean
        mean += delta / (n + 1)
        row[:] = [n + 1, mean, m2 + delta * (value - mean)]


def visit(state, row):
    y, t, pid = row
    if pid is None or not pid.is_integer() or t is None:
        raise PolicyError("Each visit needs a numeric integer participant ID and a time.")
    prev = state.get("subject")
    if prev and (pid < prev["id"] or (pid == prev["id"] and t <= prev["time"])):
        raise PolicyError("Sort by numeric participant ID then time. Use one record per visit.")
    if not prev or pid != prev["id"]:
        finish_subject(state)
        state["subject"] = dict(id=pid, n=0, xx=0.0, xy=0.0, t=0.0, y=0.0)
    s = state["subject"]
    s["time"] = t
    if y is None:
        return
    if s["n"] == 0:
        s.update(t0=t, y0=y)
    s.update(t1=t, y1=y)
    s["n"] += 1
    # Use the first observed visit as origin so large calendar offsets do
    # not erase short time differences or small changes in the outcome.
    t -= s["t0"]
    y -= s["y0"]
    delta = t - s["t"]
    s["t"] += delta / s["n"]
    s["y"] += (y - s["y"]) / s["n"]
    s["xx"] += delta * (t - s["t"])
    s["xy"] += delta * (y - s["y"])


def scan(kind, previous, batch, done):
    state = json.loads(previous[0]) if previous else dict(total=0, complete=0, rows=[])
    state["total"] += len(batch)
    if kind == "longitudinal":
        if not state["rows"]:
            state.update(participants=0, threeVisits=0, rows=[[0, 0.0, 0.0], [0, 0.0, 0.0]])
        for row in batch:
            visit(state, row)
            state["complete"] += int(row[0] is not None)
        if done:
            finish_subject(state)
            if state["rows"][0][0] < 30:
                raise PolicyError("Need 30 participants with two or more observed visits.")
        return state
    binary = kind == "binary"
    width = 2 if binary else 4
    table = {tuple(r[:-width]): r[-width:] for r in state["rows"]}
    for row in batch:
        if any(v not in (0.0, 1.0, None) for v in (row[:2] if binary else row[1:])):
            raise PolicyError("Use 0 and 1 for the outcome or event and the group indicator.")
        if not binary and row[0] is not None and row[0] < 0:
            raise PolicyError("Survival times must be nonnegative.")
        if None in row:
            continue
        state["complete"] += 1
        key = tuple(row[1:]) if binary else (row[0],)
        counts = table.setdefault(key, [0] * width)
        if len(table) > clinical.LIMIT:
            raise PolicyError(
                "More than 4,096 distinct times or predictor combinations. No rounding or sampling applied."
            )
        j = 0 if binary or len(row) == 2 else int(row[2]) * 2
        counts[j] += 1
        counts[j + 1] += int(row[0 if binary else 1])
    state["rows"] = [[*k, *table[k]] for k in sorted(table)]
    if done and not state["complete"]:
        raise PolicyError("No complete observations.")
    if done:
        if binary:
            totals = [sum(r[-2] for r in state["rows"] if r[0] == arm) for arm in (0, 1)]
        else:
            totals = [
                sum(r[j] for r in state["rows"]) for j in ((1, 3) if len(batch[0]) == 3 else (1,))
            ]
        if min(totals) < 20:
            raise PolicyError("Need 20 complete observations per group in each file.")
    return state


def groups(run):
    return [json.loads(group[0]) for group in run.inputs]


def steps(info):
    if info.get("endpoints"):
        return endpoint_scan.run_order(info) + ([(2, "0:confirm")] if info.get("confirm") else [])
    return [
        (i, s)
        for i in range(len(info["counts"]))
        for s in clinical.stages(info["kind"], len(info["roles"]))
    ]


@dataclass(frozen=True)
class Stage:
    key: str
    profile: str
    table: str
    stage: str
    rows: list
    model: bool = False
    trajectory: bool = False

    def images(self, config):
        return authorized_images(config, self.model, self.trajectory)


def authorized_images(config, model, trajectory):
    if trajectory:
        return config.trajectory_images
    return config.model_images if model else config.stream_images


def job(run):
    info = run.plan["stream"]
    i, stage = steps(info)[len(info["verified"])]
    source = run.source if i == 0 else run.comparison_source
    state = json.loads(run.inputs[i][0])
    model = bool(info.get("endpoints"))
    data, op = endpoint_scan.unpack(state, stage) if model else (state, stage)
    return Stage(
        uuid.uuid5(run.id, f"clinical/{i}/{stage}").hex,
        run.plan["environment"]["profile"],
        source.sha256,
        op,
        data["rows"],
        model,
        info["kind"] in endpoint_scan.TRAJECTORIES,
    )


def destination(lab, sources, pinned, *, kind=None):
    from django.conf import settings

    if settings.WORKER_CONFIG and pinned != "stream":
        from .worker_pool import Pool, load

        config = load(settings.WORKER_CONFIG)
        images = authorized_images(
            config, kind in endpoint_scan.KINDS, kind in endpoint_scan.TRAJECTORIES
        )
        if (
            config.lab == str(lab.pk)
            and images
            and all(s.sha256 in config.public_sources for s in sources)
        ):
            pool = Pool(config)
            if pinned == "solvio" or pool.available().filter(image__in=images).exists():
                return pool.environment()
    if pinned == "solvio":
        raise PolicyError(
            "The approved worker configuration changed. Review this investigation again."
        )
    return dict(backend="stream")


def lock_digest(plan, protocol):
    # Bind the decision to both file contents, ordered column roles and the analysis code.
    key = [
        plan["source"],
        plan["comparison"]["source"],
        plan["stream"]["endpoints"],
        plan["stream"]["rule"],
        protocol,
    ]
    return digest(json.dumps(key, sort_keys=True, allow_nan=False))


def advance(run, change, seal):
    """One durable, verified stage per turn, including when working without a pool."""
    plan = run.plan
    info = plan["stream"]
    order = steps(info)
    i, stage = order[len(info["verified"])]
    state = json.loads(run.inputs[i][0])
    receipt = dict(cohort=i, stage=stage)
    output = None
    review = info.get("study") and stage.split(":")[1] in endpoint_scan.study.STAGES
    if i == 2 and info.get("confirm"):
        info["report"] = endpoint_scan.transfer.report(
            groups(run), info["endpoints"], saved=True, locked=info["protocol"]
        )
        receipt["result"] = digest(
            json.dumps(info["report"]["confirmation"], sort_keys=True, allow_nan=False)
        )
        info["verified"].append(receipt)
        seal(run)
        run.save(update_fields=["plan"])
        return change(run, "complete", "Third cohort evaluated against the registered protocol.")
    if plan["environment"]["backend"] == "solvio" and not review:
        from .compute_backend import reviewed_backend

        pool = reviewed_backend(plan["lab"], plan["environment"])
        if pool.name != "solvio" or pool.environment() != plan["environment"]:
            raise PolicyError("Restore the reviewed Solvio pool to continue.")
        task = job(run)
        if not run.dispatched:
            if not pool.reserve(run, task):
                return change(run, "waiting", f"Waiting for an eligible Solvio agent for {stage}.")
            return change(run, "running", f"Reserved a Solvio agent for {stage}.")
        result = pool.collect(run, task)
        status = result["state"]
        if status in ("offline", "unassigned", "running"):
            if plan.get("cancel_requested"):
                return change(run, "cancelling", "Waiting for cancellation confirmation.")
            return change(
                run, "waiting" if status != "running" else "running", f"Agent {status} for {stage}."
            )
        plan.pop("worker", None)
        plan.pop("remote_run", None)
        run.dispatched = None
        run.save(update_fields=["plan", "dispatched"])
        if status == "missing":
            return change(run, "unknown", "Worker status unknown. No second job was submitted.")
        if status == "cancelled" or plan.get("cancel_requested"):
            return change(run, "cancelled", "Cancelled before publishing the stage.")
        if status != "completed":
            return change(
                run,
                "failed",
                "The clinical worker failed. Check input coverage and the approved image.",
            )
        output = result["output"]
        receipt.update(key=task.key, usage=result["usage"])
    try:
        model = bool(info.get("endpoints"))
        data, op = endpoint_scan.unpack(state, stage) if model else (state, stage)
        program = (
            endpoint_scan.trajectory
            if info["kind"] in endpoint_scan.TRAJECTORIES
            else endpoint_scan.models
            if model
            else clinical
        )
        expected = (
            endpoint_scan.study.execute(op, data) if review else program.execute(op, data["rows"])
        )
    except (ArithmeticError, ValueError) as exc:
        return change(run, "failed", "Clinical stage unavailable. " + str(exc))
    if "key" in receipt and not clinical.matches(output, expected):
        return change(
            run, "failed", "Agent result disagreed with coordinator replay. Report withheld."
        )
    data.setdefault("outputs", {})[op] = expected
    receipt.update(result=digest(json.dumps(expected, sort_keys=True, allow_nan=False)))
    info["verified"].append(receipt)
    run.inputs[i] = [json.dumps(state, allow_nan=False, separators=(",", ":"))]
    done = len(info["verified"]) == len(order)
    if info.get("confirm") and len(info["verified"]) == len(order) - 1:
        discovery = [json.loads(g[0]) for g in run.inputs[:2]]
        result = endpoint_scan.study.report(discovery, info["endpoints"], saved=True)
        info["protocol"] = endpoint_scan.transfer.choose(result, discovery[1]["endpoints"][0])
        if "warning" in info["protocol"]:
            return change(
                run,
                "failed",
                "No stable source model to confirm. The third file was not opened. "
                + info["protocol"]["warning"][:140],
            )
        receipt["protocol"] = lock_digest(plan, info["protocol"])
        if info.get("expectedLock") and receipt["protocol"] != info["expectedLock"]:
            return change(
                run,
                "failed",
                "The earlier decision could not be reproduced. The third file was not opened.",
            )
        seal(run)
        run.save(update_fields=["plan", "inputs"])
        return change(run, "running", "Correction decision locked before opening the third cohort.")
    if done and model:
        if info.get("study"):
            program = endpoint_scan.transfer if info.get("calibrate") else endpoint_scan.study
        info["report"] = program.report(groups(run), info["endpoints"], saved=True)
        if info.get("calibrate"):
            info["decision"] = lock_digest(plan, info["report"]["proposal"])
    elif done:
        data = groups(run)
        outputs = [g.pop("outputs") for g in data]
        info["report"] = clinical.report(data, info["roles"], info["kind"], outputs)
    seal(run)
    run.save(update_fields=["plan", "inputs"])
    change(
        run,
        "complete" if done else "running",
        f"Verified {len(info['verified'])} of {len(order)} stages. Last completed stage was {stage}.",
    )
