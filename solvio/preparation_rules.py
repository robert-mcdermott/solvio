"""A deliberately small, declarative study dictionary for library preparation."""

import re
from collections import Counter
from decimal import Decimal, InvalidOperation

NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)
ALIASES = {
    "field": "variable",
    "column": "variable",
    "variable name": "variable",
    "data type": "type",
    "minimum": "min",
    "maximum": "max",
    "missing codes": "missing",
    "codes": "coding",
    "units": "unit",
}
RULES = {"type", "min", "max", "required", "missing", "coding"}
METADATA = {
    "variable",
    "table",
    "unit",
    "concept id",
    "definition",
    "label",
    "visit",
    "method",
    "specimen",
    "transform",
    "description",
    "notes",
}


class InvalidRule(ValueError):
    """Safe explanation for the researcher, without including record values."""


def number(text):
    if len(text) <= 100 and NUMBER.fullmatch(text):
        try:
            return Decimal(text)
        except InvalidOperation:
            pass
    return None


def parse_dictionary(rows, filename):
    keys = []
    for name in next(rows):
        key = name.lower().replace("_", " ")
        keys.append(ALIASES.get(key, key))
    if "variable" not in keys or len(keys) != len(set(keys)) or not RULES.intersection(keys):
        raise InvalidRule(
            "Use one variable column and distinct type, min, max, required, missing or coding columns."
        )
    if set(keys) - METADATA - RULES:
        raise InvalidRule(
            "Unknown dictionary heading. Use variable, table, type, unit, min, max, required, missing and coding for preparation."
        )
    study = {}
    for n, values in enumerate(rows, 2):
        if n > 501 or any(
            len(v) > 500 or (v and (not v.isprintable() or v != v.strip())) for v in values
        ):
            raise InvalidRule(
                "Use at most 500 dictionary rows with single-line entries up to 500 characters and no surrounding spaces."
            )
        row = dict(zip(keys, values, strict=True))
        if row.get("table") not in (None, "", filename, filename.rsplit(".", 1)[0]):
            continue
        field = row["variable"]
        if not field or field in study or len(study) >= 100:
            raise InvalidRule(
                f"Use one entry per variable for this table. Check dictionary row {n}."
            )
        kind = row.get("type", "").lower()
        required = row.get("required", "").lower()
        if kind not in (
            "",
            "numeric",
            "integer",
            "binary",
            "categorical",
            "text",
        ) or required not in ("", "yes", "no", "true", "false", "1", "0"):
            raise InvalidRule(f"Check type and required in dictionary row {n}.")
        bounds = {k: row[k] for k in ("min", "max") if row.get(k)}
        if bounds:
            kind = kind or "numeric"
            if (
                kind not in ("numeric", "integer")
                or any(number(v) is None for v in bounds.values())
                or (len(bounds) == 2 and number(bounds["min"]) > number(bounds["max"]))
            ):
                raise InvalidRule(f"Check the inclusive numeric limits in dictionary row {n}.")
        missing = row["missing"].split("|") if row.get("missing") else []
        if any(not v or v != v.strip() for v in missing) or len(set(missing)) != len(missing):
            raise InvalidRule(f"Check the exact missing tokens in dictionary row {n}.")
        codes = {}
        if row.get("coding"):
            if kind not in ("", "categorical", "binary"):
                raise InvalidRule(f"Use coding only for categories or binary fields in row {n}.")
            for item in row["coding"].split("|"):
                code, _, label = item.partition("=")
                if (
                    not code
                    or not label
                    or "=" in label
                    or code.strip() != code
                    or label.strip() != label
                    or code in codes
                    or label in codes.values()
                ):
                    raise InvalidRule(
                        f"Use unique code=label pairs separated by | in dictionary row {n}."
                    )
                codes[code] = label
            kind = kind or "categorical"
        elif kind == "binary":
            codes = {"0": "0", "1": "1"}
        if (
            (kind == "binary" and len(codes) != 2)
            or set(missing).intersection(set(codes) | set(codes.values()))
            or any(label in codes and label != code for code, label in codes.items())
        ):
            raise InvalidRule(
                f"Check overlapping labels, missing tokens and codes in dictionary row {n}."
            )
        study[field] = dict(
            type=kind,
            required=required in ("yes", "true", "1"),
            missing=missing,
            coding=codes,
            unit=row.get("unit", ""),
            **bounds,
        )
    if not study or not any(s["type"] or s["required"] or s["missing"] for s in study.values()):
        raise InvalidRule(
            "No preparation rules match this table. Check the dictionary's table names and rules."
        )
    return study


def validate(rows, study):
    names = next(rows)
    checks = []
    for field, rule in study.items():
        if field not in names:
            raise InvalidRule(
                "A dictionary variable is absent. Match variable names exactly and check the table column."
            )
        checks.append(
            (
                names.index(field),
                rule,
                set(rule["missing"]),
                set(rule["coding"].values()),
                number(rule.get("min", "")),
                number(rule.get("max", "")),
                Counter(),
            )
        )
    # JSON object order can change when a saved recipe is read back. Use the
    # input heading order for the validation record on every database backend.
    checks.sort(key=lambda item: item[0])
    total = 0
    for row in rows:
        total += 1
        for i, rule, missing, labels, lower, upper, stats in checks:
            value = row[i]
            if not value.strip() or value in missing:
                stats["missing"] += 1
                if value:
                    stats["blank"] += 1
                if rule["required"]:
                    stats["required"] += 1
            elif rule["coding"] and value not in rule["coding"]:
                stats["encode" if value in labels else "unknown"] += 1
            elif rule["type"] in ("numeric", "integer"):
                x = number(value)
                if x is None or (rule["type"] == "integer" and x != x.to_integral_value()):
                    stats["invalid"] += 1
                elif (lower is not None and x < lower) or (upper is not None and x > upper):
                    stats["outside"] += 1
    if not total:
        raise InvalidRule("This table has no observations.")
    return dict(rows=total, fields=[{"field": names[i], **stats} for i, *_, stats in checks])


def violations(result):
    return sum(
        field.get(key, 0)
        for field in result["fields"]
        for key in ("required", "unknown", "invalid", "outside")
    )
