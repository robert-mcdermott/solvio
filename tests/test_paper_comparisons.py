"""Tables that ask the same questions of many papers. Every paper and result here is made up."""

import asyncio
import json
import re
import shutil
from datetime import timedelta

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone

from solvio import agent, paper_comparisons, papers, pdf_files, worker
from solvio.budget import BudgetDenied
from solvio.catalog import routes
from solvio.models import Conversation, OpenArticle, Paper, Project, Turn
from solvio.providers import ProviderError, RateLimited
from solvio.search_policy import enabled_services
from solvio.sources import FILE, GEO, PUBMED
from tests import pdf_samples as samples
from tests.test_file_spaces import store  # noqa: F401
from tests.test_lab_compute import shared  # noqa: F401
from tests.test_papers import BODY, Service, note, paper, record
from tests.test_pictures import desk as pictures_desk  # noqa: F401

pytestmark = pytest.mark.django_db
ASK = "Do calls help people to stop smoking?"
PEOPLE, SMOKE = "How many people took part?", "How many were smoke-free at 6 months?"
COLUMNS = [dict(id="f1", name=PEOPLE, ask=PEOPLE), dict(id="f2", name=SMOKE, ask=SMOKE)]


def number(text, words):
    return re.search(rf"^P(\d+) .*{re.escape(words)}", text, re.M)[1]


def row(column, value, *evidence):
    return dict(column=column, value=value, evidence=[dict(p=p, quote=q) for p, q in evidence])


def usual(text, wanted):
    """What a careful model finds in the made-up paper, or in its abstract."""
    if "Smoke-free at each visit" not in text:
        return [row(c["column"], None) for c in wanted]
    people = number(text, "We assigned 412 people")
    smoke = number(text, "6 months |") if "6 months |" in text else number(text, "6 months")
    answers = {
        PEOPLE: ("412 people", (f"P{people}", "We assigned 412 people at random")),
        SMOKE: ("64 (31%) with calls, 45 (22%) without", (smoke, "6 months | 64 (31%) | 45 (22%)")),
    }
    return [row(c["column"], *answers.get(c["question"], (None,))) for c in wanted]


@pytest.fixture
def desk(pictures_desk, monkeypatch):  # noqa: F811
    d = pictures_desk
    d.service = Service(monkeypatch)
    d.calls, d.replies, d.columns = [], {}, None
    monkeypatch.setattr(papers, "PAUSE", 0)

    async def reads(system, messages, *, stage, **options):
        text = messages[0]["content"]
        d.calls.append((stage, system, text))
        reply = d.replies.get(stage)
        if isinstance(reply, list) and reply and not isinstance(reply[0], dict):
            reply = reply.pop(0)
        if callable(reply):
            reply = reply(text)
            if asyncio.iscoroutine(reply):
                reply = await reply
        if isinstance(reply, BaseException):
            raise reply
        if reply is None:
            reply = usual(text, json.loads(text.partition("\n<paper>")[0])["columns"])
        yield reply if isinstance(reply, str) else json.dumps(dict(cells=reply))

    async def suggests(system, messages, *, stage, **options):
        d.calls.append((stage, system, messages[0]["content"]))
        if isinstance(d.columns, Exception):
            raise d.columns
        yield json.dumps(dict(columns=d.columns))

    monkeypatch.setattr(papers, "generate", reads)
    monkeypatch.setattr(paper_comparisons, "generate", suggests)

    def answer(count=3, *, sources=None, lab=d.lab, **fields):
        """A finished answer that rests on some papers."""
        thread = Conversation.objects.create(owner=d.user, lab=lab, title="Calls")
        route = routes()["default"]
        return Turn.objects.create(
            **{
                **dict(
                    thread=thread,
                    question=ASK,
                    mode="research",
                    provider=route.provider,
                    model=route.model,
                    route=route.id,
                    route_fingerprint=route.fingerprint,
                    status="complete",
                    answer="Calls help [1].",
                    sources=sources or [record(n, uid=f"PMC{n}") for n in range(1, count + 1)],
                ),
                **fields,
            }
        )

    def compare(turn, chosen=None, fields=(PEOPLE, SMOKE), sender=None, **more):
        picks = chosen or [
            dict(turn=str(turn.pk), source=n) for n in range(1, len(turn.sources) + 1)
        ]
        data = dict(
            question=ASK,
            route="default",
            modelVersion=routes()["default"].fingerprint,
            thread=str(turn.thread_id) if turn else None,
            papers=picks,
            fields=list(fields),
        )
        made = (sender or d.client).post(
            "/api/papers/comparisons",
            {**data, **more},
            content_type="application/json",
            **(d.headers if sender is None else {}),
        )
        return made

    def change(turn, sender=None, **data):
        return (sender or d.client).post(
            f"/api/papers/comparisons/{turn.pk}",
            data,
            content_type="application/json",
            **(d.headers if sender is None else {}),
        )

    def table(count=3, **more):
        made = compare(answer(count), **more)
        assert made.status_code == 202, made.content
        return d.step()

    d.answer_with, d.compare, d.change, d.table = answer, compare, change, table
    return d


