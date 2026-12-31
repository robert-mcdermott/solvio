"""Small PDFs for tests. Every paper, person and result in them is made up."""

import io

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    FrameBreak,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus import Image as Picture

TITLE = "Evening text messages and smoking cessation in shift workers"
DOI = "10.5555/solvio.1201"
BODY = ParagraphStyle("body", fontName="Times-Roman", fontSize=10, leading=12.4, spaceAfter=6)
HEAD = ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=8)
NAME = ParagraphStyle("name", fontName="Helvetica-Bold", fontSize=18, leading=22, spaceAfter=8)
SMALL = ParagraphStyle("small", fontName="Helvetica", fontSize=8, leading=10, spaceAfter=4)

ROWS = [
    ["Visit", "Messages, n/N (%)", "Usual care, n/N (%)", "Risk ratio (95% CI)"],
    ["3 months", "70/206 (34)", "52/206 (25)", "1.35 (1.00 to 1.82)"],
    ["6 months", "64/206 (31)", "45/206 (22)", "1.42 (1.02 to 1.98)"],
    ["12 months", "53/206 (26)", "46/206 (22)", "1.15 (0.82 to 1.62)"],
]
METHODS = [
    "We assigned 412 shift workers at random to evening text messages or usual care, with 206 "
    "people in each group. Everyone smoked at least five cigarettes a day when the study began. "
    "The messages were sent between six and nine in the evening for twelve weeks.",
    "The main outcome was no smoking during the seven days before each visit, confirmed with a "
    "breath test for carbon monoxide. Staff who did the breath tests did not know the groups. We "
    "counted people who missed a visit as smoking.",
]
RESULTS = [
    "At 6 months, 64 of 206 people with messages (31%) and 45 of 206 with usual care (22%) had "
    "stopped smoking. The risk ratio was 1.42 (95% CI 1.02 to 1.98). At 12 months the groups no "
    "longer differed clearly.",
    "Twelve people in the message group asked to stop the messages. Nobody reported harm that the "
    "study team linked to the messages. Body weight rose by 1.8 kg on average in people who had "
    "stopped smoking.",
]
FILLER = (
    "Shift workers sleep at unusual hours and often smoke more during the night. Programs that "
    "offer help only during office hours can miss them. A message in the evening reaches people "
    "before a night shift starts, when many of them plan their breaks."
)


def paper(
    title=TITLE,
    doi=DOI,
    *,
    columns=2,
    rows=ROWS,
    results=RESULTS,
    ruled=True,
    info=True,
    scanned=False,
):
    """A paper of one to three pages with a title, a table and references.

    With `scanned`, one more page is only a picture.
    """
    out = io.BytesIO()
    width, height = A4
    document = BaseDocTemplate(out, pagesize=A4, title=title if info else "", author="A. Example")
    left, gap = 48, 22
    each = (width - 2 * left - gap * (columns - 1)) / columns
    body = [
        Frame(left + i * (each + gap), 60, each, height - 120, id=f"c{i}", showBoundary=0)
        for i in range(columns)
    ]
    first = [
        Frame(left, height - 250, width - 2 * left, 190, id="top"),
        *(Frame(left + i * (each + gap), 60, each, height - 320) for i in range(columns)),
    ]

    def edges(canvas, document):
        canvas.setFont("Helvetica", 8)
        canvas.drawString(left, height - 36, "Journal of Made-up Trials 2024;12:101-109")
        canvas.drawRightString(width - left, 34, f"{document.page} of 3")

    document.addPageTemplates(
        [
            PageTemplate("first", first, onPage=edges),
            PageTemplate("rest", body, onPage=edges),
            PageTemplate("bare", body),
        ]
    )
    table = Table([[Paragraph(c, SMALL) for c in row] for row in rows], colWidths=[each / 4] * 4)
    lines = [("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black)]
    lines += [("LINEBELOW", (0, i), (-1, i), 0.5, colors.black) for i in (0, len(rows) - 1)]
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), *(lines if ruled else [])]))
    story = [
        NextPageTemplate("rest"),
        Paragraph(title, NAME),
        Paragraph("Ada Example, Ben Sample and Cora Test", SMALL),
        *([Paragraph(f"https://doi.org/{doi}", SMALL)] if doi else []),
        Paragraph("Abstract", HEAD),
        Paragraph(
            "People who work at night find it hard to stop smoking. In this trial of 412 shift "
            "workers, evening text messages raised the share who had stopped at 6 months from 22% "
            "to 31%.",
            BODY,
        ),
        FrameBreak(),
        Paragraph("Introduction", HEAD),
        *(Paragraph(FILLER, BODY) for _ in range(3)),
        Paragraph("Methods", HEAD),
        *(Paragraph(p, BODY) for p in METHODS),
        Paragraph("Results", HEAD),
        *(Paragraph(p, BODY) for p in results),
        Paragraph("Table 1. People who had stopped smoking at each visit.", SMALL),
        table,
        Spacer(1, 10),
        Paragraph("Discussion", HEAD),
        *(Paragraph(FILLER, BODY) for _ in range(4)),
        Paragraph("References", HEAD),
        Paragraph("1. Example A. Night work and smoking. J Made-up Med 2020;1:1-9.", SMALL),
        Paragraph("2. Sample B. Text messages for health. Fict Trials 2021;2:4-8.", SMALL),
    ]
    if scanned:
        shot = io.BytesIO()
        Image.effect_noise((200, 280), 40).save(shot, "PNG")
        story += [NextPageTemplate("bare"), PageBreak(), Picture(shot, 200, 280)]
    document.build(story)
    return out.getvalue()


def pages(count, *, text=True, picture=False, password=None, cover=False):
    """Plain pages, for files that can't be read."""
    out = io.BytesIO()
    canvas = Canvas(
        out, pagesize=A4, encrypt=StandardEncryption(password, strength=128) if password else None
    )
    shot = ImageReader(Image.effect_noise((300, 420), 40)) if picture else None
    if cover:
        canvas.drawString(72, 700, "This copy was made by the library of a made-up university.")
        canvas.showPage()
    for n in range(count):
        if picture:
            canvas.drawImage(shot, 40, 60, 500, 700)
        if text:
            canvas.drawString(72, 700, f"This is page {n + 1} of a very plain document in a test.")
        canvas.showPage()
    canvas.save()
    return out.getvalue()
