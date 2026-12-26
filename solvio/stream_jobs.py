"""Project-scoped streaming jobs. Read files outside locks, commit at record boundaries."""

import csv
import hashlib
import hmac
import io
import json
import math
import re
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

from django.core.signing import Signer

from . import endpoint_scan, library_storage, stream_clinical, stream_stats
from .compute_backend import PolicyError
from .visit_contract import digest

PROGRAM = Path(stream_stats.__file__).read_text()
RULE = digest(PROGRAM)
SCANNER = digest(
    Path(__file__).read_text()
    + Path(stream_clinical.__file__).read_text()
    + Path(endpoint_scan.__file__).read_text()
)
STUDY_SCANNER = "20327c4e06690647322f69125ffe1ca93be8d5405c71d51768533fe578ef27a1"
TRAJECTORY_SCANNER = "56ad9bb9032a7ca3460b0f84640185899c8dea86721bf3ac0073070dd7323ce0"
PREVIOUS_SCANNER = "34998906b439f6d6d26288d8d2d4ed6095ae97847f305dba4a34d061353bd7d3"
LEGACY_SCANNER = "8604e56082949df157a50e5c92a09045e9474c31cff893d45536c3e56a92bae7"
MAX_LINE = 65536
NUMERIC = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


@dataclass(frozen=True)
class Stream:
    roles: tuple[str, ...]
    kind: str | None = None
    locked: str | None = None


def plan_for(sources, workflow):
    roles = workflow.roles
    if (
        not (1 if workflow.kind in ("outcomes", "trajectoryAuto") else 2) <= len(roles) <= 6
        or len({r.casefold() for r in roles}) != len(roles)
        or any(not re.fullmatch(r"[\w][\w. ()%-]{0,59}", r) for r in roles)
    ):
        raise PolicyError("Name distinct numeric columns.")
    advanced = workflow.kind in endpoint_scan.KINDS
    endpoints = []
    if (
        workflow.kind
        and not advanced
        and len(roles) not in stream_clinical.WIDTHS.get(workflow.kind, ())
    ):
        raise PolicyError("Check the columns for this clinical analysis.")
    if len({s.file_id for s in sources}) != len(sources) or len({s.sha256 for s in sources}) != len(
        sources
    ):
        raise PolicyError("Select distinct cohorts with independent observations.")
    if not 1 <= len(sources) <= 2 and not (
        len(sources) == 3 and workflow.kind in endpoint_scan.TRAJECTORIES
    ):
        raise PolicyError("Three files require a longitudinal trajectory comparison.")
    # Do not read even a prefix of the confirmation file before registration.
    for source in sources[:2]:
        # Preview needs only the headings. Verify all bytes before computation.
        with library_storage.open_source(source) as stream:
            data = io.BytesIO(stream.read(MAX_LINE + 1))
            selected = roles
            if advanced:
                plans = endpoint_scan.discover(read_names(data, source), workflow.kind, roles)
                if any(
                    len({r.casefold() for r in spec["roles"]}) != len(spec["roles"])
                    for spec in plans
                ):
                    raise PolicyError("Use distinct outcome and predictor columns.")
                selected = endpoint_scan.columns(plans)
                endpoints.append(plans)
                data.seek(0)
            header(data, source, selected)
    plan = dict(rule=RULE, roles=list(roles), counts=[0] * len(sources), offset=0, index=0)
    if workflow.kind:
        plan.update(kind=workflow.kind, rule=stream_clinical.RULE, scanner=SCANNER, verified=[])
        if advanced:
            if (
                workflow.kind in endpoint_scan.TRAJECTORIES
                and len(endpoints) == 2
                and endpoints[0] != endpoints[1]
            ):
                raise PolicyError(
                    "Validation requires matching roles and time units in both files. Name a shared time and ID column."
                )
            plan.update(endpoints=endpoints, rule=endpoint_scan.rule(workflow.kind))
            if workflow.kind in endpoint_scan.TRAJECTORIES:
                for specs in endpoints:
                    specs[0]["study"] = True
                plan.update(study=True, rule=endpoint_scan.STUDY_RULE)
                if len(sources) >= 2:
                    plan.update(calibrate=True, rule=endpoint_scan.TRANSFER_RULE)
                if len(sources) == 3:
                    plan.update(confirm=True, expectedLock=workflow.locked)
        plan["stageCount"] = len(stream_clinical.steps(plan))
    return plan