def cells(turn):
    return {
        n: {k: c.get("value") or c["state"] for k, c in found.items()}
        for n, found in turn.plan["comparison"]["cells"].items()
    }


FOUND = {"f1": "412 people", "f2": "64 (31%) with calls, 45 (22%) without"}


def test_every_paper_answers_the_same_questions(desk):
    d = desk
    sources = [record(1, uid="PMC1", authors="Smith J, Lee K", detail="A Journal · 2020")]
    sources += [record(2, uid="PMC2"), record(3)]
    made = d.compare(d.answer_with(sources=sources))
    assert made.status_code == 202 and made.json()["question"] == f"Compare 3 papers: {ASK}"
    turn = d.step()
    assert (turn.status, turn.mode, turn.notice) == ("complete", "chat", "")
    assert cells(turn) == {"1": FOUND, "2": FOUND, "3": {"f1": "absent", "f2": "absent"}}
    entries = turn.plan["reading"]["papers"]
    assert [e["state"] for e in entries] == ["whole", "whole", "abstract"]
    first = entries[0]["notes"]
    assert [n["quote"] for n in first] == [
        "We assigned 412 people at random",
        "6 months | 64 (31%) | 45 (22%)",
    ]
    assert first[0]["says"] == f"{PEOPLE} 412 people" and first[1]["kind"] == "row"
    lines = turn.answer.splitlines()
    assert lines[0] == f"| Paper | {PEOPLE} | {SMOKE} |"
    assert lines[2].startswith("| Smith et al. · A Journal · 2020 [1] | 412 people [1] | 64 (31%)")
    assert lines[4] == "| Paper 3 [3] | Only the abstract was read | Only the abstract was read |"
    # Each citation of the answer opens the passage behind its cell.
    assert turn.plan["reading"]["cites"] == {"1": [None, 1, 2], "2": [None, 1, 2]}
    assert turn.retrieval is None and "recovered" not in turn.plan
    assert {uid for _, uid in d.service.asked} == {"PMC1", "PMC2"}
    # No search ran, and every call is counted once.
    assert turn.searches == []
    stages = [c["stage"] for c in turn.usage]
    assert len(stages) == len(set(stages))


def test_the_model_suggests_columns_that_fit_the_question(desk):
    d = desk
    d.columns = [dict(name="People", ask=PEOPLE), dict(name="People", ask="Again?"), "x"]
    d.columns += [dict(name="Smoke-free", ask=SMOKE)]
    turn = d.table(2, fields=())
    named = [(f["id"], f["name"], f["ask"], f["by"]) for f in turn.plan["comparison"]["fields"]]
    assert named == [("f1", "People", PEOPLE, "model"), ("f2", "Smoke-free", SMOKE, "model")]
    assert cells(turn)["1"] == FOUND
    stage, system, text = d.calls[0]
    assert stage == "tableColumns" and ASK in text and "Paper 2" in text
    # General columns are better than none.
    d.columns = ProviderError("down")
    turn = d.table(2, fields=())
    assert [f["name"] for f in turn.plan["comparison"]["fields"]][:2] == ["Compared", "People"]


