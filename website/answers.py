"""Real answers to questions about made-up data, kept for the screenshots.

Export one from a local installation with

    uv run --locked website/answers.py CONVERSATION_ID NAME [TURN_ID ...]

Without turn IDs it saves the whole chat. The demo loads every file in website/answers. Nothing is
recalculated or reworded there.
"""

import base64
import gzip
import hashlib
import json
import os
import sys
from itertools import count
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "answers"
# Oldest first. The last one tops the list of recent chats.
ORDER = (
    "quit",
    "sleep",
    "repeated",
    "method",
    "cells",
    "genes",
    "trial",
    "counted",
    "noticed",
    "together",
    "lookup",
    "walking",
    "task",
    "curves",
)
# These chats belong to one project, so its study record lists them.
STUDY = ("quit", "sleep", "repeated")
# Chats of the person whose files the Files scenes show.
FILED = ("messages", "fatigue", "pain", "smoking", "suggested", "picture", "kidney")
# That person's files in website/files: the folder and description of each one.
FILES = {
    "trial.csv": ("", "Pain at the start and at week 12 by arm"),
    "demographics.csv": ("Baseline", "Age, sex and BMI at enrolment"),
    "labs.csv": ("Baseline", "CRP and hemoglobin at enrolment"),
    "nuclei.png": ("Microscopy", "Cells stained for nuclei and a marker"),
}
# A made-up paper of that person.
PAPER = "evening-messages.pdf"
# The open paper that a scene shows, and how many passages to keep around each cited one.
SHOWN = {"fatigue": ("PMC11485212", 3)}
# Files in the demo's library, from docs/examples.
LIBRARY = {
    "synthetic-air-quality.csv": "Ozone in parts per billion and temperature in °C at 16 stations",
    "synthetic-crp.csv": "CRP in mg/L by treatment arm, with age and BMI",
    "synthetic-imaging.csv": "Lesion diameters at three visits",
    "synthetic-lymphocytes.csv": "Blood counts on study days 0 to 56",
    "synthetic-spirometry.csv": "Lung function before and after three months",
}
TURN = (
    "question mode provider model reasoning tools plan review usage status stage answer sources"
    " searches notice"
).split()
RUN = "state note language program".split()


def part_of(article, notes, around):
    """The headings of an open paper and the passages near the cited ones. The rest stays out."""
    cited = {note["p"] for note in notes}
    near = set()
    for at, block in enumerate(article["blocks"]):
        inside = {row["n"] for part in ("rows", "notes") for row in block.get(part, [])}
        if cited & ({block.get("n")} | inside):
            near.update(range(at - around, at + around + 1))
    blocks = [b for at, b in enumerate(article["blocks"]) if b["k"] == "h" or at in near]
    return {**article, "blocks": blocks}


def shorten(turn):
    """Keep only short quotes of papers that aren't open."""
    entries = {e["source"]: e for e in (turn["plan"].get("reading") or {}).get("papers", [])}
    for n, source in enumerate(turn["sources"], 1):
        if source["kind"] != "PubMed" or entries.get(n, {}).get("state") == "whole":
            continue
        source["excerpt"] = source["excerpt"][:160].rsplit(" ", 1)[0] + " …"
        for note in entries.get(n, {}).get("notes", []):
            note["text"] = note["quote"]
    for search in turn["searches"]:
        search.pop("topicScreen", None)


