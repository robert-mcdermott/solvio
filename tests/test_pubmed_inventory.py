import asyncio
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.utils import timezone

from solvio import evidence, ncbi, worker
from solvio import pubmed_inventory as inventory
from solvio.models import Turn
from solvio.outbound import AccessChanged, run_access
from solvio.sources import PUBMED, TRIALS

ORG = "Example University"
QUESTION = f"How many melanoma papers list {ORG} as an affiliation from 2021 to 2025?"
PROPOSAL = {"affiliation": ORG, "topics": ["melanoma"]}
SPEC = {**PROPOSAL, "years": [2021, 2025]}
QUERY = '"Example University"[Affiliation] AND "melanoma"[Title/Abstract] AND 2021:2025[dp]'
SERVICES = {PUBMED: ncbi.NCBI}


@pytest.fixture(autouse=True)
def direct(monkeypatch, settings):
    async def noop():
        pass

    settings.SEARCH_SERVICES = SERVICES
    monkeypatch.setattr(ncbi, "pace", noop)


def test_fields_and_followups():
    assert inventory.requested(QUESTION)
    assert inventory.requested("Graph those by year")
    assert not inventory.requested("How many patients enrolled in the studies?")
    assert not inventory.requested("What do studies report about blood count?")
    assert inventory.scope(PROPOSAL, QUESTION, []) == SPEC
    assert inventory.scope(PROPOSAL, "Graph those by year", [QUESTION]) == SPEC
    assert inventory.describe(SPEC) == QUERY
    assert inventory.year_range("past five years", date(2026, 12, 14)) == [2021, 2025]
    assert inventory.year_range("in 2021") == [2021, 2021]
    assert inventory.year_range("between 2019 and 2020") == [2019, 2020]


@pytest.mark.parametrize(
    "data,question",
    [
        (PROPOSAL, "How many melanoma papers?"),
        (PROPOSAL, QUESTION.replace("2021", "2026")),
        (PROPOSAL, QUESTION.replace("2021", "2021-05")),
        (PROPOSAL, QUESTION + " or lung cancer"),
        (PROPOSAL, QUESTION + " in the past three years"),
        ({**PROPOSAL, "topics": ["glioma"]}, QUESTION),
        ({**PROPOSAL, "affiliation": ""}, QUESTION),
        ({**PROPOSAL, "topics": ['melanoma"[All]']}, QUESTION + ' melanoma"[All]'),
        ({**PROPOSAL, "filter": "all"}, QUESTION),
    ],
)
def test_refuse_unapproved_filters(data, question):
    with pytest.raises(ValueError):
        inventory.scope(data, question, [])


def article(uid, *, kind="Journal Article", abstract="Text", extra="", doi=""):
    return f"""<PubmedArticle><MedlineCitation><PMID>{uid}</PMID>
    <Article><ArticleTitle>Title {uid}</ArticleTitle><Journal><Title>J Test</Title>
    <JournalIssue><PubDate><Year>2024</Year></PubDate></JournalIssue></Journal>
    <Abstract><AbstractText>{abstract}</AbstractText></Abstract>
    <PublicationTypeList><PublicationType>{kind}</PublicationType></PublicationTypeList>
    </Article>{extra}</MedlineCitation><PubmedData><ArticleIdList>
    <ArticleId IdType="doi">{doi}</ArticleId></ArticleIdList></PubmedData></PubmedArticle>"""


def batch(*items):
    return httpx.Response(200, text="<PubmedArticleSet>" + "".join(items) + "</PubmedArticleSet>")


def found(count):
    ids = [str(i + 1) for i in range(min(count, inventory.LIMIT))]
    return httpx.Response(200, json={"esearchresult": {"count": str(count), "idlist": ids}})


async def fetch(respond):
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        trace, records = await evidence.search(client, PUBMED, [ORG, "melanoma"], bibliography=SPEC)
        assert records == []
        return trace


async def test_metadata_audit_does_not_require_abstracts_or_merge_shared_doi():
    def respond(request):
        if "term" in request.url.params:
            return found(4)
        return batch(
            article(4, kind="Published Erratum"),
            article(3, kind="Retracted Publication"),
            article(
                2,
                doi="10.1234/a",
                extra="""<CommentsCorrectionsList>
            <CommentsCorrections RefType="ErratumIn"><PMID>4</PMID></CommentsCorrections>
            </CommentsCorrectionsList>""",
            ),
            article(1, doi="10.1234/A", abstract=""),
        )

    trace = await fetch(respond)
    assert trace["count"] == 4 and trace["kept"] == 2
    result = trace["bibliography"]
    assert result["years"] == {"2021": 0, "2022": 0, "2023": 0, "2024": 2, "2025": 0}
    assert result["flagged"] == 2 and result["withoutAbstract"] == 1
    one, two, three, four = result["rows"]
    assert one["pmid"] == "1" and one["alerts"] == [{"kind": "identifier_conflict"}]
    assert {"kind": "correction", "pmid": "4"} in two["alerts"]
    assert "Retraction" in three["exclusion"] and "Correction" in four["exclusion"]


