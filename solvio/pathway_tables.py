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
    if len(headers) != 1 or not 1 <= len(rows) <= 500 or len(table.findall("tbody")) != 1:
        return []
    header = headers[0]
    if not (idx := columns(header)):
        return []
    # Allow one explicit vertical span for a group label only. Never carry
    # forward an empty cell, numeric result or an implicit group.
    result = []
    remaining = 0
    group = ""
    for i, row in enumerate(rows, 1):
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
                if not re.fullmatch(r"[1-9]\d{0,2}", span) or int(span) > len(rows) - i + 1:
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
        result.append(
            TableRow(
                table=label, row=i, caption=caption, geneSet=name, group=group, score=score, fdr=fdr
            ).model_dump()
        )
    return result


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
    for wrapper in article.findall("body//table-wrap"):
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
