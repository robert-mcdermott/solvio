"""Offline integration fixtures for the bounded follow-up planner."""

import json
from datetime import timedelta

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.utils import timezone

from solvio import adaptive, agent, evidence, worker
from solvio.budget import BudgetDenied
from solvio.meter import Meter
from solvio.models import Lab, LabUsage, Turn
from solvio.outbound import before_inference
from solvio.sources import PMC, PUBMED, TRIALS

pytestmark = pytest.mark.django_db(transaction=True)
SEARCH = {
    "action": "search",
    "basis": 1,
    "tool": "search_trials",
    "terms": ["survey", "followup"],
    "gap": "outcomes",
}


def post(client, path, **payload):
    return client.post("/api/" + path, payload, content_type="application/json")


def step(turn):
    job = async_to_sync(worker.claim)()
    assert job and job.pk == turn.pk
    async_to_sync(worker.execute)(job)
    turn.refresh_from_db()


def approve(client, turn, **patch):
    return post(
        client,
        f"runs/{turn.pk}/decision",
        **({"decision": "approve", "reviewId": turn.plan["reviewId"]} | patch),
    )


@pytest.fixture
def start(client, monkeypatch):
    client.force_login(User.objects.create_user("researcher"))
    lab = post(client, "labs", name="Lab").json()["id"]
    client.defaults["HTTP_X_SOLVIO_LAB"] = lab
    state = {"calls": [], "decision": SEARCH}

    async def initial(*args, **kwargs):
        yield '{"terms":["survey","patients","age"]}'

    async def decide(system, messages, **kwargs):
        assert kwargs["stage"] in ("followup", "followup2") and kwargs["planning"]
        state["prompt"] = json.loads(messages[0]["content"])
        state["calls"].append("decision")
        await before_inference(kwargs["stage"])
        Meter(kwargs["route"], kwargs["stage"]).report(10, 7)
        if state.get("timeout"):
            raise TimeoutError
        yield json.dumps(state["second"] if kwargs["stage"] == "followup2" else state["decision"])

    async def retrieve(kind, terms):
        state["calls"].append(kind)
        state.setdefault("terms", []).append(terms)
        if state.get("error") == kind:
            return [{"kind": kind, "count": None, "error": "Timed out"}], []
        if "fetch" in state:
            rows = state["fetch"](kind, terms)
            return [{"kind": kind, "count": len(rows)}], rows
        key = "PMID 1" if terms[1] == "patients" else "NCT01234567" if kind == TRIALS else "PMID 2"
        return [{"kind": kind, "count": 1}], [
            {"kind": kind, "key": key, "title": "Example", "excerpt": "A" * 1200 + "tail"}
        ]

    async def answer(system, messages, **kwargs):
        state["calls"].append("answer")
        state["payload"] = json.loads(messages[-1]["content"])
        yield "Summary [1]"

    async def assess(*args):
        return [], ""

    monkeypatch.setattr(evidence, "generate", initial)
    monkeypatch.setattr(adaptive, "generate", decide)
    monkeypatch.setattr(evidence, "retrieve", retrieve)
    monkeypatch.setattr(agent, "generate", answer)
    monkeypatch.setattr(agent, "assess", assess)

    def begin(**options):
        job = post(
            client,
            "chat",
            mode="investigation",
            adaptive=True,
            question="Which outcomes?",
            **options,
        )
        turn = Turn.objects.get(pk=job.json()["id"])
        step(turn)
        assert turn.status == "awaiting" and not state["calls"]
        state["first"] = turn.plan["reviewId"]
        assert approve(client, turn).status_code == 200
        step(turn)
        step(turn)
        return turn

    return state, begin


