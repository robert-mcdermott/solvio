"""Reading open papers whole. Every paper, person and result here is made up."""

import json
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.test import Client
from django.utils import timezone

from solvio import agent, evidence, papers
from solvio.article_text import articles
from solvio.budget import BudgetDenied
from solvio.catalog import Route
from solvio.models import OpenArticle, Preference, Turn
from solvio.ncbi import NCBI
from solvio.providers import ProviderError, RateLimited
from solvio.search_http import PublicSearch, article_services
from solvio.search_policy import load_search
from solvio.sources import PMC, PUBMED
from tests.test_article_text import wrap
from tests.test_labs import account, limits, post, run_next, team, workspace  # noqa: F401

EUROPE = "Europe PMC"
BODY = """<body><sec><title>Methods</title><p>We assigned 412 people at random, 206 to each group.
Calls lasted 15 minutes.</p></sec><sec><title>Results</title>
<p>At 6 months, 64 of 206 people with calls (31%) and 45 of 206 with usual care (22%) were
smoke-free. About 10<sup>5</sup> cells were kept.</p>
<table-wrap><label>Table 2</label><caption><p>Smoke-free at each visit.</p></caption><table>
<thead><tr><th>Visit</th><th>Calls</th><th>Usual care</th></tr></thead><tbody>
<tr><td>6 months</td><td>64 (31%)</td><td>45 (22%)</td></tr>
<tr><td>12 months</td><td>53 (26%)</td><td>46 (22%)</td></tr></tbody></table></table-wrap>
</sec><sec><title>Discussion</title><p>Earlier trials found a 9% difference.</p></sec></body>"""


def paper(uid="PMC1", body=BODY):
    return articles(wrap(body, uid=uid))[uid]


def passage(content, words):
    return next(n for n, p in papers.passages(content).items() if words in p["text"])


def note(content, words, quote=None, says="", **more):
    return {"p": f"P{passage(content, words)}", "quote": quote or words, "says": says, **more}


def record(n, *, uid=None, kind=PUBMED, **more):
    return {
        "key": f"PMID {n}",
        "kind": kind,
        "title": f"Paper {n}",
        "excerpt": f"Abstract {n}",
        "url": f"https://pubmed.ncbi.nlm.nih.gov/{n}/",
        "detail": "",
        "authors": "",
        "type": "",
        "doi": "",
        **({"pmcid": uid} if uid else {}),
        **more,
    }


# Passages, quotes and numbers


def test_rows_carry_their_columns_groups_and_title():
    content = paper()
    found = papers.passages(content)
    row = found[passage(content, "12 months")]
    assert row["kind"] == "row" and row["label"] == "Table 2"
    assert row["text"] == "12 months | 53 (26%) | 46 (22%)"
    assert row["full"] == "Visit: 12 months; Calls: 53 (26%); Usual care: 46 (22%)"
    assert row["title"] == "Table 2. Smoke-free at each visit."
    shown = papers.printed(content)
    assert "# Results" in shown and "Columns | Visit | Calls | Usual care" in shown
    assert f"P{passage(content, '12 months')} | 12 months | 53 (26%) | 46 (22%)" in shown


@pytest.mark.parametrize(
    ("quote", "text", "found"),
    [
        ("64 of 206 people", "At 6 months, 64 of 206 people quit", "64 of 206 people"),
        # Marks that look different but mean the same.
        ('"risk ratio 1.42 - 1.98"', "a risk ratio 1.42–1.98 was", "risk ratio 1.42–1.98"),
        ("in 40% of people", "in 40% [12] of people", "in 40% [12] of people"),
        ("quit rate", "quit rateᵇ fell", "quit rate"),
        ("10^5 cells", "10⁵ cells", "10⁵ cells"),
        # Brackets that a model leaves out. The note shows the ones of the paper.
        (
            "aOR = 1.31, 95% CI 1.03",
            "an (aOR) = 1.31, 95% CI (1.03)",
            "(aOR) = 1.31, 95% CI (1.03)",
        ),
        ("OR (aOR) = 1.31", "(adjusted OR (aOR) = 1.31; p", "OR (aOR) = 1.31"),
        ("12 5", "12 (5) people", "12 (5)"),
        ("125 people", "12(5) people", None),
        # Changed words or numbers, and parts of other words or numbers.
        ("65 of 206 people", "At 6 months, 64 of 206 people quit", None),
        ("64 of 206 persons", "At 6 months, 64 of 206 people quit", None),
        ("105 cells", "10⁵ cells", None),
        ("0.5", "a value of 10.55", None),
        ("1.4", "a value of 1.42", None),
        ("art", "party", None),
        ("12", "1 2", None),
        # A quote never loses a minus sign. A range and a name have none.
        ("3.2 mm Hg", "a change of −3.2 mm Hg", "−3.2 mm Hg"),
        ("3.2 | 0.04", "SBP | -3.2 | 0.04", "-3.2 | 0.04"),
        ("5.4 to -1.0", "(95% CI −5.4 to −1.0)", "(95% CI −5.4 to −1.0"[8:]),
        ("10 mg", "5–10 mg a day", "10 mg"),
        ("6 levels", "IL-6 levels", "6 levels"),
    ],
)
def test_quotes_match_word_for_word(quote, text, found):
    span = papers.find(quote, text)
    assert (text[slice(*span)] if span else None) == found