def test_a_value_needs_its_passage_and_its_numbers():
    content = paper()
    p = note(content, "We assigned 412 people")["p"]
    found = papers.passages(content)
    table = next(n for n, x in found.items() if x["text"].startswith("6 months |"))
    fields = [dict(id=f"f{n}", name=f"Column {n}") for n in range(1, 9)]
    quote = "We assigned 412 people at random, 206 to each group"
    reply = [
        row("f1", "412 people", (p, quote)),
        # A number that the passage doesn't have, and a quote that isn't in the paper.
        row("f2", "418 people", (p, quote)),
        row("f3", "412 people", (p, "412 persons were assigned")),
        row("f4", "Not reported"),
        row("f5", None),
        # The columns of a table row belong to it. The name of a column also names it.
        row("Column 6", "31% with calls at 6 months", (f"P{table}", "6 months | 64 (31%)")),
        row("f7", "None of the 412 people dropped out", (p, quote)),
        row("f1", "206 people", (p, quote)),
        row("f99", "x", (p, quote)),
        "no row",
    ]
    cells, missed = paper_comparisons.filled(
        "Here: " + json.dumps(dict(cells=reply)), fields, content
    )
    assert set(missed) == {"f2", "f3", "f8"}
    assert cells["f1"]["value"] == "412 people" and cells["f7"]["value"].startswith("None of")
    assert cells["f4"] == cells["f5"] == dict(state="absent", notes=[])
    assert cells["f6"]["notes"][0]["kind"] == "row"

    lower = paper(body=BODY.replace("We assigned 412 people", "Pressure changed by −412 units. We"))
    p = note(lower, "Pressure changed by")["p"]
    reply = [
        row("f1", "412 units", (p, "changed by −412 units")),
        row("f2", "−412 units", (p, "412 units")),
    ]
    cells, missed = paper_comparisons.filled(json.dumps(dict(cells=reply)), fields[:2], lower)
    assert "−412" in missed["f1"] and cells["f2"]["notes"][0]["quote"] == "−412 units"
    with pytest.raises(ValueError):
        paper_comparisons.filled("[]", fields, content)


def test_an_interval_keeps_its_brackets_in_the_answer(desk):
    turn = desk.table(2)
    cell = turn.plan["comparison"]["cells"]["1"]["f2"]
    cell["value"] = "5.26 [−3.52, 14.05] | p = 0.2"
    text, _ = paper_comparisons.written(turn)
    # In square brackets it would read as a citation.
    assert "| 5.26 (−3.52, 14.05) p = 0.2 [1] |" in text


def test_a_value_can_rest_on_several_rows():
    content = paper()
    fields = [dict(id="f1", name="All visits")]
    found = papers.passages(content)
    rows = [(f"P{n}", x["text"]) for n, x in found.items() if x["kind"] == "row"]
    first = note(content, "We assigned 412 people")
    three = [(first["p"], "We assigned 412 people")] * 3
    value = f"412 people; {rows[-1][1]}"
    cells, missed = paper_comparisons.filled(
        json.dumps(dict(cells=[row("f1", value, *three, rows[-1])])), fields, content
    )
    assert not missed and len(cells["f1"]["notes"]) == 2


