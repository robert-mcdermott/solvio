"""Turn the placed words of a PDF into the same numbered passages as a structured article.

A PDF has no paragraphs or tables, only pieces of text at positions. Lines, paragraphs, headings
and table rows are worked out from those positions. Every passage keeps the places of its lines, so
that the page view can mark it. A table row whose cells can't be told apart safely is marked, and
the interface then asks the reader to check the value on the page.
"""

import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from itertools import pairwise
from statistics import median

from . import pdf_tables
from .article_text import MAX_CHARACTERS, raised, squeeze, under

# Raise this when the same file would give different passages. Stored text is then read again.
VERSION = 1
# A page with fewer letters than this is a picture of a page, or empty.
FEW = 40

MAJOR = (
    "abstract|summary|background|introduction|(?:materials?|patients|subjects|participants) and "
    "methods?|methods?(?: and materials?)?|methodology|study design|results?(?: and discussion)?|"
    "findings|discussion|conclusions?|concluding remarks|limitations|interpretation|"
    "acknowledge?ments?|funding|abbreviations|appendix|appendices|supporting information|"
    "supplementary (?:materials?|information|data)|additional information|data availability"
    "(?: statement)?|availability of data and materials?|author contributions?|authors[’'] "
    "contributions?|declarations?|ethics statement|ethics approval.*|competing interests?|"
    "conflicts? of interests?|consent for publication|references|figure legends?|key points|"
    "author summary|online methods|experimental procedures|statistical analys[ie]s"
)
MAJOR = re.compile(rf"(?:(?:\d+|[ivx]+)[.)]?\s+)?(?P<name>{MAJOR})\s*[.:]?", re.I)
REFERENCES = re.compile(
    r"(?:\d+[.)]?\s+)?(?:references(?: and notes)?|bibliography|literature cited|works cited|"
    r"reference list)\s*:?",
    re.I,
)
CAPTION = re.compile(
    r"(?P<label>(?:(?:supplementary|supplemental|extended data|appendix|additional)\s+)?"
    r"(?P<kind>table|fig(?:ure)?s?\.?|box|scheme)\s*(?:[A-Z]?\d+[A-Za-z]?|[IVX]+)\b)"
    r"\s*(?P<mark>[.:|–—-]+|(?-i:(?=\s*[A-Z(]))|$)\s*(?:[.:]\s+)?",
    re.I,
)
# Some journals print an address of its own under each table and figure.
OWN_LINK = re.compile(r"https?://doi\.org/\S+\s*")
DOI = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
ENDS = re.compile(r"[.?!:;]['\"”’)\]]*\s*(?:[⁰¹²³⁴⁵⁶⁷⁸⁹⁻, ]|\[[\d,–\- ]+\])*$")


class NotReadable(ValueError):
    """Why a PDF can't be used. The argument is a short key."""


@dataclass
class Piece:
    """Words on one line without a wide gap between them."""

    x0: float
    x1: float
    y: float
    size: float
    page: int
    font: int = 0
    turn: int = 0
    small: bool = False
    # Each part as [text, x0, x1, font]. A space belongs to the part after it.
    parts: list = field(default_factory=list)

    @property
    def text(self):
        return "".join(p[0] for p in self.parts).strip()

    @property
    def top(self):
        return self.y - self.size * 0.8

    @property
    def bottom(self):
        return self.y + self.size * 0.25

    def part(self, parts):
        """Some of the parts as a piece of their own."""
        fonts = Counter()
        for p in parts:
            fonts[p[3]] += len(p[0])
        font = fonts.most_common(1)[0][0]
        return replace(self, x0=parts[0][1], x1=parts[-1][2], parts=parts, font=font)


@dataclass
class Block:
    """Lines that belong together. A line is a list of pieces from left to right."""

    lines: list = field(default_factory=list)

    @property
    def pieces(self):
        return [p for line in self.lines for p in line]

    @property
    def x0(self):
        return min(p.x0 for p in self.pieces)

    @property
    def x1(self):
        return max(p.x1 for p in self.pieces)

    @property
    def size(self):
        return weighted(self.pieces, lambda p: p.size)

    @property
    def page(self):
        return self.lines[0][0].page

    @property
    def font(self):
        return weighted(self.pieces, lambda p: p.font)

    @property
    def text(self):
        return " ".join(p.text for p in self.pieces)


def weighted(pieces, value):
    """The value that most letters have."""
    count = Counter()
    for p in pieces:
        count[value(p)] += len(p.text)
    return count.most_common(1)[0][0]


# Lines


def clean(text):
    # Ligatures such as "ﬁ" are one character in many PDFs. Superscripts must stay as they are.
    text = re.sub("[ﬀ-ﬆ]", lambda m: unicodedata.normalize("NFKC", m[0]), text)
    return "".join(map(known, text))


# Common words with joined letters, to tell which letters an unnamed sign stands for.
JOINED = {
    "ff": "different difference differences effect effects effective affected offered off sufficient "
    "differ differed staff",
    "fi": "significant significantly first find findings specific identified defined confidence "
    "benefit benefits final field profile difficult modified classified",
    "fl": "influence influenced inflammation inflammatory flow reflect reflects conflict fluid flexible",
    "ffi": "difficult difficulties sufficient efficiency efficient coefficient coefficients office",
    "ffl": "affluent offline",
}


