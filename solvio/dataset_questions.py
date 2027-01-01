"""The groups of a question about a saved public study: proposed, changed, confirmed and kept.

Nothing is stored before the question starts. The browser holds the rules that it shows and sends
them back. The server applies them to the samples table each time and compares the sizes that the
researcher saw, so what runs is what was confirmed.
"""

import asyncio
import hashlib
from uuid import UUID

from asgiref.sync import sync_to_async
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST
from pydantic import BaseModel, Field, ValidationError

from . import code_data, code_files, dataset_fit, research_files
from . import dataset_groups as groups
from . import library_storage as storage
from .access import (
    allowed,
    body,
    error,
    is_guest,
    limited,
    projects,
    role_for,
    scope,
    workspace_transaction,
)
from .accounting import record_calls
from .audit import record
from .budget import BudgetDenied, admit, settle
from .catalog import routes
from .db_scope import bind_workspace
from .labs import permits, reserve_request
from .meter import collect_calls
from .models import CodeInput, Lab, LibraryVersion, PublicDataset, Turn
from .outbound import AccessChanged, run_access
from .providers import ProviderError
from .search_policy import enabled_services, signature
from .sources import CBIO, GEO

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


class Again(BaseModel):
    """The finding of a project that a study should repeat, as in repeats.Chosen."""

    model_config = {"extra": "forbid"}
    project: UUID
    entry: UUID
    step: int = Field(ge=1, le=50)
    estimate: str = Field(min_length=1, max_length=200)


class Ask(BaseModel):
    model_config = {"extra": "forbid"}
    # An earlier question with a change to it, each up to 6,000 characters.
    question: str = Field(min_length=1, max_length=12_100)
    files: list[UUID] = Field(min_length=1, max_length=5)
    route: str = ""
    modelVersion: str = Field(default="", pattern=r"^([a-f0-9]{64})?$")
    reasoning: str = "default"
    # The rules on the screen, with what the researcher moved. Without a comment they are only applied.
    rules: groups.Rules | None = None
    comment: str = Field(default="", max_length=1000)
    repeat: Again | None = None
    # Go on although the study was saved without a gene that the question names.
    withoutGenes: bool = False


def of_study(version):
    """What is kept about a table of a public study, or None for any other file."""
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


def lacking(study, question):
    """The genes that a question names and that weren't saved with a tumor study."""
    if study["collection"] != CBIO:
        return []
    held = {g.casefold() for g in [*study["genes"], *study["unknown"]]}
    return [g for g in dataset_fit.genes_of(question) if g.casefold() not in held]


NO_VALUES = (
    "This study has no values for {}. Its samples were not tested for it, so saving the study again "
    "doesn’t help. Another study may have them."
)


def unmeasured(study, question):
    """The genes that a question names and for which a tumor study has nothing at all."""
    held = {g.casefold() for g in study.get("unmeasured", ())}
    return [g for g in dataset_fit.genes_of(question) if g.casefold() in held]


def named(genes):
    first = genes[:3] if len(genes) < 4 else [*genes[:3], "others"]
    return " and ".join(filter(None, [", ".join(first[:-1]), first[-1]]))


def without(genes):
    return (
        f"The saved study doesn’t have {named(genes)} yet. cBioPortal gives out chosen genes only, so add "
        f"{'it' if len(genes) == 1 else 'them'} first."
    )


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
def opened(request, data, route):
    """Check access. Returns the tables or a refusal."""
    lab = scope(request)
    if not allowed(request.user) or is_guest(request.user):
        return None, error("Sign in to choose the samples of a study.", 401)
    if route and not permits(lab, route, data.reasoning):
        return None, error("This model or reasoning level is disabled for the lab.", 403)
    return tables(request, lab, data.files), None


class Paid:
    """The model calls of one request. Each has its own place in the budget of the lab."""

    def __init__(self, request, route, level):
        self.user, self.route, self.level = request.user, route, level
        self.request, self.lab, self.calls, self.holds = request, None, [], {}

    @sync_to_async
    @transaction.atomic
    def begin(self, accession):
        """Count the request and say what the study is about, or refuse it."""
        lab = scope(self.request, lock=True)
        bind_workspace(self.user.pk, lab.pk if lab else None)
        if not permits(lab, self.route, self.level):
            return None, error("This model or reasoning level is disabled for the lab.", 403)
        if denied := reserve_request(lab, self.route):
            return None, denied
        self.lab = lab.pk if lab else None
        record(
            lab,
            self.user,
            "Groups of a study requested",
            route=self.route.id,
            reasoning=self.level,
            study=accession,
        )
        return about(accession), None

    def permitted(self, lab):
        """Whether this person may still use the model, such as after a change in the lab."""
        if not User.objects.filter(pk=self.user.pk, is_active=True).exists():
            return False
        return not self.lab or bool(
            lab and role_for(lab, self.user.pk) and permits(lab, self.route, self.level)
        )

    @sync_to_async
    @transaction.atomic
    def check(self):
        bind_workspace(self.user.pk, self.lab)
        return self.permitted(Lab.objects.filter(pk=self.lab).first() if self.lab else None)

    @sync_to_async
    @transaction.atomic
    def reserve(self, stage):
        bind_workspace(self.user.pk, self.lab)
        self.holds[stage] = admit(self.lab, self.route, reserve=True)

    @sync_to_async
    @transaction.atomic
    def end(self):
        """Record what the calls used, also for somebody who was removed from the lab meanwhile."""
        bind_workspace(self.user.pk, self.lab)
        lab = Lab.objects.select_for_update().filter(pk=self.lab).first() if self.lab else None
        if lab:
            record_calls(lab.pk, self.route, self.calls)
            sent = {c["stage"] for c in self.calls}
            # A call that was never sent costs nothing.
            unsent = [{"stage": s, "usd": "0"} for s in self.holds if s not in sent]
            settle(lab.pk, [*self.calls, *unsent], self.holds)
        return self.permitted(lab)

    def calling(self):
        return run_access({}, frozenset(), self.check, self.reserve)


