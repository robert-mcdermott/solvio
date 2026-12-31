"""Questions about the researcher's own PDFs, and answers that get a paper added."""

import asyncio
import json
import re
import shutil
from dataclasses import replace
from time import monotonic
from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.test import Client

from solvio import (
    agent,
    evidence,
    paper_questions,
    papers,
    pdf_files,
    project_papers,
    shared_chats,
    worker,
)
from solvio.article_text import articles
from solvio.catalog import routes
from solvio.models import LibraryFile, LibraryPaper, Project, Turn
from solvio.outbound import AccessChanged
from solvio.search_policy import SearchAccess, enabled_services
from solvio.sources import FILE, PUBMED, TOOLS
from tests import pdf_samples as samples
from tests.test_article_text import wrap
from tests.test_file_spaces import store  # noqa: F401
from tests.test_lab_compute import shared  # noqa: F401
from tests.test_papers import BODY, record
from tests.test_pictures import desk as pictures_desk  # noqa: F401

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(not shutil.which("node"), reason="Needs Node.js"),
]
OTHER = "10.5555/solvio.1300"


@pytest.fixture(scope="module")
def files():
    return SimpleNamespace(
        trial=samples.paper(),
        other=samples.paper(title="Phone calls and smoking cessation in night nurses", doi=OTHER),
        scan=samples.pages(2, text=False, picture=True),
    )


@pytest.fixture
def desk(pictures_desk, monkeypatch, settings, files):  # noqa: F811
    d = pictures_desk
    settings.SEARCH_SERVICES = {}
    d.read, d.answer = [], "They were more likely to stop [1:1]."

    async def generate(system, messages, **options):
        d.sent.append((system, messages))
        yield d.answer

    async def reads(system, messages, **options):
        text = messages[-1]["content"]
        d.read.append((options["stage"], text))
        n = re.search(r"^P(\d+) At 6 months, 64 of 206", text, re.M)[1]
        quote = "64 of 206 people with messages (31%)"
        row = re.search(r"^P(\d+) \| (12 months .*)$", text, re.M)
        notes = [
            {"p": f"P{n}", "quote": quote, "says": "More people stopped.", "own": True},
            {"p": f"P{row[1]}", "quote": row[2], "says": "", "own": True},
        ]
        yield json.dumps({"notes": notes, "missing": ["cost"]})

    monkeypatch.setattr(agent, "generate", generate)
    monkeypatch.setattr(papers, "generate", reads)

    def ask(*versions, question="Did the messages help?", sender=None, headers=None, **more):
        data = dict(
            question=question,
            route="default",
            modelVersion=routes()["default"].fingerprint,
            papers=[str(getattr(v, "pk", v)) for v in versions],
        )
        return (sender or d.client).post(
            "/api/papers/questions",
            {**data, **more},
            content_type="application/json",
            **(headers or {}),
        )

    d.ask, d.files = ask, files
    return d


def poll():
    pdf_files._enrolled = None
    async_to_sync(pdf_files.poll)()


def test_a_question_reads_the_pdf_and_cites_its_passages(desk):
    d = desk
    version = d.add("trial.pdf", d.files.trial)
    made = d.ask(version)
    assert made.status_code == 202, made.content
    # The question may come before the file was read.
    assert LibraryPaper.objects.get().state == "waiting"
    turn = d.step()
    assert (turn.status, turn.mode, turn.searches) == ("complete", "chat", [])
    assert turn.answer == "They were more likely to stop [1]."
    (source,) = turn.sources
    assert (source["kind"], source["title"], source["file"]) == (FILE, samples.TITLE, "trial.pdf")
    assert source["excerpt"].startswith("People who work at night") and source["url"] == ""
    (entry,) = turn.plan["reading"]["papers"]
    assert (entry["state"], entry["version"], entry["file"]) == (
        "whole",
        str(version.pk),
        "trial.pdf",
    )
    assert entry["notes"][0]["quote"] == "64 of 206 people with messages (31%)"
    assert turn.plan["reading"]["cites"] == {"1": [1]}
    ((stage, text),) = d.read
    assert stage == "read1" and "Table 1. People who had stopped" in text
    ((system, messages),) = d.sent
    assert paper_questions.GUIDE in system and papers.GUIDE in system
    assert papers.BLANK not in system and "blank" not in entry
    (shown,) = json.loads(messages[-1]["content"])["records"]
    # The model of the answer gets the notes, without identifiers of the file.
    assert shown["notes"][0]["cite"] == "1:1" and "excerpt" not in shown
    assert str(version.pk) not in messages[-1]["content"]