def test_notes_keep_only_what_the_paper_says():
    content = paper()
    good = note(content, "64 of 206 people", says="31% with calls were smoke-free at 6 months.")
    reply = {
        "notes": [
            good,
            good,
            # A changed number in the quote, and a quote that isn't in the paper.
            note(content, "64 of 206 people", quote="66 of 206 people with calls (31%)"),
            {"p": "P999", "quote": "Calls had no effect", "says": ""},
            # The right words with a wrong number of the passage.
            {"p": "P1", "quote": "45 of 206 with usual care (22%)", "says": ""},
            # The model's own figure isn't in the passage, so its explanation is dropped.
            note(content, "12 months", quote="12 months | 53 (26%)", says="A 4% difference."),
            note(content, "Earlier trials", says="Others found 9%.", own=False),
            "not a note",
        ],
        "missing": ["Costs", 3, " "],
    }
    notes, failed, missing = papers.notes_from("Here: " + json.dumps(reply), content)
    assert failed == 3 and missing == ["Costs"]
    assert [n["id"] for n in notes] == [1, 2, 3, 4]
    assert notes[0]["where"] == "Results" and notes[0]["says"]
    assert notes[1]["p"] == passage(content, "45 of 206")
    row = notes[2]
    assert row["kind"] == "row" and row["says"] == ""
    assert row["quote"] == "12 months | 53 (26%) | 46 (22%)"
    assert row["text"].startswith("Table 2. Smoke-free at each visit. Visit: 12 months")
    assert notes[3]["others"] is True
    with pytest.raises(ValueError):
        papers.notes_from("No notes today", content)


def test_column_names_can_be_quoted():
    content = paper()
    row, title = passage(content, "12 months"), passage(content, "Smoke-free at each visit")
    reply = {
        "notes": [
            dict(p=f"P{row}", says="Two groups were compared.", quote="Calls | Usual care"),
            dict(p=f"P{title}", says="", quote="Columns | Visit | Calls | Usual care"),
            dict(p=f"P{row}", says="", quote="Calls | No care"),
        ]
    }
    notes, failed, _ = papers.notes_from(json.dumps(reply), content)
    assert failed == 1 and len(notes) == 1
    assert notes[0]["p"] == title and notes[0]["columns"] and notes[0]["kind"] == "title"
    assert notes[0]["quote"] == "Visit | Calls | Usual care" and notes[0]["says"]
    assert (
        notes[0]["text"] == "Table 2. Smoke-free at each visit. Columns: Visit | Calls | Usual care"
    )


def test_a_row_can_be_quoted_with_the_name_of_its_group():
    def row(*cells):
        return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"

    table = (
        "<sec><title>Results</title><table-wrap><label>Table 3</label><table><thead>"
        + row("", "Calls", "Usual care")
        + "</thead><tbody>"
        + "<tr><td>Men</td></tr>"
        + row("Adjusted HR", "0.59 (0.25, 1.37)", "1.00")
        + "<tr><td>Women</td></tr>"
        + row("Adjusted HR", "0.97 (0.38, 2.43)", "1.00")
        + "</tbody></table></table-wrap></sec>"
    )
    content = paper(body=BODY.replace("</body>", table + "</body>"))
    found = papers.passages(content)
    men = next(n for n, x in found.items() if "0.59" in x["text"])

    def kept(quote):
        return papers.check(dict(p=f"P{men}", says="", quote=quote), found)

    note = kept("Men | Adjusted HR | 0.59 (0.25, 1.37)")
    assert note["quote"] == "Adjusted HR | 0.59 (0.25, 1.37) | 1.00"
    assert note["text"].startswith("Table 3. Men: ") and note["kind"] == "row"
    assert kept("Men\nAdjusted HR | 0.59 (0.25, 1.37) | 1.00")
    # The name of the group alone says nothing, and another group's name is wrong.
    assert not kept("Men") and not kept("Women | Adjusted HR | 0.59 (0.25, 1.37)")