def behind(request, lab, files):
    """The saved tables of public studies among the files of an earlier answer."""
    ids = [f["version"] for f in files if f.get("version")]
    found = tables(request, lab, ids) if ids else None
    if found != {}:
        return found or {}
    # It used several studies. Then the tables are taken as they were named.
    reachable = research_files.accessible(request, lab)
    several = LibraryVersion.objects.select_related("file").filter(file__in=reachable, pk__in=ids)
    return {str(v.pk): v for v in several if of_study(v)}


def in_both(request, lab, entry, now):
    """The samples of a study that are also in the data of an earlier answer. See same_samples."""
    from . import repeats

    named = dict.fromkeys(f["study"] for f in entry["files"] if f.get("study"))
    return repeats.same_samples(behind(request, lab, entry["files"]), now, list(named))


@sync_to_async
def first_finding(request, asked, now):
    """What a study should repeat, for the model that proposes the groups, or None if it is gone."""
    from . import repeats, studies

    lab = scope(request)
    if not (found := studies.finding(request.user, lab, asked.project, asked)):
        return None
    entry, _, chosen = found
    first = repeats.record(entry, chosen)
    told = {k: first[k] for k in ("asked", "question", "name", "how", "method") if first.get(k)}
    same = in_both(request, lab, entry, now)
    return {
        "finding": {**told, **repeats.compared(chosen["turn"])},
        "shared": repeats.left_out(same),
        "same": same,
    }


