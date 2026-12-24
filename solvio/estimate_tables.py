"""Extract bounded estimate rows. Preserve printed cells for offline verification."""

import re
from copy import deepcopy

from pydantic import BaseModel, ConfigDict, Field

from .pathway_tables import NUMBER, text

LIMIT = 6
MARKER = "STATISTICAL TABLES: "
METRIC = r"(?:odds ratio|hazard ratio|risk ratio|relative risk|OR|HR|RR|beta|β|mean difference|MD|Pearson r|Spearman rho)"
CI = r"95\s*%\s*(?:CI|confidence interval)"
LABEL = re.compile(
    rf"(?:(adjusted|unadjusted|crude|multivariable|a(?=OR|HR|RR))\s*)?({METRIC})", re.I
)
RANGE = rf"({NUMBER})\s*(?:to|through|[-–—,])\s*({NUMBER})"
CONTEXT = {
    "model",
    "exposure",
    "factor",
    "variable",
    "predictor",
    "risk factor",
    "covariate",
    "characteristic",
    "outcome",
    "endpoint",
    "comparison",
    "contrast",
    "group",
    "subgroup",
    "stratum",
    "population",
    "sex",
    "age group",
    "category",
}
STRATA = {"group", "subgroup", "stratum", "population", "sex", "age group"}
AUX = {
    "n",
    "p",
    "p-value",
    "p value",
    "events",
    "cases",
    "controls",
    "total",
    "cases n(%)",
    "cases n (%)",
}


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    table: str = Field(pattern=r"^(?i:table) [a-zA-Z0-9.-]{1,12}$")
    row: int = Field(ge=1, le=500)
    panel: str = Field(default="", max_length=120)
    section: str = Field(default="", max_length=120)
    notes: bool = False
    caption: str = Field(max_length=240)
    headers: list[str] = Field(min_length=2, max_length=12)
    cells: list[str] = Field(min_length=2, max_length=12)


def line(row):
    return " · ".join(
        filter(
            None,
            [
                f"{row['table']} row {row['row']}",
                row["caption"],
                row["section"],
                row["panel"],
                "Check table footnotes" if row["notes"] else "",
                *(f"{h}: {v}" for h, v in zip(row["headers"], row["cells"], strict=True)),
            ],
        )
    )


def estimates(row, terms):
    """Bind an interval to its own cell or the immediate explicitly labelled neighbor."""
    headers = row["headers"]
    cells = row["cells"]
    names = [("exposure" if s.casefold() == terms[0].casefold() else s.casefold()) for s in headers]
    if len(names) != len(cells) or len(set(names)) != len(names) or not CONTEXT.intersection(names):
        return []
    if any(not v or len(v) > 120 or " · " in v for v in headers + cells):
        return []
    # Explicit predictor / endpoint columns override a caption that names
    # several analyses. Do not assign every covariate the exposure's effect.
    for name, header, value in zip(names, headers, cells, strict=True):
        if header.casefold() == terms[0].casefold():
            continue
        if name in {
            "exposure",
            "factor",
            "variable",
            "predictor",
            "risk factor",
            "covariate",
            "characteristic",
            "outcome",
            "endpoint",
        }:
            term = terms[1 if name in {"outcome", "endpoint"} else 0]
            if not re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", value, re.I):
                return []
    results = []
    skip = None
    for j, name in enumerate(names):
        if name in CONTEXT or name in AUX or j == skip:
            continue
        h = headers[j]
        label = re.fullmatch(rf"({LABEL.pattern})\s*(?:\({CI}\)|\[{CI}\]|,?\s+{CI})", h, re.I)
        if label:
            printed = label[1]
            value = re.fullmatch(rf"({NUMBER})\s*(?:\((.+)\)|\[(.+)\])", cells[j])
            if not value or not (bounds := re.fullmatch(RANGE, value[2] or value[3], re.I)):
                continue
            point = value[1]
            lo, hi = bounds.groups()
        elif LABEL.fullmatch(h) and j + 1 < len(names) and re.fullmatch(CI, headers[j + 1], re.I):
            skip = j + 1
            printed = h
            point = cells[j]
            bounds = re.fullmatch(RANGE, cells[skip], re.I)
            if not bounds or not re.fullmatch(NUMBER, point):
                continue
            lo, hi = bounds.groups()
        else:
            return []
        _, metric = LABEL.fullmatch(printed).groups()
        results.append(
            dict(
                column=h,
                metric=metric,
                point=point,
                lo=lo,
                hi=hi,
                strata=[cells[i] for i, n in enumerate(names) if n in STRATA],
            )
        )
    return results