def test_a_row_can_be_quoted_with_a_name_that_several_rows_share():
    def row(*cells):
        return "<tr>" + "".join(cells) + "</tr>"

    table = (
        "<sec><title>Results</title><table-wrap><label>Table 4</label><table><thead>"
        + row("<th>Outcome</th>", "<th>Visit</th>", "<th>Calls</th>")
        + "</thead><tbody>"
        + row('<td rowspan="2">Smoke-free, %</td>', "<td>6 months</td>", "<td>39</td>")
        + row("<td>12 months</td>", "<td>37</td>")
        + "</tbody></table><table-wrap-foot><fn><p>Missing visits count as smoking.</p></fn>"
        + "</table-wrap-foot></table-wrap></sec>"
    )
    content = paper(body=BODY.replace("</body>", table + "</body>"))
    found = papers.passages(content)
    last = next(n for n, x in found.items() if x["text"] == "12 months | 37")

    def kept(quote, n=last, shown=None):
        return papers.check(dict(p=f"P{n}", says="", quote=quote), found, shown)

    assert kept("Smoke-free, % | 12 months | 37")["quote"] == "12 months | 37"
    # The shared name alone isn't this row.
    assert not kept("Smoke-free, %") and not kept("Smoke-free, % | 12 months | 39")

    # A long paper is shown in part. The title and notes of a table come with its rows.
    filler = "".join(f"<p>Sentence {i} about the weather and nothing else.</p>" for i in range(900))
    long = paper(
        body=BODY.replace("</body>", f"{table}<sec><title>Setting</title>{filler}</sec></body>")
    )
    shown = papers.choose(long, "Were people with calls smoke-free?", 4_000)
    found = papers.passages(long)
    below = next(n for n, x in found.items() if x["text"].startswith("Missing visits"))
    assert "Missing visits" in papers.printed(long, shown)
    assert kept("Missing visits count as smoking", below, shown)


@pytest.mark.parametrize(
    ("value", "text", "about", "wrong"),
    [
        ("+3.2 mm Hg", "changed by −3.2 mm Hg", "", "−3.2"),
        ("3.2 mm Hg", "changed by −3.2 mm Hg", "Change in pressure", "−3.2"),
        ("−1.8 kg", "a mean of +1.8 kg", "", "+1.8"),
        ("3.2 mm Hg lower", "changed by −3.2 mm Hg", "", ""),
        ("3.2 kg", "changed by −3.2 kg", "Weight loss", ""),
        ("−3.2 mm Hg", "a reduction of 3.2 mm Hg", "", ""),
        ("−3.2 (−5.4 to −1.0)", "−3.2 (−5.4 to −1.0)", "", ""),
        ("5 to 10 weeks", "5-10 weeks", "", ""),
        ("5 or 10", "5 | -10", "", "−10"),
    ],
)
def test_a_value_keeps_the_sign_of_the_paper(value, text, about, wrong):
    assert papers.turned(value, text, about) == wrong


def test_the_answer_knows_that_notes_were_left_out():
    turn = reading((1, []))
    entry = turn.plan["reading"]["papers"][0]
    assert "notesLeftOut" not in papers.for_answer(turn, [{"excerpt": "x"}])[0]
    entry["failed"] = 2
    assert papers.for_answer(turn, [{"excerpt": "x"}])[0]["notesLeftOut"] == 2
    assert "notesLeftOut" in papers.guide(turn)


