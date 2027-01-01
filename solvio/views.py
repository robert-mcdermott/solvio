import re
import uuid
from typing import Literal

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from pydantic import BaseModel, Field, StrictInt
from pydantic import ValidationError as InputError

from . import (
    alternative_analysis,
    anndata_pilot,
    bootstrap_pilot,
    claim_audit,
    code_chat,
    code_runs,
    cohort_evidence,
    conclusion_audit,
    dataset_copies,
    datasets,
    expression_evidence,
    expression_results,
    finding_evidence,
    library_pilot,
    measurement_comparisons,
    nfcore,
    paper_comparisons,
    pipeline_execution,
    pipeline_proposals,
    pipeline_review,
    project_measurements,
    project_papers,
    published_points,
    pubmed_inventory,
    recovered,
    research_tasks,
    runner_dashboard,
    runner_events,
    scatter_pilot,
    screening_synthesis,
    shared_chats,
    trial_comparison,
    variant_review,
    visit_pilot,
    watch_reads,
    worker_pool,
    worker_setup,
)
from . import papers as open_papers
from .access import (
    Attachment,
    allowed,
    body,
    bookmarks,
    discard_guest,
    ensure_user,
    error,
    is_guest,
    labs_for,
    limited,
    owned,
    projects,
    scope,
    workspace_transaction,
)
from .agent import SYSTEM
from .audit import record
from .branding import public_brand
from .catalog import reviewer_snapshot, routes
from .chat_figures import question_attachment
from .combined_review import CombinedReview, assemble
from .context_window import Brief, review_context, tokens
from .db_scope import bind_workspace
from .discovery import Limits as DiscoveryLimits
from .discovery import comparison_scope, continuation, seed
from .evidence import saved_trial
from .harmonization import test_conflict as mapping_test_conflict
from .inventory_review import Selection as InventorySelection
from .labs import describe, permits, public_routes, reserve_request
from .models import ArtifactRevision, Bookmark, Conversation, PipelineExecutionPolicy, Turn
from .ncbi import NCBI
from .oidc import providers
from .outbound import AccessChanged
from .research_files import check_inspection, check_pins
from .review import can_recheck
from .search_policy import enabled_services, permitted_search, public_tools, signature
from .sources import PMC, PUBMED, REPORTER, TRIALS
from .tool_registry import SearchArguments


def identity(user, lab=None):
    return {
        "name": user.username if user.is_authenticated and not is_guest(user) else "",
        "guest": is_guest(user),
        "guests": settings.GUESTS,
        "signups": settings.SIGNUPS,
        "entra": bool(settings.ENTRA),
        "signInProviders": providers(),
        "provider": settings.PROVIDER,
        "model": settings.MODEL,
        "cloud": routes()["default"].cloud,
        "cloudOnly": settings.CLOUD_ONLY,
        "pipelineReview": pipeline_review.available(user, lab),
        "models": [r.public() for r in routes().values()],
        "tools": public_tools(lab),
        "searchPolicy": signature(lab),
    }


@require_GET
def pipeline_options(request):
    """Advisory only. Do not stage inputs, reserve a runner or return its profile."""
    lab = scope(request)
    user = request.user
    state = "disabled"
    if allowed(user) and user.is_active and not is_guest(user) and not settings.PRODUCTION:
        if lab:
            if lab.role in ("owner", "editor") and pipeline_proposals.enabled(lab.pk, user.pk):
                state = (
                    runner_dashboard.project_status().lower()
                    if pipeline_proposals.launch_policy()
                    else "paused"
                )
        elif pipeline_review.pilot(request) and pipeline_review.available(user, lab):
            policy = PipelineExecutionPolicy.current()
            if not policy or not policy.personal_limit:
                state = "paused"
            else:
                state, offer = runner_dashboard.personal_status()
                state = state.lower()
                if offer and offer.attempt > policy.personal_limit:
                    state = "limited"
    return JsonResponse(
        {"scope": "lab" if lab else "personal", "status": state},
        headers={"Cache-Control": "no-store"},
    )


@require_GET
@ensure_csrf_cookie
@workspace_transaction
def workspace(request):
    lab = scope(request)
    listed = projects(request).values("id", "title")
    if lab:
        listed = listed.annotate(
            restricted=Exists(lab.restrictions.filter(project_id=OuterRef("pk")))
        )
    saved = []
    if allowed(request.user):
        saved = list(bookmarks(request).values_list("source", flat=True))
    return JsonResponse(
        {
            **identity(request.user, lab),
            "branding": public_brand(),
            "systemEstimate": tokens(SYSTEM),
            "staff": request.user.is_staff,
            "measurement": project_measurements.local(request)
            and (not lab or lab.role in ("owner", "editor")),
            "measurementEnabled": project_measurements.enabled(request.user.pk, lab),
            "canManageRunners": request.user.is_staff
            and request.user.is_superuser
            and not settings.PRODUCTION,
            "canManageWorkers": worker_setup.may_manage(request.user) and code_runs.supported(),
            "canBrand": request.user.is_staff and request.user.is_superuser,
            "anndataPilot": anndata_pilot.available(request),
            "visitPilot": visit_pilot.available(request),
            "datasets": datasets.catalog(lab) if settings.GUESTS or allowed(request.user) else [],
            "bootstrapPilot": bootstrap_pilot.available(request),
            "labInvestigations": library_pilot.shared_available(lab),
            "labCompute": bool(lab and str(lab.pk) in worker_pool.labs()),
            "scatterPilot": scatter_pilot.available(request),
            "generatedCode": code_runs.available(request.user, lab),
            "wholePapers": open_papers.describe(request.user, lab),
            "comparePapers": paper_comparisons.offered(request.user),
            "publicDatasets": dataset_copies.offered(request.user, lab),
            "entraSession": "entra_binding" in request.session,
            "signInProvider": "entra"
            if "entra_binding" in request.session
            else request.session.get("oidc_binding", {}).get("provider"),
            "labs": list(labs_for(request.user).values("id", "name")),
            "lab": describe(lab) if lab else None,
            "models": public_routes(lab),
            "unread": Turn.objects.filter(Turn.UNREAD, thread__in=owned(request)).count()
            + watch_reads.pending(request).count(),
            "threads": list(
                owned(request)
                .annotate(
                    awaiting=Exists(
                        Turn.objects.filter(thread_id=OuterRef("pk"), status="awaiting")
                    ),
                    running=Exists(Turn.objects.filter(thread_id=OuterRef("pk"), status="running")),
                )
                .values("id", "title", "updated", "project_id", "awaiting", "running")
            ),
            "projects": list(listed),
            "bookmarks": saved,
        },
        headers={"Cache-Control": "no-store"},
    )


@require_POST
def account(request, action):
    if action == "logout":
        guest_id = request.user.pk if is_guest(request.user) else None
        logout(request)
        if guest_id:
            discard_guest(guest_id)
        return JsonResponse({"ok": True})
    if limited(request, "account", 12):
        return error("Too many attempts. Try again in a minute.", 429)
    data = body(request)
    username = data.get("username")
    if not isinstance(username, str):
        return error("Enter a username and password.")
    username = username.strip().lower()
    password = data.get("password")
    if (
        not isinstance(password, str)
        or not 1 <= len(password) <= 256
        or not username
        or "\0" in username
    ):
        return error("Enter a username and password.")
    if action == "register" and settings.SIGNUPS:
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", username) or username.startswith(
            "guest-"
        ):
            return error(
                "Use 3–40 letters, numbers, dots, dashes or underscores. The guest- prefix is reserved."
            )
        try:
            with transaction.atomic():
                if is_guest(request.user):
                    user = User.objects.select_for_update().get(
                        pk=request.user.pk, username__startswith="guest-"
                    )
                else:
                    user = User()
                user.username = username
                validate_password(password, user)
                user.set_password(password)
                user.save()
        except ValidationError as exc:
            return error(" ".join(exc.messages))
        except (User.DoesNotExist, IntegrityError):
            return error("This username is unavailable.", 409)
        request.session.flush()
    elif action == "login":
        user = authenticate(request, username=username, password=password)
        if not user:
            return error("Incorrect username or password.", 401)
        if is_guest(request.user):
            discard_guest(request.user.pk)
    else:
        return error("This action is disabled.", 403)
    login(request, user)
    return JsonResponse(identity(user))


@require_http_methods(["GET", "PATCH", "DELETE"])
@workspace_transaction
def conversation(request, pk):
    if request.method == "GET":
        return conversation_detail(request, pk)
    # Serialize moves, renames and individual deletes with a lab cleanup.
    with transaction.atomic():
        scope(request, lock=True)
        return conversation_detail(request, pk)