def test_the_paper_opens_beside_the_answer_for_those_who_can_open_the_file(desk):
    d = desk
    version = d.add("trial.pdf", d.files.trial)
    d.ask(version)
    turn = d.step()
    path = f"/api/runs/{turn.pk}/papers/1"
    shown = d.client.get(path).json()["paper"]
    assert shown["file"] == dict(version=str(version.pk), number=1, pages=1, name="trial.pdf")
    n = str(turn.plan["reading"]["papers"][0]["notes"][0]["p"])
    page, left, top, right, bottom = shown["places"][n][0]
    assert page == 1 and left < right and top < bottom
    data = d.client.get(f"/api/files/versions/{version.pk}?view=1")
    assert data.status_code == 200 and data.content == d.files.trial
    stranger = Client()
    stranger.force_login(User.objects.create_user("stranger"))
    assert stranger.get(path).status_code == 404
    # A deleted file takes its text along. The answer keeps the passages that it cites.
    LibraryFile.objects.get(name="trial.pdf").delete()
    assert d.client.get(path).json() == {"paper": None}
    turn.refresh_from_db()
    assert "64 of 206" in turn.plan["reading"]["papers"][0]["notes"][0]["text"]


def test_a_follow_up_keeps_what_the_last_answer_cited(desk):
    d = desk
    version = d.add("trial.pdf", d.files.trial)
    thread = d.ask(version).json()["thread"]
    first = d.step()
    assert d.ask(version, question="And after a year?", thread=thread).status_code == 202
    d.answer = "No longer [1:2]."
    second = d.step()
    assert second.status == "complete" and second.thread_id == first.thread_id
    system, messages = d.sent[-1]
    assert papers.AGAIN in system and len(messages) == 3
    notes = second.plan["reading"]["papers"][0]["notes"]
    assert [n["id"] for n in notes] == [1, 2]


def test_several_papers_and_one_that_can_not_be_read(desk):
    d = desk
    versions = [d.add(f"{k}.pdf", getattr(d.files, k)) for k in ("trial", "scan", "other")]
    d.ask(*versions)
    turn = d.step()
    assert turn.status == "complete"
    states = [(e["state"], e.get("why")) for e in turn.plan["reading"]["papers"]]
    assert states == [("whole", None), ("out", "scan"), ("whole", None)]
    assert [s["title"] for s in turn.sources][::2] == [
        samples.TITLE,
        "Phone calls and smoking cessation in night nurses",
    ]
    assert sorted(stage for stage, _ in d.read) == ["read1", "read3"]


def test_pdfs_share_one_deadline(desk, monkeypatch):
    d = desk
    versions = [d.add(f"{n}.pdf", d.files.trial) for n in range(3)]
    monkeypatch.setattr(paper_questions, "OPENING", 0.3)

    async def ready(pk):
        if pk != versions[0].pk:
            await asyncio.sleep(30)
        return LibraryPaper(version_id=pk, pages=1, title=samples.TITLE, content={"blocks": []})

    monkeypatch.setattr(pdf_files, "ready", ready)
    turn = SimpleNamespace(
        plan={"pdfs": [paper_questions.item(v, n) for n, v in enumerate(versions, 1)]},
        sources=[{}] * 3,
    )
    monkeypatch.setattr(
        paper_questions,
        "still_open",
        lambda turn, about: next(v for v in versions if str(v.pk) == about["version"]),
    )
    began = monotonic()
    async_to_sync(paper_questions.load)(turn)
    assert monotonic() - began < 5
    assert [p.get("problem") for p in turn.plan["pdfs"]] == [None, "slow", "slow"]


def test_pages_without_text_are_named(desk):
    d = desk
    d.ask(d.add("trial.pdf", samples.paper(scanned=True)))
    turn = d.step()
    (entry,) = turn.plan["reading"]["papers"]
    assert entry["state"] == "whole" and entry["blank"] == [entry["pages"]]
    ((system, messages),) = d.sent
    assert papers.BLANK in system
    (shown,) = json.loads(messages[-1]["content"])["records"]
    assert shown["pagesWithoutText"] == entry["blank"]


