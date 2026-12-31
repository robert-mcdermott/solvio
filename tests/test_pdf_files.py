"""Reading PDFs of papers: what comes out, what is refused, and what is kept."""

import json
import shutil
import sys
from collections import Counter
from datetime import timedelta
from time import monotonic
from unittest.mock import patch

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.utils import timezone

from solvio import papers, pdf_files, worker
from solvio.models import LibraryFile, LibraryPaper
from solvio.pdf_text import NotReadable, doi_of, joiner
from solvio.pdf_text import read as read_text
from solvio.search_http import EUROPE
from solvio.search_policy import load_search
from solvio.sources import PUBMED
from tests import pdf_samples as samples
from tests.test_file_spaces import store  # noqa: F401
from tests.test_lab_compute import shared  # noqa: F401
from tests.test_pictures import desk  # noqa: F401

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Needs Node.js")
extract = async_to_sync(pdf_files.extract)
limited = async_to_sync(pdf_files.limited)


@pytest.fixture(scope="module")
def article():
    return samples.paper()


# Reading


@pytest.mark.parametrize("columns", [1, 2])
def test_a_paper_becomes_numbered_passages(columns):
    content = extract(samples.paper(columns=columns))
    assert (content["title"], content["doi"]) == (samples.TITLE, samples.DOI)
    headings = [b["t"] for b in content["blocks"] if b["k"] == "h"]
    # The references are left out, as in papers from the open archives.
    assert headings == ["Abstract", "Introduction", "Methods", "Results", "Discussion"]
    found = papers.passages(content)
    texts = {p["text"]: p["where"] for p in found.values()}
    for part in samples.METHODS:
        assert texts[part] == "Methods"
    for part in samples.RESULTS:
        assert texts[part] == "Results"
    (table,) = [b for b in content["blocks"] if b["k"] == "t"]
    assert table["caption"] == "People who had stopped smoking at each visit."
    assert [[c["t"] for c in row] for row in table["head"]] == samples.ROWS[:1]
    assert [[c["t"] for c in row["c"]] for row in table["rows"]] == samples.ROWS[1:]
    assert not any("u" in row for row in table["rows"])
    # Page furniture isn't part of the text.
    assert not any("Made-up Trials" in t for t in texts)


def test_every_passage_knows_its_place_on_the_page(article):
    content = extract(article)
    found = papers.passages(content)
    assert {int(n) for n in content["places"]} == set(found)
    for lines in content["places"].values():
        for page, left, top, right, bottom in lines:
            assert 1 <= page <= content["pages"]
            assert 0 <= left < right <= 596 and 0 <= top < bottom <= 842


def test_a_title_and_doi_can_be_missing():
    content = extract(samples.paper(doi=None, info=False))
    assert (content["title"], content["doi"]) == (samples.TITLE, "")


@pytest.mark.parametrize(
    ("make", "problem"),
    [
        (lambda: samples.pages(3, text=False, picture=True), "scan"),
        (lambda: samples.pages(2, password="secret"), "locked"),
        (lambda: samples.pages(pdf_files.MAX_PAGES + 1), "long"),
        (lambda: samples.paper()[:1500], "damaged"),
        (lambda: b"%PDF-1.7\n" + b"\x00\xff" * 4000, "damaged"),
        (lambda: b"A text file with the wrong name." * 40, "damaged"),
    ],
)
def test_what_can_not_be_read_says_why(make, problem):
    with pytest.raises(NotReadable, match=f"^{problem}$"):
        extract(make())
    assert pdf_files.PROBLEMS[problem].endswith(".")


def test_a_scan_with_a_cover_page_is_still_a_scan():
    with pytest.raises(NotReadable, match="scan"):
        extract(samples.pages(3, text=False, picture=True, cover=True))


# The process


