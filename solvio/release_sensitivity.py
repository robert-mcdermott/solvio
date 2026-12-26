"""Check sensitivity to membership, measurement changes and visit timing across releases."""

import csv
import io
import math
import re
from bisect import bisect_left
from decimal import Decimal, InvalidOperation, localcontext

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


def equal(x, y, categorical, event=False):
    if categorical or x == y:
        return x == y
    if event:
        codes = {"yes": "1", "true": "1", "no": "0", "false": "0"}
        x = codes.get(x.strip().lower(), x)
        y = codes.get(y.strip().lower(), y)
    try:
        return Decimal(x) == Decimal(y)
    except InvalidOperation:
        return False


def uniform_change(first, last, common):
    """Look for an affine mapping on every paired value, without guessing units."""
    try:
        pairs = [(float(first[i]), float(last[i])) for i in common]
    except (ValueError, OverflowError):
        return None
    if len(pairs) < 12 or not all(math.isfinite(x) and math.isfinite(y) for x, y in pairs):
        return None
    if len({x for x, _ in pairs}) < 5 or len({y for _, y in pairs}) < 5:
        return None
    low, high = min(pairs), max(pairs)
    span = high[0] - low[0]
    width = high[1] - low[1]
    if not math.isfinite(span) or not math.isfinite(width) or not width:
        return None
    factor = width / span
    shift = low[1] - factor * low[0]
    tolerance = abs(width) * 1e-9
    if not factor or not math.isfinite(factor) or not math.isfinite(shift):
        return None
    # Ignore representation noise and refuse poorly resolved high-offset values.
    if any(math.ulp(x) > span * 1e-9 or math.ulp(y) > tolerance for x, y in pairs):
        return None
    if all(abs(x - y) <= tolerance for x, y in pairs):
        return None
    if abs(shift) <= tolerance:
        shift = 0.0
    if not all(abs(factor * x + shift - y) <= tolerance for x, y in pairs):
        return None
    return dict(multiplier=factor, offset=shift)


def original_scale(plan, patterns, original, release):
    """Compare estimates and both bounds on the same people in reference units."""
    factors = {p["field"]: p["multiplier"] for p in patterns}
    multiplier = factors.get(plan.predictors[0], 1.0) / factors.get(plan.field, 1.0)
    ratio = plan.family in ("logistic", "cox")
    if not multiplier or not math.isfinite(multiplier):
        return None
    mapped = {}
    for key in ("value", "low", "high"):
        value = release[key]
        try:
            result = math.exp(math.log(value) * multiplier) if ratio else value * multiplier
        except (ValueError, OverflowError):
            return None
        if not math.isfinite(result) or (ratio and not result):
            return None
        mapped[key] = result
    if multiplier < 0:
        mapped["low"], mapped["high"] = mapped["high"], mapped["low"]
    if not all(
        math.isclose(original[k], v, rel_tol=1e-6, abs_tol=0 if ratio else 1e-9)
        for k, v in mapped.items()
    ):
        return None
    return mapped


def explain_scales(plan, details, matched):
    scale = details.get("scaleCheck")
    if not scale or not scale["patterns"]:
        return
    patterns = scale["patterns"]
    transformations = []
    for p in patterns:
        shift = f" {p['offset']:+.6g}" if p["offset"] else ""
        transformations.append(f"{p['field']} × {p['multiplier']:.7g}{shift}")
    note = (
        f"Across {scale['n']} shared complete cases, updated values follow "
        + ", ".join(transformations)
        + ". "
    )
    other = {k for k, v in details["changed"].items() if v} - {p["field"] for p in patterns}
    mapped = None
    if matched and not other:
        mapped = original_scale(plan, patterns, matched[0]["term"], matched[1]["term"])
    if mapped:
        scale["onOriginalScale"] = mapped
        note += (
            f"On the original scale the updated estimate for these people would be {mapped['value']:.6g} "
            f"(95% CI {mapped['low']:.6g} to {mapped['high']:.6g}). "
            "The estimate and interval match the original fit on the same people at numerical precision. "
        )
        if details["entered"] or details["left"]:
            note += "This check does not account for changes in who contributed to the full fits. "
    else:
        note += "The contribution of scaling to the estimate shift remains unresolved. "
    scale["note"] = (
        note
        + "Check units, coding and measurement timing before comparing raw estimates. The pattern alone cannot establish why values changed."
    )