def export(thread, name, *chosen):
    """Save a chat with its programs, printed output and figures. Server details stay out."""
    from solvio.code_runs import result
    from solvio.models import Conversation, LibraryVersion
    from solvio.papers import OpenArticle

    chat = Conversation.objects.get(pk=thread)
    turns = []
    FOLDER.mkdir(exist_ok=True)
    for turn in chat.turns.order_by("created"):
        if chosen and str(turn.pk) not in chosen:
            continue
        shown = (turn.plan.get("generated") or {}).get("run")
        runs = []
        for run in turn.code_runs.order_by("created"):
            reply, files = result(run), []
            for item in reply.files if reply and str(run.pk) == shown else []:
                if item.name.endswith(".png"):
                    (FOLDER / f"{name}-{item.name}").write_bytes(item.content())
                    files.append(item.name)
            runs.append(
                dict(
                    id=str(run.pk),
                    purpose=run.plan.get("purpose", ""),
                    **{field: getattr(run, field) for field in RUN},
                    reply=reply
                    and reply.model_dump(include={"exit", "reason", "seconds", "stdout", "stderr"}),
                    figures=files,
                )
            )
        saved = dict(id=str(turn.pk), **{field: getattr(turn, field) for field in TURN}, runs=runs)
        shorten(saved)
        turns.append(saved)
    kept = dict(title=chat.title, turns=turns)
    if name in SHOWN:
        uid, around = SHOWN[name]
        paper = OpenArticle.objects.get(pk=uid)
        assert paper.content["license"].startswith("CC BY 4"), paper.content["license"]
        notes = [
            note
            for turn in turns
            for entry in turn["plan"]["reading"]["papers"]
            if entry.get("pmcid") == uid
            for note in entry["notes"]
        ]
        kept["articles"] = {
            uid: dict(service=paper.service, content=part_of(paper.content, notes, around))
        }
    text = json.dumps(kept, indent=1, ensure_ascii=False)
    # The demo has its own copies of library files, so name each one instead of its version.
    for version in LibraryVersion.objects.select_related("file"):
        text = text.replace(str(version.pk), "{{" + version.file.name + "}}")
    (FOLDER / f"{name}.json").write_text(text + "\n")
    print("Saved", FOLDER / f"{name}.json", len(turns), "turns")


def seed(folder, name, owner, lab, project=None, versions=None):
    """Put a saved chat in the demo database. Give the version of each library file it names."""
    from django.utils import timezone

    from solvio.catalog import routes
    from solvio.code_runs import Output, Reply
    from solvio.models import CodeRun, Conversation, OpenArticle, Turn

    text = (folder / f"{name}.json").read_text()
    for file, version in (versions or {}).items():
        text = text.replace("{{" + file + "}}", version)
    chat = json.loads(text)
    now = timezone.now()
    for uid, paper in chat.get("articles", {}).items():
        OpenArticle.objects.update_or_create(pk=uid, defaults=dict(paper, fetched=now, used=now))
    thread = Conversation.objects.create(owner=owner, title=chat["title"], project=project)
    lanes = count()
    for saved in chat["turns"]:
        # Opening a chat selects the model that answered it, so the header has to match.
        route = next(k for k, r in routes().items() if r.model == saved["model"])
        turn = Turn.objects.create(
            thread=thread,
            id=saved["id"],
            route=route,
            # Turns that run at the same time each need a lane of their own.
            lane=next(lanes) if saved["status"] == "running" else 0,
            **{field: saved[field] for field in TURN},
        )
        for run in saved["runs"]:
            files = []
            for figure in run["figures"]:
                data = (folder / f"{name}-{figure}").read_bytes()
                files.append(
                    Output(
                        name=figure,
                        size=len(data),
                        sha256=hashlib.sha256(data).hexdigest(),
                        data=base64.b64encode(data).decode(),
                    )
                )
            reply = run["reply"] and Reply(
                request="0" * 64, run=run["id"], files=files, rejected=[], **run["reply"]
            )
            CodeRun.objects.create(
                id=run["id"],
                lab=lab,
                turn=turn,
                author=owner,
                plan=dict(files=[], seconds=600, purpose=run["purpose"]),
                finished=timezone.now() if reply else None,
                output=gzip.compress(reply.model_dump_json().encode()) if reply else b"",
                **{field: run[field] for field in RUN},
            )
    return thread


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    sys.path.insert(0, str(FOLDER.parent.parent))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "solvio.settings")
    import django

    django.setup()
    export(*sys.argv[1:])
