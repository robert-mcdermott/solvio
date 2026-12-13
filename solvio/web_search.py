"""Parse search listings into discovery leads. Never request a result URL."""

import re
from hashlib import sha256
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from .sources import WEB, plain, record

DUCK = "DuckDuckGo"
SERPER = "Serper"

# Only ordinary HTTPS links with a DNS hostname are offered for manual inspection.
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def destination(link, service):
    if not isinstance(link, str) or len(link) > 4096:
        return None
    try:
        if service == DUCK:
            wrapped = urlsplit(link)
            if (
                wrapped.netloc in ("duckduckgo.com", "html.duckduckgo.com")
                and wrapped.path == "/l/"
            ):
                link = parse_qs(wrapped.query, max_num_fields=12).get("uddg", [""])[0]
        if (
            not link.startswith("https://")
            or len(link) > 512
            or not link.isascii()
            or re.search(r"""[\x00-\x20\x7f<>"'\\\[\]\x60]""", link)
        ):
            return None
        url = urlsplit(link)
        host = url.hostname
        if (
            not host
            or host != url.netloc.lower()
            or not HOST.fullmatch(host)
            or host.endswith((".localhost", ".local", ".internal", ".onion", ".home.arpa"))
            or (service == DUCK and (host == "duckduckgo.com" or host.endswith(".duckduckgo.com")))
        ):
            return None
        return url._replace(netloc=host, fragment="").geturl()
    except ValueError:
        return None


class Listings(HTMLParser):
    """Keep only the title and snippet anchors inside each organic result."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.field = None
        self.empty = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if "no-results" in classes or "result--no-result" in classes:
            self.empty = True
        if tag == "div" and "result" in classes:
            self.row = self.field = None
            if "result--ad" not in classes and "web-result" in classes:
                self.row = {"title": [], "snippet": []}
                self.rows.append(self.row)
        elif tag == "a" and self.row is not None:
            if "result__a" in classes:
                self.field = "title"
                self.row["link"] = attrs.get("href")
            elif "result__snippet" in classes:
                self.field = "snippet"

    def handle_data(self, data):
        if self.field:
            self.row[self.field].append(data)

    def handle_endtag(self, tag):
        if tag == "a":
            self.field = None


def duck_rows(raw):
    parser = Listings()
    parser.feed(raw.decode("utf-8"))
    parser.close()
    if not parser.rows and not parser.empty:
        # Challenges and unrecognized layouts must not be counted as zero hits.
        raise ValueError("No recognizable search results")
    return [
        {**row, "title": "".join(row["title"]), "snippet": "".join(row["snippet"])}
        for row in parser.rows
    ]


def listings(service, data, limit):
    rows = duck_rows(data) if service == DUCK else data["organic"]
    if not isinstance(rows, list):
        raise ValueError("Invalid result list")
    items = {}
    for row in rows[:30]:
        if not isinstance(row, dict):
            continue
        link = destination(row.get("link"), service)
        if not link or link in items:
            continue
        if not all(isinstance(row.get(k), str) and row[k].strip() for k in ("title", "snippet")):
            continue
        host = urlsplit(link).hostname
        key = "Web " + sha256(link.encode()).hexdigest()[:20]
        items[link] = record(
            WEB,
            key,
            link,
            row["title"],
            plain(row["snippet"], 700),
            host,
            category="Search snippet",
        )
        if len(items) == limit:
            break
    if rows and not items:
        raise ValueError("No usable web listings")
    # The provider returns a page of listings, not a total number of matches.
    return len(rows), list(items.values())
