import json

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.test import Client

from solvio import agent, evidence, shared_chats
from solvio.cohort_reviews import digest
from solvio.models import Conversation, Lab, Membership, Project, TrialAssessment, Turn
from solvio.runtime import snapshot
from solvio.sources import PUBMED, TRIALS
from solvio.trial_comparison import paper_snapshot, suggest

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def study(client):
    user = User.objects.create_user("researcher")
    client.force_login(user)
    lab = Lab.objects.create(owner=user, name="Methods")
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    project = Project.objects.create(lab=lab, owner=user, title="Review")
    thread = Conversation.objects.create(owner=user, lab=lab, project=project, title="Test")
    registry = evidence.trial(
        {
            "protocolSection": {
                "identificationModule": {"nctId": "NCT12345678", "briefTitle": "Fatigue study"},
                "outcomesModule": {
                    "primaryOutcomes": [
                        {"measure": "Fatigue", "timeFrame": "Week 12"},
                        {"measure": "Pain"},
                    ]
                },
            }
        }
    )
    paper = dict(
        kind=PUBMED,
        key="PMID 123",
        title="Findings",
        excerpt="The primary outcome was fatigue at week 8. Median follow-up was 6 months. NCT12345678.",
        url="https://pubmed.ncbi.nlm.nih.gov/123/",
    )
    return Turn.objects.create(
        thread=thread,
        project_origin=project.pk,
        question="Compare",
        mode="investigation",
        model="test",
        provider="test",
        answer="Finding [1]",
        status="complete",
        sources=[paper, registry],
        searches=[dict(focus=evidence.TRIAL_FOCUS, citations=[2])],
        plan=dict(
            traceTrial=True,
            checkpoint="approved",
            registration={"id": "NCT12345678", "citations": [1]},
        ),
    )


def read(client, turn):
    return client.get(f"/api/conversations/{turn.thread_id}").json()["turns"][0]


def review(client, turn, **patch):
    return client.post(
        f"/api/runs/{turn.pk}/trial-review",
        dict(
            version=patch.get("version") or read(client, turn)["trialComparison"]["version"],
            revision=0,
            paper=1,
            endpoint=1,
            study="same",
            measure="consistent",
            timing="different",
            primary=1,
            window=1,
            rationale="Private observation",
        )
        | patch,
        content_type="application/json",
    )


def test_private_review_history_and_stale_save(client, study):
    data = read(client, study)["trialComparison"]
    assert data["papers"][0]["primary"] == data["papers"][0]["window"] == 1
    assert review(client, study).status_code == 200
    assert review(client, study).status_code == 409
    assert review(client, study, version="0" * 64, revision=1).status_code == 409
    assert review(client, study, revision=1, window=2, timing="unclear").json()["revision"] == 2
    assert review(client, study, endpoint=2, timing="unclear").json()["revision"] == 1
    reviews = read(client, study)["trialComparison"]["reviews"]
    assert [(r["endpoint"], r["revision"]) for r in reviews] == [(1, 2), (1, 1), (2, 1)]
    streamed = async_to_sync(snapshot)(
        client.session.session_key, study.id, False, str(study.thread.lab_id)
    )
    assert streamed["trialComparison"]["reviews"] == reviews
    json.dumps(streamed)
    study.refresh_from_db()
    assert "Private observation" not in str(agent.dialogue(study, []))
    shared = shared_chats.entry(study, study.thread.project, {PUBMED, TRIALS})
    assert shared and "Private observation" not in str(shared)
    assert "Private observation" not in str(list(study.thread.lab.events.values("detail")))
    assert client.delete(f"/api/conversations/{study.thread_id}").status_code == 200
    assert not TrialAssessment.objects.exists()


@pytest.mark.parametrize(
    "invalid",
    [
        {"primary": None},
        {"window": 0},
        {"window": True},
        {"paper": 2},
        {"endpoint": 3},
        {"endpoint": 2},
        {"study": "different"},
        {"study": "uncertain"},
        {"rationale": "  "},
        {"rationale": "x" * 501},
        {"measure": "approved"},
        {"extra": "bad"},
        {"primary": 4},
        {"revision": False},
    ],
)
def test_reject_invalid_decisions(client, study, invalid):
    assert review(client, study, **invalid).status_code == 400
    assert not TrialAssessment.objects.exists()


def test_no_visibility_to_other_editors_or_another_workspace(client, study):
    version = read(client, study)["trialComparison"]["version"]
    peer = Client()
    user = User.objects.create_user("peer")
    Membership.objects.create(lab=study.thread.lab, user=user, role="editor")
    peer.force_login(user)
    peer.defaults.update(client.defaults)
    assert review(peer, study, version=version).status_code == 404
    client.defaults.clear()
    assert review(client, study, version=version).status_code == 404