def analyze_membership(job, fits):
    baseline, release = fits
    old, prior_ids, first = complete_rows(job.original, baseline.result.plan, baseline.result.fit)
    new, latest_ids, last = complete_rows(job.latest, release.result.plan, release.result.fit)
    common = old & new
    event = job.plan.field if job.plan.family == "logistic" else job.plan.event
    changes = {
        field: sum(
            not equal(
                first[field][i], last[field][i], field in job.plan.categorical, field == event
            )
            for i in common
        )
        for field in first
    }
    extra = {}
    if len(common) >= 12:
        eligible = set(job.plan.predictors) - set(job.plan.categorical)
        if job.plan.family is None:
            eligible.add(job.plan.field)
        patterns = []
        for name in sorted(eligible):
            if changes[name] and (transform := uniform_change(first[name], last[name], common)):
                patterns.append(dict(field=name, **transform))
        extra["scaleCheck"] = dict(n=len(common), patterns=patterns)
    roster = prior_ids & latest_ids
    recovered = (new - old) & roster
    lost = (old - new) & roster
    fields = [
        dict(
            field=field,
            recovered=sum(absent(first[field][pid]) for pid in recovered),
            lost=sum(absent(last[field][pid]) for pid in lost),
        )
        for field in first
    ]
    return (
        common,
        (old & roster, new & roster),
        dict(
            common=len(common),
            rosterSize=len(roster),
            gaps=[field for field in fields if field["recovered"] or field["lost"]],
            left=len(old - new),
            entered=len(new - old),
            missingNow=len(lost),
            missingBefore=len(recovered),
            changed=changes,
            **extra,
        ),
    )


def row(label, fit, specs):
    return dict(
        label=label, n=fit.used, term=fit.terms[0].model_dump(), digests=[i.sha256 for i in specs]
    )


async def refit(label, versions, primary, keep, recheck):
    """Only called on a subset of the complete cases in the primary fit."""
    check = primary
    if primary.result.fit.used != len(keep):
        await recheck()
        reduced, payloads = await sync_to_async(subset, thread_sensitive=False)(
            versions, primary.result.plan, keep
        )
        check = await library_pilot.execute(reduced, versions, recheck, subset=payloads)
        if isinstance(check, JsonResponse):
            raise ValueError
        fit = check.result.fit
        if (
            check.image != primary.image
            or check.environment != primary.environment
            or fit.used != len(keep)
            or fit.missing
            or fit.terms[0].label != primary.result.fit.terms[0].label
            or fit.investigation.coding != primary.result.fit.investigation.coding
        ):
            raise ValueError
    return row(label, check.result.fit, check.result.plan.inputs)


