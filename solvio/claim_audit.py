"""Group a multi-step answer's saved citation checks without sending more evidence."""

import re

from .interpretation import PROTOCOL_CHANGE
from .sources import TRIALS, WEB

LIMIT = 8
DISPLAY_LIMIT = 32
CLAIM_LENGTH = 600
CITATION = re.compile(r"\[([0-9]{1,8})\](?!\()")
# Flag likely uncited findings, leaving headings, questions and most commentary alone.
FINDING = re.compile(
    r"\b(?:\d+(?:[.,]\d+)?|reported|showed|found|demonstrated|confirmed|established|"
    r"proved|enrolled|included|randomi[sz]ed|improved|reduced|decreased|increased|"
    r"declined|rose|fell|differed|failed|changed|switched|prevented|caused|associated|"
    r"was|were|effective|ineffective|superior|equivalent|significant|"
    r"improves?|reduces?|increases?|causes?|prevents?|proves?|confirms?)\b",
    re.I,
)


def prose_lines(answer):
    """Match the chat renderer's exclusion of code and Markdown link destinations."""
    fence = ""
    for line in answer.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence:
            if marker and marker[1].startswith(fence) and line.strip() == marker[1]:
                fence = ""
        elif marker:
            fence = marker[1]
        else:
            yield re.sub(r"`+[^`]*`+", "", line)


def statements(answer):
    for line in prose_lines(answer):
        for part in re.split(r"(?<=[.?!])\s+(?=[A-Z*0-9])", line):
            text = part.strip()
            if not text:
                continue
            refs = list(dict.fromkeys(map(int, CITATION.findall(text))))
            if refs:
                yield text, refs
            elif not text.startswith("#") and not text.endswith(("?", ":")):
                prose = re.sub(r"^[-+*]?\s*(?:\d+[.)](?:\s+|$))?", "", text.replace("**", ""))
                prose = re.sub(r"\[[0-9]+\]\([^)]*\)", "", prose)
                if prose and (FINDING.search(prose) or PROTOCOL_CHANGE.search(prose.lower())):
                    yield text, []


def reviewable(text):
    return len(text) <= CLAIM_LENGTH and bool(re.search(r"\w", CITATION.sub("", text)))


def pairs(answer):
    return [
        {"claim": text, "source": source}
        for text, refs in statements(answer)
        if refs and reviewable(text)
        for source in refs
    ]


def manual_reason(record):
    if not record:
        return "missing"
    if record.get("publicationAlerts"):
        return "alert"
    if record.get("kind") == WEB:
        return "web"
    if not record.get("excerpt"):
        return "empty"
    return None


def status(citations, omitted):
    if not citations:
        return "uncited"
    results = {c["result"] for c in citations}
    if "conflict" in results:
        return "mixed" if "support" in results else "conflict"
    if "support" in results:
        return "support" if len(results) == 1 and not omitted else "partial"
    return "unclear" if "unclear" in results else "unchecked"


def guidance(result, text, citations, sources):
    if result == "mixed":
        return "Compare the populations, measures and visit dates before treating these reports as contradictory."
    if result == "uncited":
        return "Find a source for this statement before relying on it."
    if result == "partial":
        return "At least one citation lacks clear support. Check which part of the statement each source addresses."
    if result == "unclear":
        if PROTOCOL_CHANGE.search(text.lower()) and any(
            1 <= c["source"] <= len(sources) and sources[c["source"] - 1]["kind"] == TRIALS
            for c in citations
        ):
            return "Check the registration history and dated protocol. A saved entry alone cannot establish an outcome change."
        return (
            "The review could not establish support or a direct conflict. Inspect the full source."
        )
    return ""


def attach(turn):
    """Use positional matches only. Never transfer a verdict to a different statement."""
    if turn["status"] != "complete" or not turn["plan"].get("multiStep") or not turn["sources"]:
        return
    rows, reviews = [], turn["review"]
    index = 0
    skipped = 0
    for text, refs in statements(turn["answer"]):
        eligible = bool(refs) and reviewable(text)
        # Keep every reviewed statement even after a long uncited preamble.
        if len(rows) >= DISPLAY_LIMIT and (not eligible or index >= len(reviews)):
            skipped += 1
            continue
        citations = []
        for number in refs[:LIMIT]:
            source = turn["sources"][number - 1] if 1 <= number <= len(turn["sources"]) else None
            reason = manual_reason(source)
            item = {"source": number}
            if eligible and index < len(reviews):
                review = reviews[index]
                if (text, number) != (review["claim"], review["source"]):
                    # Older parsers may have counted code or truncated a sentence.
                    # Keep the original flat review visible in that case.
                    return
                item["review"] = index
                item["result"] = reason or review["verdict"]
            else:
                item["result"] = reason or ("manual" if not eligible else "unchecked")
            citations.append(item)
            if eligible:
                index += 1
        omitted = len(refs) - len(citations)
        result = status(citations, omitted)
        rows.append(
            {
                "claim": text[:CLAIM_LENGTH] + ("…" if len(text) > CLAIM_LENGTH else ""),
                "citations": citations,
                "omitted": omitted,
                "status": result,
                "guidance": guidance(result, text, citations, turn["sources"]),
            }
        )
    if rows and index >= len(reviews):
        turn["claimAudit"] = {"rows": rows, "omitted": skipped}
