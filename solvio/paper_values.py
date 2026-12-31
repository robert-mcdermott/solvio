"""Values that a later step of a research task takes from the papers of an earlier one.

The model that leads the task names a passage and says what it takes from it. Solvio accepts that
only if the passage was matched with the paper before, and if every number of the value is in it.
"""

import re
from typing import Annotated

from pydantic import Field

from .code_contract import BadReply, Loose, cut, sentences_of
from .papers import numbers, read_whole, strangers, turned, words

# Characters of passages from one step that the leading model and the report writer see.
MOST = 14_000
ABSTRACT = 1_500
LEAD = """
A literature step lists the "passages" of its papers, each with an "id". If an analysis needs a value or
a definition from one, add "from_papers" inside "next", such as
"from_papers": [{"what": "cut-off for low adherence", "value": "less than 80% of the prescribed doses",
"passage": "1:2:5"}]. Write numbers as the passage has them. The program receives the value with its
passage, so the question only has to say how to use it. A planned step with "needs" can't run without
them. Take the value that most papers use, or the one from the study most like this one, and choose it
before any result depends on it. Never try a second value because of what the first one gave. If no
passage gives what a step needs, change its question so that it does without, or skip it, and say so in
"why"."""

WRITE = """
A literature step lists "passages" of its papers, each with an "id". If a finding gives a number or a
definition from one, add the ids that it rests on, such as "passages": ["1:2:5"]. If a step has
"values_from_papers", say in its finding which published value or definition it used."""

FOR_PROGRAM = (
    " “values_from_papers” gives values and definitions from published papers, with the words of the paper. "
    "Use them exactly as given and don’t replace one with what you know or with what the data suggest. "
    "Say in your answer that they come from a paper."
)


def byline(source):
    """Who wrote a paper, where and when, in a few words."""
    people = [p.strip() for p in source.get("authors", "").split(",") if p.strip()]
    first = re.sub(r"\s+[A-Z]{1,4}$", "", people[0]) if people else ""
    if len(people) > 1:
        first += " et al."
    return " · ".join(filter(None, [first, source.get("detail", "")]))


class Taken(Loose):
    what: Annotated[str, cut(120)] = ""
    value: Annotated[str, cut(300)] = Field(min_length=1)
    passage: Annotated[str, cut(24)] = ""


def abstracts(turn):
    """Papers of which only the abstract was read, if the answer cites them."""
    whole = {e["source"] for e in read_whole(turn)}
    cited = {int(n) for n in re.findall(r"\[(\d{1,3})\]", turn.answer)}
    for n, source in enumerate(turn.sources, 1):
        if n in cited - whole and source.get("excerpt"):
            yield n, source


def cited_notes(turn):
    cites = (turn.plan.get("reading") or {}).get("cites", {})
    return {(int(source), note) for source, notes in cites.items() for note in notes if note}


def said(note):
    """What a paper says at one place: the quote, or a row of a table with its column names."""
    return words(note)[:700] if note["kind"] == "row" else note["quote"]


def listed(step, turn):
    """What a search step found in papers, as the leading model sees it. Cited passages come first."""
    if turn.plan.get("generated") or "lookups" in turn.plan:
        return []
    cited = cited_notes(turn)
    found = [(e["source"], n) for e in read_whole(turn) for n in e["notes"]]
    # The first notes of a paper hold what a later step needs, so none is cut off by a long paper.
    found.sort(key=lambda p: ((p[0], p[1]["id"]) not in cited, p[1]["id"], p[0]))
    rows = [
        dict(
            id=f"{step}:{source}:{note['id']}",
            where=note["where"],
            **({"says": note["says"]} if note.get("says") else {}),
            quote=said(note),
            **({"about_other_studies": True} if note.get("others") else {}),
        )
        for source, note in found
    ]
    rows += [
        dict(id=f"{step}:{n}:0", where="Abstract", quote=source["excerpt"][:ABSTRACT])
        for n, source in abstracts(turn)
    ]
    kept, size = [], 0
    for row in rows:
        size += len(row["quote"]) + len(row.get("says", "")) + 60
        if size > MOST:
            break
        kept.append(row)
    return kept