@pytest.mark.parametrize("count", [0, 2001])
async def test_empty_or_over_limit_never_fetches_subset(count):
    trace = await fetch(lambda req: found(count))
    assert trace["count"] == count and trace["checked"] == 0 and trace["requests"] == 1
    assert not trace["bibliography"]["rows"]
    assert ("No records were screened" in inventory.answer(trace)) == bool(count)


@pytest.mark.parametrize(
    "change",
    [
        {"idlist": ["1", "1"]},
        {"idlist": ["1"]},
        {"idlist": ["1", "invalid"]},
        {"errorlist": {"phrasesnotfound": ["melanoma"]}},
        {"warninglist": {"outputmessages": ["Quoted phrase not found"]}},
    ],
)
def test_bad_esearch(change):
    with pytest.raises(inventory.Incomplete):
        inventory.identifiers({"count": "2", "idlist": ["1", "2"], **change})


@pytest.mark.parametrize("failure", ["missing", "duplicate", "timeout", "wrong"])
async def test_fail_closed_after_first_batch(failure):
    def respond(request):
        params = request.url.params
        if "term" in params:
            return found(51)
        ids = params["id"].split(",")
        if len(ids) == 50:
            return batch(*(article(i) for i in ids))
        if failure == "timeout":
            raise httpx.ReadTimeout("timeout")
        return {
            "missing": batch(),
            "duplicate": batch(article(51), article(51)),
            "wrong": batch(article(5)),
        }[failure]

    trace = await fetch(respond)
    assert trace["count"] is None and trace["checked"] == 50 and trace["kept"] == 0
    assert trace["failure"] == ("timeout" if failure == "timeout" else "invalid_response")
    assert "bibliography" not in trace


async def test_recheck_before_fetch():
    calls = []

    async def check():
        return not calls

    def respond(request):
        calls.append(request)
        return found(2)

    with run_access(SERVICES, [], check, None), pytest.raises(AccessChanged):
        await fetch(respond)
    assert len(calls) == 1


async def test_scope_requires_explicit_pubmed_and_review_matches_filters(monkeypatch):
    async def propose(*args):
        return PROPOSAL

    async def ordinary(*args):
        return ["melanoma"], "ClinicalTrials.gov", []

    monkeypatch.setattr(evidence, "proposal", propose)
    monkeypatch.setattr(evidence, "plan", ordinary)
    plan = await evidence.prepare("research", QUESTION, [], [PUBMED, TRIALS], None)
    assert "bibliography" not in plan
    with run_access({PUBMED: "Europe PMC"}, [], None, None):
        assert await evidence.prepare("papers", QUESTION, [], [], None) == {}
    plan = await evidence.prepare("deep", QUESTION, [], [PUBMED], None)
    plan.update(policy="valid", queries=evidence.preview_search(plan, SERVICES))
    turn = SimpleNamespace(plan=plan)
    assert evidence.matches_review(turn, SERVICES)
    assert not evidence.matches_review(turn, {PUBMED: "Europe PMC"})
    plan["bibliography"]["years"] = []
    assert not evidence.matches_review(turn, SERVICES)
    with pytest.raises(ValueError):
        evidence.preview_search({**plan, "registry": {}}, SERVICES)