def test_a_program_has_limits_and_gets_no_settings(monkeypatch):
    monkeypatch.setenv("SOLVIO_SECRET_KEY", "private")
    python = [sys.executable, "-c"]
    said = limited(
        [*python, "import os, sys; print(sorted(os.environ), len(sys.stdin.read()))"], b"abc"
    )
    assert b"SOLVIO" not in said and said.strip().endswith(b"3")
    with pytest.raises(NotReadable, match="slow"):
        limited([*python, "while True: pass"], b"", seconds=0.5)
    with pytest.raises(NotReadable, match="heavy"):
        limited([*python, "import time; x = b'1' * 300_000_000; time.sleep(9)"], b"", most=10**8)
    with pytest.raises(NotReadable, match="damaged"):
        limited([*python, "raise SystemExit(3)"], b"")
    # The system stops a program that uses up the memory.
    with pytest.raises(NotReadable, match="heavy"):
        limited([*python, "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"], b"")
    # A program that stops reading doesn't leave the caller waiting.
    assert limited([*python, "print('done')"], b"1" * 5_000_000).strip() == b"done"


def test_too_much_text_is_refused(monkeypatch):
    monkeypatch.setattr(pdf_files, "MAX_OUTPUT", 1000)
    with pytest.raises(NotReadable, match="long"):
        limited([sys.executable, "-c", "print('1' * 5000)"], b"")


PROBE = """
const tried = {}
const attempt = async (name, run) => {
  try { await run(); tried[name] = 'allowed' } catch (error) { tried[name] = 'refused' }
}
await attempt('fetch', () => fetch('http://127.0.0.1:1/'))
await attempt('socket', () => net.connect(1, '127.0.0.1'))
await attempt('datagram', () => dgram.createSocket('udp4').send('x', 1, '127.0.0.1'))
await attempt('file', async () => (await import('node:fs')).readFileSync('/etc/hosts'))
await attempt('write', async () => (await import('node:fs')).writeFileSync('OUT', 'x'))
await attempt('program', async () => (await import('node:child_process')).execSync('ls'))
await attempt('thread', async () => new (await import('node:worker_threads')).Worker('1', { eval: true }))
await attempt('code', () => Function('return 1')())
say(tried)
process.exit()
"""


def test_the_program_that_opens_a_pdf_reaches_nothing_else(tmp_path):
    source = pdf_files.READER.read_text()
    mark = "\nconst round = "
    assert mark in source
    probe = tmp_path.resolve() / "probe.mjs"
    probe.write_text(source.replace(mark, PROBE.replace("OUT", str(tmp_path / "out")) + mark, 1))
    tried = json.loads(limited(async_to_sync(pdf_files.opener)(probe), b""))
    assert len(tried) == 8 and set(tried.values()) == {"refused"}, tried


@pytest.mark.parametrize("said", ["v20.19.0", "nothing", None])
def test_a_missing_or_old_node_is_named(settings, tmp_path, monkeypatch, said, article):
    monkeypatch.setattr(pdf_files, "_node", {})
    program = tmp_path / "node"
    if said:
        program.write_text(f"#!/bin/sh\necho {said}\n")
        program.chmod(0o755)
    settings.NODE = str(program)
    with pytest.raises(NotReadable, match="setup"):
        extract(article)
    assert "Node.js 22.12" in pdf_files.PROBLEMS["setup"]


# Keeping the result


def poll():
    pdf_files._enrolled = None
    async_to_sync(pdf_files.poll)()


def listed(d):
    files = d.client.get("/api/files").json()["files"]
    (shown,) = [f["paper"] for f in files if "paper" in f]
    return shown


@pytest.fixture
def offline(settings):
    settings.SEARCH_SERVICES = {}


@pytest.mark.django_db
def test_a_new_pdf_is_read_once_and_leaves_with_its_file(desk, offline, article):  # noqa: F811
    d = desk
    version = d.add("trial.pdf", article)
    row = LibraryPaper.objects.get()
    assert (row.pk, row.state, row.content) == (version.pk, "waiting", None)
    assert listed(d) == {"state": "waiting", "pages": None}
    poll()
    row.refresh_from_db()
    assert (row.state, row.pages, row.doi) == ("ready", row.content["pages"], samples.DOI)
    assert listed(d) == {
        "state": "ready",
        "pages": row.pages,
        "title": samples.TITLE,
        "doi": samples.DOI,
    }
    LibraryPaper.objects.update(title="Read before")
    poll()
    row.refresh_from_db()
    assert row.title == "Read before"
    # A newer program reads the file again.
    LibraryPaper.objects.update(reader=0)
    poll()
    row.refresh_from_db()
    assert row.title == samples.TITLE
    LibraryFile.objects.get(name="trial.pdf").delete()
    assert not LibraryPaper.objects.exists()


