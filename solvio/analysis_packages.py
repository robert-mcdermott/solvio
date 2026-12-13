"""Closed package catalog and reproducible build specification for local analysis images."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from .visit_contract import digest

BUNDLE = Path(__file__).resolve().parents[1] / "deploy" / "analysis"


@dataclass(frozen=True)
class Wheel:
    name: str
    version: str
    url: str
    size: int
    sha256: str

    @property
    def filename(self):
        return f"{self.name}-{self.version}-py3-none-any.whl"


SEABORN = Wheel(
    "seaborn",
    "0.13.2",
    "https://files.pythonhosted.org/packages/83/11/00d3c3dfc25ad54e731d91449895a79e4bf2384dc3ac01809010ba88f6d5/seaborn-0.13.2-py3-none-any.whl",
    294914,
    "636f8336facf092165e27924f223d3c62ca560b1f2bb5dff7ab7fad265361987",
)

# The approved base supplies every dependency. Fail if any are missing or incompatible.
RECIPE = """FROM {base}
USER 0
WORKDIR /analysis
COPY {wheel} ./
RUN uv pip install --offline --no-index --no-deps --no-build --no-cache ./{wheel} && uv pip check --offline
COPY --chmod=0644 entry.py histogram.py environment.json ./
USER 65532:65532
"""


PURPOSE = "Histogram of complete observations or paired changes for bootstrap runs"


def package_request():
    """Portable request with no study information or build authority."""
    return {
        "format": "solvio.package-request.v1",
        "capability": "bootstrap.histogram",
        "purpose": PURPOSE,
        "package": SEABORN.name,
        "version": SEABORN.version,
        "sha256": SEABORN.sha256,
    }


def specification(base, architecture, python):
    if not re.fullmatch("[0-9a-f]{64}", base):
        raise ValueError("Use an immutable base image ID")
    if architecture not in ("aarch64", "x86_64") or not re.fullmatch(r"3\.12\.\d+", python):
        raise ValueError("Unsupported base environment")
    details = {
        "base": base,
        "architecture": architecture,
        "python": python,
        "purpose": PURPOSE,
        "wheel": asdict(SEABORN),
        "lock": digest((BUNDLE / "uv.lock").read_text()),
        "recipe": digest(RECIPE),
        "files": {
            name: digest((BUNDLE / name).read_text()) for name in ("histogram.py", "entry.py")
        },
    }
    return {**details, "fingerprint": digest(json.dumps(details, sort_keys=True))}


def build_context(spec, wheel):
    if (
        spec != specification(spec["base"], spec["architecture"], spec["python"])
        or len(wheel) != SEABORN.size
        or hashlib.sha256(wheel).hexdigest() != SEABORN.sha256
    ):
        raise ValueError("Build inputs changed. Review the package again.")
    files = {name: (BUNDLE / name).read_bytes() for name in spec["files"]}
    if any(hashlib.sha256(data).hexdigest() != spec["files"][key] for key, data in files.items()):
        raise ValueError("Analysis source changed during preparation")
    return {
        **files,
        "environment.json": json.dumps(spec, sort_keys=True).encode(),
        "Containerfile": RECIPE.format(base=spec["base"], wheel=SEABORN.filename).encode(),
        SEABORN.filename: wheel,
    }
