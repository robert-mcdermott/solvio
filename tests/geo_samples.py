"""Made-up GEO studies, and a stand-in for NCBI's file server that can fail on purpose."""

import gzip
import random
import re

import httpx

from solvio import geo_records as geo


def series(accession, samples, *, platform="GPL570", rows=(), kind="Expression profiling by array",
           facts=(), strategy="", molecule="total RNA", extra=(), organism="Homo sapiens"):  # fmt: skip
    """The text of a series matrix file. facts has one list of cells for each line."""

    def line(key, cells):
        return "\t".join([f"!Sample_{key}", *(f'"{c}"' for c in cells)])

    n = len(samples)
    head = [
        f'!Series_title\t"A made-up study called "{accession}""',
        f'!Series_geo_accession\t"{accession}"',
        '!Series_status\t"Public on Mar 05 2019"',
        '!Series_last_update_date\t"Jul 23 2020"',
        '!Series_pubmed_id\t"12345678"',
        '!Series_summary\t"Made-up people were measured."',
        f'!Series_type\t"{kind}"',
        *extra,
        "",
        line("title", [t for _, t in samples]),
        line("geo_accession", [s for s, _ in samples]),
        line("source_name_ch1", ["Airway cells"] * n),
        line("organism_ch1", [organism] * n),
        *(line("characteristics_ch1", cells) for cells in facts),
        line("molecule_ch1", [molecule] * n),
        line("platform_id", [platform] * n),
        *([line("library_strategy", [strategy] * n)] if strategy else []),
        line("data_row_count", [len(rows)] * n),
        "!series_matrix_table_begin",
        "\t".join(['"ID_REF"', *(f'"{s}"' for s, _ in samples)]),
        *("\t".join([f'"{r[0]}"', *map(str, r[1:])]) for r in rows),
        "!series_matrix_table_end",
        "",
    ]
    return "\n".join(head)


def people(n, start=1):
    return [(f"GSM90{i:04}", f"airway, person {i}") for i in range(start, start + n)]


def numbers(ids, n, seed=1):
    draw = random.Random(seed)
    return [[name, *(round(draw.gauss(8, 2), 6) for _ in range(n))] for name in ids]


ANNOT = "\n".join(
    [
        "^Annotation",
        "!platform_table_begin",
        "ID\tGene title\tGene symbol\tGene ID",
        "p1_at\tone\tTP53\t7157",
        "p2_at\ttwo\tEGFR///ERBB2\t1956///2064",
        "p3_at\tthree\t\t",
        "!platform_table_end",
        "",
    ]
)
HUMAN = "\n".join(
    [
        "GeneID\tSymbol\tDescription\tEnsemblGeneID",
        "7157\tTP53\ttumor protein p53\tENSG00000141510",
        "1956\tEGFR\tepidermal growth factor receptor\tENSG00000146648",
        "2064\tERBB2\terb-b2 receptor\tENSG00000141736",
        "",
    ]
)


class Sent(httpx.AsyncByteStream):
    """The contents of a response. The connection can break after some bytes."""

    def __init__(self, data, broken=False):
        self.data, self.broken = data, broken

    async def __aiter__(self):
        for start in range(0, len(self.data), 1000):
            yield self.data[start : start + 1000]
        if self.broken:
            raise httpx.ReadError("The connection broke")


class Server:
    """Answers like NCBI's file server. Requests are kept, so that a test can look at them."""

    def __init__(self, files=None):
        self.files, self.requests = {}, []
        self.cuts, self.down, self.changed = {}, False, "Sun, 04 Oct 2026 14:15:17 GMT"
        self.add(
            "https://ftp.ncbi.nlm.nih.gov/geo/platforms/GPLnnn/GPL570/annot/GPL570.annot.gz", ANNOT
        )
        self.add(geo.HUMAN_GENES, HUMAN)
        for url, content in (files or {}).items():
            self.add(url, content)

    def add(self, url, content):
        data = content.encode() if isinstance(content, str) else content
        self.files[url] = gzip.compress(data, mtime=0) if url.endswith(".gz") else data

    def study(self, accession, *texts, authors=None, counts=None):
        for text in texts:
            platform = re.search(r'platform_id\t"(GPL\d+)"', text)[1]
            name = accession + (f"-{platform}" if len(texts) > 1 else "") + "_series_matrix.txt.gz"
            self.add(geo.matrix_folder(accession) + name, text)
        for name, content in (authors or {}).items():
            self.add(geo.author_folder(accession) + name, content)
        if counts:
            self.add(geo.counts_file(accession), counts)

    def __call__(self, request):
        url = str(request.url)
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("Down")
        if url.endswith("/"):
            inside = [u for u in self.files if u.startswith(url)]
            if not inside:
                return httpx.Response(404)
            links = [
                f'<a href="{u[len(url) :]}">{u[len(url) :]}</a>   2026-10-04 10:15  '
                f"{max(1, len(self.files[u]) >> 10)}K"
                for u in inside
            ]
            page = "<pre>" + "\n".join(links) + "</pre>"
            return httpx.Response(200, stream=Sent(page.encode()))
        data = self.files.get(url)
        if data is None:
            return httpx.Response(404)
        headers = {"last-modified": self.changed, "content-length": str(len(data))}
        if request.method == "HEAD":
            return httpx.Response(200, headers=headers)
        start, status = 0, 200
        wanted = re.fullmatch(r"bytes=(\d+)-", request.headers.get("range", ""))
        if wanted and request.headers.get("if-range") == self.changed:
            start, status = int(wanted[1]), 206
            headers["content-range"] = f"bytes {start}-{len(data) - 1}/{len(data)}"
            headers["content-length"] = str(len(data) - start)
        # How many bytes arrive before the connection breaks, for each request. None is all of them.
        cut = self.cuts[url].pop(0) if self.cuts.get(url) else None
        rest = data[start:] if cut is None else data[start:][:cut]
        return httpx.Response(status, headers=headers, stream=Sent(rest, cut is not None))