@pytest.mark.django_db(transaction=True)
def test_approved_inventory_in_chat(client, monkeypatch):
    calls = []

    async def propose(*args):
        return PROPOSAL

    async def respond(self, request):
        assert request.url.host == "eutils.ncbi.nlm.nih.gov"
        p = request.url.params
        calls.append(p)
        if "term" in p:
            assert p["term"] == QUERY and p["retmax"] == "2000"
            return found(51)
        return batch(*(article(i) for i in p["id"].split(",")))

    monkeypatch.setattr(evidence, "proposal", propose)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr("solvio.agent.generate", lambda *args, **kw: pytest.fail("No model totals"))

    def run():
        async_to_sync(worker.execute)(async_to_sync(worker.claim)())

    job = client.post(
        "/api/chat",
        {"question": QUESTION, "mode": "papers", "reviewSearch": True},
        content_type="application/json",
    )
    run()
    turn = Turn.objects.get(pk=job.json()["id"])
    assert turn.status == "awaiting" and not calls
    (query,) = turn.plan["queries"]
    assert query["query"] == QUERY and query["requestLimit"] == 43
    assert (
        client.post(
            f"/api/runs/{turn.pk}/decision",
            {"decision": "approve"},
            content_type="application/json",
        ).status_code
        == 200
    )
    run()
    turn.refresh_from_db()
    assert turn.status == "complete" and len(calls) == 3 and calls[-1]["id"] == "51"
    assert "51 unique PMIDs" in turn.answer and not turn.sources
    (trace,) = client.get(f"/api/runs/{turn.pk}/evidence").json()["searches"]
    assert trace["pages"] == 2 and trace["kept"] == len(trace["bibliography"]["rows"]) == 51


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("case", ["ids", "batch", "review", "tampered", "policy", "stop", "retry"])
def test_worker_resumes_verified_batches_only(client, monkeypatch, settings, case):
    calls, plans = [], []
    save = worker.update_job

    async def propose(*args):
        plans.append(QUESTION)
        return PROPOSAL

    async def respond(self, request):
        p = request.url.params
        if "term" in p:
            calls.append("search")
            return found(101)
        ids = p["id"].split(",")
        calls.append(ids[0])
        if case == "retry" and ids[0] == "1" and calls.count("1") == 1:
            return httpx.Response(502)
        return batch(*(article(i) for i in ids))

    async def crash_after_commit(turn, **fields):
        written = await save(turn, **fields)
        saved = (fields.get("retrieval") or {}).get("pubmedBatch")
        if saved and len(saved["rows"]) == (0 if case == "ids" else 50):
            raise asyncio.CancelledError
        return written

    monkeypatch.setattr(evidence, "proposal", propose)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    claim, execute = async_to_sync(worker.claim), async_to_sync(worker.execute)
    job = client.post(
        "/api/chat",
        {
            "question": QUESTION,
            "mode": "papers",
            "reviewSearch": case == "review",
            "publicationScreen": {"priority": "Text", "flag": ""},
        },
        content_type="application/json",
    )
    pk = job.json()["id"]
    if case == "review":
        execute(claim())
        assert not calls
        assert (
            client.post(
                f"/api/runs/{pk}/decision", {"decision": "approve"}, content_type="application/json"
            ).status_code
            == 200
        )

    first = claim()
    with monkeypatch.context() as patch:
        patch.setattr(worker, "update_job", crash_after_commit)
        with pytest.raises(asyncio.CancelledError):
            execute(first)
    turn = Turn.objects.get(pk=pk)
    saved = turn.retrieval["pubmedBatch"]
    checked = len(saved["rows"])
    assert str(checked) + " of 101" in turn.stage
    assert not turn.searches and not turn.plan["finished"] and len(saved["ids"]) == 101
    view = client.get(f"/api/conversations/{turn.thread_id}").json()["turns"][0]
    assert "retrieval" not in view and "pubmedBatch" not in view["plan"]
    assert client.get(f"/api/runs/{pk}/evidence").status_code == 404
    if case == "tampered":
        saved["ids"][-1] = "999"
        turn.save(update_fields=["retrieval"])
    if case == "stop":
        assert (
            client.post(f"/api/runs/{pk}/stop", {}, content_type="application/json").status_code
            == 200
        )
    Turn.objects.filter(pk=pk).update(started=timezone.now() - timedelta(minutes=5))
    async_to_sync(worker.expire)()
    if case == "policy":
        settings.SEARCH_SERVICES = {}
    if case == "stop":
        assert claim() is None
    else:
        resumed = claim()
        assert resumed.pk == first.pk
        assert not async_to_sync(worker.update_job)(first, stage="late")
        execute(resumed)
    turn.refresh_from_db()
    assert turn.retrieval is None and plans == [QUESTION]
    if case in ("stop", "policy", "tampered"):
        assert turn.status in ("failed", "stopped") and calls == ["search", "1"]
        assert not turn.searches or "bibliography" not in turn.searches[0]
        return
    assert turn.status == "complete"
    assert calls == ["search", "1"] + (["1"] if case == "retry" else []) + ["51", "101"]
    (trace,) = turn.searches
    assert trace["time"] == saved["time"] and trace["resumedRecords"] == checked
    assert trace["requests"] == len(calls)
    assert trace.get("retries", 0) == (case == "retry")
    assert trace["pages"] == 3 and trace["kept"] == trace["checked"] == 101
    assert trace["bibliography"]["groups"] == {"priority": 101}
    assert [r["pmid"] for r in trace["bibliography"]["rows"]] == saved["ids"]


async def test_inventory_past_old_limit():
    def respond(request):
        if "term" in request.url.params:
            return found(2000)
        ids = request.url.params["id"].split(",")
        assert len(ids) == 50
        return batch(*(article(i) for i in ids))

    trace = await fetch(respond)
    assert trace["kept"] == trace["checked"] == 2000
    assert trace["pages"] == 40 and trace["requests"] == 41
    assert trace["bibliography"]["years"]["2024"] == 2000


SCREEN = {"priority": "PD-1, checkpoint blockade", "flag": "mouse, in vitro"}


