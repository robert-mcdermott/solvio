import json
from uuid import uuid4

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User

from solvio import agent, evidence, inventory_review, ncbi, review, study_review, worker
from solvio.meter import Meter
from solvio.models import Conversation, Turn
from solvio.search_policy import signature
from solvio.sources import PUBMED
from solvio.study_passages import FIELDS

pytestmark = pytest.mark.django_db(transaction=True)
claim = async_to_sync(worker.claim)


def post(client, path, **data):
    return client.post("/api/" + path, data, content_type="application/json")


def step(turn):
    job = claim()
    assert job and job.pk == turn.pk
    async_to_sync(worker.execute)(job)
    turn.refresh_from_db()


def decide(client, turn, action="approve", **kw):
    return post(
        client, f"runs/{turn.pk}/decision", decision=action, reviewId=turn.plan["reviewId"], **kw
    )


@pytest.fixture
def inventory(client, monkeypatch, settings):
    owner = User.objects.create_user("reader")
    client.force_login(owner)
    settings.SEARCH_SERVICES = {PUBMED: ncbi.NCBI}
    thread = Conversation.objects.create(owner=owner, title="Example")
    rows = [
        dict(
            pmid=str(i),
            abstract=i != 11,
            excluded=i == 12,
            alerts=[{"kind": "correction"}] if i == 13 else [],
        )
        for i in range(1, 14)
    ]
    parent = Turn.objects.create(
        thread=thread,
        mode="papers",
        status="complete",
        question="Private history",
        answer="Private history",
        plan={"bibliography": {}},
        searches=[{"kind": PUBMED, "service": ncbi.NCBI, "bibliography": {"rows": rows}}],
    )
    state = {
        "requests": [],
        "calls": [],
        "payload": {
            "thread": str(thread.pk),
            "question": "Which cohorts report fatigue outcomes?",
            "mode": "investigation",
            "studyReview": True,
            "screenStudies": True,
            "inventoryReview": {
                "turn": str(parent.pk),
                "pmids": ["2", "1", "3", "4", "5", "6"],
                "assist": True,
            },
        },
    }

    async def pace():
        pass

    async def respond(self, request):
        assert request.url.host == "eutils.ncbi.nlm.nih.gov" and request.url.path.endswith(
            "/efetch.fcgi"
        )
        ids = request.url.params["id"].split(",")
        state["requests"].append(ids)
        if state.get("omit"):
            ids = ids[1:]
        articles = "".join(
            f"""<PubmedArticle><MedlineCitation><PMID>{i}</PMID><Article>
            <ArticleTitle>Study {i}</ArticleTitle><Abstract><AbstractText>Sample {i} enrolled adults. Fatigue was measured in group {i}.</AbstractText></Abstract>
            </Article></MedlineCitation></PubmedArticle>"""
            for i in reversed(ids)
        )
        return httpx.Response(200, content="<PubmedArticleSet>" + articles + "</PubmedArticleSet>")

    async def suggest(system, messages, **kwargs):
        state["calls"].append("screen")
        assert "Private history" not in str(messages) and kwargs["stage"] == "planning"
        assert (await Turn.objects.aget(status="running")).retrieval is None
        Meter(kwargs["route"], "planning").report(100, 30)
        records = json.loads(messages[0]["content"])["records"]
        yield (
            "invalid"
            if state.get("invalid")
            else json.dumps({k: ["Population", k + ".1"] for k in records})
        )

    monkeypatch.setattr(ncbi, "pace", pace)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr(inventory_review, "generate", suggest)
    monkeypatch.setattr(evidence, "generate", lambda *a, **kw: pytest.fail("No discovery planner"))
    return state


def begin(client, inventory):
    response = post(client, "chat", **inventory["payload"])
    assert response.status_code == 202, response.content
    turn = Turn.objects.get(pk=response.json()["id"])
    step(turn)
    assert turn.status == "awaiting" and not inventory["requests"] and not inventory["calls"]
    assert [q["query"] for q in turn.plan["queries"]] == ["2,1,3,4,5", "6"]
    return turn


def screen(client, inventory):
    turn = begin(client, inventory)
    assert decide(client, turn).status_code == 200
    for expected in ["search", "extraction"]:
        step(turn)
        assert turn.plan["resumeAt"] == expected
    step(turn)
    assert inventory["requests"] == [["2", "1", "3", "4", "5"], ["6"]]
    return turn


