"""Draw a report's main estimates, and write the report as a Word or PDF file."""

import io
import math
from functools import cache
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont

from .code_contract import png_size
from .research_report import scale, with_interval

FONTS = Path(__file__).parent / "fonts"
INK, MUTED, LINE, ACCENT = "#182b35", "#576977", "#dfe5e9", "#087970"
# A figure from a program is at most this wide in a file. That is 300 dpi across the page.
WIDEST = 1950
MOST_PIXELS = 50_000_000


# The chart of the main estimates

WIDTH, EDGE, TEXT, SMALL, STEP = 1950, 24, 34, 29, 44
LABELS, PLOT = 800, (870, 1440)


@cache
def font(size, bold=False):
    return ImageFont.truetype(FONTS / f"DejaVuSans{'-Bold' if bold else ''}.ttf", size)


def wrapped(text, width, face, most=4):
    lines = [""]
    for word in text.split():
        # A long name without spaces is cut into pieces that fit.
        while face.getlength(word) > width:
            n = next(
                i for i in range(len(word), 0, -1) if i == 1 or face.getlength(word[:i]) <= width
            )
            lines += [word[:n]]
            word = word[n:]
        longer = f"{lines[-1]} {word}".strip()
        if face.getlength(longer) <= width:
            lines[-1] = longer
        else:
            lines.append(word)
    lines = [line for line in lines if line]
    if len(lines) > most:
        lines = [*lines[: most - 1], lines[most - 1].rstrip(".,") + " …"]
    return lines


