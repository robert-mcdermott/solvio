"""Bounded, citation-preserving extraction for approved PubMed investigations."""

import hashlib
import json

from . import screening_synthesis
from .method_checks import outcome_checks
from .outbound import AccessChanged
from .providers import ProviderError, generate
from .sources import PUBMED
from .study_comparison import comparison
from .study_passages import fields_for, possible_count, select_passages, split_passages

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
derive rates or counts. Cite every quantitative statement. Do not repeat the table.
If crossStudyChecks are present, independently inspect each referenced excerpt.
These prompts are provisional, never evidence. Describe each observation separately
with its own citation. Compare populations, comparators, scale orientation, uncertainty,
missingness and follow-up before interpreting apparent conflicts. Do not assume that
two publications describe independent cohorts or that a null test implies no change.
Prioritize the observed changes. Put each study's result in its own short sentence
with one citation. Keep enrollment details in the table unless specifically requested.
The citation review covers eight claim-source pairs in total. Stay within that limit."""


OUTCOME_GUIDANCE = """
Focus on the measurement instrument, assessment window and handling of missing data.
Keep actual enrollment separate from the denominator analyzed at each time point. Do not
assume all enrolled participants contributed or infer an imputation method from attrition.
Distinguish planned endpoints from observed results. Never interpret a protocol as a result.
Flag differing scales or windows before comparing studies. Do not infer a change from a
survey completion rate. Only claim prespecification if the excerpt explicitly supports it.
When methodQuestions are supplied, use them as prompts to recheck the excerpt. They
are not evidence of bias, errors or missing information. Never cite the questions."""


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


def candidates(sources, *, inventory=False):
    eligible, reasons = eligibility(sources)
    # A record number is meaningful only within the exact set the author saw.
    digest = hashlib.sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest()
    return {
        "eligible": list(eligible),
        "blocked": {str(n): reason for n, reason in reasons.items()},
        "digest": digest,
        "limit": LIMIT,
        # The saved non-inclusion options also constrain the PostgreSQL approval function.
        "exclusions": [
            "Defer" if inventory and reason == "Five-study limit" else reason
            for reason in EXCLUSIONS
        ],
    }


def validate_selection(sources, pending, choices, *, inventory=False):
    if (
        pending != candidates(sources, inventory=inventory)
        or not pending["eligible"]
        or not isinstance(choices, dict)
        or set(choices) != {str(n) for n in pending["eligible"]}
        or any(
            reason != "Include" and reason not in pending["exclusions"]
            for reason in choices.values()
        )
    ):
        raise ValueError
    count = list(choices.values()).count("Include")
    if count > LIMIT:
        raise ValueError
    return count


def selection(turn):
    if "screeningReview" in turn.plan:
        selected, blocked = eligibility(turn.sources)
        if blocked or not screening_synthesis.verified(turn):
            raise AccessChanged
        return selected, []
    if "combinedReview" in turn.plan:
        selected, blocked = eligibility(turn.sources)
        if blocked or not 2 <= len(selected) <= 15:
            raise AccessChanged
        return selected, []
    if not turn.plan.get("screenStudies"):
        return sample(turn.sources, turn.searches)
    try:
        pending = turn.plan["screening"].copy()
        choices = pending.pop("choices")
        pending.pop("criteria")
        if not validate_selection(
            turn.sources, pending, choices, inventory="inventoryReview" in turn.plan
        ):
            raise AccessChanged
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise AccessChanged from exc
    eligible, reasons = eligibility(turn.sources)
    selected = {}
    for n, parts in eligible.items():
        if choices[str(n)] == "Include":
            selected[n] = parts
        elif choices[str(n)] == "Defer":
            reasons[n] = "Deferred for later review"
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


def snapshot(
    selected,
    skipped,
    choices,
    *,
    template="general",
    legacy=False,
    sources=None,
    comparison_version=2,
):
    with_checks = template == "outcomes" and not legacy
    rows = []
    for (number, passages), fields in zip(selected.items(), choices, strict=True):
        if set(fields) != set(fields_for(template)):
            raise ValueError
        quotes = {}
        for key, ref in fields.items():
            if ref is None:
                continue
            if type(ref) is not int or not 1 <= ref <= len(passages):
                raise ValueError
            if key in ("enrolled", "analyzed") and not possible_count(passages[ref - 1]):
                raise ValueError
            quotes[str(ref)] = passages[ref - 1]
        row = {"source": number, "fields": fields, "quotes": quotes}
        if with_checks:
            row["checks"] = outcome_checks(fields, quotes)
        rows.append(row)
    table = {"version": 2 if with_checks else 1, "rows": rows, "skipped": skipped}
    if template != "general":
        table["template"] = template
    if sources is not None and len(rows) >= 2:
        table["comparison"] = comparison(rows, sources, version=comparison_version)
    return table


EXTRACTIONS = ("extraction", "extraction2", "extraction3")


def checkpoint_digest(turn, fields):
    return screening_synthesis.digest(
        [turn.plan["screeningReview"]["digest"], turn.plan.get("studyTemplate", "general"), fields]
    )


def previous_extraction(turn):
    """Verify prior progress and billing before allowing another extraction call."""
    saved = turn.plan.get("partialExtraction")
    stages = [c["stage"] for c in turn.usage if c["stage"] in EXTRACTIONS]
    if saved is None and not stages:
        return []
    if not isinstance(saved, dict) or not turn.plan.get("screeningReview", {}).get("rounds"):
        raise AccessChanged
    fields = saved.get("fields")
    if (
        not isinstance(fields, list)
        or len(fields) not in (5, 10)
        or len(fields) >= len(turn.sources)
        or stages != list(EXTRACTIONS[: len(fields) // LIMIT])
        or saved.get("digest") != checkpoint_digest(turn, fields)
    ):
        raise AccessChanged
    return fields


async def extract(turn, route):
    selected, skipped = selection(turn)
    prior = previous_extraction(turn)
    batch = list(selected.values())[len(prior) : len(prior) + LIMIT]
    records = {
        f"R{i}": {f"R{i}.{j}": text for j, text in enumerate(parts, 1)}
        for i, parts in enumerate(batch, 1)
    }
    template = turn.plan.get("studyTemplate", "general")
    try:
        choices = (
            await select_passages(
                records,
                route,
                turn.reasoning,
                generate,
                template=template,
                stage=EXTRACTIONS[len(prior) // LIMIT],
            )
            if records
            else []
        )
    except (ValueError, RecursionError, ProviderError, TimeoutError) as exc:
        saved = "selected excerpts" if "screeningReview" in turn.plan else "searches"
        raise ProviderError(
            f"Study extraction failed. The {saved} are saved. No comparison was generated."
        ) from exc
    choices = prior + choices
    if len(choices) < len(selected):
        turn.plan["partialExtraction"] = {
            "fields": choices,
            "digest": checkpoint_digest(turn, choices),
        }
        return
    turn.plan.pop("partialExtraction", None)
    turn.plan["studyTable"] = snapshot(
        selected, skipped, choices, template=template, sources=turn.sources
    )


def checked_records(turn):
    """Rebuild the saved quotation map from the original excerpts before another call."""
    table = turn.plan.get("studyTable")
    try:
        selected, skipped = selection(turn)
        choices = [r["fields"] for r in table["rows"]]
        if (
            snapshot(
                selected,
                skipped,
                choices,
                template=turn.plan.get("studyTemplate", "general"),
                legacy=table["version"] == 1,
                sources=turn.sources if "comparison" in table else None,
                comparison_version=table["comparison"]["version"] if "comparison" in table else 2,
            )
            != table
        ):
            raise AccessChanged
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        raise AccessChanged from exc
    return [
        {
            "number": row["source"],
            **(
                {"methodQuestions": [check["question"] for check in row["checks"]]}
                if row.get("checks")
                else {}
            ),
            "kind": PUBMED,
            "excerpt": turn.sources[row["source"] - 1]["excerpt"],
            "fields": {key: row["quotes"].get(str(value)) for key, value in row["fields"].items()},
        }
        for row in table["rows"]
        if row["quotes"]
    ]