def test_decisions_control_extraction_synthesis_and_report(client, inventory, monkeypatch):
    turn = screen(client, inventory)
    assert turn.status == "awaiting" and claim() is None
    assert "choices" not in turn.plan["screening"]
    assert turn.plan["suggestions"]["1"] == {
        "label": "Population",
        "quote": "Sample 2 enrolled adults.",
    }
    choices = dict.fromkeys(["1", "2", "3", "4", "5", "6"], "Outcome")
    choices["1"] = choices["6"] = "Include"
    choices["3"] = "Defer"
    assert (
        decide(client, turn, "select", criteria="Private note", choices=choices).status_code == 200
    )
    assert decide(client, turn, "select", criteria="changed", choices=choices).status_code == 409

    async def extract(system, messages, **kw):
        records = json.loads(messages[0]["content"])
        assert (
            list(records) == ["R1", "R2"] and records["R2"]["R2.1"] == "Sample 6 enrolled adults."
        )
        yield json.dumps({k: dict.fromkeys(FIELDS) | {"outcomes": k + ".2"} for k in records})

    async def synthesis(system, messages, **kw):
        assert len(messages) == 1 and all(
            t not in str(messages)
            for t in ("Private note", "Sample 1 enrolled", "Private history", "suggestions")
        )
        assert [r["number"] for r in json.loads(messages[0]["content"])["records"]] == [1, 6]
        yield "Fatigue was measured in group 6 [6]."

    async def assess(system, messages, **kw):
        assert "Sample 1 enrolled" not in str(messages)
        yield json.dumps(
            [{"index": 0, "verdict": "support", "quote": "Fatigue was measured in group 6."}]
        )

    monkeypatch.setattr(study_review, "generate", extract)
    monkeypatch.setattr(agent, "generate", synthesis)
    monkeypatch.setattr(review, "generate", assess)
    for _ in range(3):
        step(turn)
    assert turn.status == "complete" and turn.review[0]["verdict"] == "support"
    detail = client.get(f"/api/conversations/{turn.thread_id}").json()["turns"][-1]
    assert detail["plan"]["screening"]["choices"] == choices
    report = client.get(f"/api/runs/{turn.pk}/synthesis").json()
    assert [r["source"] for r in report["table"]["rows"]] == [1, 6]
    assert len(report["table"]["skipped"]) == 4
    assert report["table"]["skipped"][1] == {"source": 3, "reason": "Deferred for later review"}
    assert inventory["calls"] == ["screen"]


@pytest.mark.parametrize("case", ["manual", "invalid", "missing", "revoke", "assistChanged"])
def test_boundaries(client, inventory, settings, case):
    if case in ("revoke", "assistChanged"):
        turn = begin(client, inventory)
        if case == "revoke":
            settings.SEARCH_SERVICES = {}
        else:
            turn.plan["inventoryReview"]["assist"] = False
            turn.save(update_fields=["plan"])
        assert decide(client, turn).status_code == 409
        assert not inventory["requests"] and claim() is None
        return
    inventory["invalid"] = case == "invalid"
    inventory["omit"] = case == "missing"
    inventory["payload"]["inventoryReview"]["assist"] = case != "manual"
    turn = screen(client, inventory)
    if case == "missing":
        assert turn.status == "failed" and not inventory["calls"] and "screening" not in turn.plan
        return
    assert turn.status == "awaiting" and not turn.plan.get("suggestions")
    assert inventory["calls"] == ([] if case == "manual" else ["screen"])
    assert (
        decide(
            client, turn, "select", criteria="", choices={str(i): "Outcome" for i in range(1, 7)}
        ).status_code
        == 200
    )
    turn.refresh_from_db()
    assert (
        turn.status == "stopped" and len(turn.plan["screening"]["choices"]) == 6 and claim() is None
    )


def test_untrusted_selection(client, inventory):
    payload = inventory["payload"]
    batch = payload["inventoryReview"]
    for ids in (
        ["11"],
        ["12"],
        ["13"],
        ["20"],
        ["1", "1"],
        [],
        ["X"],
        list(map(str, range(1, 12))),
    ):
        assert post(
            client, "chat", **(payload | {"inventoryReview": batch | {"pmids": ids}})
        ).status_code in (400, 409)
    assert (
        post(
            client, "chat", **(payload | {"inventoryReview": batch | {"turn": str(uuid4())}})
        ).status_code
        == 409
    )
    other = Conversation.objects.create(owner=User.objects.get(username="reader"), title="Other")
    assert post(client, "chat", **(payload | {"thread": str(other.pk)})).status_code == 409
    assert claim() is None


