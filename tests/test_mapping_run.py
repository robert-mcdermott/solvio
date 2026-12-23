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