def test_a_pdf_without_text_is_refused_with_the_reason(desk):
    d = desk
    version = d.add("scan.pdf", d.files.scan)
    # Asked before it was read, the question stops with the reason.
    d.ask(version)
    turn = d.step()
    assert turn.status == "failed" and "no text" in turn.notice and not d.sent
    # Afterwards it isn't even accepted.
    refused = d.ask(version)
    assert (
        refused.status_code == 409 and "scan.pdf: Solvio found no text" in refused.json()["error"]
    )


def test_who_may_ask_about_which_file(desk):
    d = desk
    version = d.add("trial.pdf", d.files.trial)
    stranger = Client()
    stranger.force_login(User.objects.create_user("stranger"))
    assert d.ask(version, sender=stranger).status_code == 404
    assert d.ask(version, headers=d.headers).status_code == 404
    assert d.ask(d.add("table.csv", b"a,b\n1,2\n")).status_code == 404
    other = Project.objects.create(owner=d.user, title="Other")
    moved = d.add("other.pdf", d.files.other, project=str(other.pk))
    assert d.ask(moved).status_code == 404
    assert d.ask(*[version] * 6).status_code == 400
    assert not Turn.objects.filter(plan__has_key="pdfs").exists()
    d.ask(version)
    LibraryFile.objects.filter(name="trial.pdf").update(deleted="2024-01-01T00:00Z")
    turn = d.step()
    assert turn.status == "failed" and "no longer available" in turn.notice and not d.read


def test_not_with_the_restricted_profile(desk, monkeypatch):
    version = desk.add("trial.pdf", desk.files.trial)
    monkeypatch.setattr(pdf_files, "supported", lambda: False)
    assert desk.ask(version).status_code == 403
    files = desk.client.get("/api/files").json()["files"]
    assert not any("paper" in f for f in files)


def test_a_row_that_was_hard_to_tell_apart_is_marked(desk):
    d = desk
    version = d.add("trial.pdf", d.files.trial)
    poll()
    row = LibraryPaper.objects.get()
    for block in row.content["blocks"]:
        for line in block.get("rows", ()):
            line["u"] = 1
    row.save()
    d.answer = "It was 26% [1:2]."
    d.ask(version)
    turn = d.step()
    first, second = turn.plan["reading"]["papers"][0]["notes"]
    assert second["check"] and "check" not in first
    system, messages = d.sent[-1]
    assert papers.UNSURE in system
    (shown,) = json.loads(messages[-1]["content"])["records"]
    assert shown["notes"][1]["uncertainRow"] and "uncertainRow" not in shown["notes"][0]


def test_an_answer_about_a_pdf_is_never_shared_with_a_lab(desk):
    d = desk
    version = d.add("trial.pdf", d.files.trial)
    d.ask(version)
    turn = d.step()
    assert shared_chats.entry(turn, SimpleNamespace(pk=None), {PUBMED: "NCBI", FILE: "x"}) is None


# Papers that a search found


SOURCES = [
    record(1, doi=samples.DOI, uid="PMC1", title=samples.TITLE),
    record(2, doi=OTHER.upper(), title="Phone calls and smoking cessation in night nurses"),
    record(3, title="Sleep and smoking in truck drivers"),
]


@pytest.fixture
def found(desk, monkeypatch, settings):
    """A question whose search finds three papers. One has an open copy."""
    d = desk
    settings.SEARCH_SERVICES = {PUBMED: "NCBI", "PubMed Central": "Europe PMC"}
    d.fetched, d.searched = [], []

    async def prepare(mode, question, *args):
        d.searched.append(question)
        return {"terms": ["smoking"], "sources": [PUBMED]}

    async def retrieve(*args, **options):
        found = [{"kind": PUBMED, "query": "smoking", "count": 3, "kept": 3}]
        return found, json.loads(json.dumps(SOURCES))

    async def fetch(uid, record):
        d.fetched.append(uid)
        body = BODY.replace(
            "At 6 months, 64 of 206 people with calls",
            "At 6 months, 64 of 206 people with messages",
        )
        return articles(wrap(body, uid=uid))[uid], "NCBI"

    monkeypatch.setattr(agent, "prepare", prepare)
    monkeypatch.setattr(evidence, "retrieve", retrieve)
    monkeypatch.setattr(papers, "fetch", fetch)

    def research(**more):
        data = dict(
            question="Do evening messages help shift workers to stop smoking?", mode="research"
        )
        made = d.client.post("/api/chat", {**data, **more}, content_type="application/json")
        assert made.status_code == 202, made.content
        return d.step()

    def update(turn, *added, **more):
        data = dict(
            turn=str(turn.pk),
            route="default",
            modelVersion=routes()["default"].fingerprint,
            papers=[dict(source=n, version=str(v.pk)) for n, v in added],
        )
        return d.client.post(
            "/api/papers/updates", {**data, **more}, content_type="application/json"
        )

    d.research, d.update = research, update
    return d


