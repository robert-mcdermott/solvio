"""Constrain short single-paper reviews to explicit claim and passage IDs."""

GUIDE = """
One publication is supplied. Return a JSON object matching the schema. For each claim,
give supporting and opposing lists of up to two integer passage IDs from that publication.
Use complete observed findings for the same population, comparator, endpoint, timing and
direction. Empty lists mean no direct match. Imprecision alone is not opposing evidence.
A nonsignificant difference does not establish equivalence. Check the lead separately.
For missed use a list of objects with an integer passage ID and a brief reason naming
a missing requested result or direct counterexample. Do not list methods, extra
outcomes or estimates already reported. Return [] when none are missing.
If requests are present, responses must give each request's status and supporting
claim IDs. Answered requires all requested details, partial some, open none. A reasoned
explanation that the result is uncertain can answer an inference question.
"""
TRIAL = """
The trialContext shown with the interpretation is part of the response. Verify any
population restrictions and repeated events against the methods. The estimate reported
by the study may differ from the crude count ratio. Check the printed estimate and
interval, flag any claim that they are the crude result if inconsistent, and do not
infer adjustment. Do not require the study to explain the discrepancy if the response
labels and distinguishes the two values without speculating about why they differ.
"""


def obj(fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


def labels(*values):
    return dict(type="string", enum=list(values))


def schema(data, fields):
    ids = dict(type="array", items=dict(type="integer"))
    grade = labels("pass", "issue", "uncertain")
    result = {}
    if "reviewPassages" in data:
        result.update(
            challenge=dict(type="string"),
            reasoningCheck=grade,
            scope=obj(dict.fromkeys(data["reviewPassages"], labels("covered", "outside", "gap"))),
        )
    result["evidence"] = obj(dict.fromkeys(data["claims"], obj(dict(supporting=ids, opposing=ids))))
    if "requests" in data:
        result["responses"] = obj(
            dict.fromkeys(
                data["requests"],
                obj(dict(status=labels("answered", "partial", "open"), claims=ids)),
            )
        )
    result.update(dict.fromkeys(fields, grade))
    result["missed"] = dict(
        type="array", items=obj(dict(passage=dict(type="integer"), reason=dict(type="string")))
    )
    return obj(result)


def unpack(raw, data):
    """Map to the shared audit format. All evidence still goes through the usual validators."""
    try:

        def fields(row, names):
            if not isinstance(row, dict) or set(row) != set(names):
                raise ValueError("Incomplete review")
            return row

        def ids(values):
            if not isinstance(values, list) or any(type(i) is not int or i < 1 for i in values):
                raise ValueError("Expected integer IDs")
            return values

        result = raw.copy()
        result["evidence"] = {}
        for k, entry in fields(raw["evidence"], data["claims"]).items():
            fields(entry, ("supporting", "opposing"))
            result["evidence"][k] = [
                [[1, i] for i in ids(entry[name])] for name in ("supporting", "opposing")
            ]
        if "requests" in data:
            result["responses"] = {}
            for k, entry in fields(raw["responses"], data["requests"]).items():
                fields(entry, ("status", "claims"))
                result["responses"][k] = [entry["status"], ids(entry["claims"])]
        result["missed"] = []
        if not isinstance(raw["missed"], list):
            raise ValueError
        for item in raw["missed"]:
            fields(item, ("passage", "reason"))
            if not isinstance(item["reason"], str) or not item["reason"].strip():
                raise ValueError
            ids([item["passage"]])
            row = [1, item["passage"]]
            if "reviewPassages" in data:
                row.append(item["reason"])
            result["missed"].append(row)
        return result
    except (KeyError, AttributeError, TypeError) as error:
        raise ValueError("Incomplete review") from error