def test_a_doubtful_cell_is_asked_again_and_then_left_out(desk):
    d = desk

    def wrong(text):
        p = number(text, "We assigned 412 people")
        return [
            row("f1", "500 people", (p, "We assigned 412 people at random")),
            row("f2", "31% with calls", (p, "no such words in here at all")),
        ]

    def better(text):
        why = ["Not in the passages you named: 500", "The quote is not in the passage"]
        assert json.loads(text.partition("\n<paper>")[0])["columns"] == [
            dict(column=c["id"], name=c["name"], question=c["ask"], problem=p)
            for c, p in zip(COLUMNS, why, strict=True)
        ]
        return [usual(text, [dict(column="f1", question=PEOPLE)])[0], wrong(text)[1]]

    d.replies = {"table1": wrong, "table1n4": better}
    turn = d.table(2)
    assert cells(turn)["1"] == {"f1": "412 people", "f2": "unchecked"}
    again = next(system for stage, system, _ in d.calls if stage == "table1n4")
    assert again.startswith(paper_comparisons.FILL + paper_comparisons.AGAIN)
    assert "Couldn’t be matched with the paper" in turn.answer


def test_a_comparison_of_twenty_papers_goes_on_after_a_restart(desk, monkeypatch):
    d = desk
    started = []

    async def stop(text):
        started.append(1)
        await asyncio.sleep(60)

    # Two workers are lost in the middle of the table.
    d.replies = {"table8": stop, "table9": stop, "table10": stop}
    made = d.compare(d.answer_with(20))
    assert made.status_code == 202

    async def killed():
        turn = await worker.claim()
        job = asyncio.create_task(worker.execute(turn))
        async with asyncio.timeout(20):
            while len(started) < 3:
                await asyncio.sleep(0.01)
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)

    async_to_sync(killed)()
    turn = Turn.objects.get(pk=made.json()["id"])
    assert turn.status == "running" and len(cells(turn)) == 7
    assert turn.answer == "" and turn.retrieval == {"comparison": 1}
    d.replies = {}
    Turn.objects.filter(pk=turn.pk).update(started=timezone.now() - timedelta(minutes=5))
    async_to_sync(worker.expire)()
    turn.refresh_from_db()
    assert turn.started is None and turn.status == "running"
    read = len(d.calls)
    turn = d.step()
    assert turn.status == "complete" and cells(turn) == {str(n): FOUND for n in range(1, 21)}
    # Only the 13 papers that were left were read.
    assert len(d.calls) - read == 13
    assert len(d.service.asked) == 20


def test_a_worker_that_is_shut_down_hands_the_table_on(desk):
    d = desk
    made = d.compare(d.answer_with(4))
    started = []

    async def stop(text):
        started.append(1)
        await asyncio.sleep(60)

    d.replies = {"table2": stop, "table3": stop, "table4": stop}

    async def shutdown():
        turn = await worker.claim()
        job = asyncio.create_task(worker.work(turn))
        async with asyncio.timeout(20):
            while len(started) < 3:
                await asyncio.sleep(0.01)
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        await worker.shutdown_job(turn)

    async_to_sync(shutdown)()
    turn = Turn.objects.get(pk=made.json()["id"])
    assert (turn.status, turn.started, turn.stage) == ("running", None, "Resuming after a restart")
    assert list(cells(turn)) == ["1"] and turn.plan["comparison"]["restarts"] == 1
    d.replies = {}
    turn = d.step()
    assert turn.status == "complete" and "restarts" not in turn.plan["comparison"]


def test_a_long_table_takes_several_turns_at_the_queue(desk, monkeypatch):
    d = desk
    monkeypatch.setattr(paper_comparisons, "STARTS", -1)
    turn = d.table(3)
    # No paper could start in this turn, so the table waits for the next one.
    assert (turn.status, turn.started) == ("running", None)
    monkeypatch.setattr(paper_comparisons, "STARTS", 90)
    assert d.step().status == "complete"


