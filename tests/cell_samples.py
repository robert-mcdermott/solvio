"""A made-up collection of single cells, with a small file that anndata wrote."""

import base64
import json
import lzma

import httpx

from solvio import cellxgene

DATASET = "0a1b2c3d-0000-4000-8000-00000000000a"
OTHER = "0a1b2c3d-0000-4000-8000-00000000000b"
# 724 cells of 22 donors, and a few cells that name no donor.
PACKED = """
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
hPUEAKkafG2xxGf7AgAAAAAEWVo=
"""
FILE = lzma.decompress(base64.b64decode(PACKED))


def listed(key=DATASET, **more):
    """One dataset as the service lists it."""
    return {
        "dataset_id": key,
        "title": "Cells of the kidney (made up)",
        "collection_id": "c1",
        "collection_name": "A made-up atlas",
        "collection_doi": "10.1000/made.up",
        "collection_doi_label": "Doe et al. (2021) Made-up Journal",
        "published_at": "2022-03-04T00:00:00",
        "cell_count": 724,
        "donor_id": [f"A{n:02}" for n in range(1, 38)],
        "is_primary_data": [True],
        "disease": [{"label": "chronic kidney disease"}, {"label": "normal"}],
        "tissue": [{"label": "kidney"}],
        "assay": [{"label": "10x 3' v3"}],
        "organism": [{"label": "Homo sapiens"}],
        "sex": [{"label": "female"}],
        "development_stage": [{"label": "adult stage"}],
        "cell_type": [{"label": "podocyte"}, {"label": "T cell"}],
        "assets": [
            {"filetype": "H5AD", "filesize": len(FILE), "url": cellxgene.FILES + key + ".h5ad"}
        ],
        **more,
    }


class Cells:
    """Answers the requests for the list and for parts of a file."""

    def __init__(self, *datasets):
        self.datasets = list(datasets) or [listed()]
        self.collections = [{"collection_id": "c1", "description": "Kidneys of made-up people."}]
        self.files, self.requests, self.away, self.cuts = {}, [], False, []

    def __call__(self, request):
        self.requests.append(request)
        if self.away:
            return httpx.Response(503)
        url = str(request.url)
        if url.startswith(cellxgene.LIST):
            found = self.datasets if url.endswith("/datasets") else self.collections
            return httpx.Response(200, content=json.dumps(found).encode())
        data = self.files.get(url, FILE)
        first, last = 0, len(data) - 1
        if asked := request.headers.get("range"):
            first, _, end = asked.removeprefix("bytes=").partition("-")
            first, last = int(first), min(int(end or last), last)
        part = data[first : last + 1]
        head = {"etag": '"1"', "content-length": str(len(part))}
        if asked:
            head["content-range"] = f"bytes {first}-{last}/{len(data)}"
        if self.cuts and (cut := self.cuts.pop(0)) is not None:
            part = part[:cut]
        return httpx.Response(206 if asked else 200, headers=head, stream=Stream(part))


class Stream(httpx.AsyncByteStream):
    def __init__(self, data):
        self.data = data

    async def __aiter__(self):
        yield self.data