def reach(rows, null, log):
    """The ends of the axis. An interval that is far wider than the rest is cut off with an arrow."""
    f = math.log if log else float
    values = [f(r["value"]) for r in rows]
    ends = [f(r[k]) for r in rows for k in ("low", "high")]
    points = values + ([f(null)] if null is not None else [])
    half = sorted(f(r["high"]) - f(r["low"]) for r in rows)[len(rows) // 2]
    room = 3 * max(max(points) - min(points), half) or abs(points[0]) or 1
    low = max(min(points + ends), min(points) - room)
    high = min(max(points + ends), max(points) + room)
    pad = (high - low or 1) * 0.04
    return low - pad, high + pad


def ticks(low, high, log):
    """Round values along the axis, on the scale of the axis."""
    if log:
        for marks in ((1,), (1, 3), (1, 2, 5), (1, 1.5, 2, 3, 5, 7)):
            powers = range(math.floor(low / math.log(10)) - 1, math.ceil(high / math.log(10)) + 1)
            found = [m * 10.0**p for p in powers for m in marks]
            found = [v for v in found if low <= math.log(v) <= high]
            if len(found) >= 3:
                return found[:: math.ceil(len(found) / 7)]
        low, high = math.exp(low), math.exp(high)
    rough = (high - low) / 5
    base = 10.0 ** math.floor(math.log10(rough))
    size = next(m * base for m in (1, 2, 2.5, 5, 10) if m * base >= rough)
    first = math.ceil(low / size)
    return [round(i * size, 12) + 0.0 for i in range(first, math.floor(high / size) + 1)]


def estimates_png(chart):
    """Each estimate with its interval, on one axis."""
    rows = chart["rows"]
    null, kind, unit = scale(rows[0])
    log = null == 1
    face, small = font(TEXT), font(SMALL)
    labels = [wrapped(r["name"], LABELS - EDGE, face) for r in rows]
    # The unit is on the axis.
    values = [
        wrapped(
            with_interval(r),
            WIDTH - PLOT[1] - 50 - EDGE,
            face,
        )
        for r in rows
    ]
    heights = [
        max(len(a) * STEP + 40, len(b) * STEP) + 34 for a, b in zip(labels, values, strict=True)
    ]
    bottom = EDGE + sum(heights)
    image = Image.new("RGB", (WIDTH, bottom + 150), "white")
    draw = ImageDraw.Draw(image)
    low, high = reach(rows, null, log)
    f = math.log if log else float

    def x(value):
        share = (f(value) - low) / (high - low)
        return PLOT[0] + share * (PLOT[1] - PLOT[0])

    marks = ticks(low, high, log)
    for v in marks:
        draw.line([(x(v), EDGE), (x(v), bottom)], fill=LINE, width=2)
        draw.text((x(v), bottom + 14), f"{v:g}", font=small, fill=MUTED, anchor="ma")
    if null is not None:
        for y in range(EDGE, bottom, 22):
            draw.line([(x(null), y), (x(null), min(y + 12, bottom))], fill=MUTED, width=3)
    titles = {None: "Estimate", 0: "Difference", 1: f"{kind} ratio".capitalize()}
    title = "Ratio" if kind == "ratio" else titles[null]
    middle = sum(PLOT) / 2
    draw.text(
        (middle, bottom + 64),
        title + (f" ({unit})" if unit else ""),
        font=small,
        fill=INK,
        anchor="ma",
    )
    y = EDGE
    for r, name, shown, height in zip(rows, labels, values, heights, strict=True):
        center = y + height / 2
        top = center - (len(name) * STEP + 40) / 2
        for i, text in enumerate(name):
            draw.text((EDGE, top + i * STEP), text, font=face, fill=INK)
        draw.text(
            (EDGE, top + len(name) * STEP + 2),
            r.get("source") or f"Step {r['step']}",
            font=small,
            fill=MUTED,
        )
        for i, text in enumerate(shown):
            at = center + (i - len(shown) / 2) * STEP
            draw.text((PLOT[1] + 50, at), text, font=face, fill=INK)
        ends = [max(f(r["low"]), low), min(f(r["high"]), high)]
        at = [PLOT[0] + (e - low) / (high - low) * (PLOT[1] - PLOT[0]) for e in ends]
        draw.line([(at[0], center), (at[1], center)], fill=ACCENT, width=6)
        for cut, end, side in (
            (f(r["low"]) < low, at[0], 1),
            (f(r["high"]) > high, at[1], -1),
        ):
            if cut:
                tip = [
                    (end, center),
                    (end + side * 22, center - 14),
                    (end + side * 22, center + 14),
                ]
                draw.polygon(tip, fill=ACCENT)
        dot = x(r["value"])
        draw.ellipse(
            [dot - 15, center - 15, dot + 15, center + 15], fill=ACCENT, outline="white", width=3
        )
        y += height
    packed = io.BytesIO()
    image.save(packed, "PNG", optimize=True, dpi=(300, 300))
    return packed.getvalue()


def described(chart):
    """The chart in words, for people who can't see it."""
    return " ".join(f"{r['name']}: {with_interval(r)}." for r in chart["rows"])


def safe_png(data):
    """A program's figure, drawn again at a size that suits a page. None if it can't be read."""
    size = png_size(data)
    if not size or size[0] * size[1] > MOST_PIXELS:
        return None
    try:
        with Image.open(io.BytesIO(data), formats=["PNG"]) as opened:
            image = opened.convert("RGBA")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
    image.thumbnail((WIDEST, WIDEST * 2))
    page = Image.new("RGB", image.size, "white")
    page.paste(image, mask=image.getchannel("A"))
    packed = io.BytesIO()
    page.save(packed, "PNG", optimize=True)
    return packed.getvalue()


# Word and PDF

# Printable width and the tallest figure, in points.
PAGE = 468
# Two figures from programs fit on one page. The chart needs its width to stay readable.
TALLEST = dict(drawn=560, saved=250)
# XML can't hold these.
CONTROL = dict.fromkeys([*range(9), 11, 12, *range(14, 32), 0xFFFE, 0xFFFF])


def clean(text):
    return " ".join(str(text).translate(CONTROL).encode("utf-8", "replace").decode().split())


def fitted(data, figure):
    """The width and height of a figure on the page, in points."""
    width, height = png_size(data)
    share = min(PAGE / width, TALLEST["drawn" if "chart" in figure else "saved"] / height)
    return width * share, height * share


def word(title, front, parts, images):
    """The report as a Word file with real headings, lists and tables."""
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    made = Document()
    section = made.sections[0]
    section.page_width, section.page_height = Pt(612), Pt(792)
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(section, side, Pt(72))
    colour = lambda text: RGBColor.from_string(text.lstrip("#").upper())  # noqa: E731
    for name, size, before, after in (
        ("Normal", 10.5, 0, 6),
        ("Title", 20, 0, 6),
        ("Heading 1", 13, 14, 4),
        ("List Bullet", 10.5, 0, 4),
        ("Caption", 9, 2, 10),
    ):
        style = made.styles[name]
        style.font.name, style.font.size, style.font.italic = "Calibri", Pt(size), False
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for kind in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn("w:" + kind), None)
        for kind in ("ascii", "hAnsi", "cs"):
            fonts.set(qn("w:" + kind), "Calibri")
        style.font.color.rgb = colour(MUTED if name == "Caption" else INK)
        style.font.bold = name in ("Title", "Heading 1")
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
    for near in made.styles["List Bullet"].element.iter(qn("w:contextualSpacing")):
        near.getparent().remove(near)
        break
    for edge in made.styles["Title"].element.iter(qn("w:pBdr")):
        edge.getparent().remove(edge)
        break
    made.core_properties.title, made.core_properties.author = clean(title)[:250], "Solvio"
    made.core_properties.comments = ""

    def say(text, bold="", style=None, into=None):
        paragraph = into or made.add_paragraph(style=style)
        if bold:
            paragraph.add_run(clean(bold) + (" " if text else "")).bold = True
        paragraph.add_run(clean(text))
        return paragraph

    made.add_paragraph(clean(title), style="Title")
    for text, bold in front:
        say(text, bold)
    count = 0
    for kind, *part in parts:
        if kind == "p":
            say(*part)
        elif kind == "h":
            made.add_heading(clean(part[0]), 1)
        elif kind == "list":
            for item in part[0]:
                say(item, style="List Bullet")
        elif kind == "image":
            count += 1
            data, alt = images[count]
            if data:
                holder = made.add_paragraph()
                holder.paragraph_format.keep_with_next = True
                width, _ = fitted(data, part[0])
                shape = holder.add_run().add_picture(io.BytesIO(data), width=Pt(width))
                shape._inline.docPr.set("descr", clean(alt)[:2000])
            say(part[0]["caption"], f"Figure {count}.", "Caption")
        else:
            header, rows, widths = part
            table = made.add_table(rows=1, cols=len(header), style="Table Grid")
            table.alignment, table.autofit = WD_TABLE_ALIGNMENT.LEFT, False
            sizes = [Pt(PAGE * w / sum(widths)) for w in widths]
            for _ in rows:
                table.add_row()
            for line, cells in zip(table.rows, (header, *rows), strict=True):
                keep = OxmlElement("w:cantSplit")
                line._tr.get_or_add_trPr().append(keep)
                for cell, text, size in zip(line.cells, cells, sizes, strict=True):
                    cell.width = size
                    first = cells is header
                    said = say(
                        "" if first else text, text if first else "", into=cell.paragraphs[0]
                    )
                    said.paragraph_format.space_before = said.paragraph_format.space_after = Pt(3)
                    for run in said.runs:
                        run.font.size = Pt(9)
            for column, size in zip(table.columns, sizes, strict=True):
                column.width = size
            # Repeat the header on every page.
            table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
            borders = table._tbl.tblPr
            lines = OxmlElement("w:tblBorders")
            for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                edge = OxmlElement("w:" + side)
                across = side in ("top", "bottom", "insideH")
                edge.set(qn("w:val"), "single" if across else "nil")
                if across:
                    edge.set(qn("w:sz"), "4")
                    edge.set(qn("w:color"), "BECDD5")
                lines.append(edge)
            borders.append(lines)
            # Word joins two tables that touch, and adds its own line after a last one.
            gap = made.add_paragraph()
            gap.paragraph_format.space_after, gap.paragraph_format.line_spacing = Pt(0), Pt(8)
    packed = io.BytesIO()
    made.save(packed)
    return packed.getvalue()