@pytest.mark.parametrize("kind", [PUBMED, PMC, TRIALS])
def test_single_scoped_followup_across_worker_restart(start, client, kind):
    state, begin = start
    state["decision"] = SEARCH | {"tool": adaptive.TOOLS[kind].id}
    turn = begin()
    assert turn.status == "awaiting" and turn.retrieval is None
    assert state["calls"] == [PUBMED, "decision"]
    assert set(state["prompt"]) == {"tools", "question", "previous", "records"}
    assert set(state["prompt"]["tools"]) == {"search_pubmed", "search_trials", "search_pmc"}
    assert "tail" not in str(state["prompt"])
    assert turn.plan["basisKey"] == "PMID 1"
    assert turn.plan["queries"][-1]["kind"] == kind
    assert approve(client, turn, reviewId=state["first"]).status_code == 409
    assert approve(client, turn).status_code == 200
    step(turn)
    Turn.objects.filter(pk=turn.pk).update(started=timezone.now() - timedelta(minutes=5))
    async_to_sync(worker.expire)()
    step(turn)
    step(turn)
    assert turn.status == "complete" and len(turn.sources) == 2
    assert turn.searches[-1]["citations"] == [2]
    assert state["payload"]["adaptiveDecision"] == state["decision"]
    assert state["calls"] == [PUBMED, "decision", kind, "answer"]
    assert LabUsage.objects.filter(run_id=turn.pk, stage="followup").count() == 1


@pytest.mark.parametrize(
    "choice,action",
    [
        ({"action": "finish"}, "finish"),
        ({"action": "clarify", "gap": "population"}, "clarify"),
        ({"action": "finish", "tool": "search_trials"}, "unavailable"),
        (SEARCH | {"tool": "plan_python"}, "unavailable"),
        (SEARCH | {"tool": "search_pubmed", "terms": ["Patients", "SURVEY"]}, "unavailable"),
        (SEARCH | {"terms": ["a", "A"]}, "unavailable"),
        (SEARCH | {"terms": ["A", "AND B"]}, "unavailable"),
        (SEARCH | {"endpoint": "https://example.org"}, "unavailable"),
        (SEARCH | {"basis": True}, "unavailable"),
        (SEARCH | {"basis": 2}, "unavailable"),
        (SEARCH | {"gap": "run code"}, "unavailable"),
        (None, "unavailable"),
    ],
)
def test_no_followup_without_valid_action(start, choice, action):
    state, begin = start
    state["decision"] = choice
    turn = begin()
    assert turn.plan["decision"]["action"] == action
    if action == "clarify":
        assert "population" in turn.plan["decision"]["question"]
    step(turn)
    assert turn.status == "complete" and state["calls"] == [PUBMED, "decision", "answer"]


@pytest.mark.parametrize("reason", ["cancel", "revoked", "changed", "basis"])
def test_denied_followup_preserves_first_evidence(start, client, settings, reason):
    state, begin = start
    turn = begin()
    if reason == "revoked":
        settings.SEARCH_SERVICES = {
            k: v for k, v in settings.SEARCH_SERVICES.items() if k != TRIALS
        }
    if reason == "changed":
        turn.plan["decision"]["terms"] = ["different", "values"]
        turn.save(update_fields=["plan"])
    if reason == "basis":
        turn.sources[0]["key"] = "PMID 2"
        turn.save(update_fields=["sources"])
    canceled = reason == "cancel"
    assert approve(client, turn, decision="cancel" if canceled else "approve").status_code == (
        200 if canceled else 409
    )
    turn.refresh_from_db()
    assert turn.status == "stopped" and len(turn.sources) == 1
    assert state["calls"] == [PUBMED, "decision"]


def test_scoped_prompt_and_rejected_disabled_tool(start, settings):
    settings.SEARCH_SERVICES = {PUBMED: settings.SEARCH_SERVICES[PUBMED]}
    state, begin = start
    turn = begin()
    assert list(state["prompt"]["tools"]) == ["search_pubmed"]
    assert turn.plan["decision"]["action"] == "unavailable"


def test_failed_first_search_does_not_trigger_inference(start):
    state, begin = start
    state["error"] = PUBMED
    turn = begin()
    assert turn.status == "failed" and state["calls"] == [PUBMED]


def test_planning_timeout_preserves_papers(start):
    state, begin = start
    state["timeout"] = True
    turn = begin()
    step(turn)
    assert turn.status == "complete" and "first search only" in turn.notice
    assert state["calls"] == [PUBMED, "decision", "answer"]


