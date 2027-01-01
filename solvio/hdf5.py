"""Read single tables of an HDF5 file from any place that gives bytes by their position.

A single-cell file can have many gigabytes, and what is known about its donors takes a few megabytes
of them. This reads only those parts, also from a file that is still on another server. It knows the
layout that h5py writes by default, with plain or gzip-packed columns of numbers and texts. Anything
else is refused, so a value is never guessed.
"""

import zlib
from array import array
from functools import cached_property

SIGNATURE = b"\x89HDF\r\n\x1a\n"
NOWHERE = 2**64 - 1
MAX_CELLS = 30_000_000
MAX_TEXT = 1 << 20
MAX_PART = 64 << 20
MAX_NODES = 100_000
CODES = {(1, True): "b", (1, False): "B", (2, True): "h", (2, False): "H"}
CODES |= {(4, True): "i", (4, False): "I", (8, True): "q", (8, False): "Q"}


class Unknown(ValueError):
    """The file uses something that isn't read here, or is damaged."""


def whole(data, at=0, size=8):
    if at < 0 or at + size > len(data):
        raise Unknown("Cut short")
    return int.from_bytes(data[at : at + size], "little")


class File:
    """An HDF5 file. read gets a position and a length and returns that many bytes."""

    def __init__(self, read):
        self.fetch = read
        self.nodes = 0
        self.heaps = {}
        top = self.read(0, 96)
        if top[:8] != SIGNATURE:
            raise Unknown("Not an HDF5 file")
        version = top[8]
        if version < 2:
            if top[13] != 8 or top[14] != 8:
                raise Unknown("Short addresses")
            base, root = whole(top, 24 + 4 * version), whole(top, 64 + 4 * version)
        elif version < 4:
            if top[9] != 8 or top[10] != 8:
                raise Unknown("Short addresses")
            base, root = whole(top, 12), whole(top, 36)
        else:
            raise Unknown("Newer format")
        if base:
            raise Unknown("Moved")
        self.root = Node(self, root)

    def read(self, at, size):
        if size > MAX_PART:
            raise Unknown("Too large")
        data = self.fetch(at, size)
        if len(data) != size:
            raise Unknown("Cut short")
        return data

    def count(self):
        """Damaged files can refer to themselves, so everything ends after a while."""
        self.nodes += 1
        if self.nodes > MAX_NODES:
            raise Unknown("Too many parts")

    def text(self, heap, index):
        """A text of any length, from the place where such texts are kept together."""
        if not index:
            return ""
        if heap not in self.heaps:
            top = self.read(heap, 16)
            if top[:4] != b"GCOL":
                raise Unknown("No texts")
            data, at, found = self.read(heap, whole(top, 8)), 16, {}
            while at + 16 <= len(data) and (number := whole(data, at, 2)):
                size = whole(data, at + 8)
                found[number] = data[at + 16 : at + 16 + size]
                at += 16 + (size + 7) // 8 * 8
            self.heaps[heap] = found
        if index not in self.heaps[heap]:
            raise Unknown("Missing text")
        return self.heaps[heap][index].decode("utf-8", "replace")


