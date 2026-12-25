from uuid import uuid4

import pytest
from pydantic import ValidationError

from solvio.analysis_records import AnalysisRecord


def test_exploration_requires_matching_roles_and_a_pinned_check():
    def step(operation, x, y=None):
        return dict(operation=operation, x=x, y=y, missing="common", unit="", yUnit="")

    steps = [
        step("summary", "c1"),
        step("counts", "c2"),
        step("groups", "c1", "c2"),
        step("scatter", "c3", "c1"),
    ]
    settings = dict(
        kind="workflow",
        screen="coverage-v1",
        rowCoverage=True,
        sharedRows=True,
        plan=dict(steps=steps, focus=2),
    )
    pin = dict(id=str(uuid4()), number=1)
    record = dict(
        version="solvio.chat-run.v1",
        input="1" * 64,
        output="2" * 64,
        settings=settings,
        files=[dict(**pin, format="csv")],
    )
    with pytest.raises(ValidationError, match="browser check"):
        AnalysisRecord.model_validate(record)
    record["pythonCheck"] = dict(
        input=record["input"],
        output=record["output"],
        fileVersion=1,
        python="3.14.0",
        runtime="3" * 64,
        scriptSha256="4" * 64,
        resultSha256="5" * 64,
    )
    AnalysisRecord.model_validate(record)
    with pytest.raises(ValidationError):
        AnalysisRecord.model_validate(dict(record, template=dict(**pin, sha256="6" * 64)))
    steps[2]["x"] = "c3"
    with pytest.raises(ValidationError, match="comparison columns"):
        AnalysisRecord.model_validate(record)
    steps[:] = [step("summary", "c1"), step("summary", "c2"), step("scatter", "c2", "c1")]
    AnalysisRecord.model_validate(record)
    steps[-1] = step("scatter", "c1", "c2")
    with pytest.raises(ValidationError, match="comparison columns"):
        AnalysisRecord.model_validate(record)