@pytest.mark.django_db
def test_other_files_are_left_alone_and_older_pdfs_are_found(desk, offline, article):  # noqa: F811
    d = desk
    d.add("table.csv", b"a,b\n1,2\n")
    assert not LibraryPaper.objects.exists()
    old = d.add("trial.pdf", samples.paper(title="An older draft of this short paper"))
    d.add("trial.pdf", article, previous=str(old.pk))
    LibraryPaper.objects.all().delete()
    poll()
    # Only the newest version is read ahead of a question.
    (row,) = LibraryPaper.objects.all()
    assert row.version.number == 2 and row.state == "ready"


@pytest.mark.django_db
@pytest.mark.parametrize("problem", ["scan", "locked"])
def test_a_problem_shows_in_files_and_is_not_tried_again(desk, offline, problem):  # noqa: F811
    d = desk
    made = {"scan": dict(text=False, picture=True), "locked": dict(password="x")}[problem]
    d.add("old.pdf", samples.pages(2, **made))
    poll()
    row = LibraryPaper.objects.get()
    assert (row.state, row.problem, row.content) == ("failed", problem, None)
    assert listed(d)["problem"] == pdf_files.PROBLEMS[problem]
    assert pdf_files.next_paper() is None


@pytest.mark.django_db
def test_a_passing_problem_is_tried_again(desk, offline, monkeypatch, article):  # noqa: F811
    d = desk
    d.add("trial.pdf", article)

    def unavailable(version):
        raise OSError("gone")

    with monkeypatch.context() as patch:
        patch.setattr(pdf_files.storage, "read", unavailable)
        poll()
        row = LibraryPaper.objects.get()
        assert (row.state, row.problem, row.tries) == ("waiting", "storage", 0)
        assert listed(d)["problem"] == pdf_files.PROBLEMS["storage"]
        # Another worker waits until this claim is over.
        assert pdf_files.claim() is None
        # However long the storage is away, the file stays in line.
        for _ in range(pdf_files.TRIES + 1):
            LibraryPaper.objects.update(claimed=timezone.now() - 2 * pdf_files.LEASE)
            poll()
        assert LibraryPaper.objects.get().state == "waiting"
    LibraryPaper.objects.update(claimed=timezone.now() - 2 * pdf_files.LEASE)
    poll()
    row.refresh_from_db()
    assert (row.state, row.problem, row.tries) == ("ready", "", 0)


@pytest.mark.django_db
def test_two_workers_never_read_the_same_file(desk, offline, article):  # noqa: F811
    desk.add("trial.pdf", article)
    first = pdf_files.claim()
    assert first and pdf_files.claim() is None
    # The result of a claim that was taken over is dropped.
    LibraryPaper.objects.update(claimed=timezone.now())
    assert not pdf_files.finish(first, state="ready")
    assert LibraryPaper.objects.get().state == "waiting"


@pytest.mark.django_db
def test_a_file_that_is_too_large_is_never_opened(desk, offline, monkeypatch, article):  # noqa: F811
    desk.add("trial.pdf", article)
    monkeypatch.setattr(pdf_files, "MAX_FILE", 100)
    poll()
    assert LibraryPaper.objects.get().problem == "large"


@pytest.mark.django_db
def test_the_worker_reads_while_it_waits_for_questions(desk, offline, monkeypatch):  # noqa: F811
    import asyncio

    seen = []

    async def poll():
        seen.append(1)

    async def nothing(*args):
        return None

    monkeypatch.setattr(pdf_files, "poll", poll)
    monkeypatch.setattr(worker.study_releases, "poll", nothing)
    monkeypatch.setattr(worker.watches, "poll", nothing)
    monkeypatch.setattr(worker, "expire", nothing)
    monkeypatch.setattr(worker, "claim", nothing)

    async def run():
        task = asyncio.create_task(worker.serve())
        await asyncio.sleep(0.2)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async_to_sync(run)()
    assert seen


# PubMed


