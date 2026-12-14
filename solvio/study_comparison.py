"""Conservative comparisons of verbatim result selections within a study review."""

import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations

from .method_checks import COMPLETION, PLAN, visit

# Require one unqualified change statement. Avoid interpreting an arm contrast,
# a null test, a protocol, a list, or a sign on its own as a direction.
WHEN = r"(?:at |after )?(?:week|month|day) [1-9]\d{0,2}|(?:at |after )?[1-9]\d{0,2} (?:weeks|months|days)"
VALUE = r"[0-9]{1,9}(?:\.[0-9]{1,9})?"
CHANGE = re.compile(
    rf"(?:(?P<before>{WHEN}),? )?(?:the )?"
    r"(?P<outcome>[a-z][a-z-]*(?: [a-z][a-z-]*){0,5}) "
    r"(?P<verb>fell|decreased|declined|dropped|increased|rose)"
    rf"(?:(?: by (?P<size>{VALUE})| from (?P<start>{VALUE}) to (?P<end>{VALUE}))"
    r" ?(?P<unit>points?|percentage points?|%|percent|mmhg|kg|cm|mm))?"
    rf"(?: from baseline)?(?: (?P<after>{WHEN}))?\.?"
)
AMBIGUOUS = re.compile(
    r"\b(?:and|or|neither|nor|not|never|no|without|if|whether|when|only|may|might|would|could|"
    r"should|planned|expected|predicted|projected|hypothesized|simulated|target|aim|"
    r"nonsignificant|significantly|significant|significance|relative|compared|versus|vs|from|to|"
    r"week|month|day|arm|group|completion|enrollment|missing|participants|patients)\b"
)
REGISTRATION = re.compile(r"\bNCT\d{8}\b", re.I)


def passage(row, key):
    return row["quotes"].get(str(row["fields"].get(key)), "")


@dataclass(frozen=True)
class Change:
    outcome: str
    direction: str
    unit: str
    time: tuple[str, int] | None


def change(row):
    text = " ".join(passage(row, "outcomes").lower().split())
    if (
        not text
        or text == " ".join(passage(row, "planned").lower().split())
        or PLAN.search(text)
        or COMPLETION.search(text)
    ):
        return None
    match = CHANGE.fullmatch(text)
    if not match or AMBIGUOUS.search(match["outcome"]):
        return None
    label = match["outcome"]
    if not set(label.split()).difference(
        {
            "a",
            "an",
            "it",
            "they",
            "the",
            "overall",
            "mean",
            "median",
            "total",
            "average",
            "score",
            "scores",
            "value",
            "values",
            "level",
            "levels",
            "rate",
            "rates",
            "outcomes",
            "outcome",
            "symptoms",
            "results",
            "result",
            "measure",
            "measures",
            "change",
            "changes",
            "response",
        }
    ):
        return None
    if match["size"] and not Decimal(match["size"]):
        return None
    rising = match["verb"] in ("increased", "rose")
    if match["start"]:
        start, end = Decimal(match["start"]), Decimal(match["end"])
        # Never derive direction from bare numbers or override inconsistent prose.
        if start == end or (end > start) != rising:
            return None
    unit = (match["unit"] or "").removesuffix("s").replace("%", "percent")
    # Parse only visit phrases. A score change such as "from 2 to 4"
    # would otherwise look like a range of visits.
    time = visit(" ".join(t for t in (match["before"], match["after"]) if t))
    return Change(label, "up" if rising else "down", unit, time)


def legacy_overlap(a, b):
    """Keep the original comparison rule for verification of previously saved reports."""
    for key in ("key", "doi", "pmid", "excerpt"):
        value = str(a.get(key) or "").strip().casefold()
        if value and value == str(b.get(key) or "").strip().casefold():
            return True
    return bool(
        set(REGISTRATION.findall(a["excerpt"].upper()))
        & set(REGISTRATION.findall(b["excerpt"].upper()))
    )


TRIAL_MENTION = re.compile(r"\b(?:NCT|ISRCTN)[0-9]{8}\b", re.IGNORECASE)