def named(texts):
    """What the unnamed signs of a file stand for, if they are joined letters in common words."""
    seen = defaultdict(Counter)
    for text in texts:
        for word in re.findall(r"[a-z]*[\ue000-\uf8ff][a-z]*", text.casefold()):
            sign = next(c for c in word if "\ue000" <= c <= "\uf8ff")
            for letters, common in JOINED.items():
                seen[sign][letters] += word.replace(sign, letters) in common.split()
    return {ord(s): c.most_common(1)[0][0] for s, c in seen.items() if any(c.values())}


# Formulas in many journals use a font whose brackets are stored as other letters.
FORMULA = str.maketrans("ðþ¼½\u0001", "()=[-")


def formula_fonts(raw):
    """The fonts that store brackets and equals signs as "ð", "þ" and "¼"."""
    count = defaultdict(Counter)
    for page in raw["pages"]:
        for item in page["items"]:
            count[item[6]].update(item[0])
    return {
        font
        for font, c in count.items()
        if c["ð"] + c["þ"] + c["¼"] > 0.08 * sum(n for sign, n in c.items() if not sign.isspace())
    }


def known(c):
    """A character that the file doesn't explain becomes "\ufffd", so that nobody takes it for a value."""
    kind = unicodedata.category(c)
    if c in "\t\n\r":
        return " "
    if c == "\xad" or kind[0] != "C":
        return c
    return "" if kind == "Cf" else "\ufffd"


def upright(page, turn):
    """The pieces of text that run in one direction, as if the page were turned to read them."""
    width, height = page["size"]
    for text, x, y, w, size, way, font in page["items"]:
        if way != turn:
            continue
        if turn == 1:
            x, y = y, width - x
        elif turn == 3:
            x, y = height - y, x
        elif turn == 2:
            x, y = width - x, height - y
        yield clean(text), x, y, w, size, font


def pieces_of(page, number, turn):
    found = []
    now = None
    gap_seen = False
    for text, x, y, w, size, font in upright(page, turn):
        if not text.strip():
            gap_seen = True
            continue
        if size <= 0:
            continue
        lead, tail = text[:1].isspace(), text[-1:].isspace()
        text = " ".join(text.split())
        if now:
            big = max(now.size, size)
            gap, rise = x - now.x1, now.y - y
            level = abs(rise) <= 0.12 * big
            near = -0.35 * big <= gap < 1.0 * big
            space = lead or gap_seen or gap > 0.17 * big
            little = size < 0.84 * now.size
            if near and (level or (little and abs(rise) < 0.75 * big)):
                if little and not level:
                    text = raised(text) if rise > 0 else text
                    space = space and gap > 0.17 * big
                elif now.small and size > now.size * 1.19:
                    now.size, now.small, now.font = size, False, font
                now.parts.append([(" " if space else "") + text, x, x + w, font])
                now.x1 = max(now.x1, x + w)
                gap_seen = tail
                continue
            first = now.text
            if near and len(first) <= 6 and size > now.size * 1.19 and 0 < y - now.y < 0.75 * big:
                # A line that starts with a raised mark, such as the letter of a footnote.
                now.parts = [
                    [raised(first), now.x0, now.x1, font],
                    [(" " if space else "") + text, x, x + w, font],
                ]
                now.y, now.size, now.font, now.x1 = y, size, font, x + w
                gap_seen = tail
                continue
        now = Piece(x, x + w, y, size, number, font, turn, parts=[[text, x, x + w, font]])
        found.append(now)
        gap_seen = tail
    for p in found:
        p.font = p.part(p.parts).font
    return found


def without_margins(pages):
    """Leave out running titles, page numbers and line numbers."""
    seen = defaultdict(set)

    def key(p):
        plain = re.sub(r"\d+|\b[ivxl]+\b", "#", p.text.casefold())
        return round(p.y / 6), re.sub(r"\W+", "", plain) or plain

    edges = []
    for number, (pieces, height) in enumerate(pages):
        ys = sorted({round(p.y) for p in pieces})
        low, high = (ys[0], ys[-1]) if ys else (0, 0)
        for p in pieces:
            edge = p.y < 0.1 * height or p.y > 0.9 * height or p.y <= low + 14 or p.y >= high - 14
            if edge:
                edges.append((number, p))
                y, plain = key(p)
                for near in (y - 1, y, y + 1):
                    seen[near, plain].add(number)
    drop = set()
    need = 2 if len(pages) < 6 else 3
    counts = []
    for number, p in edges:
        if CAPTION.match(p.text):
            continue
        if len(seen[key(p)]) >= need:
            drop.add((number, id(p)))
        elif re.fullmatch(r"(?:page\s*)?\d{1,4}(?:\s*(?:/|of)\s*\d{1,4})?", p.text.strip(), re.I):
            counts.append((number, p))
    drop |= {
        (number, id(p))
        for number, p in counts
        # A number in the last row of a table isn't the number of the page.
        if all(
            q is p or (number, id(q)) in drop or abs(q.y - p.y) > 0.3 * p.size or q.text.isdigit()
            for q in pages[number][0]
        )
    }
    result = []
    for number, (pieces, _) in enumerate(pages):
        kept = [p for p in pieces if (number, id(p)) not in drop]
        numbers = [p for p in kept if re.fullmatch(r"\d{1,4}", p.text)]
        if len(numbers) >= 12:
            left = min(p.x0 for p in kept if p not in numbers) if len(numbers) < len(kept) else 0
            margin = [p for p in numbers if p.x1 <= left + 2]
            values = [int(p.text) for p in margin]
            if len(margin) >= 12 and all(0 < b - a <= 5 for a, b in pairwise(values)):
                gone = set(map(id, margin))
                kept = [p for p in kept if id(p) not in gone]
        result.append(kept)
    return result


