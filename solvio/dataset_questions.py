"""The groups of a question about a saved public study: proposed, changed, confirmed and kept.

Nothing is stored before the question starts. The browser holds the rules that it shows and sends
them back. The server applies them to the samples table each time and compares the sizes that the
researcher saw, so what runs is what was confirmed.
"""

import asyncio
import hashlib
from uuid import UUID

from asgiref.sync import sync_to_async
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from pydantic import BaseModel, Field, ValidationError

from . import code_data, code_files, research_files
from . import dataset_groups as groups
from . import library_storage as storage
from .access import allowed, body, error, is_guest, limited, scope, workspace_transaction
from .accounting import record_calls
from .audit import record
from .budget import settle
from .catalog import routes
from .labs import permits, reserve_request
from .meter import collect_calls
from .models import CodeInput, LibraryVersion, PublicDataset
from .providers import ProviderError

SECONDS = 150
CHANGED = "The samples or their groups changed. Look at them again."
SEVERAL = (
    "These files hold more than one set of samples. Solvio can propose groups for one study, or one "
    "platform of it, at a time."
)
MOVED = "Your earlier moves don’t fit the new rules. Check the groups again."


class Confirmed(BaseModel):
    """The groups that the researcher saw and approved."""

    model_config = {"extra": "forbid"}
    # The version of the samples table that they come from.
    samples: UUID
    rules: groups.Rules
    # The number of samples in each group, as it was on the screen.
    sizes: list[int] = Field(min_length=1, max_length=groups.MOST_GROUPS)
    # The table of the study that the question didn't name and the card added.
    add: list[UUID] = Field(default_factory=list, max_length=2)


class Ask(BaseModel):
    model_config = {"extra": "forbid"}
    question: str = Field(min_length=1, max_length=6000)
    files: list[UUID] = Field(min_length=1, max_length=5)
    route: str = ""
    modelVersion: str = Field(default="", pattern=r"^([a-f0-9]{64})?$")
    reasoning: str = "default"
    # The rules on the screen, with what the researcher moved. Without a comment they are only applied.
    rules: groups.Rules | None = None
    comment: str = Field(default="", max_length=1000)


def of_study(version):
    """What is kept about a table that was saved from GEO, or None for any other file."""
    origin = (version and version.origin) or {}
    return origin if origin.get("kind") == "dataset" else None


def tables(request, lab, ids):
    """The samples and the values of the study behind these files, as {"samples": …, "values": …}.

    If only one of the two was named, the other one beside it is used too. None if no file is from a
    study, and an empty answer if the files are from several.
    """
    reachable = research_files.accessible(request, lab)
    query = LibraryVersion.objects.select_related("file").filter(file__in=reachable)
    here = [v for v in query.filter(pk__in=ids) if of_study(v)]
    if not here:
        return None
    same = {(of_study(v)["accession"], of_study(v).get("platform")) for v in here}
    found = {of_study(v)["table"]: v for v in here}
    if len(same) > 1 or len(found) < len(here):
        return {}
    first = here[0]
    if len(found) == 1:
        place = {k: getattr(first.file, k) for k in ("owner", "project", "lab", "folder")}
        beside = query.filter(file__in=reachable.filter(**place)).order_by("file", "-number")
        newest = {}
        for version in beside:
            newest.setdefault(version.file_id, version)
        for version in newest.values():
            origin = of_study(version)
            if origin and (origin["accession"], origin.get("platform")) in same:
                found.setdefault(origin["table"], version)
    return found


def about(accession):
    """The summary and the design, if the record is still here. A saved table has neither."""
    stored = PublicDataset.objects.filter(pk=accession).exclude(content=None).first()
    content = stored.content if stored else {}
    return {k: content.get(k) or "" for k in ("summary", "design")}


def shown(samples, values, card, asked):
    """The groups as the approval card shows them."""
    given = {str(i) for i in asked}
    return dict(
        card,
        samples=str(samples.pk),
        scale=groups.scale(of_study(values) or {}) if values else "",
        # A table of the same study that the question didn't name.
        add=[
            {"name": v.file.name, "size": v.size, "version": str(v.pk)}
            for v in (samples, values)
            if v and str(v.pk) not in given
        ],
    )


@sync_to_async
@transaction.atomic
@workspace_transaction
def opened(request, data, route, holds):
    """Check access, and the budget if a model is asked. Returns the tables or a refusal."""
    lab = scope(request, lock=bool(route))
    if not allowed(request.user) or is_guest(request.user):
        return None, None, error("Sign in to choose the samples of a study.", 401)
    if route and not permits(lab, route, data.reasoning):
        return None, None, error("This model or reasoning level is disabled for the lab.", 403)
    found = tables(request, lab, data.files)
    if found and route:
        origin = of_study(next(iter(found.values())))
        if denied := reserve_request(lab, route, holds=holds, stage=groups.STAGES[0]):
            return None, None, denied
        record(
            lab,
            request.user,
            "Groups of a study requested",
            route=route.id,
            reasoning=data.reasoning,
            study=origin["accession"],
        )
        return found, about(origin["accession"]), None
    return found, {}, None


@sync_to_async
@transaction.atomic
@workspace_transaction
def closed(request, route, calls, holds, level):
    """Record what the model calls used. Says whether this model may still be used."""
    lab = scope(request, lock=True)
    if lab and calls:
        record_calls(lab.pk, route, calls)
        settle(lab.pk, calls, holds)
    return permits(lab, route, level)


def answer(kind, why="", card=None, calls=()):
    return JsonResponse(
        {"kind": kind, "why": why, "groups": card, "usage": list(calls)},
        headers={"Cache-Control": "no-store"},
    )