def test_long_paper_keeps_the_abstract_and_what_the_question_asks():
    filler = "".join(f"<p>Sentence {i} about the weather and nothing else.</p>" for i in range(900))
    content = paper(
        body=BODY.replace("</body>", f"<sec><title>Setting</title>{filler}</sec></body>")
    )
    shown = papers.choose(content, "Were people with calls smoke-free?", 4_000)
    found = papers.passages(content)
    assert passage(content, "support calls") in shown and passage(content, "12 months") in shown
    assert 0 < len(shown) < len(found)
    # A note may not rest on a passage that the model never saw.
    hidden = next(n for n in found if n not in shown)
    unseen = {"p": hidden, "quote": found[hidden]["text"], "says": ""}
    assert papers.check(unseen, found, shown) is None
    assert papers.choose(paper(), "Anything", 4_000) is None


# Citations while the answer is written


def reading(*notes, state="whole"):
    entries = [
        {"source": n, "state": state, "notes": [{"id": i, "quote": "q", "p": i} for i in ids]}
        for n, ids in notes
    ]
    return SimpleNamespace(
        plan={"reading": {"step": 1, "papers": entries}},
        sources=[{}] * max(n for n, _ in notes),
        answer="",
        status="complete",
    )


def write(turn, text, size):
    marks = papers.Marks(turn)
    parts = [text[i : i + size] for i in range(0, len(text), size)]
    turn.answer = "".join(map(marks.add, parts)) + marks.end()
    papers.settle(turn, marks)
    return turn.answer, turn.plan["reading"]["cites"]


@pytest.mark.parametrize("size", [1, 3, 7, 500])
def test_marks_become_plain_citations(size):
    turn = reading((2, [1, 2, 3, 6]), (3, [1]))
    text = (
        "A [2:1]. B [2:6; 3:1], C [2:1-3] and D [4]. The interval was [12, 45]. "
        "E [2:9], F [2], G [2:1, 6] and H [3 notReported]. A last [note"
    )
    answer, cites = write(turn, text, size)
    assert answer == (
        "A [2]. B [2] [3], C [2] [2] [2] and D [4]. The interval was [12, 45]. "
        "E [2], F [2], G [2] [2] and H [3]. A last [note"
    )
    assert cites == {"2": [1, 6, 1, 2, 3, None, None, 1, 6], "3": [1, None]}


def test_a_paper_without_notes_can_stand_beside_a_note():
    turn = reading((2, [1, 3, 4]), (5, [1]))
    answer, cites = write(turn, "A [2:1, 3]. B [2:1; 4]. C [2:1, 5].", 5)
    # Papers 3 and 4 have no notes, so they are meant themselves.
    assert answer == "A [2] [3]. B [2] [4]. C [2] [5]."
    assert cites == {"2": [1, 1, 1]}


def test_a_count_that_is_off_drops_the_passages():
    turn = reading((2, [1]), (3, [1]))
    marks = papers.Marks(turn)
    turn.answer = marks.add("A [2:1] and [3:1].") + marks.end() + " Added later [2]."
    papers.settle(turn, marks)
    assert turn.plan["reading"]["cites"] == {"3": [1]}


def test_only_cited_passages_are_kept():
    content = paper()
    notes, *_ = papers.notes_from(
        json.dumps({"notes": [note(content, "64 of 206 people"), note(content, "12 months")]}),
        content,
    )
    turn = reading((1, []))
    turn.plan["reading"]["papers"][0]["notes"] = notes
    write(turn, "Calls helped [1:2].", 4)
    papers.trim(turn)
    first, second = turn.plan["reading"]["papers"][0]["notes"]
    assert "text" not in first and first["quote"] == "64 of 206 people"
    assert second["text"].startswith("Table 2.")
    # A later check of the answer sees the cited passage before the abstract.
    source = papers.evidence(turn, 1, record(1))
    assert source["excerpt"].startswith("Table 2.") and source["excerpt"].endswith("Abstract 1")
    assert papers.evidence(turn, 2, record(2)) == record(2)


# Getting a paper


class Service:
    """Stands in for both archives and remembers who was asked for what."""

    def __init__(self, monkeypatch, **replies):
        self.asked, self.replies = [], replies

        async def article_xml(lookup):
            self.asked.append((lookup.service, lookup.query))
            reply = self.replies.get(lookup.service.replace(" ", ""))
            if reply is None:
                reply = wrap(BODY, uid=lookup.query).replace(b"987", lookup.query[3:].encode())
            if isinstance(reply, Exception):
                raise reply
            return reply

        monkeypatch.setattr(PublicSearch, "article_xml", article_xml)


