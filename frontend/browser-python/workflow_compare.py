"""Compare two workflows with the same steps. File B minus file A."""

import json
import math
import sys


def metrics(step):
    match step["operation"]:
        case "summary":
            return {k: step["statistics"][k] for k in ("mean", "median")}
        case "scatter":
            return {k: step[k] for k in ("pearson", "spearman")}
        case "groups":
            return {k: stats["mean"] if stats else None for k, _, _, stats in step["groups"]}
        case "counts":
            return {k: 100 * n / step["observed"] for k, n in step["counts"]}


def standardize(x, y):
    if x["operation"] != "groups":
        return None

    def measured(step):
        return {g: (n, s["mean"]) for g, _, n, s in step["groups"] if g is not None and n}

    a, b = measured(x), measured(y)
    labels = [g for g in a if g in b]
    weights = [{"label": g, "nA": a[g][0], "nB": b[g][0]} for g in labels]
    na, nb = (sum(side[g][0] for g in labels) for side in (a, b))

    def contrast(pooled):
        def average(side):
            counts = [a[g][0] + b[g][0] if pooled else side[g][0] for g in labels]
            return math.fsum(side[g][1] * n for g, n in zip(labels, counts, strict=True)) / sum(
                counts
            )

        left, right = average(a), average(b)
        return {"leftMean": left, "rightMean": right, "b_minus_a": right - left}

    return {
        "nA": na,
        "nB": nb,
        "excludedA": x["observed"] - na,
        "excludedB": y["observed"] - nb,
        "weights": weights,
        "observed": contrast(False) if labels else None,
        "pooled": contrast(True) if len(labels) > 1 else None,
    }


def compare(a, b, method=None, plans=None):
    changes = []
    reviewed = plans[0].get("reviewed", []) if plans else []
    for i, (x, y) in enumerate(zip(a["steps"], b["steps"], strict=True)):
        if x["operation"] != y["operation"]:
            raise ValueError("The steps differ.")
        for j, (left_name, right_name) in enumerate(zip(x["fields"], y["fields"], strict=True), 1):
            if left_name != right_name and (
                not plans or [p["steps"][i][j] for p in plans] not in reviewed
            ):
                raise ValueError("The headers differ without a reviewed mapping.")
        left, right = metrics(x), metrics(y)
        changes.append(
            [
                {
                    "metric_or_label": label,
                    "b_minus_a": right[label] - left[label]
                    if left.get(label) is not None and right.get(label) is not None
                    else None,
                }
                for label in dict.fromkeys([*left, *right])
            ]
        )
    result = {"a": a, "b": b, "changes": changes}
    if method == "pooled":
        result["composition"] = [
            standardize(x, y) for x, y in zip(a["steps"], b["steps"], strict=True)
        ]
    return result


def evaluate(analyze, plans, paths):
    a, b = [analyze(path, plan) for path, plan in zip(paths, plans, strict=True)]
    return compare(a, b, plans[0].get("standardize"), plans)


def main(analyze, plans):
    if len(sys.argv) != 3:
        raise SystemExit("Provide the original two files in order, A then B.")
    print(json.dumps(evaluate(analyze, plans, sys.argv[1:]), indent=2, allow_nan=False))