def conversation_detail(request, pk):
    thread = get_object_or_404(owned(request), pk=pk)
    if request.method == "DELETE":
        if (lab := scope(request)) and lab.chat_hold:
            return error("This lab has a chat hold. Deletion is paused.", 409)
        if lab and (item := getattr(thread, "sharedchat", None)):
            shared_chats.withdraw(item, lab, request.user)
        thread.delete()
        return JsonResponse({"ok": True})
    if request.method == "PATCH":
        data = body(request)
        title = data.get("title", thread.title if "project" in data else None)
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120:
            return error("Use a title of up to 120 characters.")
        thread.title = title.strip()
        fields = ["title", "updated"]
        if "project" in data:
            try:
                project_id = (
                    uuid.UUID(str(data["project"])) if data["project"] is not None else None
                )
            except ValueError:
                return error("Choose an available project.")
            thread.project = (
                get_object_or_404(projects(request), pk=project_id) if project_id else None
            )
            if (
                (lab := scope(request))
                and (item := getattr(thread, "sharedchat", None))
                and item.project_id != project_id
            ):
                shared_chats.withdraw(item, lab, request.user)
            fields.append("project")
        thread.save(update_fields=fields)
        return JsonResponse({"title": thread.title, "project_id": thread.project_id})
    turns = list(
        thread.turns.values(
            *[
                f.attname
                for f in Turn._meta.fields
                if f.name not in ("retrieval", "unread_since", "lane")
            ],
            unread=Turn.UNREAD,
        )
    )
    catalog = routes()
    for item in turns:
        conclusion_audit.withhold_draft(item)
        claim_audit.attach(item)
        route = catalog.get(item["route"])
        version = item.pop("route_fingerprint")
        if route and route.fingerprint == version:
            item["contextVersion"] = version
    trial_comparison.attach(turns)
    return JsonResponse({"turns": turns}, headers={"Cache-Control": "no-store"})


@require_POST
@workspace_transaction
def bookmark(request):
    data = body(request)
    if not allowed(request.user):
        return error("Please sign in.", 401)
    if not isinstance(data.get("key"), str):
        return error("Invalid source.")
    if data.get("remove") is True:
        bookmarks(request).filter(key=data.get("key")).delete()
    else:
        try:
            turn_id = uuid.UUID(str(data.get("turn")))
        except ValueError:
            return error("Invalid turn.")
        turn = get_object_or_404(Turn, pk=turn_id, thread__in=owned(request))
        source = next((s for s in turn.sources if s["key"] == data.get("key")), None)
        if not source:
            return error("Unknown source.", 404)
        Bookmark.objects.get_or_create(
            owner=request.user, lab=scope(request), key=source["key"], defaults={"source": source}
        )
    return JsonResponse({"ok": True})


class ScatterRevision(BaseModel):
    model_config = {"extra": "forbid"}
    turn: uuid.UUID
    code: str = Field(min_length=1, max_length=1000)
    action: Literal["edit", "rerun"]
    change: uuid.UUID | None = None


class PaperTrial(BaseModel):
    model_config = {"extra": "forbid"}
    turn: uuid.UUID
    source: int = Field(strict=True, ge=1)


class ProjectPapers(BaseModel):
    model_config = {"extra": "forbid"}
    turn: uuid.UUID
    application: int = Field(strict=True, gt=0, le=99999999999, alias="applicationId")


class ProjectSet(BaseModel):
    model_config = {"extra": "forbid"}
    turn: uuid.UUID
    applications: list[StrictInt] = Field(
        alias="applicationIds", min_length=1, max_length=project_papers.MAX_PROJECTS
    )


class ProjectPreview(BaseModel):
    model_config = {"extra": "forbid"}
    turn: uuid.UUID
    ids: list[str] = Field(alias="previewIds", min_length=1, max_length=pubmed_inventory.LIMIT)


class ProjectReport(BaseModel):
    model_config = {"extra": "forbid"}
    turn: uuid.UUID
    pmids: list[str] = Field(min_length=1, max_length=project_papers.MAX_ABSTRACTS)


class Reviewer(BaseModel):
    model_config = {"extra": "forbid"}
    route: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=64, max_length=64)
    reasoning: str = "default"


class Recheck(BaseModel):
    model_config = {"extra": "forbid"}
    reviewer: Reviewer
    latest: uuid.UUID


@require_POST
def recheck(request, pk):
    """Queue one new citation pass. The client cannot supply claims, records or a plan."""
    if limited(request, "chat", 30):
        return error("Please wait a minute before starting another request.", 429)
    try:
        data = Recheck.model_validate(body(request))
    except InputError:
        return error("Choose a reviewer and refresh the saved answer.")
    choice = data.reviewer
    target = routes().get(choice.route)
    if not target or target.fingerprint != choice.version or not target.accepts(choice.reasoning):
        return error("Reviewer settings changed. Refresh and select again.", 409)
    if not allowed(request.user):
        return error("Please sign in to continue.", 401)
    try:
        with transaction.atomic():
            lab = scope(request, lock=True)
            bind_workspace(request.user.pk, lab.pk if lab else None)
            thread = get_object_or_404(
                owned(request).select_for_update(),
                pk=Turn.objects.filter(pk=pk).values("thread_id")[:1],
            )
            latest = thread.turns.order_by("-created", "-pk").values_list("pk", flat=True).first()
            if (
                data.latest != latest
                or thread.turns.filter(status__in=("running", "awaiting")).exists()
            ):
                return error("This chat changed. Reopen it before starting another check.", 409)
            original = thread.turns.get(pk=pk)
            policy = signature(lab)
            if (
                original.project_origin != thread.project_id
                or original.plan.get("policy") != policy
                or not can_recheck(original)
            ):
                return error(
                    "This review cannot be repeated with the current project, evidence or search settings.",
                    409,
                )
            if not permits(lab, target, choice.reasoning):
                return error("This reviewer or reasoning level is disabled for the lab.", 403)
            if failure := reserve_request(lab, target):
                return failure
            turn = Turn.objects.create(
                thread=thread,
                project_origin=original.project_origin,
                question="Recheck citations",
                mode="deep",
                route=target.id,
                route_fingerprint=target.fingerprint,
                provider=target.provider,
                model=target.model,
                reasoning=choice.reasoning,
                reviewer=reviewer_snapshot(target, choice.reasoning),
                plan={"policy": policy, "reviewOf": str(original.pk)},
            )
            thread.save(update_fields=["updated"])
            record(
                lab,
                request.user,
                "Citation recheck queued",
                run=str(turn.pk),
                reviewOf=str(original.pk),
                route=target.id,
                reasoning=choice.reasoning,
            )
    except IntegrityError:
        return error("A response is already in progress. Reopen the chat.", 409)
    return JsonResponse({"id": turn.pk}, status=202)


class RetrySearch(SearchArguments):
    turn: uuid.UUID = Field(strict=False)


def replay_search(data, thread):
    """Build a clean preview from a prior single-source topic lookup."""
    source = PUBMED if data.mode == "papers" else TRIALS
    original = thread.turns.filter(
        pk=data.retry_search.turn, status__in=("failed", "complete")
    ).first()
    if (
        not original
        or original.project_origin != thread.project_id
        or original.mode not in ("papers", "trials", "research")
        or original.question != data.question
        or (original.status == "failed" and original.sources)
        or original.attachment
        or not original.searches
        or any(s.get("kind") != source for s in original.searches)
        or original.plan.get("sources") != [source]
        or original.plan.get("policy") != data.search_policy
        or set(original.plan)
        - {
            "sources",
            "terms",
            "policy",
            "checkpoint",
            "reviewTools",
            "reviewRequested",
            "queries",
            "expires",
            "finished",
            "publicationDates",
            "optionalTerm",
            "topicScreen",
            "window",
            "retryOf",
            "readPapers",
            "readDatasets",
            "reading",
        }
    ):
        return None
    plan = {"sources": [source], "terms": data.retry_search.terms, "retryOf": str(original.pk)}
    if source == PUBMED:
        plan["topicScreen"] = True
    if len(plan["terms"]) > 2:
        plan["optionalTerm"] = ""  # Never truncate a researcher's edited query.
    if "publicationDates" in original.plan:
        plan["publicationDates"] = original.plan["publicationDates"]
    return plan