# Blocks


def follows(block, piece):
    """Whether a piece continues the last line of a block, or starts its next line."""
    line = block.lines[-1]
    last = line[-1]
    if piece.page != last.page or piece.turn != last.turn:
        return None
    size = max(last.size, piece.size)
    if abs(piece.y - last.y) <= 0.3 * size and piece.x0 >= last.x1 - 0.35 * size:
        return "same"
    alike = abs(piece.size - block.size) <= 0.12 * size
    pitch = piece.y - line[0].y
    if not alike or not 0.6 * size < pitch < 1.95 * size:
        return None
    if piece.x0 > block.x1 or piece.x1 < block.x0:
        return None
    if len(block.lines) > 1:
        before = median(b[0].y - a[0].y for a, b in pairwise(block.lines))
        if pitch > before * 1.3 + 0.5:
            return None
    return "next"


def new_paragraph(block, piece):
    """Whether the next line starts a paragraph: by its indent, its font or a short line before."""
    line = block.lines[-1]
    size = block.size
    if len({p.font for p in line}) == 1 and piece.font != line[0].font:
        whole = {part[3] for p in line for part in p.parts}
        if len(whole) == 1 and not whole & {part[3] for part in piece.parts}:
            return True
    if abs(piece.size - size) >= 0.3 and MAJOR.fullmatch(block.text):
        return True
    left = min(row[0].x0 for row in block.lines[1:]) if len(block.lines) > 1 else block.x0
    if len(block.lines) > 1 and piece.x0 > left + 0.7 * size and line[0].x0 < left + 0.4 * size:
        return True
    short = line[-1].x1 < block.x1 - 2.5 * size
    text = " ".join(p.text for p in line)
    return bool(short and ENDS.search(text) and re.match(r"[A-Z•\d]", piece.text))


def blocks_of(pieces):
    found = []
    for piece in pieces:
        if found:
            how = follows(found[-1], piece)
            if how == "same":
                found[-1].lines[-1].append(piece)
                continue
            if how == "next" and not new_paragraph(found[-1], piece):
                found[-1].lines.append([piece])
                continue
        found.append(Block([[piece]]))
    return found


# Words

PREFIXES = set(
    "anti chi co cross ex high inter long low meta mid multi near non post pre self semi short "
    "sub well".split()
)
ACCENTS = dict(zip("´`¨ˆ˜¸ˇ˚", "\u0301\u0300\u0308\u0302\u0303\u0327\u030c\u030a", strict=True))


def accented(text):
    """Letters and accents that the file draws one by one, such as "ı´" for "í"."""

    def compose(match):
        if match[2] == "˚" and match[1] not in "aAuU":
            return match[0]
        letter = {"ı": "i"}.get(match[1], match[1])
        whole = unicodedata.normalize("NFC", letter + ACCENTS[match[2]])
        return whole if len(whole) == 1 else match[0]

    # In a name such as "Grubi´c" the accent belongs to the last letter.
    text = re.sub(r"(?<=[a-z]i) ?´ ?c\b", "ć", text)
    return re.sub(r"([A-Za-zı]) ?([´`¨ˆ˜¸ˇ˚])(?!s\b)(?: (?=[a-zı]))?", compose, text)


def vocabulary(pieces):
    """The words of the paper that stand whole on one line."""
    count = Counter()
    for p in pieces:
        count.update(w.casefold() for w in re.findall(r"[^\W\d_]+(?:-[^\W_]+)*", p.text)[:-1])
    return count


def joiner(words):
    """A function that joins lines and repairs words that were split at the end of a line."""

    def join(lines):
        text = ""
        for line in lines:
            if not text:
                text = line
                continue
            if text.endswith("\xad"):
                text = text[:-1] + line
                continue
            # The end is enough, and a paragraph can be as long as the whole file.
            head = re.search(r"([^\W\d_]+(?:-[^\W\d_]+)*)-$", text[-150:])
            tail = re.match(r"[^\W\d_]+", line)
            if head and tail:
                whole = (head[1] + tail[0]).casefold()
                apart = f"{head[1]}-{tail[0]}".casefold()
                keep = words[apart] > words[whole] or not tail[0][0].islower()
                if not words[apart] and not words[whole] and len(tail[0]) > 2:
                    # "non-" and "smokers" are words of their own. "develop-" and "ment" aren't.
                    first = head[1].rsplit("-", 1)[-1].casefold()
                    second = tail[0].casefold()
                    keep |= words[second] > 0 and (words[first] > 0 or first in PREFIXES)
                text = (text if keep else text[:-1]) + line
            elif re.search(r"[\w)][-–/]$", text[-2:]) and re.match(r"[\w(]", line):
                text += line
            else:
                text += " " + line
        return squeeze(accented(text.replace("\xad", "")))

    return join


# The paper