class Node:
    """A group or a table of numbers or texts."""

    def __init__(self, file, address):
        self.file, self.address = file, address

    @cached_property
    def messages(self):
        """What the header says, as (kind, contents)."""
        file, found = self.file, []
        top = file.read(self.address, 16)
        if top[:4] == b"OHDR":
            flags, at = top[5], 6 + 16 * bool(top[5] & 0x20) + 4 * bool(top[5] & 0x10)
            wide = 1 << (flags & 3)
            size = whole(file.read(self.address + at, wide), 0, wide)
            parts = [(self.address + at + wide, size)]
            own, extra = 4, 2 * bool(flags & 4)
        elif top[0] == 1:
            parts, own, extra = [(self.address + 16, whole(top, 8, 4))], 8, 0
        else:
            raise Unknown("No header")
        while parts:
            file.count()
            start, size = parts.pop(0)
            data, at = file.read(start, size), 0
            while at + own + extra <= len(data):
                kind = whole(data, at, 2 if own == 8 else 1)
                length = whole(data, at + (2 if own == 8 else 1), 2)
                at += own + extra
                body = data[at : at + length]
                at += length
                if kind == 0x10:
                    where, size = whole(body), whole(body, 8)
                    parts.append((where, size) if own == 8 else (where + 4, size - 8))
                elif kind:
                    found.append((kind, body))
        return found

    def message(self, kind):
        return next((body for k, body in self.messages if k == kind), None)

    # Groups

    @cached_property
    def parts(self):
        """The members of a group by name, or None for a table."""
        file = self.file
        if table := self.message(0x11):
            top = file.read(whole(table, 8), 32)
            if top[:4] != b"HEAP":
                raise Unknown("No names")
            names = file.read(whole(top, 24), whole(top, 8))
            found = {}
            for leaf in self.leaves(whole(table)):
                head = file.read(leaf, 8)
                if head[:4] != b"SNOD":
                    raise Unknown("No members")
                n = whole(head, 6, 2)
                rows = file.read(leaf + 8, 40 * n)
                for at in range(0, 40 * n, 40):
                    start = whole(rows, at)
                    name = names[start : names.index(b"\0", start)].decode("utf-8", "replace")
                    found[name] = Node(file, whole(rows, at + 8))
            return found
        links = [body for k, body in self.messages if k == 6]
        info = self.message(2)
        if info and whole(info, 2 + 8 * bool(info[1] & 1)) != NOWHERE:
            raise Unknown("Many members")
        if links or info:
            return dict(filter(None, map(self.link, links)))
        return None

    def link(self, body):
        flags, at = body[1], 2
        if flags & 8:
            if body[at]:
                return None
            at += 1
        at += 8 * bool(flags & 4) + bool(flags & 16)
        wide = 1 << (flags & 3)
        size = whole(body, at, wide)
        at += wide
        return body[at : at + size].decode("utf-8", "replace"), Node(
            self.file, whole(body, at + size)
        )

    def leaves(self, address, width=8):
        """The addresses at the ends of a tree. Trees of chunks have wider keys, which come along."""
        file, waiting, found = self.file, [address], []
        while waiting:
            file.count()
            at = waiting.pop(0)
            if at == NOWHERE:
                continue
            head = file.read(at, 24)
            if head[:4] != b"TREE":
                raise Unknown("No tree")
            level, n = head[5], whole(head, 6, 2)
            rows = file.read(at + 24, n * (width + 8))
            for i in range(0, len(rows), width + 8):
                child = whole(rows, i + width)
                if level:
                    waiting.append(child)
                else:
                    found.append(child if width == 8 else (rows[i : i + width], child))
        return found

    def __getitem__(self, path):
        node = self
        for name in path.split("/"):
            node = (node.parts or {})[name]
        return node

    def __contains__(self, name):
        return name in (self.parts or {})

    # Tables

    @cached_property
    def shape(self):
        body = self.message(1)
        if not body:
            raise Unknown("No size")
        start = 8 if body[0] == 1 else 4
        return tuple(whole(body, start + 8 * i) for i in range(body[1]))

    @cached_property
    def type(self):
        """What the cells are: ("text", size), ("number", size, signed) or ("float", size)."""
        body = self.message(3)
        if not body:
            raise Unknown("No type")
        kind, size = body[0] & 15, whole(body, 4, 4)
        if kind == 8:
            # Named numbers, such as false and true. The type of the numbers follows.
            return "bool", size, False
        if kind == 9 and body[1] & 15 == 1:
            return "text", size, False
        if body[1] & 1:
            raise Unknown("Other byte order")
        if kind == 0:
            return "number", size, bool(body[1] & 8)
        if kind == 1 and size in (4, 8):
            return "float", size, True
        if kind == 3:
            return "letters", size, False
        raise Unknown("Other type")

    @cached_property
    def packing(self):
        """The steps that packed each chunk, the first one first."""
        body = self.message(11)
        if not body:
            return []
        found, at = [], 8 if body[0] == 1 else 2
        for _ in range(body[1]):
            step = whole(body, at, 2)
            named = body[0] == 1 or step >= 256
            name = whole(body, at + 2, 2) if named else 0
            values = whole(body, at + (6 if named else 4), 2)
            at += 8 if named else 6
            at += (name + 7) // 8 * 8 if body[0] == 1 else name
            at += 4 * values + (4 if body[0] == 1 and values % 2 else 0)
            if step not in (1, 2, 3):
                raise Unknown("Other packing")
            found.append(step)
        return found

    def opened(self, data, skipped):
        for i, step in reversed(list(enumerate(self.packing))):
            if skipped >> i & 1:
                continue
            if step == 1:
                reader = zlib.decompressobj()
                try:
                    data = reader.decompress(data, MAX_PART)
                except zlib.error:
                    raise Unknown("Damaged") from None
                if not reader.eof:
                    raise Unknown("Damaged")
            elif step == 2 and (size := self.type[1]) > 1:
                # Every first byte comes first, then every second byte and so on.
                n = len(data) // size
                mixed = bytearray(n * size)
                for b in range(size):
                    mixed[b::size] = data[b * n : (b + 1) * n]
                data = bytes(mixed)
            elif step == 3:
                data = data[:-4]
        return data

    @cached_property
    def data(self):
        """The bytes of a table with one column."""
        return self.bytes()

    def bytes(self, first=False):
        """All bytes of a column, or those of its first chunk."""
        file, size = self.file, self.type[1]
        n = self.shape[0] if self.shape else 1
        if len(self.shape) > 1 or n > MAX_CELLS:
            raise Unknown("Not a column")
        if n * size > 8 * MAX_CELLS:
            raise Unknown("Too large")
        body = self.message(8)
        if not body or body[0] != 3:
            raise Unknown("Newer layout")
        if body[1] == 0:
            return body[4 : 4 + n * size]
        if body[1] == 1:
            start = whole(body, 2)
            return bytes(n * size) if start == NOWHERE else file.read(start, n * size)
        rank, tree, length = body[2], whole(body, 3), whole(body, 11, 4)
        if rank != 2 or whole(body, 15, 4) != size:
            raise Unknown("Not a column")
        # Every row has its own chunk, unless a program left some out on purpose.
        chunks = {}
        for key, where in self.leaves(tree, 24):
            if (start := whole(key, 8)) < n:
                chunks[start] = (where, whole(key, 0, 4), whole(key, 4, 4))
        out = bytearray((min(n, length) if first else n) * size)
        for start, (where, packed, skipped) in sorted(chunks.items()):
            if first and start:
                break
            part = self.opened(file.read(where, packed), skipped)
            if len(part) != length * size:
                raise Unknown("Damaged")
            end = min(n, start + length)
            out[start * size : end * size] = part[: (end - start) * size]
        return bytes(out)

    def numbers(self, first=False):
        """A column of whole numbers, true and false, or decimal numbers."""
        kind, size, signed = self.type
        data = self.bytes(first=True) if first else self.data
        if kind == "float":
            return array("f" if size == 4 else "d", data)
        if kind not in ("number", "bool") or (size, signed) not in CODES:
            raise Unknown("Not numbers")
        return array(CODES[size, signed], data)

    def texts(self):
        """A column of texts. Only for short ones, such as the names of categories."""
        kind, size, _ = self.type
        data = self.data
        if len(data) > MAX_TEXT:
            raise Unknown("Too many texts")
        cells = [data[i : i + size] for i in range(0, len(data), size)]
        if kind == "letters":
            return [c.rstrip(b"\0").decode("utf-8", "replace") for c in cells]
        if kind != "text":
            raise Unknown("Not texts")
        return [self.file.text(whole(c, 4), whole(c, 12, 4)) for c in cells]