def test_a_paper_that_takes_too_long_gets_another_try(desk, monkeypatch):
    d = desk
    monkeypatch.setattr(paper_comparisons, "ENDS", 0.6)

    async def slow(text):
        await asyncio.sleep(30)

    d.replies = {"table2": slow}
    turn = d.table(2)
    assert turn.status == "running" and list(cells(turn)) == ["1"]
    assert turn.plan["reading"]["papers"][1]["tries"] == 1
    d.replies = {}
    turn = d.step()
    assert turn.status == "complete" and cells(turn)["2"] == FOUND


@pytest.mark.parametrize(
    ("failure", "why", "notice"),
    [
        (RateLimited(), "busy", "the model was busy"),
        (ProviderError("down"), "model", "the model couldn’t read it"),
        ("not JSON", "model", "the model couldn’t read it"),
    ],
)
def test_a_paper_that_could_not_be_read_can_be_continued(desk, failure, why, notice):
    d = desk
    d.replies = {f"table2{n}": failure for n in ("", *(f"n{i}" for i in range(2, 13)))}
    turn = d.table(3)
    assert turn.status == "complete" and set(cells(turn)) == {"1", "3"}
    assert turn.plan["reading"]["papers"][1]["why"] == why
    assert turn.notice == f"One paper wasn’t read to the end because {notice}."
    assert "| Not read yet | Not read yet |" in turn.answer
    d.replies = {}
    more = d.change(turn, more=True)
    assert more.status_code == 202, more.content
    turn = d.step()
    assert (turn.status, turn.notice) == ("complete", "") and cells(turn)["2"] == FOUND
    assert "why" not in turn.plan["reading"]["papers"][1]
    assert d.change(turn, more=True).json()["error"] == "All papers were read."


def test_an_empty_budget_stops_the_table_and_keeps_what_it_has(desk):
    d = desk
    d.replies = {f"table{n}": BudgetDenied() for n in range(4, 9)}
    turn = d.table(8)
    assert turn.status == "complete" and {"1", "2", "3"} <= set(cells(turn)) != {"8"}
    assert "the lab budget is used up" in turn.notice
    d.replies = {f"table{n}": BudgetDenied() for n in range(1, 4)}
    turn = d.table(3)
    assert (turn.status, turn.answer) == ("failed", "")
    assert turn.notice.startswith("3 of 3 papers weren’t read to the end")


def test_a_text_that_cannot_be_had_leaves_the_abstract(desk):
    d = desk
    d.service.replies = {"NCBI": b"<html>", "EuropePMC": b"<html>"}
    sources = [record(1, uid="PMC1"), record(2, uid="PMC2", excerpt="")]
    made = d.compare(d.answer_with(sources=sources))
    assert made.status_code == 202
    turn = d.step()
    first, second = turn.plan["reading"]["papers"]
    # Each archive was asked twice for each paper before the abstract was used.
    assert len(d.service.asked) == 8
    assert (first["state"], first["why"]) == ("abstract", "failed")
    assert (second["state"], "tries" in second) == ("out", False)
    assert "| No text or abstract |" in turn.answer
    # The archive is back, so the whole text replaces what the abstract gave.
    d.service.replies = {}
    assert d.change(turn, more=True).status_code == 202
    turn = d.step()
    assert turn.plan["reading"]["papers"][0]["state"] == "whole" and cells(turn)["1"] == FOUND


