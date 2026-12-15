"""Validate the fixed host restart fixture against a digest kept by the operator."""

import hashlib
import io
import json
import re

from PIL import Image

from deploy.slurm.cluster import jobs_for

from . import check, spec


def bounded(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular result file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not 0 < len(data) <= limit:
        raise ValueError("Unexpected result size")
    return data


def verify_scheduler(report):
    scheduler = report["scheduler"]
    restart = scheduler["reconnect"]
    checkpoint = {"runId": scheduler["runId"], "task": scheduler["receipts"][0]}
    if (
        not re.fullmatch("[0-9a-f]{32}", scheduler["runId"])
        or restart["checkpointSha256"] != spec.sha((json.dumps(checkpoint) + "\n").encode())
        or not re.fullmatch("[0-9a-f]{64}", restart["hostCheckpoint"])
        or restart["observerExit"] != 75
        or restart["job"] != report["first"]["PROJECT"]["native_id"]
        or scheduler["receipts"][0]["recovered"] != "PENDING"
    ):
        raise ValueError("Missing host recovery record")
    verify_tasks(report)


def verify_tasks(report):
    scheduler = report["scheduler"]
    for key in ("first", "resume"):
        trace = report[key]
        if (
            not isinstance(trace, dict)
            or check.verify_trace(list(trace.values()), key == "resume") != trace
        ):
            raise ValueError("Trace names disagree")
        for task in trace.values():
            if not isinstance(task["native_id"], str) or not isinstance(task["workdir"], str):
                raise ValueError("Unexpected scheduler identity")
    for stage in check.STAGES:
        resumed = report["resume"][stage]
        if (resumed["workdir"] == report["first"][stage]["workdir"]) != (
            resumed["status"] == "CACHED"
        ):
            raise ValueError("Cache reuse disagrees with the trace")
    for task, receipt, job in zip(
        jobs_for(report), scheduler["receipts"], scheduler["jobs"], strict=True
    ):
        if (
            task["native_id"] != receipt["job"]
            or task["native_id"] != job["JobId"]
            or task["workdir"] != receipt["directory"]
            or task["process"] != job["Stage"]
            or task["status"] != job["JobState"]
            or task["exit"] + ":0" != job["ExitCode"]
            or job["Partition"] != "test"
            or job["NodeList"] != "solvio"
        ):
            raise ValueError("Scheduler records disagree with the trace")


def read_result(root, run, expected):
    if not re.fullmatch(r"run-[a-z0-9_]{8}", run) or not re.fullmatch("[a-f0-9]{64}", expected):
        raise ValueError("Expected a run name and trusted manifest digest")
    folder = root / run
    if folder.is_symlink() or folder.resolve().parent != root.resolve():
        raise ValueError("Unexpected result directory")
    raw = bounded(folder / "manifest.json", 65536)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Manifest changed")
    report = json.loads(raw)
    if (
        report["format"] != "solvio.nextflow.rehearsal.v1"
        or report["executor"] != "slurm"
        or report["referenceMatched"] is not True
        or report["summary"] != check.EXPECTED
        or report["counts"] != [3, 6, 4, 1]
        or report["selection"] != spec.selection().model_dump()
        or report["files"]["fatigue.csv"] != spec.TABLE
    ):
        raise ValueError("Expected the synthetic fatigue reference")
    verify_scheduler(report)
    png = bounded(folder / "figure.png", 135000)
    projected = json.dumps([[v] for v in check.WEEK_8], separators=(",", ":"))
    if report["hashes"] != {
        "projection": spec.sha((projected + "\n").encode()),
        "estimate": spec.sha((json.dumps(check.EXPECTED) + "\n").encode()),
        "figure.png": spec.sha(png),
    }:
        raise ValueError("Result checksums disagree")
    with Image.open(io.BytesIO(png), formats=["PNG"]) as image:
        if image.size != (1800, 900) or image.is_animated:
            raise ValueError("Unexpected histogram dimensions")
        image.verify()
    with Image.open(io.BytesIO(png), formats=["PNG"]) as image:
        image.load()
    return report, png
