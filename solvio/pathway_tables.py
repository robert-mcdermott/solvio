"""Read a narrow, auditable subset of JATS enrichment tables."""

import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

LIMIT = 6
MARKER = "TABLE EXTRACTS: "
NUMBER = r"[+−-]?(?:\d{1,4}(?:\.\d{1,14})?|\.\d{1,14})(?:[eE][+−-]?\d{1,3})?"
COLUMNS = {
    "set": {
        "pathway",
        "pathway name",
        "gene set",
        "gene set name",
        "hallmark gene sets",
        "msigdb hallmark pathway",
        "gs follow link to msigdb",
        "hallmark gene set names",
        "name",
    },
    "score": {"nes", "normalized enrichment score", "normalised enrichment score"},
    "fdr": {"fdr", "fdr q-val", "fdr q-value", "fdr q value", "false discovery rate"},
    "context": {
        "cell line",
        "cell lines",
        "cohort",
        "comparison",
        "group",
        "msigdb collection",
        "contrast",
        "tissue",
    },
}
AUXILIARY = {
    "size",
    "es",
    "nom p-val",
    "nom p-value",
    "mom p-val",
    "nominal p-value",
    "p-value",
    "p-val",
    "p value",
    "rank at max",
    "leading edge",
    "fwer p-val",
}


class TableRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    table: str = Field(pattern=r"^(?i:table) [A-Za-z0-9.-]{1,12}$")
    row: int = Field(ge=1, le=500)
    caption: str = Field(max_length=240)
    geneSet: str = Field(min_length=2, max_length=150)
    group: str = Field(max_length=115)
    score: str = Field(pattern=f"^{NUMBER}$")
    fdr: str = Field(pattern=f"^(?:<=|>=|<|>|≤|≥|=)? ?{NUMBER}$")


def number(value):
    return Decimal(value.replace("−", "-"))


def prose(source):
    text = source.get("excerpt", "")
    return text.partition(MARKER)[0].strip() if source.get("pathwayRows") else text


def matches(gene_set, pattern):
    # Preserve the actual library label. A matching topic is a lead, not proof
    # of identical gene sets or group definitions across studies.
    name = re.sub(r"^(?:HALLMARK|REACTOME|KEGG|GOBP)_", "", gene_set, flags=re.I)
    return bool(pattern.fullmatch(name.replace("_", " ")))


def text(element, *, header=False):
    if element is None:
        return ""
    if (
        not header
        and element.tag in {"th", "td"}
        and (element.find(".//break") is not None or len(element.findall(".//p")) > 1)
    ):
        return ""
    if any(
        node.tag not in {"italic", "bold", "p", "title", "underline", "break", "sc"}
        for node in list(element.iter())[1:]
    ):
        return ""
    if header and element.find(".//break") is not None:
        # A line break separates words. Inline emphasis can split "q-val".
        from copy import deepcopy

        element = deepcopy(element)
        for br in element.iter("break"):
            br.tail = " " + (br.tail or "")
    return " ".join("".join(element.itertext()).split())


def columns(header):
    result = {}
    for i, cell in enumerate(header):
        label = text(cell, header=True).casefold()
        if (
            cell.tag not in ("th", "td")
            or cell.get("rowspan", "1") != "1"
            or cell.get("colspan", "1") != "1"
        ):
            return {}
        if label in AUXILIARY:
            continue
        key = next((k for k, names in COLUMNS.items() if label in names), None)
        if not key or key in result:
            return {}
        result[key] = i
    return result if {"score", "fdr", "set"} <= result.keys() else {}


def group_heading(row, width):
    if len(row) != 1 or row[0].tag not in {"td", "th"}:
        return ""
    cell = row[0]
    if cell.get("colspan") != str(width) or cell.get("rowspan", "1") != "1":
        return ""
    label = text(cell)
    if not 1 <= len(label) <= 90 or not re.search(r"[A-Za-z]", label):
        return ""
    return label


