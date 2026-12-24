"""Compare two workflows with the same steps. File B minus file A."""

import json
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


def compare(a, b):
    changes = []
    for x, y in zip(a["steps"], b["steps"], strict=True):
        if x["fields"] != y["fields"] or x["operation"] != y["operation"]:
            raise ValueError("The steps or headers differ.")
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
    return {"a": a, "b": b, "changes": changes}


def main(analyze, plans):
    if len(sys.argv) != 3:
        raise SystemExit("Provide the original two files in order, A then B.")
    results = [analyze(path, plan) for path, plan in zip(sys.argv[1:], plans, strict=True)]
    print(json.dumps(compare(*results), indent=2, allow_nan=False))
