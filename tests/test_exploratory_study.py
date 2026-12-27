"""Only bounded aggregate data and declarative investigations belong in saved chats."""

import pytest
from pydantic import ValidationError

from solvio.access import Attachment
from solvio.agent import attachment_excerpt


def fit(n):
    return dict(
        kind="exploration",
        method="groups",
        labels=["mass", "arm"],
        levels=["A", "B"],
        n=n + 4,
        series=[[n, 2, 1, 3, 1], [4, 4, 3, 5, 1]],
        metrics=[[-2, -3, -1, 0.04]],
    )


def result():
    return dict(
        name="analysis.txt",
        text="Exploratory investigation",
        chart=dict(
            title="Exploratory investigation",
            axis="Mean mass",
            synthetic=False,
            rows=[dict(label="A", value=2), dict(label="B", value=4)],
        ),
        run=dict(
            version="solvio.chat-run.v1",
            input="a" * 64,
            output="b" * 64,
            settings=dict(
                kind="exploratory", plan=dict(outcome="c1", predictor="c2", method="auto")
            ),
        ),
        figure=dict(
            **fit(4),
            investigation=dict(
                profile=dict(
                    kind="exploration",
                    method="profile",
                    n=9,
                    labels=["mass", "arm"],
                    levels=[],
                    series=[[8, 5, 1, 2, 3, 4, 5, 0], [9, 2]],
                    metrics=[],
                ),
                rule="influence",
                omitted=1,
                refit=fit(3),
            ),
        ),
    )


def test_valid_investigation_selects_original_contrast_and_allows_withheld_refit():
    item = result()
    figure = Attachment.model_validate(item).figure
    assert figure.select(2)[0] == "A − B"
    assert "Sensitivity refit" in figure.select(2)[1]
    assert "n=3" in figure.select(0)[1]
    del item["figure"]["investigation"]["refit"]
    assert Attachment.model_validate(item).figure.investigation.refit is None


@pytest.mark.parametrize(
    "change",
    [
        lambda c: c.update(omitted=2),
        lambda c: c["profile"].update(n=12, labels=["height", "arm"]),
        lambda c: c["profile"].update(series=[[7, 5, 1, 2, 3, 4, 5, 0], [9, 2]]),
        lambda c: c["refit"].update(levels=["B", "A"]),
        lambda c: c["refit"].update(investigation={}),
        lambda c: c["refit"].update(residuals=[1, 2, 3]),
    ],
)
def test_decline_inconsistent_or_nested_checks(change):
    item = result()
    change(item["figure"]["investigation"])
    with pytest.raises(ValidationError):
        Attachment.model_validate(item)


def test_check_method_mapping_and_chart_estimates():
    for update in [{"method": "curve"}, {"predictor": "c1"}, {"name": "file.csv"}]:
        item = result()
        item["run"]["settings"]["plan"].update(update)
        with pytest.raises(ValidationError):
            Attachment.model_validate(item)
    item = result()
    item["chart"]["rows"][0]["value"] = 100
    with pytest.raises(ValidationError):
        Attachment.model_validate(item)


def test_a_result_must_state_the_parts_of_the_question_it_left_out():
    item = result()
    assert "uncovered" not in Attachment(**item).model_dump()["run"]
    item["run"]["uncovered"] = ["Mann-Whitney", "90% power"]
    with pytest.raises(ValidationError, match="does not cover"):
        Attachment(**item)
    note = "Not covered by this result · “Mann-Whitney”, “90% power”\n"
    item["text"] = note + item["text"]
    saved = Attachment(**item).model_dump(mode="json")
    assert saved["run"]["uncovered"] == ["Mann-Whitney", "90% power"]
    for parts in ([], [""], ["x" * 61], ["a\nb"], ["Mann-Whitney"], ["a"] * 9, "power"):
        with pytest.raises(ValidationError):
            Attachment(**item | dict(run=item["run"] | dict(uncovered=parts)))


def test_follow_up_questions_carry_the_limitation_to_the_model():
    item = result()
    item["run"]["uncovered"] = ["Bayesian"]
    item["text"] = "Not covered by this result · “Bayesian”\n" + item["text"]
    assert attachment_excerpt(item).startswith("Not covered by this result · “Bayesian”")
