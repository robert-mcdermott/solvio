"""One bounded, citation-preserving extraction for an approved PubMed investigation."""

import hashlib
import json

from .outbound import AccessChanged
from .providers import ProviderError, generate
from .sources import PUBMED
from .study_passages import FIELDS, select_passages, split_passages

LIMIT = 5
GUIDANCE = """
This is a study review. Use only the supplied records. Check every proposed field
against its entire supplied excerpt, including context about eligibility, time points
and denominators omitted from individual selections. Cite the exact supplied
record numbers, which may have gaps. The selections are provisional. Null means no
passage was selected, never a zero or proof of absence. Compare populations, methods,
enrolled versus analyzed counts, assessment windows, units and outcome directions where
available. Flag missing information and noncomparable endpoints. Do not pool results,
infer author limitations, or treat differences alone as contradictions. State the
limited search coverage and that only a sample of abstracts was checked.
Use up to eight short bullets. Keep each factual claim simple enough to check against
one contiguous quote. End each bullet with one bracketed citation before the period.
Use the citation instead of a numbered heading. Avoid combining findings in one sentence.
Keep each number exactly as reported, including signs, units and percentages. Do not
derive rates or counts. Cite every quantitative statement. Do not repeat the table."""


EXCLUSIONS = [
    "Population",
    "Intervention or exposure",
    "Comparator",
    "Outcome",
    "Study design",
    "Follow-up period",
    "Duplicate cohort",
    "Insufficient detail",
    "Five-study limit",
    "Other",
]


def eligibility(sources):
    eligible = {}
    reasons = {}
    for n, record in enumerate(sources, 1):
        parts = split_passages(record["excerpt"])
        if record.get("publicationAlerts"):
            reasons[n] = "Publication alert"
        elif record["kind"] != PUBMED or not parts or len(parts) > 100:
            reasons[n] = "Requires 1–100 abstract passages"
        else:
            eligible[n] = parts
    return eligible, reasons


def candidates(sources):
    eligible, reasons = eligibility(sources)
    # A record number is meaningful only within the exact set the author saw.
    digest = hashlib.sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest()
    return {
        "eligible": list(eligible),
        "blocked": {str(n): reason for n, reason in reasons.items()},
        "digest": digest,
        "limit": LIMIT,
        "exclusions": EXCLUSIONS,
    }


def validate_selection(sources, pending, choices):
    if (
        pending != candidates(sources)
        or not pending["eligible"]
        or not isinstance(choices, dict)
        or set(choices) != {str(n) for n in pending["eligible"]}
        or any(reason != "Include" and reason not in EXCLUSIONS for reason in choices.values())
    ):
        raise ValueError
    count = list(choices.values()).count("Include")
    if count > LIMIT:
        raise ValueError
    return count


def selection(turn):
    if not turn.plan.get("screenStudies"):
        return sample(turn.sources, turn.searches)
    try:
        pending = turn.plan["screening"].copy()
        choices = pending.pop("choices")
        pending.pop("criteria")
        if not validate_selection(turn.sources, pending, choices):
            raise AccessChanged
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise AccessChanged from exc
    eligible, reasons = eligibility(turn.sources)
    selected = {}
    for n, parts in eligible.items():
        if choices[str(n)] == "Include":
            selected[n] = parts
        else:
            reasons[n] = "Excluded · " + choices[str(n)]
    return selected, [{"source": n, "reason": reasons[n]} for n in sorted(reasons)]


def sample(sources, searches):
    """Take one eligible, previously unseen result per focus per round, in plan order."""
    eligible, reasons = eligibility(sources)
    groups = [iter(s["citations"]) for s in searches if "citations" in s]
    selected = {}
    while len(selected) < LIMIT:
        start = len(selected)
        for group in groups:
            n = next((n for n in group if n in eligible and n not in selected), None)
            if n is not None:
                selected[n] = eligible[n]
            if len(selected) == LIMIT:
                break
        if len(selected) == start:
            break
    skipped = [
        {"source": n, "reason": reasons.get(n, "Five-study limit")}
        for n in range(1, len(sources) + 1)
        if n not in selected
    ]
    return selected, skipped


def snapshot(selected, skipped, choices):
    rows = []
    for (number, passages), fields in zip(selected.items(), choices, strict=True):
        if set(fields) != set(FIELDS):
            raise ValueError
        quotes = {}
        for ref in fields.values():
            if ref is None:
                continue
            if type(ref) is not int or not 1 <= ref <= len(passages):
                raise ValueError
            quotes[str(ref)] = passages[ref - 1]
        rows.append({"source": number, "fields": fields, "quotes": quotes})
    return {"version": 1, "rows": rows, "skipped": skipped}


async def extract(turn, route):
    selected, skipped = selection(turn)
    records = {
        f"R{i}": {f"R{i}.{j}": text for j, text in enumerate(parts, 1)}
        for i, parts in enumerate(selected.values(), 1)
    }
    try:
        choices = await select_passages(records, route, turn.reasoning, generate) if records else []
    except (ValueError, RecursionError, ProviderError, TimeoutError) as exc:
        raise ProviderError(
            "Study extraction failed. The searches are saved. No comparison was generated."
        ) from exc
    turn.plan["studyTable"] = snapshot(selected, skipped, choices)


def checked_records(turn):
    """Rebuild the saved quotation map from the original excerpts before another call."""
    table = turn.plan.get("studyTable")
    try:
        selected, skipped = selection(turn)
        choices = [r["fields"] for r in table["rows"]]
        if snapshot(selected, skipped, choices) != table:
            raise AccessChanged
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        raise AccessChanged from exc
    return [
        {
            "number": row["source"],
            "kind": PUBMED,
            "excerpt": turn.sources[row["source"] - 1]["excerpt"],
            "fields": {key: row["quotes"].get(str(value)) for key, value in row["fields"].items()},
        }
        for row in table["rows"]
        if row["quotes"]
    ]