def pubmed(*, doi=samples.DOI, title=samples.TITLE, links="", types="Journal Article"):
    return f"""<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>7</PMID><Article>
    <Journal><Title>Journal of Made-up Trials</Title><JournalIssue><PubDate><Year>2024</Year>
    </PubDate></JournalIssue></Journal><ArticleTitle>{title}</ArticleTitle>
    <Abstract><AbstractText>The abstract in PubMed.</AbstractText></Abstract>
    <AuthorList><Author><LastName>Example</LastName><Initials>A</Initials></Author></AuthorList>
    <PublicationTypeList><PublicationType>{types}</PublicationType></PublicationTypeList>
    </Article>{links}</MedlineCitation><PubmedData><ArticleIdList>
    <ArticleId IdType="doi">{doi}</ArticleId></ArticleIdList></PubmedData></PubmedArticle>
    </PubmedArticleSet>""".encode()


@pytest.fixture
def ask_pubmed(monkeypatch):
    asked = []

    def setup(answer, ids=("7",)):
        async def send(self, request, **options):
            asked.append(dict(request.url.params))
            if "esearch" in request.url.path:
                found = {"esearchresult": {"count": str(len(ids)), "idlist": list(ids)}}
                return httpx.Response(200, json=found, request=request)
            if isinstance(answer, Exception):
                raise answer
            return httpx.Response(200, content=answer, request=request)

        monkeypatch.setattr(httpx.AsyncClient, "send", send)
        return asked

    return setup


@pytest.mark.django_db
def test_pubmed_gives_the_citation_and_gets_only_the_doi(desk, ask_pubmed, article):  # noqa: F811
    asked = ask_pubmed(pubmed())
    desk.add("private name.pdf", article)
    poll()
    row = LibraryPaper.objects.get()
    assert row.citation["key"] == "PMID 7" and row.checked
    assert row.citation["detail"] == "Journal of Made-up Trials · 2024"
    assert len(asked) == 2 and asked[0]["term"] == f'"{samples.DOI}"[doi]' and asked[1]["id"] == "7"
    assert "private" not in str(asked)
    shown = listed(desk)["citation"]
    assert shown["url"].endswith("/7/") and "excerpt" not in shown


@pytest.mark.django_db
def test_a_retracted_paper_says_so(desk, ask_pubmed, article):  # noqa: F811
    ask_pubmed(pubmed(types="Retracted Publication"))
    desk.add("trial.pdf", article)
    poll()
    shown = listed(desk)["citation"]
    assert shown["publicationAlerts"] == [{"kind": "retracted"}]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "answer",
    [
        pubmed(doi="10.5555/another.1"),
        # The file names the DOI of a paper that it discusses.
        pubmed(title="Kidney function after transplantation in older adults"),
        b"<html>Down for maintenance</html>",
        httpx.ConnectError("offline"),
    ],
)
def test_a_wrong_or_missing_record_is_not_used(desk, ask_pubmed, article, answer):  # noqa: F811
    ask_pubmed(answer)
    desk.add("trial.pdf", article)
    poll()
    row = LibraryPaper.objects.get()
    assert row.state == "ready" and row.citation is None
    if isinstance(answer, bytes) and b"Kidney" in answer:
        assert row.doi == ""  # It belongs to the paper that the file discusses.
    if isinstance(answer, httpx.ConnectError):
        # The next questions don't wait for PubMed again. A later one does.
        asked = ask_pubmed(answer)
        asked.clear()
        async_to_sync(pdf_files.ready)(row.pk)
        assert not asked
        LibraryPaper.objects.update(checked=row.checked - pdf_files.PAUSE)
        async_to_sync(pdf_files.ready)(row.pk)
        assert asked


@pytest.mark.django_db
@pytest.mark.parametrize("how", ["no doi", "source off", "review first"])
def test_when_pubmed_is_not_asked(desk, ask_pubmed, how):  # noqa: F811
    asked = ask_pubmed(pubmed())
    if how == "source off":
        desk.lab.search_policy = {}
    elif how == "review first":
        desk.lab.search_policy = {PUBMED: {"review": "NCBI"}}
    desk.lab.save(update_fields=["search_policy"])
    data = samples.paper(doi=None if how == "no doi" else samples.DOI)
    desk.add("trial.pdf", data, headers=desk.headers, project="lab")
    poll()
    row = LibraryPaper.objects.get()
    assert row.state == "ready" and not asked and row.checked is None