def test_budget_denial_leaves_saved_papers(start, monkeypatch):
    state, begin = start

    async def deny(*args):
        raise BudgetDenied("Limit reached")

    monkeypatch.setattr(worker, "reserve_call", deny)
    turn = begin()
    assert turn.status == "failed" and turn.notice == "Limit reached"
    assert len(turn.sources) == 1 and state["calls"] == [PUBMED, "decision"]
    assert not LabUsage.objects.filter(run_id=turn.pk).exists()


def test_adaptive_mode_is_explicit_and_exclusive(client):
    for patch in ({"mode": "chat"}, {"mode": "investigation", "traceTrial": True}):
        assert post(client, "chat", question="Example", adaptive=True, **patch).status_code == 400


@pytest.mark.parametrize("kind", [PUBMED, PMC, TRIALS])
def test_edit_followup_requires_fresh_approval_and_preserves_work(start, client, kind):
    state, begin = start
    state["decision"] = SEARCH | {"tool": adaptive.TOOLS[kind].id}
    turn = begin()
    first = turn.plan
    initial = turn.sources, turn.searches, turn.started, turn.usage
    terms = ["survey", "response rate"]
    assert approve(client, turn, decision="revise", terms=terms).status_code == 200
    turn.refresh_from_db()
    assert turn.status == "awaiting" and turn.plan["checkpoint"] == "ready"
    assert (turn.sources, turn.searches, turn.started, turn.usage) == initial
    assert turn.plan["expires"] == first["expires"]
    assert turn.plan["queries"][0] == first["queries"][0]
    assert turn.plan["reviewId"] != first["reviewId"]
    assert turn.plan["modelTerms"] == SEARCH["terms"]
    assert turn.plan["steps"][1]["terms"] == turn.plan["decision"]["terms"] == terms
    query = turn.plan["queries"][1]
    assert query["kind"] == kind and "response rate" in query["query"]
    assert async_to_sync(worker.claim)() is None
    for choice in ("approve", "cancel", "revise"):
        extra = {"terms": ["survey", "time"]} if choice == "revise" else {}
        assert (
            approve(client, turn, decision=choice, reviewId=first["reviewId"], **extra).status_code
            == 409
        )
    assert state["calls"] == [PUBMED, "decision"]
    event = Lab.objects.get().events.get(action="Follow-up terms revised")
    assert event.detail["tools"] == [kind] and "survey" not in str(event.detail)
    assert approve(client, turn).status_code == 200
    for _ in range(3):
        step(turn)
    assert turn.status == "complete"
    assert state["terms"] == [["survey", "patients", "age"], terms]
    assert state["payload"]["adaptiveDecision"]["terms"] == terms
    assert state["calls"] == [PUBMED, "decision", kind, "answer"]
    assert LabUsage.objects.filter(run_id=turn.pk, stage="followup").count() == 1


@pytest.mark.parametrize(
    "terms",
    [
        [],
        None,
        ["a"],
        ["abc", "ABC"],
        ["test", "and c"],
        ["a", "https://invalid"],
        ["a", "b", "a"],
        ["a", 12],
        ["patients", "Survey"],
        ["x" * 56, "b"],
        ["FOLLOWUP", "survey"],
        ["", "xyz"],
        ["one", "   two"],
    ],
)
def test_invalid_followup_edit_leaves_original_ready(client, start, terms):
    state, begin = start
    state["decision"] = SEARCH | {"tool": "search_pubmed"}
    turn = begin()
    original = turn.plan
    assert approve(client, turn, decision="revise", terms=terms).status_code == 400
    turn.refresh_from_db()
    assert turn.plan == original and turn.status == "awaiting"
    assert state["calls"] == [PUBMED, "decision"]


