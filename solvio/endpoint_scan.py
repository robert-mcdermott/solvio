"""Discover named outcome families and retain bounded summaries on a shared scan."""

import hashlib
import json
from pathlib import Path

from deploy.worker import clinical_models as models
from deploy.worker import trajectory
from deploy.worker import trajectory_study as study
from deploy.worker import trajectory_transfer as transfer

from .compute_backend import PolicyError
from .visit_contract import digest

PROGRAM = Path(models.__file__).read_text()
RULE = digest(PROGRAM + Path(models.clinical.__file__).read_text())
TRAJECTORIES = ("trajectory", "trajectoryAuto")
KINDS = ("cox", "mixed", "outcomes", *TRAJECTORIES)
TRAJECTORY_PROGRAM = Path(trajectory.__file__).read_text()
TRAJECTORY_RULE = digest(TRAJECTORY_PROGRAM + Path(models.clinical.__file__).read_text())


STUDY_PROGRAM = Path(study.__file__).read_text()
STUDY_RULE = digest(STUDY_PROGRAM + TRAJECTORY_RULE)
TRANSFER_PROGRAM = Path(transfer.__file__).read_text()
TRANSFER_RULE = digest(TRANSFER_PROGRAM + STUDY_RULE)


def rule(kind):
    return TRAJECTORY_RULE if kind in TRAJECTORIES else RULE


def discover(names, kind, roles):
    if kind in TRAJECTORIES:
        if kind == "trajectoryAuto":

            def infer(label, options):
                hits = [
                    name
                    for name in names
                    if name in options and name not in {r.casefold() for r in roles}
                ]
                if len(hits) != 1:
                    raise PolicyError(
                        f"Name the {label} column. Try ‘Model score over week by participant id with random slopes’."
                    )
                return hits[0]

            time = infer(
                "time",
                ("time", "visit_time", "visit_day", "week", "month", "year", "day", "days"),
            )
            pid = infer(
                "participant",
                (
                    "id",
                    "subject",
                    "participant",
                    "patient_id",
                    "participant_id",
                    "subject_id",
                    "pid",
                ),
            )
            roles = [roles[0], time, pid, *roles[1:]]
        if not 3 <= len(roles) <= 6:
            raise PolicyError(
                "Name the outcome, visit time, ID, optional group and at most two adjustments."
            )
        return [dict(family="trajectory", roles=list(roles))]
    if kind != "outcomes":
        if len(roles) not in ((3, 4, 5) if kind == "cox" else (3, 4, 5, 6)):
            raise PolicyError("Check the model columns.")
        return [dict(family=kind, roles=list(roles))]
    if not 1 <= len(roles) <= 3:
        raise PolicyError("Name the binary arm and at most two numeric adjustments.")

    def one(*aliases):
        hits = [s for s in names if s in aliases]
        if len(hits) > 1:
            raise PolicyError(
                "Ambiguous columns ("
                + ", ".join(hits)
                + "). Name a single endpoint and its columns."
            )
        return next(iter(hits), None)

    visit = one("week", "visit_time", "visit_day", "month")
    if (
        not visit
        and "time" in names
        and any(s in names for s in ("score", "measurement", "value"))
        and not any(s in names for s in ("event", "death", "relapse"))
    ):
        visit = "time"
    pid = (
        one(
            "id",
            "participant",
            "participant_id",
            "participantid",
            "patient_id",
            "subject_id",
            "subject",
        )
        if visit
        else None
    )
    score = one("score", "measurement", "value") if visit else None
    response = one("response", "responder", "remission", "readmission")
    event = one("event", "death", "relapse")
    time = (
        one(
            "days",
            "time",
            "followup",
            "follow_up",
            "followup_days",
            "follow_up_days",
            "follow_up_time",
            "followup_time",
            "duration",
        )
        if event
        else None
    )
    if visit and (response or event):
        raise PolicyError(
            "Use separate participant and visit files to avoid counting endpoints repeatedly."
        )
    plans = []
    if visit:
        if not (score and pid):
            raise PolicyError("A visit file needs an ID, a visit time and a numeric score.")
        plans.append(dict(family="mixed", roles=[score, visit, pid, *roles]))
    if response:
        plans.append(dict(family="binary", roles=[response, *roles]))
    if event:
        if not time:
            raise PolicyError("The event indicator needs a follow-up time.")
        plans.append(dict(family="cox", roles=[time, event, *roles]))
    if not plans:
        raise PolicyError(
            "No unambiguous outcome found. Name a response, survival time and event, or repeated score and participant ID."
        )
    return plans


def columns(plans):
    return list(dict.fromkeys(k for p in plans for k in p["roles"]))


def run_order(info):
    return [
        (i, f"{j}:{stage}")
        for i, plans in enumerate(info["endpoints"])
        for j, spec in enumerate(plans)
        for stage in (
            trajectory.STAGES + (study.STAGES if spec.get("study") else ())
            if spec["family"] == "trajectory"
            else models.stages(spec)
        )
    ]


