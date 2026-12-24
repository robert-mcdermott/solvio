import hashlib
import json
from copy import deepcopy
from uuid import uuid4

import pytest
from pydantic import ValidationError

from solvio.access import Attachment


def example():
    sources = [
        dict(id=str(uuid4()), name=f"{i}.csv", number=1, sha256=str(i) * 64) for i in range(4)
    ]
    review = {
        "version": 1,
        "sources": sources,
        "rows": [
            dict(a=field, b=field, decision=decision, action="Apply × 60")
            for field, decision in [("score", "Aligned"), ("pulse", "Convert"), ("sex", "Recode")]
        ],
    }
    fingerprint = hashlib.sha256(
        json.dumps(review, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    run = dict(
        version=1,
        reviewId=str(uuid4()),
        reviewHash=fingerprint,
        sources=sources,
        copies=["a" * 64, "b" * 64],
        outcome="score",
        factors=["pulse", "sex"],
        metric="RMSE",
        complete=[80, 60],
        totals=[81, 63],
        before=dict(score=3.0, supported=False, wins=10, gains=[-5.0, 0.0], retained=[]),
        after=dict(score=1.0, supported=True, wins=498, gains=[3.0, 1.0], retained=["pulse"]),
        baseline=2.0,
        paired=[8.0, 6.0, 10.0],
    )
    return {
        "name": "report.txt",
        "text": "Analysis",
        "mappingRun": run,
        "chart": dict(
            synthetic=False,
            title="Harmonized validation of score",
            axis="Error increase when omitted · % of external baseline MSE",
            rows=[dict(label="pulse", value=3), dict(label="sex", value=1)],
        ),
    }, review


def test_link_uses_exact_review_and_only_approved_fields():
    record, review = example()
    result = Attachment.model_validate(record).mappingRun
    assert result.matches_review(review)
    assert not result.matches_review(None)
    review["rows"][0]["decision"] = "Keep separate"
    assert not result.matches_review(review)
    result.reviewHash = hashlib.sha256(
        json.dumps(review, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    assert not result.matches_review(review)


def test_mapping_run_rejects_unpaired_changes_and_inconsistent_support():
    record, _ = example()
    run = record["mappingRun"]
    for updates in [
        {"paired": None},
        {"paired": [8.0, 10.0, 6.0]},
        {"paired": [2.0, 1.0, 3.0]},
        {"metric": "Brier score"},
        {"complete": [81, 64]},
        {"factors": ["score", "sex"]},
        {"sources": run["sources"][:3]},
        {"copies": ["a" * 64] * 2},
        {"after": dict(run["after"], wins=487)},
        {"after": dict(run["after"], retained=["unsupported"])},
        {"after": dict(run["after"], gains=[1.0, 3.0])},
        {"participantRows": [1, 2]},
    ]:
        invalid = deepcopy(record)
        invalid["mappingRun"].update(updates)
        with pytest.raises(ValidationError):
            Attachment.model_validate(invalid)
    del run["before"], run["paired"]
    assert Attachment.model_validate(record).mappingRun.before is None


def registered():
    record, review = example()
    run = record["mappingRun"]
    locked = {
        key: run[key]
        for key in ("version", "sources", "copies", "outcome", "factors", "metric", "reviewHash")
    }
    locked.update(
        runId=str(uuid4()),
        minimum=0.5,
        sources=[*run["sources"], dict(id=str(uuid4()), name="new.csv", number=1, sha256="d" * 64)],
    )
    score = dict(
        lockId=str(uuid4()),
        copyHash="e" * 64,
        complete=40,
        total=50,
        before=2.0,
        after=1.0,
        baseline=1.75,
        wins=490,
        change=[1.0, 0.6, 1.4],
        retained=["pulse"],
    )
    return review, run, locked, score


def test_locked_scores_require_matching_figures_and_bounds():
    _, run, lock, score = registered()
    saved = dict(
        name="test.txt",
        text="Summary",
        mappingTest=lock,
        chart=dict(
            title="Locked harmonization of score",
            synthetic=False,
            axis="RMSE reduction",
            rows=[dict(label="Minimum improvement", value=0.5)],
        ),
    )
    assert Attachment.model_validate(saved).mappingTest.matches_run(run)
    for minimum in (0, -1, 0.4):
        with pytest.raises(ValidationError):
            Attachment.model_validate(dict(saved, mappingTest=dict(lock, minimum=minimum)))
    saved.update(
        mappingTest=dict(lock, evaluation=score),
        chart=dict(
            title="Locked test of score",
            synthetic=False,
            axis="RMSE",
            rows=[
                dict(label="Training mean", value=1.75),
                dict(label="Uncorrected", value=2.0),
                dict(label="Harmonized", value=1.0),
            ],
        ),
    )
    assert Attachment.model_validate(saved).mappingTest.matches_lock(lock)
    for patch in (
        {"complete": 51},
        {"after": 1.2},
        {"wins": 301},
        {"change": [1, 1.4, 0.6]},
        {"change": [2, 0.6, 1.4]},
        {"copyHash": lock["copies"][0]},
        {"retained": ["impostor"]},
        {"raw": [1, 2]},
    ):
        with pytest.raises(ValidationError):
            Attachment.model_validate(
                dict(saved, mappingTest=dict(lock, evaluation=dict(score, **patch)))
            )


@pytest.mark.django_db
def test_holdout_bound_to_saved_version_threshold_and_conversation():
    from django.contrib.auth.models import User

    from solvio.access import MappingTest
    from solvio.harmonization import test_conflict
    from solvio.models import Conversation, LibraryFile, LibraryVersion, Turn

    review, run, lock, score = registered()
    user = User.objects.create_user("researcher")
    chat = Conversation.objects.create(owner=user)
    other = Conversation.objects.create(owner=user)
    file = LibraryFile.objects.create(owner=user, name="new.csv")

    def version(pin):
        LibraryVersion.objects.create(
            pk=pin["id"],
            file=file,
            number=pin["number"],
            sha256=pin["sha256"],
            size=99,
            uploader=user.pk,
        )

    version(lock["sources"][-1])

    def save(pk, attachment):
        return Turn.objects.create(
            pk=pk,
            thread=chat,
            attachment=attachment,
            status="complete",
            plan={"savedAnalysis": True},
        )

    save(run["reviewId"], dict(dictionaryReview=review))
    save(lock["runId"], dict(mappingRun=run))
    plan = MappingTest.model_validate(lock)
    assert not test_conflict(plan, chat, None)
    assert test_conflict(plan, other, None)
    assert test_conflict(plan, chat, uuid4())
    assert test_conflict(plan.model_copy(update={"factors": ["sex", "pulse"]}), chat, None)
    result = MappingTest.model_validate(dict(lock, evaluation=score))
    assert test_conflict(result, chat, None)
    save(score["lockId"], dict(mappingTest=lock))
    assert test_conflict(plan, chat, None)
    assert not test_conflict(result, chat, None)
    assert test_conflict(result.model_copy(update={"minimum": 0.7}), chat, None)
    changed = dict(lock["sources"][-1], id=str(uuid4()), number=2, sha256="f" * 64)
    version(changed)
    new = MappingTest.model_validate(dict(lock, sources=[*lock["sources"][:-1], changed]))
    assert test_conflict(new, chat, None)
    assert not test_conflict(result, chat, None)
    save(uuid4(), dict(mappingTest=result.model_dump()))
    assert test_conflict(result, chat, None)


def test_replication_aggregates_reconcile_with_both_cohorts_and_locked_result():
    from solvio.access import MappingTest

    _, run, lock, score = registered()
    score.update(complete=60, total=70, change=[1.0, 0.3, 1.7])

    def perf(total, n, before, after):
        return dict(
            total=total,
            n=n,
            before=before,
            after=after,
            observed=9,
            predicted=8,
            uncorrectedPrediction=10,
        )

    fields = [dict(earlierMean=9, testMean=9, earlierMissing=0, testMissing=0) for _ in range(3)]
    fields[1].update(earlierMissing=3, testMissing=10, split=9, standardized=0.7)
    report = dict(
        version=1,
        earlier=perf(63, 60, 3, 1),
        test=perf(70, 60, 2, 1),
        fields=fields,
        excluded=dict(n=10, observed=8),
        siteStatus="available",
        sites=[
            dict(perf(30, 30, 1, 1), without=7**0.5 - 1),
            dict(perf(40, 30, 7**0.5, 1), without=0),
        ],
    )

    def validate(info, **extra):
        return MappingTest.model_validate(
            dict(lock, evaluation={**score, **extra, "exploration": info})
        )

    assert validate(report).matches_run(run)
    assert not validate(dict(report, earlier=perf(63, 60, 4, 1))).matches_run(run)
    for patch in [
        {"test": perf(70, 60, 2, 1.1)},
        {"sites": []},
        {"siteStatus": "sparse"},
        {"sites": [dict(report["sites"][0], without=0), report["sites"][1]]},
        {"sites": [dict(report["sites"][0], after=0.5), report["sites"][1]]},
        {"sites": [dict(report["sites"][0], predicted=7), report["sites"][1]]},
        {"fields": fields[:2]},
        {"excluded": dict(n=11, observed=8)},
        {"siteNames": ["private"]},
    ]:
        with pytest.raises(ValidationError):
            validate(dict(report, **patch))
    with pytest.raises(ValidationError):
        validate(report, change=[1.0, 0.6, 1.7])


def explanation_case():
    review, run, lock, score = registered()
    score.update(change=[1.0, 0.2, 1.5])
    fields = [dict(earlierMean=9, testMean=9, earlierMissing=0, testMissing=0) for _ in range(3)]
    fields[1].update(earlierMissing=3, testMissing=10, split=9, standardized=1.8)
    score["exploration"] = dict(
        version=1,
        earlier=dict(
            total=63, n=60, observed=9, predicted=8, uncorrectedPrediction=10, before=3, after=1
        ),
        test=dict(
            total=50, n=40, observed=9, predicted=9, uncorrectedPrediction=10, before=2, after=1
        ),
        fields=fields,
        excluded=dict(n=10, observed=7),
        sites=[],
        siteStatus="absent",
    )
    parent = dict(lock, evaluation=score)
    follow = dict(
        version=1,
        parentId=str(uuid4()),
        fresh=dict(id=str(uuid4()), name="fresh.csv", number=1, sha256="f" * 64),
        tests=[
            dict(kind="mix", index=1, sign=1),
            dict(kind="missing", index=0, sign=-1),
            dict(kind="calibration", index=0, sign=1),
        ],
    )
    plan = dict(parent, followup=follow)
    checks = [dict(interval=[0.3, 0.1, 0.6]), dict(reason="groups"), dict(interval=[-2, -3, -1])]
    result = dict(planId=str(uuid4()), copyHash="9" * 64, total=60, complete=60, checks=checks)
    record = dict(parent, followup=dict(follow, result=result))
    return review, run, lock, score, parent, follow, plan, checks, result, record


@pytest.mark.django_db
def test_explanations_require_original_investigation_one_registration_and_all_predictions():
    from django.contrib.auth.models import User

    from solvio.access import MappingTest
    from solvio.harmonization import test_conflict
    from solvio.models import Conversation, Turn

    review, run, lock, score, parent, follow, plan, checks, result, record = explanation_case()
    for patch in [
        {"tests": follow["tests"][1:]},
        {"tests": [*follow["tests"][:-1], dict(kind="calibration", index=0, sign=-1)]},
        {"fresh": lock["sources"][4]},
        {"result": dict(result, checks=checks[:2])},
        {"result": dict(result, checks=[*checks[:2], dict(reason="groups")])},
        {"result": dict(result, checks=[*checks[:2], dict(interval=[3, 7, 6])])},
        {"result": dict(result, checks=[*checks[:2], dict(reason="unstable", raw=[1])])},
    ]:
        with pytest.raises(ValidationError):
            MappingTest.model_validate(dict(parent, followup={**follow, **patch}))
    attachment = dict(
        name="test.txt",
        text="Results",
        mappingTest=record,
        chart=dict(
            title="Explanation tests for score",
            axis="Direction relative to prediction",
            synthetic=False,
            rows=[
                dict(label="Population mix", value=1),
                dict(label="Missing measurements", value=0),
                dict(label="Calibration", value=-1),
            ],
        ),
    )
    finished = Attachment.model_validate(attachment).mappingTest
    attachment["chart"]["rows"][2]["value"] = 1
    with pytest.raises(ValidationError):
        Attachment.model_validate(attachment)
    chat = Conversation.objects.create(owner=User.objects.create_user("replication"))

    def save(pk, **kw):
        Turn.objects.create(
            pk=pk, thread=chat, attachment=kw, status="complete", plan={"savedAnalysis": True}
        )

    save(run["reviewId"], dictionaryReview=review)
    save(lock["runId"], mappingRun=run)
    save(score["lockId"], mappingTest=lock)
    registration = MappingTest.model_validate(plan)
    assert test_conflict(registration, chat, None)
    save(follow["parentId"], mappingTest=parent)
    assert not test_conflict(registration, chat, None)
    assert test_conflict(finished, chat, None)
    save(result["planId"], mappingTest=plan)
    assert not test_conflict(finished, chat, None)
    other = dict(follow["fresh"], id=str(uuid4()), sha256="8" * 64)
    for f in [follow, record["followup"]]:
        swapped = MappingTest.model_validate(dict(parent, followup=dict(f, fresh=other)))
        assert test_conflict(swapped, chat, None)
    save(uuid4(), mappingTest=record)
    assert test_conflict(finished, chat, None)


def test_explanation_report_keeps_contrast_directions_and_private_fields_separate():
    from solvio import replication_evidence as literature

    _, _, lock, _, parent, _, plan, _, _, record = explanation_case()
    for raw in (lock, plan):
        with pytest.raises(ValueError):
            literature.resolve(raw)
    before = literature.resolve(parent)
    ref = literature.resolve(record)
    assert before["observation"]["detail"] == ref["observation"]["detail"]
    assert {r["status"] for r in before["replication"]["hypotheses"]} == {"Exploratory"}
    rows = ref["replication"]["hypotheses"]
    assert [r["status"] for r in rows] == ["Supported in D", "Unavailable", "Opposite direction"]
    assert "reversed in D" in literature.discussion(rows)
    assert literature.next_kind(ref, [], set()) == "calibration"
    assert ".csv" not in json.dumps(ref) and record["runId"] not in json.dumps(ref)
    assert before["replication"]["digest"] != ref["replication"]["digest"]

    # A failed threshold alone need not produce any eligible contrast.
    r = parent["evaluation"]["exploration"]
    r["test"]["predicted"] = 8
    r["fields"][1]["standardized"] = 0.7
    r["excluded"]["observed"] = 9
    empty = literature.resolve(parent)
    assert not empty["replication"]["hypotheses"]
    assert "did not identify" in literature.discussion([])
    assert literature.next_kind(empty, [], set()) in literature.TOPICS