def test_a_column_is_added_checked_and_removed(desk):
    d = desk
    turn = d.table(2, fields=(PEOPLE,))
    read = len(d.calls)
    marked = d.change(turn, cell="1:f1", checked=True).json()
    assert list(marked["comparison"]["checked"]) == ["1:f1"]
    assert d.change(turn, cell="1:f9", checked=True).status_code == 409
    assert d.change(turn, ask=PEOPLE).status_code == 409
    added = d.change(turn, ask=f"  {SMOKE} ")
    assert added.status_code == 202 and added.json()["id"] == str(turn.pk)
    # A table that is being filled can't be changed.
    assert d.change(turn, cell="2:f1", checked=True).status_code == 409
    assert d.change(turn, more=True).status_code == 409
    turn = d.step()
    assert turn.status == "complete" and cells(turn) == {"1": FOUND, "2": FOUND}
    # Only the new question was put to the stored papers.
    assert len(d.calls) - read == 2 and len(d.service.asked) == 2
    asked = json.loads(d.calls[-1][2].partition("\n<paper>")[0])["columns"]
    assert [c["question"] for c in asked] == [SMOKE]
    assert list(turn.plan["comparison"]["checked"]) == ["1:f1"]
    assert len(turn.plan["reading"]["papers"][0]["notes"]) == 2
    gone = d.change(turn, drop="f1").json()
    assert [f["id"] for f in gone["comparison"]["fields"]] == ["f2"]
    assert gone["comparison"]["checked"] == {} and PEOPLE not in gone["answer"]
    assert [n["id"] for n in gone["reading"]["papers"][0]["notes"]] == [2]
    assert gone["reading"]["cites"] == {"1": [None, 2], "2": [None, 2]}
    assert d.change(turn, drop="f2").status_code == 409
    # The number of a column that was removed is never used again.
    d.change(turn, ask=PEOPLE)
    assert [f["id"] for f in d.step().plan["comparison"]["fields"]] == ["f2", "f3"]


def test_a_changed_model_or_policy_cannot_go_on(desk):
    d = desk
    turn = d.table(2)
    Turn.objects.filter(pk=turn.pk).update(route_fingerprint="0" * 64)
    assert "model of this table changed" in d.change(turn, ask="Costs?").json()["error"]
    Turn.objects.filter(pk=turn.pk).update(route_fingerprint=routes()["default"].fingerprint)
    d.lab.search_policy = {}
    d.lab.save(update_fields=["search_policy"])
    assert "search settings changed" in d.change(turn, ask="Costs?").json()["error"]


def test_only_the_person_who_asked_changes_a_table(desk):
    d = desk
    turn = d.table(2)
    other = Client()
    other.force_login(User.objects.create_user("other", password="x"))
    assert d.change(turn, sender=other, cell="1:f1", checked=True).status_code == 404
    made = d.compare(turn, sender=other, thread=None)
    assert made.status_code == 404
    assert d.change(turn, cell="1:f1", drop="f1").status_code == 400
    assert d.change(turn).status_code == 400


def test_papers_are_counted_once_and_up_to_the_limit(desk, settings):
    d = desk
    sources = [record(n, uid=f"PMC{n}", doi=f"10.5555/solvio.{n}") for n in range(1, 5)]
    sources.append(record(9, doi="10.5555/SOLVIO.1"))
    turn = d.answer_with(sources=sources)
    settings.PAPERS_PER_COMPARISON = 3
    assert d.compare(turn).json()["error"] == "A comparison holds up to 3 papers. Choose fewer."
    settings.PAPERS_PER_COMPARISON = 4
    made = d.compare(turn)
    assert made.status_code == 202 and len(made.json()["sources"]) == 4
    d.step()
    same = [dict(turn=str(turn.pk), source=n) for n in (1, 5)]
    assert d.compare(turn, same).json()["error"] == "Choose at least two different papers."
    settings.PAPERS_PER_COMPARISON = 0
    assert d.compare(turn).status_code == 403
    assert paper_comparisons.offered(d.user) is None


def test_only_papers_of_this_place_can_be_compared(desk):
    d = desk
    turn = d.answer_with(sources=[record(1, uid="PMC1"), record(2, kind=GEO)])
    assert d.compare(turn).json()["error"] == "Only papers can be compared."
    assert d.compare(turn, [dict(turn=str(turn.pk), source=1)] * 2).status_code == 400
    assert d.compare(turn, [dict(turn=str(turn.pk), source=n) for n in (1, 7)]).status_code == 404
    assert d.compare(turn, [dict(source=1), dict(source=2)]).status_code == 400
    d.lab.search_policy = {}
    d.lab.save(update_fields=["search_policy"])
    turn = d.answer_with(2)
    assert "no longer allows a source" in d.compare(turn).json()["error"]