def unpack(state, key):
    index, stage = key.split(":")
    return state["endpoints"][int(index)], stage


def empty():
    return dict(complete=0, rows=[])


def finish(data, moments):
    person = data.pop("subject", None)
    if not person:
        return
    data["participants"] += 1
    n = person["n"]
    if not n:
        return
    if n > 1:
        data["repeated"][int(person["arm"])] += 1
    y, t = person["mean"]
    a = person["arm"]
    x = [y, 1.0, t]
    if person["fixed"]:
        x.extend([a, a * t, *person["fixed"][1:]])
    tri = len(x) * (len(x) + 1) // 2
    r = moments.setdefault(n, [n, 0] + [0.0] * (2 * tri))
    if len(moments) > 512:
        raise PolicyError("Too many distinct visit counts for a bounded mixed model.")
    r[1] += 1
    pos = 2
    for i, u in enumerate(x):
        for j in range(i, len(x)):
            if i == 0 and j == 0:
                r[pos] += person["yy"]
            elif i == 0 and j in (2, 4):
                r[pos] += person["ty"] * (a if j == 4 else 1)
            elif i in (2, 4) and j in (2, 4):
                r[pos] += person["tt"] * (a if j == 4 else 1)
            r[pos + tri] += u * x[j]
            pos += 1


def visit(data, moments, row):
    y, t, pid, *fixed = row
    if pid is None or not pid.is_integer() or t is None:
        raise PolicyError(
            "Mixed models need numeric integer participant IDs and observed visit times."
        )
    s = data.get("subject")
    if s and (pid < s["id"] or (pid == s["id"] and t <= s["time"])):
        raise PolicyError("Sort visits by numeric participant ID and strictly increasing time.")
    if not s or pid != s["id"]:
        finish(data, moments)
        s = data["subject"] = dict(
            id=pid,
            n=0,
            mean=[0.0, 0.0],
            yy=0.0,
            ty=0.0,
            tt=0.0,
            arm=0,
            fixed=[],
            known=[None] * len(fixed),
        )
    s["time"] = t
    if fixed and fixed[0] not in (0, 1, None):
        raise PolicyError("Code arm as 0 or 1.")
    for j, v in enumerate(fixed):
        if v is not None:
            if s["known"][j] not in (None, v):
                raise PolicyError(
                    "Arm and baseline adjustments must be constant within each participant."
                )
            s["known"][j] = v
    if None in row:
        return
    data["complete"] += 1
    # A common change of origin preserves the time slope and arm interaction.
    origin = data.setdefault("origin", [y, t, *fixed[1:]])
    if fixed:
        s["arm"] = fixed[0]
        s["fixed"] = [fixed[0], *[v - m for v, m in zip(fixed[1:], origin[2:], strict=True)]]
    y -= origin[0]
    t -= origin[1]
    s["n"] += 1
    dy, dt = y - s["mean"][0], t - s["mean"][1]
    s["mean"][0] += dy / s["n"]
    s["mean"][1] += dt / s["n"]
    s["yy"] += dy * (y - s["mean"][0])
    s["ty"] += dt * (y - s["mean"][0])
    s["tt"] += dt * (t - s["mean"][1])


def update(data, spec, batch, idx, done):
    family = spec["family"]
    if family == "trajectory":
        return scan_trajectory(data, batch, idx, done, spec.get("study"))
    if family == "mixed":
        data.setdefault("participants", 0)
        repeated = data.setdefault("repeated", [0, 0] if len(idx) > 3 else [0])
        moments = {r[0]: r for r in data["rows"]}
        for row in batch:
            visit(data, moments, [row[i] for i in idx])
        if done:
            finish(data, moments)
            data.pop("origin", None)
            if sum(repeated) < 30 or min(repeated) < 10:
                data.update(
                    warning="Need 30 participants with repeated observations and at least 10 per arm."
                )
                moments.clear()
        data["rows"] = [moments[k] for k in sorted(moments)]
        return
    cox = family == "cox"
    limit = models.LIMIT if cox else models.clinical.LIMIT
    table = {tuple(r[:-2]): r[-2:] for r in data["rows"]}
    for record in batch:
        row = [record[i] for i in idx]
        offset = int(cox)
        if any(v not in (0, 1, None) for v in row[offset : offset + 2]):
            raise PolicyError("Code arm, response and event indicators as 0 or 1.")
        if cox and row[0] is not None and row[0] <= 0:
            raise PolicyError("Cox models require positive follow-up times.")
        if None in row:
            continue
        data["complete"] += 1
        if data.get("warning"):
            continue
        flag = row.pop(offset)
        counts = table.setdefault(tuple(row), [0, 0])
        counts[0] += 1
        counts[1] += int(flag)
        if len(table) > limit:
            data["warning"] = (
                f"More than {limit:,} distinct grouped records. No rounding or sampling applied."
            )
            table.clear()
    data["rows"] = [[*k, *table[k]] for k in sorted(table)]


