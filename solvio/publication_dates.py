"""Freeze relative publication dates before approval, search and retries."""

import re
from calendar import monthrange
from datetime import UTC, date, datetime, timedelta

from .ncbi import NCBI

_PERIOD = re.compile(
    r"\b(?:(?:past|last|previous)\s+(?:(?P<n>one|two|three|six|twelve|[1-9]\d?)\s+)?"
    r"(?P<unit>days?|weeks?|months?|years?)|this year)\b",
    re.I,
)
_PUBLICATIONS = re.compile(
    r"\b(?:papers?|publications?|published|pubmed|literature|articles?|abstracts?|"
    r"journals?|preprints?|recent studies|studies (?:from|in|during|over))\b",
    re.I,
)


def window(question: str, today: date | None = None):
    """Do not interpret an outcome or enrollment interval as a publication filter."""
    found = list(_PERIOD.finditer(question))
    if len(found) != 1 or not _PUBLICATIONS.search(question):
        return None
    match = found[0]
    if re.search(
        r"\b(?:patients?|symptoms?|treated|diagnosed|followed|enrolled|screened|"
        r"recruited|hospitalized|survival|follow[- ]?up|exposed)\b",
        question[: match.start()].lower(),
    ) and not re.search(
        r"\b(?:published|papers|articles|studies)\s+(?:(?:in|from|during|over)\s+)?(?:the\s+)?$",
        question[: match.start()],
        re.I,
    ):
        return None
    today = today or datetime.now(UTC).date()
    end = today
    period = match[0].lower()
    if period == "this year":
        start = date(today.year, 1, 1)
    elif period in ("previous year", "last year"):
        start, end = date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    else:
        n = (match["n"] or "one").lower()
        count = (
            int(n) if n.isdigit() else {"one": 1, "two": 2, "three": 3, "six": 6, "twelve": 12}[n]
        )
        unit = match["unit"].lower().rstrip("s")
        if unit in ("day", "week"):
            start = today - timedelta(days=count * (7 if unit == "week" else 1) - 1)
        else:
            year, month = divmod(
                today.year * 12 + today.month - 1 - count * (12 if unit == "year" else 1), 12
            )
            start = date(year, month + 1, min(today.day, monthrange(year, month + 1)[1]))
    return [start.isoformat(), end.isoformat()]


def without_period(question: str) -> str:
    """Remove a publication period only after freezing it as a separate filter."""
    return _PERIOD.sub(" ", question)


def constrain(query, service, dates):
    # Reparse persisted bounds so raw strings cannot become query operators.
    start, end = (date.fromisoformat(item) for item in dates)
    if start > end:
        raise ValueError("Invalid publication period")
    if service == NCBI:
        return f"{query} AND {start:%Y/%m/%d}:{end:%Y/%m/%d}[dp]"
    if service == "Europe PMC":
        return f"{query} AND FIRST_PDATE:[{start} TO {end}]"
    raise ValueError("Unsupported publication source")