def test_followup_edits_only_allow_terms_and_preserve_initial_proposal(start, client):
    state, begin = start
    turn = begin()
    terms = ["survey", "methods"]
    for extra in (
        {"tool": "search_pubmed"},
        {"basis": 2},
        {"query": "test"},
        {"expires": "tomorrow"},
    ):
        assert approve(client, turn, decision="revise", terms=terms, **extra).status_code == 400
    assert approve(client, turn, terms=terms).status_code == 400
    assert approve(client, turn, decision="revise", terms=terms).status_code == 200
    turn.refresh_from_db()
    assert approve(client, turn, decision="revise", terms=SEARCH["terms"]).status_code == 200
    turn.refresh_from_db()
    assert turn.plan["modelTerms"] == turn.plan["decision"]["terms"] == SEARCH["terms"]
    assert approve(client, turn, decision="cancel").status_code == 200
    turn.refresh_from_db()
    assert turn.status == "stopped" and len(turn.sources) == 1
    assert state["calls"] == [PUBMED, "decision"]


def test_revision_does_not_extend_expiry_or_bypass_budget(start, client, monkeypatch):
    state, begin = start
    turn = begin()

    def deny(*args, **kwargs):
        raise BudgetDenied("No budget")

    monkeypatch.setattr("solvio.checkpoints.admit", deny)
    payload = dict(decision="revise", terms=["survey", "outcomes"])
    assert approve(client, turn, **payload).status_code == 429
    turn.refresh_from_db()
    assert turn.status == "awaiting" and "modelTerms" not in turn.plan
    Turn.objects.filter(pk=turn.pk).update(started=timezone.now() - timedelta(hours=25))
    assert approve(client, turn, **payload).status_code == 409
    turn.refresh_from_db()
    assert turn.status == "stopped" and "expired" in turn.notice
    assert state["calls"] == [PUBMED, "decision"]


def test_initial_search_cannot_be_revised(start, client):
    state, _ = start
    job = post(client, "chat", mode="investigation", adaptive=True, question="Which outcomes?")
    turn = Turn.objects.get(pk=job.json()["id"])
    step(turn)
    assert approve(client, turn, decision="revise", terms=["a", "b"]).status_code == 400
    assert not state["calls"]


REFINE = SEARCH | {"tool": "search_pubmed", "terms": ["fatigue", "week 8"]}
TRACE = {"action": "trace"}


def papers(kind, terms):
    first = {
        "kind": PUBMED,
        "key": "PMID 45",
        "title": "Overview",
        "excerpt": "See the primary fatigue report.",
    }
    if kind == PUBMED and terms[0] == "survey":
        return [first]
    if kind == TRIALS:
        return [
            {
                "kind": TRIALS,
                "key": identifier,
                "title": "Protocol",
                "excerpt": "Primary outcome at week 8.",
            }
            for identifier in ("NCT09876543", "NCT01234567")
        ]
    return [
        first,
        {
            "kind": PUBMED,
            "key": "PMID 46",
            "title": "Report",
            "excerpt": "Fatigue at week 8. NCT01234567",
        },
    ]


def reassess(start, client, decision=TRACE, fetch=papers):
    state, begin = start
    state.update(decision=REFINE, second=decision, fetch=fetch)
    turn = begin(multiStep=True)
    assert turn.status == "awaiting"
    state["previous"] = turn.plan["reviewId"]
    assert approve(client, turn).status_code == 200
    step(turn)
    step(turn)
    return state, turn


def test_multi_step_registration_is_grounded_and_resumable(start, client):
    state, turn = reassess(start, client)
    assert turn.status == "awaiting" and turn.retrieval is None
    assert state["calls"] == [PUBMED, "decision", PUBMED, "decision"]
    assert state["prompt"]["newRecords"] == [2]
    assert state["prompt"]["remaining"] == 1
    assert (
        state["prompt"]["trialMention"]
        == turn.plan["registration"]
        == {"id": "NCT01234567", "citations": [2]}
    )
    assert turn.plan["queries"][2]["query"] == "NCT01234567"
    assert approve(client, turn, reviewId=state["previous"]).status_code == 409
    assert approve(client, turn, decision="revise", terms=["trial", "fatigue"]).status_code == 400
    assert approve(client, turn).status_code == 200
    step(turn)
    Turn.objects.filter(pk=turn.pk).update(started=timezone.now() - timedelta(minutes=5))
    async_to_sync(worker.expire)()
    step(turn)
    step(turn)
    assert turn.status == "complete" and turn.plan["stopReason"] == "matched"
    assert [r["key"] for r in turn.sources] == ["PMID 45", "PMID 46", "NCT01234567"]
    assert [s["citations"] for s in turn.searches] == [[1], [1, 2], [3]]
    assert turn.searches[1]["duplicates"] == 1
    assert state["terms"][-1] == ["NCT01234567"]
    assert state["calls"] == [PUBMED, "decision", PUBMED, "decision", TRIALS, "answer"]
    assert state["payload"]["trialTrace"]["registryRecord"] == 3
    assert set(LabUsage.objects.filter(run_id=turn.pk).values_list("stage", flat=True)) == {
        "followup",
        "followup2",
    }