def answer(kind, why="", card=None, calls=(), **more):
    return JsonResponse(
        {"kind": kind, "why": why, "groups": card, "usage": list(calls), **more},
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
    found, refused = await opened(request, data, route)
    if refused:
        return refused
    if found is None:
        return answer("none")
    if not found:
        return answer("several", SEVERAL)
    paid, allowed_still = None, True
    try:
        if not (samples := found.get("samples")):
            raise groups.Unclear(
                "The table with the samples of this study is no longer beside its values. Save the "
                "study again to bring it back."
            )
        study = await sync_to_async(groups.read)(
            await sync_to_async(storage.read)(samples), of_study(samples)
        )
        earlier = first = None
        if data.repeat:
            if not (first := await first_finding(request, data.repeat, found)):
                return error("This finding is no longer in the project.", 404)
            if data.rules:
                data.rules.shared = first["shared"]
        about_both = {"same": repeats_text(first["same"])} if first else {}
        if data.rules:
            earlier = await sync_to_async(groups.card)(study, data.rules)
        if not applying and not data.withoutGenes:
            if genes := lacking(study, data.question):
                place = {
                    "project": research_files.space_of(samples.file),
                    "folder": samples.file.folder,
                }
                return answer(
                    "genes", without(genes), genes=genes, study=study["accession"], place=place
                )
            if genes := unmeasured(study, data.question):
                return answer("genes", NO_VALUES.format(named(genes)), genes=genes)
        if applying:
            # The groups stay on the screen, so that the change can be undone.
            few = repeats_few(earlier) if first else ""
            return answer(
                "groups" if len(data.rules.groups) > 1 else "samples",
                card=shown(samples, found.get("values"), earlier, data.files),
                **about_both,
                **({"few": few} if few else {}),
            )
        # Nothing was paid for so far, and nobody's requests were counted.
        paid = Paid(request, route, data.reasoning)
        told, refused = await paid.begin(study["accession"])
        if refused:
            paid = None
            return refused
        with collect_calls(paid.calls), paid.calling():
            async with asyncio.timeout(SECONDS):
                kind, why, card = await groups.propose(
                    route,
                    study,
                    data.question.strip(),
                    about=told,
                    earlier=earlier,
                    comment=comment,
                    effort=data.reasoning,
                    repeats=first,
                )
    except groups.Unclear as exc:
        return error(str(exc), 409) if applying else answer("unclear", str(exc))
    except storage.ERRORS:
        return error("The samples table could not be read. Try again.", 503)
    except (ProviderError, TimeoutError):
        return error("The model didn’t answer. Try again or choose another model.", 502)
    except BudgetDenied as exc:
        return error(str(exc), 429)
    except AccessChanged:
        allowed_still = False
    finally:
        if paid:
            allowed_still = await paid.end() and allowed_still
    if not allowed_still:
        return error("The model settings changed. Review them and try again.", 403)
    if card and data.rules and data.rules.moves:
        # A move stays as long as the same samples still belong together.
        kept = groups.moved(study, card, data.rules)
        card = dict(kept or card, note="" if kept else MOVED)
    if first and card and (few := repeats_few(card)):
        if not data.rules:
            return answer("same", few, calls=paid.calls)
        about_both["few"] = few
    if card:
        card = shown(samples, found.get("values"), card, data.files)
    return answer(kind, why, card, paid.calls, **about_both)


# A study for a finding


NOT_SENT = (
    "No search was sent. The words for it were names from your own data, which stay here. Name the "
    "condition and the tissue in general words and ask again."
)


class Search(Again):
    question: str = Field(min_length=1, max_length=2000)
    route: str
    modelVersion: str = Field(pattern=r"^[a-f0-9]{64}$")
    reasoning: str = "default"


@require_POST
def search(request):
    """Look for public studies that could show whether a finding holds, in a new chat of its project."""
    from . import repeats, studies
    from .code_chat import Refused, accepted, model_for, new_thread
    from .paper_questions import enter

    if limited(request, "chat", 30):
        return error("Please wait a minute before starting another request.", 429)
    try:
        data = Search.model_validate(body(request))
    except ValidationError:
        return error("Say what the public study should show.")
    question = data.question.strip()
    if not question or "\0" in question:
        return error("Say what the public study should show.")
    try:
        route = model_for(data)
        with transaction.atomic():
            research_files.authorize(request)
            lab = enter(request, route, data.reasoning)
            # A refusal undoes the count of this request.
            if GEO not in enabled_services(lab):
                raise Refused(error("GEO isn’t available in this workspace.", 403))
            project = get_object_or_404(projects(request), pk=data.project)
            if not (found := studies.finding(request.user, lab, project.pk, data)):
                raise Refused(error("This finding is no longer in the project.", 404))
            entry, _, chosen = found
            first = repeats.record(entry, chosen)
            behind = {f["study"] for f in entry["files"] if f.get("study")}
            turn = Turn.objects.create(
                thread=new_thread(request, lab, project, None, "Public data for: " + first["name"]),
                project_origin=project.pk,
                question=question,
                mode="research",
                tools=[GEO],
                provider=route.provider,
                model=route.model,
                route=route.id,
                route_fingerprint=route.fingerprint,
                reasoning=data.reasoning,
                stage="Waiting to start",
                plan={
                    "policy": signature(lab),
                    "finding": {
                        "project": str(project.pk),
                        **{k: first[k] for k in ("entry", "turn", "step", "name", "asked")},
                        "studies": sorted(behind),
                        "titles": titles(request, lab, behind),
                    },
                },
            )
    except IntegrityError:
        return error("A response is already in progress. Reload the chat in a moment.", 409)
    except Refused as exc:
        return exc.response
    return accepted(turn)


def titles(request, lab, numbers):
    """What the studies behind a finding are called in GEO, as it was saved with their tables."""
    saved = LibraryVersion.objects.filter(
        file__in=research_files.accessible(request, lab), origin__accession__in=sorted(numbers)
    )
    named = dict(saved.values_list("origin__accession", "origin__title"))
    return [title[:300] for _, title in sorted(named.items()) if title]


# Studies describe their groups in many ways, and hardly any names a gene that it measured.
SEARCH = (
    "Search with two terms, the condition or exposure and the tissue. Leave out genes, probes and the names of the "
    "groups that were compared, because the records seldom have them in the same words."
)


def source_of(finding):
    """Where a finding came from, for the model that writes which study could check it."""
    if not finding["studies"]:
        return "The researcher's own data"
    return dict(studies=finding["studies"], titles=finding.get("titles", []))


def for_search(turn):
    """The question for the model that chooses the search words. The titles say which tissue it was."""
    if not (finding := turn.plan.get("finding")):
        return turn.question
    asked = turn.question + "\n\n" + SEARCH
    if known := finding.get("titles"):
        asked += " The finding came from this public study, so look for others of its tissue: "
        asked += "; ".join(f"“{title}”" for title in known)
    return asked


@sync_to_async
def public_terms(turn, finding, terms):
    """The search words without names that only the researcher's files hold."""
    from .research_tasks import leaked

    before = Turn.objects.filter(pk=finding["turn"], thread__owner=turn.thread.owner).first()
    made = before.plan["generated"] if before else {}
    results = [made["result"]] if made.get("result") else []
    return [t for t in terms if not leaked(t, made.get("files", ()), results, "")]


def repeats_text(same):
    from .repeats import same_text

    return same_text(same)


def repeats_few(card):
    from .repeats import too_few

    return too_few(card)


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