def boxes(lines, sizes):
    """The places of some lines on their pages, turned back to how the page is stored."""
    found = []
    for line in lines:
        first = line[0]
        x0, x1 = min(p.x0 for p in line), max(p.x1 for p in line)
        y0, y1 = min(p.top for p in line), max(p.bottom for p in line)
        width, height = sizes[first.page]
        if first.turn == 1:
            x0, y0, x1, y1 = width - y1, x0, width - y0, x1
        elif first.turn == 3:
            x0, y0, x1, y1 = y0, height - x1, y1, height - x0
        elif first.turn == 2:
            x0, y0, x1, y1 = width - x1, height - y1, width - x0, height - y0
        found.append([first.page, round(x0), round(y0), round(x1), round(y1)])
    return found


def turned(lines, turn, size):
    """The lines of a page as they stand when the page is turned to read its text."""
    width, height = size
    for x0, y0, x1, y1 in lines:
        if turn == 1:
            yield y0, width - x1, y1, width - x0
        elif turn == 3:
            yield height - y1, x0, height - y0, x1
        elif turn == 2:
            yield width - x1, height - y1, width - x0, height - y0
        else:
            yield x0, y0, x1, y1


def marked(lines):
    """The notes below a table one by one, if each starts with a mark."""
    found = [[lines[0]]]
    for line in lines[1:]:
        text = " ".join(p.text for p in line)
        if re.match(r"[*†‡§¶‖#¹²³⁴⁵⁶⁷⁸⁹ᵃ-ᵛ]|https?://", text):
            found.append([line])
        else:
            found[-1].append(line)
    return found


