import json
from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User

from solvio import claim_audit, review
from solvio.models import Conversation, Turn
from solvio.runtime import snapshot
from solvio.sources import PUBMED, TRIALS, WEB

LOWER = "Fatigue scores fell at week 8."
HIGHER = "Fatigue scores rose at week 8."
VISIT = "The registered primary outcome was fatigue at week 12."
SOURCES = [
    {"kind": PUBMED, "excerpt": LOWER},
    {"kind": PUBMED, "excerpt": HIGHER},
    {"kind": TRIALS, "excerpt": VISIT},
]


def assess(answer, findings, sources=SOURCES):
    pairs = claim_audit.pairs(answer)
    raw = json.dumps([dict(index=i, verdict=v, quote=q) for i, (v, q) in enumerate(findings)])
    turn = dict(
        status="complete",
        plan={"multiStep": True},
        sources=sources,
        answer=answer,
        review=review.validate_review(pairs[:8], sources, raw),
    )
    claim_audit.attach(turn)
    return turn


def test_mixed_conflicting_partial_and_absent_evidence():
    answer = (
        "Fatigue scores fell at week 8 [1] [1] [2]. Fatigue improved [2].\n"
        "Fatigue scores fell at week 8 [1] [3]. 80% of participants recovered.\n"
        "The investigators switched the primary outcome [3]."
    )
    result = assess(
        answer,
        [
            ("support", LOWER),
            ("conflict", HIGHER),
            ("conflict", HIGHER),
            ("support", LOWER),
            ("unclear", ""),
            ("support", VISIT),
        ],
    )
    rows = result["claimAudit"]["rows"]
    assert [r["status"] for r in rows] == ["mixed", "conflict", "partial", "uncited", "unclear"]
    assert rows[0]["citations"] == [
        {"source": 1, "review": 0, "result": "support"},
        {"source": 2, "review": 1, "result": "conflict"},
    ]
    assert rows[3]["citations"] == []
    assert "registration history" in rows[4]["guidance"]
    assert "populations" in rows[0]["guidance"]
    assert result["review"][-1]["candidateQuote"] == VISIT
    assert "protocol history" in result["review"][-1]["interpretationChecks"][0]
    hedged = "These records cannot establish outcome switching [3]."
    assert assess(hedged, [("support", VISIT)])["review"][0]["verdict"] == "support"


def test_manual_sources_invalid_markers_and_code_never_support():
    sources = SOURCES + [
        dict(kind=WEB, excerpt=LOWER),
        dict(kind=PUBMED, excerpt=LOWER, publicationAlerts=["alert"]),
        dict(kind=PUBMED, excerpt=""),
    ]
    answer = (
        "## Sample 2\n1. Introduction\n```py\nvalues[5] = 12\n```\n"
        "Does this prove a benefit?\nSee `x[1]` and [2](url).\n"
        "Fatigue decreased [4] [5] [6] [0] [99]."
    )
    result = assess(answer, [("support", LOWER)] * 5, sources)
    rows = result["claimAudit"]["rows"]
    assert len(rows) == 1
    assert rows[-1]["status"] == "unchecked"
    assert [item["result"] for item in rows[-1]["citations"]] == [
        "web",
        "alert",
        "empty",
        "missing",
        "missing",
    ]
    assert len(result["review"]) == 5


def test_late_references_and_long_sentences_are_not_silently_endorsed():
    text = (
        "A" * 605
        + " [1].\n"
        + "Fatigue improved [1].\n" * 7
        + "Fatigue improved [1] [2].\nPain improved [1]."
    )
    result = assess(text, [("support", LOWER)] * 8)
    rows = result["claimAudit"]["rows"]
    assert rows[0]["citations"][0]["result"] == "manual"
    assert rows[0]["claim"].endswith("…")
    assert rows[-2]["status"] == "partial"
    assert rows[-1]["citations"][0]["result"] == "unchecked"
    assert len(result["review"]) == 8
    extra = assess("Fatigue improved.\n" * 40 + "Fatigue improved [1].", [("support", LOWER)])
    assert extra["claimAudit"]["omitted"] == 8
    assert extra["claimAudit"]["rows"][-1]["status"] == "support"


def test_legacy_review_alignment_and_non_multistep_turns():
    result = assess("Fatigue fell [1].", [("support", LOWER)])
    del result["claimAudit"]
    for change in (
        {"answer": "A different answer [1]."},
        {"status": "running"},
        {"plan": {}},
        {"sources": []},
    ):
        turn = result | change
        claim_audit.attach(turn)
        assert "claimAudit" not in turn


async def test_only_cited_statements_reach_the_configured_reviewer(monkeypatch):
    calls = []

    async def generate(system, messages, **kwargs):
        assert kwargs["stage"] == "review"
        calls.append(json.loads(messages[0]["content"]))
        yield json.dumps([dict(index=0, verdict="support", quote=LOWER)])

    monkeypatch.setattr(review, "generate", generate)
    turn = SimpleNamespace(answer="Survival improved.", sources=SOURCES, plan={"multiStep": True})
    assert await review.assess(turn, None) == ([], "")
    turn.answer += " Fatigue scores fell at week 8 [1]."
    rows, _ = await review.assess(turn, None)
    assert rows[0]["verdict"] == "support"
    assert len(calls) == 1 and set(calls[0]["sources"]) == {"1"}
    assert "Survival" not in str(calls)


@pytest.mark.django_db(transaction=True)
def test_private_review_is_consistent_across_stream_reload_and_export(client):
    user = User.objects.create_user("reader")
    client.force_login(user)
    thread = Conversation.objects.create(owner=user, title="Test")
    data = assess("Symptoms improved. Fatigue scores fell at week 8 [1].", [("support", LOWER)])
    audit = data.pop("claimAudit")
    turn = Turn.objects.create(
        thread=thread,
        provider="test",
        model="test",
        mode="investigation",
        question="Compare",
        searches=[{"kind": PUBMED}],
        **data,
    )
    streamed = async_to_sync(snapshot)(client.session.session_key, turn.id, False)
    assert streamed["claimAudit"] == audit
    assert client.get(f"/api/conversations/{thread.id}").json()["turns"][0]["claimAudit"] == audit
    url = f"/api/runs/{turn.id}/evidence"
    assert "claimAudit" not in client.get(url).json()
    download = client.get(url + "?review=1").json()
    assert set(download) == {"sources", "searches", "review", "claimAudit"}
    assert download["claimAudit"] == audit
    client.force_login(User.objects.create_user("other"))
    assert client.get(url + "?review=1").status_code == 404
    assert async_to_sync(snapshot)(client.session.session_key, turn.id, True) is None


def test_trailing_citations_do_not_cover_another_sentence():
    first = "“Mortality was 8% vs. 9%.” [1] [2]"
    next_claim = "Admissions fell by 10%."
    text = first + " " + next_claim
    assert list(claim_audit.statements(text)) == [(first, [1, 2]), (next_claim, [])]
    assert list(claim_audit.statements(text, version=2)) == [(text, [1, 2])]