@pytest.mark.parametrize("reason", ["changed", "cancel", "revoked", "dispatched"])
def test_third_read_requires_current_approval_and_access(start, client, settings, reason):
    state, turn = reassess(start, client)
    if reason == "dispatched":
        assert approve(client, turn).status_code == 200
    if reason == "changed":
        turn.sources[1]["excerpt"] = "NCT12345678"
        turn.save(update_fields=["sources"])
    if reason in ("revoked", "dispatched"):
        settings.SEARCH_SERVICES = {PUBMED: settings.SEARCH_SERVICES[PUBMED]}
    if reason == "dispatched":
        step(turn)
    else:
        canceled = reason == "cancel"
        assert approve(client, turn, decision="cancel" if canceled else "approve").status_code == (
            200 if canceled else 409
        )
        turn.refresh_from_db()
    assert turn.status in ("stopped", "failed") and len(turn.sources) == 2
    assert state["calls"] == [PUBMED, "decision", PUBMED, "decision"]


@pytest.mark.parametrize(
    ("decision", "stop"),
    [
        ({"action": "finish"}, "finish"),
        ({"action": "clarify", "gap": "methods"}, "clarify"),
        ({"action": "trace", "id": "NCT99999999"}, "unavailable"),
        (REFINE | {"basis": 2, "terms": ["WEEK 8", "Fatigue"]}, "unavailable"),
        (SEARCH | {"basis": 2, "terms": ["NCT11223344", "trial"]}, "unavailable"),
        (SEARCH, "unavailable"),
        (SEARCH | {"basis": 3}, "unavailable"),
    ],
)
def test_second_decision_stops_safely(start, client, decision, stop):
    state, turn = reassess(start, client, decision)
    step(turn)
    assert turn.status == "complete" and turn.plan["stopReason"] == stop
    assert "registration" not in turn.plan
    assert state["calls"] == [PUBMED, "decision", PUBMED, "decision", "answer"]


@pytest.mark.parametrize(
    "outcome", ["duplicate", "ambiguous", "missing", "mismatch", "unavailable"]
)
def test_no_guessed_registration_or_repeated_read(start, client, outcome):
    def retrieve(kind, terms):
        if kind == TRIALS:
            return papers(kind, terms)[:1]
        rows = papers(kind, terms)
        if len(rows) == 2:
            if outcome == "duplicate":
                return rows[:1]
            if outcome == "ambiguous":
                rows[1]["excerpt"] += " NCT23456789"
            if outcome == "missing":
                rows[1]["excerpt"] = "Unknown."
        return rows

    state, turn = reassess(start, client, fetch=retrieve)
    if outcome in ("mismatch", "unavailable"):
        if outcome == "unavailable":
            state["error"] = TRIALS
        assert approve(client, turn).status_code == 200
        step(turn)
        step(turn)
        assert state["payload"]["trialTrace"]["registryRecord"] is None
        assert "incomplete" in turn.notice
    else:
        assert TRIALS not in state["calls"]
        if outcome == "duplicate":
            assert state["calls"].count("decision") == 1 and turn.plan["stopReason"] == "noGain"
        else:
            assert not state["prompt"]["trialMention"]
    step(turn)
    assert turn.status == "complete"
    assert all(row["kind"] == PUBMED for row in turn.sources)