class Question(BaseModel):
    expression_result: expression_results.Selection | None = Field(
        default=None, alias="expressionResult"
    )
    pipeline: (
        pipeline_review.Preview
        | pipeline_review.Decision
        | pipeline_review.Launch
        | measurement_comparisons.Compare
        | project_measurements.Preview
        | project_measurements.Run
        | pipeline_proposals.Propose
        | pipeline_proposals.Decision
        | pipeline_proposals.Readiness
        | pipeline_proposals.Execute
        | pipeline_proposals.Reconnect
        | None
    ) = None
    cohort_ref: cohort_evidence.Selection | None = Field(default=None, alias="cohortRef")
    finding_ref: finding_evidence.Selection | None = Field(default=None, alias="findingRef")
    claim_ref: claim_audit.Selection | None = Field(default=None, alias="claimRef")
    screening_review: (
        screening_synthesis.Selection | screening_synthesis.CombinedSelection | None
    ) = Field(default=None, alias="screeningReview")
    shared_ref: shared_chats.SharedRef | None = Field(default=None, alias="sharedRef")
    evidence_plan: bool = Field(default=False, alias="evidencePlan", strict=True)
    investigation_ref: uuid.UUID | None = Field(default=None, alias="investigationRef")
    replay_of: uuid.UUID | None = Field(default=None, alias="replayOf")
    reuse_from: uuid.UUID | None = Field(default=None, alias="reuseFrom")
    analysis_focus: int | None = Field(
        default=None, alias="analysisFocus", ge=0, lt=3000, strict=True
    )
    recovered_ref: recovered.Reference | None = Field(default=None, alias="recoveredRef")
    published_point: str | None = Field(
        default=None, alias="publishedPoint", pattern=r"^[a-f0-9]{64}$"
    )
    alternative: alternative_analysis.Review | None = None
    methods_review: bool = Field(default=False, alias="methodsReview", strict=True)
    site_review: bool = Field(default=False, alias="siteReview", strict=True)
    analysis_ref: uuid.UUID | None = Field(default=None, alias="analysisRef")
    brief: Brief | None = None
    brief_ref: uuid.UUID | None = Field(default=None, alias="briefRef")
    fresh: bool = Field(default=False, strict=True)
    reviewer: Reviewer | None = None
    combined_review: CombinedReview | None = Field(default=None, alias="combinedReview")
    inventory_review: InventorySelection | None = Field(default=None, alias="inventoryReview")
    paper_trial: PaperTrial | None = Field(default=None, alias="paperTrial")
    project_papers: ProjectPapers | ProjectSet | ProjectReport | ProjectPreview | None = Field(
        default=None, alias="projectPapers"
    )
    model_config = {"extra": "forbid"}
    question: str = Field(min_length=1, max_length=6000)
    route: str = "default"
    reasoning: str = "default"
    orchestrated: bool = Field(default=False, strict=True)
    discovery: DiscoveryLimits | None = None
    initial_terms: list[str] | None = Field(
        default=None, alias="initialTerms", min_length=2, max_length=2
    )
    plan_from: uuid.UUID | None = Field(default=None, alias="planFrom")
    adaptive: bool = Field(default=False, strict=True)
    multi_step: bool = Field(default=False, alias="multiStep", strict=True)
    publication_screen: dict[str, str] | None = Field(default=None, alias="publicationScreen")
    screen_studies: bool = Field(default=False, alias="screenStudies", strict=True)
    study_template: Literal["general", "outcomes"] = Field(default="general", alias="studyTemplate")
    study_review: bool = Field(default=False, alias="studyReview", strict=True)
    scatter: bool = Field(default=False, strict=True)
    scatter_revision: ScatterRevision | None = Field(default=None, alias="scatterRevision")
    trace_trial: bool = Field(default=False, alias="traceTrial", strict=True)
    inventory_from: Literal["research", "deep", "chat"] | None = Field(
        default=None, alias="inventoryFrom"
    )
    no_search: bool = Field(default=False, alias="noSearch", strict=True)
    retry_search: RetrySearch | None = Field(default=None, alias="retrySearch")
    review_search: bool = Field(default=False, alias="reviewSearch", strict=True)
    search_policy: str | None = Field(default=None, alias="searchPolicy", max_length=64)
    tools: list[str] = Field(default_factory=list, max_length=5)
    thread: uuid.UUID | None = None
    project: uuid.UUID | None = None
    papers: list[uuid.UUID] = Field(default_factory=list, max_length=5)
    context: list[Literal["instructions", "notes"]] = Field(default_factory=list, max_length=2)
    revision: int | None = None
    mode: Literal["research", "deep", "investigation", "papers", "trials", "chat", "collection"] = (
        "research"
    )
    attachment: Attachment | None = None