def scan(plans, previous, batch, done):
    state = (
        json.loads(previous[0])
        if previous
        else dict(total=0, complete=0, endpoints=[empty() for _ in plans])
    )
    state["total"] += len(batch)
    state["complete"] += sum(None not in r for r in batch)
    names = columns(plans)
    for data, spec in zip(state["endpoints"], plans, strict=True):
        update(data, spec, batch, [names.index(k) for k in spec["roles"]], done)
    return state


def export(run):
    groups = []
    for stored in run.inputs:
        group = json.loads(stored[0])
        for data in group["endpoints"]:
            if "origin" in data or "subject" in data:
                raise ValueError("Incomplete participant")
            data.pop("outputs", None)
        groups.append(group)
    return groups


def scan_trajectory(data, batch, idx, done, review=False):
    """Store exact schedule cross-products, discarding a person's ID on completion."""
    data.setdefault("participants", 0)
    data.setdefault("empty", 0)
    data.setdefault("incomplete", 0)
    schedules = {(tuple(r["times"]), r["missing"]): r for r in data["rows"]}

    patterns = {
        (tuple(r["times"]), tuple(r["gaps"]), r["fold"]): r for r in data.get("patterns", [])
    }
    cells = sum(len(r["matrix"]) ** 2 for r in patterns.values())

    def disable():
        patterns.clear()
        data["reviewWarning"] = (
            "Too many visit patterns for bounded participant folds and imputation."
        )

    def close():
        nonlocal cells
        subject = data.pop("subject", None)
        if not subject:
            return
        data["participants"] += 1
        if subject["missing"]:
            data["incomplete"] += 1
        if not subject["times"]:
            data["empty"] += 1
            return
        key = (tuple(subject["times"]), subject["missing"])
        values = [1.0, *subject["fixed"], *subject["scores"]]
        if key not in schedules:
            if len(schedules) >= 96:
                raise PolicyError(
                    "More than 96 distinct visit schedules. Use a random-intercept analysis or review visit times."
                )
            schedules[key] = dict(
                times=subject["times"],
                missing=subject["missing"],
                nc=1 + len(subject["fixed"]),
                matrix=[[0.0] * len(values) for _ in values],
            )
        matrix = schedules[key]["matrix"]
        for j, u in enumerate(values):
            for k, v in enumerate(values):
                matrix[j][k] += u * v
        if review and "reviewWarning" not in data:
            gaps = subject.get("gaps", [])
            fold = (
                int.from_bytes(hashlib.sha256(str(int(subject["id"])).encode()).digest()[:4], "big")
                % study.FOLDS
            )
            key = (tuple(subject["times"]), tuple(gaps), fold)
            if key not in patterns:
                cells += len(values) ** 2
                if len(patterns) >= 480 or cells > 100000:
                    disable()
                    return
                patterns[key] = dict(
                    times=subject["times"],
                    gaps=gaps,
                    fold=fold,
                    nc=1 + len(subject["fixed"]),
                    matrix=[[0.0] * len(values) for _ in values],
                )
            m = patterns[key]["matrix"]
            for j, u in enumerate(values):
                for k, v in enumerate(values):
                    m[j][k] += u * v

    for record in batch:
        y, t, pid, *fixed = [record[j] for j in idx]
        if pid is None or not pid.is_integer() or t is None:
            raise PolicyError("Use numeric integer participant IDs and observed times.")
        s = data.get("subject")
        if s and (pid < s["id"] or (pid == s["id"] and t <= s["last"])):
            raise PolicyError("Sort by numeric participant ID and strictly increasing time.")
        if not s or pid != s["id"]:
            close()
            s = data["subject"] = dict(
                id=pid, times=[], scores=[], fixed=[None] * len(fixed), missing=False
            )
        s["last"] = t
        if fixed and fixed[0] not in (None, 0, 1):
            raise PolicyError("Code groups as 0 or 1.")
        for j, v in enumerate(fixed):
            if v is not None:
                if s["fixed"][j] not in (None, v):
                    raise PolicyError("Keep group and adjustments constant per person.")
                s["fixed"][j] = v
        if y is None or None in fixed:
            s["missing"] = True
            if review and None not in fixed and "imputeWarning" not in data:
                gaps = s.setdefault("gaps", [])
                if len(gaps) >= 24:
                    data["imputeWarning"] = "More than 24 recorded gaps per person."
                else:
                    gaps.append(t)
            continue
        if len(s["times"]) >= 24:
            raise PolicyError("Use at most 24 complete visits per participant for random slopes.")
        data["complete"] += 1
        s["times"].append(t)
        s["scores"].append(y)
    if done:
        close()
    data["rows"] = list(schedules.values())
    if review:
        data["patterns"] = list(patterns.values())