class Paper:
    """Collects the passages of one file."""

    def __init__(self, raw):
        self.raw = raw
        if odd := formula_fonts(raw):
            for page in raw["pages"]:
                for item in page["items"]:
                    if item[6] in odd:
                        item[0] = item[0].translate(FORMULA)
        if signs := named(item[0] for page in raw["pages"] for item in page["items"]):
            for page in raw["pages"]:
                for item in page["items"]:
                    item[0] = item[0].translate(signs)
        self.sizes = {n: page["size"] for n, page in enumerate(raw["pages"], 1)}
        self.blocks, self.places = [], {}
        self.number = self.size = 0
        sheets = []
        for n, page in enumerate(raw["pages"], 1):
            count = Counter()
            for item in page["items"]:
                count[item[5]] += len(item[0])
            main = count.most_common(1)[0][0] if count else 0
            for turn in sorted(count, key=lambda t: t != main):
                if turn == main or count[turn] >= 200:
                    height = page["size"][turn % 2 == 0]
                    sheets.append((n, turn, pieces_of(page, n, turn), height))
        kept = without_margins([(pieces, height) for _, _, pieces, height in sheets])
        self.sheets = [
            (n, turn, pieces) for (n, turn, _, _), pieces in zip(sheets, kept, strict=True)
        ]
        pieces = [p for _, _, found in self.sheets for p in found]
        if not pieces:
            raise NotReadable("scan")
        self.body = weighted(pieces, lambda p: round(p.size * 2) / 2)
        self.font = weighted(
            [p for p in pieces if abs(p.size - self.body) <= 0.3] or pieces, lambda p: p.font
        )
        self.join = joiner(vocabulary(pieces))
        self.title = title_of(raw, self)

    # Adding passages

    def next(self, text, lines):
        self.number += 1
        self.size += len(text)
        if self.size > MAX_CHARACTERS:
            raise NotReadable("long")
        self.places[self.number] = boxes(lines, self.sizes)
        return self.number

    def heading(self, text, depth):
        self.blocks.append({"k": "h", "t": text[:300], "d": depth})

    def passage(self, lines):
        text = self.join([" ".join(p.text for p in line) for line in lines])
        if text:
            self.blocks.append({"k": "p", "n": self.next(text, lines), "t": text})

    # What a block is

    def kind(self, block):
        text = block.text
        if CAPTION.match(text) and (len(text) < 700 or not self.plain(block)):
            return "caption"
        if self.is_heading(block, text):
            return "heading"
        return "text"

    def plain(self, block):
        """Whether a block looks like the running text."""
        return abs(block.size - self.body) <= 0.04 * self.body + 0.05 and block.font == self.font

    def halves(self, caption, other):
        """Whether a caption that is set in two columns goes on in this block beside it."""
        size, first, beside = caption.size, caption.lines[0][0], other.lines[0][0]
        return (
            beside.x0 > caption.x1
            and abs(first.y - beside.y) <= 0.35 * size
            and abs(size - other.size) <= 0.2
            and caption.font == other.font
            and not self.plain(other)
            and -1 <= len(caption.lines) - len(other.lines) <= 2
            and self.kind(other) == "text"
            and (len(other.lines) > 2 or not ENDS.search(caption.text))
        )

    def is_heading(self, block, text):
        if len(block.lines) > 4 or len(text) > 180 or not re.search(r"[A-Za-z]{3}", text):
            return False
        if any(len(line) > 1 for line in block.lines) and not re.match(
            r"[\d.]+$", block.lines[0][0].text
        ):
            return False
        if MAJOR.fullmatch(text):
            return True
        if text.endswith((".", ",", ";")) and not re.match(r"\d", text):
            return False
        if block.size >= 1.08 * self.body:
            return True
        return (
            block.font != self.font
            and block.size >= 0.88 * self.body
            and 4 <= len(text) <= 120
            and (text[0].isupper() or text[0].isdigit())
            # The first line of a paragraph can have a font of its own.
            and not re.search(
                r"[a-z)]\. [A-Z]|\b(?:the|an?|and|or|of|in|to|for|with|by|on|from)$", text
            )
        )

    # Tables

    def frame(self, caption, blocks, lines):
        """Which of the next blocks belong to a table, where its rows end, and its notes."""
        page = caption.page
        turn = caption.pieces[0].turn
        y = caption.lines[0][0].y
        rest = [b for b in blocks if b.page == page and b.pieces[0].turn == turn]
        foot = max(line[-1].y + 3 * line[-1].size for b in rest for line in b.lines)
        stop = [
            b.lines[0][0].y
            for b in rest
            if b is not caption
            and b.lines[0][0].y > y
            and self.kind(b) == "caption"
            and b.x0 < caption.x1 + 200
            and b.x1 > caption.x0
        ]
        limit = min(*stop, foot) if stop else foot
        levels = [
            level
            for level in pdf_tables.joined(lines)
            if y - 2 < level[0] < limit
            and level[1][-1][1] > caption.x0
            and level[1][0][0] < max(caption.x1, caption.x0 + 60)
        ]
        wide = max(map(pdf_tables.covered, levels), default=0)
        full = [level for level in levels if pdf_tables.covered(level) >= 0.9 * wide]
        texts = [
            b
            for b in rest
            if self.plain(b) and len(b.lines) >= 2 and all(len(line) == 1 for line in b.lines)
        ]
        own = caption.size
        end, left, right = None, None, None
        if len(full) >= 2 and wide > 90:
            left, right = full[0][1][0][0], full[0][1][-1][1]
            end = full[0][0]
            for level in full[1:]:
                between = [
                    b
                    for b in texts
                    if end - 2 < b.lines[0][0].y < level[0]
                    and b.x0 < right
                    and b.x1 > left
                    and (
                        b.x1 - b.x0 > 0.8 * (right - left)
                        or b.size > 1.06 * own
                        and b.x1 - b.x0 > 150
                    )
                ]
                if between:
                    break
                end = level[0]
            if end == full[0][0]:
                end = None
        return end, left, right

    def table(self, index, blocks, lines, used):
        """Read the table whose title is blocks[index]. Marks the blocks that it used."""
        caption = blocks[index]
        first = caption.lines[0][0]
        same = [
            (i, b)
            for i, b in enumerate(blocks)
            if i not in used and b.page == caption.page and b.pieces[0].turn == first.turn
        ]
        end, left, right = self.frame(caption, blocks, lines)
        title, inside, after = [], [], []
        if end:
            for i, b in same:
                for line in b.lines:
                    for p in line:
                        if first.y - 1 <= p.y <= end + 1 and p.x1 > left - 6 and p.x0 < right + 6:
                            inside.append(p)
                            used.add(i)
            top = min(
                (
                    level[0]
                    for level in pdf_tables.joined(lines)
                    if first.y < level[0] <= end
                    and pdf_tables.covered(level) > 0.85 * (right - left)
                ),
                default=first.y,
            )
            over = [p for p in inside if p.y < top]
            title = pdf_tables.lines_of(over)
            inside = [p for p in inside if p.y >= top]
            heads = pdf_tables.above(title, inside)
            inside = [p for line in title[heads:] for p in line.pieces] + inside
            title = title[:heads]
            if not inside or len({round(p.y) for p in inside}) < 2:
                end = None
        if not end:
            used.add(index)
            title, inside = self.unframed(index, blocks, used)
            if not inside:
                return title, None, []
            left, right = min(p.x0 for p in inside), max(p.x1 for p in inside)
            end = max(p.y for p in inside)
        low = end
        for i, b in same:
            y = b.lines[0][0].y
            if i in used or not 0 < y - low < 3.2 * b.size or b.x0 > right or b.x1 < left:
                continue
            if self.kind(b) != "text" or self.plain(b) and not pdf_tables.MARKED.match(b.text):
                continue
            if b.size > 1.15 * first.size or b.x0 > left + 30:
                continue
            after.append(b)
            used.add(i)
            low = b.lines[-1][-1].y
        near = [
            r
            for r in lines
            if first.y < (r[1] + r[3]) / 2 <= end + 3 and r[2] > left - 6 and r[0] < right + 6
        ]
        grid = pdf_tables.build(inside, near, left, right) if inside else None
        return title, grid if grid else inside, after

    def unframed(self, index, blocks, used):
        """A table without printed lines: its title and the pieces of the blocks that follow it."""
        caption = blocks[index]
        follow = []
        for i in range(index + 1, len(blocks)):
            b = blocks[i]
            if i in used or b.page != caption.page or b.pieces[0].turn != caption.pieces[0].turn:
                break
            if b.lines[0][0].y < caption.lines[0][0].y or self.kind(b) == "caption":
                break
            many = any(len(line) > 1 for line in b.lines)
            if self.plain(b) and not many and (len(b.lines) > 2 or b.x1 - b.x0 > 250):
                break
            if self.kind(b) == "heading" and not many and b.size > self.body * 1.08:
                break
            follow.append((i, b))
        cells = [p for _, b in follow for p in b.pieces]
        right = max([p.x1 for p in cells] + [caption.x1])
        title = [caption.lines[0]]
        rest = caption.lines[1:]
        while rest and len(title[-1]) == len(rest[0]) == 1:
            word = rest[0][0].text.split()[0]
            room = right - title[-1][-1].x1
            if room > 0.5 * caption.size * (len(word) + 1) and ENDS.search(title[-1][-1].text):
                break
            title.append(rest.pop(0))
        cells = [p for line in rest for p in line] + cells
        rows = pdf_tables.lines_of(cells)
        cut = []
        while rows and len(rows[-1].pieces) == 1:
            cut.insert(0, rows.pop())
        while rows and cut:
            # The last cell can go on over several lines.
            piece, second = cut[0].pieces[0], rows[-1].pieces[-1]
            if cut[0].y - rows[-1].y > 1.45 * piece.size or abs(piece.x0 - second.x0) > 3:
                break
            rows.append(cut.pop(0))
        if len([r for r in rows if len(r.pieces) > 1]) < 2:
            title += rest
            return [pdf_tables.Line(line[0].y, line) for line in title], []
        last = rows[-1].y
        for i, b in follow:
            if b.lines[0][0].y <= last:
                used.add(i)
        return (
            [pdf_tables.Line(line[0].y, line) for line in title],
            [p for row in rows for p in row.pieces],
        )

    def cells(self, rows, columns):
        """Rows of cells with an empty cell wherever nothing is printed."""
        held = [0] * columns
        for row in rows:
            cells = []
            starts = {c.first: c for c in row}
            at = 0
            now = [h > 0 for h in held]
            held = [max(0, h - 1) for h in held]
            while at < columns:
                if cell := starts.get(at):
                    item = {"t": self.words(cell)}
                    if cell.last > cell.first:
                        item["c"] = cell.last - cell.first + 1
                    if cell.rows > 1:
                        item["r"] = cell.rows
                        for i in range(cell.first, cell.last + 1):
                            held[i] = cell.rows - 1
                    cells.append(item)
                    at = cell.last + 1
                    continue
                if not now[at]:
                    cells.append({"t": ""})
                at += 1
            yield cells

    def words(self, cell):
        lines = pdf_tables.lines_of(cell.pieces)
        return self.join([" ".join(p.text for p in line.pieces) for line in lines])

    def untitled(self, blocks, lines, used):
        """Tables whose title couldn't be read. All of their rows must be checked on the page."""
        levels = pdf_tables.joined(lines)
        for i, block in enumerate(blocks):
            if i in used or self.kind(block) != "text":
                continue
            left, right = block.x0, block.x1
            cells = sum(len(line) > 1 for line in block.lines)
            if cells < 2 or cells < 0.4 * len(block.lines) or right - left < 150:
                continue
            across = [
                level[0]
                for level in levels
                if pdf_tables.covered(level) > 0.8 * (right - left)
                and level[1][0][0] < left + 20
                and level[1][-1][1] > right - 20
            ]
            above = max((y for y in across if y < block.lines[-1][0].y), default=None)
            below = min((y for y in across if y > block.lines[-1][0].y), default=None)
            first = min((y for y in across if y > block.lines[0][0].y - 60), default=None)
            if above is None or below is None or first is None:
                continue
            inside = [
                (j, p)
                for j, b in enumerate(blocks)
                if j not in used and self.kind(b) == "text"
                for p in b.pieces
                if first < p.y < below and p.x1 > left - 6 and p.x0 < right + 6
            ]
            near = [r for r in lines if first - 2 < (r[1] + r[3]) / 2 < below + 2]
            grid = pdf_tables.build([p for _, p in inside], near, left, right)
            if grid and len(grid.rows) > 1:
                grid.rows = [(cells, False) for cells, _ in grid.rows]
                used |= {j for j, _ in inside}
                yield i, grid

    def put_table(self, title, grid, notes):
        lines = [line.pieces for line in title]
        label, caption = "Table", "The title couldn’t be read"
        if title:
            text = self.join([" ".join(p.text for p in line) for line in lines])
            match = CAPTION.match(text)
            label, caption = squeeze(match["label"]), text[match.end() :]
        block = {"k": "t", "label": label, "caption": caption, "head": [], "rows": [], "notes": []}
        block["n"] = self.next(label + caption, lines)
        block["head"] = [cells for cells in self.cells(grid.heads, len(grid.columns))]
        below = []
        while len(grid.rows) > 1 and len(grid.rows[-1][0]) == 1:
            pieces = [p for cell in grid.rows[-1][0].values() for p in cell.pieces]
            text = " ".join(p.text for p in pieces)
            if len(text) < 70 and not pdf_tables.MARKED.match(text):
                break
            grid.rows.pop()
            below[:0] = [line.pieces for line in pdf_tables.lines_of(pieces)]
        notes = [Block(below), *notes] if below else notes
        rows = [sorted(cells.values(), key=lambda c: c.first) for cells, _ in grid.rows]
        for (cells, sure), row in zip(grid.rows, self.cells(rows, len(grid.columns)), strict=True):
            pieces = [
                line.pieces
                for line in pdf_tables.lines_of([p for c in cells.values() for p in c.pieces])
            ]
            item = {"n": self.next("".join(c["t"] for c in row), pieces), "c": row}
            if not sure:
                item["u"] = 1
            block["rows"].append(item)
        for note in notes:
            for lines in marked(note.lines):
                text = self.join([" ".join(p.text for p in line) for line in lines])
                if not OWN_LINK.fullmatch(text):
                    block["notes"].append({"n": self.next(text, lines), "t": text})
        self.blocks.append(block)

    # The order of the text

    def entries(self):
        """Headings, paragraphs, tables and captions in the order of the file."""
        found, aside = [], []
        references = False
        abstract = None
        for number, turn, pieces in self.sheets:
            lines = list(turned(self.raw["pages"][number - 1]["lines"], turn, self.sizes[number]))
            blocks = blocks_of(pieces)
            used = set()
            tables = {}
            for i, block in enumerate(blocks):
                if i in used or self.kind(block) != "caption":
                    continue
                if CAPTION.match(block.text)["kind"].casefold() == "table":
                    tables[i] = self.table(i, blocks, lines, used)
            for i, grid in self.untitled(blocks, lines, used):
                tables[i] = [], grid, []
            for i, block in enumerate(blocks[:-1]):
                # "FIGURE 1" on a line of its own, with the caption below it.
                after = blocks[i + 1]
                match = CAPTION.match(block.text)
                if (
                    i not in used
                    and i + 1 not in used
                    and match
                    and match.end() == len(block.text)
                    and 0 < after.lines[0][0].y - block.lines[-1][0].y < 3 * after.size
                    and after.x0 < block.x1
                    and not self.plain(after)
                ):
                    block.lines += after.lines
                    used.add(i + 1)
            for i, block in enumerate(blocks):
                if i in used or i in tables or self.kind(block) != "caption":
                    continue
                for j, other in enumerate(blocks):
                    if j not in used and j not in tables and self.halves(block, other):
                        block.lines += other.lines
                        used.add(j)
                        break
            for i, block in enumerate(blocks):
                if i in tables:
                    title, grid, notes = tables[i]
                    if isinstance(grid, pdf_tables.Grid):
                        found.append(("table", (title, grid, notes)))
                    else:
                        rows = [line.pieces for line in title + pdf_tables.lines_of(grid or [])]
                        found.append(("loose", rows))
                        found += [("float", b.lines) for b in notes]
                    continue
                if i in used:
                    continue
                kind, text = self.kind(block), block.text
                if kind == "caption":
                    found.append(("float", block.lines))
                    continue
                if kind == "heading":
                    if REFERENCES.fullmatch(text):
                        references = True
                        continue
                    if references and not MAJOR.fullmatch(text):
                        continue
                    references = False
                    if re.fullmatch(r"abstract|summary", text.strip(" .:"), re.I):
                        abstract = "next"
                    found.append(("heading", block))
                    continue
                if references:
                    continue
                if abstract == "next":
                    abstract = round(block.size, 1)
                small = block.size < 0.93 * self.body and round(block.size, 1) != abstract
                count = sum(c.isalpha() for c in text)
                if small:
                    # Words in a figure say little without it. Longer texts are notes or details.
                    if count >= 60:
                        aside.append((number, block))
                elif self.plain(block) or count >= 30 or number > 1 and count >= 12:
                    found.append(("text", block.lines))
        return found, aside

    def levels(self, entries):
        """How deep each style of heading is."""
        styles, major = {}, Counter()
        for kind, block in entries:
            if kind == "heading":
                style = round(block.size, 1), block.font
                styles.setdefault(style, len(styles))
                if MAJOR.fullmatch(block.text):
                    major[style] += 1
        if not styles:
            return {}
        top = major.most_common(1)[0][0] if major else max(styles)
        ranked = sorted(styles, key=lambda s: (-s[0], styles[s]))
        depth = {}
        now = 1
        for style in ranked:
            if style == top or style[0] > top[0]:
                depth[style] = 1
            else:
                now = min(4, now + 1)
                depth[style] = now
        return depth

    def read(self):
        entries, aside = self.entries()
        entries = [
            (kind, data)
            for kind, data in entries
            if kind != "heading" or bare(data.text) != bare(self.title)
        ]
        depth = self.levels(entries)
        flow, texts, titles = [], [], []
        for kind, data in entries:
            if kind == "text":
                data = list(data)
                before = self.start_of(data, texts, titles)
                if before is not None:
                    before.extend(data)
                    continue
                texts = [*texts[-24:], data]
            elif kind == "heading":
                titles.append(data)
            flow.append((kind, data))
        if not any(kind == "heading" for kind, _ in flow[:1]):
            self.heading("First page", 1)
        for kind, data in flow:
            if kind == "heading":
                text = self.join([" ".join(p.text for p in line) for line in data.lines])
                level = depth[round(data.size, 1), data.font]
                if found := re.match(r"(\d+(?:\.\d+)*)\.?\s+\D", text):
                    level = min(4, found[1].count(".") + 1)
                elif MAJOR.fullmatch(text) and level > 2:
                    level = 2
                self.heading(text, level)
            elif kind == "text":
                self.passage(data)
            elif kind == "table":
                self.put_table(*data)
            elif kind == "loose":
                self.loose(data)
            else:
                self.float(data)
        if aside:
            self.heading("Other text on the pages", 1)
            for _, block in aside:
                self.passage(block.lines)
        return self

    def start_of(self, data, texts, titles):
        """The paragraph that some lines continue. A box beside the text can stand in between."""
        for n, text in enumerate(reversed(texts)):
            headings = [b for b in titles if b.x0 < text[0][0].x1 and b.x1 > text[0][0].x0]
            if any(
                b.page > text[-1][0].page
                or b.page == text[-1][0].page
                and b.lines[0][0].y > text[-1][0].y
                for b in headings
            ):
                continue
            if n and (
                not data[0][0].text[:1].islower()
                or abs(text[-1][0].x0 - data[0][0].x0) > 3
                and text[-1][0].page == data[0][0].page
            ):
                continue
            if self.goes_on(text, data):
                return text
        return None

    def goes_on(self, before, after):
        """Whether a paragraph continues in the next column or on the next page."""
        last, first = before[-1], after[0]
        text = " ".join(p.text for p in last)
        if ENDS.search(text) or abs(first[0].size - last[0].size) > 0.6:
            return False
        if last[0].page == first[0].page and 0 < first[0].y - last[0].y < 4 * last[0].size:
            # Right below in the same column: there was a reason to start a new paragraph.
            return first[0].font == last[-1].font and first[0].text[:1].islower()
        return True

    def float(self, lines):
        text = self.join([" ".join(p.text for p in line) for line in lines])
        match = CAPTION.match(text)
        if not match or match["kind"].casefold() == "table":
            return self.passage(lines)
        label = squeeze(match["label"])
        text = re.sub(OWN_LINK.pattern + "$", "", text).rstrip()
        number = self.next(text, lines)
        self.blocks.append({"k": "f", "label": label, "n": number, "t": text[match.end() :]})

    def loose(self, rows):
        """A table whose columns couldn't be found. Every row must be checked on the page."""
        text = self.join([" ".join(p.text for p in rows[0])])
        match = CAPTION.match(text)
        block = {"k": "t", "label": squeeze(match["label"]), "caption": text[match.end() :]}
        block |= {"head": [], "rows": [], "notes": [], "n": self.next(text, rows[:1])}
        for row in rows[1:]:
            cells = [{"t": p.text} for p in row]
            number = self.next("".join(c["t"] for c in cells), [row])
            block["rows"].append({"n": number, "c": cells, "u": 1})
        self.blocks.append(block)