@pytest.mark.django_db
def test_europe_pmc_can_answer_instead(desk, settings, monkeypatch, article):  # noqa: F811
    settings.SEARCH_SERVICES = load_search({"SOLVIO_PUBMED_PROVIDER": "europe_pmc"})
    asked = []

    async def send(self, request, **options):
        asked.append(request.url)
        row = dict(
            source="MED",
            pmid="7",
            doi=samples.DOI.upper(),
            title=samples.TITLE,
            abstractText="From Europe PMC.",
            pubYear="2024",
        )
        found = {"hitCount": 1, "resultList": {"result": [row]}}
        return httpx.Response(200, json=found, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    desk.add("trial.pdf", article)
    poll()
    assert LibraryPaper.objects.get().citation["key"] == "PMID 7" and EUROPE
    assert [u.host for u in asked] == ["www.ebi.ac.uk"]


@pytest.mark.django_db
def test_old_notices_are_asked_again_before_a_question(desk, ask_pubmed, article):  # noqa: F811
    asked = ask_pubmed(pubmed())
    version = desk.add("trial.pdf", article)
    ready = async_to_sync(pdf_files.ready)
    # A question can come before the worker got to the file.
    assert ready(version.pk).citation["key"] == "PMID 7" and len(asked) == 2
    ready(version.pk)
    assert len(asked) == 2
    old = timezone.now() - pdf_files.NOTICES - timedelta(days=1)
    LibraryPaper.objects.update(checked=old)
    ready(version.pk)
    assert len(asked) == 4 and LibraryPaper.objects.get().checked > old


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("https://doi.org/10.1371/journal.pone.0123456 RESEARCH", "10.1371/journal.pone.0123456"),
        ("doi: 10.1016/S0140-6736(20)30183-5.", "10.1016/s0140-6736(20)30183-5"),
        ("(see 10.1136/bmj.n71)", "10.1136/bmj.n71"),
        ("DOI 10.1186/ s12889-020-1", "10.1186/s12889-020-1"),
        ("No identifier here", ""),
    ],
)
def test_the_doi_is_read_from_the_first_pages(text, found):
    assert doi_of({"pages": [{"items": [[text]]}]}) == found


def test_a_doi_alone_does_not_make_a_paper():
    manuscript = LibraryPaper(
        title="An unpublished trial of calls for night nurses", doi=samples.DOI
    )
    assert not pdf_files.is_paper(manuscript, samples.TITLE)
    assert pdf_files.is_paper(LibraryPaper(title=samples.TITLE.upper()), samples.TITLE)
    assert not pdf_files.is_paper(manuscript, "Smoking cessation")


@pytest.mark.django_db
def test_a_deleted_pdf_is_not_read(desk, offline, article):  # noqa: F811
    desk.add("trial.pdf", article)
    LibraryFile.objects.update(deleted=timezone.now())
    poll()
    assert LibraryPaper.objects.get().state == "waiting"
    LibraryFile.objects.update(deleted=None)
    poll()
    row = LibraryPaper.objects.get()
    assert row.state == "ready"
    # Without a title of its own, the beginning of the text decides.
    LibraryPaper.objects.update(title="")
    row.refresh_from_db()
    assert not pdf_files.is_paper(row, "Kidney function after transplantation in older adults")
    row.content["blocks"].insert(0, dict(k="p", n=99, t=f"Research. {samples.TITLE} A. Example"))
    row.save()
    assert pdf_files.is_paper(row, samples.TITLE)


@pytest.mark.django_db
def test_versions_keep_their_own_text(desk, offline, article):  # noqa: F811
    first = desk.add("trial.pdf", article)
    second = desk.add(
        "trial.pdf",
        samples.paper(title="A corrected second report of this trial"),
        previous=str(first.pk),
    )
    poll()
    poll()
    titles = {p.version.number: p.title for p in LibraryPaper.objects.select_related("version")}
    assert titles == {1: samples.TITLE, 2: "A corrected second report of this trial"}
    assert second.number == 2


