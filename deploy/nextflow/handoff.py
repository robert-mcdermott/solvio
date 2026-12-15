"""One-use host checkpoints for the disposable Slurm test, never for application jobs."""

import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

from .runtime import CACHE

ROOT = CACHE / "handoffs"
LABEL = "io.solvio.rehearsal"
IDENTIFIER = re.compile("[0-9a-f]{64}")


def save(*, container, network, environment, receipt):
    record = {
        "format": "solvio.slurm.handoff.v1",
        "container": container,
        "network": network,
        "environment": environment,
        "receipt": receipt,
    }
    data = json.dumps(record, sort_keys=True).encode()
    token = hashlib.sha256(data).hexdigest()
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as stream:
        stream.write(data)
    # Only expose complete files to other invocations.
    Path(stream.name).replace(ROOT / token)
    return token


def load(token):
    if not IDENTIFIER.fullmatch(token):
        raise ValueError("Expected the 64-character host checkpoint ID")
    try:
        data = (ROOT / token).read_bytes()
    except FileNotFoundError:
        raise ValueError("Host checkpoint missing or already claimed") from None
    if hashlib.sha256(data).hexdigest() != token:
        raise ValueError("Host checkpoint changed")
    record = json.loads(data)
    if (
        record["format"] != "solvio.slurm.handoff.v1"
        or not IDENTIFIER.fullmatch(record["container"])
        or not re.fullmatch(r"solvio-rehearsal-[0-9a-f]{32}", record["network"])
    ):
        raise ValueError("Unexpected host checkpoint")
    return record


def claim(token):
    # Only the caller that removes this private file may release or clean up the job.
    if not IDENTIFIER.fullmatch(token):
        raise ValueError("Invalid host checkpoint ID")
    try:
        (ROOT / token).unlink()
    except FileNotFoundError:
        raise ValueError("Host checkpoint already claimed") from None


def check_container(engine, record):
    """Reject a stale container, changed image or unrelated network before exec or removal."""
    container = record["container"]
    network = record["network"]
    exists = subprocess.run([*engine, "container", "exists", container], timeout=10)
    if exists.returncode == 1:
        (info,) = json.loads(
            subprocess.check_output([*engine, "network", "inspect", network], timeout=10)
        )
        if info["name"] != network or info["labels"].get(LABEL) != network:
            raise ValueError("Unexpected network for expired Slurm job")
        return False
    exists.check_returncode()
    (info,) = json.loads(
        subprocess.check_output([*engine, "container", "inspect", container], timeout=10)
    )
    if (
        info["Id"] != container
        or info["Image"].removeprefix("sha256:") != record["environment"]["image"]
        or info["Config"]["Labels"].get(LABEL) != network
        or set(info["NetworkSettings"]["Networks"]) != {network}
        or not info["State"]["Running"]
    ):
        raise ValueError("Expected the original running Slurm test container")
    return True