def bare(text):
    return re.sub(r"\W+", "", text).casefold()


def title_of(raw, paper):
    """The title from the file's own details if it is on the first page, or its largest words."""
    first = [p for n, _, pieces in paper.sheets if n == 1 for p in pieces]
    page = bare(" ".join(p.text for p in first))
    named = squeeze(raw.get("title", ""))
    if len(named.split()) >= 3 and bare(named)[:40] in page:
        return named
    large = [
        b
        for b in blocks_of(first)
        if b.size > 1.15 * paper.body and len(b.text.split()) >= 4 and len(b.text) < 400
    ]
    if not large:
        return ""
    best = max(large, key=lambda b: b.size)
    return paper.join([" ".join(p.text for p in line) for line in best.lines])


def doi_of(raw):
    """The paper's own DOI: from the file's details, or the first one on the first page."""
    if found := DOI.search(raw.get("doi", "")):
        return tidy(found[0])
    pages = [" ".join(item[0] for item in page["items"]) for page in raw["pages"][:2]]
    for text in pages:
        # A DOI can be broken over two pieces of text.
        found = [tidy(d) for d in DOI.findall(re.sub(r"(10\.\d{4,9}/)\s+", r"\1", text))]
        if found:
            return Counter(found).most_common(1)[0][0]
    return ""


