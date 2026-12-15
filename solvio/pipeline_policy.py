"""Lab decisions for tested pipeline configurations. No execution permissions."""

import hashlib
import json
import re

from . import expression_results
from .access import error
from .audit import record


def candidate(snapshot):
    """Only a server-reviewed profile can qualify. A catalog entry alone never can."""
    name, version, revision = expression_results.RELEASE
    if not any(
        (item.name, item.version, item.revision) == (name, version, revision)
        for item in snapshot.pipelines
    ):
        return None
    _, report, root, _ = expression_results.manifest()
    if (
        (report["pipeline"], report["version"], report["revision"])
        != ("nf-core/" + name, version, revision)
        or report["synthetic"] is not True
        or report["profile"] != "generic_matrix,podman"
    ):
        return None
    for direction in ("forward", "reverse"):
        path = report["comparisons"][direction]["table"]
        expression_results.checked(root / path.rsplit("/", 1)[-1], report["outputs"][path])

    # Exclude timestamped run outputs. The reviewed record pins the original checks,
    # including the results against which equivalent development runs are verified.
    configuration = {
        "format": "solvio.pipeline-configuration.v1",
        "reviewSHA256": expression_results.DIGEST,
        **{
            key: report[key]
            for key in (
                "pipeline",
                "version",
                "revision",
                "profile",
                "sourceSHA256",
                "workflowSHA256",
                "configSHA256",
                "adaptations",
                "images",
                "nextflow",
                "nfSchema",
                "nfSchemaSHA256",
                "synthetic",
                "features",
                "samples",
                "thresholds",
                "inputs",
            )
        },
    }
    encoded = json.dumps(configuration, sort_keys=True, separators=(",", ":")).encode()
    pin = {
        "pipeline": configuration["pipeline"],
        "version": version,
        "revision": revision,
        "profile": configuration["profile"],
        "fingerprint": hashlib.sha256(encoded).hexdigest(),
    }
    return {"pin": pin, "configuration": configuration}


def review(lab, snapshot):
    """Compute current eligibility for this lab, retaining inactive pins for revocation."""
    available = []
    notice = ""
    try:
        current = candidate(snapshot) if snapshot else None
        if current:
            pin = current["pin"]
            approved = lab.pipeline_policy.get(pin["fingerprint"]) == pin
            available.append({**current, "approved": approved})
        else:
            notice = (
                "No tested revision matches this catalog."
                if snapshot
                else "The pipeline catalog is unavailable."
            )
    except (OSError, ValueError, KeyError, TypeError):
        notice = "The synthetic comparison could not be verified. Check the installed results."
    active = [item["pin"] for item in available if item["approved"]]
    return {
        "available": available,
        "inactive": [pin for pin in lab.pipeline_policy.values() if pin not in active],
        "notice": notice,
    }


def configure(lab, actor, data, review):
    """The lab owner and optimistic revision were checked under the lab lock."""
    key = data.get("fingerprint")
    decision = data.get("decision")
    if (
        set(data) != {"revision", "action", "fingerprint", "decision"}
        or type(data["revision"]) is not int
        or decision not in ("approve", "revoke")
        or not isinstance(key, str)
        or not re.fullmatch("[0-9a-f]{64}", key)
    ):
        return error("Choose one pipeline configuration and an approval decision.")
    if decision == "approve":
        eligible = {row["pin"]["fingerprint"]: row["pin"] for row in review["available"]}
        if key not in eligible or key in lab.pipeline_policy:
            return error(
                "Configuration unavailable or changed. Reopen Pipelines and review it.", 409
            )
        pin = eligible[key]
        lab.pipeline_policy[key] = pin
        action = "Pipeline configuration approved"
    else:
        if key not in lab.pipeline_policy:
            return error("Approval unavailable. Reopen Pipelines to check current approvals.", 409)
        pin = lab.pipeline_policy.pop(key)
        action = "Pipeline configuration revoked"
    record(lab, actor, action, configuration=pin)
    return None