def test_untrusted_proposals():
    records = {"R1": {"R1.1": "Text."}}
    assert inventory_review.parse('{"R1":["Unclear",null]}', records) == {"1": {"label": "Unclear"}}
    for raw in [
        "{}",
        '{"R1":["Include","R2.1"]}',
        '{"R1":["Exclude","invented"]}',
        '{"R1":["Include",null]}',
        '{"R1":["Unclear",null],"R1":["Include","R1.1"]}',
    ]:
        with pytest.raises(ValueError):
            inventory_review.parse(raw, records)


def saved_batch(parent, ids, *, omit=None):
    sources = [
        {
            "kind": PUBMED,
            "key": "PMID " + uid,
            "title": "Study " + uid,
            "excerpt": f"Fatigue decreased by {uid} points at week 8.",
        }
        for uid in ids
    ]
    choices = {str(i): "Include" if uid != omit else "Outcome" for i, uid in enumerate(ids, 1)}
    plan = {
        "inventoryReview": {"turn": str(parent.pk), "pmids": ids, "assist": False},
        "screenStudies": True,
        "studyReview": True,
        "checkpoint": "approved",
        "synthesisSaved": True,
        "screening": {
            **study_review.candidates(sources, inventory=True),
            "choices": choices,
            "criteria": "Private note",
        },
    }
    item = Turn(
        thread=parent.thread,
        status="complete",
        mode="investigation",
        question="Old question",
        answer="Old answer",
        plan=plan,
        sources=sources,
        searches=[
            {
                "kind": PUBMED,
                "service": ncbi.NCBI,
                "query": ",".join(ids),
                "focus": "Selected abstracts",
                "time": "2026-01-01",
                "count": len(ids),
                "kept": len(ids),
                "citations": list(range(1, len(ids) + 1)),
            }
        ],
    )
    selected, skipped = study_review.selection(item)
    plan["studyTable"] = study_review.snapshot(
        selected,
        skipped,
        [dict.fromkeys(FIELDS) | {"outcomes": 1} for _ in selected],
        sources=sources,
    )
    item.save()
    return item


@pytest.fixture
def combined(inventory):
    parent = Turn.objects.get()
    groups = [
        saved_batch(parent, ["1", "2", "3", "4"], omit="2"),
        saved_batch(parent, ["5", "6", "7"]),
    ]
    papers = [
        {"review": str(t.pk), "pmid": uid}
        for t in groups
        for uid in t.plan["inventoryReview"]["pmids"]
        if uid != "2"
    ]
    return {
        "thread": str(parent.thread_id),
        "question": "Compare outcomes",
        "mode": "investigation",
        "studyReview": True,
        "searchPolicy": signature(),
        "combinedReview": {"turn": str(parent.pk), "papers": papers},
    }


def ranked_parent(parent):
    parent.plan = {"topicScreen": True, "sources": [PUBMED]}
    parent.searches = [
        {
            "kind": PUBMED,
            "service": ncbi.NCBI,
            "topicScreen": [{"pmid": str(i), "flagged": i == 12} for i in range(1, 13)],
        }
    ]
    parent.save()


def test_ranked_candidates_to_screening(client, inventory):
    parent = Turn.objects.get()
    ranked_parent(parent)
    payload = inventory["payload"]
    batch = payload["inventoryReview"]
    for invalid in ("12", "1234"):
        request = payload | {"inventoryReview": batch | {"pmids": [invalid]}}
        assert post(client, "chat", **request).status_code == 409
    turn = screen(client, inventory)
    assert turn.status == "awaiting" and len(turn.plan["suggestions"]) == 6


