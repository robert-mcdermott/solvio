"""Turn a structured article (JATS XML) into numbered passages and table rows.

Every paragraph, table row, table heading, table note and figure caption gets a number, in the
order in which the paper prints them. A model cites these numbers, and the paper view shows them.
"""

import re
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

# Raise this when the same article would give different passages. Stored text is then read again.
VERSION = 1
MAX_CHARACTERS = 2_000_000
MAX_CELLS = 60_000

RAISED = str.maketrans("0123456789+-=()n\u2212\u2013", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ⁻⁻")
LETTERS = str.maketrans("abcdefghijklmnoprstuvwxyz", "ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ")
SECTIONS = {
    "ack": "Acknowledgments",
    "glossary": "Abbreviations",
    "app": "Appendix",
    "notes": "Notes",
    "fn-group": "Notes",
}
# These hold other passages. Their own text, if any, is read around them.
BLOCKS = {
    "p",
    "sec",
    "list",
    "def-list",
    "disp-quote",
    "boxed-text",
    "table-wrap",
    "table-wrap-group",
    "array",
    "fig",
    "fig-group",
    "supplementary-material",
    "disp-formula",
    "disp-formula-group",
    "statement",
    "verse-group",
    "preformat",
    "speech",
    "fn-group",
    "app",
    "notes",
    "glossary",
    "ack",
    "media",
}
HELD = {"table-wrap", "fig", "list", "def-list", "p"}
# Reviews, translations and replies are separate documents. References are not the paper's text.
OMITTED = {
    "ref-list",
    "sub-article",
    "response",
    "bio",
    "permissions",
    "object-id",
    "graphic",
    "inline-graphic",
    "alt-text",
    "long-desc",
}


class NotReadable(ValueError):
    """The reply isn't an article that Solvio can read."""


def squeeze(text):
    return " ".join(text.replace("\0", "").split())


def raised(text):
    """Write 10<sup>5</sup> as 10⁵, because 105 is a different number. Keep a footnote's letter
    apart from the word before it."""
    if re.fullmatch(r"[a-z](?:[\s,]*[a-z]){0,4}", text) and text not in ("st", "nd", "rd", "th"):
        return text.translate(LETTERS)
    return text.translate(RAISED) if re.fullmatch(r"[0-9+\-=()n\u2212\u2013\s]+", text) else text


def formula(node):
    """MathML on one line. Fractions, roots and raised parts stay recognizable."""
    tag = node.tag.rsplit("}", 1)[-1]
    parts = [formula(child) + (child.tail or "").strip() for child in node]
    own = (node.text or "").strip()
    if tag == "mfrac" and len(parts) == 2:
        top, bottom = (p if len(p) < 2 or p.isalnum() else f"({p})" for p in parts)
        return f"{top}/{bottom}"
    if tag == "msqrt":
        return "√(" + "".join(parts) + ")"
    if tag in ("msup", "mover") and len(parts) == 2:
        up = raised(parts[1])
        return parts[0] + (up if up != parts[1] or tag == "mover" else "^" + parts[1])
    if tag == "msubsup" and len(parts) == 3:
        up = raised(parts[2])
        return parts[0] + parts[1] + (up if up != parts[2] else "^" + parts[2])
    if tag in ("annotation", "annotation-xml"):
        return ""
    if tag == "mtr":
        return " ".join(parts) + "; "
    if tag == "mo" and own in ("=", "+", "−", "-", "<", ">", "≤", "≥", "×", "~", "∼", "±"):
        return f" {own} "
    return own + "".join(parts)


def tex(node):
    text = "".join(node.itertext())
    if inner := re.search(r"\\begin\{document\}(.*?)\\end\{document\}", text, re.S):
        text = inner[1]
    return squeeze(text.replace("$", " "))


def equation(node):
    """One reading of a formula. Publishers often store the same one two or three times."""
    for child in node.iter():
        if child.tag.rsplit("}", 1)[-1] == "math":
            return squeeze(formula(child))
    if (found := node.find(".//tex-math")) is not None:
        return tex(found)
    words = squeeze("".join(node.itertext()))
    return words or "[formula shown as a picture]"


def cites(node):
    return node.tag == "xref" and node.get("ref-type") == "bibr"


class Line:
    """Words collected in printed order. Raised numbers and references can't run into others."""

    def __init__(self, *, cells=False):
        self.out = []
        self.cells = cells
        self.cited = None

    def add(self, element):
        tag = element.tag if isinstance(element.tag, str) else ""
        if tag in OMITTED or not tag:
            return
        if tag == "break":
            self.out.append("\n" if self.cells else " ")
        elif tag in ("inline-formula", "disp-formula") or tag.rsplit("}", 1)[-1] == "math":
            self.out.append(" " + equation(element) + " ")
        elif tag == "tex-math":
            self.out.append(" " + tex(element) + " ")
        elif tag == "alternatives":
            readable = [c for c in element if c.tag not in ("graphic", "inline-graphic")]
            for child in readable[:1]:
                self.add(child)
        elif tag == "sup":
            text = squeeze("".join(element.itertext()))
            if re.fullmatch(r"[\d\s,;–\-\u2212\[\]()]+", text) and any(map(cites, element.iter())):
                self.reference(text.strip("[]() "))
            else:
                self.out.append(raised(text))
        elif cites(element):
            self.reference(squeeze("".join(element.itertext())))
        elif tag == "xref" and element.get("ref-type") in ("table-fn", "fn"):
            mark = squeeze("".join(element.itertext()))
            after = "".join(self.out[-2:])[-1:].isdigit() and mark[:1].isdigit()
            self.out.append((" " if after else "") + raised(mark))
        elif self.cells and tag in ("p", "list-item"):
            self.out.append("\n")
            self.walk(element)
            self.out.append("\n")
        else:
            self.walk(element)

    def reference(self, text):
        """Mark a bare reference number, or "in 40%12" would read as another value."""
        before = "".join(self.out[-12:])
        inside = any(before.rfind(a) > before.rfind(b) for a, b in ("[]", "()"))
        bare = re.fullmatch(r"[\d\s,;–\-\u2212]+", text) and not inside
        # Some files have nothing between two references, and "(1" and "2)" isn't 12.
        next_one = self.cited is not None and not "".join(self.out[self.cited :]).strip()
        self.out.append(f" [{text}]" if bare else ", " * (next_one and text[:1].isdigit()) + text)
        self.cited = len(self.out)

    def walk(self, parent):
        # A line break in the file is a space. Only elements start a new line.
        self.out.append((parent.text or "").replace("\n", " "))
        for child in parent:
            self.add(child)
            self.out.append((child.tail or "").replace("\n", " "))

    def take(self):
        text = "".join(self.out)
        self.out.clear()
        self.cited = None
        if self.cells:
            return "\n".join(filter(None, map(squeeze, text.split("\n"))))
        return squeeze(text)


def inline(node, *, cells=False):
    """The words of an element on one line."""
    if node is None:
        return ""
    line = Line(cells=cells)
    line.walk(node)
    return line.take()


def span(cell, name):
    value = cell.get(name) or "1"
    return min(int(value), 1000) if re.fullmatch(r"[1-9][0-9]{0,3}", value) else 1


class Reader:
    def __init__(self):
        self.blocks = []
        self.number = 0
        self.size = 0
        self.cells = 0
        self.done = set()

    def next(self, text=""):
        self.number += 1
        self.size += len(text)
        if self.size > MAX_CHARACTERS:
            raise NotReadable("The article is too long.")
        return self.number

    def heading(self, text, depth):
        if text:
            self.blocks.append({"k": "h", "t": text, "d": min(depth, 4)})

    def passage(self, text, **more):
        # A lone mark between two blocks, such as a full stop after a formula, isn't a passage.
        if re.search(r"\w", text):
            self.blocks.append({"k": "p", "n": self.next(text), "t": text, **more})

    def flow(self, node, depth):
        """Read an element in printed order, with a passage for each stretch of text."""
        line = Line()
        line.out.append(node.text or "")
        for child in node:
            tag = child.tag if isinstance(child.tag, str) else ""
            # A formula in the middle of a sentence belongs to it.
            apart = tag in BLOCKS and not (node.tag == "p" and tag == "disp-formula")
            if apart or (tag and any(e.tag in HELD for e in child.iter())):
                self.passage(line.take())
                (self.block if apart else self.flow)(child, depth)
            elif tag not in ("label", "title", "caption"):
                line.add(child)
            line.out.append(child.tail or "")
        self.passage(line.take())

    def block(self, node, depth):
        tag = node.tag
        if id(node) in self.done:
            return
        self.done.add(id(node))
        if tag in ("table-wrap", "array"):
            self.table(node)
        elif tag == "fig":
            self.figure(node)
        elif tag == "media":
            pass
        elif tag == "supplementary-material":
            text = self.caption(node)
            if text:
                self.passage(text, file=True)
        elif tag in ("disp-formula", "disp-formula-group"):
            self.passage(" ".join(map(equation, node.iter("disp-formula"))), formula=True)
        elif tag == "list":
            for item in node.findall("list-item"):
                label = inline(item.find("label"))
                before = len(self.blocks)
                self.flow(item, depth)
                for made in self.blocks[before : before + 1]:
                    if made["k"] == "p":
                        made["item"] = label or "•"
        elif tag == "def-list":
            self.heading(first(node, "title"), depth)
            for item in node:
                if item.tag == "def-list":
                    self.block(item, depth)
                elif item.tag == "def-item":
                    meaning = " ".join(map(inline, item.findall("def")))
                    parts = filter(None, [first(item, "term"), meaning])
                    self.passage(": ".join(parts), item="•")
        elif tag == "preformat":
            self.passage(squeeze("".join(node.itertext())))
        elif tag == "p":
            self.flow(node, depth)
        else:
            self.section(node, depth)

    def caption(self, node):
        label = inline(node.find("label"))
        found = node.find(".//caption")
        parts = [] if found is None else [inline(part) for part in found]
        if found is not None and (found.text or "").strip():
            parts.insert(0, squeeze(found.text))
        text = " ".join(filter(None, parts))
        return " ".join(filter(None, [label.rstrip(".:") + "." if label else "", text]))

    def section(self, node, depth):
        name = first(node, "title") or first(node, "caption/title") or SECTIONS.get(node.tag, "")
        if name and node.tag == "sec":
            name = f"{first(node, 'label')} {name}".strip()
        self.heading(name, depth)
        if node.tag == "fn-group":
            for note in node.findall("fn"):
                self.flow(note, depth + 1)
            return
        if node.tag == "boxed-text" and (words := node.find("caption")) is not None:
            for part in words.findall("p"):
                self.block(part, depth + 1)
        self.flow(node, depth + 1)

    def figure(self, node):
        label = inline(node.find("label"))
        found = node.find("caption")
        text = " ".join(map(inline, found)) if found is not None else ""
        # A few publishers put the caption beside the figure instead of in its own element.
        inside = {id(e) for e in found.iter()} if found is not None else set()
        text += " " + " ".join(inline(p) for p in node.iter("p") if id(p) not in inside)
        if label or text.strip():
            self.blocks.append(
                {"k": "f", "n": self.next(text), "label": label.rstrip(".: "), "t": squeeze(text)}
            )

    def row(self, tr):
        cells = []
        for cell in tr:
            if cell.tag not in ("td", "th"):
                continue
            item = {"t": inline(cell, cells=True)}
            for name, key in (("colspan", "c"), ("rowspan", "r")):
                if (size := span(cell, name)) > 1:
                    item[key] = size
            if cell.tag == "th":
                item["h"] = 1
            cells.append(item)
        self.cells += len(cells)
        if self.cells > MAX_CELLS:
            raise NotReadable("The tables of this article are too large.")
        return cells

    def table(self, node):
        for inner in node.iter("table-wrap"):
            self.done.add(id(inner))
        label = inline(node.find("label"))
        found = node.find("caption")
        caption = " ".join(inline(part) for part in found) if found is not None else ""
        block = {
            "k": "t",
            "label": label.rstrip(".: "),
            "caption": squeeze(caption),
            "head": [],
            "rows": [],
            "notes": [],
        }
        heads, bodies = [], []
        for table in [node] if node.tag == "array" else node.iter("table"):
            top = [tr for part in table.findall("thead") for tr in part.iter("tr")]
            # A second table under the same title brings its own column names.
            (bodies if heads or bodies else heads).extend(map(self.row, top))
            above = set(map(id, top))
            bodies.extend(self.row(tr) for tr in table.iter("tr") if id(tr) not in above)
        block["n"] = self.next(label + caption)
        heads = [row for row in heads if any(c["t"] for c in row)]
        bodies = [row for row in bodies if any(c["t"] for c in row)]
        while bodies and len(heads) < 4 and names_columns(heads, bodies):
            heads.append(bodies.pop(0))
        block["head"] = heads
        for cells in bodies:
            if any(c["t"] for c in cells):
                block["rows"].append({"n": self.next("".join(c["t"] for c in cells)), "c": cells})
        for foot in node.iter("table-wrap-foot"):
            for note in self.footnotes(foot):
                if text := self.footnote(note):
                    block["notes"].append({"n": self.next(text), "t": text})
        if not block["rows"] and (
            node.find(".//graphic") is not None or node.find(".//inline-graphic") is not None
        ):
            block["picture"] = True
        self.blocks.append(block)

    def footnotes(self, node):
        """Notes marked one by one, and plain paragraphs between them."""
        inner = [e for e in node if e.tag in ("fn", "p", "fn-group", "attrib", "def-list")]
        for part in inner or [node]:
            if part.tag == "fn-group":
                yield from self.footnotes(part)
            else:
                yield part

    @staticmethod
    def footnote(note):
        label = note.find("label")
        words = " ".join(inline(p) for p in note.findall("p")) if note.tag == "fn" else inline(note)
        words = words or inline(note)
        mark = inline(label)
        return squeeze(f"{mark} {words}") if mark and not words.startswith(mark) else words


UNITS = {"mmhg", "min", "kcal", "mol", "mmol", "nmol", "pmol", "and", "ref"}


def names(cell):
    """Whether a table cell reads like a name, such as “4% cream (n=10)”, and not like a value."""
    words = re.findall(r"[^\W\d_]+", cell["t"])
    if not re.search(r"\d", cell["t"]):
        return bool(words)
    return any(len(word) > 2 and word.casefold() not in UNITS for word in words)


def width(cells):
    return sum(c.get("c", 1) for c in cells)


def names_columns(heads, bodies):
    """Whether the first row of the body names the columns. Some journals put a heading row there."""
    row = bodies[0]
    filled = [c for c in row if c["t"]]
    if len(filled) < 2 or len(bodies) < 2 or not all(map(names, filled)):
        return False
    if heads:
        # The corner is empty, or a heading above reaches into this row.
        reaches = any(
            c.get("r", 1) > len(heads) - i for i, cells in enumerate(heads) for c in cells
        )
        return not row[0]["t"] or reaches and width(row) < max(map(width, heads))
    # Without any heading, the rows below must hold values.
    below = [c for cells in bodies[1:] for c in cells[1:] if c["t"]]
    return bool(below) and sum(not names(c) for c in below) > len(below) / 2


def first(node, path):
    return inline(node.find(path))


def people(meta):
    names = []
    for person in meta.iterfind("contrib-group/contrib"):
        if person.get("contrib-type", "author") != "author":
            continue
        surname = first(person, ".//name/surname")
        given = first(person, ".//name/given-names")
        initials = "".join(word[0] for word in re.split(r"[\s-]+", given) if word)
        name = f"{surname} {initials}".strip() or first(person, "collab")
        if name:
            names.append(name)
    return ", ".join(names[:40]) + (" and others" if len(names) > 40 else "")


def license_name(meta):
    node = meta.find("permissions/license")
    if node is None:
        return ""
    links = [v for e in node.iter() for k, v in e.attrib.items() if k.endswith("href")]
    links += [e.text or "" for e in node.iter() if str(e.tag).endswith("license_ref")]
    text = " ".join(links) + " " + "".join(node.itertext())
    if found := re.search(
        r"creativecommons\.org/(?:licenses/(by(?:-nc)?(?:-nd|-sa)?)/(\d\.\d)|publicdomain/(zero))",
        text,
        re.I,
    ):
        return "CC0" if found[3] else f"CC {found[1].upper()} {found[2]}"
    if re.search(r"text mining", text, re.I):
        return "Available for text mining"
    return "See the license in PubMed Central"


def published(meta):
    years = [
        int(y.text)
        for y in meta.iterfind("pub-date/year")
        if re.fullmatch(r"(?:19|20)\d\d", (y.text or "").strip())
    ]
    return min(years) if years else None


def articles(raw):
    """The articles in one reply, by PMC ID. Each one is None if only its details are public."""
    try:
        root = fromstring(bytes(raw))
    except (ParseError, DefusedXmlException, RecursionError) as exc:
        raise NotReadable("The reply isn't readable.") from exc
    found = {}
    for article in [root] if root.tag == "article" else root.findall("article"):
        ids = {}
        for item in article.findall("front/article-meta/article-id"):
            ids.setdefault(item.get("pub-id-type"), (item.text or "").strip())
        uid = "PMC" + (ids.get("pmcid") or ids.get("pmc") or "").removeprefix("PMC")
        if not re.fullmatch(r"PMC[1-9][0-9]{0,10}", uid):
            continue
        if uid in found:
            raise NotReadable("The reply has the same article twice.")
        found[uid] = read(article, uid, ids)
    return found


def read(article, uid, ids):
    body = article.find("body")
    if body is None or not squeeze("".join(body.itertext())):
        return None
    meta = article.find("front/article-meta")
    reader = Reader()
    english = [
        a
        for a in meta.findall("trans-abstract")
        if a.get("{http://www.w3.org/XML/1998/namespace}lang", "").lower().startswith("en")
    ]
    for abstract in [*meta.findall("abstract"), *english]:
        kind = abstract.get("abstract-type") or ""
        if kind in ("graphical", "toc", "teaser", "video"):
            continue
        title = first(abstract, "title")
        reader.heading(title or ("Summary" if kind else "Abstract"), 1)
        reader.flow(abstract, 2)
    # Some articles have no sections, or start without one. That text isn't part of the abstract.
    # The heading goes if a section follows at once.
    reader.heading("Article", 1)
    reader.flow(body, 1)
    back = article.find("back")
    if back is not None:
        for part in back:
            if part.tag == "app-group":
                for app in part:
                    if app.tag in BLOCKS:
                        reader.block(app, 1)
            elif part.tag in BLOCKS:
                reader.block(part, 1)
    # Journals can keep the data statement among the article's details.
    for item in meta.iterfind("custom-meta-group/custom-meta"):
        name = first(item, "meta-name")
        if re.search(r"data availability", name, re.I):
            reader.heading("Data availability", 1)
            reader.passage(first(item, "meta-value"))
    # Author manuscripts keep every table and figure after the text.
    rest = [
        node
        for place in ("floats-group", "floats-wrap")
        for part in article.findall(place)
        for node in part
        if node.tag in BLOCKS and id(node) not in reader.done
    ]
    if rest:
        reader.heading("Tables and figures", 1)
        for node in rest:
            reader.block(node, 2)
    journal = first(article, "front/journal-meta/journal-title-group/journal-title") or first(
        article, "front/journal-meta/journal-title"
    )
    blocks = [
        b
        for i, b in enumerate(reader.blocks)
        # Leave out a heading with nothing under it.
        if b["k"] != "h" or any(under(reader.blocks, i))
    ]
    return {
        "version": VERSION,
        "pmcid": uid,
        "pmid": ids.get("pmid", ""),
        "doi": ids.get("doi", "").lower(),
        "title": first(meta, "title-group/article-title")[:500],
        "authors": people(meta),
        "journal": journal[:200],
        "year": published(meta),
        "license": license_name(meta),
        "manuscript": bool(ids.get("manuscript-id") or ids.get("manuscript")),
        "characters": reader.size,
        "passages": reader.number,
        "blocks": blocks,
    }


def under(blocks, index):
    depth = blocks[index]["d"]
    for block in blocks[index + 1 :]:
        if block["k"] == "h" and block["d"] <= depth:
            return
        if block["k"] != "h":
            yield True
            return