def test_saved_papers_of_a_project_can_join(desk):
    d = desk
    project = Project.objects.create(owner=d.user, lab=d.lab, title="Calls")
    saved = [
        Paper.objects.create(
            project=project, source=record(n, uid=f"PMC{n}"), fingerprint=str(n) * 64
        )
        for n in (1, 2)
    ]
    chosen = [dict(saved=str(p.pk)) for p in saved]
    turn = d.answer_with(1)
    # Papers of a project stay in its chats.
    assert d.compare(turn, chosen).status_code == 404
    made = d.compare(turn, chosen, thread=None, project=str(project.pk))
    assert made.status_code == 202, made.content
    assert cells(d.step()) == {"1": FOUND, "2": FOUND}


def test_a_follow_up_uses_the_passages_of_the_table(desk, monkeypatch):
    d = desk
    turn = d.table(2)
    seen = []

    async def generate(system, messages, **options):
        seen.append(messages)
        yield "The second paper had 412 people [2:1]."

    monkeypatch.setattr(agent, "generate", generate)
    made = d.client.post(
        "/api/chat",
        dict(
            question="Which of these is larger?",
            mode="chat",
            noSearch=True,
            thread=str(turn.thread_id),
        ),
        content_type="application/json",
        **d.headers,
    )
    assert made.status_code == 202, made.content
    answer = d.step()
    assert answer.status == "complete", answer.notice
    records = json.loads(seen[0][-1]["content"])["records"]
    assert [r["notes"][0]["cite"] for r in records] == ["1:1", "2:1"]
    assert answer.answer == "The second paper had 412 people [2]."
    assert answer.plan["reading"]["cites"] == {"2": [1]}
    assert "comparison" not in answer.plan


def test_the_running_table_leaves_out_long_passages(desk):
    turn = desk.table(2)
    light = papers.light(turn.plan)
    kept = light["reading"]["papers"][0]["notes"][0]
    assert "text" not in kept and kept["quote"] and light["comparison"]["cells"]


@pytest.mark.skipif(not shutil.which("node"), reason="Needs Node.js")
def test_pdfs_are_read_with_the_other_papers(desk, monkeypatch):
    d = desk
    trial = d.add("trial.pdf", samples.paper())
    scan = d.add("scan.pdf", samples.pages(2, text=False, picture=True))
    turn = d.answer_with(1, lab=None)
    chosen = [
        dict(turn=str(turn.pk), source=1),
        dict(version=str(trial.pk)),
        dict(version=str(scan.pk)),
    ]

    def own(text):
        p = number(text, "At 6 months, 64 of 206")
        return [
            row("f1", None),
            row("f2", "64 of 206 (31%)", (p, "64 of 206 people with messages (31%)")),
        ]

    d.replies = {"table2": own}
    made = d.compare(turn, chosen, sender=d.client)
    assert made.status_code == 202, made.content
    turn = d.step()
    assert turn.status == "complete", turn.notice
    assert turn.sources[1]["title"] == samples.TITLE and turn.sources[1]["kind"] == FILE
    first, second, third = turn.plan["reading"]["papers"]
    assert (second["state"], second["file"]) == ("whole", "trial.pdf")
    assert (third["state"], third["why"]) == ("out", "scan")
    assert cells(turn)["2"] == {"f1": "absent", "f2": "64 of 206 (31%)"}
    assert turn.answer.count("The PDF can’t be read") == 2


def test_a_lab_that_reviews_searches_uses_stored_texts_only(desk):
    d = desk
    services = enabled_services(None)
    d.lab.search_policy = {
        PUBMED: services[PUBMED],
        "PubMed Central": {"review": services["PubMed Central"]},
    }
    d.lab.save(update_fields=["search_policy"])
    OpenArticle.objects.create(
        pmcid="PMC1",
        content=paper("PMC1"),
        service="NCBI",
        fetched=timezone.now(),
        used=timezone.now(),
    )
    turn = d.table(2)
    assert d.service.asked == []
    assert [e["state"] for e in turn.plan["reading"]["papers"]] == ["whole", "abstract"]


