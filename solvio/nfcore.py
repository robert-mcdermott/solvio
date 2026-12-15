"""Read-only release metadata. No workflow code, local Nextflow cache or runner access."""

import hashlib
import json
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from . import expression_results, pipeline_policy
from .access import allowed, error, scope, workspace_transaction
from .nfcore_tasks import TASKS

SOURCE = "https://nf-co.re/pipelines.json"
BUNDLED = Path(__file__).with_name("nfcore.json")
MAX_FEED = 12 * 1024 * 1024
MAX_SNAPSHOT = 1024 * 1024
TAG = r"^v?[0-9]+(?:\.[0-9]+){0,2}$"
Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,99}$")]


class Release(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: Slug
    topics: list[Slug] = Field(max_length=80)
    version: str = Field(pattern=TAG, max_length=40)
    revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    published: AwareDatetime
    schemaAvailable: bool


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source: Literal["bundled", "download", "file"]
    recorded: AwareDatetime
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    pipelines: list[Release] = Field(min_length=1, max_length=1500)

    @model_validator(mode="after")
    def unique(self):
        if len({item.name for item in self.pipelines}) != len(self.pipelines):
            raise ValueError("Duplicate pipeline")
        if any(item.published > self.recorded for item in self.pipelines):
            raise ValueError("Release postdates the snapshot")
        return self


def normalize(raw, source):
    if len(raw) > MAX_FEED:
        raise ValueError("Catalog exceeds size limit")
    feed = json.loads(raw)
    rows = feed.get("remote_workflows") if isinstance(feed, dict) else None
    if not isinstance(rows, list) or not 0 < len(rows) <= 2000:
        raise ValueError("Expected an nf-core inventory")
    result = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("archived"), bool):
            raise ValueError("Missing archive status")
        if row["archived"] or any(
            row.get(k, False) is not False for k in ("private", "disabled", "is_template")
        ):
            continue
        name = row["name"]
        if not isinstance(name, str) or row["full_name"] != "nf-core/" + name:
            raise ValueError("Unexpected repository namespace")
        if not isinstance(row["releases"], list):
            raise ValueError("Missing releases")
        candidates = []
        versions = set()
        for item in row["releases"]:
            if not isinstance(item, dict) or not isinstance(item.get("tag_name"), str):
                raise ValueError("Invalid release")
            if (
                item.get("draft", False) is not False
                or item.get("prerelease", False) is not False
                or not re.fullmatch(TAG, item["tag_name"])
                or item["published_at"] is None
            ):
                continue
            if item["tag_name"] in versions:
                raise ValueError("Duplicate release tag")
            versions.add(item["tag_name"])
            date = datetime.fromisoformat(item["published_at"])
            if date.tzinfo is None:
                raise ValueError("Missing publication timezone")
            candidates.append(
                Release(
                    name=name,
                    topics=row.get("topics", []),
                    version=item["tag_name"],
                    published=date.astimezone(UTC),
                    revision=item["tag_sha"],
                    schemaAvailable=item["has_schema"],
                )
            )
        if candidates:
            result.append(max(candidates, key=lambda r: (r.published, r.version)))
    return Snapshot(
        source=source,
        recorded=datetime.now(UTC).replace(microsecond=0),
        sha256=hashlib.sha256(raw).hexdigest(),
        pipelines=sorted(result, key=lambda p: p.name),
    )


def install(snapshot):
    data = snapshot.model_dump_json().encode()
    if len(data) > MAX_SNAPSHOT:
        raise ValueError("Snapshot exceeds size limit")
    path = settings.LOCAL / "nfcore.json"
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder) / path.name
        temp.write_bytes(data)
        temp.replace(path)


# Input labels are curated against a specific release. Never infer inputs from topic tags.
DIFFERENTIAL = expression_results.RELEASE
INPUTS = {
    DIFFERENTIAL: ["Abundance matrix"],
    ("rnaseq", "3.28.0", "f24c6c0e9469d04975d87c3a8bf9020800978782"): ["FASTQ", "BAM"],
    ("scrnaseq", "4.2.0", "3fc17b4f971a89e47c88337de71d0e777ffad8cc"): ["FASTQ"],
    ("molkart", "1.2.0", "4ec0790d80cf77f2428d33b1a8571ccb498e2170"): ["TIFF", "Spot table"],
}


def catalog(snapshot):
    data = snapshot.model_dump(mode="json")
    for row in data["pipelines"]:
        key = row["name"], row["version"], row["revision"]
        row.update(inputs=INPUTS.get(key, []), summary=TASKS.get(row["name"], ""))
        if key == DIFFERENTIAL:
            row["moduleCheck"] = (
                "The limma module matched Solvio on 600 synthetic genes in both directions "
                "using 12 samples with log₂ expression values."
            )
            row["workflowCheck"] = (
                "Synthetic log₂ matrix, 600 genes and 12 samples. Solvio corrected the "
                "volcano labels and matched Shiny results to comparison IDs."
            )
            try:
                row["example"] = expression_results.preview()
            except (OSError, ValueError):
                # A missing local example must not disable discovery.
                pass
    return data


def current_snapshot():
    path = settings.LOCAL / "nfcore.json"
    with (path if path.exists() else BUNDLED).open("rb") as handle:
        raw = handle.read(MAX_SNAPSHOT + 1)
    if len(raw) > MAX_SNAPSHOT:
        raise ValueError("Catalog exceeds size limit")
    return Snapshot.model_validate_json(raw)


def expression_snapshot(selection):
    if not any(
        (p.name, p.version, p.revision) == DIFFERENTIAL for p in current_snapshot().pipelines
    ):
        raise ValueError("Release no longer in inventory")
    return expression_results.resolve(selection)


def lab_review(lab):
    try:
        snapshot = current_snapshot()
    except (OSError, ValueError):
        snapshot = None
    return pipeline_policy.review(lab, snapshot)


@require_GET
@workspace_transaction
def inventory(request):
    if not settings.GUESTS and not allowed(request.user):
        return error("Sign in to browse pipelines.", 401)
    lab = scope(request)
    try:
        snapshot = current_snapshot()
    except (OSError, ValueError):
        return error(
            "The pipeline catalog is unavailable. Ask an administrator to refresh it.", 503
        )
    data = catalog(snapshot)
    if lab:
        review = pipeline_policy.review(lab, snapshot)
        for item in review["available"]:
            pin = item["pin"]
            for row in data["pipelines"]:
                if pin["pipeline"] == "nf-core/" + row["name"]:
                    row["labReview"] = {
                        "approved": item["approved"],
                        "profile": pin["profile"],
                        "fingerprint": pin["fingerprint"],
                    }
    return JsonResponse(data, headers={"Cache-Control": "no-store"})