@pytest.mark.parametrize("ranked", [False, True])
def test_combined_review_reuses_verified_excerpts(client, combined, inventory, monkeypatch, ranked):
    if ranked:
        ranked_parent(Turn.objects.get(pk=combined["combinedReview"]["turn"]))

    async def answer(system, messages, **kw):
        assert (
            len(messages) == 1
            and "Old answer" not in str(messages)
            and "Private note" not in str(messages)
        )
        payload = json.loads(messages[0]["content"])
        assert [row["number"] for row in payload["records"]] == list(range(1, 7))
        assert [s["citations"] for s in payload["searches"]] == [[1, 2, 3], [4, 5, 6]]
        yield "Fatigue decreased by 7 points at week 8 [6]."

    async def check(system, messages, **kw):
        yield json.dumps(
            [
                {
                    "index": 0,
                    "verdict": "support",
                    "quote": "Fatigue decreased by 7 points at week 8.",
                }
            ]
        )

    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(review, "generate", check)
    monkeypatch.setattr(
        study_review, "generate", lambda *a, **kw: pytest.fail("Unexpected extraction")
    )
    accepted = post(client, "chat", **combined)
    assert accepted.status_code == 202, accepted.content
    turn = Turn.objects.get(pk=accepted.json()["id"])
    step(turn)
    assert turn.plan.get("resumeAt") == "review", turn.notice
    step(turn)
    assert turn.status == "complete" and turn.review[0]["verdict"] == "support"
    assert not inventory["requests"] and not inventory["calls"]
    report = client.get(f"/api/runs/{turn.pk}/synthesis").json()
    assert report["screened"] and len(report["table"]["comparison"]["pairs"]) == 15
    assert [s["key"] for s in report["sources"]] == ["PMID " + uid for uid in "134567"]
    assert len({s["review"] for s in report["searches"]}) == 2


@pytest.mark.parametrize(
    "case",
    [
        "duplicate",
        "excluded",
        "stale",
        "template",
        "tampered",
        "wrong_parent",
        "single",
        "too_many",
        "policy",
    ],
)
def test_combined_review_rejects_invalid_scope(client, combined, case):
    request = combined["combinedReview"]
    papers = request["papers"]
    if case == "duplicate":
        papers.append(papers[0])
    if case == "excluded":
        papers[0]["pmid"] = "2"
    if case == "stale":
        saved_batch(Turn.objects.get(pk=request["turn"]), ["1", "9"], omit="1")
    if case == "template":
        combined["studyTemplate"] = "outcomes"
    if case == "tampered":
        t = Turn.objects.get(pk=papers[0]["review"])
        t.plan["studyTable"]["rows"][0]["quotes"]["1"] = "Invented text."
        t.save()
    if case == "wrong_parent":
        request["turn"] = str(uuid4())
    if case == "single":
        request["papers"] = papers[:3]
    if case == "too_many":
        request["papers"] = papers * 3
    if case == "policy":
        combined["searchPolicy"] = "old"
    assert post(client, "chat", **combined).status_code in (400, 409)
    assert claim() is None


def test_three_full_batches_produce_all_pairs(client, inventory):
    parent = Turn.objects.get()
    rows = parent.searches[0]["bibliography"]["rows"]
    rows[:] = [dict(rows[0], pmid=str(n)) for n in range(1, 16)]
    parent.save()
    refs = []
    for start in (1, 6, 11):
        ids = [str(n) for n in range(start, start + 5)]
        batch = saved_batch(parent, ids)
        refs.extend({"review": str(batch.pk), "pmid": uid} for uid in ids)
    result = post(
        client,
        "chat",
        thread=str(parent.thread_id),
        mode="investigation",
        studyReview=True,
        question="Compare all cohorts",
        searchPolicy=signature(),
        combinedReview={"turn": str(parent.pk), "papers": refs},
    )
    assert result.status_code == 202
    turn = Turn.objects.get(pk=result.json()["id"])
    assert len(study_review.checked_records(turn)) == 15
    assert len(turn.plan["studyTable"]["comparison"]["pairs"]) == 105
    assert [r["citations"] for r in turn.searches] == [list(range(i, i + 5)) for i in (1, 6, 11)]
    assert not inventory["requests"]