def test_a_lab_that_did_not_approve_the_archives_gets_no_stored_text(desk):
    d = desk
    services = enabled_services(None)
    d.lab.search_policy = {PUBMED: services[PUBMED]}
    d.lab.save(update_fields=["search_policy"])
    now = timezone.now()
    for n in (1, 2):
        OpenArticle.objects.create(
            pmcid=f"PMC{n}", content=paper(f"PMC{n}"), service="NCBI", fetched=now, used=now
        )
    turn = d.table(2)
    assert d.service.asked == []
    assert [e["state"] for e in turn.plan["reading"]["papers"]] == ["abstract", "abstract"]


def test_a_new_text_of_a_paper_gives_all_its_cells_again(desk):
    d = desk
    turn = d.table(2)
    assert d.change(turn, cell="1:f2", checked=True).status_code == 200
    assert d.change(turn, cell="2:f2", checked=True).status_code == 200
    # The archive has a longer text now, so its passages have other numbers.
    row = OpenArticle.objects.get(pk="PMC1")
    row.content = paper("PMC1", BODY.replace("<body>", "<body><p>A new first paragraph.</p>"))
    row.save()
    before = [n["p"] for n in turn.plan["reading"]["papers"][0]["notes"]]
    d.calls.clear()
    assert d.change(turn, ask="Who paid for the study?").status_code == 202
    turn = d.step()
    assert turn.status == "complete", turn.notice
    after = [n["p"] for n in turn.plan["reading"]["papers"][0]["notes"]]
    assert after == [p + 1 for p in before]
    assert cells(turn)["1"] == {**cells(turn)["2"]} and len(cells(turn)["1"]) == 3
    # The second paper kept its text, so what a person checked there still holds.
    assert set(turn.plan["comparison"]["checked"]) == {"2:f2"}


def test_a_table_that_stopped_before_it_began_can_go_on(desk):
    d = desk
    assert d.compare(d.answer_with(2)).status_code == 202
    turn = Turn.objects.get(plan__has_key="comparison")
    turn.status = "stopped"
    turn.save(update_fields=["status"])
    assert d.change(turn, more=True).status_code == 202
    turn = d.step()
    assert turn.status == "complete" and set(cells(turn)) == {"1", "2"}


@pytest.mark.skipif(not shutil.which("node"), reason="Needs Node.js")
def test_two_manuscripts_with_one_name_or_doi_are_two_papers(desk):
    d = desk
    first = samples.paper(title="Evening messages for people who drive at night", doi=None)
    second = samples.paper(title="Morning calls for nurses who work at night", doi=None)
    # Both can name the DOI of the same paper first, one that they cite.
    third = samples.paper(title="A survey of canteens that open after midnight")
    fourth = samples.paper(title="How bakers sleep when their shift begins early")
    chosen = [
        d.add("draft.pdf", first, folder="Drivers"),
        d.add("draft.pdf", second, folder="Nurses"),
        d.add("canteens.pdf", third),
        d.add("bakers.pdf", fourth),
        d.add("again.pdf", fourth, folder="Copies"),
    ]
    for _ in chosen:
        async_to_sync(pdf_files.poll)()
    turn = d.answer_with(1, lab=None)
    made = d.compare(turn, [dict(version=str(v.pk)) for v in chosen], sender=d.client)
    assert made.status_code == 202, made.content
    turn = Turn.objects.get(plan__has_key="comparison")
    assert [p["file"] for p in turn.plan["pdfs"]] == [
        "draft.pdf",
        "draft.pdf",
        "canteens.pdf",
        "bakers.pdf",
    ]