def overlap_keys(source):
    """Only literal matches. A registration mention may describe a different trial."""
    keys = set()
    for field, label in (
        ("key", "record identifier"),
        ("pmid", "PMID"),
        ("doi", "DOI"),
        ("excerpt", "abstract excerpt"),
    ):
        value = " ".join(str(source.get(field) or "").casefold().split())
        if value:
            keys.add((label, value))
    for field in ("title", "excerpt"):
        for match in TRIAL_MENTION.finditer(source.get(field) or ""):
            keys.add(("Trial mention", match.group().upper()))
    return keys


def signal_label(key):
    label, value = key
    return f"Shared trial mention {value}" if label == "Trial mention" else f"Matching {label}"


def overlap_groups(records):
    """Index each literal match separately, including distinct groups with the same label."""
    groups = defaultdict(list)
    for ref, paper in records:
        for key in overlap_keys(paper):
            groups[key].append(ref)
    for key in sorted(groups):
        if len(groups[key]) > 1:
            yield signal_label(key), groups[key]


def overlap_preview(papers):
    records = ((paper["pmid"], paper) for paper in papers)
    return [{"signal": signal, "pmids": refs} for signal, refs in overlap_groups(records)]


def compare(left, right, sources, *, version):
    a, b = left["source"], right["source"]
    pair = {"left": a, "right": b}

    def result(signal, reason):
        return {**pair, "signal": signal, "reason": reason}

    first_source, second_source = sources[a - 1], sources[b - 1]
    if version >= 2:
        matches = sorted(overlap_keys(first_source) & overlap_keys(second_source))
        if matches:
            signals = ", ".join(signal_label(k) for k in matches[:3])
            if len(matches) > 3:
                signals += f" and {len(matches) - 3} more matches"
            return result(
                "overlap",
                signals
                + ". Check recruitment sites, dates and participant groups before treating the reports as independent.",
            )
    elif legacy_overlap(first_source, second_source):
        return result(
            "overlap",
            "A record identifier, registration or abstract matches. Check whether the reports share participants.",
        )
    if not all(passage(r, "outcomes") for r in (left, right)):
        return result(
            "unclear",
            "At least one record has no selected result. Inspect the abstract for an observed outcome.",
        )
    first, second = change(left), change(right)
    if not first or not second:
        return result(
            "unclear",
            "Could not isolate a single named change in both passages. Check the endpoint, comparator and uncertainty.",
        )
    if first.outcome != second.outcome:
        return result(
            "different",
            "Outcome wording differs. Check whether the two measures address the same question.",
        )
    pair.update(outcome=first.outcome, directions=[first.direction, second.direction])
    if first.unit != second.unit:
        return result(
            "context", "Units differ or one is missing. Check the scale and scoring direction."
        )
    times = []
    for row, observed in ((left, first.time), (right, second.time)):
        if not observed:
            return result(
                "context",
                "At least one result lacks a single explicit visit. Verify timing in the original reports.",
            )
        for field in ("window", "analyzed"):
            selected = visit(passage(row, field))
            if selected and selected != observed:
                return result(
                    "context",
                    f"Record [{row['source']}] mentions a different visit in a selected methods passage. Check the analysis window.",
                )
        times.append(observed)
    if times[0] != times[1]:
        return result(
            "context",
            "Reported visits differ. Check the timing and reference point before comparing changes.",
        )
    if first.direction != second.direction:
        return result(
            "opposite",
            "Opposite directions at the same stated visit. Check populations, comparators, scale orientation and uncertainty before interpreting a conflict.",
        )
    return result(
        "same",
        "Both changes have the same direction. Check effect sizes and uncertainty before inferring consistency.",
    )


def comparison(rows, sources, *, version):
    if type(version) is not int or version not in (1, 2, 3):
        raise ValueError
    pairs = [compare(a, b, sources, version=version) for a, b in combinations(rows, 2)]
    order = ("opposite", "context", "overlap", "different", "unclear", "same")
    result = {
        "version": version,
        "pairs": sorted(pairs, key=lambda item: order.index(item["signal"])),
    }
    if version == 3:
        records = ((row["source"], sources[row["source"] - 1]) for row in rows)
        result["groups"] = [
            {"signal": signal, "records": refs} for signal, refs in overlap_groups(records)
        ]
    return result