@pytest.mark.parametrize(
    "criteria",
    [
        {},
        {"priority": "a", "flag": ""},
        {"priority": "term, TERM", "flag": ""},
        {"priority": "term", "flag": "Term"},
        {"priority": "", "flag": " "},
        {"priority": "aa,bb,cc,dd,ee,ff", "flag": ""},
        {"priority": "a" * 61, "flag": ""},
        {"priority": "abc", "flag": "aa", "replace": "x"},
        {"priority": [], "flag": "x"},
    ],
)
def test_invalid_screen(criteria):
    with pytest.raises(ValueError):
        inventory.screening_rules(criteria)


def test_phrase_boundaries_conflicts_and_missing_abstracts():
    rules = inventory.screening_rules(SCREEN)

    def apply(title, abstract):
        return inventory.triage({"title": title, "abstractText": abstract}, rules)

    assert apply("PD-10", "mousepad")["group"] == "unmatched"
    assert apply("PD-1", "")["group"] == "review"
    assert apply("pd-1", "in vitro") == {
        "group": "review",
        "priority": ["PD-1"],
        "flag": ["in vitro"],
    }
    assert apply("Studies", "CHECKPOINT   blockade.")["group"] == "priority"
    assert apply("Mouse models", "Results")["group"] == "flag"
    assert apply("checkpoint", "blockade")["group"] == "unmatched"


@pytest.mark.django_db(transaction=True)
def test_local_screen_approved_and_persisted(client, monkeypatch):
    calls = []
    question = QUESTION.replace("How many", "Find")

    async def propose(prompt, latest, previous, route):
        assert latest == question and not previous
        assert "in vitro" not in prompt
        return PROPOSAL

    async def respond(self, request):
        calls.append(request)
        assert "mouse" not in str(request.url) and "PD-1" not in str(request.url)
        if "term" in request.url.params:
            assert request.url.params["term"] == QUERY
            return found(6)
        return batch(
            article(1, abstract="A study of PD-1. Original text."),
            article(2, abstract="In vitro results."),
            article(3, abstract="mouse PD-1"),
            article(4, abstract=""),
            article(5),
            article(6, kind="Retracted Publication", abstract="PD-1"),
        )

    monkeypatch.setattr(evidence, "proposal", propose)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)

    def submit(mode, screen):
        return client.post(
            "/api/chat",
            {"mode": mode, "publicationScreen": screen, "question": question, "reviewSearch": True},
            content_type="application/json",
        )

    assert submit("research", SCREEN).status_code == 400
    assert submit("papers", {"priority": "", "flag": ""}).status_code == 400
    pk = submit("papers", SCREEN).json()["id"]
    execute, claim = async_to_sync(worker.execute), async_to_sync(worker.claim)
    execute(claim())
    turn = Turn.objects.get(pk=pk)
    assert turn.status == "awaiting" and not calls
    assert turn.plan["queries"][0]["localScreen"] == SCREEN
    turn.plan["bibliography"]["screen"]["priority"] = "altered"
    assert not evidence.matches_review(turn, SERVICES)
    assert (
        client.post(
            f"/api/runs/{pk}/decision", {"decision": "approve"}, content_type="application/json"
        ).status_code
        == 200
    )
    execute(claim())
    turn.refresh_from_db()
    assert turn.status == "complete" and len(calls) == 2
    assert "Original text." not in str(turn.searches)
    assert turn.plan["bibliography"]["screen"] == SCREEN
    (trace,) = turn.searches
    assert trace["kept"] == 5
    assert trace["bibliography"]["groups"] == {
        "priority": 1,
        "flag": 1,
        "review": 2,
        "unmatched": 1,
    }
    assert "triage" not in trace["bibliography"]["rows"][-1]
    assert "1 priority" in turn.answer and "2 for manual review" in turn.answer


def test_saved_rules_bound_to_original_search():
    spec = {**SPEC, "screen": SCREEN}
    state = inventory.checkpoint(spec, "2026-12-14T10:30:00+00:00", ["1"], [], 0, 1100)
    inventory.validate_checkpoint(state, spec)
    with pytest.raises(inventory.Incomplete):
        inventory.validate_checkpoint(state, SPEC)


def test_explain_years_outside_publication_search():
    rows = [
        dict(year=y, excluded=False, doi="", alerts=[], abstract=True) for y in (2023, 2024, None)
    ]
    result = inventory.summarize(rows, [2024, 2024])
    assert result["outsideYears"] == 1
    assert result["years"] == {"2023": 1, "2024": 1, "Undated": 1}
    answer = inventory.answer(
        dict(bibliography=result, query="2024:2024[dp]", count=3, kept=3, time="2026-12-15")
    )
    assert "1 retained record has a citation year outside" in answer
    assert "outsideYears" not in inventory.summarize(rows, [])
