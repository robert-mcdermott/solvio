from copy import deepcopy

import pytest
from pydantic import ValidationError

from solvio.access import Attachment


def test_external_survival_record():
    record = {
        "name": "analysis.txt",
        "text": "External survival validation",
        "chart": {
            "title": "External survival validation",
            "axis": "Harrell C · 0.5 is chance · higher is better",
            "synthetic": False,
            "rows": [
                {"label": "Linear terms · training", "value": 0.65},
                {"label": "Linear terms · validation", "value": 0.61},
            ],
        },
        "run": {
            "version": "solvio.chat-run.v1",
            "input": "a" * 64,
            "output": "b" * 64,
            "settings": {
                "kind": "survivalValidation",
                "plan": {
                    "external": "c" * 64,
                    "id": 0,
                    "time": 1,
                    "event": 2,
                    "predictors": [3, 4],
                    "horizon": 1095,
                    "unit": "days",
                },
            },
        },
    }
    Attachment.model_validate(record)
    for bad in [
        {"predictors": [2]},
        {"predictors": [3, 3]},
        {"external": "a" * 64},
        {"time": 0},
        {"horizon": 0},
        {"unit": "decades"},
    ]:
        changed = deepcopy(record)
        changed["run"]["settings"]["plan"].update(bad)
        with pytest.raises(ValidationError):
            Attachment.model_validate(changed)
    for row in [{"label": "Other · validation"}, {"value": 1.1}, {"value": -0.1}]:
        changed = deepcopy(record)
        changed["chart"]["rows"][1].update(row)
        with pytest.raises(ValidationError):
            Attachment.model_validate(changed)
