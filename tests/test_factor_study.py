from copy import deepcopy

import pytest
from pydantic import ValidationError

from solvio.access import Attachment


def test_factor_study_settings_and_chart_must_agree():
    record = {
        "name": "analysis.txt",
        "text": "Factors predicting score",
        "chart": {
            "title": "Factors predicting score",
            "axis": "Extra prediction error when omitted · % of baseline error",
            "synthetic": False,
            "rows": [
                {"label": "temperature", "value": 3.7},
                {"label": "pressure", "value": -2.9},
            ],
        },
        "run": {
            "version": "solvio.chat-run.v1",
            "input": "a" * 64,
            "output": "b" * 64,
            "settings": {
                "kind": "factors",
                "plan": {
                    "outcome": 0,
                    "predictors": [1, 2],
                    "automatic": False,
                    "previous": [1, 2, 3],
                },
            },
        },
    }
    Attachment.model_validate(record)
    for bad in [
        {"predictors": [2]},
        {"predictors": [1, 1]},
        {"predictors": [0, 2]},
        {"predictors": [1, 2, 3, 4]},
        {"previous": [0, 1, 2]},
        {"previous": [1, 2, 4, 5]},
        {"previous": [2, 1]},
        {"automatic": True},
    ]:
        changed = deepcopy(record)
        changed["run"]["settings"]["plan"].update(bad)
        with pytest.raises(ValidationError):
            Attachment.model_validate(changed)
    for bad_chart in [
        {"axis": "Effect"},
        {"title": "Correlation"},
        {"rows": record["chart"]["rows"][:1] * 2},
    ]:
        changed = deepcopy(record)
        changed["chart"].update(bad_chart)
        with pytest.raises(ValidationError):
            Attachment.model_validate(changed)


def test_external_predictor_chart_requires_matching_series_and_independent_input():
    run = {
        "version": "solvio.chat-run.v1",
        "input": "a" * 64,
        "output": "b" * 64,
        "settings": {
            "kind": "factors",
            "plan": {"automatic": True, "outcome": 0, "predictors": [1, 2], "external": "c" * 64},
        },
    }
    record = {
        "name": "analysis.txt",
        "text": "External predictors of score",
        "chart": {
            "title": "External predictors of score",
            "axis": "Error increase when omitted · % of each baseline MSE",
            "synthetic": False,
            "training": [2.2, 3.1],
            "rows": [{"label": "x", "value": 1.2}, {"label": "y", "value": -1.2}],
        },
        "run": run,
    }
    Attachment.model_validate(record)
    for updates in (
        {"training": None},
        {"training": [1, 2, 3]},
        {"synthetic": True},
        {"training": [1, float("inf")]},
    ):
        changed = deepcopy(record)
        changed["chart"].update(updates)
        with pytest.raises(ValidationError):
            Attachment.model_validate(changed)
    for digest in (None, run["input"]):
        changed = deepcopy(record)
        changed["run"]["settings"]["plan"]["external"] = digest
        with pytest.raises(ValidationError):
            Attachment.model_validate(changed)