async def check_availability(job, fits, roster_sets, shared, matched, recheck):
    """Hold file coverage fixed, allowing completeness to vary by release."""
    rows = []
    for label, versions, primary, people, fixed in zip(
        ("Original · roster", "Release · roster"),
        (job.original, job.latest),
        fits,
        roster_sets,
        matched,
        strict=True,
    ):
        # Each roster subset contains the shared complete cases. Avoid identical refits.
        if len(people) == fixed["n"]:
            rows.append({**fixed, "label": label})
        else:
            rows.append(await refit(label, versions, primary, people, recheck))
    delta = rows[1]["term"]["value"] - rows[0]["term"]["value"]
    contrast = delta - shared
    tol = 1e-9 * max(1, *(abs(r["term"]["value"]) for r in [*rows, *matched]))
    if abs(contrast) <= tol:
        note = "Restricting the roster to people complete both times made no appreciable difference to the shift."
    elif abs(shared) <= tol:
        note = "The roster shift disappears when the same complete cases contribute both times."
    elif abs(delta) <= tol:
        note = "A shift appears only when the roster is restricted to the same complete cases."
    elif delta * shared < 0:
        note = "The direction of the roster shift reverses when the same complete cases contribute both times."
    else:
        size = "smaller" if abs(shared) < abs(delta) else "larger"
        note = f"The roster shift is {size} in magnitude when the same complete cases contribute both times."
    return dict(
        rows=rows,
        delta=delta,
        contrast=contrast,
        note=f"Among people linked in both releases, allowing different complete cases gives a shift of {delta:+.5g}. {note}",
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
        common, roster_sets, counts = await sync_to_async(
            analyze_membership, thread_sensitive=False
        )(job, fits)
        details.update(counts)
        n = len(common)
        if n < 12:
            return dict(
                details,
                explanation="Fewer than 12 common complete cases. No matched refit was attempted.",
            )
        if not (counts["left"] or counts["entered"]):
            explain_scales(plan, details, full)
            return dict(
                details,
                explanation="Both primary fits already use the same participants. Changes in complete-case membership cannot account for an estimate shift.",
            )
        matched = []
        for versions, primary, label in zip(
            (job.original, job.latest), fits, ("Original", "Release"), strict=True
        ):
            matched.append(await refit(label + " · shared", versions, primary, common, recheck))
        explain_scales(plan, details, matched)
        delta = full[1]["term"]["value"] - full[0]["term"]["value"]
        shared = matched[1]["term"]["value"] - matched[0]["term"]["value"]
        tol = 1e-9 * max(1, *(abs(r["term"]["value"]) for r in full + matched))
        scale_warning = bool(details.get("scaleCheck", {}).get("patterns"))
        if scale_warning:
            finding = "Check that the measurement scales are comparable before attributing raw shifts to membership changes."
        elif abs(delta) <= tol:
            finding = "There was no appreciable shift in the full estimates at numerical precision."
        elif abs(shared) <= tol:
            finding = "The shift disappears at numerical precision on shared complete cases. The difference is consistent with changed membership."
        elif shared * delta < 0:
            finding = "The shift reverses on shared complete cases. Membership and changes within the shared records may act in opposite directions."
        elif abs(shared) + tol < abs(delta):
            finding = "The shift is smaller on shared complete cases. Changes in who contributed may explain part of the difference."
        else:
            finding = "The shift persists on shared complete cases. Changing membership alone does not explain it."
        caveat = "This sensitivity analysis cannot establish a cause."
        if counts["gaps"]:
            try:
                details["availability"] = await check_availability(
                    job, fits, roster_sets, shared, matched, recheck
                )
            except (ValueError, csv.Error, *library_storage.ERRORS):
                # Preserve the verified full and common-case comparison.
                details["availability"] = dict(
                    note="A fit restricted to people linked in both releases could not be verified. Sensitivity to changed completeness remains unresolved."
                )
            # Report the three shifts together, avoiding a duplicate interpretation
            # of the shared-case contrast in the full and fixed-roster comparisons.
            if "rows" in details["availability"]:
                if scale_warning:
                    details["availability"]["note"] = (
                        f"Raw shift on the shared roster {details['availability']['delta']:+.5g}. "
                        "Check measurement scales before interpreting sensitivity to missing data."
                    )
                finding = details["availability"]["note"]
                caveat = "This comparison cannot establish missing-data bias."
            else:
                finding += " " + details["availability"]["note"]
        return dict(
            details,
            rows=[full[0], *matched, full[1]],
            delta=delta,
            sharedDelta=shared,
            explanation=f"Full shift {delta:+.5g}. Shared-case shift {shared:+.5g}. {finding} {caveat}",
        )
    except (ValueError, csv.Error, *library_storage.ERRORS):
        explain_scales(plan, details, None)
        return dict(
            details,
            explanation="A comparable shared-participant refit could not be verified. Treat the reasons for the change as unresolved.",
        )


def scheduled_inputs(versions, plan, side, times, width):
    """Change only the clock in a temporary copy. Never drop or invent visits."""
    with localcontext() as ctx:
        ctx.prec = 64
        left = [t - width for t in times]
        right = [t + width for t in times]
    if any(a <= b for a, b in zip(left[1:], right[:-1], strict=True)):
        raise ValueError
    payloads = []
    changed = 0
    for index, version in enumerate(versions):
        with library_storage.verified_copy(version) as handle:
            if index != side:
                payloads.append(handle.read())
                continue
            sep = delimiter_for(version.file)
            source = records(handle, sep)
            header = next(source)
            clock, key = header.index(plan.visit), header.index(plan.key)
            target = io.StringIO(newline="")
            writer = csv.writer(target, delimiter=sep)
            writer.writerow(header)
            seen = set()
            for record in source:
                actual = Decimal(record[clock])
                slot = bisect_left(right, actual)
                pair = (record[key], slot)
                if slot == len(times) or actual < left[slot] or pair in seen:
                    raise ValueError
                seen.add(pair)
                changed += actual != times[slot]
                record[clock] = format(times[slot], "f")
                writer.writerow(record)
            payloads.append(target.getvalue().encode())
    if sum(map(len, payloads)) > LIMIT:
        raise ValueError
    specs = [
        dict(format=spec.format, size=len(data), sha256=library_storage.digest(data))
        for spec, data in zip(plan.inputs, payloads, strict=True)
    ]
    derived = Plan.model_validate({**plan.model_dump(), **specs[0], "other": specs[1]})
    return changed, derived, payloads


async def target_fit(versions, primary, table, label, recheck):
    plan = primary.result.plan
    fit = primary.result.fit
    side = fit.panel.many[0]
    schedule = table["schedule"]
    times = [Decimal(s["time"]) for s in schedule]
    width = Decimal(table["coverage"]["window"])
    if (
        any(s["missing"] or s["ambiguous"] for s in schedule)
        or sum(s["expected"] for s in schedule) != table["rows"]
        or table["rows"] != fit.used + fit.missing
    ):
        raise ValueError
    shifted = sum(s["shifted"] for s in schedule)
    if not shifted:
        return row(label, fit, plan.inputs), 0
    await recheck()
    count, derived, payloads = await sync_to_async(scheduled_inputs, thread_sensitive=False)(
        versions, plan, side, times, width
    )
    if count != shifted:
        raise ValueError
    check = await library_pilot.execute(derived, versions, recheck, subset=payloads)
    if isinstance(check, JsonResponse):
        raise ValueError
    adjusted = check.result.fit
    if (
        check.image != primary.image
        or check.environment != primary.environment
        or adjusted.used != fit.used
        or adjusted.missing != fit.missing
        or adjusted.terms[0].label != fit.terms[0].label
        or adjusted.investigation.coding != fit.investigation.coding
        or adjusted.investigation.diagnostics != fit.investigation.diagnostics
    ):
        raise ValueError
    return row(label, adjusted, derived.inputs), shifted


def timing_finding(actual, scheduled):
    tol = 1e-9 * max(1, abs(actual), abs(scheduled))
    if abs(actual - scheduled) <= tol:
        return "Using target times leaves the shift unchanged at numerical precision."
    if abs(actual) <= tol:
        return "A shift appears only at target times."
    if abs(scheduled) <= tol:
        return "The shift disappears at target times."
    if actual * scheduled < 0:
        return "The shift reverses at target times."
    size = "smaller" if abs(scheduled) < abs(actual) else "larger"
    return f"The shift is {size} in magnitude at target times."


async def investigate_timing(job, fits, report, validate_original, recheck):
    """Hold outcomes and membership fixed within each release while varying the clock."""
    plan = job.plan
    if (
        len(job.latest) != 2
        or plan.unit != "visit"
        or plan.window
        or plan.bindings
        or plan.site
        or plan.predictors[:1] != [plan.visit]
        or plan.visit in plan.categorical
        or not re.fullmatch(r"(?:visit[ ._-]?)?(?:days?|weeks?|months?|years?)", plan.visit, re.I)
    ):
        return None
    panels = [f.result.fit.panel for f in fits]
    if any(not p or len(p.many) != 1 for p in panels) or panels[0].origins != panels[1].origins:
        return None
    side = panels[1].many[0]
    latest = report["tables"][side]
    window = latest.get("coverage", {}).get("window")
    if not window or not Decimal(window) or latest["visit"] != plan.visit:
        return None
    rows = [
        row(label, f.result.fit, f.result.plan.inputs)
        for label, f in zip(("Original", "Release"), fits, strict=True)
    ]
    details = dict(
        rows=rows,
        timing=dict(
            clock=plan.visit, window=window, targets=[s["time"] for s in latest["schedule"]]
        ),
    )
    try:
        await recheck()
        original = await sync_to_async(validate_original, thread_sensitive=False)()
        first = original["tables"][side]
        if (
            not original["passed"]
            or any(t["participants"] != original["shared"] for t in original["tables"])
            or first["visit"] != plan.visit
            or first.get("coverage", {}).get("window") != window
            or [s["time"] for s in first["schedule"]] != details["timing"]["targets"]
        ):
            raise ValueError
        targets, shifted = [], []
        for versions, primary, table, label in zip(
            (job.original, job.latest),
            fits,
            (first, latest),
            ("Original · target", "Release · target"),
            strict=True,
        ):
            adjusted, count = await target_fit(versions, primary, table, label, recheck)
            targets.append(adjusted)
            shifted.append(count)
        actual = rows[1]["term"]["value"] - rows[0]["term"]["value"]
        scheduled = targets[1]["term"]["value"] - targets[0]["term"]["value"]
        details["timing"].update(
            rows=targets, shifted=shifted, delta=scheduled, contrast=scheduled - actual
        )
        details["explanation"] = (
            f"Off-target visits within the window · original {shifted[0]}, release {shifted[1]}. "
            f"Shift using recorded times {actual:+.6g}. Shift using scheduled times {scheduled:+.6g}. "
            f"{timing_finding(actual, scheduled)} "
            "The target fits vary only the visit clock. Keep recorded times for the primary analysis. "
            "This check cannot establish a cause or rule out dropout bias."
        )
    except (ValueError, InvalidOperation, csv.Error, *library_storage.ERRORS):
        details["explanation"] = (
            "Visit timing sensitivity is unresolved. Both releases need complete, unambiguous schedules "
            "with every observation in a visit window and verified refits. The recorded-time estimates remain available."
        )
    return details
