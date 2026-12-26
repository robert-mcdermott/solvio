"""Separate membership changes from shifts in measurements on common complete cases."""

import csv
import io
from decimal import Decimal, InvalidOperation

from asgiref.sync import sync_to_async
from django.http import JsonResponse

from . import library_pilot, library_storage
from .library_contract import Input, Plan
from .library_preparation import LIMIT, delimiter_for, records
from .study_validation import absent


def complete_rows(versions, plan, fit):
    """Project only the model fields. Verify the denominator against the primary fit."""
    fields = [plan.field, *plan.predictors, *([plan.event] if plan.event else [])]
    people = None
    columns = {}
    cells = 0
    for v in versions:
        with library_storage.verified_copy(v) as handle:
            rows = records(handle, delimiter_for(v.file))
            header = next(rows)
            key = header.index(plan.key)
            selected = {name: header.index(name) for name in fields if name in header}
            if columns.keys() & selected.keys():
                raise ValueError
            columns.update({name: {} for name in selected})
            ids = set()
            for row in rows:
                cells += len(row)
                pid = row[key]
                if cells > 500000 or absent(pid) or pid != pid.strip() or pid in ids:
                    raise ValueError
                ids.add(pid)
                for name, pos in selected.items():
                    columns[name][pid] = row[pos]
            people = ids if people is None else people & ids
    if set(columns) != set(fields) or len(people) != fit.used + fit.missing:
        raise ValueError
    complete = {pid for pid in people if all(not absent(c[pid]) for c in columns.values())}
    if len(complete) != fit.used:
        raise ValueError
    return complete, people, columns


def subset(versions, plan, keep):
    """Re-encode an ephemeral subset in original row order, never write it to the library."""
    specs, payloads = [], []
    for version in versions:
        sep = delimiter_for(version.file)
        target = io.StringIO(newline="")
        writer = csv.writer(target, delimiter=sep)
        with library_storage.verified_copy(version) as handle:
            rows = records(handle, sep)
            header = next(rows)
            k = header.index(plan.key)
            writer.writerow(header)
            writer.writerows(row for row in rows if row[k] in keep)
        data = target.getvalue().encode()
        payloads.append(data)
        specs.append(
            Input(
                format="csv" if sep == "," else "tsv",
                size=len(data),
                sha256=library_storage.digest(data),
            )
        )
    if sum(map(len, payloads)) > LIMIT:
        raise ValueError
    reduced = Plan.model_validate({**plan.model_dump(), **specs[0].model_dump(), "other": specs[1]})
    return reduced, payloads


def equal(x, y, categorical):
    if categorical or x == y:
        return x == y
    try:
        return Decimal(x) == Decimal(y)
    except InvalidOperation:
        return False


def analyze_membership(job, fits):
    baseline, release = fits
    old, prior_ids, first = complete_rows(job.original, baseline.result.plan, baseline.result.fit)
    new, latest_ids, last = complete_rows(job.latest, release.result.plan, release.result.fit)
    common = old & new
    changes = {
        field: sum(
            not equal(first[field][i], last[field][i], field in job.plan.categorical)
            for i in common
        )
        for field in first
    }
    return common, dict(
        common=len(common),
        left=len(old - new),
        entered=len(new - old),
        missingNow=len((old - new) & latest_ids),
        missingBefore=len((new - old) & prior_ids),
        changed=changes,
    )


def row(label, fit, specs):
    return dict(
        label=label, n=fit.used, term=fit.terms[0].model_dump(), digests=[i.sha256 for i in specs]
    )


async def investigate(job, fits, recheck):
    plan = job.plan
    if plan.unit or plan.participant or plan.site or plan.bindings or len(job.latest) != 2:
        return None
    full = [
        row(label, r.result.fit, r.result.plan.inputs)
        for label, r in zip(("Original", "Release"), fits, strict=True)
    ]
    details = {"rows": full}
    try:
        await recheck()
        common, counts = await sync_to_async(analyze_membership, thread_sensitive=False)(job, fits)
        details.update(counts)
        n = len(common)
        if n < 12:
            return dict(
                details,
                explanation="Fewer than 12 common complete cases. No matched refit was attempted.",
            )
        if not (counts["left"] or counts["entered"]):
            return dict(
                details,
                explanation="Both primary fits already use the same participants. Changes in complete-case membership cannot account for an estimate shift.",
            )
        matched = []
        for label, versions, primary in zip(
            ("Original · shared", "Release · shared"), (job.original, job.latest), fits, strict=True
        ):
            check = primary
            if primary.result.fit.used != n:
                await recheck()
                reduced, payloads = await sync_to_async(subset, thread_sensitive=False)(
                    versions, primary.result.plan, common
                )
                check = await library_pilot.execute(reduced, versions, recheck, subset=payloads)
                if isinstance(check, JsonResponse):
                    return dict(
                        details,
                        explanation="The shared-participant fit was unavailable. The primary comparison alone cannot distinguish membership from measurement changes.",
                    )
                fit = check.result.fit
                if (
                    check.image != primary.image
                    or check.environment != primary.environment
                    or fit.used != n
                    or fit.missing
                    or fit.terms[0].label != primary.result.fit.terms[0].label
                    or fit.investigation.coding != primary.result.fit.investigation.coding
                ):
                    raise ValueError
            matched.append(row(label, check.result.fit, check.result.plan.inputs))
        delta = full[1]["term"]["value"] - full[0]["term"]["value"]
        shared = matched[1]["term"]["value"] - matched[0]["term"]["value"]
        tol = 1e-9 * max(1, *(abs(r["term"]["value"]) for r in full + matched))
        if abs(delta) <= tol:
            finding = "There was no appreciable shift in the full estimates at numerical precision."
        elif abs(shared) <= tol:
            finding = "The shift disappears at numerical precision on shared complete cases. The difference is consistent with changed membership."
        elif shared * delta < 0:
            finding = "The shift reverses on shared complete cases. Membership and changes within the shared records may act in opposite directions."
        elif abs(shared) + tol < abs(delta):
            finding = "The shift is smaller on shared complete cases. Changes in who contributed may explain part of the difference."
        else:
            finding = "The shift persists on shared complete cases. Changing membership alone does not explain it."
        return dict(
            details,
            rows=[full[0], *matched, full[1]],
            delta=delta,
            sharedDelta=shared,
            explanation=f"Full shift {delta:+.5g}. Shared-case shift {shared:+.5g}. {finding} This sensitivity analysis cannot establish a cause.",
        )
    except (ValueError, csv.Error, *library_storage.ERRORS):
        return dict(
            details,
            explanation="A comparable shared-participant refit could not be verified. Treat the reasons for the change as unresolved.",
        )