@pytest.mark.parametrize(
    ("replies", "result", "asked"),
    [
        ({}, NCBI, [NCBI]),
        ({"NCBI": httpx.ConnectError("down")}, EUROPE, [NCBI, EUROPE]),
        ({"NCBI": b"<html>Busy"}, EUROPE, [NCBI, EUROPE]),
        ({"NCBI": b"<html>", "EuropePMC": httpx.ReadTimeout("slow")}, "failed", [NCBI, EUROPE]),
        # The text isn't open. Another archive wouldn't have it either.
        ({"NCBI": wrap("", uid="PMC1")}, "closed", [NCBI]),
        # A reply about another article is never used.
        ({"NCBI": wrap(BODY, uid="PMC2"), "EuropePMC": wrap(BODY, uid="PMC1")}, "other", None),
    ],
    ids=["first", "down", "broken", "both down", "closed", "another paper"],
)
def test_each_archive_is_asked_in_turn(monkeypatch, replies, result, asked):
    service = Service(monkeypatch, **replies)
    source = record(1, uid="PMC1")
    try:
        content, name = async_to_sync(papers.fetch)("PMC1", source)
        assert content["pmcid"] == "PMC1" and name == result
    except papers.Unread as exc:
        assert str(exc) == result
    if asked:
        assert [name for name, _ in service.asked] == asked
        assert {uid for _, uid in service.asked} == {"PMC1"}


@pytest.mark.parametrize(
    ("options", "enabled", "services"),
    [
        ({}, None, [NCBI, EUROPE]),
        ({"SOLVIO_PUBMED_PROVIDER": "europe_pmc"}, None, [EUROPE]),
        ({}, {PUBMED: NCBI}, []),
        ({}, {PMC: EUROPE}, [EUROPE]),
    ],
)
def test_only_approved_archives(settings, options, enabled, services):
    settings.SEARCH_SERVICES = load_search(options)
    assert article_services(enabled) == services


@pytest.mark.django_db
def test_stored_papers_are_reused_and_expire(monkeypatch):
    service = Service(monkeypatch)
    source = record(1, uid="PMC1")
    obtain = async_to_sync(papers.obtain)
    with pytest.raises(papers.Unread, match="expired"):
        obtain("PMC1", source, saved_only=True)
    obtain("PMC1", source)
    assert obtain("PMC1", source)[1] == NCBI and len(service.asked) == 1
    row = OpenArticle.objects.get()
    assert set(row.content) >= {"title", "blocks", "license"} and row.service == NCBI

    # An older copy is fetched again, and still serves if the archives are down.
    OpenArticle.objects.update(fetched=timezone.now() - timedelta(days=31))
    service.replies = {"NCBI": b"<html>", "EuropePMC": b"<html>"}
    assert obtain("PMC1", source)[0]["pmcid"] == "PMC1" and len(service.asked) == 3

    # A lab that didn't approve the archives doesn't get what another lab stored.
    monkeypatch.setattr(papers, "article_services", list)
    for saved_only in (False, True):
        with pytest.raises(papers.Unread, match="none"):
            obtain("PMC1", source, saved_only=saved_only)

    monkeypatch.setattr(papers, "_cleaned", 0.0)
    papers.purge()
    assert OpenArticle.objects.exists()
    OpenArticle.objects.update(used=timezone.now() - timedelta(days=31))
    papers.purge()  # looks at most once an hour
    assert OpenArticle.objects.exists()
    monkeypatch.setattr(papers, "_cleaned", 0.0)
    papers.purge()
    assert not OpenArticle.objects.exists()


# Reading several papers


def model(window=200_000, provider="anthropic"):
    return Route(
        "test", provider, "model", "https://api.example.org", "", "", (), None, False, window
    )


@pytest.fixture
def route():
    return model()


def job(count, **plan):
    sources = [record(n, uid=f"PMC{n}") for n in range(1, count + 1)]
    return SimpleNamespace(
        question="Do calls help?",
        plan={"terms": ["calls"], "readPapers": 6, **plan},
        sources=sources,
        usage=[],
        stage="",
        status="running",
        answer="",
    )


def read(turn, route, **options):
    async def every():
        return [turn.stage async for turn in papers.read_all(turn, route, **options)]

    return async_to_sync(every)()