def heading(cell):
    # Never flatten exponents, formulas or footnote numbers into a measurement.
    cell = deepcopy(cell)
    for link in cell.iter("xref"):
        if link.get("ref-type") not in {"fn", "table-fn"} or len(link):
            return ""
        link.tag = "italic"
        link.text = ""
    return text(cell, header=True)


def span(cell, attr):
    raw = cell.get(attr, "1")
    return int(raw) if re.fullmatch(r"[1-9]|1[0-2]", raw) else 0


def layout(header):
    """Allow one fixed key block followed by explicitly grouped column blocks."""
    if not 1 <= len(header) <= 3 or any(c.tag not in ("th", "td") for r in header for c in r):
        return
    if len(header) == 1:
        if all(span(c, "rowspan") == span(c, "colspan") == 1 for c in header[0]):
            return len(header[0]), 0, [("", 0, len(header[0]), [heading(c) for c in header[0]])]
        return
    fixed = []
    panels = []
    pos = 0
    leaves = header[-1]
    for c in header[0]:
        w = span(c, "colspan")
        key = heading(c)
        if not key or not w:
            return
        if span(c, "rowspan") == len(header) and w == 1 and not panels:
            fixed.append(key)
            continue
        if span(c, "rowspan") != 1 or w < 2 or len(key) > 120 or any(p[0] == key for p in panels):
            return
        group = list(leaves)[pos : pos + w]
        if len(group) != w or any(
            span(v, "colspan") != 1 or span(v, "rowspan") != 1 for v in group
        ):
            return
        panels.append((key, len(fixed) + pos, w, fixed + [heading(v) for v in group]))
        pos += w
    if len(header) == 3 and not (
        len(header[1]) == 1
        and span(header[1][0], "colspan") == pos
        and header[1][0].find("hr") is not None
        and not "".join(header[1].itertext()).strip()
    ):
        return
    if pos == len(leaves) and fixed and panels:
        return len(fixed) + pos, len(fixed), panels


def table_rows(wrapper, terms):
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
    body = table.findall("tbody/tr")
    plan = layout(table.findall("thead/tr"))
    if not plan or len(table.findall("tbody")) != 1 or not 1 <= len(body) <= 500:
        return []
    width, fixed, panels = plan
    if not 2 <= width <= 24 or any(not 2 <= len(h) <= 12 for _, _, _, h in panels):
        return []
    rows = []
    notes = wrapper.find("table-wrap-foot") is not None or table.find(".//xref") is not None
    section = ""
    for i, r in enumerate(body, 1):
        if any(c.tag not in ("td", "th") or span(c, "rowspan") != 1 for c in r):
            return []
        if len(r) == 1 and span(r[0], "colspan") == width:
            if r[0].find("hr") is not None and not "".join(r[0].itertext()).strip():
                continue
            section = text(r[0])
            if not 1 <= len(section) <= 120:
                return []
            continue
        if len(r) != width or any(span(c, "colspan") != 1 for c in r):
            return []
        data = [text(c) for c in r]
        for panel, start, size, headers in panels:
            cells = data[:fixed] + data[start : start + size]
            context = [caption, section, panel]
            for j, h in enumerate(headers):
                if h.casefold() in CONTEXT or h.casefold() == terms[0].casefold():
                    context.extend([h, cells[j]])
            if not all(
                re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", " ".join(context), re.I)
                for t in terms
            ):
                continue
            row = Row(
                table=label,
                row=i,
                caption=caption,
                headers=headers,
                cells=cells,
                panel=panel,
                section=section,
                notes=notes,
            ).model_dump()
            if estimates(row, terms):
                rows.append(row)
    return rows


def collect(article, terms):
    rows = []
    labels = set()
    for wrapper in article.findall("body//table-wrap") + article.findall("floats-group/table-wrap"):
        items = table_rows(wrapper, terms)
        if items:
            key = items[0]["table"].casefold()
            if key in labels:
                return []
            labels.add(key)
            rows.extend(items)
    return rows[:LIMIT]