@require_POST
async def ask(request):
    """Propose groups for a question, or apply what the researcher changed on the card."""
    try:
        data = Ask.model_validate(body(request))
    except ValidationError:
        return error("Check the question and files.")
    comment, applying = data.comment.strip(), bool(data.rules) and not data.comment.strip()
    if await sync_to_async(limited)(request, "dataset-groups", 60 if applying else 20):
        return error("Wait a minute before changing the groups again.", 429)
    route = None if applying else routes().get(data.route)
    if not applying and (
        not route or route.fingerprint != data.modelVersion or not route.accepts(data.reasoning)
    ):
        return error("The selected model changed. Review the model settings.", 409)
    holds, calls = {}, []
    found, told, refused = await opened(request, data, route, holds)
    if refused:
        return refused
    if found is None:
        return answer("none")
    if not found:
        return answer("several", SEVERAL)
    allowed_still = True
    try:
        if not (samples := found.get("samples")):
            raise groups.Unclear(
                "The table with the samples of this study is no longer beside its values. Save the "
                "study again to bring it back."
            )
        study = await sync_to_async(groups.read)(
            await sync_to_async(storage.read)(samples), of_study(samples)
        )
        earlier = None
        if data.rules:
            earlier = await sync_to_async(groups.card)(study, data.rules)
        if applying:
            return answer(
                "groups" if len(data.rules.groups) > 1 else "samples",
                card=shown(samples, found.get("values"), earlier, data.files),
            )
        with collect_calls(calls):
            async with asyncio.timeout(SECONDS):
                kind, why, card = await groups.propose(
                    route,
                    study,
                    data.question.strip(),
                    about=told,
                    earlier=earlier,
                    comment=comment,
                    effort=data.reasoning,
                )
    except groups.Unclear as exc:
        return error(str(exc), 409) if applying else answer("unclear", str(exc))
    except storage.ERRORS:
        return error("The samples table could not be read. Try again.", 503)
    except (ProviderError, TimeoutError):
        return error("The model didn’t answer. Try again or choose another model.", 502)
    finally:
        if route:
            allowed_still = await closed(request, route, calls, holds, data.reasoning)
    if not allowed_still:
        return error("The model settings changed. Review them and try again.", 403)
    if card and data.rules and data.rules.moves:
        # A move stays as long as the same samples still belong together.
        kept = groups.moved(study, card, data.rules.moves)
        card = dict(kept or card, note="" if kept else MOVED)
    if card:
        card = shown(samples, found.get("values"), card, data.files)
    return answer(kind, why, card, calls)


# When the question starts


class Stale(ValueError):
    """The groups can't be used as they were confirmed. The message is for the researcher."""


def confirm(request, lab, plan, chosen, keep):
    """Add the confirmed groups to a plan as a small table. keep stores a file for a question."""
    file = next((f for f in plan["files"] if f.get("version") == str(chosen.samples)), None)
    versions = {
        str(v.pk): v
        for v in LibraryVersion.objects.select_related("file").filter(
            pk__in=[f["version"] for f in plan["files"] if f.get("version")],
            file__in=research_files.accessible(request, lab),
        )
    }
    samples = versions.get(str(chosen.samples))
    if not file or not samples or not (origin := of_study(samples)):
        raise Stale(CHANGED)
    item = CodeInput.objects.filter(pk=file["input"]).only("data").first()
    if not item or file.get("mounted"):
        raise Stale(CHANGED)
    try:
        study = groups.read(code_files.contents(item), origin)
        kinds, people = groups.apply(study, chosen.rules)
    except groups.Unclear as exc:
        raise Stale(CHANGED) from exc
    card = groups.described(study, chosen.rules, kinds, people)
    if [g["samples"] for g in card["groups"]] != chosen.sizes:
        raise Stale(CHANGED)
    same = (origin["accession"], origin.get("platform"))
    own = [found for v in versions.values() if (found := of_study(v))]
    values = next(
        (o for o in own if o["table"] == "values" and (o["accession"], o.get("platform")) == same),
        None,
    )
    name = groups.NAME
    if any(f["name"].casefold() == name for f in plan["files"]):
        name = "confirmed_" + name
    data = groups.table(study, kinds, people, chosen.rules)
    plan["grouping"] = groups.kept(card, values) | dict(file=name, samples=str(samples.pk))
    plan["files"].append(keep(name, data, code_data.described(name, data) | {"groups": True}))


def before(plan):
    """The groups of an earlier question, to confirm them again in the same way."""
    made = plan["grouping"]
    return Confirmed(
        samples=made["samples"],
        rules=groups.Rules.model_validate(made["rules"]),
        sizes=[g["samples"] for g in made["groups"]],
    )


def renewed(request, lab, plan, keep):
    """The files of an earlier question. Its table of groups is made again if it was removed."""
    files, made = plan["files"], plan.get("grouping")
    file = next((f for f in files if f.get("groups")), None)
    if not made or not file or CodeInput.objects.filter(pk=file["input"]).exists():
        return files
    version = LibraryVersion.objects.filter(
        pk=made["samples"], file__in=research_files.accessible(request, lab)
    ).first()
    try:
        study = groups.read(storage.read(version), of_study(version)) if version else None
        rules = groups.Rules.model_validate(made["rules"])
        data = groups.table(study, *groups.apply(study, rules), rules) if study else b""
    except (groups.Unclear, *storage.ERRORS):
        return files
    if hashlib.sha256(data).hexdigest() != file["sha256"]:
        return files
    again = keep(file["name"], data, {k: file[k] for k in ("rows", "columns", "groups")})
    return [again if f is file else f for f in files]