@require_POST
def chat(request):
    if limited(request, "chat", 30):
        return error("Please wait a minute before starting another request.", 429)
    try:
        data = Question.model_validate(body(request))
    except InputError:
        return error("Check the question, source mode and attachment size.")
    if (
        not data.question.strip()
        or "\0" in data.question
        or (data.attachment and ("\0" in data.attachment.name or "\0" in data.attachment.text))
    ):
        return error("Use a nonempty question and plain text only.")
    target = routes().get(data.route)
    if not target or not target.accepts(data.reasoning):
        return error("Select an available model and supported reasoning setting.")
    if data.reuse_from and (
        not data.thread
        or not data.search_policy
        or data.mode != "research"
        or not data.tools
        or data.model_fields_set
        - {
            "question",
            "thread",
            "project",
            "mode",
            "tools",
            "route",
            "reasoning",
            "search_policy",
            "reuse_from",
        }
    ):
        return error("Use the previous search results in the same conversation.")
    if data.retry_search and (
        not data.thread
        or not data.review_search
        or not data.search_policy
        or data.mode not in ("papers", "trials")
        or data.tools
        or data.model_fields_set
        - {
            "question",
            "thread",
            "project",
            "mode",
            "tools",
            "route",
            "reasoning",
            "search_policy",
            "review_search",
            "retry_search",
        }
        or any(
            not re.search(r"[^\W_]", t) or re.search(r"\b(?:AND|OR|NOT)\b", t, re.I)
            for t in data.retry_search.terms
        )
    ):
        return error("Review one topic search with public concepts in the original chat.")
    if data.expression_result and (
        data.mode != "chat"
        or data.model_fields_set
        - {"expression_result", "question", "mode", "project", "thread", "route", "reasoning"}
    ):
        return error("Save one pipeline comparison without other context.")
    if data.pipeline and (
        data.mode != "chat"
        or data.model_fields_set
        - {"pipeline", "question", "mode", "project", "thread", "route", "reasoning"}
    ):
        return error("Review a pipeline in No search without other context.")
    cohort = data.cohort_ref
    if cohort:
        if (
            not data.thread
            or not data.project
            or data.mode != "research"
            or data.tools != [PUBMED]
            or not data.search_policy
            or len(data.question) > 600
            or data.model_fields_set
            - {
                "cohort_ref",
                "thread",
                "project",
                "mode",
                "question",
                "route",
                "reasoning",
                "search_policy",
                "tools",
            }
        ):
            return error("Use one verified comparison in its project chat with PubMed only.")
        if target.fingerprint != cohort.modelVersion:
            return error("The model changed. Review the destination again.", 409)
    if (
        data.discovery
        and data.discovery.estimateFullText
        and not (data.finding_ref and data.finding_ref.quantitative)
    ):
        return error("Linked estimate tables require a saved statistical comparison.")
    if data.discovery and data.discovery.pathwayFullText and not data.discovery.pathwayFollowup:
        return error("Full-text comparison requires a reviewed multi-pathway plan.")
    if (
        data.discovery
        and data.discovery.pathwayFollowup
        and (
            data.discovery.review
            or not data.finding_ref
            or not data.finding_ref.cohort
            or len(data.finding_ref.cohort.topics) < 2
        )
    ):
        return error("A delegated pathway check requires a multi-pathway cohort comparison.")
    if finding := data.finding_ref:
        if (
            not data.thread
            or not data.initial_terms
            or not data.discovery
            or data.discovery.databases
            or (
                finding.cohort
                and (
                    not finding.pathway
                    or finding.index != 0
                    or finding.turn != finding.cohort.inputs[0].turn
                    or finding.model_fields_set - {"turn", "version", "index", "pathway", "cohort"}
                    or (
                        len(finding.cohort.topics) > 1
                        and data.discovery.limit != len(finding.cohort.topics)
                    )
                )
            )
            or (
                (finding.replication or finding.quantitative)
                and (
                    finding.model_fields_set
                    - {
                        "turn",
                        "index",
                        "version",
                        "replication" if finding.replication else "quantitative",
                    }
                    or data.discovery.limit != 3
                    or data.discovery.priority != "conflicts"
                )
            )
            or (
                finding.stored and finding.model_fields_set - {"turn", "index", "version", "stored"}
            )
            or (finding.additional and data.discovery.limit != 1 + len(finding.additional))
            or len(data.question) > 600
            or data.model_fields_set
            - {
                "finding_ref",
                "question",
                "mode",
                "thread",
                "project",
                "route",
                "reasoning",
                "search_policy",
                "orchestrated",
                "discovery",
                "initial_terms",
            }
        ):
            return error("Use a saved result in this chat with two public PubMed terms.")
        if finding.version != target.fingerprint:
            return error("Model settings changed. Review the destination again.", 409)
    if data.claim_ref:
        if (
            not data.thread
            or not data.multi_step
            or not data.search_policy
            or len(data.question) > 1200
            or data.model_fields_set
            - {
                "claim_ref",
                "question",
                "mode",
                "thread",
                "project",
                "route",
                "reasoning",
                "reviewer",
                "search_policy",
                "adaptive",
                "multi_step",
            }
        ):
            return error(
                "Investigate one flagged statement in its original chat with a short question."
            )
        if data.claim_ref.model_version != target.fingerprint:
            return error("Model settings changed. Review the destination again.", 409)
    if data.shared_ref:
        if (
            not data.project
            or data.mode != "chat"
            or data.model_fields_set
            - {"project", "mode", "question", "route", "reasoning", "shared_ref"}
        ):
            return error("Start a new private No search with just the selected project excerpt.")
        if target.fingerprint != data.shared_ref.version:
            return error("The model changed. Review the destination again.", 409)
    screening = data.screening_review
    if screening:
        if (
            not data.project
            or not data.study_review
            or not data.search_policy
            or data.model_fields_set
            - {
                "question",
                "project",
                "mode",
                "study_review",
                "study_template",
                "screening_review",
                "route",
                "reasoning",
                "search_policy",
            }
        ):
            return error("Choose final inclusions for a new private study review.")
        if target.fingerprint != screening.model_version:
            return error("The model changed. Check the destination again.", 409)
    context_actions = sum(map(bool, (data.brief, data.brief_ref, data.fresh)))
    chart = data.attachment and data.attachment.chart
    run_record = data.attachment and data.attachment.run
    spline_test = (
        run_record
        and run_record.settings.kind == "adjustedCohorts"
        and run_record.settings.plan.transport
    )
    if spline_test and not data.replay_of:
        return error("Test a correction from a saved two-cohort comparison.", 409)
    if data.evidence_plan and (
        not chart
        or chart.synthetic
        or data.mode != "chat"
        or len(data.question) > 2000
        or data.model_fields_set
        - {
            "question",
            "thread",
            "project",
            "mode",
            "attachment",
            "evidence_plan",
            "route",
            "reasoning",
        }
    ):
        return error("Start the evidence step from one uploaded analysis in this chat.")
    if data.investigation_ref and (
        not chart
        or not data.thread
        or data.mode != "chat"
        or data.model_fields_set
        - {
            "question",
            "thread",
            "project",
            "mode",
            "attachment",
            "investigation_ref",
            "route",
            "reasoning",
        }
    ):
        return error("Link a new analysis to a completed investigation in this chat.")
    if run_record and not chart:
        return error("Save run settings with an analysis summary.")
    stored_revision = (
        data.attachment and data.attachment.storedPlan and data.attachment.storedPlan.previous
    )
    if (stored_revision and not data.replay_of) or (
        data.replay_of and (not (run_record or stored_revision) or not data.thread)
    ):
        return error("Save revisions with a run record in the original chat.")
    if data.attachment and data.attachment.figure and not chart:
        return error("Save interactive figures with an analysis summary.")
    if data.published_point and (
        not data.analysis_ref
        or data.mode != "chat"
        or data.tools
        or data.model_fields_set
        - {
            "thread",
            "project",
            "question",
            "mode",
            "analysis_ref",
            "published_point",
            "route",
            "reasoning",
            "tools",
            "search_policy",
        }
    ):
        return error(
            "Choose a published point in its original conversation without another attachment or search."
        )
    if data.alternative and not data.methods_review:
        return error("Attach a refit to the original analysis only.")
    local_review = data.site_review or data.methods_review
    if local_review and (
        not data.analysis_ref
        or data.model_fields_set
        - {
            "thread",
            "project",
            "question",
            "mode",
            "analysis_ref",
            "methods_review" if data.methods_review else "site_review",
            *({"alternative"} if data.methods_review else set()),
            "route",
            "reasoning",
        }
    ):
        return error("Review one saved analysis in its original chat.")
    if data.analysis_focus is not None and not data.analysis_ref:
        return error("Select a chart in this conversation first.")
    if data.analysis_ref and (not data.thread or data.attachment):
        return error("Select a saved result from this chat without another attachment.")
    if data.recovered_ref and (
        not data.project or data.attachment or data.analysis_ref or context_actions
    ):
        return error("Link one recovered figure in its project without other context.")
    if context_actions or chart or data.analysis_ref or data.recovered_ref:
        if (
            context_actions > 1
            or (context_actions and not data.thread)
            or data.mode != "chat"
            or data.scatter
            or data.context
            or data.tools
        ):
            return error(
                "Use No search without a project selection or public search for this context."
            )
        if chart and context_actions:
            return error("Save the analysis separately from changing chat context.")
        if chart:
            run = data.attachment.run
            limit = 12000 if run and run.settings.kind == "adjustedCohorts" else 4000
            if len(data.attachment.text) > limit:
                return error(f"Limit analysis summaries to {limit:,} characters.")
    reviewer = target if data.mode in ("deep", "investigation") else None
    if selection := data.reviewer:
        if reviewer is None:
            return error("Citation reviewers require Deep research or Investigation.")
        reviewer = routes().get(selection.route)
        if not reviewer or reviewer.fingerprint != selection.version:
            return error("The citation reviewer changed. Refresh and select it again.", 409)
        if not reviewer.accepts(selection.reasoning):
            return error("Choose a supported reviewer reasoning level.")
    if len(data.tools) != len(set(data.tools)):
        return error("Choose up to five different research sources.")
    if not permitted_search(data.mode, data.tools):
        return error("Search unavailable. Choose enabled sources or discuss without search.")
    search = data.mode not in ("chat", "collection")
    combined = data.combined_review
    if combined and (
        not data.thread
        or not data.study_review
        or data.screen_studies
        or data.inventory_review
        or data.tools
        or data.project_papers
        or not data.search_policy
    ):
        return error("Combine screened papers from a single inventory in the original chat.")
    batch = data.inventory_review
    if batch and (
        not data.thread
        or not data.screen_studies
        or not data.study_review
        or data.mode != "investigation"
    ):
        return error("Select publications in the original chat and use study screening.")
    paper_trial = data.paper_trial
    if paper_trial and (
        not data.thread
        or data.mode != "investigation"
        or not data.trace_trial
        or not data.search_policy
        or data.model_fields_set
        - {
            "paper_trial",
            "thread",
            "project",
            "mode",
            "trace_trial",
            "route",
            "reasoning",
            "search_policy",
            "question",
            "reviewer",
        }
    ):
        return error("Choose one saved PubMed abstract to review in its original chat.")
    papers = data.project_papers
    if isinstance(papers, (ProjectSet, ProjectReport, ProjectPreview)) and (
        not data.search_policy
        or data.model_fields_set
        - {
            "thread",
            "project",
            "question",
            "mode",
            "route",
            "reasoning",
            "tools",
            "project_papers",
            "search_policy",
        }
    ):
        return error("Select public records from the current search without additional context.")
    if papers and (
        not data.thread
        or data.mode != "research"
        or data.attachment
        or data.tools != project_papers.TOOLS_REQUIRED
    ):
        return error("Choose a funding record in this chat with NIH RePORTER and PubMed enabled.")
    revision = data.scatter_revision
    if revision and (not data.scatter or not data.thread):
        return error("Revise a 3D plot in its original chat.")
    if data.scatter and (
        data.mode != "chat"
        or data.project
        or data.attachment
        or data.tools
        or not scatter_pilot.available(request)
    ):
        return error(
            "Use the local 3D plot pilot in a personal chat without files or sources.", 400
        )
    if data.study_template != "general" and not data.study_review:
        return error("Choose Study review to select an extraction template.")
    if data.publication_screen is not None:
        if data.mode != "papers" or data.attachment or enabled_services().get(PUBMED) != NCBI:
            return error(
                "Choose Literature with direct NCBI PubMed and no attachment to screen records."
            )
        try:
            pubmed_inventory.screening_rules(data.publication_screen)
        except ValueError:
            return error(
                "Enter up to five distinct phrases per field, 2–60 characters each, separated by commas."
            )
    if data.screen_studies and not data.study_review:
        return error("Screening requires Study review.")
    if data.study_review and (
        data.mode != "investigation" or data.adaptive or data.trace_trial or data.attachment
    ):
        return error("Choose Study review in Investigation mode without attachments.")
    if data.initial_terms is not None and not data.discovery:
        return error("Choose Follow evidence to set the initial PubMed search.")
    if data.discovery and not data.orchestrated:
        return error("Follow evidence requires Auto investigation.")
    if data.plan_from and not (data.discovery and data.thread):
        return error("Continue the investigation with Follow evidence in the original chat.")
    if data.orchestrated and (
        data.mode != "investigation"
        or not data.search_policy
        or data.trace_trial
        or data.adaptive
        or data.multi_step
        or data.study_review
        or data.attachment
        or data.tools
        or data.context
        or data.papers
    ):
        return error(
            "Use Auto investigation with a standalone question and current search settings."
        )
    if data.multi_step and not data.adaptive:
        return error("Multi-step research requires Adaptive investigation.")
    if data.adaptive and (data.mode != "investigation" or data.trace_trial):
        return error("Choose one investigation type.")
    if data.trace_trial and data.mode != "investigation":
        return error("Trial tracing requires Investigation mode.")
    if data.inventory_from and (
        not data.search_policy
        or data.attachment
        or data.publication_screen is not None
        or data.pipeline
        or data.cohort_ref
        or data.claim_ref
        or data.project_papers
        or not (
            (data.mode in ("papers", "trials") and not data.tools)
            or (data.mode == "research" and data.tools == [REPORTER])
        )
    ):
        return error("Choose one inventory search with current settings and no attachments.")
    if data.no_search and data.mode != "chat":
        return error("No search is incompatible with a public lookup.")
    if data.review_search and not search:
        return error("Plan review requires a public search mode.")
    if (
        bool(data.papers) != (data.mode == "collection")
        or len(set(data.papers)) != len(data.papers)
        or ((data.context or data.papers) and not data.project)
    ):
        return error("Choose one to five papers from this project for a collection question.")
    if data.context and data.mode not in ("collection", "chat"):
        return error(
            "Choose No search or a collection to use project context without public search."
        )
    scope(request)
    if not ensure_user(request, not data.thread and not data.project and not data.pipeline):
        return error("Please sign in to continue.", 401)
    # A preview can check a local runner without reserving its one launch.
    # Approval and launch each read the profile again.
    personal_pilot = (
        data.pipeline is not None
        and data.pipeline.action in ("preview", "approve", "launch")
        and not data.project
        and pipeline_review.pilot(request)
    )
    runner = pipeline_review.offer() if personal_pilot else None
    measurement = isinstance(
        data.pipeline,
        project_measurements.Preview | project_measurements.Run | measurement_comparisons.Compare,
    )
    if measurement:
        if not data.project or not project_measurements.local(request):
            return error("Choose a local project for this workflow.", 403)
        runner = "disabled"
        if (
            not isinstance(data.pipeline, measurement_comparisons.Compare)
            and str(request.user.pk) == settings.MEASUREMENT_USER_ID
            and request.headers.get("X-Solvio-Lab", "") == settings.MEASUREMENT_LAB_ID
        ):
            runner = project_measurements.offer()
    try:
        with transaction.atomic():
            lab = scope(request, lock=True)
            bind_workspace(request.user.pk, lab.pk if lab else None)
            if not permits(lab, target, data.reasoning):
                return error("This model or reasoning level is disabled for the lab.", 403)
            review = None
            if reviewer:
                level = (
                    selection.reasoning
                    if selection
                    else (
                        "off"
                        if reviewer.accepts("off") and permits(lab, reviewer, "off")
                        else "default"
                    )
                )
                if not permits(lab, reviewer, level):
                    return error(
                        "This citation reviewer or reasoning level is disabled for the lab.", 403
                    )
                review = reviewer_snapshot(reviewer, level)
            if not permitted_search(data.mode, data.tools, lab):
                return error("This search is disabled for the lab. Review available sources.", 403)
            if (
                data.discovery
                and (data.discovery.pathwayFullText or data.discovery.estimateFullText)
                and (enabled_services(lab).get(PUBMED) != NCBI or PMC not in enabled_services(lab))
            ):
                return error(
                    "The full-text comparison requires NCBI PubMed and PubMed Central.", 409
                )
            if data.discovery and not set(data.discovery.databases) <= enabled_services(lab).keys():
                return error("A selected database is disabled. Review the search scope.", 403)
            if data.trace_trial and not permitted_search("trials", [], lab):
                return error("Trial tracing requires access to ClinicalTrials.gov.", 403)
            if search and data.search_policy is not None and data.search_policy != signature(lab):
                return error("Search settings changed. Refresh the workspace and try again.", 409)
            project = None
            if data.project:
                available = projects(request)
                # The lab lock serializes all lab writes. Readers have no UPDATE
                # policy on project rows, which SELECT FOR UPDATE would require.
                if not lab:
                    available = available.select_for_update()
                project = get_object_or_404(available, pk=data.project)
            if data.attachment and (
                review_files := data.attachment.dictionaryReview
                or data.attachment.mappingRun
                or data.attachment.mappingTest
            ):
                review_pins = list(review_files.sources)
                if data.attachment.mappingTest and (
                    followup := data.attachment.mappingTest.followup
                ):
                    review_pins.append(followup.fresh)
                if any(
                    not check_inspection(request, lab, project, pin, exact_scope=True)
                    for pin in review_pins
                ):
                    return error(
                        "A dictionary, cohort file or access changed. Reopen the library.", 409
                    )
            inspection = data.attachment and (
                data.attachment.inspection or data.attachment.librarySource
            )
            if inspection and any(
                not check_inspection(request, lab, project, pin)
                for pin in (
                    inspection,
                    data.attachment.joinedSource,
                    *data.attachment.additionalSources,
                )
                if pin
            ):
                return error("This file or access changed. Reopen the library.", 409)
            if (
                run_record
                and run_record.files
                and not check_pins(request, lab, project, run_record)
            ):
                return error("File version or project access changed. Reopen the library.", 409)
            context = {}
            records = []
            if data.context:
                if data.revision != project.revision:
                    return error(
                        "The notes or instructions changed. Review your selection again.", 409
                    )
                context = {k: getattr(project, k) for k in data.context if getattr(project, k)}
            if data.papers:
                selected = project.papers.in_bulk(data.papers)
                if len(selected) != len(data.papers):
                    return error("A selected paper is unavailable in this project.", 404)
                records = [selected[i].source for i in data.papers]
                if sum(len(s["excerpt"]) for s in records) > 60000:
                    return error(
                        "Choose fewer documents. Selected excerpts exceed 60,000 characters."
                    )
            if data.thread:
                thread = get_object_or_404(owned(request).select_for_update(), pk=data.thread)
                if thread.project_id != data.project:
                    return error(
                        "The project for this chat changed. Reload before continuing.", 409
                    )
            if data.attachment and data.attachment.mappingTest:
                if issue := mapping_test_conflict(
                    data.attachment.mappingTest, thread, data.project
                ):
                    return error(issue, 409)
            if data.attachment and (mapped := data.attachment.mappingRun):
                parent = (
                    thread.turns.filter(
                        pk=mapped.reviewId,
                        project_origin=data.project,
                        status="complete",
                        plan__savedAnalysis=True,
                    ).first()
                    if thread
                    else None
                )
                if not parent or not mapped.matches_review(
                    (parent.attachment or {}).get("dictionaryReview")
                ):
                    return error("Reopen a matching dictionary review in this conversation.", 409)
            if data.retry_search:
                retry_plan = replay_search(data, thread)
                if retry_plan is None:
                    return error(
                        "This search cannot be revised in the current workspace. Check the original question and search settings.",
                        409,
                    )
            if finding:
                try:
                    finding_link = (
                        expression_evidence.resolve(thread, data.project, finding.cohort)
                        if finding.cohort
                        else finding_evidence.resolve(
                            thread,
                            data.project,
                            finding.turn,
                            finding.index,
                            clinical=True,
                            question=data.question,
                            quantitative=data.initial_terms if finding.quantitative else None,
                            replication=finding.replication,
                            stored=finding.stored,
                            statistic=finding.statistic,
                            pathway=finding.pathway,
                            additional=finding.additional,
                            genomic=finding.genomic,
                            reference=finding.reference,
                            curated=finding.curated,
                            trait=data.initial_terms[1] if finding.mechanism else None,
                        )
                    )
                    if not set(variant_review.scope(finding_link)) <= enabled_services(lab).keys():
                        return error(
                            "A selected genomic database is disabled. Review the available sources.",
                            403,
                        )
                    if (
                        finding.genomic
                        and finding_link["observation"]["label"] != data.initial_terms[0]
                    ):
                        return error("Keep the selected rsID as the genomic report topic.")
                except (OSError, EOFError, KeyError):
                    return error("Check the installed genome and pathway references.", 409)
                except (ValueError, IndexError):
                    if (finding.replication and finding.index == 1) or (
                        finding.quantitative and finding.index == 2
                    ):
                        return error(
                            "Complete the independent cohort test in this project chat first. For a quantitative comparison, name the exposure and outcome in your question.",
                            409,
                        )
                    if finding.cohort:
                        return error(
                            "Check the selected cohort results, cutoffs and reference. Reopen the comparison to verify both inputs.",
                            409,
                        )
                    return error("Select a completed, non-synthetic analysis in this chat.", 409)
            if data.investigation_ref:
                get_object_or_404(
                    thread.turns.only("id"),
                    pk=data.investigation_ref,
                    project_origin=data.project,
                    mode="investigation",
                    status="complete",
                    plan__orchestrated=True,
                    plan__checkpoint="approved",
                )
            if data.plan_from:
                previous = get_object_or_404(
                    Turn,
                    pk=data.plan_from,
                    thread=thread,
                    project_origin=data.project,
                    mode="investigation",
                    status="complete",
                    plan__orchestrated=True,
                    plan__checkpoint="approved",
                )
                if previous.plan.get("policy") != signature(lab) or not previous.plan.get(
                    "finished"
                ):
                    return error(
                        "Search settings or the plan changed. Start a new investigation.", 409
                    )
                parent = continuation(previous)
            if data.initial_terms is not None:
                try:
                    seed(
                        {"terms": data.initial_terms},
                        parent if data.plan_from else {},
                        finding=finding_link if finding else None,
                    )
                except ValueError:
                    return error(
                        "Use two distinct, new PubMed concepts with letters, spaces, numbers, + or hyphens, up to 55 characters each. Leave out Boolean operators and identifiers."
                    )
            if cohort:
                if not project_measurements.local(request) or (
                    lab and lab.role not in ("owner", "editor")
                ):
                    return error("Open a local project you can edit.", 403)
                try:
                    evidence_context = cohort_evidence.prepare(request, project, thread, cohort)
                except (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError):
                    return error(
                        "Check your search terms and the original comparison. All verified inputs must still be available.",
                        409,
                    )
            pipeline = None
            if measurement:
                if not project or (lab and lab.role not in ("owner", "editor")):
                    return error("Project editing access is required.", 403)
                try:
                    pipeline = (
                        measurement_comparisons.compare(request, project, data.pipeline)
                        if isinstance(data.pipeline, measurement_comparisons.Compare)
                        else project_measurements.prepare(
                            data.pipeline,
                            thread if data.thread else None,
                            project,
                            lab,
                            runner
                            if project_measurements.enabled(request.user.pk, lab)
                            else "disabled",
                        )
                    )
                except measurement_comparisons.Incompatible as exc:
                    return error(str(exc), 409)
                except (
                    KeyError,
                    TypeError,
                    ValueError,
                    OSError,
                    ArtifactRevision.DoesNotExist,
                ) as exc:
                    if data.pipeline.action == "runMean":
                        runner_events.blocked(
                            "measurement",
                            exc.reason
                            if isinstance(exc, runner_events.LaunchDenied)
                            else "changed",
                        )
                    return error(
                        "The workflow, input, approval or runner changed. Use /workflow to review a fresh run.",
                        409,
                    )
            elif isinstance(
                data.pipeline,
                (
                    pipeline_proposals.Propose,
                    pipeline_proposals.Decision,
                    pipeline_proposals.Readiness,
                    pipeline_proposals.Execute,
                    pipeline_proposals.Reconnect,
                ),
            ):
                if not lab or not project or lab.role not in ("owner", "editor"):
                    if isinstance(data.pipeline, pipeline_proposals.Execute):
                        runner_events.blocked("project", "access")
                    return error("Choose a lab project you can edit to review a proposed run.", 403)
                if isinstance(
                    data.pipeline, pipeline_proposals.Execute | pipeline_proposals.Reconnect
                ) and not pipeline_proposals.enabled(lab.pk, request.user.pk):
                    if isinstance(data.pipeline, pipeline_proposals.Execute):
                        runner_events.blocked("project", "disabled")
                    return error("Project execution is disabled for this workspace.", 403)
                try:
                    pipeline = pipeline_proposals.prepare(
                        data.pipeline, thread if data.thread else None, project, lab
                    )
                    if isinstance(data.pipeline, pipeline_proposals.Propose):
                        eligible = pipeline_proposals.enabled(lab.pk, request.user.pk)
                        paused = eligible and not pipeline_proposals.launch_policy()
                        pipeline.update(launchEnabled=eligible and not paused, launchPaused=paused)
                except (ValueError, KeyError, OSError, TypeError) as exc:
                    if isinstance(data.pipeline, pipeline_proposals.Execute):
                        runner_events.blocked(
                            "project",
                            exc.reason if isinstance(exc, runner_events.LaunchDenied) else "stale",
                        )
                    if isinstance(data.pipeline, pipeline_proposals.Reconnect):
                        return error(
                            "This run is no longer available for recovery. Check the project, approval and latest turn.",
                            409,
                        )
                    return error(
                        "The proposal expired or the chat, project, execution policy or approved configuration changed. Reopen /nfcore and request a fresh proposal.",
                        409,
                    )
            elif data.pipeline:
                if not pipeline_review.available(request.user, lab) or (lab and not project):
                    return error(
                        "Use a signed-in development workspace. Lab reviews require a project and edit access.",
                        403,
                    )
                try:
                    pipeline = pipeline_review.prepare(
                        data.pipeline,
                        thread if data.thread else None,
                        project,
                        lab,
                        runner,
                        enabled=personal_pilot,
                    )
                except (ValueError, OSError, KeyError, ImportError) as exc:
                    if data.pipeline.action == "launch":
                        runner_events.blocked(
                            "personal",
                            exc.reason if isinstance(exc, runner_events.LaunchDenied) else "stale",
                        )
                        return error(
                            "Runner, attempt or policy changed. Request a fresh workflow plan.",
                            409,
                        )
                    return error(
                        "The workflow, project or chat changed, or the review expired. Request a new /pipeline preview.",
                        409,
                    )
            attachment = (
                data.attachment.model_dump(exclude_unset=True, mode="json")
                if data.attachment
                else None
            )
            if attachment:
                attachment = {key: value for key, value in attachment.items() if value is not None}
            if data.expression_result:
                try:
                    attachment = nfcore.expression_snapshot(data.expression_result)
                except (OSError, ValueError):
                    return error(
                        "Cannot verify this comparison. Reopen /nfcore and check the installed example.",
                        409,
                    )
            if data.replay_of:
                parent = thread.turns.filter(
                    pk=data.replay_of,
                    project_origin=data.project,
                    status="complete",
                    plan__savedAnalysis=True,
                ).first()
                prior = (parent.attachment or {}).get("run") if parent else None
                if stored_revision:
                    if not parent or not data.attachment.matches_investigation(parent.attachment):
                        return error(
                            "The prior model, input versions or estimates changed. Reopen the original investigation.",
                            409,
                        )
                elif (
                    not prior
                    or prior["input"] != run_record.input
                    or (
                        prior["settings"]["kind"] != run_record.settings.kind
                        and not (
                            prior["settings"]["kind"] == "table"
                            and run_record.settings.kind in ("workflow", "regression")
                            and run_record.settings.extends_table(prior["settings"])
                        )
                    )
                ):
                    return error(
                        "Use the original chat, input and analysis type for revisions.", 409
                    )
                elif run_record.template and (
                    prior.get("template") != attachment["run"].get("template")
                    or prior["settings"] != attachment["run"]["settings"]
                    or prior["output"] != run_record.output
                ):
                    return error(
                        "Only the original calculation can retain a workflow template.", 409
                    )
                elif prior["settings"]["kind"] == "adjustedCohorts":
                    if spline_test:
                        if (
                            prior["files"] != attachment["run"]["files"][:2]
                            or prior["settings"]["plan"]
                            != run_record.settings.plan.model_dump(
                                exclude={"transport", "assessment"}
                            )
                            or parent.attachment["chart"] != attachment["chart"]
                        ):
                            return error(
                                "Keep the saved comparison and proposed correction fixed.", 409
                            )
                        if thread.turns.filter(
                            Q(attachment__run__input=spline_test)
                            | Q(attachment__run__settings__plan__external=spline_test)
                            | Q(attachment__run__settings__plan__transport=spline_test)
                        ).exists():
                            return error("Choose an unused test file in this chat.", 409)
                    elif (
                        prior["files"] != attachment["run"].get("files")
                        or prior["settings"]["plan"]["external"]
                        != run_record.settings.plan.external
                    ):
                        return error("Revise the comparison on its original file versions.", 409)
                elif prior["settings"]["kind"] == "workflowComparison":
                    # A verification follow-up is a check of both existing workflows,
                    # never an edit to the inputs, calculation or displayed findings.
                    previous = parent.attachment
                    if (
                        not run_record.pythonCheck
                        or prior.get("template") != attachment["run"].get("template")
                        or prior["files"] != attachment["run"].get("files")
                        or prior["settings"] != attachment["run"]["settings"]
                        or prior["output"] != run_record.output
                        or previous["chart"] != attachment["chart"]
                        or previous["text"] != attachment["text"]
                    ):
                        return error("Verify the original two files and unchanged comparison.", 409)
                elif prior["settings"]["kind"] == "workflow" and prior.get("files"):
                    # Equal bytes can belong to distinct uploads or projects. A linked
                    # revision keeps the original version. Repeats are separate runs.
                    if prior["files"] != attachment["run"].get("files"):
                        return error("Revise the workflow on its original file version.", 409)
                    if prior.get("pythonCheck") and not run_record.pythonCheck:
                        return error("Repeat the Python check for the revised workflow.", 409)
            link_result = (
                data.recovered_ref.model_dump(mode="json", exclude_none=True)
                if data.recovered_ref
                else None
            )
            if data.published_point:
                result = published_points.resolve(
                    thread, data.analysis_ref, data.published_point, signature(lab)
                )
                if not result:
                    return error(
                        "This observation or its source access changed. Reopen the comparison in this chat.",
                        409,
                    )
                attachment, records = result
            elif data.analysis_ref:
                saved = thread.turns.filter(
                    pk=data.analysis_ref,
                    project_origin=data.project,
                    status="complete",
                    plan__savedAnalysis=True,
                ).first()
                if data.methods_review:
                    from . import domain_evidence

                    try:
                        if (
                            not saved
                            or saved.mode != "chat"
                            or (
                                {"recoveredRef", "pipelineReview", "analysisRef"}
                                & saved.plan.keys()
                            )
                        ):
                            raise ValueError
                        local_answer = (
                            alternative_analysis.answer(saved.attachment, data.alternative)
                            if data.alternative
                            else domain_evidence.local(saved.attachment)
                        )
                        review_stage = "Robustness checks completed"
                        if data.alternative:
                            review_stage = (
                                "Alternative proposed"
                                if data.alternative.kind == "proposal"
                                else "Alternative compared with original"
                            )
                    except (KeyError, ValueError, TypeError, ArithmeticError):
                        if data.alternative:
                            return error(
                                "The comparison did not pass the original input, support or estimate checks. The original is unchanged.",
                                409,
                            )
                        return error(
                            "Choose a saved survival, longitudinal, expression or protein analysis from this chat.",
                            409,
                        )
                elif data.site_review:
                    from . import site_review

                    try:
                        review_stage = "Site comparison reviewed"
                        local_answer = site_review.answer(
                            saved.attachment if saved and saved.attachment else {}, data.question
                        )
                    except (KeyError, ValueError, TypeError):
                        return error(
                            "Re-run the site comparison in this chat to check the model and missing data.",
                            409,
                        )
                elif saved and "recoveredRef" in saved.plan:
                    if (
                        context_actions
                        or not project
                        or (
                            data.analysis_focus is not None
                            and saved.plan["recoveredRef"].get("kind") != "expression"
                        )
                    ):
                        return error("Ask about the linked figure without other context.")
                    link_result = saved.plan["recoveredRef"]
                elif saved and saved.attachment and "chart" in saved.attachment:
                    try:
                        attachment = question_attachment(saved.attachment, data.analysis_focus)
                    except (ValueError, IndexError):
                        return error("Choose a valid selection from this chart.", 400)
                else:
                    return error("Choose a completed result from this chat.", 409)
            if link_result:
                if is_guest(request.user):
                    return error("Sign in to use a project result.", 403)
                if not recovered.worker_available(link_result.get("kind") == "expression"):
                    return error(
                        "The PostgreSQL worker needs the corresponding project result policy. See the HPC guide.",
                        409,
                    )
                try:
                    linked_summary = recovered.resolve(project.pk, link_result, data.analysis_focus)
                except ValueError:
                    return error(
                        "The result or selection is unavailable or changed. Check project Artifacts.",
                        409,
                    )
            memory = {}
            if data.shared_ref:
                if not lab:
                    return error("Select a shared lab project.", 404)
                text, link = shared_chats.follow_up(project, lab, data.shared_ref)
                if len(text) > 20000:
                    return error("This answer exceeds 20,000 characters. Choose a source instead.")
                context = {"sharedExcerpt": text}
                memory["sharedContext"] = link
            if context_actions:
                try:
                    memory = review_context(thread, target, data)
                except ValueError:
                    return error(
                        "Chat context changed. Reopen the chat and review the brief again.", 409
                    )
            searches = []
            if screening:
                if not lab or lab.role not in {"owner", "editor"}:
                    return error("Only project reviewers can use a screening.", 403)
                if enabled_services(lab).get(PUBMED) != NCBI:
                    return error("Project screening requires direct NCBI PubMed.", 403)
                try:
                    records, provenance = screening_synthesis.assemble(project, screening)
                except ObjectDoesNotExist:
                    return error("The selected screening is unavailable.", 404)
                except (KeyError, TypeError, ValueError, AttributeError):
                    return error(
                        "Reopen the screening to check the latest assessments and select eligible papers in order.",
                        409,
                    )
            if combined:
                if enabled_services(lab).get(PUBMED) != NCBI:
                    return error("Combining reviews requires direct NCBI PubMed.", 403)
                try:
                    records, searches, table = assemble(
                        thread, data.project, combined, data.study_template
                    )
                except (KeyError, TypeError, ValueError, AttributeError, IndexError, AccessChanged):
                    return error(
                        "Reopen the inventory. Select the latest included papers with saved passages from at least two reviews using the same template.",
                        409,
                    )
            if batch:
                if enabled_services(lab).get(PUBMED) != NCBI:
                    return error("Inventory review requires direct NCBI PubMed.", 403)
                parent = thread.turns.filter(pk=batch.turn, project_origin=data.project).first()
                if not batch.from_inventory(parent):
                    return error(
                        "Choose retained records with abstracts and no alerts from this chat.", 409
                    )
            funded_selection = None
            if batch or combined:
                if combined:
                    parent = thread.turns.get(pk=combined.turn, project_origin=data.project)
                if funding := parent.plan.get("fundingLinks"):
                    if (
                        enabled_services(lab).get(REPORTER) != REPORTER
                        or parent.plan.get("policy") != signature(lab)
                        or not project_papers.valid_scope(parent.plan)
                    ):
                        return error(
                            "The linked publication scope changed. Review the original projects again.",
                            409,
                        )
                    ids = batch.pmids if batch else [p.pmid for p in combined.papers]
                    funded_selection = project_papers.funding_scope(funding, ids)
            if paper_trial:
                parent = thread.turns.filter(
                    pk=paper_trial.turn, project_origin=data.project
                ).first()
                selected = saved_trial(
                    parent, paper_trial.source, signature(lab), enabled_services(lab)
                )
                if not selected:
                    return error(
                        "Choose a current PubMed excerpt with one registration ID and no publication alerts.",
                        409,
                    )
                origin, paper = selected
                records = [paper]
            if papers:
                if enabled_services(lab).get(PUBMED) != NCBI:
                    return error("Linked abstracts require direct NCBI PubMed.", 403)
                parent = thread.turns.filter(pk=papers.turn, project_origin=data.project).first()
                if isinstance(papers, ProjectSet):
                    link = project_papers.inventory(parent, papers.applications)
                    if not link:
                        return error(
                            "Select one application per core project from the same funding search.",
                            409,
                        )
                elif isinstance(papers, (ProjectReport, ProjectPreview)):
                    ids = papers.ids if isinstance(papers, ProjectPreview) else papers.pmids
                    link = project_papers.report(parent, ids, signature(lab))
                    if not link:
                        return error(
                            "Choose distinct PubMed IDs from this project's saved publication links.",
                            409,
                        )
                else:
                    link = project_papers.selected(parent, papers.application)
                if not link:
                    return error(
                        "Reopen a completed funding search with a core project number.", 409
                    )
            if revision:
                # A revision is a new draft. It conveys no authority to run the program.
                previous = thread.turns.filter(
                    mode="chat",
                    status="complete",
                    attachment__isnull=True,
                    route=data.route,
                    route_fingerprint=target.fingerprint,
                    project_origin__isnull=True,
                )
                parent = previous.filter(pk=revision.turn, plan__scatter=True).first()
                if not parent or not parent.plan.get("scatterCode"):
                    return error("Reopen the original 3D plot in this chat.", 409)
                try:
                    scatter_pilot.validate(revision.code)
                except ValueError as exc:
                    return error(str(exc))
                if revision.change:
                    change = previous.filter(pk=revision.change, created__gt=parent.created).first()
                    if not change or set(change.plan) - {"window"} or revision.action != "edit":
                        return error("Restate the plot change in this chat.", 409)
            question = data.question.strip()
            if data.claim_ref:
                selected_claim = claim_audit.resolve(thread, data.claim_ref, signature(lab))
                if not selected_claim:
                    return error(
                        "This chat or claim changed. Reopen the review and select the statement again.",
                        409,
                    )
                statement, claim_link = selected_claim
                question += "\n\nStatement to check (unverified) — " + statement
            if data.recovered_ref:
                question = (
                    linked_summary["chart"]["title"] if data.recovered_ref.kind else recovered.TITLE
                )
            if pipeline:
                # The original request belongs only in the private transcript. All
                # decision labels, runner inputs and audit fields are server-defined.
                if pipeline["action"] in ("preview", "propose") and not question.startswith("/"):
                    pipeline["requested"] = True
                else:
                    question = (
                        pipeline_review.QUESTIONS
                        | pipeline_proposals.QUESTIONS
                        | project_measurements.QUESTIONS
                    )[data.pipeline.action]
            if data.expression_result:
                question = attachment["chart"]["title"]
            saving = bool(chart or data.recovered_ref or pipeline or data.expression_result)
            if (
                not saving
                and not local_review
                and (failure := reserve_request(lab, target, reviewer=reviewer))
            ):
                return failure
            if data.thread:
                thread.save(update_fields=["updated"])
            else:
                title = " ".join((question if saving else data.question).split())
                thread = Conversation.objects.create(
                    owner=request.user,
                    lab=lab,
                    project=project,
                    title=title[:72] + ("…" if len(title) > 72 else ""),
                )
            plan = {"policy": signature(lab)} if search else memory
            if data.retry_search:
                plan.update(retry_plan)
            if data.no_search:
                plan["noSearch"] = True
            if search and data.mode in open_papers.MODES and open_papers.switched_off(request.user):
                plan["abstractsOnly"] = True
            if cohort:
                plan.update(
                    cohortEvidence=evidence_context,
                    sources=[PUBMED],
                    terms=cohort.terms,
                    checkpoint="requested",
                )
            if pipeline:
                plan["pipelineReview"] = pipeline
            if link_result:
                plan["recoveredRef"] = link_result
                if data.analysis_focus is not None:
                    plan["analysisFocus"] = data.analysis_focus
            if saving:
                plan["savedAnalysis"] = True
                if (
                    chart
                    and (fit := data.attachment.storedFit)
                    and fit.investigation
                    and fit.investigation.sites
                    and fit.investigation.sites.profiles
                    and data.attachment.storedPlan
                ):
                    from . import site_review

                    plan["siteFindings"] = site_review.findings(data.attachment.storedPlan, fit)
                if data.evidence_plan:
                    # A saved intention grants no permission to retrieve or send data.
                    plan["evidencePlan"] = True
                if data.investigation_ref:
                    plan["investigationRef"] = str(data.investigation_ref)
                if data.replay_of:
                    plan["replayOf"] = str(data.replay_of)
            if data.claim_ref:
                plan["claimRef"] = claim_link
            if finding:
                plan["findingRef"] = finding_link
            if data.analysis_ref:
                plan["analysisRef"] = str(data.analysis_ref)
                if local_review:
                    plan["methodsReview" if data.methods_review else "siteReview"] = True
                if data.alternative:
                    if data.alternative.kind == "proposal":
                        plan["alternativePlan"] = True
                    else:
                        plan["alternative"] = data.alternative.model_dump()
                if data.published_point:
                    plan.update(publishedPoint=data.published_point, policy=signature(lab))
            if isinstance(papers, ProjectPreview):
                spec = {"linkedIds": papers.ids, "years": []}
                plan.update(
                    bibliography=spec,
                    terms=pubmed_inventory.validate(spec),
                    fundingLinks=project_papers.funding_scope(link, papers.ids),
                    sources=[PUBMED],
                    checkpoint="requested",
                )
            elif papers:
                plan.update(
                    projectLink=link,
                    sources=[PUBMED if isinstance(papers, ProjectReport) else REPORTER],
                    checkpoint="requested",
                )
            if data.scatter:
                plan["scatter"] = True
                if revision:
                    plan["scatterRevision"] = revision.model_dump(mode="json", exclude_none=True)
                    if revision.change:
                        plan["scatterRevision"]["instruction"] = change.question
            if funded_selection:
                plan["fundingLinks"] = funded_selection
            if batch:
                plan.update(
                    inventoryReview=batch.model_dump(mode="json"),
                    steps=batch.steps(),
                    sources=[PUBMED],
                )
            if data.publication_screen:
                plan["publicationScreen"] = data.publication_screen
            if data.study_review:
                plan["studyReview"] = True
                if data.study_template != "general":
                    plan["studyTemplate"] = data.study_template
                if data.screen_studies:
                    plan["screenStudies"] = True
            if data.orchestrated:
                plan.update(orchestrated=True, adaptive=True, multiStep=True)
                if data.discovery:
                    plan["discovery"] = data.discovery.model_dump(exclude_unset=True)
                    if data.initial_terms:
                        plan["initialTerms"] = data.initial_terms
                    if data.plan_from:
                        plan["continuation"] = parent
                        comparators = comparison_scope(previous)
                        if comparators["papers"] or comparators["withheldTitles"]:
                            plan["comparisonScope"] = comparators
            if data.adaptive:
                plan["adaptive"] = True
                if data.multi_step:
                    plan["multiStep"] = True
            if paper_trial:
                plan.update(paperTrial=origin, sources=[], steps=[])
            if data.trace_trial:
                plan["traceTrial"] = True
            if data.inventory_from:
                plan["inventoryFrom"] = data.inventory_from
            if data.reuse_from:
                plan["reuseFrom"] = str(data.reuse_from)
            if data.review_search or data.mode == "investigation":
                plan["checkpoint"] = "requested"
            if screening:
                plan.update(
                    screeningReview=provenance,
                    sources=[PUBMED],
                    checkpoint="approved",
                    resumeAt="extraction",
                )
            if combined:
                plan.update(
                    combinedReview=combined.model_dump(mode="json"),
                    sources=[PUBMED],
                    checkpoint="approved",
                    resumeAt="synthesis",
                    studyTable=table,
                )
            turn = Turn.objects.create(
                thread=thread,
                searches=searches,
                project_origin=data.project,
                project_context=context,
                sources=records,
                question=question,
                attachment=attachment,
                mode=data.mode,
                provider=target.provider,
                model=target.model,
                route=target.id,
                route_fingerprint=target.fingerprint,
                reasoning=data.reasoning,
                reviewer=review,
                tools=data.tools,
                plan=plan,
                **(
                    dict(answer=local_answer, status="complete", stage=review_stage)
                    if local_review
                    else {}
                ),
            )
            if pipeline:
                runner_events.requested(turn)
            shared = {}
            if lab and cohort:
                shared.update(project=str(project.pk), digest=cohort.digest, role=lab.role)
            if lab and pipeline:
                shared.update(
                    project=str(project.pk),
                    role=lab.role,
                    decision=data.pipeline.action,
                    digest=pipeline["digest"],
                )
                if pipeline["action"] in pipeline_proposals.QUESTIONS:
                    shared["proposal"] = pipeline.get("proposal", str(turn.pk))
            if lab and link_result:
                shared.update(
                    project=str(project.pk), artifact=link_result["artifact"], role=lab.role
                )
            if lab and (context or records) and not combined:
                shared = dict(
                    project=str(project.pk),
                    role=lab.role,
                    context=sorted(context),
                    records=len(records),
                )
                if screening:
                    if isinstance(screening, screening_synthesis.CombinedSelection):
                        shared["screenings"] = [str(key) for key in screening.ids]
                    else:
                        shared["screening"] = str(screening.id)
                elif data.shared_ref:
                    shared["version"] = str(data.shared_ref.id)
                elif context:
                    shared["revision"] = project.revision
            if review:
                shared.update(reviewer=review["route"], reviewerReasoning=review["reasoning"])
            activity = "Analysis snapshot queued" if saving else "Run queued"
            if local_review:
                activity = review_stage
            if pipeline:
                activity = (
                    "Pipeline proposal review"
                    if "proposal" in shared
                    else "Pipeline review recorded"
                )
            record(
                lab,
                request.user,
                activity,
                route=target.id,
                reasoning=data.reasoning,
                run=str(turn.pk),
                mode=data.mode,
                tools=data.tools,
                **shared,
            )
    except IntegrityError:
        return error("A response is already in progress. Reload the chat in a moment.", 409)

    return JsonResponse(
        {
            "id": turn.pk,
            "thread": thread.pk,
            "title": thread.title,
            "created": turn.created,
            "provider": turn.provider,
            "model": turn.model,
            "route": turn.route,
            "reasoning": turn.reasoning,
            "reviewer": turn.reviewer,
            **({"pipelineReview": pipeline, "question": question} if pipeline else {}),
            **({"attachment": attachment, "question": question} if data.expression_result else {}),
        },
        status=202,
    )