def states(turn):
    return [(e["source"], e["state"]) for e in turn.plan["reading"]["papers"]]


def test_your_copy_comes_before_the_archives(found):
    d = found
    d.add("trial.pdf", d.files.trial)
    poll()
    turn = d.research()
    assert turn.status == "complete", turn.notice
    first, second, third = turn.plan["reading"]["papers"]
    assert first["state"] == "whole" and first["file"] == "trial.pdf" and "service" not in first
    assert d.fetched == []
    assert second["state"] == third["state"] == "abstract" and "version" not in second


def test_without_a_copy_the_archive_is_asked(found):
    turn = found.research()
    assert found.fetched == ["PMC1"]
    entry = turn.plan["reading"]["papers"][0]
    assert entry["service"] == "NCBI" and "version" not in entry


def test_a_copy_that_disappears_falls_back_to_the_archive(found, monkeypatch):
    d = found
    d.add("trial.pdf", d.files.trial)
    poll()
    monkeypatch.setattr(paper_questions, "still_open", lambda turn, about: None)
    turn = d.research()
    entry = turn.plan["reading"]["papers"][0]
    assert d.fetched == ["PMC1"] and entry["state"] == "whole" and "file" not in entry


def test_a_manuscript_that_cites_a_paper_is_not_that_paper(found):
    d = found
    # Its first DOI is the one of a paper that it discusses.
    d.add("draft.pdf", samples.paper(title="A plan for a survey of canteens at night"))
    poll()
    turn = d.research()
    entry = turn.plan["reading"]["papers"][0]
    assert entry["service"] == "NCBI" and "version" not in entry
    version = LibraryPaper.objects.get().pk
    status = f"/api/papers/files/{version}?turn={turn.pk}&source=1"
    assert d.client.get(status).json()["paper"]["same"] is False


def test_only_the_newest_version_of_a_file_is_used(found):
    d = found
    old = d.add("trial.pdf", d.files.trial)
    poll()
    d.add("trial.pdf", d.files.other, previous=str(old.pk))
    poll()
    turn = d.research()
    first, second, _ = turn.plan["reading"]["papers"]
    assert first["service"] == "NCBI" and "version" not in first
    assert (second["file"], second["number"]) == ("trial.pdf", 2)


def test_the_activity_log_names_a_pdf_that_solvio_found(found, monkeypatch):
    d, logged = found, []
    monkeypatch.setattr(paper_questions, "log", lambda *args: logged.append(args))
    version = d.add("trial.pdf", d.files.trial)
    poll()
    d.research()
    assert logged == [(None, d.user, "ask", version.file, version)]
    # A file that a person names is in the log once.
    logged.clear()
    d.ask(version)
    d.step()
    assert len(logged) == 1


def test_adding_a_pdf_updates_the_answer(found):
    d = found
    first = d.research()
    assert states(first) == [(1, "whole"), (2, "abstract"), (3, "abstract")]
    copies = f"/api/papers/copies/{first.pk}"
    assert d.client.get(copies).json() == {"copies": [], "supported": True}
    version = d.add("nurses.pdf", d.files.other, folder="Papers")
    status = f"/api/papers/files/{version.pk}?turn={first.pk}&source=2"
    assert d.client.get(status).json()["paper"] == {"state": "waiting", "pages": None}
    poll()
    shown = d.client.get(status).json()["paper"]
    assert shown["state"] == "ready" and shown["same"] is True
    assert d.client.get(status.replace("source=2", "source=3")).json()["paper"]["same"] is False
    # Solvio also finds a copy that came to Files in another way.
    assert d.client.get(copies).json()["copies"] == [
        dict(source=2, version=str(version.pk), name="nurses.pdf", number=1, pages=1)
    ]
    d.read.clear()
    d.answer = "Both messages [1:1] and calls [2:1] helped."
    assert d.update(first, (2, version)).status_code == 202
    second = d.step()
    assert second.status == "complete", second.notice
    assert states(second) == [(1, "whole"), (2, "whole"), (3, "abstract")]
    # Only the added paper is read, and nothing is searched again.
    assert [stage for stage, _ in d.read] == ["read2"] and len(d.searched) == 1
    assert (second.question, second.mode) == (first.question, first.mode)
    assert second.sources == first.sources and second.searches == first.searches
    assert second.plan["updateOf"] == str(first.pk)
    assert second.plan["reading"]["cites"] == {"1": [1], "2": [1]}
    system, messages = d.sent[-1]
    # The model doesn't see the answer that it replaces.
    assert len(messages) == 1 and "added their own copies of\nrecord 2" in system
    first.refresh_from_db()
    assert first.answer and states(first)[1] == (2, "abstract")
    # The updated answer has read it, so it can't be added again.
    assert d.update(second, (2, version)).status_code == 409