def fields(line, version):
    if len(line) > MAX_LINE:
        raise PolicyError("The streaming reader accepts one record per line, up to 64 KiB.")
    return next(
        csv.reader(
            [line.decode("utf-8")], delimiter="\t" if version.suffix == ".tsv" else ",", strict=True
        )
    )


def read_names(data, version):
    line = data.readline(MAX_LINE + 1).removeprefix(b"\xef\xbb\xbf")
    return [x.strip().casefold() for x in fields(line, version)]


def header(data, version, roles):
    names = read_names(data, version)
    if (
        not 2 <= len(names) <= 100
        or len(set(names)) != len(names)
        or "" in names
        or any(r.casefold() not in names for r in roles)
    ):
        raise PolicyError(
            "Check the headings in each file. Use the same distinct column names and units."
        )
    return len(names), [names.index(r.casefold()) for r in roles]


def numeric(value):
    value = value.strip()
    if value.lower() in ("", "na", "n/a", "null"):
        return None
    if len(value) <= 64 and NUMERIC.fullmatch(value):
        v = float(value)
        if math.isfinite(v) and (
            1e-12 <= abs(v) <= 1e12
            or v == 0
            and not re.search("[1-9]", value.lower().split("e")[0])
        ):
            return v
    raise PolicyError(
        "The selected columns must be numeric. Check units, missing codes and extreme values."
    )


def records(data, version, width, indices):
    while line := data.readline(MAX_LINE + 1):
        row = fields(line, version)
        if len(row) != width:
            raise PolicyError(
                "A record does not match the header width. Check delimiters and blank lines."
            )
        yield [numeric(row[i]) for i in indices]


