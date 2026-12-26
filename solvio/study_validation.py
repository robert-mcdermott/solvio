"""Read-only, version-pinned checks across participant and observation tables."""

import csv
import hashlib
import json
import operator
import re
from dataclasses import dataclass, field
from datetime import date
from itertools import combinations

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from pydantic import BaseModel, ConfigDict, Field

from . import library_storage as storage
from . import research_files as files
from .access import FileInspection, body, error, limited
from .library_preparation import ID, LIMIT, MISSING, delimiter_for, pinned, records
from .preparation_rules import InvalidRule, number

CLOCK = re.compile(
    r"(?:(?:visit|study|lab)[ _.-]?)?(?:day|week|month)s?|visit|timepoint|(?:visit|lab|sample|collection)[ _.-]?date",
    re.I,
)
OPS = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "=": operator.eq,
    "!=": operator.ne,
}
PAIRS = (
    ("start_date", "end_date"),
    ("birth_date", "enrollment_date"),
    ("enrollment_date", "visit_date"),
    ("visit_date", "death_date"),
    ("enrollment_date", "death_date"),
    ("lower", "upper"),
    ("min", "max"),
)
ROSTERS = {"participants", "patients", "subjects", "roster"}
FIELDS = {"table", "key", "visit", "role", "expected", "left", "operator", "right_table", "right"}