@pytest.mark.django_db
def test_looking_at_the_pages_is_not_a_download(desk, offline, article):  # noqa: F811
    d = desk
    version = d.add("trial.pdf", article)
    path = f"/api/files/versions/{version.pk}"
    with patch("solvio.research_files.log") as log:
        pages = d.client.get(path + "?view=1")
        assert (b"".join(pages) if pages.streaming else pages.content) == article
        d.client.get(path)
    assert [call.args[2] for call in log.call_args_list] == ["preview", "download"]
    # The browser never opens the file itself. The page view draws it.
    assert pages["Content-Disposition"].startswith("attachment")
    assert pages["X-Content-Type-Options"] == "nosniff"


def test_the_page_view_gets_its_fonts_from_this_server(client, settings, tmp_path):
    settings.DIST = tmp_path
    fonts = tmp_path / "assets" / "pdf-6.5.438" / "cmaps"
    fonts.mkdir(parents=True)
    (fonts / "Identity-H.bcmap").write_bytes(b"map")
    (tmp_path / "secret").write_text("no")
    found = client.get("/assets/pdf-6.5.438/cmaps/Identity-H.bcmap")
    assert (found.status_code, found.content) == (200, b"map")
    assert "immutable" in found["Cache-Control"]
    for path in (
        "pdf-6.5.438/cmaps/gone.bcmap",
        "pdf-6.5.438/cmaps/..",
        "pdf-6.5.438/cmaps/../../../secret",
        "pdf-6.5.438/cmaps/%2e%2e%2f%2e%2e%2f%2e%2e%2fsecret",
        "pdf-6.5.438/legacy/build/pdf.mjs",
    ):
        assert client.get("/assets/" + path).status_code == 404, path


# Rows of tables that could be read in two ways


def drawn(rows, at, rules=()):
    """What Solvio reads in a table from the places of its words. Each row names its distance."""

    def words(text, x, y, width=None, size=8, turn=0):
        return [text, x, y, width or len(text) * size * 0.48, size, turn, 0]

    y, items = 108, [words("Table 2. Results", 72, 86, turn=0)]
    lines = [[72, 100, 520, 100.5]]
    for i, (step, cells) in enumerate(rows):
        y += step
        items += [words(text, x, y) for x, text in zip(at, cells, strict=True) if text]
        if i in (0, len(rows) - 1, *rules):
            lines.append([72, y + 5, 520, y + 5.5])
    text = "We assigned 412 shift workers at random to evening text messages or usual care."
    items += [words(text, 72, 420 + 12 * i, 460, 10) for i in range(14)]
    page = dict(size=[612, 792], lines=lines, items=items)
    found = read_text(dict(count=1, title="", doi="", fonts=["T"], pages=[page]))
    (table,) = [b for b in found["blocks"] if b["k"] == "t"]
    return [("?" if r.get("u") else "") + " | ".join(c["t"] for c in r["c"]) for r in table["rows"]]


def test_a_reference_group_keeps_its_own_row():
    for word in ("1 [Reference]", "Reference"):
        rows = [
            (0, ["Variable", "HR (95% CI)", "P value"]),
            (14, ["Female", word, ""]),
            (9.5, ["Male", "1.25 (1.10-1.42)", ".001"]),
            (15, ["Never smoked", word, ""]),
            (9.5, ["Current smoker", "1.81 (1.40-2.33)", "<.001"]),
        ]
        assert drawn(rows, [72, 250, 420]) == [
            f"Female | {word} | ",
            "Male | 1.25 (1.10-1.42) | .001",
            f"Never smoked | {word} | ",
            "Current smoker | 1.81 (1.40-2.33) | <.001",
        ]