def signature(run):
    transient = {"checkpoint"}
    if run.plan["stream"].get("kind"):
        transient.update(("worker", "remote_run", "cancel_requested"))
    return Signer(salt="solvio.stream.v1").signature(
        json.dumps(
            [
                str(run.pk),
                str(run.author_id),
                str(run.source_id),
                str(run.comparison_source_id),
                {k: v for k, v in run.plan.items() if k not in transient},
                run.inputs,
            ],
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    )


def seal(run):
    run.plan["checkpoint"] = signature(run)


def verify(run):
    info = run.plan["stream"]
    if (
        info.get("kind")
        and info.get("scanner") != SCANNER
        and (info.get("calibrate") or info.get("scanner") != STUDY_SCANNER)
        and (info.get("study") or info.get("scanner") != TRAJECTORY_SCANNER)
        and (
            info.get("kind") in endpoint_scan.TRAJECTORIES
            or info.get("scanner") != PREVIOUS_SCANNER
        )
        and (info.get("endpoints") or info.get("scanner") != LEGACY_SCANNER)
    ):
        raise ValueError("Streaming reader changed")
    rule = (
        endpoint_scan.TRANSFER_RULE
        if info.get("calibrate")
        else endpoint_scan.STUDY_RULE
        if info.get("study")
        else endpoint_scan.rule(info["kind"])
        if info.get("endpoints")
        else stream_clinical.RULE
        if info.get("kind")
        else RULE
    )
    if run.plan["stream"]["rule"] != rule or not hmac.compare_digest(
        signature(run), run.plan["checkpoint"]
    ):
        raise ValueError("Streaming checkpoint changed")


def groups(run):
    if run.plan["stream"].get("endpoints"):
        return endpoint_scan.export(run)
    if run.plan["stream"].get("kind"):
        return [
            {k: v for k, v in d.items() if k not in ("outputs", "subject")}
            for d in stream_clinical.groups(run)
        ]
    # Keep individual batch fragments and distinct-value probes out of exports.
    return [stream_stats.aggregate([json.loads(c) for c in group]) for group in run.inputs]


def commit(run, update, change):
    """Called under the usual authorization and lab lock after each batch."""
    stamp, part, offset, done, failure = update
    if stamp != run.plan.get("checkpoint"):
        return
    if failure:
        state, reason = failure
        return change(run, state, reason)
    verify(run)
    info = run.plan["stream"]
    index = info["index"]
    if part:
        saved = json.dumps(part, allow_nan=False, separators=(",", ":"))
        if info.get("kind"):
            run.inputs[index] = [saved]
            info["counts"][index] = part["total"]
            info["batches"] = info.get("batches", 0) + 1
        else:
            run.inputs[index].append(saved)
            info["counts"][index] += part["total"]
    info["offset"] = offset
    if done:
        info["index"] += 1
        info["offset"] = 0
    finished = info["index"] == len(run.inputs) and not info.get("kind")
    if finished:
        try:
            info["report"] = stream_stats.report(groups(run), info["roles"])
        except ValueError as e:
            return change(run, "failed", "Cannot estimate this model. " + str(e))
    seal(run)
    run.save(update_fields=["plan", "inputs"])
    change(
        run,
        "complete" if finished else "running",
        "Streaming investigation complete."
        if finished
        else f"Saved {sum(info['counts']):,} rows across {info.get('batches', sum(map(len, run.inputs)))} batches.",
    )
    return run


def advance(run, save):
    """One pinned source per pass. A restart verifies its bytes before seeking."""
    stamp = run.plan.get("checkpoint")
    try:
        verify(run)
        info = run.plan["stream"]
        index = info["index"]
        if index == 2:
            if (
                not info.get("confirm")
                or not info.get("protocol")
                or len(info["verified"]) != info["stageCount"] - 1
            ):
                raise ValueError("No locked trajectory protocol.")
            source = run.confirmation_source
        else:
            source = run.source if index == 0 else run.comparison_source
        kind = info.get("kind")
        previous = run.inputs[index]
        center = json.loads(previous[-1]).get("center") if previous else None
        with library_storage.verified_copy(source) as data:
            plans = info.get("endpoints")
            if index == 2:
                # Only observed schedules are needed for frozen external scoring.
                plans = [*plans, [dict(plans[0][0], study=False)]]
            width, indices = header(
                data, source, endpoint_scan.columns(plans[index]) if plans else info["roles"]
            )
            if info["offset"]:
                data.seek(info["offset"])
            rows = records(data, source, width, indices)
            while True:
                batch = list(islice(rows, stream_stats.BATCH))
                if info["counts"][index] + len(batch) > stream_stats.LIMIT:
                    raise PolicyError("Each streaming cohort supports up to 2,000,000 data rows.")
                done = data.tell() == source.size
                if plans:
                    part = endpoint_scan.scan(plans[index], previous, batch, done)
                elif kind:
                    part = stream_clinical.scan(kind, previous, batch, done)
                else:
                    part = stream_stats.summarize(batch, center) if batch else None
                saved = save((stamp, part, data.tell(), done, None))
                if done or saved is None:
                    return
                stamp = saved.plan["checkpoint"]
                info = saved.plan["stream"]
                previous = saved.inputs[index]
                center = part.get("center")
    except library_storage.ERRORS:
        failure = (
            "blocked",
            "Source storage unavailable or checksum changed. Restore the pinned file before resuming.",
        )
    except PolicyError as exc:
        failure = ("failed", str(exc))
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, csv.Error, StopIteration):
        failure = ("failed", "Check the record format, numeric measurements and saved checkpoints.")
    save((stamp, None, 0, False, failure))


def project_rows(run, index, out):
    """Materialize the selected complete records from the exact approved version."""
    verify(run)
    source = run.source if index == 0 else run.comparison_source
    info = run.plan["stream"]
    roles = (
        endpoint_scan.columns(info["endpoints"][index]) if info.get("endpoints") else info["roles"]
    )
    fingerprint = hashlib.sha256()

    def write(line):
        raw = (line + "\n").encode()
        out.write(raw)
        fingerprint.update(raw)

    write(",".join(roles))
    count = 0
    with library_storage.verified_copy(source) as data:
        width, indices = header(data, source, roles)
        for row in records(data, source, width, indices):
            if None not in row:
                write(",".join(map(str, row)))
                count += 1
    if count != info["report"]["cohorts"][index]["complete"]:
        raise ValueError
    out.seek(0)
    return fingerprint.hexdigest()