def text_of(turn):
    """All words that `listed` shows, for the check of numbers in a report."""
    return " ".join(f"{r['quote']} {r.get('says', '')}" for r in listed(0, turn))


def nearest(excerpt, value):
    """The sentences of an abstract that hold a value, or its start."""
    wanted, about = numbers(value), set(re.findall(r"\w{4,}", value.casefold()))
    sentences = sentences_of(excerpt)
    score = {
        s: 3 * len(numbers(s) & wanted) + len(about & set(re.findall(r"\w{4,}", s.casefold())))
        for s in sentences
    }
    best = max(sentences, key=score.get, default="")
    if wanted <= numbers(best):
        return best[:700]
    return " … ".join(s for s in sentences if numbers(s) & wanted)[:700] or best[:700]


def passage(name, turns):
    """The place that an id such as 1:2:5 names, or None. `turns` holds search steps by number."""
    parts = re.fullmatch(r"\s*\[?\s*(\d{1,2})\s*:\s*(\d{1,3})\s*:\s*(\d{1,3})\s*\]?\s*", name)
    if not parts:
        return None
    step, number, note = map(int, parts.groups())
    turn = turns.get(step)
    if not turn or turn.plan.get("generated") or not 1 <= number <= len(turn.sources):
        return None
    source = turn.sources[number - 1]
    place = dict(
        turn=str(turn.pk),
        source=number,
        paper=source.get("title", "")[:300],
        by=byline(source)[:160],
        url=source.get("url", ""),
    )
    if not note:
        return dict(place, where="Abstract", quote=source.get("excerpt", ""))
    entry = next((e for e in read_whole(turn) if e["source"] == number), None)
    found = entry and next((n for n in entry["notes"] if n["id"] == note), None)
    if not found:
        return None
    return dict(
        place,
        note=note,
        where=found["where"],
        quote=said(found),
        _known=" ".join([found["quote"], found.get("says", ""), found.get("text", "")]),
    )


def settled(items, turns):
    """The values with their passages, or a reason that the model can act on."""
    kept = []
    for item in items:
        place = passage(item.passage, turns)
        if not place:
            raise BadReply(
                f"There is no passage “{item.passage}”. Use an “id” from the “passages” of a "
                "finished literature step."
            )
        known = numbers(place.pop("_known", "") + " " + place["quote"])
        if strange := strangers(item.value, known):
            raise BadReply(
                f"The passage {item.passage} doesn’t have the number {strange}. Give the value as the "
                "passage has it, or name the passage that holds it."
            )
        if sign := turned(item.value, place["quote"], item.what):
            raise BadReply(
                f"The passage {item.passage} has {sign}. Give the value with the sign that it has there."
            )
        if "note" not in place:
            place["quote"] = nearest(place["quote"], item.value)
        what = item.what.strip().rstrip(".:") or "Value from a paper"
        value = dict(what=what[:1].upper() + what[1:], value=item.value.strip(), **place)
        if value not in kept:
            kept.append(value)
    return kept


def cited(names, steps, turns):
    """The passages behind one finding, and the ids that aren't there."""
    kept, wrong = [], []
    for name in names:
        place = passage(name, turns)
        if not place or int(re.search(r"\d+", name)[0]) not in steps:
            wrong.append(name)
            continue
        place.pop("_known", None)
        if "note" not in place:
            place["quote"] = place["quote"][:300]
        if place not in kept:
            kept.append(place)
    return kept[:4], wrong


def for_model(items):
    """What a program or the report writer needs to know about the values."""
    return [
        dict(
            what=v["what"],
            value=v["value"],
            the_paper_says=v["quote"],
            paper=f"{v['by']}. {v['paper']}",
        )
        for v in items
    ]


def context(items):
    """Text whose numbers an answer may repeat. The rest of a passage isn't part of the analysis."""
    return " ".join(f"{v['what']} {v['value']} {v['by']}" for v in items)


def lines(items):
    """One sentence for each value, for files."""
    return [
        f"{v['what']}: {v['value'].rstrip('.')}. {v['by']}, {v['where']}: “{v['quote']}” {v['url']}".rstrip()
        for v in items
    ]