def test_an_update_of_a_follow_up_knows_the_earlier_questions(found):
    d = found
    first = d.research()
    second = d.research(
        question="What about people who work at night?", thread=str(first.thread_id)
    )
    version = d.add("nurses.pdf", d.files.other)
    d.update(second, (2, version))
    third = d.step()
    assert third.status == "complete"
    _, messages = d.sent[-1]
    assert [m["content"] for m in messages[:-1] if m["role"] == "user"] == [first.question]


def test_a_follow_up_uses_the_added_paper_again(found):
    d = found
    first = d.research()
    # A copy whose own DOI doesn't match, which the researcher confirmed.
    version = d.add("drivers.pdf", d.files.other)
    d.update(first, (3, version))
    second = d.step()
    assert states(second)[2] == (3, "whole")

    d.read.clear()
    third = d.research(question="How large was the effect in [3]?", thread=str(first.thread_id))
    assert third.status == "complete" and [s for s, _ in d.read] == ["read3"]
    assert len(d.searched) == 1
    assert third.plan["reading"]["papers"][2]["file"] == "drivers.pdf"


@pytest.mark.parametrize("how", ["read", "unknown", "twice", "stranger", "source off", "scan"])
def test_what_can_not_be_updated(found, settings, how):
    d = found
    first = d.research()
    version = d.add("nurses.pdf", d.files.scan if how == "scan" else d.files.other)
    poll()
    added = [(2, version)]
    if how == "read":
        added = [(1, version)]
    elif how == "unknown":
        added = [(9, version)]
    elif how == "twice":
        added *= 2
    elif how == "stranger":
        d.client.force_login(User.objects.create_user("stranger"))
    elif how == "source off":
        settings.SEARCH_SERVICES = {}
    refused = d.update(first, *added)
    assert refused.status_code == (404 if how == "stranger" else 409)
    if how == "scan":
        assert "no text" in refused.json()["error"]
    assert Turn.objects.filter(plan__has_key="updateOf").count() == 0


def test_the_worker_stops_an_update_after_the_file_was_removed(found):
    d = found
    first = d.research()
    version = d.add("nurses.pdf", d.files.other)
    d.update(first, (2, version))
    LibraryFile.objects.get(name="nurses.pdf").delete()
    turn = async_to_sync(worker.claim)()
    async_to_sync(worker.execute)(turn)
    turn.refresh_from_db()
    assert turn.status == "failed" and "no longer available" in turn.notice


@pytest.fixture
def ranked(found, monkeypatch):
    """The same search with more matches in PubMed than the answer used."""
    d = found
    d.linked, d.gone = [], False
    rows = [
        dict(pmid=str(n), match=match, flagged=flagged, citation=None)
        for n, match, flagged in (
            (1, "title", False),
            (71, "title", False),
            (72, "sentence", True),
            (73, "partial", False),
            (74, "distributed", False),
        )
    ]

    async def retrieve(*args, **options):
        trace = {"kind": PUBMED, "query": "smoking", "count": 9, "kept": 3, "topicScreen": rows}
        return [trace], json.loads(json.dumps(SOURCES))

    async def link(kind, ids, **options):
        d.linked.append(ids)
        assert project_papers.identifiers(kind, ids) == ids
        if d.gone == "broken":
            raise ValueError("Unexpected reply")
        trace = {"kind": kind, "query": ",".join(ids), "count": len(ids), "kept": len(ids)}
        return trace, [] if d.gone else [record(int(n), uid=f"PMC{n}") for n in ids]

    monkeypatch.setattr(evidence, "retrieve", retrieve)
    monkeypatch.setattr(evidence, "retrieve_link", link)

    def more(turn, **data):
        chosen = dict(
            turn=str(turn.pk), route="default", modelVersion=routes()["default"].fingerprint
        )
        return d.client.post(
            "/api/papers/more", {**chosen, **data}, content_type="application/json"
        )

    d.more = more
    return d