class Request(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    sources: list[FileInspection] = Field(min_length=2, max_length=4)
    protocol: FileInspection | None = None


def absent(value):
    return not value.strip() or value.strip().lower() in MISSING


def ordered(value):
    if re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return number(value)


def read_protocol(version, names):
    config = {name: {} for name in names}
    rules = []
    if not version:
        return config, rules
    with storage.verified_copy(version) as stream:
        rows = records(stream, "\t" if version.suffix == ".tsv" else ",")
        keys = next(rows)
        if "table" not in keys or set(keys) - FIELDS:
            raise InvalidRule(
                "Use table, key, visit, role, expected, left, operator, right_table and right as study protocol headings."
            )
        n = 0
        for n, row in enumerate(rows, 1):
            if n > 48 or any(
                len(v) > 500 or (v and (v != v.strip() or not v.isprintable())) for v in row
            ):
                raise InvalidRule("Use up to 48 protocol rows with short, single-line values.")
            data = {k: v for k, v in zip(keys, row, strict=True) if v}
            name = data.get("table")
            if name not in names or len(data) < 2:
                raise InvalidRule(f"Specify a study filename and a rule in protocol record {n}.")
            for key in ("key", "visit", "role", "expected"):
                if key in data:
                    if data[key] != config[name].setdefault(key, data[key]):
                        raise InvalidRule(f"Conflicting table settings in protocol record {n}.")
            if any(k in data for k in ("left", "right_table", "operator", "right")):
                other = data.get("right_table", name)
                if (
                    not data.get("left")
                    or not data.get("right")
                    or data.get("operator") not in OPS
                    or other not in names
                ):
                    raise InvalidRule(
                        f"Check the two fields, comparison and table names in protocol record {n}."
                    )
                rules.append((name, data["left"], data["operator"], other, data["right"]))
        if not n:
            raise InvalidRule("The study protocol is empty.")
    return config, rules


@dataclass
class Table:
    name: str
    columns: list
    key: str
    visit: str | None
    roster: bool
    expected: set
    rows: dict = field(default_factory=dict)
    people: dict = field(default_factory=dict)
    conflicts: set = field(default_factory=set)
    issues: dict = field(default_factory=dict)
    total: int = 0
    clock: type | None = None
    schedule: list = field(default_factory=list)

    def flag(self, message, position=None, *, count=1):
        item = self.issues.setdefault(message, dict(message=message, count=0, records=[]))
        item["count"] += count
        if position is not None and len(item["records"]) < 5:
            item["records"].append(position)

    def add(self, row):
        self.total += 1
        key = row[self.columns.index(self.key)]
        if absent(key) or key != key.strip():
            self.flag("Missing or whitespace-padded participant ID", self.total)
            return
        self.people.setdefault(key, self.total)
        time = None
        if self.visit:
            raw = row[self.columns.index(self.visit)]
            time = ordered(raw)
            if time is None or (self.clock and type(time) is not self.clock):
                self.flag("Missing, invalid or mixed visit clock", self.total)
                return
            self.clock = type(time)
        index = (key, time)
        if index in self.rows:
            same = self.rows[index][1] == row
            self.flag(
                "Duplicate observation" if same else "Conflicting observations for the same key",
                self.total,
            )
            self.conflicts.add(index)
        else:
            self.rows[index] = (self.total, row)

    def report(self):
        return dict(
            name=self.name,
            rows=self.total,
            participants=len(self.people),
            key=self.key,
            visit=self.visit,
            roster=self.roster,
            expected=len(self.expected),
            schedule=self.schedule,
            issues=list(self.issues.values()),
        )


def table_for(name, columns, settings):
    def pick(key, pattern):
        if key in settings:
            if settings[key] not in columns:
                raise InvalidRule(f"Check the {key} heading for {name}.")
            return settings[key]
        candidates = [c for c in columns if pattern.fullmatch(c)]
        if key == "visit" and len(candidates) == 2 and "visit_date" in candidates:
            candidates.remove("visit_date")
        if len(candidates) > 1 or (not candidates and key == "key"):
            raise InvalidRule(f"Specify one {key} column for {name} in a study protocol.")
        return candidates[0] if candidates else None

    key = pick("key", ID)
    role = settings.get("role")
    if role not in (None, "roster", "participant", "visits"):
        raise InvalidRule("Use roster, participant or visits for role.")
    roster = role == "roster" or (not role and name.rsplit(".", 1)[0].lower() in ROSTERS)
    visit = (
        None
        if (roster or role == "participant") and "visit" not in settings
        else pick("visit", CLOCK)
    )
    if (visit and (roster or role == "participant" or visit == key)) or (
        not visit and (role == "visits" or "expected" in settings)
    ):
        raise InvalidRule(f"Check the visit column and role in {name}.")
    expected = []
    if "expected" in settings:
        expected = [ordered(t) for t in settings["expected"].split("|")]
        if (
            len(expected) > 32
            or len(set(expected)) != len(expected)
            or None in expected
            or len(set(map(type, expected))) > 1
        ):
            raise InvalidRule(
                f"Use up to 32 distinct numeric offsets or ISO dates separated by | for {name}."
            )
    return Table(
        name,
        columns,
        key,
        visit,
        roster,
        set(expected),
        clock=type(expected[0]) if expected else None,
    )


def compare(a, left, op, b, right, explicit):
    if left not in a.columns or right not in b.columns:
        raise InvalidRule("Check the exact field names in the study comparison.")
    if b.visit and not a.visit:
        raise InvalidRule(
            "Put the repeated table on the left when comparing to participant records."
        )
    if (
        b.visit
        and a is not b
        and (a.visit != b.visit or (a.clock and b.clock and a.clock != b.clock))
    ):
        raise InvalidRule(
            "Comparisons between repeated tables need the same visit heading and clock."
        )
    i, j = a.columns.index(left), b.columns.index(right)
    title = f"{left} {op} {b.name + ' / ' if a is not b else ''}{right}"
    tested = missing = failed = 0
    for idx, (n, row) in a.rows.items():
        other = idx if b.visit else (idx[0], None)
        if idx in a.conflicts or other in b.conflicts or other not in b.rows:
            missing += 1
            continue
        x, y = row[i], b.rows[other][1][j]
        if absent(x) or absent(y):
            missing += 1
            continue
        if op not in ("=", "!="):
            x, y = ordered(x), ordered(y)
            if x is None or type(x) is not type(y):
                a.flag("Incompatible dates or numbers for " + title, n)
                failed += 1
                continue
        tested += 1
        if not OPS[op](x, y):
            a.flag("Failed " + title, n)
            failed += 1
    if explicit and missing:
        a.flag("Unverifiable comparison for " + title, count=missing)
    return dict(
        table=a.name,
        rule=title,
        declared=explicit,
        tested=tested,
        unavailable=missing,
        failures=failed,
    )


def check_calendar(table):
    # Check the recorded visit order independently of the export's row order.
    if not table.visit or table.visit == "visit_date" or "visit_date" not in table.columns:
        return
    column = table.columns.index("visit_date")
    previous = {}
    for index in sorted(table.rows):
        if index in table.conflicts:
            continue
        n, row = table.rows[index]
        raw = row[column]
        if absent(raw):
            continue
        value = ordered(raw)
        if not isinstance(value, date):
            table.flag("Invalid visit_date", n)
            continue
        if value < previous.get(index[0], value):
            table.flag("Visit date precedes an earlier scheduled observation", n)
        else:
            previous[index[0]] = value


def investigate(tables, rules):
    rosters = [t for t in tables.values() if t.roster]
    if len(rosters) > 1:
        raise InvalidRule("Choose only one participant roster.")
    roster = rosters[0] if rosters else None
    common = set.intersection(*(set(t.people) for t in tables.values()))
    checks = []
    for t in tables.values():
        if not common:
            t.flag("No participant IDs shared across the full study")
        check_calendar(t)
        if roster and t is not roster:
            for key in t.people:
                if key in roster.people:
                    continue
                t.flag("Participant absent from roster", t.people[key])
        if t.expected:
            base = roster or t
            missing = 0
            for time in sorted(t.expected):
                absent_rows = [
                    n for person, n in base.people.items() if (person, time) not in t.rows
                ]
                missing += len(absent_rows)
                t.schedule.append(
                    dict(
                        time=str(time),
                        expected=len(base.people),
                        missing=len(absent_rows),
                        reference=base.name,
                        records=absent_rows[:5],
                    )
                )
            if missing:
                t.flag("Missing scheduled visits", count=missing)
            entirely = base.people.keys() - t.people.keys()
            if entirely:
                t.flag("Participants with no visit records", count=len(entirely))
        for left, right in PAIRS:
            if left in t.columns and right in t.columns:
                checks.append((t.name, left, "<=", t.name, right))
            if roster and t is not roster:
                if left in roster.columns and right in t.columns:
                    checks.append((t.name, right, ">=", roster.name, left))
                if right in roster.columns and left in t.columns:
                    checks.append((t.name, left, "<=", roster.name, right))
    for a, b in combinations(tables.values(), 2):
        if a.visit != b.visit:
            continue
        if a.clock and b.clock and a.clock is not b.clock:
            b.flag("Visit clock incompatible with " + a.name)
            continue
        shared = set(a.columns).intersection(b.columns) - {a.key, b.key, a.visit}
        for column in sorted(shared):
            checks.append((a.name, column, "=", b.name, column))
    declared = set(rules)
    comparisons = [
        compare(tables[a], x, op, tables[b], y, (a, x, op, b, y) in declared)
        for a, x, op, b, y in dict.fromkeys(rules + checks)
    ]
    return dict(
        shared=len(common),
        tables=[t.report() for t in tables.values()],
        comparisons=comparisons,
        passed=not any(t.issues for t in tables.values()),
    )


def check_scope(versions, protocol):
    all_versions = versions + ([protocol] if protocol else [])
    if (
        len({v.file_id for v in all_versions}) != len(all_versions)
        or len({v.file.project_id for v in all_versions}) != 1
    ):
        raise InvalidRule("Choose distinct files in one folder.")
    if (
        any(v.suffix not in (".csv", ".tsv") for v in all_versions)
        or sum(v.size for v in versions) > LIMIT
        or (protocol and protocol.size > 1024**2)
    ):
        raise InvalidRule(
            "Use CSV or TSV study files up to 16 MiB combined and a protocol up to 1 MiB."
        )


def validate(spec, versions, protocol):
    config, rules = read_protocol(protocol, [pin.name for pin in spec.sources])
    tables = {}
    cells = 0
    for pin, version in zip(spec.sources, versions, strict=True):
        with storage.verified_copy(version) as stream:
            rows = records(stream, delimiter_for(pin))
            table = table_for(pin.name, next(rows), config[pin.name])
            for row in rows:
                cells += len(row)
                if cells > 500000:
                    raise InvalidRule("Use up to 500,000 data cells across the study.")
                table.add(row)
            tables[pin.name] = table
    report = investigate(tables, rules)
    report.update(engine="study-check-1", **spec.model_dump())
    report["digest"] = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
    return report


@require_POST
def check(request):
    try:
        spec = Request.model_validate(body(request))
    except ValueError:
        return error("Choose two to four study files and an optional study protocol.")
    if limited(request, "validate-study", 24):
        return error("Wait a minute before checking another study.", 429)

    @transaction.atomic
    def inputs():
        lab = files.authorize(request)
        versions = [pinned(request, lab, pin) for pin in spec.sources]
        protocol = pinned(request, lab, spec.protocol) if spec.protocol else None
        check_scope(versions, protocol)
        return versions, protocol

    try:
        versions, protocol = inputs()
        report = validate(spec, versions, protocol)
        inputs()
        return JsonResponse(report, headers=files.PRIVATE)
    except InvalidRule as exc:
        return error(str(exc), 409)
    except storage.ERRORS:
        return error("Could not verify the stored study files.", 503)
    except (csv.Error, ValueError):
        return error("Use UTF-8 tables with unique headings and consistent records.")