@pytest.mark.parametrize("case", ["screen", "combine", "tamper", "missing", "stale"])
def test_project_titles_to_screened_synthesis(client, inventory, monkeypatch, settings, case):
    from solvio.reporter import PUBLICATION_LIMIT
    from solvio.sources import REPORTER

    settings.SEARCH_SERVICES = {PUBMED: ncbi.NCBI, REPORTER: REPORTER}
    parent = Turn.objects.get()
    projects = [{"applicationId": i, "coreProject": f"R01XX{i:06}"} for i in (1, 2)]
    parent.mode = "research"
    parent.tools = [REPORTER, PUBMED]
    parent.plan = {
        "policy": signature(),
        "projectLink": {"projects": projects, "turn": str(uuid4())},
        "sources": [REPORTER],
    }
    ids = [str(i) for i in range(1, 55)]
    parent.searches = [
        {
            "service": REPORTER,
            "kind": REPORTER,
            "query": project["coreProject"],
            "count": len(matches),
            "checked": len(matches),
            "kept": len(matches),
            "limit": PUBLICATION_LIMIT,
            "linkedPmids": matches,
            "time": "2026-12-16",
        }
        for project, matches in zip(projects, [ids[:5], ids[4:]], strict=True)
    ]
    parent.save()

    def preview(pmids):
        return post(
            client,
            "chat",
            thread=str(parent.thread_id),
            mode="research",
            question="Preview titles",
            tools=parent.tools,
            searchPolicy=signature(),
            projectPapers={"turn": str(parent.pk), "previewIds": pmids},
        )

    for bad in (["1", "1"], ["999"], ["1", "XYZ"], []):
        assert preview(bad).status_code in (400, 409)
    response = preview(ids)
    assert response.status_code == 202, response.content
    listing = Turn.objects.get(pk=response.json()["id"])
    step(listing)
    assert listing.status == "awaiting", listing.notice
    assert listing.plan["queries"][0]["limit"] == 54
    assert not inventory["calls"] and not inventory["requests"]
    if case == "tamper":
        listing.plan["bibliography"]["linkedIds"].reverse()
        listing.save()
        assert decide(client, listing).status_code == 409
        assert not inventory["requests"]
        return
    inventory["omit"] = case == "missing"
    assert decide(client, listing).status_code == 200
    step(listing)
    if case == "missing":
        assert listing.status == "failed" and "bibliography" not in listing.searches[0]
        return
    assert listing.status == "complete", listing.notice
    assert inventory["requests"] == [ids[:50], ids[50:]] and not inventory["calls"]
    assert listing.searches[0]["bibliography"]["rows"][2]["title"] == "Study 3"
    inventory["requests"].clear()
    inventory["payload"]["inventoryReview"]["turn"] = str(listing.pk)
    if case == "stale":
        settings.SEARCH_SERVICES = {PUBMED: ncbi.NCBI}
        assert post(client, "chat", **inventory["payload"]).status_code == 409
        return
    if case == "screen":
        turn = screen(client, inventory)
        assert turn.status == "awaiting" and inventory["calls"] == ["screen"]
        assert turn.plan["fundingLinks"]["projects"][1]["pmids"] == ["5", "6"]
        assert turn.plan["suggestions"]["1"]["label"] == "Population"
        return
    a = saved_batch(listing, ["1", "5"])
    b = saved_batch(listing, ["6", "7"])

    async def answer(system, messages, **kw):
        data = json.loads(messages[0]["content"])
        assert len(messages) == 1 and "Count a shared publication once" in system
        assert [p["citations"] for p in data["linkedProjects"]] == [[1, 2], [2, 3]]
        yield "Fatigue decreased by 5 points at week 8 [2]."

    async def check(*args, **kwargs):
        yield json.dumps(
            [
                {
                    "index": 0,
                    "verdict": "support",
                    "quote": "Fatigue decreased by 5 points at week 8.",
                }
            ]
        )

    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(review, "generate", check)
    papers = [{"review": str(t.pk), "pmid": uid} for t, uid in [(a, "1"), (a, "5"), (b, "7")]]
    result = post(
        client,
        "chat",
        thread=str(parent.thread_id),
        mode="investigation",
        studyReview=True,
        question="Compare studies",
        searchPolicy=signature(),
        combinedReview={"turn": str(listing.pk), "papers": papers},
    )
    assert result.status_code == 202, result.content
    turn = Turn.objects.get(pk=result.json()["id"])
    step(turn)
    step(turn)
    assert turn.status == "complete" and not inventory["requests"]
    report = client.get(f"/api/runs/{turn.pk}/synthesis").json()
    assert [p["citations"] for p in report["fundedProjects"]] == [[1, 2], [2, 3]]
    assert report["assessments"][0]["claims"][0]["verdict"] == "support"