def tidy(doi):
    doi = doi.rstrip(".,;:/")
    while doi.endswith(")") and doi.count(")") > doi.count("("):
        doi = doi[:-1].rstrip(".,;:/")
    return doi.casefold()


# What a database can't store: the empty character, and halves of characters.
UNSAFE = re.compile("[\x00\ud800-\udfff]")
# In the symbol font of TeX the empty character is the minus sign.
TEX_SYMBOLS = re.compile(r"CMSY|TeX.CM.Maths.Symbols", re.I)


def safe(raw):
    """Replace such characters. Leaving one out could turn -6 into 6."""
    for page in raw.get("pages", ()):
        for item in page["items"]:
            if "\0" in item[0] and TEX_SYMBOLS.search(raw["fonts"][item[6]]):
                item[0] = item[0].replace("\0", "\u2212")
            item[0] = UNSAFE.sub("\ufffd", item[0])
    return {k: UNSAFE.sub("", v) if isinstance(v, str) else v for k, v in raw.items()}


def read(raw):
    """The paper as numbered passages, from what the reader process found in the file."""
    if raw.get("error"):
        raise NotReadable(raw["error"])
    raw = safe(raw)
    letters = [sum(len(i[0]) for i in page["items"]) for page in raw["pages"]]
    empty = [n for n, count in enumerate(letters, 1) if count < FEW]
    if len(empty) > 0.5 * len(letters):
        raise NotReadable("scan")
    paper = Paper(raw).read()
    blocks = [
        b
        for i, b in enumerate(paper.blocks)
        # Leave out a heading with nothing under it.
        if b["k"] != "h" or any(under(paper.blocks, i))
    ]
    return {
        "version": VERSION,
        "pdf": True,
        "title": paper.title[:500],
        "doi": doi_of(raw)[:200],
        "pages": raw["count"],
        "read": len(raw["pages"]),
        "empty": empty,
        "characters": paper.size,
        "passages": paper.number,
        "blocks": blocks,
        "places": paper.places,
    }


def main():
    """Read the first program's result from standard input and write the paper as JSON.

    This is a process of its own too, so that an odd file can't slow down the worker.
    """
    try:
        found = read(json.load(sys.stdin))
    except NotReadable as exc:
        found = {"error": str(exc)}
    json.dump(found, sys.stdout)


if __name__ == "__main__":
    main()