def test_rows_that_may_be_two_are_marked():
    # Words alone don't show whether these are two studies or one that takes two lines.
    rows = [
        (0, ["Study", "Design", "Country"]),
        (14, ["Smith 2019", "Cohort", "Norway"]),
        (9.5, ["Jones 2020", "Randomized trial", "Japan"]),
        (15, ["Lee 2021", "Cohort", "Korea"]),
        (9.5, ["Diaz 2022", "Case-control", "Spain"]),
    ]
    assert [row[0] for row in drawn(rows, [72, 250, 420])] == ["?", "?"]
    # Lines after every second row, and one value in each.
    rows = [
        (0, ["Outcome", "Risk ratio (95% CI)"]),
        (14, ["Quit, self-report", "1.42 (1.02-1.98)"]),
        (11, ["Quit, breath test", "1.15 (0.82-1.62)"]),
        (14, ["Weight gain", "0.90 (0.71-1.14)"]),
        (11, ["Low mood", "1.05 (0.80-1.38)"]),
        (14, ["Dropout, 3 months", "1.10 (0.90-1.34)"]),
        (11, ["Dropout, 6 months", "1.31 (1.05-1.63)"]),
    ]
    assert drawn(rows, [72, 300], rules=(2, 4))[:4] == [
        "?Quit, self-report | 1.42 (1.02-1.98)",
        "?Quit, breath test | 1.15 (0.82-1.62)",
        "?Weight gain | 0.90 (0.71-1.14)",
        "?Low mood | 1.05 (0.80-1.38)",
    ]


def test_a_name_that_takes_two_lines_is_still_one_row():
    rows = [
        (0, ["Outcome", "Risk ratio (95% CI)"]),
        (14, ["No smoking in the seven days", "1.42 (1.02-1.98)"]),
        (9.5, ["before the visit", ""]),
        (15, ["Weight gain of more than", "0.90 (0.71-1.14)"]),
        (9.5, ["two kilograms", ""]),
    ]
    assert drawn(rows, [72, 300]) == [
        "No smoking in the seven days before the visit | 1.42 (1.02-1.98)",
        "Weight gain of more than two kilograms | 0.90 (0.71-1.14)",
    ]


def printed(items, lines=()):
    """What Solvio reads on one page. Items are texts with their place, width, size and font."""
    text = "We assigned 412 shift workers at random to evening text messages or usual care."
    items = [*items, *((text, 72, 420 + 12 * i, 460, 10, 0) for i in range(14))]
    page = dict(size=[612, 792], lines=list(lines), items=[[*i[:5], 0, i[5]] for i in items])
    return read_text(dict(count=1, title="", doi="", fonts=["T", "S"], pages=[page]))["blocks"]


def test_titles_above_the_first_printed_line_belong_to_the_table():
    rows = [
        ["Therapy", "Cases", "HR (95% CI)"],
        ["No use", "21,221", "Ref."],
        ["Current, tablet", "140", "1.39 (1.18-1.64)"],
        ["Current, patch", "127", "1.44 (1.21-1.72)"],
    ]
    items = [("Table 2. Therapy and the risk of disease in a made-up cohort.", 72, 86, 260, 8, 1)]
    for i, row in enumerate(rows):
        for x, cell in zip((72, 250, 400), row, strict=True):
            items.append((cell, x, 104 + 14 * i, len(cell) * 3.8, 8, 1))
    lines = [[72, y, 520, y + 0.5] for y in (109, 123, 137, 151)]
    (table,) = [b for b in printed(items, lines) if b["k"] == "t"]
    assert table["caption"] == "Therapy and the risk of disease in a made-up cohort."
    assert [[c["t"] for c in row] for row in table["head"]] == rows[:1]
    assert [[c["t"] for c in row["c"]] for row in table["rows"]] == rows[1:]


def test_a_caption_in_two_columns_is_read_as_one():
    left = [
        "Fig. 1 Messages and smoking. a People who had stopped",
        "smoking at each visit in both groups of the study, with",
        "95% intervals. b Time to the first cigarette after the",
    ]
    right = [
        "quit day. c Body weight in people who had stopped. The",
        "dashed line shows the mean of both groups at the start",
        "of the study. n = 206 people in each group.",
    ]
    items = [
        (text, x, 300 + 9 * i, 225, 7, 1)
        for x, part in ((72, left), (307, right))
        for i, text in enumerate(part)
    ]
    blocks = printed(items)
    (figure,) = [b for b in blocks if b["k"] == "f"]
    assert figure["label"] == "Fig. 1"
    assert "Fig. 1 " + figure["t"] == " ".join([*left, *right])
    assert not any("dashed line" in b.get("t", "") for b in blocks if b["k"] == "p")


def test_a_long_list_without_full_stops_is_read_quickly():
    words = [f"item number {n} of a list that never ends" for n in range(6000)]
    began = monotonic()
    assert joiner(Counter())(words).endswith("5999 of a list that never ends")
    assert monotonic() - began < 3
