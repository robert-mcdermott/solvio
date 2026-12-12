"""Bounded project imports. No dereferencing links or loading attachments from a library export."""

import hashlib
import re
from urllib.parse import quote

from pydantic import BaseModel, Field, ValidationError

from .sources import record


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def fingerprint(source):
    doi = source["doi"].strip().casefold()
    if doi:
        return digest("doi:" + doi)
    if source["kind"] == "Zotero":
        return digest("citation:" + source["title"].casefold() + "|" + source["authors"].casefold())
    return digest(source["key"])


def document(name, text):
    if not text.strip() or "\0" in name + text:
        raise ValueError("Choose a nonempty public text file or PDF.")
    return {
        "kind": "Project file",
        "key": "File-" + digest(text)[:20],
        "url": "",
        "title": name,
        "excerpt": text,
        "detail": f"{len(text):,} characters · User supplied",
        "authors": "",
        "doi": "",
        "type": "Document excerpt",
    }


class Author(BaseModel):
    given: str = ""
    family: str = ""
    literal: str = ""

    def name(self):
        return self.literal or f"{self.given} {self.family}".strip()


class Citation(BaseModel):
    title: str
    author: list[Author] = Field(default_factory=list)
    journal: str = Field(default="", alias="container-title")
    issued: dict = Field(default_factory=dict)
    abstract: str = ""
    doi: str = Field(default="", alias="DOI")
    type: str = "Reference"

    def source(self):
        dates = self.issued.get("date-parts")
        year = ""
        if isinstance(dates, list) and dates and isinstance(dates[0], list) and dates[0]:
            year = str(dates[0][0])
            if not re.fullmatch(r"\d{4}", year):
                year = ""
        doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", self.doi.strip(), flags=re.I)
        if len(doi) > 160 or not re.fullmatch(r"10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+", doi):
            doi = ""
        result = record(
            "Zotero",
            "",
            "https://doi.org/" + quote(doi, safe="/") if doi else "",
            self.title,
            self.abstract,
            " · ".join(filter(None, [self.journal, year])),
            ", ".join(a.name() for a in self.author if a.name()),
            doi,
            self.type,
        )
        if not result["title"]:
            raise ValueError("Every reference needs a title.")
        result["key"] = "Zotero-" + fingerprint(result)[:20]
        return result


def zotero(items):
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise ValueError("Choose a Zotero CSL JSON export with 1–100 items.")
    try:
        return [Citation.model_validate(item).source() for item in items]
    except ValidationError as exc:
        raise ValueError(
            "Check the CSL JSON file. Each item needs a title and valid metadata."
        ) from exc