def table_rows(wrapper, patterns):
    tables = wrapper.findall("table") + wrapper.findall("alternatives/table")
    label = text(wrapper.find("label"))
    caption = text(wrapper.find("caption"))
    if (
        len(tables) != 1
        or not re.fullmatch(r"table [A-Za-z0-9.-]{1,12}", label, re.I)
        or len(caption) > 240
    ):
        return []
    table = tables[0]
    headers = table.findall("thead/tr")
    rows = table.findall("tbody/tr")
    if len(headers) > 1 or not 1 <= len(rows) <= 500 or len(table.findall("tbody")) != 1:
        return []
    offset = 0
    if not headers:
        # Some tables place the complete header in tbody, optionally
        # preceded by a full-width heading. Still require explicit columns.
        if table.find("thead") is not None or len(rows) < 2:
            return []
        headers, rows, offset = rows[:1], rows[1:], 1
    # Some archives put the first group in thead, then repeat column
    # names after each full-width group heading. Keep physical tbody indices.
    repeated = len(headers[0]) == 1
    header = rows[0] if repeated else headers[0]
    idx = columns(header)
    group = group_heading(headers[0], len(header)) if repeated else ""
    if not idx or (repeated and (not group or "context" in idx)):
        return []
    # Allow one explicit vertical span for a group label only. Never carry
    # forward an empty cell, numeric result or an implicit group.
    result = []
    remaining = 0
    expect_header = repeated
    group_start = 0
    for i, row in enumerate(rows, 1 + offset):
        if expect_header:
            if (
                len(row) != len(header)
                or columns(row) != idx
                or any(
                    text(a, header=True).casefold() != text(b, header=True).casefold()
                    for a, b in zip(row, header, strict=True)
                )
            ):
                return []
            expect_header = False
            group_start = i
            continue
        if len(row) == 1:
            heading = group_heading(row, len(header))
            if not heading or "context" in idx or (group and i == group_start + 1):
                return []
            # Without repeated headers, accept only explicit direction labels.
            if not repeated and not re.fullmatch(
                r"(?:up|down)[ -]?regulated gene sets", heading, re.I
            ):
                return []
            if not group and i != 1 + offset:
                return []
            group = heading
            group_start = i
            expect_header = repeated
            continue
        # A second column header without a group boundary could change
        # the meaning of every numeric column that follows.
        if not remaining and columns(row):
            return []
        cells = list(row)
        if remaining:
            cells.insert(idx["context"], None)
            remaining -= 1
        if len(cells) != len(header):
            return []
        for j, c in enumerate(cells):
            if c is None:
                continue
            if c.tag not in ("td", "th") or c.get("colspan", "1") != "1":
                return []
            span = c.get("rowspan", "1")
            if j == idx.get("context"):
                if (
                    not re.fullmatch(r"[1-9]\d{0,2}", span)
                    or int(span) > len(rows) + offset - i + 1
                ):
                    return []
                remaining = int(span) - 1
                value = text(c)
                if not value or len(value) > 90:
                    return []
                group = text(header[j], header=True) + " · " + value
            elif span != "1":
                return []
        name = text(cells[idx["set"]])
        if not 2 <= len(name) <= 150 or not any(matches(name, p) for p in patterns):
            continue
        score = text(cells[idx["score"]])
        fdr = text(cells[idx["fdr"]])
        q = re.fullmatch(r"(?:<=|>=|<|>|≤|≥|=)? ?(" + NUMBER + r")", fdr)
        if not re.fullmatch(NUMBER, score) or not q or not 0 <= number(q[1]) <= 1:
            continue
        if not repeated and "context" not in idx and group:
            direction = 1 if group.lower().startswith("up") else -1
            if number(score) * direction <= 0:
                continue
        result.append(
            TableRow(
                table=label, row=i, caption=caption, geneSet=name, group=group, score=score, fdr=fdr
            ).model_dump()
        )
    return [] if expect_header or group_start == len(rows) + offset else result


def line(row):
    return " · ".join(
        filter(
            None,
            [
                row["table"] + " row " + str(row["row"]),
                row["caption"],
                row["group"],
                row["geneSet"],
                "NES " + row["score"],
                "FDR " + row["fdr"],
            ],
        )
    )


def collect(article, patterns):
    results = []
    labels = set()
    for wrapper in article.findall("body//table-wrap") + article.findall("floats-group/table-wrap"):
        rows = table_rows(wrapper, patterns)
        if rows:
            label = rows[0]["table"].lower()
            if label in labels:
                return []
            labels.add(label)
            results.extend(rows)
    return results[:LIMIT]


def for_topic(articles, pattern):
    rows = []
    for n, article in articles.values():
        for saved in article.get("pathwayRows", []):
            row = TableRow.model_validate(saved).model_dump()
            if (
                matches(row["geneSet"], pattern)
                and line(row) + "." in article["excerpt"].partition(MARKER)[2]
            ):
                rows.append(dict(row, ref=n, pmid=article["pmid"], pmcid=article["key"]))
    return rows