def reader(monkeypatch, *, replies=None, seen=None):
    """A model that notes the main result of each paper, or replies as told for a stage."""

    async def generate(system, messages, *, stage, **options):
        if seen is not None:
            seen.append((stage, messages[0]["content"]))
        reply = (replies or {}).get(stage)
        if isinstance(reply, Exception):
            raise reply
        if reply is None:
            reply = json.dumps({"notes": [note(paper(), "64 of 206 people", says="It helped.")]})
        yield reply

    monkeypatch.setattr(papers, "generate", generate)
    monkeypatch.setattr(papers, "PAUSE", 0)


@pytest.mark.django_db(transaction=True)
def test_one_bad_paper_never_costs_the_others(monkeypatch, route):
    Service(monkeypatch)
    bad = "not JSON"
    reader(
        monkeypatch,
        replies={
            "read2": ProviderError("down"),
            "read3": bad,
            "read4": bad,
            "read4again": bad,
            "read5": BudgetDenied(),
            "read6": RateLimited(),
        },
    )
    turn = job(8)
    turn.sources[6].pop("pmcid")
    stages = read(turn, route)
    entries = turn.plan["reading"]["papers"]
    assert [(e["state"], e.get("why")) for e in entries] == [
        ("whole", None),
        ("abstract", "model"),
        ("whole", None),
        ("abstract", "model"),
        ("abstract", "budget"),
        ("whole", None),
        ("abstract", "none"),
        ("abstract", "limit"),
    ]
    assert stages[0] == "Reading 6 papers · 0 finished"
    assert entries[0]["service"] == NCBI and entries[0]["tables"] == 1
    # While the answer is written, only the number of notes is sent.
    light = papers.light(turn.plan)["reading"]["papers"][0]
    assert light["found"] == 1 and "notes" not in light and "notes" in entries[0]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    ("provider", "window", "most"),
    [
        ("ollama", None, papers.REASONING_TOKENS),
        ("ollama", 128_000, papers.REASONING_TOKENS),
        ("ollama", 32_000, None),  # The paper needs the room.
        ("bedrock", 200_000, None),
    ],
)
def test_a_model_that_always_reasons_has_room_for_its_notes(monkeypatch, provider, window, most):
    Service(monkeypatch)
    sent = []

    async def generate(system, messages, *, most=None, **options):
        sent.append((most, papers.BRIEFLY in system))
        yield json.dumps({"notes": [note(paper(), "64 of 206 people", says="It helped.")]})

    monkeypatch.setattr(papers, "generate", generate)
    turn = job(1)
    read(turn, model(window, provider))
    assert turn.plan["reading"]["papers"][0]["state"] == "whole"
    assert sent == [(most, bool(most))]


@pytest.mark.django_db(transaction=True)
def test_a_slow_model_falls_back_to_the_abstract(monkeypatch, route):
    import asyncio

    Service(monkeypatch)

    async def generate(*args, **kwargs):
        await asyncio.sleep(30)
        yield "{}"

    monkeypatch.setattr(papers, "generate", generate)
    turn = job(2)
    read(turn, route, seconds=0.3)
    assert [(e["state"], e["why"]) for e in turn.plan["reading"]["papers"]] == [
        ("abstract", "time")
    ] * 2


@pytest.mark.django_db(transaction=True)
def test_a_small_model_uses_the_abstract(monkeypatch, route):
    Service(monkeypatch)
    reader(monkeypatch)
    turn = job(1)
    read(turn, model(8_000))
    assert turn.plan["reading"]["papers"][0]["why"] == "window"


# A whole chat


class Chat:
    def __init__(self, monkeypatch, sources):
        self.seen, self.answers, self.prompts = [], [], []
        self.service = Service(monkeypatch)
        reader(monkeypatch, seen=self.seen)

        async def prepare(*args):
            return {"terms": ["calls"], "sources": [PUBMED]}

        async def retrieve(*args, **options):
            return [{"kind": PUBMED, "count": len(sources)}], [dict(s) for s in sources]

        async def generate(system, messages, **options):
            self.prompts.append((system, messages[-1]["content"], options))
            yield self.answers.pop(0)

        monkeypatch.setattr(agent, "prepare", prepare)
        monkeypatch.setattr(evidence, "retrieve", retrieve)
        monkeypatch.setattr(agent, "generate", generate)

    def ask(self, client, answer, question="Do calls help?", **options):
        self.answers = [answer]
        response = post(client, "chat", question=question, mode="research", **options)
        assert response.status_code == 202, response.content
        return run_next()


