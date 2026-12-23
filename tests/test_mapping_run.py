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