def test_reading_more_papers_goes_on_with_the_same_search(ranked):
    d = ranked
    first = d.research()
    d.read.clear()
    made = d.more(first)
    assert made.status_code == 202, made.content
    d.answer = "Others found the same [4:1]."
    turn = d.step()
    assert turn.status == "complete", turn.notice
    # Papers with a correction notice or a weak match aren't read.
    assert d.linked == [["71", "74"]] and len(d.searched) == 1
    assert states(turn)[-2:] == [(4, "whole"), (5, "whole")]
    # The first answer's papers keep their numbers and notes, and aren't read again.
    assert turn.sources[:3] == first.sources and [stage for stage, _ in d.read] == [
        "read4",
        "read5",
    ]
    old, new = (t.plan["reading"]["papers"][0]["notes"] for t in (first, turn))
    assert [n["quote"] for n in new] == [n["quote"] for n in old]
    assert turn.searches[-1]["focus"] == "More papers" and turn.searches[-1]["citations"] == [4, 5]
    assert turn.plan["reading"]["cites"] == {"4": [1]} and turn.plan["updateOf"] == str(first.pk)
    system, _ = d.sent[-1]
    assert "records 4, 5 are new" in system
    # Nothing is left after that.
    assert "no more papers" in d.more(turn).json()["error"]


def test_more_papers_than_one_request_can_name(ranked, monkeypatch):
    d = ranked
    monkeypatch.setitem(paper_questions.TOOLS, PUBMED, replace(TOOLS[PUBMED], limit=1))
    first = d.research()
    assert d.more(first).status_code == 202
    turn = d.step()
    assert turn.status == "complete", turn.notice
    assert d.linked == [["71"], ["74"]] and states(turn)[-2:] == [(4, "whole"), (5, "whole")]
    assert [t["citations"] for t in turn.searches[-2:]] == [[4], [5]]


def test_access_that_ends_stops_the_question(ranked, monkeypatch):
    d = ranked
    first = d.research()

    async def changed(*args, **options):
        raise AccessChanged

    monkeypatch.setattr(evidence, "retrieve_link", changed)
    assert d.more(first).status_code == 202
    turn = d.step()
    assert turn.status == "stopped" and turn.notice == "Workspace access changed."


def test_a_lab_that_reviews_searches_reads_no_more_papers(ranked, monkeypatch):
    d = ranked
    first = d.research()
    access = SearchAccess(enabled_services(None), frozenset({PUBMED}))
    monkeypatch.setattr(paper_questions, "search_access", lambda lab: access)
    refused = d.more(first)
    assert refused.status_code == 409 and "settings don’t allow" in refused.json()["error"]


def test_papers_that_one_question_had_no_room_for_come_first(ranked, settings):
    d = ranked
    first = d.research()
    plan = first.plan
    plan["reading"]["papers"][0].update(state="abstract", why="limit", notes=[])
    Turn.objects.filter(pk=first.pk).update(plan=plan)
    settings.PAPERS_PER_QUESTION = 1
    d.fetched.clear()
    assert d.more(first).status_code == 202
    turn = d.step()
    assert turn.status == "complete" and d.linked == []
    assert states(turn)[0] == (1, "whole") and len(turn.sources) == 3


def test_a_search_that_fails_says_so(ranked):
    d = ranked
    first = d.research()
    d.gone = True
    assert d.more(first).status_code == 202
    turn = d.step()
    assert turn.status == "failed" and "didn’t return the next papers" in turn.notice
    d.gone = "broken"
    assert d.more(first).status_code == 202
    turn = d.step()
    assert turn.status == "failed" and "didn’t return the next papers" in turn.notice
    # As many as one answer can hold.
    ids = [str(n) for n in range(1, paper_questions.SOURCES + 1)]
    assert project_papers.identifiers(PUBMED, ids) == ids
    other = Client()
    other.force_login(User.objects.create_user("another", password="x"))
    path = "/api/papers/more"
    data = dict(turn=str(first.pk), route="default", modelVersion=routes()["default"].fingerprint)
    assert other.post(path, data, content_type="application/json").status_code == 404