SOURCES = [record(1, uid="PMC1"), record(2), record(3, uid="PMC3")]


@pytest.mark.django_db(transaction=True)
def test_chat_reads_cites_and_shows_a_paper(monkeypatch):
    chat = Chat(monkeypatch, SOURCES)
    client = account("researcher")
    turn = chat.ask(client, "Calls helped [1:1], in contrast to [2].")
    assert turn.status == "complete" and turn.answer == "Calls helped [1], in contrast to [2]."
    report = turn.plan["reading"]
    assert report["cites"] == {"1": [1]}
    assert [e["state"] for e in report["papers"]] == ["whole", "abstract", "whole"]
    system, prompt, options = chat.prompts[-1]
    assert papers.GUIDE in system and papers.AGAIN not in system and options["papers"]
    assert '"cite": "1:1"' in prompt or '"cite":"1:1"' in prompt
    assert "Abstract 2" in prompt and "Abstract 1" not in prompt

    path = f"/api/runs/{turn.pk}/papers/"
    shown = client.get(path + "1")
    assert shown.json()["paper"]["pmcid"] == "PMC1" and "no-store" in shown["Cache-Control"]
    assert client.get(path + "2").status_code == client.get(path + "9").status_code == 404
    assert (
        account("other").get(path + "1").status_code == Client().get(path + "1").status_code == 404
    )
    OpenArticle.objects.all().delete()
    assert client.get(path + "1").json() == {"paper": None}


def test_little_room_leaves_out_the_last_notes():
    turn = reading((1, range(1, 6)), (2, [1, 2]))
    assert papers.fewer(turn) and papers.fewer(turn) and not papers.fewer(turn)
    assert [[n["id"] for n in e["notes"]] for e in papers.read_whole(turn)] == [[1, 2, 3], [1, 2]]


@pytest.mark.django_db(transaction=True)
def test_follow_up_reads_stored_text_for_the_new_question(monkeypatch):
    chat = Chat(monkeypatch, SOURCES)
    client = account("researcher")
    first = chat.ask(client, "Calls helped [1:1] [3:1].")
    chat.service.asked.clear()
    chat.seen.clear()

    question = "In paper 3, how long were the calls?"
    turn = Turn(
        thread=first.thread, question=question, mode="research", plan={}, sources=first.sources
    )
    turn._papers = 6
    papers.carry(turn, first)
    assert turn.plan["readSaved"] == [3]
    route = model()
    reply = json.dumps({"notes": [note(paper(), "Calls lasted 15 minutes")]})
    reader(monkeypatch, replies={"read3": reply}, seen=chat.seen)
    read(turn, route)
    # Only paper 3 was read again, and no archive was asked.
    assert [stage for stage, _ in chat.seen] == ["read3"] and not chat.service.asked
    assert question in chat.seen[0][1]
    one, _, three = turn.plan["reading"]["papers"]
    assert [n["quote"] for n in one["notes"]] == ["64 of 206 people"]
    assert [(n["id"], n["quote"]) for n in three["notes"]] == [
        (1, "Calls lasted 15 minutes"),
        (2, "64 of 206 people"),
    ]
    assert papers.AGAIN in papers.guide(turn)

    # Neither do they get lost when the model fails.
    for problem in (ProviderError("down"), RateLimited(), BudgetDenied()):
        failing = {f"read{n}{again}": problem for n in (1, 3) for again in ("", "again", "more")}
        reader(monkeypatch, replies=failing)
        turn = Turn(thread=first.thread, question=question, mode="research", plan={})
        turn.sources, turn._papers = first.sources, 6
        papers.carry(turn, first)
        read(turn, route)
        three = turn.plan["reading"]["papers"][2]
        assert three["state"] == "whole" and three["service"] == NCBI
        assert [n["quote"] for n in three["notes"]] == ["64 of 206 people"]

    # Without the stored text, the earlier notes still serve.
    OpenArticle.objects.all().delete()
    again = Turn(
        thread=first.thread, question="Why?", mode="research", plan={}, sources=first.sources
    )
    again._papers = 6
    papers.carry(again, first)
    read(again, route)
    assert [e["state"] for e in again.plan["reading"]["papers"]] == ["whole", "abstract", "whole"]