def test_three_read_cap_on_general_adaptive_search(start, client):
    state, turn = reassess(start, client, SEARCH | {"basis": 2})
    assert turn.status == "awaiting" and turn.plan["nextBasisKey"] == "PMID 46"
    assert approve(client, turn).status_code == 200
    for _ in range(3):
        step(turn)
    assert turn.status == "complete" and turn.plan["stopReason"] == "limit"
    assert len(turn.sources) == 4 and "trialTrace" not in state["payload"]
    assert state["calls"].count("decision") == 2


def test_multi_step_is_opt_in(client):
    assert (
        post(client, "chat", mode="investigation", multiStep=True, question="Test").status_code
        == 400
    )


def test_primary_outcomes_survive_long_registry_summaries():
    row = evidence.trial(
        {
            "protocolSection": {
                "identificationModule": {"nctId": "NCT12345678", "briefTitle": "Example"},
                "descriptionModule": {"briefSummary": "x" * 4000},
                "outcomesModule": {
                    "primaryOutcomes": [{"measure": "Fatigue", "timeFrame": "Week 8"}]
                },
            }
        }
    )
    assert "Fatigue (Week 8)" in row["excerpt"] and len(row["excerpt"]) <= 3501


def test_trace_can_end_after_first_decision(start, client):
    state, begin = start
    state.update(decision=TRACE, fetch=lambda kind, terms: papers(kind, ["fatigue", "week 8"]))
    turn = begin(multiStep=True)
    assert turn.plan["registration"]["citations"] == [2]
    assert approve(client, turn).status_code == 200
    for _ in range(3):
        step(turn)
    assert turn.status == "complete" and turn.plan["stopReason"] == "matched"
    assert state["calls"] == [PUBMED, "decision", TRIALS, "answer"]


def test_trace_chooses_one_unambiguous_publication_across_studies(start, client):
    def results(kind, terms):
        rows = papers(kind, ["fatigue", "week 8"])
        if kind == PUBMED:
            rows[0]["excerpt"] = "A different trial NCT09998888"
        return rows

    state, begin = start
    state.update(decision={"action": "trace", "basis": 2}, fetch=results)
    turn = begin(multiStep=True)
    assert state["prompt"]["trialMention"] is None
    assert state["prompt"]["trialCandidates"] == [
        {"basis": 1, "id": "NCT09998888"},
        {"basis": 2, "id": "NCT01234567"},
    ]
    assert turn.plan["registration"] == {
        "citations": [2],
        "id": "NCT01234567",
        "otherIds": True,
        "paperKey": "PMID 46",
    }
    assert approve(client, turn).status_code == 200
    for _ in range(3):
        step(turn)
    assert turn.status == "complete" and state["terms"][-1] == ["NCT01234567"]
    assert turn.sources[2]["key"] == "NCT01234567"


@pytest.mark.parametrize("basis", [1, 2, 3, False])
def test_trace_never_uses_a_missing_or_ambiguous_paper_id(start, client, basis):
    def ambiguous(kind, terms):
        rows = papers(kind, ["fatigue", "week 8"])
        rows[1]["excerpt"] += " and NCT09998888"
        return rows

    state, begin = start
    state.update(decision={"action": "trace", "basis": basis}, fetch=ambiguous)
    turn = begin(multiStep=True)
    assert turn.plan["stopReason"] == "unavailable"
    assert "registration" not in turn.plan and TRIALS not in state["calls"]


def test_multi_step_citation_chunks_preserve_explicit_numbers_only():
    text = "Study {{source 1}} and registry {{source 12}}. Other {{source 0}} {text} [2] {{source 3"
    for cut in range(len(text) + 1):
        first, pending = agent.citation_chunk(text[:cut])
        last, pending = agent.citation_chunk(pending + text[cut:])
        assert (
            first + last + pending == "Study [1] and registry [12]. Other [0] {text} [2] {{source 3"
        )
        assert "no matching record" in agent.check_markers(first + last + pending, 12)