@require_POST
@workspace_transaction
def stop(request, pk):
    with transaction.atomic():
        # The worker locks the lab, then the task, then the turn.
        scope(request, lock=True)
        turn = get_object_or_404(Turn, pk=pk, thread__in=owned(request))
        research_tasks.hold(turn)
        stop_turn(turn)
        research_tasks.stopped_by_person(turn)
    return JsonResponse({"ok": True})


def stop_turn(turn):
    action = turn.plan.get("pipelineReview", {}).get("action")
    notice = {
        "launch": "Workflow stopped. No result saved.",
        "runMean": "Measurement workflow stopped. No result saved.",
        "execute": "Stop requested. No result saved. Check the runner before starting another run.",
    }.get(action, "Generation stopped.")
    fields = dict(status="stopped", notice=notice)
    if turn.status == "running" and "checking" in turn.plan.get("generated", {}):
        # Stopping the checks keeps the answer they were checking.
        fields = code_chat.conclude(turn, "You stopped the checks.")
    stopped = Turn.objects.filter(pk=turn.pk, status="running").update(**fields)
    if stopped and "generated" in turn.plan:
        transaction.on_commit(lambda: code_runs.cancel_chat(turn.pk))
    if stopped and action in ("launch", "execute", "runMean"):
        runner_events.finished(turn, "stopped", reason="cancelled")
    if stopped and action == "execute" and "observed" in turn.plan["pipelineReview"]:
        transaction.on_commit(lambda: pipeline_execution.cancel(turn.plan["pipelineReview"]))