def test_earlier_notes_move_to_another_text_of_the_paper():
    first = paper()
    [old], _, _ = papers.notes_from(
        json.dumps({"notes": [note(first, "64 of 206 people", says="31% stopped.")]}), first
    )
    gone = {**old, "id": 2, "quote": "64 of 206 people with letters", "p": 2}
    # The researcher's own copy numbers its passages differently.
    second = paper(body=BODY.replace("<body>", "<body><p>A line at the top of the page.</p>"))
    kept = papers.joined([], [old, gone], second)
    assert [n["quote"] for n in kept] == [old["quote"]] and kept[0]["says"] == old["says"]
    assert kept[0]["p"] == passage(second, "64 of 206 people") != old["p"]
    # A note that the last answer didn't cite has no text and isn't kept.
    assert papers.joined([], [{k: v for k, v in old.items() if k != "text"}], first) == []


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("how", ["switch", "deployment"])
def test_reading_can_be_switched_off(monkeypatch, settings, how):
    chat = Chat(monkeypatch, SOURCES)
    client = account("researcher")
    assert workspace(client)["wholePapers"] == {
        "limit": 6,
        "services": [NCBI, EUROPE],
        "enabled": True,
    }
    if how == "switch":
        assert post(client, "whole-papers", enabled="no").status_code == 400
        assert post(client, "whole-papers", enabled=False).json()["wholePapers"]["enabled"] is False
        assert Preference.objects.get().whole_papers is False
        assert workspace(account("other"))["wholePapers"]["enabled"] is True
    else:
        settings.PAPERS_PER_QUESTION = 0
        assert workspace(client)["wholePapers"] is None
        assert post(client, "whole-papers", enabled=True).status_code == 403
    turn = chat.ask(client, "Calls helped [1].")
    assert turn.status == "complete" and "reading" not in turn.plan
    assert not chat.seen and not chat.service.asked
    assert "Abstract 1" in chat.prompts[-1][1] and papers.GUIDE not in chat.prompts[-1][0]
    assert workspace(Client())["wholePapers"] is None


@pytest.mark.django_db(transaction=True)
def test_lab_rules_come_first(monkeypatch, team):  # noqa: F811
    owner, editor, *_ = team
    chat = Chat(monkeypatch, SOURCES)
    # The lab doesn't allow PubMed Central.
    assert limits(owner, [PUBMED]).status_code == 200
    assert workspace(editor)["wholePapers"] is None
    turn = chat.ask(editor, "Calls helped [1].")
    assert "reading" not in turn.plan and not chat.service.asked
    # The lab reviews each use of it, and this question didn't ask for a review.
    assert limits(owner, [PUBMED, PMC], review=[PMC]).status_code == 200
    assert workspace(editor)["wholePapers"]["review"] is True
    turn = chat.ask(editor, "Calls helped [1].")
    assert turn.status == "complete" and turn.plan["reading"]["held"] is True
    assert not chat.service.asked


@pytest.mark.django_db(transaction=True)
def test_search_review_names_the_archives(monkeypatch):
    chat = Chat(monkeypatch, SOURCES)
    client = account("researcher")
    chat.answers = ["Calls helped [1:1]."]
    run = post(client, "chat", question="Do calls help?", mode="research", reviewSearch=True).json()
    turn = run_next()
    assert turn.status == "awaiting" and not chat.service.asked
    assert turn.plan["queries"][0]["readPapers"] == {"limit": 6, "services": [NCBI, EUROPE]}
    assert post(client, f"runs/{run['id']}/decision", decision="approve").status_code == 200
    turn = run_next()
    assert turn.status == "complete" and turn.plan["reading"]["cites"] == {"1": [1]}
    assert chat.service.asked


@pytest.mark.parametrize(
    ("mode", "plan", "attachment", "most"),
    [
        ("research", {}, None, 6),
        ("deep", {}, None, 6),
        ("papers", {}, None, 6),
        ("chat", {}, None, 0),
        ("trials", {}, None, 0),
        ("investigation", {}, None, 0),
        ("research", {"task": {}}, None, 6),
        ("research", {"task": {}, "abstractsOnly": True}, None, 0),
        ("research", {"reviewOf": "x"}, None, 0),
        ("research", {}, {"name": "a.csv"}, 0),
    ],
)
def test_which_questions_read_papers(mode, plan, attachment, most):
    assert papers.limit(SimpleNamespace(mode=mode, plan=plan, attachment=attachment)) == most