@pytest.mark.parametrize(
    "change", ["unapproved", "wrong", "missing", "topic", "ambiguous", "uncited"]
)
def test_no_comparison_for_nonmatches(client, study, change):
    if change == "unapproved":
        study.plan["checkpoint"] = "ready"
    if change == "wrong":
        study.sources[-1]["key"] = "NCT12345679"
    if change == "missing":
        study.sources.pop()
    if change == "topic":
        study.plan.pop("traceTrial")
    if change == "ambiguous":
        study.sources[0]["excerpt"] += " NCT33334444"
    if change == "uncited":
        study.searches = []
    study.save()
    assert "trialComparison" not in read(client, study)
    assert review(client, study, version="a" * 64).status_code == 409


def test_legacy_registry_and_multiple_papers(client, study):
    for key in ("primaryOutcomes", "primaryOutcomeCount"):
        study.sources[1].pop(key)
    study.sources.append(
        study.sources[0] | {"key": "PMID 234", "excerpt": "NCT12345678. No outcomes here."}
    )
    study.plan["registration"]["citations"].append(3)
    study.save()
    assert read(client, study)["trialComparison"]["papers"][1]["primary"] is None
    assert review(client, study).status_code == 400
    assert (
        review(
            client,
            study,
            paper=3,
            primary=None,
            window=None,
            study="uncertain",
            measure="unclear",
            timing="unclear",
        ).status_code
        == 200
    )


def test_ambiguous_primary_and_observed_followup():
    paper = suggest(
        paper_snapshot(
            1,
            {
                "excerpt": "Primary endpoint was fatigue. Primary endpoint was pain. Median follow-up was 2.5 years."
            },
        )
    )
    assert paper["primary"] is None and paper["window"] == 3
    assert paper["passages"][2] == "Median follow-up was 2.5 years."


@pytest.mark.parametrize(
    "text",
    [
        "No single primary outcome was defined.",
        "The primary outcome was not explicitly reported at week 9.",
        "Primary endpoints were never prespecified.",
        "The primary measure is unavailable.",
    ],
)
def test_missing_measures_are_not_suggested(text):
    paper = suggest(paper_snapshot(1, {"excerpt": text}))
    assert paper["primary"] is None and paper["window"] is None
    assert paper["passages"] == [text]


@pytest.mark.parametrize(
    "text,window",
    [
        ("The primary endpoint was pain. This outcome was measured at week 6.", 2),
        ("The primary endpoint was pain at week 4. It was assessed at week 8.", 1),
        (
            "The primary measure was pain and the secondary was sleep. It was assessed at week 8.",
            None,
        ),
        ("The primary endpoint was pain. Sleep was assessed at week 8.", None),
        (
            "The primary endpoint was pain, with missingness not reported. It was assessed at week 8.",
            2,
        ),
    ],
)
def test_only_direct_adjacent_visit_suggestions(text, window):
    paper = suggest(paper_snapshot(1, {"excerpt": text}))
    assert paper["primary"] == 1 and paper["window"] == window


def test_new_suggestions_preserve_prior_review_version_and_selected_quotes(client, study):
    passages = [
        "The primary endpoint was pain.",
        "It was measured at week 8.",
        "Median follow-up was 12 months.",
        "NCT12345678.",
    ]
    study.sources[0]["excerpt"] = " ".join(passages)
    study.save()
    prior = {"number": 1, "passages": passages, "primary": 1, "window": 3}
    version = digest([study.plan["registration"], study.sources[1], [study.sources[0]], [prior]])
    assert review(client, study, version=version, window=3, timing="unclear").status_code == 200
    data = read(client, study)["trialComparison"]
    assert data["papers"][0]["window"] == 2
    assert data["reviews"][0]["window"] == 3
    assert review(client, study, version=version, revision=1, window=2).status_code == 200


@pytest.mark.parametrize(
    "text,primary,window",
    [
        ("The primary endpoint was pain. The primary endpoint occurred in 14 people.", 1, None),
        ("The primary outcome occurred in 41 participants.", None, None),
        (
            "The primary outcome was relapse. Over a median of 14 months, the primary outcome occurred in 9 people.",
            1,
            2,
        ),
        ("Median survival was 8 months. Median follow-up was 12 months.", None, 2),
        ("Median progression-free survival was 9 months.", None, None),
        ("Median follow-up was 8 weeks. Follow-up continued for 3 months.", None, None),
        (
            "The primary outcome was pain. The other primary outcome was sleep. The primary outcome occurred in 3 participants.",
            None,
            None,
        ),
    ],
)
def test_separate_definitions_and_followup_from_event_statistics(text, primary, window):
    original = paper_snapshot(1, {"excerpt": text})
    before = original.copy()
    proposal = suggest(original)
    assert (proposal["primary"], proposal["window"]) == (primary, window)
    assert original == before