@cache
def pdf_fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for name in ("DejaVuSans", "DejaVuSans-Bold"):
        pdfmetrics.registerFont(TTFont(name, str(FONTS / f"{name}.ttf")))


def pdf(title, front, parts, images):
    """The report as a PDF file with text that can be searched and copied."""
    from reportlab.lib.colors import HexColor
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import (
        Image as Picture,
    )
    from reportlab.platypus import (
        KeepTogether,
        ListFlowable,
        ListItem,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    pdf_fonts()
    body = ParagraphStyle(
        "body",
        fontName="DejaVuSans",
        fontSize=9,
        leading=13.5,
        textColor=HexColor(INK),
        spaceAfter=7,
        splitLongWords=1,
    )
    bold = "DejaVuSans-Bold"
    top = ParagraphStyle("title", body, fontName=bold, fontSize=16, leading=21, spaceAfter=10)
    heading = ParagraphStyle(
        "heading", body, fontName=bold, fontSize=11, leading=15, spaceBefore=10, keepWithNext=1
    )
    caption = ParagraphStyle("caption", body, fontSize=8, leading=11.5, textColor=HexColor(MUTED))
    small = ParagraphStyle("cell", body, fontSize=8, leading=11, spaceAfter=0)

    def say(text, lead="", style=body):
        text = escape(clean(text))
        if lead:
            text = f'<font name="{bold}">{escape(clean(lead))}</font> {text}'
        return Paragraph(text, style)

    story = [say(title, style=top), *(say(text, lead) for text, lead in front)]
    count = 0
    for kind, *part in parts:
        if kind == "p":
            story.append(say(*part))
        elif kind == "h":
            story.append(say(part[0], style=heading))
        elif kind == "list":
            items = [ListItem(say(t), leftIndent=14, bulletColor=HexColor(MUTED)) for t in part[0]]
            story.append(ListFlowable(items, bulletType="bullet", start="•", bulletFontSize=11))
        elif kind == "image":
            count += 1
            data, _ = images[count]
            said = say(part[0]["caption"], f"Figure {count}.", caption)
            if data:
                width, height = fitted(data, part[0])
                said = KeepTogether([Spacer(1, 4), Picture(io.BytesIO(data), width, height), said])
            story.append(said)
        else:
            header, rows, widths = part
            cells = [[say("", t, small) for t in header]]
            cells += [[say(t, style=small) for t in row] for row in rows]
            table = Table(
                cells, [PAGE * w / sum(widths) for w in widths], repeatRows=1, splitInRow=1
            )
            table.setStyle(
                TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LINEBELOW", (0, 0), (-1, -1), 0.5, HexColor("#becdd5")),
                        ("LEFTPADDING", (0, 0), (0, -1), 0),
                    ]
                )
            )
            story += [table, Spacer(1, 8)]

    def page(canvas, _):
        canvas.setFont("DejaVuSans", 8)
        canvas.setFillColor(HexColor(MUTED))
        canvas.drawRightString(72 + PAGE, 40, str(canvas.getPageNumber()))

    packed = io.BytesIO()
    margins = dict(leftMargin=66, rightMargin=66, topMargin=64, bottomMargin=64)
    SimpleDocTemplate(
        packed,
        pagesize=(612, 792),
        title=clean(title)[:250],
        author="Solvio",
        lang="en",
        **margins,
    ).build(story, onFirstPage=page, onLaterPages=page)
    return packed.getvalue()
